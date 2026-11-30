"""
Recolecta la información oficial del IT Tepic y la guarda en datos/conocimiento.json.

Se ejecuta a mano (python conocimiento.py) cuando se quiera actualizar la información.
La aplicación solo lee el archivo: así arranca rápido y funciona sin internet.

El asistente solo atiende a estudiantes de Ingeniería en Sistemas Computacionales, así que
se guarda únicamente lo que les sirve (ver en_alcance). Para aplicar ese alcance al archivo
actual sin volver a descargar nada: python conocimiento.py --depurar
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import quote

import pymupdf
import requests
from bs4 import BeautifulSoup

SALIDA = Path(__file__).parent / "datos" / "conocimiento.json"
SITIO = "https://www.tepic.tecnm.mx"
ARCHIVOS = "https://st03.tepic.tecnm.mx"
TAM_FRAGMENTO = 900
TRASLAPE = 120

# (perfil, título, ruta). Solo lo que le sirve a un estudiante inscrito en ISC.
PAGINAS = [
    ("estudiante", "Información para estudiantes", "/estudiantes"),
    ("estudiante", "Becas del Gobierno Federal", "/estudiantes/becas/gobierno-federal"),
    ("estudiante", "Seguro escolar", "/estudiantes/seguroEscolar"),
    ("estudiante", "Vinculación: servicio social y residencias", "/vinculacion"),
    ("estudiante", "TOEFL ITP", "/vinculacion/toefl"),
    ("general", "Directorio", "/tecnologico/directorio"),
    # Objetivo, perfil de egreso y especialidades de la carrera (escolarizada)
    ("estudiante", "Carrera: Ingeniería en Sistemas Computacionales",
     "/ofertaeducativa/licenciatura/ingenieria-en-sistemas-computacionales"),
]
CARRERA_TITULO = "Carrera: Ingeniería en Sistemas Computacionales"
# Capítulos del manual dirigidos al personal (educación a distancia, academias, investigación
# educativa, comité académico): no responden dudas de un estudiante.
CAPITULOS_EXCLUIDOS = re.compile(r"Capítulo (16|18|20|21)\.")
TITULOS_EXCLUIDOS = {"Información para egresados", "Bolsa de trabajo"}

# Fin de vigencia que publica cada aviso del sitio. El agente la compara con la fecha actual
# para advertir que una convocatoria ya concluyó (el modelo se equivoca comparando fechas).
VIGENCIAS = {
    "(aviso 312)": "2026-02-13", "(aviso 313)": "2026-09-11", "(aviso 320)": "2026-07-31",
    "(aviso 322)": "2026-12-11", "(aviso 323)": "2026-12-11", "(aviso 324)": "2026-12-11",
    "(aviso 325)": "2026-08-28", "(aviso 327)": "2027-01-18",
}
PDFS = [
    ("estudiante", "Convocatoria de reinscripción agosto-diciembre 2026 (aviso 325)",
     "/avisos_pdf/2026/07/325/Convocatoria-Reinscripción-AGOSTO-2026.pdf"),
    ("estudiante", "Convocatoria de cursos de verano 2026 (aviso 320)",
     "/avisos_pdf/2026/05/320/Convocatoria_Verano_2026.pdf"),
    ("estudiante", "Convocatoria de cursos de inglés agosto-diciembre 2026 (aviso 322)",
     "/avisos_pdf/2026/07/322/Convocatoria_cursos_Inglés_20263.pdf"),
    # El inglés es requisito de titulación: estos avisos también son para estudiantes
    ("estudiante", "Convocatoria examen TOEFL-ITP agosto-diciembre 2026 (aviso 324)",
     "/avisos_pdf/2026/07/324/Convocatoria_examen_Inglés__TOEFLITP_20263.pdf"),
    ("estudiante", "Programa de Rescate de inglés agosto-diciembre 2026 (aviso 323)",
     "/avisos_pdf/2026/07/323/Convocatoria_examen_Inglés__Programa_de_Rescate_20263_.pdf"),
]
MANUAL = "/TPC/normativos/2016/Manual-de-Lineamientos-TecNM.pdf"
CALENDARIO = ("Calendario escolar agosto-diciembre 2026 (aviso 327)",
              "/avisos_pdf/2026/08/327/ITTEPIC-AC-PO-002-01_CALENDARIO_ESCOLAR_AGOSTO_DICIEMBRE_2026.pdf")
MESES = ("ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE",
         "OCTUBRE", "NOVIEMBRE", "DICIEMBRE")


def limpiar(texto: str) -> str:
    texto = re.sub(r"[​‌‍﻿]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def descargar(url: str) -> bytes:
    r = requests.get(quote(url, safe=":/?=&%"), timeout=40, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    time.sleep(0.2)
    return r.content


def texto_pagina(html: bytes) -> str:
    sopa = BeautifulSoup(html, "html.parser")
    for etiqueta in sopa(["script", "style", "nav", "header", "footer", "noscript"]):
        etiqueta.decompose()
    texto = limpiar(sopa.get_text(" "))
    return re.split(r"Av\. Tecnológico # 2595", texto)[0].strip()


def fragmentar(texto: str) -> list[str]:
    """Corta por palabras con traslape; los documentos cortos quedan enteros."""
    partes, inicio = [], 0
    while inicio < len(texto):
        fin = min(inicio + TAM_FRAGMENTO, len(texto))
        if fin < len(texto):
            corte = max(texto.rfind(". ", inicio + TAM_FRAGMENTO // 2, fin),
                        texto.rfind(" ", inicio + TAM_FRAGMENTO - 60, fin))
            fin = corte + 1 if corte > inicio else fin
        partes.append(texto[inicio:fin].strip())
        if fin >= len(texto):
            break
        inicio = fin - TRASLAPE
        inicio = texto.find(" ", inicio) + 1
    return [p for p in partes if len(p) > 60]


def filas_calendario(pdf: bytes) -> list[str]:
    """Une cada fecha con su actividad; en el texto plano del PDF vienen en columnas separadas."""
    filas, mes = [], "AGOSTO"
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        for pagina in doc:
            for tabla in pagina.find_tables().tables:
                for fila in tabla.extract():
                    celdas = [limpiar(c or "") for c in fila]
                    llenas = [c for c in celdas if c]
                    if len(llenas) == 1 and llenas[0].upper().split()[0] in MESES:
                        mes = llenas[0].upper().split()[0]
                    elif len(llenas) >= 3 and llenas[0].isdigit():
                        # En esta tabla la actividad va antes que la fecha
                        filas.append((mes, llenas[-1], " ".join(llenas[1:-1])))
    con_mes = re.compile("|".join(MESES), re.I)
    return [f"{fecha}: {actividad}" if con_mes.search(fecha)
            else f"{fecha} de {mes.lower()} de {2027 if mes == 'ENERO' else 2026}: {actividad}"
            for mes, fecha, actividad in filas]


def capitulos_manual(pdf: bytes) -> list[tuple[str, str]]:
    """Separa el manual por capítulo para que cada fragmento diga a qué lineamiento pertenece."""
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        # Las páginas con líneas de puntos son el índice: repiten los títulos y desplazan al contenido
        paginas = [t for t in (limpiar(p.get_text()) for p in doc) if t.count("....") < 5]
    capitulos: dict[str, list[str]] = {}
    actual = None
    for texto in paginas:
        partes = re.split(r"(CAPÍTULO \d+\.? ?LINEAMIENTOS? [^.a-z0-9]{8,140}?)(?=\d+\.1 )", texto)
        if len(partes) > 1:
            if actual:
                capitulos[actual].append(partes[0])
            for encabezado, cuerpo in zip(partes[1::2], partes[2::2]):
                actual = limpiar(encabezado).capitalize().replace("tecnm", "TecNM")
                capitulos.setdefault(actual, []).append(cuerpo)
        elif actual:
            # Tras el último capítulo siguen los anexos: formatos en blanco que no responden nada
            if "Capítulo 21" in actual and len(capitulos[actual]) >= 5:
                break
            capitulos[actual].append(texto)
    return [(t, " ".join(c)) for t, c in capitulos.items()]


def recolectar() -> list[dict]:
    docs: list[dict] = []

    def agregar(perfil: str, titulo: str, url: str, texto: str) -> None:
        docs.extend({"perfil": perfil, "titulo": titulo, "fuente": url, "texto": t} for t in fragmentar(texto))

    agregar("general", "Contacto del IT Tepic", f"{SITIO}/tecnologico/directorio",
            "Contacto del Instituto Tecnológico de Tepic (ITT). Dirección: Avenida Tecnológico #2595, colonia Lagos "
            "del Country, Tepic, Nayarit, México, C.P. 63175. Teléfono del conmutador: (311) 211 94 00. "
            "Correo: info@ittepic.edu.mx.")
    for perfil, titulo, ruta in PAGINAS:
        try:
            agregar(perfil, titulo, SITIO + ruta, texto_pagina(descargar(SITIO + ruta)))
        except requests.RequestException as e:
            print("Omitida:", ruta, e, file=sys.stderr)
    for perfil, titulo, ruta in PDFS:
        try:
            with pymupdf.open(stream=descargar(ARCHIVOS + ruta), filetype="pdf") as doc:
                agregar(perfil, titulo, ARCHIVOS + ruta, limpiar(" ".join(p.get_text() for p in doc)))
        except requests.RequestException as e:
            print("Omitido:", ruta, e, file=sys.stderr)
    try:
        for capitulo, texto in capitulos_manual(descargar(ARCHIVOS + MANUAL)):
            agregar("general", f"Manual de Lineamientos del TecNM. {capitulo}", ARCHIVOS + MANUAL, texto)
    except requests.RequestException as e:
        print("Omitido:", MANUAL, e, file=sys.stderr)
    titulo, ruta = CALENDARIO
    try:
        filas = filas_calendario(descargar(ARCHIVOS + ruta))
        for i in range(0, len(filas), 8):
            docs.append({"perfil": "general", "titulo": titulo, "fuente": ARCHIVOS + ruta,
                         "texto": " | ".join(filas[i:i + 8])})
    except requests.RequestException as e:
        print("Omitido:", ruta, e, file=sys.stderr)
    for d in docs:
        for aviso, fin in VIGENCIAS.items():
            if aviso in d["titulo"]:
                d["vigencia"] = fin
    return depurar(docs)


def en_alcance(doc: dict) -> dict | None:
    """El fragmento ajustado al alcance (solo estudiantes de ISC), o None si no le sirve a nadie aquí."""
    titulo = doc["titulo"]
    if titulo == CARRERA_TITULO:
        return {**doc, "perfil": "estudiante"}
    if (titulo.startswith("Carrera:") or doc["perfil"] == "aspirante" or titulo in TITULOS_EXCLUIDOS
            or CAPITULOS_EXCLUIDOS.search(titulo)):
        return None
    if doc["perfil"] == "egresado":
        return {**doc, "perfil": "estudiante"}
    return doc


def depurar(docs: list[dict]) -> list[dict]:
    return [d for d in map(en_alcance, docs) if d]


def guardar(documentos: list[dict], actualizado: str) -> None:
    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text(json.dumps({"actualizado": actualizado, "documentos": documentos},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(documentos)} fragmentos guardados en {SALIDA}")


if __name__ == "__main__":
    if "--depurar" in sys.argv:
        # Aplica el alcance al archivo actual sin descargar nada; conserva su fecha de actualización
        datos = json.loads(SALIDA.read_text(encoding="utf-8"))
        antes = len(datos["documentos"])
        guardar(depurar(datos["documentos"]), datos["actualizado"])
        print(f"Se descartaron {antes - len(depurar(datos['documentos']))} fragmentos fuera del alcance.")
        sys.exit()
    documentos = recolectar()
    if len(documentos) < 100:
        sys.exit("Se recuperó muy poca información; se conserva el archivo anterior.")
    guardar(documentos, date.today().isoformat())
