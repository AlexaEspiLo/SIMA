# Tipologías territoriales de eventos migratorios irregulares en México

Plataforma analítica con **aprendizaje no supervisado** (PCA + agrupamiento) sobre los registros oficiales de la
Unidad de Política Migratoria (UPM). Identifica tipologías territoriales y perfiles estacionales, evalúa si
cambiaron tras el cambio de volumen 2024-2025, y explica cada grupo en lenguaje natural con IA generativa.

- **SEAES rector:** Equidad social y de género (desagregación por sexo y edad; chequeo de que los grupos no sean solo tamaño).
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
app/streamlit_app.py  Tablero de 5 secciones
deploy/               setup_ec2.sh y servicios systemd
docs/                 Arquitectura y guion de demo
```

## Ejecución local (con datos sintéticos de prueba)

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
| k elegido por silueta con k ≥ 3 (`--k-min-select`) | Interpretabilidad; se puede forzar con `--k` |
| Split temporal | Los años posteriores al corte se asignan a grupos ya aprendidos (cambio de régimen) |
| η² y ARI sin variable de tamaño | Chequeo de si los grupos son solo tamaño |

## Gobernanza y ética
- Solo datos agregados, sin información personal.
- Lenguaje: "eventos registrados", sin asociar migración con delito.
- La IA recibe únicamente estadísticas de grupo; su instrucción prohíbe inferir sobre personas o causas.
- La interfaz muestra limitaciones y distingue datos sintéticos de reales.
- No se fusionan datos de seguridad pública, para evitar narrativas de criminalización.

## Despliegue en AWS (EC2)

1. EC2 Ubuntu **t3.small** o mayor. Security Group: 22 (solo tu IP), 8000 y 8501.
2. Sube el repo (git clone o scp) a `/home/ubuntu/migra-clusters`.
3. `bash deploy/setup_ec2.sh` (instala PostgreSQL, crea el entorno, corre el pipeline y activa los servicios).
4. Opcional: bucket S3 con rol IAM en la instancia y `S3_BUCKET` en `.env` para guardar `raw/`, `processed/` y `models/`.
5. Verifica: `http://<IP>:8000/docs` y `http://<IP>:8501`.

## Endpoints principales
`GET /health` · `GET /resumen` · `GET /metrics` · `GET /clusters?anio=` · `GET /clusters/{entidad}` ·
`GET /perfiles` · `GET /cambios` · `GET /serie/nacional` · `GET /seasonality/{entidad}` ·
`POST /predict` · `POST /explain`

## Autor
Proyecto final, UTBIS Puebla. Autor: _(tu nombre)_.
