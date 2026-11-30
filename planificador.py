"""
Cruza el kardex con la retícula (CSV de todas las carreras) y calcula una ruta
semestre por semestre respetando seriación, créditos y reglas de servicio social / residencia.

Todo aquí es determinista: el LLM solo redacta la guía a partir de este resultado.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx
import pandas as pd

from kardex import Kardex, normalizar

# ---- Reglas configurables (verificar contra el lineamiento vigente del TecNM) ----
MAX_SEMESTRES = 12           # plazo máximo para concluir el plan
CREDITOS_MAX_SEM = 36        # carga máxima por semestre
CREDITOS_MIN_SEM = 20        # carga mínima (solo se reporta como aviso)
PCT_SERVICIO_SOCIAL = 0.70   # % de créditos requerido para servicio social
PCT_RESIDENCIA = 0.80        # % de créditos requerido para residencia
RESIDENCIA_DESPUES_DE_SERVICIO = True
MIN_COINCIDENCIA_RETICULA = 0.80


def cargar_reticulas(ruta_csv) -> pd.DataFrame:
    df = pd.read_csv(ruta_csv, dtype=str).fillna("")
    df["creditos_materia"] = df["creditos_materia"].astype(int)
    df["semestre_reticula"] = df["semestre_reticula"].astype(int)
    return df


def _prerrequisitos(texto: str) -> list[str]:
    return [p.split(" - ")[0].strip() for p in texto.split(" | ") if p.strip()]


def _es(nombre: str, palabra: str) -> bool:
    return palabra in normalizar(nombre)


@dataclass
class Plan:
    carrera: str
    carrera_nombre: str
    reticula: str
    especialidad: str
    nombre_especialidad: str
    creditos_totales: int
    creditos_aprobados: int
    semestres: list[dict]                       # [{"semestre": 9, "materias": [...], "creditos": 24}]
    sin_ubicar: list[dict]
    cadena_critica: list[str]
    equivalencias: dict[str, str]               # clave del plan -> clave cursada que la cubre
    fuera_de_reticula: list[str]
    advertencias: list[str] = field(default_factory=list)

    @property
    def creditos_restantes(self) -> int:
        return self.creditos_totales - self.creditos_aprobados

    @property
    def semestre_egreso(self) -> int | None:
        return self.semestres[-1]["semestre"] if self.semestres and not self.sin_ubicar else None


def identificar_reticula(ret: pd.DataFrame, kardex: Kardex) -> tuple[str, str]:
    """Elige la (carrera, retícula) cuyas claves coinciden más con las del kardex."""
    claves = {m.clave for m in kardex.materias}
    conjuntos = ret.groupby(["carrera", "reticula"])["materia"].apply(set)
    puntajes = conjuntos.apply(lambda s: len(claves & s) / len(claves))
    mejor = puntajes.idxmax()
    if puntajes[mejor] < MIN_COINCIDENCIA_RETICULA:
        raise ValueError(
            f"Las materias del kardex no corresponden a ninguna retícula registrada "
            f"(mejor coincidencia: {mejor[0]} ret. {mejor[1]} con {puntajes[mejor]:.0%}).")
    return mejor


def identificar_especialidad(ret_car: pd.DataFrame, kardex: Kardex) -> tuple[str, str]:
    """Por nombre (texto del PDF) y, en empate o sin nombre, por materias cursadas."""
    esp = ret_car[ret_car.especialidad != ""]
    if esp.empty:
        return "", ""
    texto = normalizar(kardex.carrera_especialidad)
    claves = {m.clave for m in kardex.materias}
    candidatos = []
    for (cod, nombre), g in esp.groupby(["especialidad", "nombre_especialidad"]):
        por_nombre = normalizar(nombre) in texto
        cursadas = len(claves & set(g.materia))
        candidatos.append((por_nombre, cursadas, cod, nombre))
    candidatos.sort(reverse=True)
    por_nombre, cursadas, cod, nombre = candidatos[0]
    if not por_nombre and cursadas == 0:
        return "", ""
    return cod, nombre


def planificar(ret: pd.DataFrame, kardex: Kardex, *, semestre_inicio: int | None = None,
               max_semestres: int = MAX_SEMESTRES, creditos_max: int = CREDITOS_MAX_SEM) -> Plan:
    carrera, reticula = identificar_reticula(ret, kardex)
    ret_car = ret[(ret.carrera == carrera) & (ret.reticula == reticula)]
    esp_cod, esp_nombre = identificar_especialidad(ret_car, kardex)
    plan_df = ret_car[(ret_car.especialidad == "") | (ret_car.especialidad == esp_cod)]
    advertencias = list(kardex.advertencias)
    if not esp_cod and (ret_car.especialidad != "").any():
        advertencias.append("No se pudo identificar la especialidad; solo se planea el tronco común.")

    info = {r.materia: r for r in plan_df.itertuples()}
    aprobadas = kardex.claves_aprobadas & set(info)

    # Materias aprobadas de OTRA especialidad de la misma retícula (cambio de especialidad):
    # se suponen equivalentes a una pendiente del mismo semestre y créditos.
    otras = ret_car.set_index("materia")
    equivalencias: dict[str, str] = {}
    fuera = []
    for clave in sorted(kardex.claves_aprobadas - set(info)):
        if clave not in otras.index:
            fuera.append(clave)
            continue
        o = otras.loc[[clave]].iloc[0]
        for r in plan_df.itertuples():
            if (r.especialidad and r.materia not in aprobadas and r.materia not in equivalencias
                    and r.semestre_reticula == o.semestre_reticula and r.creditos_materia == o.creditos_materia):
                equivalencias[r.materia] = clave
                advertencias.append(f"Se supone que {clave} ({o.materia_nombre}) equivale a "
                                    f"{r.materia} ({r.materia_nombre}). Confírmalo en Servicios Escolares.")
                break
        else:
            fuera.append(clave)
    hechas = aprobadas | set(equivalencias)

    total = int(plan_df.creditos_materia.sum())
    acumulados = sum(info[c].creditos_materia for c in hechas)
    if kardex.creditos_reportados and kardex.creditos_reportados != acumulados:
        advertencias.append(f"El kardex reporta {kardex.creditos_reportados} créditos y la retícula reconoce "
                            f"{acumulados}; la diferencia viene de materias fuera de la retícula.")

    # Grafo de seriación de lo pendiente
    pendientes = [c for c in info if c not in hechas]
    G = nx.DiGraph()
    G.add_nodes_from(pendientes)
    externos = set()
    for c in pendientes:
        for p in _prerrequisitos(info[c].prerrequisitos):
            if p in hechas:
                continue
            if p in info:
                G.add_edge(p, c)
            else:
                externos.add(p)
    if externos:
        advertencias.append(f"Prerrequisitos fuera de la retícula del alumno (se ignoran): {sorted(externos)}")

    # Prioridad = longitud de la cadena que todavía depende de la materia
    cadena = {}
    for n in reversed(list(nx.topological_sort(G))):
        cadena[n] = 1 + max((cadena[s] for s in G.successors(n)), default=0)
    cadena_critica = nx.dag_longest_path(G) if G.number_of_nodes() else []

    servicio = next((c for c in info if _es(info[c].materia_nombre, "SERVICIO SOCIAL")), None)
    residencia = next((c for c in info if _es(info[c].materia_nombre, "RESIDENCIA")), None)
    complementarias = next((c for c in info if _es(info[c].materia_nombre, "ACTIVIDADES COMPLEMENTARIAS")), None)

    def permitida(c: str, hechas_antes: set[str], creditos_antes: int) -> bool:
        if any(p in G and p not in hechas_antes for p in G.predecessors(c)):
            return False
        if c == servicio and creditos_antes < PCT_SERVICIO_SOCIAL * total:
            return False
        if c == residencia:
            if creditos_antes < PCT_RESIDENCIA * total:
                return False
            if RESIDENCIA_DESPUES_DE_SERVICIO and servicio and servicio not in hechas_antes:
                return False
            if complementarias and complementarias not in hechas_antes:
                return False
        return True

    semestres = []
    restantes = set(pendientes)
    inicio = semestre_inicio or kardex.semestre
    for s in range(inicio, max_semestres + 1):
        if not restantes:
            break
        disponibles = sorted(
            (c for c in restantes if permitida(c, hechas, acumulados)),
            key=lambda c: (-cadena[c], info[c].semestre_reticula, -info[c].creditos_materia, c))
        carga, cr = [], 0
        for c in disponibles:
            if cr + info[c].creditos_materia <= creditos_max:
                carga.append(c)
                cr += info[c].creditos_materia
        if not carga:
            break
        semestres.append({
            "semestre": s,
            "creditos": cr,
            "materias": [{"clave": c, "nombre": info[c].materia_nombre,
                          "creditos": int(info[c].creditos_materia),
                          "semestre_reticula": int(info[c].semestre_reticula)} for c in carga],
        })
        if cr < CREDITOS_MIN_SEM and restantes - set(carga):
            advertencias.append(f"El semestre {s} queda con {cr} créditos (menos de la carga mínima de "
                                f"{CREDITOS_MIN_SEM}) por la seriación.")
        hechas |= set(carga)
        acumulados += cr
        restantes -= set(carga)

    sin_ubicar = [{"clave": c, "nombre": info[c].materia_nombre, "creditos": int(info[c].creditos_materia)}
                  for c in sorted(restantes)]
    if sin_ubicar:
        advertencias.append(f"No es posible terminar antes del semestre {max_semestres} con un máximo de "
                            f"{creditos_max} créditos por semestre.")

    return Plan(carrera, ret_car.carrera_nombre.iloc[0], reticula, esp_cod, esp_nombre, total,
                total - sum(info[c].creditos_materia for c in pendientes),
                semestres, sin_ubicar, cadena_critica, equivalencias, fuera, advertencias)


def plan_a_texto(plan: Plan, kardex: Kardex) -> str:
    """Resumen en texto plano que se le pasa al LLM como contexto."""
    lineas = [
        f"Carrera: {plan.carrera_nombre} ({plan.carrera}), retícula {plan.reticula}, plan {kardex.plan_estudios}",
        f"Especialidad: {plan.nombre_especialidad or 'no identificada'} ({plan.especialidad or '-'})",
        f"Semestre actual: {kardex.semestre}",
        f"Créditos aprobados: {plan.creditos_aprobados} de {plan.creditos_totales} "
        f"(faltan {plan.creditos_restantes})",
    ]
    reprobadas = sorted({m.clave for m in kardex.materias if not m.aprobada} - kardex.claves_aprobadas)
    if reprobadas:
        lineas.append(f"Materias reprobadas sin acreditar: {', '.join(reprobadas)}")
    if plan.cadena_critica:
        lineas.append("Cadena crítica (seriación más larga pendiente): " + " -> ".join(plan.cadena_critica))
    lineas.append("")
    lineas.append("RUTA CALCULADA:")
    for s in plan.semestres:
        lineas.append(f"Semestre {s['semestre']} ({s['creditos']} créditos):")
        for m in s["materias"]:
            lineas.append(f"  - {m['clave']} {m['nombre']} ({m['creditos']} cr)")
    if plan.sin_ubicar:
        lineas.append("Materias que NO alcanzan a ubicarse: " +
                      ", ".join(f"{m['clave']} {m['nombre']}" for m in plan.sin_ubicar))
    elif plan.semestres:
        lineas.append(f"Egreso estimado: al terminar el semestre {plan.semestre_egreso}")
    else:
        lineas.append("No quedan materias pendientes en la retícula.")
    if plan.advertencias:
        lineas.append("")
        lineas.append("ADVERTENCIAS:")
        lineas += [f"  - {a}" for a in plan.advertencias]
    return "\n".join(lineas)
