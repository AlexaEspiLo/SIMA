"""API REST del proyecto (FastAPI).

Arranque local:  uvicorn api.main:app --reload --port 8000
Documentación interactiva automática: http://localhost:8000/docs
"""
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

import joblib
import pandas as pd
import requests
from fastapi import Depends, FastAPI, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.db import SessionLocal, get_db
from api.models import (Asignacion, BitacoraConsulta, CambioTemporal, ModelRun,
                        PerfilCluster, RegistroMunicipal, SerieMensual)
from api.schemas import (AsignacionOut, ExplainIn, ExplainOut, MetricaOut,
                         PredictIn, PredictOut)
from ml.geo import normalizar_entidad

ARTEFACTOS = Path(os.getenv("ARTIFACTS_DIR", "ml/artifacts"))
PROCESADO = Path("data/processed")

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
    return {"meses": meses, "registros": [dict(f) for f in db.execute(consulta).mappings()]}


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


def _plantilla(cluster: int, perfil: dict, entidades: list) -> str:
    meses = {k: v for k, v in perfil.items() if k.startswith("mes_")}
    nombres = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
               "septiembre", "octubre", "noviembre", "diciembre"]
    texto = f"El grupo {cluster} reúne a {perfil.get('n_filas', '?'):.0f} registros entidad-año"
    if "share_nacional" in perfil:
        texto += f", con un peso nacional promedio de {perfil['share_nacional'] * 100:.1f}% de los eventos"
    texto += "."
    if meses:
        pico = max(meses, key=meses.get)
        texto += f" Su mes de mayor concentración es {nombres[int(pico[-2:]) - 1]} ({meses[pico] * 100:.1f}% del periodo comparable)."
    if entidades:
        texto += f" Ejemplos recientes: {', '.join(entidades[:6])}."
    return texto + " Son eventos registrados por la autoridad, no una medición del flujo real."


def _explicar_con_llm(cluster: int, perfil: dict, entidades: list) -> Optional[str]:
    llave = os.getenv("GEMINI_API_KEY")
    if not llave:
        return None
    try:
        modelo = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
        datos = json.dumps({"grupo": cluster, "perfil": perfil, "entidades_ejemplo": entidades[:10]},
                           ensure_ascii=False)
        respuesta = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
            headers={"x-goog-api-key": llave}, timeout=(4, 35), allow_redirects=False,
            json={"systemInstruction": {"parts": [{"text": SISTEMA_LLM}]},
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
    texto = _explicar_con_llm(entrada.cluster, perfil, ents)
    if texto:
        return ExplainOut(cluster=entrada.cluster, explicacion=texto, fuente="llm")
    return ExplainOut(cluster=entrada.cluster, explicacion=_plantilla(entrada.cluster, perfil, ents),
                      fuente="plantilla")
