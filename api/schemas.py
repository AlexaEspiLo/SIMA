"""Esquemas Pydantic: validan lo que entra y sale de la API."""
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, FiniteFloat


class AsignacionOut(BaseModel):
    entidad: str
    anio: int
    split: str
    cluster: int
    eventos_anio: Optional[float] = None

    model_config = {"from_attributes": True}


class MetricaOut(BaseModel):
    algoritmo: str
    k: int
    silhouette: Optional[float] = None
    davies_bouldin: Optional[float] = None
    calinski_harabasz: Optional[float] = None
    estabilidad: Optional[float] = None
    es_final: bool

    model_config = {"from_attributes": True}


class PredictIn(BaseModel):
    features: Dict[str, FiniteFloat] = Field(
        ..., description="Valores de los atributos del modelo (ver GET /resumen -> columnas_modelo)")


class PredictOut(BaseModel):
    cluster: int
    atributos_usados: List[str]


class ExplainIn(BaseModel):
    cluster: int = Field(..., ge=0, description="Número de grupo a explicar")


class ExplainOut(BaseModel):
    cluster: int
    explicacion: str
    fuente: str  # "llm" o "plantilla"
