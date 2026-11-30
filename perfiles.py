"""Perfil de usuario del agente y sus escenarios críticos de uso.

El asistente atiende solo a estudiantes inscritos en Ingeniería en Sistemas Computacionales,
así que hay un único perfil. detectar() se conserva: el agente lo usa para saber si una
pregunta trae vocabulario propio del ITT.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from kardex import normalizar

PERFIL = "estudiante"


@dataclass(frozen=True)
class Perfil:
    clave: str
    nombre: str
    descripcion: str
    pistas: str                     # expresión regular sobre el texto normalizado (sin acentos, mayúsculas)
    escenarios: tuple[str, ...]


PERFILES = {p.clave: p for p in (
    Perfil(PERFIL, "Estudiante de ISC",
           "Estudiante inscrito en Ingeniería en Sistemas Computacionales en el ITT.",
           r"\b(REINSCRIPCION|REINSCRIBIRME|KARDEX|MI SEMESTRE|RETICULA|SERVICIO SOCIAL|RESIDENCIAS?|"
           r"CREDITOS? COMPLEMENTARIOS?|ACTIVIDADES COMPLEMENTARIAS|REPROB\w*|CURSOS? DE VERANO|BECAS?|"
           r"SOY (ESTUDIANTE|ALUMN[OA])|MIS MATERIAS|TRASLADO|MOVILIDAD|CONVALIDACION|ESPECIALIDAD(ES)?|"
           r"TITULACION|TITULARME|PROGRAMA DE RESCATE|TOEFL|SISTEMAS COMPUTACIONALES)\b",
           ("¿Cuáles son los pasos para reinscribirme?",
            "¿Cómo se acreditan los créditos de actividades complementarias?",
            "¿Qué necesito para iniciar mi servicio social?",
            "¿Cuál es el objetivo de la carrera de Ingeniería en Sistemas Computacionales?")),
)}


def detectar(texto: str) -> str | None:
    """Perfil con más pistas en el texto; None si no hay ninguna (no se adivina)."""
    t = normalizar(texto)
    puntos = {c: len(re.findall(p.pistas, t)) for c, p in PERFILES.items()}
    mejor = max(puntos, key=puntos.get)
    return mejor if puntos[mejor] else None
