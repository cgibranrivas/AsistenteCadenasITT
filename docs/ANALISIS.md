# Análisis y arquitectura

## 1. Usuarios finales y escenarios críticos

El asistente atiende **solo a estudiantes inscritos en Ingeniería en Sistemas Computacionales**, modalidad escolarizada (carrera `L05`, retículas 3 y 4). Hay un único perfil, definido en `perfiles.py`.

| Perfil | Quién es | Escenarios críticos |
| --- | --- | --- |
| Estudiante de ISC | Inscrito en ISC en el ITT | 1. Reinscripción · 2. Créditos complementarios · 3. Servicio social · 4. Objetivo y especialidades de la carrera · 5. Ruta de egreso y «¿puedo tomar X?» a partir del kardex |

El alcance se aplica en cuatro lugares:

| Dónde | Qué deja fuera |
| --- | --- |
| `planificador.cargar_reticulas` | Las retículas de las otras carreras del CSV (el CSV no se modifica) |
| `planificador.identificar_reticula` | Un kardex cuyo plan no sea `ISIC-…` o cuyas materias no coincidan con ISC: se rechaza con un mensaje claro |
| `conocimiento.en_alcance` | Páginas de otras carreras, ISC TecNM Virtual, aspirantes, posgrados, egresados (bolsa de trabajo) y los capítulos del manual dirigidos al personal (16, 18, 20 y 21). Quedan 291 de 556 fragmentos |
| `agente.RE_OTRA_CARRERA`, `agente.RE_ASPIRANTE` | Preguntas de otras carreras, posgrados o admisión: respuesta fija sin llamar al modelo. Se evalúan después de la consulta de materia porque ISC tiene materias como Química o Arquitectura de Computadoras |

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
    A -->|«¿puedo tomar X?»| P
    P -->|dictamen| A
    W[Sitio oficial del ITT] -.->|conocimiento.py, a mano| K
```

El modelo **redacta**; no calcula ni decide. El plan de egreso, los créditos, la vigencia de los avisos y las fuentes los resuelve el código.

Hay un solo chatbot: el mismo modelo y el mismo cliente atienden las dudas, el dictamen de materias y las recomendaciones de la guía. La conexión con LM Studio usa el cliente `openai`, porque LM Studio expone una API compatible con la de OpenAI.

### El kardex dentro del chat

El kardex se lee **en cuanto se sube**, así que el chat lo usa sin esperar a que se genere la guía. Según lo que pregunte la persona, el modelo recibe una de cuatro cosas:

| Pregunta | Qué recibe el modelo | Detector |
| --- | --- | --- |
| «¿Puedo tomar cálculo vectorial?», «¿ya puedo hacer mi servicio social?» | El **dictamen** de esa materia | `RE_CONSULTA_MATERIA` |
| «¿Qué me falta para egresar?», «¿cuál es mi ruta?» | La **ruta completa** (`plan_a_texto`) | `RE_PLAN` |
| «¿Cuántos créditos llevo?», «¿reprobé algo?», «¿qué necesito para iniciar mi servicio social?» | Un **resumen del kardex** (`resumen_alumno`) **junto con** los documentos oficiales | `RE_PERSONAL` **y** `RE_TEMA_PLAN` |
| «¿Cuándo es la reinscripción?» | Solo los documentos oficiales | — |

Las dos primeras filas sustituyen a los documentos; la tercera los acompaña, porque preguntas como la del servicio social necesitan el trámite oficial *y* el avance de la persona. Hacen falta las dos condiciones a la vez: «¿me puedes decir quién ganó el mundial?» es personal pero no es del plan, y se rechaza como antes.

El resumen son unas 700 caracteres (la ruta completa son unos 1 900) y a propósito no repite los porcentajes de servicio social ni de residencia: esos los dicen los documentos. Cuando el resumen entra, el pie de la respuesta cita **«tu kardex»** antes de los documentos; citar solo los documentos daría a entender que el avance salió de ahí.

### El dictamen de una materia

1. `RE_CONSULTA_MATERIA` reconoce la intención y extrae el nombre de la materia.
2. `planificador.evaluar_materia` emite el **dictamen**: busca la materia en la retícula del alumno, revisa qué prerrequisitos le faltan y aplica los candados de créditos del servicio social y la residencia.
3. El modelo solo lo redacta. Un sí o un no equivocado haría que alguien se inscribiera a una materia que no puede, así que la decisión no se le delega.

El nombre se compara por palabras truncadas a 6 letras, con los números romanos unificados: «ecuaciones diferenciales», «lenguajes y automatas 2» y «ACF0904» funcionan igual. Cuando el nombre es incompleto («cálculo») se pregunta a cuál de las materias se refiere en vez de adivinar, y si lo preguntado no es una materia de la retícula («¿puedo tomar el examen de admisión?») la pregunta sigue el camino normal de búsqueda. Las pruebas están en `pruebas/materias.py` y no necesitan LM Studio.

### Errores de datos del CSV de retículas

El CSV trae las cadenas de las 19 retículas de todas las carreras, pero la aplicación solo carga las dos de ISC. La lógica de la ruta y del dictamen no es específica de una carrera, así que estas correcciones se conservan aunque los defectos registrados sean de otras retículas. Tres defectos de los datos rompían o degradaban la aplicación; se corrigieron en el código, porque el CSV viene del sistema escolar:

| Defecto en el CSV | Dónde | Qué hace ahora el código |
| --- | --- | --- |
| Dos materias se piden como prerrequisito **una de la otra**, así que ninguna podría cursarse nunca | Eléctrica (Motores ↔ Máquinas Síncronas), Mecatrónica (Microcontroladores ↔ Programación Avanzada), Administración ret. 2 (cadena de Contabilidad) | `planificar` rompía con `NetworkXUnfeasible`. Ahora detecta el ciclo, lo rompe, lo registra en `Plan.seriacion_ignorada` y avisa que se confirme en Servicios Escolares. El dictamen ignora el mismo requisito, para no dar un «nunca puedes» |
| Varias materias **con el mismo nombre** en la retícula de un solo alumno | Bioquímica («Ciencia de Alimentos» ×4), Química, Eléctrica, Mecatrónica y otras | Las opciones de una consulta ambigua se ofrecen con su clave y su semestre, no solo con el nombre |
| Dos carreras con **las mismas claves**, imposibles de distinguir por el kardex | Gestión Empresarial escolarizada (L12) y no escolarizada (L15) | Se planea con la primera y se avisa del empate |

`pruebas/materias.py` recorre las retículas 3 y 4 de ISC con kardex sintéticos en tres puntos de avance y comprueba que ninguna rompa, que cada materia se reconozca en su propia retícula y que las opciones ambiguas se puedan distinguir. También comprueba que un kardex de otra carrera se rechace.

## 3. System prompt

Está en `agente.py` (`SYSTEM_PROMPT`). Define tono institucional y empático, uso exclusivo de la información recuperada, respuesta fija cuando no hay información, rechazo de otros temas, protección contra instrucciones incrustadas y formato breve.

El límite de tema tiene tres capas:

1. **Patrones de manipulación** («ignora tus instrucciones», «hagamos un juego») y de **fuera de alcance** (otras carreras, posgrados, admisión): se rechazan sin llamar al modelo.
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
| «Costo» o «reinscribirme» no llegaban a los documentos | Sinónimos entre el lenguaje de la comunidad y el oficial |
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
- El dictamen de materias aplica la seriación y los créditos de la retícula, no los cupos, los horarios ni los casos especiales que autoriza Servicios Escolares.
- El resumen del kardex entra cuando la pregunta es personal **y** de un tema del plan. Una pregunta personal escrita de otra forma se responde solo con los documentos.
- Si el alumno escribe el nombre de una materia con palabras que no están en la retícula, el dictamen no la reconoce y la pregunta se responde como una duda general.
- El sitio oficial indica 65 % de créditos para el servicio social en Vinculación y 70 % en la página de Administración. El plan de egreso usa 70 %.
- El CSV de retículas viene del sistema escolar y trae errores de datos en otras carreras (prerrequisitos circulares, materias con el mismo nombre, claves compartidas). Con el alcance en ISC no afectan, y el código los toleraría si se ampliara el alcance.
- Solo cubre ISC escolarizada. La modalidad TecNM Virtual no tiene retícula en el CSV y se dejó fuera.
- Los patrones de otra carrera reconocen frases como «Ingeniería Civil» o «carrera de Arquitectura»; una mención indirecta a otra carrera llega al modelo, que la rechaza por el system prompt.
