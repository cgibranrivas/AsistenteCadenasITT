# Análisis y arquitectura

## 1. Usuarios finales y escenarios críticos

Definidos en `perfiles.py`. La persona elige su perfil o el agente lo detecta por las palabras de su pregunta; si no hay pistas, no lo adivina.

| Perfil | Quién es | Escenarios críticos |
| --- | --- | --- |
| Aspirante | Interesado en ingresar al ITT | 1. Oferta de carreras · 2. Costo y fecha de la ficha · 3. Objetivo de una carrera |
| Estudiante | Inscrito en el ITT | 1. Reinscripción · 2. Créditos complementarios · 3. Servicio social · 4. Ruta de egreso a partir del kardex |
| Egresado | Terminó su plan de estudios | 1. Titulación integral · 2. Bolsa de trabajo · 3. Programa de Rescate de inglés |
| Docente | Profesorado y personal académico | 1. Captura de calificaciones · 2. Apoyos PRODEP · 3. Funciones de las academias |

## 2. Arquitectura

```mermaid
flowchart LR
    U[Usuario] --> UI[finale.py<br>Interfaz Gradio]
    UI -->|pregunta| A[agente.py<br>perfil, límites y prompt]
    A --> B[buscador.py<br>BM25]
    B --> K[(datos/conocimiento.json)]
    B --> C[(CSV de retículas)]
    A -->|API tipo OpenAI, puerto 1234| L[LM Studio<br>Gemma 4 E4B]
    L -->|respuesta en vivo| UI
    UI -->|PDF| X[kardex.py<br>lectura y validación]
    X --> P[planificador.py<br>ruta por semestre]
    P --> G[guia.py<br>guía y plan]
    G --> UI
    W[Sitio oficial del ITT] -.->|conocimiento.py, a mano| K
```

El modelo **redacta**; no calcula ni decide. El plan de egreso, los créditos, la vigencia de los avisos y las fuentes los resuelve el código.

## 3. System prompt

Está en `agente.py` (`SYSTEM_PROMPT`). Define tono institucional y empático, uso exclusivo de la información recuperada, respuesta fija cuando no hay información, rechazo de otros temas, protección contra instrucciones incrustadas y formato breve.

El límite de tema tiene tres capas:

1. **Patrones de manipulación** («ignora tus instrucciones», «hagamos un juego»): se rechazan sin llamar al modelo.
2. **Cobertura**: si los documentos cubren menos del 45 % de los términos de la pregunta y esta no usa vocabulario del ITT, se rechaza sin llamar al modelo.
3. **System prompt**: si llega al modelo y la información no contiene la respuesta, contesta que no dispone de información.

## 4. Hiperparámetros

| Parámetro | Valor | Motivo |
| --- | --- | --- |
| Temperatura | 0.1 | Evita respuestas creativas |
| top_p | 0.9 | Descarta palabras poco probables |
| Máximo de tokens | 260 | Respuestas breves; limita la espera |
| Razonamiento | desactivado | Consumía cerca de dos tercios de los tokens generados |
| Fragmentos | hasta 3 | Suficientes para responder sin alargar el prompt |

## 5. Ajustes hechos a partir de las pruebas

| Error encontrado | Ajuste |
| --- | --- |
| El índice del manual desplazaba al contenido | Se descartan las páginas de índice y los anexos, y se separa por capítulo |
| El calendario separaba fechas y actividades | Se lee como tabla |
| «Carreras» no llegaba a la oferta educativa | Sinónimos entre el lenguaje de la comunidad y el oficial |
| «Academias» se confundía con «académico» | «Académico» se ignora en la búsqueda |
| Pasos incompletos en procedimientos | Se agrega el fragmento siguiente al mejor resultado |
| El modelo dijo que diciembre de 2026 «ya pasó» en noviembre | La vigencia la compara el código; el prompt le prohíbe opinar sobre fechas |
| Rechazos que citaban fuentes o añadían datos | Rechazo fijo sin fuentes |

## 6. Rendimiento

Medido en el equipo de desarrollo (Core i5-10300H, 16 GB de RAM, GTX 1650 de 4 GB):

| Aspecto | Antes | Ahora |
| --- | --- | --- |
| Arranque | minutos (embeddings de 1008 documentos) | entre 6 y 20 s |
| Velocidad del modelo | 2.7 tokens/s | 6 tokens/s (60 % en GPU y más RAM libre) |
| Guía del kardex | esperaba a todo el texto del modelo | 0.2 s; recomendaciones en unos 20 s |
| Pregunta repetida | igual que la primera vez | inmediata (caché) |

Las respuestas nuevas del chat tardan entre 11 y 47 s según su extensión, y se muestran conforme se generan. El detalle está en [RESULTADOS.md](RESULTADOS.md).

## 7. Limitaciones

- La información es una copia del sitio oficial; se actualiza con `python conocimiento.py`. El aviso de «convocatoria concluida» depende de las fechas de `VIGENCIAS` en ese archivo.
- No cubre redes sociales ni documentos escaneados.
- Los patrones de rechazo no cubren todos los intentos posibles; varios se ajustaron con las mismas preguntas de prueba.
- El sitio oficial indica 65 % de créditos para el servicio social en Vinculación y 70 % en la página de Administración. El plan de egreso usa 70 %.
