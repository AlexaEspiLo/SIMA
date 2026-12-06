# Guion de demostración de SIMA

Duración prevista de siete minutos. Abre las páginas desde la red de la evaluación antes de comenzar.

| Minuto | En pantalla | Qué demostrar |
|---|---|---|
| 0:00–0:50 | Streamlit, **Contexto** | Compara enero a septiembre de 2024 y 2025 en México. Explica por qué el total nacional no describe cómo se reparten los eventos. |
| 0:50–1:35 | Evidencia de AWS | Muestra los prefijos `raw/`, `processed/` y `models/` en S3. En Swagger ejecuta `GET /clusters/Puebla`. La respuesta proviene de PostgreSQL. |
| 1:35–2:45 | **Mapa de tipologías** y **Cambio de régimen** | Resalta Puebla, cambia de 2024 a 2025 y contrasta los 20 cambios entre 30 entidades de 2025 con los 25 de 31 de la línea base. Puebla conserva el grupo 2. |
| 2:45–4:05 | **Caso Puebla** | Compara 2025 y 2026 con el filtro de año. Señala el pico mensual, el grupo y una sede. Explica que el porcentaje de mujeres usa el total de la sede en el periodo y los denominadores menores de 30 se marcan. Para decidir si conviene reforzar turnos o cupos, contrasta el patrón con la carga de trabajo o la ocupación de los albergues. |
| 4:05–5:10 | **Perfiles y equidad** | Abre la comparación de algoritmos. Se evaluaron 21 combinaciones. Compara 4, 5 y 8 grupos. Se fijó k = 4 por el respaldo mínimo de 11 observaciones y la mejor silueta media de validación de las tres variantes (0.061). Explica la separación baja y muestra el desglose por sexo de los grupos. |
| 5:10–6:25 | **Volver a resultados** | Abre la página de Puebla y genera el análisis con Gemini. Comprueba enero de 2024 (2,465 eventos) o el total del periodo (7,401) contra la API. Tras la explicación, vuelve a Streamlit con **Tablero interactivo**. |
| 6:25–7:00 | Fuentes y límites | La verificación gubernamental de Ciudad Serdán ofrece contexto. Para evaluar una relación harían falta bitácoras de operativos, sedes de registro y datos de atención. Explica que los resultados publicados son eventos administrativos agregados. |

## Preparación y reparto

- Comprueba la URL de la sesión y que **Explicar este grupo** devuelva una explicación de Gemini. Para corroborar el origen revisa `fuente=llm`.
- En un equipo, asigna antes del ensayo quién presenta datos y ETL, quién defiende modelo y métricas, y quién opera el sitio y explica la decisión. Cada integrante debe participar en la demo y poder contestar por su parte.
- Guarda una grabación corta como respaldo. La demostración en vivo se realiza sobre EC2.

## Preguntas de defensa

- **¿Qué cambió en Puebla?** El volumen cayó de 7,401 a 867 entre 2024 y 2025, con el grupo 2 en ambos periodos. En 2026, el pico pasó de enero a julio y el perfil quedó en el grupo 0 con el modelo actual.
- **¿Cómo detectas un dato erróneo?** El ETL compara el detalle municipal con su subtotal estatal y los estados con el total nacional, por mes y sexo. Si se altera el conteo de un municipio en una copia del archivo, la importación se detiene con un error de conciliación. La prueba integral reproduce ese caso.
- **¿La proporción de mujeres demuestra desigualdad?** Describe la composición de los registros. Para evaluar una brecha de acceso harían falta población de referencia y datos de quién solicitó, recibió o dejó de recibir el servicio.
- **¿Qué revisaste sobre sesgo?** El modelo conserva el peso nacional transformado. Quitar esa variable cambia parte del agrupamiento (ARI de 0.337 entre ambas particiones). El control mide sensibilidad al peso relativo, y la equidad se interpreta con las cifras desglosadas y las limitaciones de cobertura.
- **¿Por qué cuatro grupos?** Ofrecen mejor respaldo del grupo más pequeño y mayor silueta media de validación que cinco y ocho grupos. La silueta de entrenamiento sigue siendo baja (0.143).
