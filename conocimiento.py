"""
Recolecta la información oficial del IT Tepic y la guarda en datos/conocimiento.json.

Se ejecuta a mano (python conocimiento.py) cuando se quiera actualizar la información.
La aplicación solo lee el archivo: así arranca rápido y funciona sin internet.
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

# (perfil, título, ruta)
PAGINAS = [
    ("aspirante", "Información para aspirantes", "/aspirantes"),
    ("aspirante", "Convocatoria de licenciatura", "/aspirantes/licenciatura"),
    ("aspirante", "Maestría en Ciencias en Alimentos", "/aspirantes/maestria"),
    ("aspirante", "Maestría en Vivienda y Entorno Habitable", "/aspirantes/maestria-mveh"),
    ("aspirante", "Doctorado en Ciencias en Alimentos", "/aspirantes/doctorado"),
    ("aspirante", "Oferta educativa", "/ofertaeducativa"),
    ("estudiante", "Información para estudiantes", "/estudiantes"),
    ("estudiante", "Becas del Gobierno Federal", "/estudiantes/becas/gobierno-federal"),
    ("estudiante", "Seguro escolar", "/estudiantes/seguroEscolar"),
    ("estudiante", "Vinculación: servicio social y residencias", "/vinculacion"),
    ("estudiante", "TOEFL ITP", "/vinculacion/toefl"),
    ("egresado", "Información para egresados", "/egresados"),
    ("egresado", "Bolsa de trabajo", "/vinculacion/bolsaTrabajo"),
    ("docente", "Información para personal", "/personal"),
    ("docente", "PRODEP", "/personal/prodep"),
    ("general", "Directorio", "/tecnologico/directorio"),
]
CARRERAS = {
    "Ingeniería en Sistemas Computacionales": "ingenieria-en-sistemas-computacionales",
    "Ingeniería Civil": "ingenieria-civil",
    "Ingeniería Bioquímica": "ingenieria-bioquimica",
    "Ingeniería Eléctrica": "ingenieria-electrica",
    "Arquitectura": "arquitectura",
    "Ingeniería en Gestión Empresarial": "ingenieria-en-gestion-empresarial",
    "Ingeniería Industrial": "ingenieria-industrial",
    "Ingeniería Química": "ingenieria-quimica",
    "Licenciatura en Administración": "licenciatura-en-administracion",
    "Ingeniería en Gestión Empresarial (no escolarizada)": "ingenieria-en-gestion-empresarial/ne",
    "Ingeniería en Sistemas Computacionales (TecNM Virtual)":
        "ingenieria-en-sistemas-computacionales-tecnm-virtual/ne",
    "Ingeniería Industrial (TecNM Virtual)": "ingenieria-industrial-tecnm-virtual/ne",
}
PAGINAS += [("aspirante", f"Carrera: {n}", f"/ofertaeducativa/licenciatura/{r}") for n, r in CARRERAS.items()]

# Fin de vigencia que publica cada aviso del sitio. El agente la compara con la fecha actual
# para advertir que una convocatoria ya concluyó (el modelo se equivoca comparando fechas).
VIGENCIAS = {
    "(aviso 312)": "2026-02-13", "(aviso 313)": "2026-09-11", "(aviso 320)": "2026-07-31",
    "(aviso 322)": "2026-12-11", "(aviso 323)": "2026-12-11", "(aviso 324)": "2026-12-11",
    "(aviso 325)": "2026-08-28", "(aviso 327)": "2027-01-18",
}
PDFS = [
    ("aspirante", "Convocatoria de nuevo ingreso a licenciatura 2026 (aviso 313)",
     "/avisos_pdf/2026/02/313/2026_I.T._TEPIC_CONVOCAT._NUEVO_INGRESO.pdf"),
    ("aspirante", "Convocatoria Maestría en Vivienda (MVEH) 2026 (aviso 312)",
     "/avisos_pdf/2026/01/312/Convocatoria_MVEH.pdf"),
    ("estudiante", "Convocatoria de reinscripción agosto-diciembre 2026 (aviso 325)",
     "/avisos_pdf/2026/07/325/Convocatoria-Reinscripción-AGOSTO-2026.pdf"),
    ("estudiante", "Convocatoria de cursos de verano 2026 (aviso 320)",
     "/avisos_pdf/2026/05/320/Convocatoria_Verano_2026.pdf"),
    ("estudiante", "Convocatoria de cursos de inglés agosto-diciembre 2026 (aviso 322)",
     "/avisos_pdf/2026/07/322/Convocatoria_cursos_Inglés_20263.pdf"),
    ("egresado", "Convocatoria examen TOEFL-ITP agosto-diciembre 2026 (aviso 324)",
     "/avisos_pdf/2026/07/324/Convocatoria_examen_Inglés__TOEFLITP_20263.pdf"),
    ("egresado", "Programa de Rescate de inglés agosto-diciembre 2026 (aviso 323)",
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
    return docs


if __name__ == "__main__":
    documentos = recolectar()
    if len(documentos) < 100:
        sys.exit("Se recuperó muy poca información; se conserva el archivo anterior.")
    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text(json.dumps({"actualizado": date.today().isoformat(), "documentos": documentos},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(documentos)} fragmentos guardados en {SALIDA}")
