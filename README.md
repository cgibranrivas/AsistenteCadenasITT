# Asistente institucional ITT

Chatbot local para el Instituto Tecnológico de Tepic. Responde dudas de aspirantes, estudiantes y egresados con información oficial, y calcula una ruta de egreso a partir del kardex. Con el kardex subido, el chat responde también con los datos del alumno: «¿puedo tomar cálculo vectorial?», «¿cuántos créditos llevo?», «¿reprobé alguna materia?».

Usa Python, Gradio y un modelo que corre en LM Studio.

## Instalación

Requiere Python 3.13 o 3.14.

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## Ejecución

1. En LM Studio, descarga y carga `google/gemma-4-e4b`, y enciende el servidor local en el puerto 1234. También puedes hacerlo por consola:

   ```powershell
   lms server start --port 1234
   lms load google/gemma-4-e4b --gpu 0.6 -c 8192 --parallel 1 -y
   ```

   `--gpu 0.6` fue lo más rápido en una GPU de 4 GB; con más memoria de video prueba `max`.

2. Inicia la aplicación y abre <http://127.0.0.1:7860>:

   ```powershell
   .venv\Scripts\python finale.py
   ```

Para usar otro modelo o dirección, define las variables `LM_MODELO` y `LM_URL`.

## Estructura

| Archivo | Función |
| --- | --- |
| `finale.py` | Interfaz web |
| `agente.py` | System prompt, límites de tema y conexión con LM Studio |
| `perfiles.py` | Perfiles y escenarios |
| `buscador.py` | Recuperación de información (BM25) |
| `conocimiento.py` | Actualiza `datos/conocimiento.json` desde el sitio oficial |
| `kardex.py`, `planificador.py`, `guia.py` | Lectura del kardex, cálculo de la ruta y textos |
| `estilo.py`, `estilo.css` | Diseño |
| `pruebas/escenarios.py` | Pruebas de estrés del chat; generan `docs/RESULTADOS.md` (requiere LM Studio) |
| `pruebas/materias.py` | Pruebas del dictamen de materias y del uso del kardex en el chat (no requiere LM Studio) |
| `docs/ANALISIS.md` | Perfiles, escenarios, arquitectura, prompt y ajustes |
