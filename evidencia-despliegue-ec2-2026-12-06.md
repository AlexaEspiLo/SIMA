# Evidencia del despliegue de SIMA en EC2

Verificación inicial del 6 de diciembre de 2026 con el commit `850878a`. Se amplió la verificación con el caso de Puebla y la navegación de regreso desde Streamlit.

## S3

El ETL y el entrenamiento subieron archivos a `raw/`, `processed/` y `models/` en `sima-migraflow-akel-bucket`. La comparación SHA-256 confirmó que estas ocho copias de S3 coinciden con sus archivos en EC2.

- Los cuatro CSV oficiales en `raw/cuadro32/` para 2023–2026.
- `processed/eventos.csv` y `processed/municipios.csv`.
- `models/model.joblib` y `models/summary.json`.

## PostgreSQL

La carga registró 1,440 filas de la serie, 121 asignaciones, 96 valores de perfil, 59 cambios y 21 corridas. La consulta de Puebla devolvió estos resultados para enero a septiembre.

| Año | Eventos | Grupo |
| --- | ---: | ---: |
| 2023 | 4,611 | 3 |
| 2024 | 7,401 | 2 |
| 2025 | 867 | 2 |
| 2026 | 293 | 4 |

## FastAPI y Streamlit

Los dos servicios están activos y habilitados para arrancar con EC2. Las unidades instaladas usan la ruta real `/home/ubuntu/SIMA`.

- [Estado de FastAPI](http://98.81.179.135:8000/health) devolvió HTTP 200, `modelo_cargado: true` y `origen_datos: real`.
- [Consulta de Puebla](http://98.81.179.135:8000/clusters/Puebla) devolvió los cuatro registros de PostgreSQL.
- [Tablero Streamlit](http://98.81.179.135:8501/) y su comprobación de salud devolvieron HTTP 200 desde Windows. La prueba de la aplicación en EC2 cargó sin excepciones y mostró el selector municipal de Puebla.

## Gemini

En EC2, `POST /explain` y `POST /resultados/analisis` devolvieron `fuente=llm`. La prueba de contrastación confirmó los cuatro totales comparables de Puebla y 130 eventos durante febrero de 2024 en la serie mensual. El análisis se genera a partir de estadísticas agregadas y fuentes públicas.

## Evaluación y calidad de datos de la corrida inicial

La prueba integral con los datos oficiales y PostgreSQL en EC2 validó la API, el esquema OpenAPI, la predicción que reproduce la asignación guardada, la conciliación de los cuatro años de Puebla y el renderizado del tablero. Una copia del cuadro oficial con un evento adicional en el detalle municipal fue rechazada por falta de conciliación. Puede reproducirse con `python -m tests.verificar_local` desde la raíz del proyecto y con la base ya cargada.

El modelo seleccionó ocho grupos entre los candidatos K-Means elegibles. Su silueta es 0.182 y el ARI de remuestreo es 0.490. Las siluetas de tres pliegues están cerca de cero. La comparación con y sin peso nacional obtuvo un ARI de 0.522. Estas métricas orientan una lectura exploratoria y dejan visible la influencia del peso relativo en el agrupamiento.

## Caso Puebla para la demostración

La pestaña **Caso Puebla** usa el filtro de año y permite seleccionar la sede del procedimiento para consultar su total y la proporción de eventos de mujeres. La prueba del tablero confirmó los valores de 293, 867 y 4,611 eventos para 2026, 2025 y 2023. El botón **Volver a resultados** está configurado para la URL pública de la página. El [guion de demostración](docs/guion_demo.md) explica cómo recorrer datos, modelo, equidad y Gemini en siete minutos.

## Revisión de cuatro grupos

Se compararon K-Means con 4, 5 y 8 grupos en EC2 sin alterar el despliegue durante las pruebas. Con ocho grupos, 27 de 31 entidades cambiaron entre 2023 y 2024, frente a 24 de 30 en 2025 y 20 de 29 en 2026. K-Means con cuatro grupos mantuvo al menos 11 observaciones por grupo en entrenamiento y obtuvo la mejor silueta media de validación (0.061) entre las tres variantes. La separación sigue siendo baja.

La corrida de cuatro grupos produjo 25 de 31 reasignaciones entre 2023 y 2024, 20 de 30 entre 2024 y 2025 y 20 de 29 entre 2024 y 2026. La asignación de Puebla es 3, 2, 2 y 0. Los totales se mantienen en 4,611, 7,401, 867 y 293 eventos. Se comprobó en una base temporal que las asignaciones, el desglose agrupado por sexo y el tablero coinciden con los datos de entrada. Xicotepec, Puebla, muestra 0 eventos de mujeres de 13 registrados en 2026, con el aviso de base pequeña.