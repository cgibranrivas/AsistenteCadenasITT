from langchain_community.document_loaders import WebBaseLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough
import gradio as gr
import os
os.environ["USER_AGENT"] = "MiAplicacionMedica/1.0"

#region Urls
urls = [
    "https://",
    "https://"
]

docs = [WebBaseLoader(url).load() for url in urls]
docs_list = [doc for group in docs for doc in group]
print("Documentos cargados: ", len(docs_list))

#endregion

#region División en fragmentos
text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000,chunk_overlap=150)
doc_splits = text_splitter.split_documents(docs_list)
print("Fragmentos generados:", len(doc_splits))
#endregion

#region Embeddings locales
embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/paraphrase-multilingual-mpnet-base-v2")
vectorstore = Chroma.from_documents(documents=doc_splits,collection_name="rag_gemma",embedding=embeddings)
retriever = vectorstore.as_retriever(search_kwargs={"k":4})
#end region

# 5. Gemma desde LM Studio
#region gemma
llm = ChatOpenAI(
    base_url="http://localhost:1234/v1",
    api_key="lm-studio",
    model="google/gemma-4-e4b",
    temperature=0
)

#region Prompt SIN RAG
template_simple = """
Eres un asistente médico especializado endocrinología, especificamente tiroides.
Explicalo en texto plano y en maximo 150 palabras.
Responde únicamente utilizando conocimiento que conozcas con certeza.
Si no conoces la respuesta responde exactamente:
"No dispongo de información suficiente para responder."
Pregunta:
{question}
Respuesta:
"""
prompt_simple = ChatPromptTemplate.from_template(template_simple)
chain_simple = ({"question": RunnablePassthrough()}
        | prompt_simple
        | llm
        | StrOutputParser()
)


#endregion
#region Prompt CON RAG
template_rag = """
Eres un asistente médico especializado endocrinología, especificamente tiroides.
Explicalo en texto plano y en maximo 150 palabras.
Utilizando únicamente el contexto proporcionado.
Si la respuesta no está presente en el contexto responde exactamente:
"No dispongo de información suficiente para responder."
Contexto:
{context}
Pregunta:
{question}
Respuesta:
"""

prompt_rag = ChatPromptTemplate.from_template(template_rag)
chain_rag = ({"context": retriever,"question": RunnablePassthrough()}
        | prompt_rag
        | llm
        | StrOutputParser()
)
#endregion
#region Función de comparación
def comparar(pregunta):
    respuesta_simple = chain_simple.invoke(pregunta)
    respuesta_rag = chain_rag.invoke(pregunta)
    docs = retriever.invoke(pregunta)
    contexto = ""
    for i, d in enumerate(docs):
        contexto += f"\n\n========== Documento {i+1} ==========\n"
        contexto += d.page_content[:1200]
    return (respuesta_simple,respuesta_rag,contexto)
#endregion
#region Interfaz
with gr.Blocks() as demo:
    gr.Markdown("# Comparación Liquid")
    gr.Markdown("### Respuesta SIN aumento de datos vs CON aumento de datos")
    pregunta = gr.Textbox(label="Pregunta",lines=2)
    boton = gr.Button("Consultar")
    salida1 = gr.Textbox(label="Liquid SIN RAG",lines=10)
    salida2 = gr.Textbox(label="Liquid CON RAG",lines=10)
    salida3 = gr.Textbox(label="Fragmentos recuperados",lines=18)
    boton.click(fn=comparar,inputs=pregunta,outputs=[salida1,salida2,salida3]
    )
#endregion

demo.launch()