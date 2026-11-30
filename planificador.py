"""
Cruza el kardex con la retícula (CSV de todas las carreras) y calcula una ruta
semestre por semestre respetando seriación, créditos y reglas de servicio social / residencia.

Todo aquí es determinista: el LLM solo redacta la guía a partir de este resultado.
"""
from __future__ import annotations

import re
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

# ---- Alcance: el asistente solo atiende Ingeniería en Sistemas Computacionales (escolarizada) ----
CARRERA_ISC = "L05"
PREFIJO_PLAN_ISC = "ISIC-"
NOMBRE_CARRERA = "Ingeniería en Sistemas Computacionales"


def cargar_reticulas(ruta_csv, carrera: str | None = CARRERA_ISC) -> pd.DataFrame:
    """Lee el CSV de retículas. Por defecto solo ISC; carrera=None carga todas (lo usan las pruebas)."""
    df = pd.read_csv(ruta_csv, dtype=str).fillna("")
    if carrera:
        df = df[df.carrera == carrera].reset_index(drop=True)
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
    seriacion_ignorada: list[tuple[str, str]] = field(default_factory=list)   # (prerrequisito, materia) circulares

    @property
    def creditos_restantes(self) -> int:
        return self.creditos_totales - self.creditos_aprobados

    @property
    def semestre_egreso(self) -> int | None:
        return self.semestres[-1]["semestre"] if self.semestres and not self.sin_ubicar else None


def _puntajes_reticula(ret: pd.DataFrame, kardex: Kardex) -> pd.Series:
    """Fracción de las claves del kardex que cubre cada (carrera, retícula)."""
    claves = {m.clave for m in kardex.materias}
    conjuntos = ret.groupby(["carrera", "reticula"])["materia"].apply(set)
    return conjuntos.apply(lambda s: len(claves & s) / len(claves))


def identificar_reticula(ret: pd.DataFrame, kardex: Kardex) -> tuple[str, str]:
    """Elige la (carrera, retícula) cuyas claves coinciden más con las del kardex."""
    fuera_de_alcance = (f"Este asistente solo atiende {NOMBRE_CARRERA}; tu kardex es del plan "
                        f"{kardex.plan_estudios}. Consulta tu ruta en Servicios Escolares o con tu coordinación.")
    if not kardex.plan_estudios.upper().startswith(PREFIJO_PLAN_ISC):
        raise ValueError(fuera_de_alcance)
    puntajes = _puntajes_reticula(ret, kardex)
    mejor = puntajes.idxmax()
    if puntajes[mejor] < MIN_COINCIDENCIA_RETICULA:
        raise ValueError(
            f"Las materias del kardex no coinciden con ninguna retícula de {NOMBRE_CARRERA} "
            f"registrada (mejor coincidencia: retícula {mejor[1]} con {puntajes[mejor]:.0%}).")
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
    # Hay carreras con las mismas claves (escolarizada y no escolarizada): no se pueden distinguir
    puntajes = _puntajes_reticula(ret, kardex)
    if otras := [f"{c} ret. {r}" for c, r in puntajes[puntajes == puntajes.max()].index
                 if (c, r) != (carrera, reticula)]:
        advertencias.append(f"Las materias del kardex coinciden igual con {', '.join(otras)}; se planeó con "
                            f"{carrera} ret. {reticula}. Confírmalo en Servicios Escolares.")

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

    # Varias retículas del CSV se piden a sí mismas en círculo (Eléctrica, Mecatrónica,
    # Administración ret. 2). Sin romper el ciclo no se puede ordenar la seriación, y tal como
    # está escrito ninguna de las dos materias podría cursarse nunca.
    seriacion_ignorada: list[tuple[str, str]] = []
    while True:
        try:
            ciclo = nx.find_cycle(G, orientation="original")
        except nx.NetworkXNoCycle:
            break
        u, v, *_ = ciclo[-1]
        G.remove_edge(u, v)
        seriacion_ignorada.append((u, v))
        advertencias.append(
            f"La retícula pide {info[v].materia_nombre} ({v}) y {info[u].materia_nombre} ({u}) como "
            f"prerrequisito una de la otra. Se ignoró que {info[v].materia_nombre} requiera "
            f"{info[u].materia_nombre}. Confírmalo en Servicios Escolares.")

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
                semestres, sin_ubicar, cadena_critica, equivalencias, fuera, advertencias,
                seriacion_ignorada)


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


# ---- Consulta puntual: «¿puedo tomar cálculo vectorial?» ----
#
# El dictamen se resuelve aquí, con la retícula y el kardex. El modelo solo lo redacta:
# un sí o un no equivocado haría que el alumno se inscribiera a una materia que no puede.

_ROMANOS = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI"}
_VACIAS_MATERIA = frozenset("DE DEL LA LAS EL LOS Y E EN A PARA POR CON AL UN UNA MATERIA".split())
MIN_NOMBRE = 0.75            # fracción del nombre de la materia que debe nombrar la persona


def _tokens_materia(texto: str) -> set[str]:
    """Palabras significativas de un nombre de materia.

    Los números romanos se unifican («automatas 2» = «AUTOMATAS II») y las palabras se truncan
    a 6 letras, igual que en buscador.py, para que singular y plural coincidan
    («ecuaciones diferenciales» = «ECUACIONES DIFERENCIALES»).
    """
    palabras = [_ROMANOS.get(p, p) for p in re.findall(r"[A-Z0-9]+", normalizar(texto))]
    return {p[:6] for p in palabras if p not in _VACIAS_MATERIA}


def _buscar_en_reticula(df: pd.DataFrame, consulta: str) -> list:
    """Filas que la persona pudo haber nombrado: por clave exacta o por nombre.

    Devuelve varias solo cuando quedan empatadas («cálculo» -> diferencial, integral y vectorial).
    """
    q = normalizar(consulta).strip(" ?¿.,;:!¡\"'«»")
    if len(q) < 3:
        return []
    if exactas := [r for r in df.itertuples() if r.materia == q.replace(" ", "")]:
        return exactas
    qt = _tokens_materia(q)
    if not qt:
        return []
    puntuadas = []
    for r in df.itertuples():
        nt = _tokens_materia(r.materia_nombre)
        if not nt:
            continue
        comunes = len(qt & nt)
        cob_nombre = comunes / len(nt)      # cuánto del nombre de la materia nombró la persona
        cob_consulta = comunes / len(qt)    # cuánto de lo que escribió explica esa materia
        # El primer caso tolera palabras de más («...este semestre»); el segundo, nombres
        # incompletos («cálculo»), que se resuelven preguntando a cuál se refiere.
        if cob_nombre >= MIN_NOMBRE or (cob_consulta == 1 and cob_nombre >= 0.4):
            puntuadas.append(((-cob_nombre, -cob_consulta), r))
    if not puntuadas:
        return []
    mejor = min(p for p, _ in puntuadas)
    return [r for p, r in puntuadas if p == mejor]


def es_materia(ret: pd.DataFrame, consulta: str) -> bool:
    """¿Lo que escribió la persona nombra alguna materia del catálogo?

    Sirve para distinguir «¿puedo tomar cálculo vectorial?» (hay que pedirle el kardex) de
    «¿puedo tomar el examen de admisión?» (se responde con la información oficial).
    """
    return bool(_buscar_en_reticula(ret, consulta))


@dataclass
class Dictamen:
    """Resultado de «¿puedo tomar X?»: todo calculado, sin intervención del modelo."""
    consulta: str
    estado: str                  # no_encontrada | ambigua | otra_especialidad | aprobada | disponible | bloqueada
    clave: str = ""
    nombre: str = ""
    creditos: int = 0
    semestre_reticula: int = 0
    faltantes: list[tuple[str, str]] = field(default_factory=list)   # prerrequisitos pendientes (clave, nombre)
    nota_requisito: str = ""     # reglas de créditos del servicio social y la residencia
    semestre_plan: int | None = None
    # (clave, nombre, semestre): hay retículas con varias materias del mismo nombre, así que
    # las opciones se ofrecen con su clave para que se puedan distinguir
    candidatas: list[tuple[str, str, int]] = field(default_factory=list)
    calificacion: int | None = None
    equivalente: str = ""
    especialidad_materia: str = ""


def _nota_requisito(info: dict, hechas: set[str], plan: Plan, clave: str) -> str:
    """Candados por créditos del servicio social y la residencia (las mismas reglas que la ruta)."""
    nombre = info[clave].materia_nombre
    aprobados, total = plan.creditos_aprobados, plan.creditos_totales
    if _es(nombre, "SERVICIO SOCIAL") and aprobados < PCT_SERVICIO_SOCIAL * total:
        return (f"El servicio social pide el {PCT_SERVICIO_SOCIAL:.0%} de los créditos "
                f"({round(PCT_SERVICIO_SOCIAL * total)} de {total}) y lleva {aprobados}.")
    if _es(nombre, "RESIDENCIA"):
        razones = []
        if aprobados < PCT_RESIDENCIA * total:
            razones.append(f"pide el {PCT_RESIDENCIA:.0%} de los créditos "
                           f"({round(PCT_RESIDENCIA * total)} de {total}) y lleva {aprobados}")
        servicio = next((c for c in info if _es(info[c].materia_nombre, "SERVICIO SOCIAL")), None)
        if RESIDENCIA_DESPUES_DE_SERVICIO and servicio and servicio not in hechas:
            razones.append("falta concluir el servicio social")
        compl = next((c for c in info if _es(info[c].materia_nombre, "ACTIVIDADES COMPLEMENTARIAS")), None)
        if compl and compl not in hechas:
            razones.append("faltan las actividades complementarias")
        if razones:
            return "La residencia profesional " + "; ".join(razones) + "."
    return ""


def evaluar_materia(ret: pd.DataFrame, kardex: Kardex, plan: Plan, consulta: str) -> Dictamen:
    """¿Puede inscribir esta materia? Se resuelve con la retícula y el kardex, sin el modelo."""
    ret_car = ret[(ret.carrera == plan.carrera) & (ret.reticula == plan.reticula)]
    plan_df = ret_car[(ret_car.especialidad == "") | (ret_car.especialidad == plan.especialidad)]
    info = {r.materia: r for r in plan_df.itertuples()}
    hechas = (kardex.claves_aprobadas & set(info)) | set(plan.equivalencias)

    filas = _buscar_en_reticula(plan_df, consulta)
    if not filas:
        ajenas = ret_car[(ret_car.especialidad != "") & (ret_car.especialidad != plan.especialidad)]
        if otras := _buscar_en_reticula(ajenas, consulta):
            o = otras[0]
            return Dictamen(consulta, "otra_especialidad", o.materia, o.materia_nombre,
                            int(o.creditos_materia), int(o.semestre_reticula),
                            especialidad_materia=o.nombre_especialidad)
        return Dictamen(consulta, "no_encontrada")
    if len(filas) > 1:
        return Dictamen(consulta, "ambigua",
                        candidatas=[(r.materia, r.materia_nombre, int(r.semestre_reticula)) for r in filas])

    r = filas[0]
    d = Dictamen(consulta, "", r.materia, r.materia_nombre, int(r.creditos_materia),
                 int(r.semestre_reticula))
    d.semestre_plan = next((s["semestre"] for s in plan.semestres
                            for m in s["materias"] if m["clave"] == r.materia), None)
    if r.materia in hechas:
        d.estado = "aprobada"
        d.equivalente = plan.equivalencias.get(r.materia, "")
        d.calificacion = max((m.calificacion for m in kardex.materias
                              if m.clave == r.materia and m.aprobada), default=None)
        return d
    # Reprobada antes: la calificación más alta que trae explica por qué sigue pendiente
    d.calificacion = max((m.calificacion for m in kardex.materias if m.clave == r.materia), default=None)
    # Los prerrequisitos circulares se ignoran igual que en la ruta: tal como están escritos,
    # ni esta materia ni la otra podrían cursarse nunca.
    circulares = [u for u, v in plan.seriacion_ignorada if v == r.materia]
    d.faltantes = [(p, info[p].materia_nombre) for p in _prerrequisitos(r.prerrequisitos)
                   if p in info and p not in hechas and p not in circulares]
    candado = _nota_requisito(info, hechas, plan, r.materia)
    if circulares:
        nombres = ", ".join(info[c].materia_nombre for c in circulares if c in info)
        d.nota_requisito = (f"La retícula la pide junto con {nombres} como prerrequisito una de la otra; "
                            "ese requisito se ignora y conviene confirmarlo en Servicios Escolares. ") + candado
        d.nota_requisito = d.nota_requisito.strip()
    else:
        d.nota_requisito = candado
    d.estado = "bloqueada" if d.faltantes or candado else "disponible"
    return d


@dataclass
class Alumno:
    """Kardex leído y ruta calculada. La interfaz lo guarda para que el chat y la guía lo compartan."""
    kardex: Kardex
    plan: Plan
    reticulas: pd.DataFrame

    @property
    def texto(self) -> str:
        """Ruta completa: para preguntas sobre el plan («¿qué me falta para egresar?»)."""
        return plan_a_texto(self.plan, self.kardex)

    @property
    def resumen(self) -> str:
        """Versión corta: acompaña a los documentos en cualquier pregunta personal."""
        from guia import resumen_alumno      # aquí dentro: guia.py importa este módulo
        return resumen_alumno(self.plan, self.kardex)

    def evaluar(self, consulta: str) -> Dictamen:
        return evaluar_materia(self.reticulas, self.kardex, self.plan, consulta)
