"""
Textos de la guía y del plan en Markdown.

Se arman sin el modelo: aparecen al instante y no pueden contradecir el plan calculado.
"""
from __future__ import annotations

import re

from kardex import Kardex, normalizar
from planificador import PCT_RESIDENCIA, PCT_SERVICIO_SOCIAL, Dictamen, Plan

_SIGLAS = {"nosql": "NoSQL", "sql": "SQL", "web": "Web", "ti": "TI", "cnc": "CNC", "plc": "PLC", "cad": "CAD"}
_MENORES = {"de", "del", "la", "las", "el", "los", "y", "e", "en", "a", "para", "por", "con", "al"}


def legible(nombre: str) -> str:
    """«LENGUAJES Y AUTOMATAS II» -> «Lenguajes y Automatas II» (los nombres vienen en mayúsculas)."""
    if nombre != nombre.upper():
        return nombre
    palabras = []
    for i, p in enumerate(nombre.split()):
        if re.fullmatch(r"[IVX]+", p):
            palabras.append(p)
        elif p.lower() in _SIGLAS:
            palabras.append(_SIGLAS[p.lower()])
        elif i and p.lower() in _MENORES:
            palabras.append(p.lower())
        else:
            palabras.append(p.capitalize())
    return " ".join(palabras)


def _lista(nombres: list[str]) -> str:
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def resumen_para_modelo(plan: Plan, kardex: Kardex) -> str:
    """Lo mínimo para redactar recomendaciones; con nombres y no claves, que es como se le habla al alumno."""
    lineas = [f"Avance: {plan.creditos_aprobados} de {plan.creditos_totales} créditos."]
    nombres = {m.clave: legible(m.nombre) for m in kardex.materias}
    nombres |= {m["clave"]: legible(m["nombre"]) for s in plan.semestres for m in s["materias"]}
    reprobadas = sorted({m.clave for m in kardex.materias if not m.aprobada} - kardex.claves_aprobadas)
    if reprobadas:
        lineas.append("Materias reprobadas por acreditar: " + _lista([nombres[c] for c in reprobadas]) + ".")
    if len(plan.cadena_critica) > 1:
        lineas.append("Deben cursarse en este orden: " + ", luego ".join(nombres.get(c, c) for c in plan.cadena_critica) + ".")
    for s in plan.semestres:
        lineas.append(f"Semestre {s['semestre']} ({s['creditos']} créditos): "
                      + _lista([legible(m["nombre"]) for m in s["materias"]]) + ".")
    if plan.semestre_egreso:
        lineas.append(f"Egreso estimado: semestre {plan.semestre_egreso}.")
    if plan.sin_ubicar:
        lineas.append("Sin ubicar: " + _lista([legible(m["nombre"]) for m in plan.sin_ubicar]) + ".")
    return "\n".join(lineas)


def resumen_alumno(plan: Plan, kardex: Kardex) -> str:
    """Datos del kardex en pocas líneas, para acompañar cualquier pregunta personal.

    Es la versión corta de plan_a_texto: cabe en el prompt sin desplazar a los documentos
    oficiales, que siguen siendo la fuente de los trámites. A propósito no repite los
    porcentajes de servicio social ni de residencia: esos los dicen los documentos.
    """
    avance = 100 * plan.creditos_aprobados / plan.creditos_totales if plan.creditos_totales else 0
    lineas = [f"Carrera: {plan.carrera_nombre}, retícula {plan.reticula}, plan {kardex.plan_estudios}.",
              f"Especialidad: {plan.nombre_especialidad or 'no identificada'}.",
              f"Semestre actual: {kardex.semestre}.",
              f"Créditos acreditados: {plan.creditos_aprobados} de {plan.creditos_totales} "
              f"({avance:.0f} %); le faltan {plan.creditos_restantes}."]
    reprobadas = sorted({m.clave for m in kardex.materias if not m.aprobada} - kardex.claves_aprobadas)
    if reprobadas:
        por_clave = {m.clave: legible(m.nombre) for m in kardex.materias}
        lineas.append("Materias reprobadas sin acreditar: " + _lista([por_clave[c] for c in reprobadas]) + ".")
    if plan.semestres:
        s = plan.semestres[0]
        lineas.append(f"Lo que le toca en el semestre {s['semestre']} según su ruta ({s['creditos']} créditos): "
                      + _lista([legible(m["nombre"]) for m in s["materias"]]) + ".")
    if len(plan.cadena_critica) > 1:
        # cadena_critica trae claves; el alumno las conoce por nombre
        nombres = {m["clave"]: legible(m["nombre"]) for s in plan.semestres for m in s["materias"]}
        nombres |= {m["clave"]: legible(m["nombre"]) for m in plan.sin_ubicar}
        lineas.append("Materias prioritarias por seriación: "
                      + ", luego ".join(nombres.get(c, c) for c in plan.cadena_critica[:3]) + ".")
    if plan.semestre_egreso:
        lineas.append(f"Egreso estimado: al terminar el semestre {plan.semestre_egreso}.")
    elif plan.sin_ubicar:
        lineas.append(f"Con los límites elegidos no alcanza a ubicar {len(plan.sin_ubicar)} materias.")
    else:
        lineas.append("Ya no le quedan materias pendientes en la retícula.")
    return "\n".join(lineas)


def dictamen_a_texto(d: Dictamen) -> str:
    """El dictamen de «¿puedo tomar X?» en texto plano: es lo único que el modelo puede usar.

    Va en tercera persona porque el modelo le habla de «tú» a la persona y conviene que no copie
    estas frases tal cual. Las conclusiones van sin etiqueta: con un «DICTAMEN:» delante, el modelo
    repetía la palabra en la respuesta.
    """
    nombre = legible(d.nombre)
    lineas = [f"CONSULTA: si la persona puede inscribir «{nombre}» el próximo semestre.",
              f"Materia: {nombre} ({d.clave}), {d.creditos} créditos, "
              f"semestre {d.semestre_reticula} de la retícula."]
    if d.estado == "otra_especialidad":
        lineas.append(f"Esa materia es de la especialidad «{d.especialidad_materia}», que no es la "
                      "del alumno, así que no le cuenta para su plan ni la puede inscribir.")
        return "\n".join(lineas)
    if d.estado == "aprobada":
        cal = f" con {d.calificacion}" if d.calificacion is not None else ""
        lineas.append(f"Ya la tiene acreditada{cal}; no necesita volver a inscribirla.")
        if d.equivalente:
            lineas.append(f"Se le reconoció por equivalencia con la clave {d.equivalente}; "
                          "conviene que lo confirme en Servicios Escolares.")
        return "\n".join(lineas)
    if d.calificacion is not None:
        lineas.append(f"Ya la cursó y la reprobó con {d.calificacion}, así que le toca repetirla.")
    if d.estado == "disponible":
        lineas.append("SÍ puede inscribirla: cumple todos los prerrequisitos de la retícula.")
    else:
        lineas.append("NO puede inscribirla todavía.")
        if d.faltantes:
            lineas.append("Le faltan estos prerrequisitos: " + _lista([legible(n) for _, n in d.faltantes]) + ".")
        if d.nota_requisito:
            lineas.append(d.nota_requisito)
    if d.semestre_plan:
        lineas.append(f"La ruta calculada con su kardex la ubica en el semestre {d.semestre_plan}.")
    return "\n".join(lineas)


def guia_markdown(plan: Plan, kardex: Kardex) -> str:
    avance = 100 * plan.creditos_aprobados / plan.creditos_totales if plan.creditos_totales else 0
    if not plan.semestres and not plan.sin_ubicar:
        return ("## ¡Felicidades!\n\nYa no quedan materias pendientes en tu retícula. El siguiente paso es tu "
                "titulación: pregunta en el asistente por los requisitos.")

    nombres = {m["clave"]: legible(m["nombre"]) for s in plan.semestres for m in s["materias"]}
    nombres |= {m["clave"]: legible(m["nombre"]) for m in plan.sin_ubicar}
    partes = ["## Tu situación",
              f"Llevas **{plan.creditos_aprobados} de {plan.creditos_totales} créditos** ({avance:.0f} %) y te faltan "
              f"**{plan.creditos_restantes}**."]
    if plan.semestre_egreso:
        n = len(plan.semestres)
        partes.append(f"Si sigues esta ruta, terminas en **{_plural(n, 'semestre', 'semestres')}**, al concluir el "
                      f"**semestre {plan.semestre_egreso}**.")
    elif plan.sin_ubicar:
        partes.append(f"Con los límites elegidos, **no alcanzas a ubicar {_plural(len(plan.sin_ubicar), 'materia', 'materias')}**. "
                      "Prueba con más créditos por semestre o un semestre límite mayor.")

    reprobadas = sorted({m.clave for m in kardex.materias if not m.aprobada} - kardex.claves_aprobadas)
    if reprobadas:
        por_clave = {m.clave: legible(m.nombre) for m in kardex.materias}
        partes += ["## Atiende primero",
                   "Tienes materias reprobadas sin acreditar:\n\n"
                   + "\n".join(f"- **{por_clave[c]}** ({c})" for c in reprobadas)]

    partes.append("## Tu ruta paso a paso")
    criticas = set(plan.cadena_critica) if len(plan.cadena_critica) > 1 else set()
    for s in plan.semestres:
        lineas = [f"### Semestre {s['semestre']}",
                  f"{_plural(len(s['materias']), 'materia', 'materias')} · {s['creditos']} créditos\n"]
        for m in s["materias"]:
            nota = ""
            if "SERVICIO SOCIAL" in normalizar(m["nombre"]):
                nota = f" — requiere {PCT_SERVICIO_SOCIAL:.0%} de los créditos"
            elif "RESIDENCIA" in normalizar(m["nombre"]):
                nota = f" — requiere {PCT_RESIDENCIA:.0%} de los créditos y el servicio social terminado"
            elif m["clave"] in criticas:
                nota = " — **prioritaria**"
            lineas.append(f"- {legible(m['nombre'])} ({m['creditos']} cr.){nota}")
        partes.append("\n".join(lineas))
    if plan.sin_ubicar:
        partes += ["### Sin ubicar", "\n".join(f"- {legible(m['nombre'])} ({m['clave']})" for m in plan.sin_ubicar)]

    partes.append("## Por qué este orden")
    razones = []
    if criticas:
        cadena = " → ".join(nombres.get(c, c) for c in plan.cadena_critica)
        razones.append(f"**Seriación más larga:** {cadena}. Si reprobaras una, se recorren las siguientes; "
                       "por eso se marcan como prioritarias.")
    razones.append("**Carga:** se acomodan tantas materias como permite tu máximo de créditos por semestre.")
    partes.append("\n".join(f"- {r}" for r in razones))

    if plan.advertencias:
        partes += ["## Revisa antes de inscribirte", "\n".join(f"- {a}" for a in plan.advertencias)]
    return "\n\n".join(partes)


def plan_markdown(plan: Plan) -> str:
    if not plan.semestres and not plan.sin_ubicar:
        return "No quedan materias pendientes en la retícula."
    partes = []
    for s in plan.semestres:
        filas = "\n".join(f"| {m['clave']} | {legible(m['nombre'])} | {m['creditos']} | {m['semestre_reticula']} |"
                          for m in s["materias"])
        partes.append(f"### Semestre {s['semestre']} — {s['creditos']} créditos\n"
                      f"| Clave | Materia | Créditos | Sem. retícula |\n|---|---|---|---|\n{filas}")
    if plan.sin_ubicar:
        partes.append("### Sin ubicar\n"
                      + "\n".join(f"- {m['clave']} {legible(m['nombre'])}" for m in plan.sin_ubicar))
    return "\n\n".join(partes)
