"""Perfiles de usuario del agente y sus escenarios críticos de uso."""
from __future__ import annotations

import re
from dataclasses import dataclass

from kardex import normalizar

AUTOMATICO = "Detectar automáticamente"


@dataclass(frozen=True)
class Perfil:
    clave: str
    nombre: str
    descripcion: str
    pistas: str                     # expresión regular sobre el texto normalizado (sin acentos, mayúsculas)
    escenarios: tuple[str, ...]


PERFILES = {p.clave: p for p in (
    Perfil("aspirante", "Aspirante", "Persona interesada en ingresar al ITT.",
           r"\b(ASPIRANTES?|FICHAS?|NUEVO INGRESO|ADMISION|QUIERO (ENTRAR|ESTUDIAR|INGRESAR)|"
           r"EXAMEN DE (ADMISION|INGRESO)|PREPARATORIA|BACHILLERATO|OFERTA EDUCATIVA|QUE CARRERAS|MAESTRIAS?|DOCTORADO)\b",
           ("¿Qué carreras de licenciatura ofrece el Tec de Tepic?",
            "¿Cuánto costó la ficha de nuevo ingreso 2026 y hasta cuándo se pagaba?",
            "¿Cuál es el objetivo de la carrera de Ingeniería en Sistemas Computacionales?")),
    Perfil("estudiante", "Estudiante", "Estudiante inscrito en el ITT.",
           r"\b(REINSCRIPCION|REINSCRIBIRME|KARDEX|MI SEMESTRE|RETICULA|SERVICIO SOCIAL|RESIDENCIAS?|"
           r"CREDITOS? COMPLEMENTARIOS?|ACTIVIDADES COMPLEMENTARIAS|REPROB\w*|CURSOS? DE VERANO|BECAS?|"
           r"SOY (ESTUDIANTE|ALUMN[OA])|MIS MATERIAS|TRASLADO|MOVILIDAD|CONVALIDACION)\b",
           ("¿Cuáles son los pasos para reinscribirme?",
            "¿Cómo se acreditan los créditos de actividades complementarias?",
            "¿Qué necesito para iniciar mi servicio social?")),
    Perfil("egresado", "Egresado", "Persona que terminó su plan de estudios en el ITT.",
           r"\b(EGRESAD[OA]S?|TITULACION|TITULARME|PROGRAMA DE RESCATE|TITULO|CEDULA|BOLSA DE TRABAJO|YA (TERMINE|EGRESE))\b",
           ("¿Qué requisitos hay para la titulación integral?",
            "¿Dónde puedo consultar la bolsa de trabajo?",
            "¿En qué consiste el Programa de Rescate de inglés?")),
    Perfil("docente", "Docente", "Profesorado y personal académico del ITT.",
           r"\b(DOCENTES?|PROFESOR[AE]?S?|MAESTR[OA]S?|PRODEP|ACADEMIAS?|MIS (GRUPOS|ALUMNOS)|"
           r"CAPTUR\w* (DE )?(LAS )?CALIFICACIONES|EVALUACION DOCENTE|PROYECTO INDIVIDUAL)\b",
           ("¿Cuándo es la captura de calificaciones de este semestre?",
            "¿Qué apoyos ofrece el PRODEP a los profesores?",
            "¿Qué funciones tienen las academias?")),
)}
OPCIONES = [(AUTOMATICO, AUTOMATICO)] + [(p.nombre, p.clave) for p in PERFILES.values()]


def detectar(texto: str) -> str | None:
    """Perfil con más pistas en el texto; None si no hay ninguna (no se adivina)."""
    t = normalizar(texto)
    puntos = {c: len(re.findall(p.pistas, t)) for c, p in PERFILES.items()}
    mejor = max(puntos, key=puntos.get)
    return mejor if puntos[mejor] else None
