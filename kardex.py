"""
Lectura y validación del Kardex ("Seguimiento del alumno") del TecNM / IT Tepic en PDF.

El PDF NO se le pasa al modelo: se convierte aquí a datos estructurados (dataclasses)
y se valida. El LLM local (LM Studio) solo acepta texto, y además no es confiable
para sumar créditos o revisar seriaciones; eso se calcula en planificador.py.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf  # PyMuPDF

pymupdf.TOOLS.mupdf_display_errors(False)  # los PDFs dañados se reportan con KardexInvalido, no en consola

MAX_BYTES = 5 * 1024 * 1024      # 5 MB: el kardex real pesa ~450 KB
MAX_PAGINAS = 15
CALIF_MINIMA = 70                # calificación mínima aprobatoria TecNM

# Encabezados que debe tener un "Seguimiento del alumno" (comparados sin acentos y en mayúsculas)
MARCADORES = ["SEGUIMIENTO DEL ALUMNO", "NO. DE CONTROL", "PLAN DE ESTUDIOS",
              "SEMESTRE", "ESPECIALIDAD", "CLAVE", "CREDITOS", "CALIFICACION"]

RE_PERIODO = re.compile(r"\[([A-Z]{3,}(?:-[A-Z]{3,})?/\d{4})\]")
RE_MATERIA = re.compile(
    r"^(?P<no>\d{1,3})\s+(?P<clave>[A-Z0-9]{5,8})\s+(?P<nombre>.+?)\s+"
    r"(?P<cr>\d{1,2})\s+(?P<cal>\d{1,3})\s+(?P<ev>[A-Z]{2})\b\s*(?P<obs>.*)$"
)
RE_RESUMEN_SEM = re.compile(r"CREDITOS APROB\./CUR\.\s*(\d+)\s*/\s*(\d+)")
RE_CONTROL = re.compile(r"\b([A-Z]?\d{8,9})\b")
RE_PLAN = re.compile(r"\b([A-Z]{3,5}-\d{4}-\d{2,4})\b")
# El pie usa etiquetas en varias líneas; se tolera texto intermedio según cómo se lean las filas
RE_CRED_TOTAL = re.compile(r"CREDITOS\b.{0,40}?APROBADOS:?\s*(\d{1,3})\b", re.S)
RE_AVANCE = re.compile(r"PORCENTAJE\b.{0,60}?(\d{1,3}(?:\.\d+)?)\s*%", re.S)


class KardexInvalido(Exception):
    """El archivo no es un kardex válido o le falta información necesaria."""


@dataclass
class Materia:
    no: int
    clave: str
    nombre: str
    creditos: int
    calificacion: int
    evaluacion: str
    periodo: str
    observaciones: str = ""

    @property
    def aprobada(self) -> bool:
        return self.calificacion >= CALIF_MINIMA


@dataclass
class Kardex:
    no_control: str
    plan_estudios: str
    semestre: int
    carrera_especialidad: str            # texto tal cual del PDF: "Ing. En Sist. ... Desarrollo Full Stack"
    materias: list[Materia]
    creditos_reportados: int | None = None
    avance_reportado: float | None = None
    advertencias: list[str] = field(default_factory=list)

    @property
    def claves_aprobadas(self) -> set[str]:
        return {m.clave for m in self.materias if m.aprobada}

    @property
    def creditos_aprobados(self) -> int:
        # Si una materia se repitió, cuenta una sola vez la aprobada
        vistos, total = set(), 0
        for m in self.materias:
            if m.aprobada and m.clave not in vistos:
                vistos.add(m.clave)
                total += m.creditos
        return total


def normalizar(texto: str) -> str:
    """Mayúsculas, sin acentos y con espacios simples."""
    t = unicodedata.normalize("NFKD", texto)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).upper().strip()


def _filas_de_pagina(pagina, tolerancia: float = 3.0) -> list[str]:
    """Reconstruye las filas visuales de la tabla agrupando palabras por su altura (y)."""
    palabras = sorted(pagina.get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    filas: list[tuple[float, list]] = []
    for w in palabras:
        yc = (w[1] + w[3]) / 2
        if filas and abs(filas[-1][0] - yc) <= tolerancia:
            filas[-1][1].append(w)
        else:
            filas.append((yc, [w]))
    return [" ".join(w[4] for w in sorted(ws, key=lambda w: w[0])) for _, ws in filas]


def _abrir_pdf(ruta: str | Path) -> pymupdf.Document:
    ruta = Path(ruta)
    if not ruta.exists():
        raise KardexInvalido("No se recibió ningún archivo.")
    if ruta.suffix.lower() != ".pdf":
        raise KardexInvalido("El archivo debe ser un PDF.")
    tam = ruta.stat().st_size
    if tam == 0:
        raise KardexInvalido("El archivo está vacío.")
    if tam > MAX_BYTES:
        raise KardexInvalido(f"El archivo pesa {tam / 1e6:.1f} MB; el máximo es {MAX_BYTES / 1e6:.0f} MB.")
    with open(ruta, "rb") as f:
        if not f.read(1024).lstrip().startswith(b"%PDF"):
            raise KardexInvalido("El archivo tiene extensión .pdf pero su contenido no es un PDF.")
    try:
        doc = pymupdf.open(ruta)
    except Exception as e:
        raise KardexInvalido(f"El PDF está dañado o no se puede abrir ({e}).")
    if doc.needs_pass:
        raise KardexInvalido("El PDF está protegido con contraseña.")
    if not 1 <= doc.page_count <= MAX_PAGINAS:
        raise KardexInvalido(f"El PDF tiene {doc.page_count} páginas; un kardex tiene entre 1 y {MAX_PAGINAS}.")
    return doc


def leer_kardex(ruta: str | Path) -> Kardex:
    """Abre, valida y convierte el PDF del kardex. Lanza KardexInvalido con un mensaje para el usuario."""
    doc = _abrir_pdf(ruta)
    with doc:
        filas_raw = [f for p in doc for f in _filas_de_pagina(p)]
        texto_plano = normalizar("\n".join(p.get_text() for p in doc))

    filas = [normalizar(f) for f in filas_raw]
    texto = "\n".join(filas)

    # 1. Tiene texto (no es un escaneo / imagen)
    if len(texto) < 200:
        raise KardexInvalido("El PDF no contiene texto seleccionable (¿es un escaneo o una foto?). "
                             "Descarga el kardex directamente del sistema escolar.")

    # 2. Es un "Seguimiento del alumno" y no otro documento
    faltantes = [m for m in MARCADORES if m not in texto]
    if faltantes:
        pista = ""
        if "CONSTANCIA" in texto:
            pista = " Parece una constancia de estudios; se necesita el 'Seguimiento del alumno' (kardex)."
        raise KardexInvalido("El PDF no tiene el formato de kardex esperado. "
                             f"Faltan los encabezados: {', '.join(faltantes)}.{pista}")

    # 3. Datos del encabezado
    advertencias: list[str] = []
    i_ctrl = next(i for i, f in enumerate(filas) if "NO. DE CONTROL" in f)
    zona_ctrl = "\n".join(filas[i_ctrl:i_ctrl + 4])
    m_ctrl = RE_CONTROL.search(zona_ctrl.replace("NO. DE CONTROL", ""))
    m_plan = RE_PLAN.search(texto)

    semestre, carrera_esp = None, ""
    i_sem = next((i for i, f in enumerate(filas) if "SEMESTRE" in f and "ESPECIALIDAD" in f), None)
    if i_sem is not None and i_sem + 1 < len(filas):
        m_sem = re.match(r"^(\d{1,2})\s+(.*)$", filas[i_sem + 1])
        if m_sem:
            semestre, carrera_esp = int(m_sem.group(1)), m_sem.group(2)

    if not m_ctrl:
        raise KardexInvalido("No se encontró el número de control.")
    if not m_plan:
        raise KardexInvalido("No se encontró la clave del plan de estudios (ej. ISIC-2010-224).")
    if semestre is None or not 1 <= semestre <= 16:
        raise KardexInvalido("No se encontró el semestre actual del alumno.")

    # 4. Materias, agrupadas por periodo, verificando el resumen de cada periodo
    materias: list[Materia] = []
    periodo = None
    por_periodo: dict[str, list[Materia]] = {}
    for f in filas:
        if m := RE_PERIODO.search(f):
            periodo = m.group(1)
            continue
        if m := RE_RESUMEN_SEM.search(f):
            if periodo in por_periodo:
                ms = por_periodo[periodo]
                aprob = sum(x.creditos for x in ms if x.aprobada)
                cur = sum(x.creditos for x in ms)
                if (aprob, cur) != (int(m.group(1)), int(m.group(2))):
                    raise KardexInvalido(
                        f"Los créditos del periodo {periodo} no cuadran: el PDF dice "
                        f"{m.group(1)}/{m.group(2)} y las materias suman {aprob}/{cur}. "
                        "El archivo pudo haber sido modificado o leído incorrectamente.")
            continue
        if (m := RE_MATERIA.match(f)) and periodo:
            cr, cal = int(m["cr"]), int(m["cal"])
            if not (0 <= cr <= 20 and 0 <= cal <= 100):
                raise KardexInvalido(f"Renglón con valores imposibles: {filas_raw[filas.index(f)]}")
            mat = Materia(int(m["no"]), m["clave"], m["nombre"].strip(), cr, cal,
                          m["ev"], periodo, m["obs"].strip())
            materias.append(mat)
            por_periodo.setdefault(periodo, []).append(mat)

    if not materias:
        raise KardexInvalido("No se encontró ninguna materia en el kardex.")

    # 5. Numeración continua (1..N): detecta renglones que no se pudieron leer
    numeros = [m.no for m in materias]
    esperados = set(range(1, max(numeros) + 1))
    if faltan := sorted(esperados - set(numeros)):
        raise KardexInvalido(f"No se pudieron leer los renglones {faltan} del kardex.")

    kardex = Kardex(m_ctrl.group(1), m_plan.group(1), semestre, carrera_esp, materias,
                    advertencias=advertencias)

    # 6. Totales del pie: obligatorios (si faltan, el PDF está incompleto: le faltan páginas
    #    o el archivo se cortó) y deben coincidir con lo calculado
    m = RE_CRED_TOTAL.search(texto_plano) or RE_CRED_TOTAL.search(texto)
    if not m:
        raise KardexInvalido("El kardex está incompleto: no se encontró el pie con el total de "
                             "créditos aprobados (¿faltan páginas o el archivo está dañado?).")
    kardex.creditos_reportados = int(m.group(1))
    if kardex.creditos_reportados != kardex.creditos_aprobados:
        raise KardexInvalido(
            f"El total de créditos aprobados del PDF ({kardex.creditos_reportados}) no coincide "
            f"con la suma de las materias ({kardex.creditos_aprobados}).")
    if m := (RE_AVANCE.search(texto_plano) or RE_AVANCE.search(texto)):
        kardex.avance_reportado = float(m.group(1))

    return kardex
