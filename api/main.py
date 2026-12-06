"""API REST del proyecto (FastAPI).

Arranque local:  uvicorn api.main:app --reload --port 8000
Documentación interactiva automática: http://localhost:8000/docs
"""
import json
import os
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import List, Optional

import joblib
import pandas as pd
import requests
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from api.db import SessionLocal, get_db
from api.models import (Asignacion, BitacoraConsulta, CambioTemporal, ModelRun,
                        PerfilCluster, RegistroMunicipal, SerieMensual)
from api.schemas import (AsignacionOut, ExplainIn, ExplainOut, MetricaOut,
                         PredictIn, PredictOut)
from ml.geo import normalizar_entidad

ARTEFACTOS = Path(os.getenv("ARTIFACTS_DIR", "ml/artifacts"))
PROCESADO = Path("data/processed")
UMBRAL_BASE_BAJA = 30

SISTEMA_LLM = (
    "Eres un analista de datos que explica resultados de agrupamiento a tomadores de decisiones "
    "no técnicos. Usa SOLO las estadísticas que se te proporcionan; no inventes cifras ni causas. "
    "Los datos son registros administrativos agregados de EVENTOS registrados (no miden el flujo real "
    "ni personas únicas). No hagas afirmaciones sobre individuos ni asocies migración con delito. "
    "Responde en español claro, máximo 130 palabras: qué caracteriza al grupo, qué meses concentran "
    "más eventos, y una advertencia breve de interpretación."
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    ruta = ARTEFACTOS / "model.joblib"
    app.state.modelo = joblib.load(ruta) if ruta.exists() else None
    yield


app = FastAPI(
    title="API de tipologías territoriales de eventos migratorios",
    description="Resultados de aprendizaje no supervisado sobre registros oficiales de la UPM.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def bitacora(request: Request, call_next):
    respuesta = await call_next(request)
    if request.url.path not in ("/health", "/docs", "/openapi.json"):
        try:
            with SessionLocal() as db:
                db.add(BitacoraConsulta(metodo=request.method, ruta=str(request.url.path)[:200],
                                        status=respuesta.status_code))
                db.commit()
        except Exception:
            pass  # la bitácora nunca debe tumbar la API
    return respuesta


def _resumen() -> dict:
    ruta = ARTEFACTOS / "summary.json"
    return json.loads(ruta.read_text()) if ruta.exists() else {}


@app.get("/resultados", response_class=FileResponse, include_in_schema=False)
def pagina_resultados():
    return FileResponse(Path(__file__).with_name("resultados.html"), media_type="text/html")


@app.get("/health")
def health():
    r = _resumen()
    return {"status": "ok", "modelo_cargado": app.state.modelo is not None,
            "origen_datos": r.get("origen_datos", "desconocido")}


@app.get("/resumen")
def resumen():
    """Resumen del modelo final: k, métricas, estabilidad y chequeos de sesgo."""
    r = _resumen()
    if not r:
        raise HTTPException(404, "Aún no hay modelo entrenado. Ejecuta python -m ml.train")
    return r


@app.get("/metrics", response_model=List[MetricaOut])
def metrics(db: Session = Depends(get_db)):
    return db.execute(select(ModelRun).order_by(ModelRun.algoritmo, ModelRun.k)).scalars().all()


@app.get("/clusters", response_model=List[AsignacionOut])
def clusters(anio: Optional[int] = None, db: Session = Depends(get_db)):
    q = select(Asignacion).order_by(Asignacion.anio, Asignacion.entidad)
    if anio is not None:
        q = q.where(Asignacion.anio == anio)
    return db.execute(q).scalars().all()


@app.get("/clusters/{entidad}", response_model=List[AsignacionOut])
def cluster_de_entidad(entidad: str, db: Session = Depends(get_db)):
    ent = normalizar_entidad(entidad)
    if ent is None:
        raise HTTPException(404, f"Entidad no reconocida: {entidad}")
    filas = db.execute(select(Asignacion).where(Asignacion.entidad == ent).order_by(Asignacion.anio)).scalars().all()
    if not filas:
        raise HTTPException(404, f"Sin datos para {ent} (puede haberse descartado por pocos eventos).")
    return filas


@app.get("/perfiles")
def perfiles(db: Session = Depends(get_db)):
    filas = db.execute(select(PerfilCluster)).scalars().all()
    salida = {}
    for f in filas:
        salida.setdefault(f.cluster, {})[f.atributo] = f.valor
    return {"perfiles": [{"cluster": c, **v} for c, v in sorted(salida.items())]}


@app.get("/cambios")
def cambios(db: Session = Depends(get_db)):
    filas = db.execute(select(CambioTemporal).order_by(CambioTemporal.anio, CambioTemporal.entidad)).scalars().all()
    return [{c.name: getattr(f, c.name) for c in f.__table__.columns if c.name != "id"} for f in filas]


@app.get("/serie/nacional")
def serie_nacional(db: Session = Depends(get_db)):
    filas = db.execute(select(SerieMensual.anio, SerieMensual.mes, SerieMensual.eventos)).all()
    if not filas:
        raise HTTPException(404, "Sin serie cargada. Ejecuta python -m api.load_data")
    df = pd.DataFrame(filas, columns=["anio", "mes", "eventos"]).groupby(["anio", "mes"], as_index=False).sum()
    return df.to_dict(orient="records")


@app.get("/seasonality/{entidad}")
def estacionalidad(entidad: str, db: Session = Depends(get_db)):
    ent = normalizar_entidad(entidad)
    if ent is None:
        raise HTTPException(404, f"Entidad no reconocida: {entidad}")
    filas = db.execute(select(SerieMensual.anio, SerieMensual.mes, SerieMensual.eventos)
                       .where(SerieMensual.entidad == ent)).all()
    if not filas:
        raise HTTPException(404, f"Sin datos para {ent}")
    df = pd.DataFrame(filas, columns=["anio", "mes", "eventos"]).groupby(["anio", "mes"], as_index=False).sum()
    total = df.groupby("anio")["eventos"].transform("sum")
    df["proporcion_del_anio"] = df["eventos"].div(total.where(total > 0)).fillna(0)
    return {"entidad": ent, "serie": df.to_dict(orient="records")}


@app.get("/municipios/{entidad}")
def municipios(entidad: str, anio: int, db: Session = Depends(get_db)):
    ent = normalizar_entidad(entidad)
    if ent is None:
        raise HTTPException(404, "Entidad no reconocida")
    meses = _resumen().get("meses_comparables", list(range(1, 13)))
    r = RegistroMunicipal
    consulta = (select(r.municipio, r.sexo, func.sum(r.eventos).label("eventos"))
                .where(r.entidad == ent, r.anio == anio, r.mes.in_(meses))
                .group_by(r.municipio, r.sexo).order_by(r.municipio, r.sexo))
    return {"meses": meses, "umbral_base_baja": UMBRAL_BASE_BAJA,
            "registros": [dict(f) for f in db.execute(consulta).mappings()]}



@app.get("/equidad/grupos")
def equidad_por_grupo(anio: int, db: Session = Depends(get_db)):
    """Suma eventos con sexo publicado entre las entidades asignadas a cada grupo."""
    meses = _resumen().get("meses_comparables", list(range(1, 13)))
    r = RegistroMunicipal
    por_entidad = (
        select(r.entidad, func.sum(r.eventos).label("eventos"),
               func.sum(case((r.sexo == "Mujer", r.eventos), else_=0)).label("mujeres"))
        .where(r.anio == anio, r.mes.in_(meses), r.sexo.in_(("Hombre", "Mujer")))
        .group_by(r.entidad)
        .subquery()
    )
    a = Asignacion
    consulta = (
        select(a.cluster.label("grupo"), func.count().label("entidades_asignadas"),
               func.count(case((por_entidad.c.eventos > 0, 1))).label("entidades_con_datos"),
               func.coalesce(func.sum(por_entidad.c.eventos), 0).label("eventos_con_sexo"),
               func.coalesce(func.sum(por_entidad.c.mujeres), 0).label("eventos_mujeres"))
        .select_from(a)
        .outerjoin(por_entidad, por_entidad.c.entidad == a.entidad)
        .where(a.anio == anio)
        .group_by(a.cluster)
        .order_by(a.cluster)
    )
    return {"anio": anio, "umbral_base_baja": UMBRAL_BASE_BAJA,
            "grupos": [dict(fila) for fila in db.execute(consulta).mappings()]}


@app.post("/predict", response_model=PredictOut)
def predict(entrada: PredictIn):
    m = app.state.modelo
    if m is None:
        raise HTTPException(503, "Modelo no cargado. Ejecuta python -m ml.train y reinicia la API.")
    faltan = [c for c in m["feature_cols"] if c not in entrada.features]
    if faltan:
        raise HTTPException(422, f"Faltan atributos: {faltan}")
    x = pd.DataFrame([entrada.features], columns=m["feature_cols"])
    z = m["pca"].transform(m["scaler"].transform(x))
    cluster = int(m["label_map"][m["kmeans"].predict(z)[0]])
    return PredictOut(cluster=cluster, atributos_usados=m["feature_cols"])


NOMBRES_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio",
                 "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")


def _plantilla(cluster: int, perfil: dict, entidades: list) -> str:
    meses = {k: v for k, v in perfil.items() if k.startswith("mes_")}
    texto = f"El grupo {cluster} reúne a {perfil.get('n_filas', '?'):.0f} registros entidad-año"
    if "share_nacional" in perfil:
        texto += f", con un peso nacional promedio de {perfil['share_nacional'] * 100:.1f}% de los eventos"
    texto += "."
    if meses:
        pico = max(meses, key=meses.get)
        texto += f" Su mes de mayor concentración es {NOMBRES_MESES[int(pico[-2:]) - 1]} ({meses[pico] * 100:.1f}% del periodo comparable)."
    if entidades:
        texto += f" Ejemplos recientes: {', '.join(entidades[:6])}."
    return texto + " Son eventos registrados por la autoridad, no una medición del flujo real."


def _generar_con_gemini(sistema: str, datos: str, modelo: str) -> Optional[str]:
    llave = os.getenv("GEMINI_API_KEY")
    if not llave:
        return None
    try:
        respuesta = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
            headers={"x-goog-api-key": llave}, timeout=(4, 35), allow_redirects=False,
            json={"systemInstruction": {"parts": [{"text": sistema}]},
                  "contents": [{"role": "user", "parts": [{"text": datos}]}]},
        )
        respuesta.raise_for_status()
        candidatos = respuesta.json().get("candidates", [])
        if not candidatos or candidatos[0].get("finishReason") != "STOP":
            return None
        partes = candidatos[0].get("content", {}).get("parts", [])
        return " ".join(p.get("text", "") for p in partes if not p.get("thought")).strip() or None
    except (requests.RequestException, ValueError):
        return None


@app.post("/explain", response_model=ExplainOut)
def explicar(entrada: ExplainIn, db: Session = Depends(get_db)):
    filas = db.execute(select(PerfilCluster).where(PerfilCluster.cluster == entrada.cluster)).scalars().all()
    if not filas:
        raise HTTPException(404, f"No existe el grupo {entrada.cluster}")
    perfil = {f.atributo: f.valor for f in filas}
    ultimo = db.execute(select(Asignacion.anio).order_by(Asignacion.anio.desc()).limit(1)).scalar()
    ents = db.execute(select(Asignacion.entidad).where(
        Asignacion.cluster == entrada.cluster, Asignacion.anio == ultimo)).scalars().all()
    datos = json.dumps({"grupo": entrada.cluster, "perfil": perfil, "entidades_ejemplo": ents[:10]},
                       ensure_ascii=False)
    modelo = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    texto = _generar_con_gemini(SISTEMA_LLM, datos, modelo)
    if texto:
        return ExplainOut(cluster=entrada.cluster, explicacion=texto, fuente="llm")
    return ExplainOut(cluster=entrada.cluster, explicacion=_plantilla(entrada.cluster, perfil, ents),
                      fuente="plantilla")


SISTEMA_ANALISIS_PUEBLA = (
    "Redacta en español claro un análisis de Puebla de 160 a 220 palabras, en tres párrafos "
    "de texto plano: resultados observados, contexto gubernamental documentado y cómo "
    "investigar la relación. Usa únicamente el JSON suministrado. En la primera oración, "
    "copia el texto de ventana_comparable para decir qué meses se comparan. Menciona "
    "el total y el grupo de cada año de asignaciones_puebla, incluido el cambio "
    "más reciente. Usa nombres de meses en vez de números. Todos los conteos "
    "dados corresponden a esa ventana; evita las expresiones volumen anual y total anual. "
    "Escribe los conteos como enteros sin decimales. Compara volumen y "
    "asignaciones de K-Means, explica la silueta y respalda la lectura con al menos un "
    "pico mensual observado del estado de Puebla. Los perfiles promedio sirven de contexto "
    "y se expresan como proporciones, nunca como conteos observados. Distingue esos dos tipos "
    "de datos y aclara que los números de grupo son etiquetas. Si se aporta una línea base "
    "nacional, sitúa las reasignaciones posteriores frente a ella y no las interpretes "
    "como prueba de un cambio geográfico. Menciona las fuentes como "
    "[1] y [2] al usar su contexto. Una acción oficial documentada ofrece contexto, pero "
    "no está enlazada con los eventos individuales del cuadro ni demuestra causalidad. "
    "No atribuyas cambios a partidos, funcionarios, programas u operativos. No presupongas "
    "qué municipio detectó a las personas, no inventes fechas, causas ni cifras, y no "
    "interpretes estos conteos como personas únicas, flujo real ni medición del éxito de una política. "
    "Indica qué datos de operativos y de sedes de registro permitirían contrastar una hipótesis."
)

CONTEXTO_PUEBLA = [
    {"referencia": "[1] INM, comunicado del 12 de marzo de 2024",
     "hecho": "El INM informó una acción de verificación coordinada con la policía municipal de Ciudad Serdán, Puebla."},
    {"referencia": "[2] UPMRIP, Informe Ejecutivo del Pacto Mundial 2024–2025",
     "hecho": "El informe reúne acciones de distintos ámbitos, entre ellas servicios básicos, "
              "alojamiento y asesoría legal. Sus acciones son una unidad distinta de los "
              "procedimientos migratorios que cuenta el cuadro 3.2."},
]
BLOQUEO_ANALISIS = Lock()


@lru_cache(maxsize=1)
def _analisis_puebla_en_cache(datos: str, modelo: str) -> str:
    texto = _generar_con_gemini(SISTEMA_ANALISIS_PUEBLA, datos, modelo)
    if not texto:
        raise HTTPException(503, "Gemini no pudo generar el análisis. Intenta de nuevo más tarde.")
    return texto


@app.post("/resultados/analisis")
def analisis_puebla(db: Session = Depends(get_db)):
    if not os.getenv("GEMINI_API_KEY"):
        raise HTTPException(503, "Gemini está pendiente de configuración en el servidor.")
    resumen_modelo = _resumen()
    if resumen_modelo.get("origen_datos") != "real":
        raise HTTPException(409, "El análisis gubernamental requiere resultados con datos oficiales.")
    meses = resumen_modelo.get("meses_comparables", list(range(1, 13)))
    asignaciones = [AsignacionOut.model_validate(f).model_dump(exclude={"eventos_anio"})
                    | {"eventos_periodo_comparable": int(f.eventos_anio)}
                    for f in cluster_de_entidad("Puebla", db) if f.eventos_anio is not None]
    ids = sorted({fila["cluster"] for fila in asignaciones})
    perfiles_modelo = [
        {"grupo": perfil["cluster"],
         "proporciones_mensuales_entrenamiento": {
             clave: valor for clave, valor in perfil.items()
             if clave.startswith("mes_") and int(clave[-2:]) in meses and valor is not None}}
        for perfil in perfiles(db)["perfiles"] if perfil["cluster"] in ids
    ]
    serie = [{"anio": fila["anio"], "mes": NOMBRES_MESES[fila["mes"] - 1],
              "eventos": int(fila["eventos"])}
             for fila in estacionalidad("Puebla", db)["serie"] if fila["mes"] in meses]
    nombres_meses = [NOMBRES_MESES[mes - 1] for mes in meses]
    ventana = ", ".join(nombres_meses)
    if len(meses) > 1 and meses == list(range(meses[0], meses[-1] + 1)):
        ventana = f"de {nombres_meses[0]} a {nombres_meses[-1]} de cada año"
    datos = json.dumps({
        "ventana_comparable": ventana,
        "entrenado_hasta": resumen_modelo.get("train_end"),
        "grupos": resumen_modelo.get("k"),
        "silueta": resumen_modelo.get("silhouette"),
        "asignaciones_puebla": asignaciones,
        "eventos_mensuales_puebla": serie,
        "perfiles_promedio_de_entrenamiento": perfiles_modelo,
        "reasignaciones_nacionales": next(
            (item["transiciones"] for item in resumen_modelo.get("auditoria_kmeans", [])
             if item["k"] == resumen_modelo["k"]), [],
        ),
        "contexto_documentado": CONTEXTO_PUEBLA,
    }, ensure_ascii=False, sort_keys=True)
    db.close()
    modelo = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    with BLOQUEO_ANALISIS:
        texto = _analisis_puebla_en_cache(datos, modelo)
    return {"fuente": "llm", "analisis": texto}
