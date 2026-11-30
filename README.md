# Asistente de Ingeniería en Sistemas Computacionales · ITT

Chatbot local para **estudiantes inscritos en Ingeniería en Sistemas Computacionales (ISC)** del Instituto Tecnológico de Tepic, modalidad escolarizada (retículas 3 y 4). Responde dudas de reinscripción, retícula, servicio social, residencia y titulación con información oficial, y calcula una ruta de egreso a partir del kardex. Con el kardex subido, el chat responde también con los datos del alumno: «¿puedo tomar cálculo vectorial?», «¿cuántos créditos llevo?», «¿reprobé alguna materia?».

Fuera del alcance, con una respuesta fija y sin consultar al modelo: aspirantes y admisión, otras carreras, posgrados y la modalidad TecNM Virtual. Un kardex de otra carrera se rechaza al subirlo.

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
| `agente.py` | System prompt, límites de tema y conexión con LM Studio (cliente `openai`) |
| `perfiles.py` | Perfil del estudiante de ISC y sus escenarios |
| `buscador.py` | Recuperación de información (BM25) |
| `conocimiento.py` | Actualiza `datos/conocimiento.json` desde el sitio oficial; `--depurar` aplica el alcance de ISC sin descargar |
| `kardex.py`, `planificador.py`, `guia.py` | Lectura del kardex, cálculo de la ruta y textos. El CSV trae todas las carreras; `cargar_reticulas` deja solo ISC (`L05`) |
| `estilo.py`, `estilo.css` | Diseño |
| `pruebas/escenarios.py` | Pruebas de estrés del chat; generan `docs/RESULTADOS.md` (requiere LM Studio) |
| `pruebas/materias.py` | Pruebas del dictamen de materias y del uso del kardex en el chat (no requiere LM Studio) |
| `docs/ANALISIS.md` | Perfiles, escenarios, arquitectura, prompt y ajustes |
