# Tipologías territoriales de eventos migratorios irregulares en México

Plataforma analítica con **aprendizaje no supervisado** (PCA + agrupamiento) sobre los registros oficiales de la
Unidad de Política Migratoria (UPM). Identifica tipologías territoriales y perfiles estacionales, evalúa si
cambiaron tras el cambio de volumen 2024-2025, y explica cada grupo en lenguaje natural con IA generativa.

- **SEAES rector:** Equidad social y de género. Para Puebla se muestran los conteos H/M y la proporción de eventos registrados de mujeres por municipio. La fuente clasifica por sexo y ubica el procedimiento administrativo. Estas proporciones describen los registros y no permiten estimar riesgo individual, discriminación ni prevalencia poblacional.
- **Alcance:** nacional (para comparar), con lectura enfocada en Puebla.
- **Limitación clave:** son registros administrativos de *eventos* de detección; no miden el flujo real ni personas únicas, y no implican causalidad.

## Arquitectura

```
data/raw ──► etl/etl.py ──► data/processed ──► ml/train.py ──► ml/artifacts
                 │                                   │              │
                 └────────── S3 (raw/processed/models) ◄────────────┘
                                                     │
                       api/load_data.py ──► PostgreSQL ◄── api/main.py (FastAPI) ◄── app/streamlit_app.py
                                                                  │
                                                         IA generativa (/explain)
```
Diagrama completo en `docs/arquitectura.md`.

## Estructura

```
etl/etl.py            Lee, limpia, valida y guarda (o genera datos sintéticos de prueba)
ml/features.py        Atributos normalizados (proporciones) por entidad-año
ml/train.py           PCA, K-Means/Ward/GMM, métricas, estabilidad, split temporal, chequeo de sesgo
api/                  FastAPI + SQLAlchemy + Pydantic (db.py, models.py, schemas.py, main.py, load_data.py)
app/streamlit_app.py  Tablero con vistas nacionales y un caso interactivo de Puebla
deploy/               setup_ec2.sh y servicios systemd
docs/                 Arquitectura y guion de demo
```

## Ejecución local con los cuadros oficiales

En Windows, desde la raíz del proyecto, usa un entorno con las dependencias de `requirements.txt`. Copia `.env.example` a `.env` la primera vez y configura `DATABASE_URL=sqlite:///./local.db`. Ejecuta en orden:

```powershell
.\venv\Scripts\python.exe -m etl.etl --input data/raw
.\venv\Scripts\python.exe -m ml.train --train-end 2024 --k 4
.\venv\Scripts\python.exe -m api.load_data
.\venv\Scripts\python.exe -m uvicorn api.main:app --port 8000
```

En otra terminal ejecuta `.\venv\Scripts\python.exe -m streamlit run app/streamlit_app.py`. En `http://localhost:8000/docs` prueba `GET /clusters/Puebla` y `GET /municipios/Puebla?anio=2026`. El tablero abre en `http://localhost:8501`.

La página web de resultados de Puebla está en `http://localhost:8000/resultados`. En EC2, abre `http://IP_PUBLICA:8000/resultados`.

### Fuentes y cobertura

El cuadro 3.2 de la Unidad de Política Migratoria está en `data/raw/cuadro32/`. Los archivos incluidos cubren enero–diciembre de 2023, 2024 y 2025 y enero–septiembre de 2026. El ETL verifica por mes y sexo que los municipios sumen el subtotal estatal y las entidades sumen el total nacional. Conserva por separado los dos niveles en `municipios.csv` y `eventos.csv`. Cuando existe la carpeta de cuadros 3.2, el cuadro 3.1 de referencia se excluye de la suma. Para reproducir el análisis anual anterior se conserva el tag Git `respaldo-antes-cuadro-32`.

La serie descriptiva conserva todos los meses publicados. El modelo compara enero–septiembre en los cuatro años y recalcula en esa ventana el mínimo de 30 eventos, las proporciones mensuales, el peso nacional y la proporción de mujeres. La unidad es una entidad en un periodo. El nombre histórico del campo `eventos_anio` corresponde al total dentro de la ventana del modelo. Los perfiles publicados son promedios del conjunto de entrenamiento.

### Selección e interpretación

K-Means agrupa perfiles por cercanía en el espacio estandarizado y reducido por PCA. Ward y GMM se conservan como comparadores. La corrida oficial usa **k = 4**, fijado después de comparar las tres variantes con los mismos 62 registros entidad-año de entrenamiento. El corte temporal permanece en 2024.

| Grupos | Silueta de entrenamiento | Silueta media en tres pliegues | ARI por remuestreo | Menor grupo, observaciones | 2023 a 2024 | 2024 a 2025 | 2024 a 2026 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 0.143 | 0.061 | 0.447 | 11 | 25 de 31 | 20 de 30 | 20 de 29 |
| 5 | 0.171 | 0.046 | 0.482 | 4 | 25 de 31 | 21 de 30 | 20 de 29 |
| 8 | 0.182 | 0.013 | 0.490 | 1 | 27 de 31 | 24 de 30 | 20 de 29 |

Cuatro grupos ofrecen mayor respaldo mínimo y mejor silueta media de validación, a cambio de una silueta de entrenamiento y un ARI de remuestreo menores. Las siluetas de los tres pliegues con k = 4 son 0.021, 0.094 y 0.067. La separación sigue siendo baja. Los pliegues reajustan escalado, PCA y centros. Son una comparación interna de candidatos, sin una estimación externa independiente. Las reasignaciones de 2025 y 2026 se reservan para el contraste descriptivo.

El grupo 5 del modelo anterior tenía cuatro observaciones de cuatro entidades, una mediana de 812 eventos y un pico medio de 46.2 % en septiembre. El grupo 7 tenía una observación, Jalisco en 2024, con 42 eventos y 22 en junio (52.4 %). El tablero muestra las observaciones y entidades distintas, el mínimo, la mediana y los picos para todos los grupos. Con cuatro grupos, los tamaños de entrenamiento son 20, 13, 11 y 18 observaciones.

### Línea base y alcance temporal

Con ocho grupos, 27 de 31 entidades cambiaron entre 2023 y 2024 (87.1 %), por encima de 24 de 30 en 2025 (80.0 %) y 20 de 29 en 2026 (69.0 %). Con cuatro grupos, la línea base es **25 de 31 (80.6 %)**, seguida de **20 de 30 (66.7 %)** y **20 de 29 (69.0 %)**. Al mantener las mismas 29 entidades para las tres comparaciones, se obtienen 23, 19 y 20 cambios. La alta reasignación dentro del entrenamiento y la baja separación impiden afirmar que los porcentajes posteriores demuestren un cambio geográfico excepcional. El contraste muestra asignaciones del mismo modelo y usa 2024 como referencia fija para 2025 y 2026.

### Equidad y denominadores

El tablero muestra los conteos de mujeres y el total con sexo registrado por municipio y por grupo del año elegido. El porcentaje por grupo divide la suma de eventos de mujeres entre la suma de eventos con sexo registrado de sus entidades. En los perfiles de entrenamiento, cada observación entidad-año aporta el mismo peso, por lo que esa media es una medida distinta. Se marcan como bases pequeñas los denominadores menores de 30 eventos. Es una señal de lectura: con 0 de 13, un registro adicional de una mujer movería la proporción cerca de siete puntos porcentuales. Los resultados siguen siendo descriptivos.

El asistente devuelve `fuente=plantilla` cuando el servicio de IA está inactivo o falla. Para probar una integración real, configura la clave y un modelo habilitado en tu cuenta. Compara la respuesta con los valores de `GET /perfiles`. El repositorio excluye el archivo de credenciales.

### Resultados de Puebla en enero–septiembre

El control contra el cuadro 3.1 reproduce los totales nacionales anuales de 2024 y 2025. En 26 de las 768 combinaciones entidad–mes los dos cuadros difieren. En 2024 el contraste afecta Durango y Guanajuato; en 2025, Ciudad de México y Coahuila. Puebla coincide en ambos años. Esta versión conserva los valores del cuadro 3.2, que concilian con sus propios subtotales municipales por sexo. La causa de las diferencias entre publicaciones queda por confirmar con la fuente.

| Año | Eventos | Proporción de mujeres | Grupo |
|---|---:|---:|---:|
| 2023 | 4,611 | 30.7 % | 3 |
| 2024 | 7,401 | 36.6 % | 2 |
| 2025 | 867 | 26.5 % | 2 |
| 2026 | 293 | 14.3 % | 0 |

Con cuatro grupos, Puebla conservó el grupo 2 en 2025 y pasó al grupo 0 en 2026. Enero fue el mes con más registros en 2024 y 2025 y julio lo fue en 2026. Los números de grupo son identificadores de esta corrida. Las cifras de 2026 son preliminares.

Con SQLite cargada, ejecuta `python -m tests.verificar_local` para comprobar la API, inferencia, conciliación municipal y ejecución de Streamlit sobre un puerto local temporal.

## Ejecución alternativa con datos sintéticos (en una copia separada)

```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # y pon DATABASE_URL=sqlite:///./local.db para probar sin PostgreSQL

python -m etl.etl --synthetic          # SOLO para probar. Con datos reales: python -m etl.etl --input data/raw
python -m ml.train --train-end 2023
python -m api.load_data
uvicorn api.main:app --port 8000       # terminal 1  -> http://localhost:8000/docs
streamlit run app/streamlit_app.py     # terminal 2  -> http://localhost:8501
```

> ⚠️ Los datos sintéticos son ficticios: el tablero muestra una advertencia roja mientras se usen.
> Nunca presentes sus resultados como oficiales.

## Con datos reales

1. Descarga las tablas de la UPM (eventos de personas en situación migratoria irregular) y ponlas en `data/raw/` (.csv o .xlsx).
2. El ETL reconoce columnas `anio/año`, `mes`, `entidad`, `eventos/total` (y opcionales `sexo`, `grupo_edad`, `nacionalidad`),
   y también tablas con **meses como columnas**. Si tus encabezados difieren, ajusta `ALIAS_COLUMNAS` en `etl/etl.py`.
3. Cada archivo debe ser una partición completa de los eventos; no mezcles tablas que cuenten lo mismo con desgloses distintos.
4. Lee el **reporte de calidad** que imprime el ETL: entidades sin datos, nombres no reconocidos, años con meses faltantes.
5. Ajusta `--train-end` al año que separa entrenamiento de prueba (por defecto 2023).

## Decisiones metodológicas

| Decisión | Por qué |
|---|---|
| Proporciones en vez de conteos | Para comparar perfiles, no tamaños |
| `log1p` del peso nacional | Suaviza el sesgo de las entidades grandes |
| Se descartan entidad-año con < 30 eventos | Con pocos eventos las proporciones mensuales son ruido |
| StandardScaler + PCA (90 % varianza) ajustados solo con entrenamiento | Evita fuga de información hacia el periodo de prueba |
| K-Means, Ward y GMM con k = 2…8 | Compara familias de algoritmos |
| Silueta, Davies-Bouldin, Calinski-Harabasz | Métricas internas (no hay etiquetas reales) |
| Estabilidad por 50 remuestreos del 80 % (ARI) | Mide si los grupos son robustos |
| Cuatro grupos en la corrida oficial (`--k 4`) | Mayor respaldo mínimo y mejor silueta media de los pliegues entre las tres variantes auditadas |
| Split temporal | Los años posteriores al corte se asignan a grupos ya aprendidos (cambio de régimen) |
| η² y ARI sin variable de tamaño | Chequeo de si los grupos son solo tamaño |

## Gobernanza y ética

- SIMA usa los cuadros estadísticos agregados publicados por SEGOB. La [ficha de la UPMRIP](https://portales.segob.gob.mx/es/PoliticaMigratoria/EvPerMigrIrreg) explica su origen administrativo y los resguardos en la publicación. Para una entidad pública, la [Ley General de Protección de Datos Personales en Posesión de Sujetos Obligados](https://www.diputados.gob.mx/LeyesBiblio/pdf/LGPDPPSO.pdf) es la referencia si se llegaran a tratar datos personales. SIMA trabaja con los cuadros públicos agregados y no incorpora expedientes ni identificadores individuales.
- Gemini recibe cifras agregadas y contexto público. Los secretos se guardan fuera de Git. En EC2, el archivo de configuración tiene permisos 600 y el acceso a S3 se realiza con el rol de instancia.
- El control de sesgo compara los grupos con y sin peso nacional. En la corrida con cuatro grupos, el ARI con y sin esa variable es 0.337. La medición describe sensibilidad del agrupamiento, y no evalúa discriminación ni igualdad de acceso.
- Lenguaje: "eventos registrados", sin asociar migración con delito.
- La IA recibe únicamente estadísticas de grupo; su instrucción prohíbe inferir sobre personas o causas.
- La interfaz muestra limitaciones y distingue datos sintéticos de reales.
- No se fusionan datos de seguridad pública, para evitar narrativas de criminalización.

## Despliegue en AWS (EC2)

La [guía para el laboratorio AWS](docs/despliegue_aws.md) explica cómo configurar Google Gemini, subir los cuadros y el modelo a S3, cargar PostgreSQL y verificar FastAPI y Streamlit en EC2.

1. EC2 Ubuntu **t3.small** o mayor. Security Group: 22 (solo tu IP), 8000 y 8501.
2. Sube el repo (git clone o scp) a `/home/ubuntu/SIMA`.
3. `bash deploy/setup_ec2.sh` (instala PostgreSQL, crea el entorno, corre el pipeline y activa los servicios).
4. Opcional: bucket S3 con rol IAM en la instancia y `S3_BUCKET` en `.env` para guardar `raw/`, `processed/` y `models/`.
5. Verifica: `http://<IP>:8000/docs` y `http://<IP>:8501`.

## Endpoints principales
`GET /health` · `GET /resumen` · `GET /metrics` · `GET /clusters?anio=` · `GET /clusters/{entidad}` ·
`GET /perfiles` · `GET /cambios` · `GET /equidad/grupos?anio=` · `GET /serie/nacional` · `GET /seasonality/{entidad}` ·
`POST /predict` · `POST /explain`

## Autor
Proyecto final, UTBIS Puebla. Autor: _(tu nombre)_.
