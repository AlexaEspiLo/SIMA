# Arquitectura

Pega este bloque en https://mermaid.live para exportarlo como imagen (PNG/SVG) y úsalo en tu entrega.

```mermaid
flowchart LR
    UPM[(Datos UPM<br/>.csv / .xlsx)] --> ETL[ETL<br/>etl/etl.py]
    ETL --> S3raw[(S3<br/>raw / processed)]
    ETL --> PROC[data/processed<br/>eventos.csv]
    PROC --> ML[Modelo no supervisado<br/>PCA + K-Means / Ward / GMM<br/>ml/train.py]
    ML --> ART[ml/artifacts<br/>model.joblib, métricas,<br/>asignaciones, perfiles]
    ART --> S3m[(S3<br/>models)]
    ART --> LOAD[api/load_data.py]
    LOAD --> PG[(PostgreSQL)]
    PG --> API[API REST<br/>FastAPI + SQLAlchemy]
    ART --> API
    API --> LLM[IA generativa<br/>explicación de grupos]
    API --> UI[Tablero<br/>Streamlit]
    UI --> USR((Tomador de<br/>decisiones))

    subgraph EC2[AWS EC2]
        API
        UI
        PG
    end
```

## Metodología (CRISP-DM)
1. **Comprensión del negocio:** tipologías territoriales y cambio de régimen en eventos migratorios registrados.
2. **Comprensión de los datos:** reporte de calidad del ETL.
3. **Preparación:** proporciones, log del peso nacional, descarte de entidad-año con pocos eventos.
4. **Modelado:** PCA + K-Means / Ward / GMM, k = 2…8.
5. **Evaluación:** silueta, Davies-Bouldin, Calinski-Harabasz, estabilidad, split temporal, chequeo de tamaño.
6. **Despliegue:** API + tablero en EC2.
