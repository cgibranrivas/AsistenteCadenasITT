"""Asistente institucional del Instituto Tecnológico de Tepic. Punto de entrada: interfaz web con Gradio."""
import os
import time
from pathlib import Path

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")

import gradio as gr
from openai import OpenAIError

from agente import Agente, mensaje_error
from buscador import cargar
from estilo import ENCABEZADO, HEAD, crear_tema, ficha_error, ficha_kardex, leyenda, titulo
from guia import guia_markdown, plan_markdown, resumen_para_modelo
from kardex import KardexInvalido, leer_kardex
from perfiles import AUTOMATICO, OPCIONES, PERFILES
from planificador import CREDITOS_MAX_SEM, MAX_SEMESTRES, Alumno, cargar_reticulas, planificar

BASE = Path(__file__).parent
CSV_RETICULAS = BASE / "_SELECT_c_carrera_c_reticula_c_nombre_reducido_AS_carrera_nombre_202611291417.csv"

inicio = time.perf_counter()
reticulas = cargar_reticulas(CSV_RETICULAS)
agente = Agente(cargar(BASE / "datos" / "conocimiento.json", reticulas), reticulas)
print(f"Información lista en {time.perf_counter() - inicio:.1f} s")

BIENVENIDA = ("¡Hola! Soy el asistente del **Instituto Tecnológico de Tepic**. Puedo orientarte si eres aspirante, "
              "estudiante o egresado. Si subes tu kardex, también te digo si ya puedes tomar una materia. "
              "¿Qué necesitas saber?")
VACIA = "*Sube tu kardex y pulsa «Generar guía» para ver tu ruta de egreso.*"


#region Chat
def preguntas_de(perfil):
    if perfil in PERFILES:
        return list(PERFILES[perfil].escenarios)
    return [p.escenarios[0] for p in PERFILES.values()][:3]


def texto_de(contenido) -> str:
    """Gradio puede devolver el contenido como texto o como lista de bloques."""
    if isinstance(contenido, str):
        return contenido
    return " ".join(b.get("text", "") for b in contenido if isinstance(b, dict))


def conversar(pregunta, historial, perfil, alumno):
    pregunta = (pregunta or "").strip()[:600]
    if not pregunta:
        yield historial, "", gr.skip()
        return
    # La bienvenida no aporta a la memoria del modelo
    previos = [{"role": m["role"], "content": texto_de(m["content"])} for m in historial]
    previos = [m for m in previos if m["content"] != BIENVENIDA]
    elegido = None if perfil == AUTOMATICO else perfil
    ctx = agente.preparar(pregunta, elegido, previos, alumno)
    aviso = ""
    if not elegido and ctx.perfil:
        aviso = f"Perfil detectado: **{PERFILES[ctx.perfil].nombre}**"
    historial = historial + [{"role": "user", "content": pregunta},
                             {"role": "assistant", "content": "Consultando la información del ITT…"}]
    yield historial, "", aviso
    try:
        for parcial in agente.responder(pregunta, ctx, previos):
            historial[-1]["content"] = parcial
            yield historial, "", gr.skip()
    except OpenAIError as e:
        historial[-1]["content"] = mensaje_error(e)
        yield historial, "", gr.skip()
#endregion


#region Guía
AVISO_CHAT = ('<p class="aviso-chat">Ya puedes preguntarle al asistente cosas como '
              "«¿puedo tomar cálculo vectorial?».</p>")


def leer_alumno(archivo, creditos_max, max_semestres):
    """Lee el kardex en cuanto se sube, para que el chat pueda responder sin esperar la guía."""
    if not archivo:
        return None, ""
    try:
        kardex = leer_kardex(archivo)
        plan = planificar(reticulas, kardex, creditos_max=int(creditos_max), max_semestres=int(max_semestres))
    except (KardexInvalido, ValueError) as e:
        gr.Warning("El kardex no es válido. Revisa el archivo e inténtalo de nuevo.")
        return None, ficha_error(f"Kardex no válido: {e}")
    return Alumno(kardex, plan, reticulas), ficha_kardex(kardex, plan) + AVISO_CHAT


def generar_guia(archivo, creditos_max, max_semestres):
    if not archivo:
        mensaje = "Sube el PDF de tu kardex («Seguimiento del alumno»)."
        gr.Warning(mensaje)
        yield ficha_error(mensaje), VACIA, "", None
        return
    try:
        kardex = leer_kardex(archivo)
        plan = planificar(reticulas, kardex, creditos_max=int(creditos_max), max_semestres=int(max_semestres))
    except (KardexInvalido, ValueError) as e:
        gr.Warning("El kardex no es válido. Revisa el archivo e inténtalo de nuevo.")
        yield ficha_error(f"Kardex no válido: {e}"), VACIA, "", None
        return

    # La guía se muestra de inmediato; el modelo solo agrega las recomendaciones del final
    ficha = ficha_kardex(kardex, plan) + AVISO_CHAT
    guia, tablas = guia_markdown(plan, kardex), plan_markdown(plan)
    alumno_nuevo = Alumno(kardex, plan, reticulas)
    if not plan.semestres:
        yield ficha, guia, tablas, alumno_nuevo
        return
    encabezado = "\n\n## Recomendaciones del asesor\n\n"
    yield ficha, guia + encabezado + "*Escribiendo recomendaciones…*", tablas, alumno_nuevo
    try:
        for parcial in agente.recomendar(resumen_para_modelo(plan, kardex)):
            yield gr.skip(), guia + encabezado + parcial, gr.skip(), gr.skip()
    except OpenAIError as e:
        yield gr.skip(), guia + encabezado + f"*{mensaje_error(e)}*", gr.skip(), gr.skip()
#endregion


#region Interfaz
with gr.Blocks(title="Asistente institucional ITT") as demo:
    alumno = gr.State(None)
    gr.HTML(ENCABEZADO, padding=False)
    gr.HTML(titulo("¿En qué te ayudamos?", "Resuelve tus dudas sobre el Instituto Tecnológico de Tepic o sube tu "
                   "kardex para planear tu egreso."), padding=False)

    with gr.Column(elem_classes="seccion"):
        leyenda("Pregunta al asistente")
        perfil = gr.Radio(OPCIONES, value=AUTOMATICO, label="¿Quién consulta?")
        chat = gr.Chatbot([{"role": "assistant", "content": BIENVENIDA}], show_label=False, height=420,
                          elem_classes="chat", buttons=[])
        aviso_perfil = gr.Markdown(elem_classes="aviso-perfil")
        with gr.Row():
            botones = [gr.Button(q, size="sm", elem_classes="ejemplo") for q in preguntas_de(AUTOMATICO)]
        with gr.Row():
            pregunta = gr.Textbox(show_label=False, label="Tu pregunta", placeholder="Escribe tu pregunta…",
                                  scale=8, container=False, max_length=600,
                                  elem_classes="entrada")
            enviar = gr.Button("Enviar", variant="primary", scale=1, min_width=110)

    with gr.Column(elem_classes="seccion"):
        leyenda("Planea tu egreso")
        with gr.Row():
            archivo = gr.File(label="Kardex («Seguimiento del alumno» en PDF)", file_types=[".pdf"],
                              type="filepath", height=170)
            with gr.Column():
                creditos_max = gr.Slider(20, 36, value=CREDITOS_MAX_SEM, step=1,
                                         label="Máximo de créditos por semestre")
                max_semestres = gr.Slider(9, 14, value=MAX_SEMESTRES, step=1, label="Semestre límite")
        boton = gr.Button("Generar guía", variant="primary", size="lg", elem_classes="accion")
        estado = gr.HTML(padding=False)
        with gr.Tab("Guía"):
            salida_guia = gr.Markdown(VACIA, elem_classes="guia")
        with gr.Tab("Plan por semestre"):
            salida_plan = gr.Markdown(elem_classes="plan")

    archivo.change(leer_alumno, [archivo, creditos_max, max_semestres], [alumno, estado], queue=False)

    perfil.change(lambda p: [gr.Button(q) for q in preguntas_de(p)] + [""], perfil, [*botones, aviso_perfil],
                  queue=False)

    # Mientras responde se bloquea la entrada: el modelo local atiende una consulta a la vez
    controles = [enviar, pregunta, *botones]

    def bloquear():
        return [gr.update(interactive=False)] * len(controles)

    def liberar():
        return [gr.update(interactive=True)] * len(controles)

    salidas = [chat, pregunta, aviso_perfil]
    gr.on([enviar.click, pregunta.submit], bloquear, outputs=controles, queue=False).then(
        conversar, [pregunta, chat, perfil, alumno], salidas, concurrency_id="modelo", concurrency_limit=1,
        show_progress="hidden",
    ).then(liberar, outputs=controles, queue=False)
    for b in botones:
        b.click(bloquear, outputs=controles, queue=False).then(
            conversar, [b, chat, perfil, alumno], salidas, concurrency_id="modelo", show_progress="hidden",
        ).then(liberar, outputs=controles, queue=False)

    boton.click(
        lambda: gr.Button(value="Generando guía…", interactive=False), outputs=boton, queue=False,
    ).then(
        generar_guia, [archivo, creditos_max, max_semestres], [estado, salida_guia, salida_plan, alumno],
        concurrency_id="modelo", show_progress="hidden",
    ).then(
        lambda: gr.Button(value="Generar guía", interactive=True), outputs=boton, queue=False,
    )
#endregion

if __name__ == "__main__":
    demo.launch(theme=crear_tema(), head=HEAD)
