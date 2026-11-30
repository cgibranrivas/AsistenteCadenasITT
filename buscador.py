"""
Recuperación de contexto (RAG) con BM25.

Sustituye a los embeddings: indexa en menos de un segundo, no necesita torch y deja
libre la RAM que el modelo de LM Studio sí necesita.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from kardex import normalizar

K1, B = 1.4, 0.75
VACIAS = set("""A AL ALGO ALGUN ALGUNA ANTE COMO CON CUAL CUALES CUANDO CUANTO CUANTOS CUANTA DE DEL DESDE DONDE EL
ELLA EN ES ESE ESTA ESTE ESTO ESTOS FUE HA HAY HASTA LA LAS LE LO LOS ME MI MIS MUY NO NOS O PARA PERO POR PUEDO QUE
QUIEN QUIENES SE SER SI SIN SOBRE SON SU SUS TE TENGO TIENE TIENEN TU UN UNA UNO UNOS Y YA YO SOY QUIERO NECESITO HACER
PUEDE PUEDEN DAME DIME EXPLICA EXPLICAME FAVOR TEC TECNOLOGICO TEPIC ITT INSTITUTO TECNM HOLA GRACIAS CONSISTE
DEBO CONSULTAR SABER INFORMACION ACADEMICO ACADEMICA ACADEMICOS ACADEMICAS HAGO HACEN HACE ESTOY ESTAN ESTE ESTAS OFRECE TOMA""".split())
# Cómo pregunta la comunidad -> cómo lo dicen los documentos oficiales
SINONIMOS = {
    "FICHA": "SOLICITUD ADMISION", "COSTO": "CUOTA PAGO", "COSTARON": "CUOTA PAGO",
    "CUESTA": "CUOTA PAGO", "COMPLEMENTARIOS": "COMPLEMENTARIAS ACTIVIDADES", "REINSCRIBIRME": "REINSCRIPCION",
    "TITULARME": "TITULACION", "INSCRIBIRME": "INSCRIPCION", "VACACIONES": "VACACIONAL PERIODO",
    "TELEFONO": "CONMUTADOR DIRECTORIO", "UBICACION": "DIRECCION AVENIDA", "UBICADO": "DIRECCION AVENIDA",
    "EMPLEO": "TRABAJO BOLSA", "DIRECTOR": "DIRECTORIO", "CARRERAS": "OFERTA EDUCATIVA LICENCIATURAS ESCOLARIZADAS",
    "ACREDITAN": "ACREDITACION", "REPROBAR": "REPETICION ESPECIAL", "CLASES": "CALENDARIO ESCOLAR",
    "PRIMER": "1", "PRIMERO": "1", "SEGUNDO": "2", "TERCER": "3", "TERCERO": "3", "CUARTO": "4", "QUINTO": "5",
    "SEXTO": "6", "SEPTIMO": "7", "OCTAVO": "8", "NOVENO": "9",
}
RE_RETICULA = re.compile(r"(RETICULA|MATERIAS?|ASIGNATURAS?|SEMESTRE|SERIACION|REQUISITO DE|CREDITOS TIENE)")


@dataclass(frozen=True)
class Fragmento:
    perfil: str
    titulo: str
    fuente: str
    texto: str
    vigencia: str = ""              # fecha ISO en que concluye el aviso, si la tiene


@dataclass(frozen=True)
class Resultado:
    fragmento: Fragmento
    puntaje: float
    cobertura: float                # fracción (ponderada por rareza) de la pregunta que cubre el fragmento


def terminos(texto: str) -> list[str]:
    # Truncar a 6 letras funciona como raíz: titulación/titularme, reinscripción/reinscribir
    return [p[:6] for p in re.findall(r"[A-Z0-9]+", normalizar(texto)) if p not in VACIAS and (len(p) > 1 or p.isdigit())]


class Buscador:
    def __init__(self, fragmentos: list[Fragmento]):
        self.fragmentos = fragmentos
        self.indice: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.largos = []
        for i, f in enumerate(fragmentos):
            # El título pesa doble: dice de qué trata el documento completo
            conteo = Counter(terminos(f.texto) + 2 * terminos(f.titulo))
            self.largos.append(sum(conteo.values()))
            for t, n in conteo.items():
                self.indice[t].append((i, n))
        self.n = len(fragmentos)
        self.promedio = sum(self.largos) / max(1, self.n)

    def _idf(self, t: str) -> float:
        df = len(self.indice.get(t, ()))
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def buscar(self, pregunta: str, perfil: str | None = None, k: int = 3) -> list[Resultado]:
        originales = set(terminos(pregunta))
        # término buscado -> términos de la pregunta que representa (él mismo o por sinónimo)
        consulta: dict[str, set[str]] = defaultdict(set)
        for palabra in re.findall(r"[A-Z0-9]+", normalizar(pregunta)):
            for t in terminos(palabra):
                consulta[t].add(t)
                for s in terminos(SINONIMOS.get(palabra, "")):
                    consulta[s].add(t)
        pide_materias = bool(RE_RETICULA.search(normalizar(pregunta)))
        if not originales:
            return []
        puntajes: dict[int, float] = defaultdict(float)
        cubierto: dict[int, set[str]] = defaultdict(set)
        for t, representa in consulta.items():
            idf = self._idf(t)
            for i, n in self.indice.get(t, ()):
                puntajes[i] += idf * n * (K1 + 1) / (n + K1 * (1 - B + B * self.largos[i] / self.promedio))
                cubierto[i] |= representa
        total = sum(self._idf(t) for t in originales)
        for i in puntajes:
            p = self.fragmentos[i].perfil
            if p == "reticula":
                puntajes[i] *= 1.4 if pide_materias else 0.4
            else:
                puntajes[i] *= 1.25 if p == perfil else 1.0 if p == "general" or perfil is None else 0.85
        mejores = sorted(puntajes, key=lambda i: (-puntajes[i], i))[:k]
        # Fragmentos claramente más débiles que el mejor solo confunden al modelo y lo hacen más lento
        mejores = [i for i in mejores if puntajes[i] >= 0.8 * puntajes[mejores[0]]]
        # Los procedimientos se parten entre fragmentos: si hay lugar, se agrega la continuación del mejor
        sig = mejores[0] + 1 if mejores else self.n
        if (len(mejores) < k and sig < self.n and sig not in mejores
                and self.fragmentos[sig].titulo == self.fragmentos[mejores[0]].titulo):
            mejores.append(sig)
        return [Resultado(self.fragmentos[i], puntajes[i], sum(map(self._idf, cubierto[i])) / total) for i in mejores]


def fragmentos_reticula(ret: pd.DataFrame) -> list[Fragmento]:
    """Un fragmento por semestre: se pregunta por semestres, no por renglones sueltos."""
    salida = []
    for (nombre, plan, sem), g in ret.groupby(["carrera_nombre", "reticula", "semestre_reticula"]):
        materias = "; ".join(
            f"{r.materia} {r.materia_nombre} ({r.creditos_materia} créditos"
            + (f", especialidad {r.nombre_especialidad}" if r.nombre_especialidad else "")
            + (f", requiere {r.prerrequisitos}" if r.prerrequisitos else "") + ")" for r in g.itertuples())
        salida.append(Fragmento("reticula", f"Retícula {nombre} (plan {plan}), semestre {sem}", "", materias))
    return salida


def cargar(ruta: Path, reticulas: pd.DataFrame) -> Buscador:
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    fragmentos = [Fragmento(d["perfil"], d["titulo"], d["fuente"], d["texto"], d.get("vigencia", "")) for d in datos["documentos"]]
    return Buscador(fragmentos + fragmentos_reticula(reticulas))
