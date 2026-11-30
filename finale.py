from pathlib import Path

import gradio as gr
import pandas as pd
import pymupdf
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_openai import ChatOpenAI
from langchain_text_splitters import RecursiveCharacterTextSplitter

from estilo import ENCABEZADO, HEAD, crear_tema, ficha_error, ficha_kardex, leyenda, titulo
from kardex import KardexInvalido, leer_kardex
from planificador import CREDITOS_MAX_SEM, MAX_SEMESTRES, cargar_reticulas, plan_a_texto, planificar

BASE = Path(__file__).parent

#region Fuentes
CSV_RETICULAS = BASE / "_SELECT_c_carrera_c_reticula_c_nombre_reducido_AS_carrera_nombre_202611291417.csv"

# Documentos de apoyo opcionales (lineamientos, competencias, temarios...) asociados a una retícula
PDFS_APOYO = {
    BASE / "Competencias previas ISC+Desarrollo Full Stack.pdf": {"carrera": "L05", "reticula": "4"},
}

reticulas = cargar_reticulas(CSV_RETICULAS)
print("Materias en retículas:", len(reticulas))
#endregion

#region Documentos para RAG
docs = [
    Document(
        page_content=(f"{r.carrera_nombre}, retícula {r.reticula}. Materia {r.materia} - {r.materia_nombre}. "
                      f"Semestre {r.semestre_reticula} de la retícula, {r.creditos_materia} créditos. "
                      f"Especialidad: {r.nombre_especialidad or 'tronco común'}. "
                      f"Prerrequisitos: {r.prerrequisitos or 'ninguno'}."),
        metadata={"carrera": r.carrera, "reticula": r.reticula, "especialidad": r.especialidad,
                  "fuente": "reticula"},
    )
    for r in reticulas.itertuples()
]

splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
for ruta, meta in PDFS_APOYO.items():
    if not ruta.exists():
        print("No se encontró el documento de apoyo:", ruta.name)
        continue
    with pymupdf.open(ruta) as pdf:
        texto = "\n".join(p.get_text() for p in pdf)
    docs += splitter.split_documents([Document(page_content=texto, metadata={**meta, "fuente": ruta.name})])
print("Documentos para RAG:", len(docs))
#endregion

#region Embeddings locales
embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/paraphrase-multilingual-mpnet-base-v2")
vectorstore = Chroma.from_documents(documents=docs, collection_name="reticulas", embedding=embeddings)


def recuperar(pregunta: str, carrera: str, reticula: str, k: int = 6) -> list[Document]:
    """Busca solo dentro de la retícula del alumno."""
    filtro = {"$and": [{"carrera": carrera}, {"reticula": reticula}]}
    return vectorstore.similarity_search(pregunta, k=k, filter=filtro)
#endregion

#region Gemma desde LM Studio
llm = ChatOpenAI(
    base_url="http://localhost:1234/v1",
    api_key="lm-studio",
    model="google/gemma-4-e4b",
    temperature=0,
)
#endregion

#region Prompt
template = """
Eres un asesor académico del Tecnológico Nacional de México.
Redacta una guía para que el alumno termine su carrera y su especialidad.
Usa ÚNICAMENTE el PLAN CALCULADO y el CONTEXTO. Reglas:
- No agregues, quites ni cambies de semestre ninguna materia del plan calculado.
- Explica por qué cada semestre lleva esas materias (seriación, cadena crítica, requisitos de
  servicio social y residencia) y cuántos créditos suma.
- Menciona todas las advertencias.
- Si el alumno hizo una pregunta, respóndela al final; si la respuesta no está en el plan ni en el
  contexto responde exactamente: "No dispongo de información suficiente para responder."
Texto plano, máximo 350 palabras.

PLAN CALCULADO:
{plan}

CONTEXTO:
{context}

PREGUNTA DEL ALUMNO:
{question}

Guía:
"""
chain = ChatPromptTemplate.from_template(template) | llm | StrOutputParser()
#endregion

#region Lógica
def plan_a_markdown(plan) -> str:
    if not plan.semestres and not plan.sin_ubicar:
        return "No quedan materias pendientes en la retícula."
    partes = []
    for s in plan.semestres:
        filas = "\n".join(f"| {m['clave']} | {m['nombre']} | {m['creditos']} | {m['semestre_reticula']} |"
                          for m in s["materias"])
        partes.append(f"### Semestre {s['semestre']} — {s['creditos']} créditos\n"
                      f"| Clave | Materia | Créditos | Sem. retícula |\n|---|---|---|---|\n{filas}")
    if plan.sin_ubicar:
        partes.append("### Sin ubicar\n" + "\n".join(f"- {m['clave']} {m['nombre']}" for m in plan.sin_ubicar))
    if plan.advertencias:
        partes.append("### Advertencias\n" + "\n".join(f"- {a}" for a in plan.advertencias))
    return "\n\n".join(partes)


def generar_guia(archivo, pregunta, creditos_max, max_semestres):
    vacio = ("", "", pd.DataFrame(), "")
    if not archivo:
        mensaje = "Sube el PDF de tu kardex («Seguimiento del alumno»)."
        gr.Warning(mensaje)
        return (ficha_error(mensaje), *vacio)
    try:
        kardex = leer_kardex(archivo)
        plan = planificar(reticulas, kardex, creditos_max=int(creditos_max), max_semestres=int(max_semestres))
    except (KardexInvalido, ValueError) as e:
        gr.Warning("El kardex no es válido. Revisa el archivo e inténtalo de nuevo.")
        return (ficha_error(f"Kardex no válido: {e}"), *vacio)

    tabla = pd.DataFrame([{"Periodo": m.periodo, "Clave": m.clave, "Materia": m.nombre,
                           "Créditos": m.creditos, "Calificación": m.calificacion,
                           "Evaluación": m.evaluacion, "Aprobada": "Sí" if m.aprobada else "No"}
                          for m in kardex.materias])

    estado = ficha_kardex(kardex, plan)
    texto_plan = plan_a_texto(plan, kardex)
    consulta = pregunta.strip() or f"materias pendientes y seriación de {plan.nombre_especialidad}"
    recuperados = recuperar(consulta, plan.carrera, plan.reticula)
    contexto = "\n\n".join(d.page_content for d in recuperados)
    fragmentos = "".join(f"\n\n========== Documento {i + 1} ({d.metadata.get('fuente')}) ==========\n"
                         f"{d.page_content[:1200]}" for i, d in enumerate(recuperados))

    try:
        guia = chain.invoke({"plan": texto_plan, "context": contexto,
                             "question": pregunta.strip() or "(sin pregunta)"})
    except Exception as e:  # LM Studio apagado o sin el modelo cargado
        guia = f"No se pudo consultar el modelo en LM Studio ({e}).\n\nPlan calculado:\n\n{texto_plan}"

    return estado, guia, plan_a_markdown(plan), tabla, fragmentos
#endregion

#region Interfaz
with gr.Blocks(title="Asesor de retícula") as demo:
    gr.HTML(ENCABEZADO, padding=False)
    gr.HTML(titulo("Planea tu egreso", "Sube tu kardex («Seguimiento del alumno» en PDF) para calcular una ruta "
                   "que te permita terminar tu especialidad en los semestres que te quedan."), padding=False)
    with gr.Column(elem_classes="seccion"):
        leyenda("Tu información")
        with gr.Row():
            archivo = gr.File(label="Kardex (PDF)", file_types=[".pdf"], type="filepath")
            with gr.Column():
                pregunta = gr.Textbox(label="Pregunta (opcional)", lines=2,
                                      placeholder="¿Puedo hacer la residencia junto con el servicio social?")
                creditos_max = gr.Slider(20, 36, value=CREDITOS_MAX_SEM, step=1,
                                         label="Máximo de créditos por semestre")
                max_semestres = gr.Slider(9, 14, value=MAX_SEMESTRES, step=1, label="Semestre límite")
        boton = gr.Button("Generar guía", variant="primary", size="lg", elem_classes="accion")
    estado = gr.HTML(padding=False)
    with gr.Column(elem_classes="seccion"):
        leyenda("Resultados")
        with gr.Tab("Guía"):
            salida_guia = gr.Textbox(label="Guía generada por el modelo", lines=16)
        with gr.Tab("Plan por semestre"):
            salida_plan = gr.Markdown(elem_classes="plan")
        with gr.Tab("Kardex leído"):
            salida_kardex = gr.Dataframe(interactive=False)
        with gr.Tab("Fragmentos recuperados"):
            salida_frag = gr.Textbox(label="Contexto RAG", lines=18)

    # El botón se bloquea mientras se genera para no encolar la misma consulta dos veces
    boton.click(
        fn=lambda: gr.Button(value="Generando guía…", interactive=False), outputs=boton,
    ).then(
        fn=generar_guia, inputs=[archivo, pregunta, creditos_max, max_semestres],
        outputs=[estado, salida_guia, salida_plan, salida_kardex, salida_frag],
    ).then(
        fn=lambda: gr.Button(value="Generar guía", interactive=True), outputs=boton,
    )
#endregion

demo.launch(theme=crear_tema(), head=HEAD)
