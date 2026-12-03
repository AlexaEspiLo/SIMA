"""Tablas de la base de datos (SQLAlchemy 2.0)."""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ModelRun(Base):
    """Una fila por algoritmo y k evaluado (tabla comparativa de métricas)."""
    __tablename__ = "model_runs"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    creado: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    algoritmo: Mapped[str] = mapped_column(String(20))
    k: Mapped[int] = mapped_column(Integer)
    silhouette: Mapped[float] = mapped_column(Float, nullable=True)
    davies_bouldin: Mapped[float] = mapped_column(Float, nullable=True)
    calinski_harabasz: Mapped[float] = mapped_column(Float, nullable=True)
    estabilidad: Mapped[float] = mapped_column(Float, nullable=True)
    es_final: Mapped[bool] = mapped_column(Boolean, default=False)


class Asignacion(Base):
    """Grupo asignado a cada entidad en cada año."""
    __tablename__ = "cluster_assignments"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    entidad: Mapped[str] = mapped_column(String(60), index=True)
    anio: Mapped[int] = mapped_column(Integer, index=True)
    split: Mapped[str] = mapped_column(String(20))
    cluster: Mapped[int] = mapped_column(Integer)
    eventos_anio: Mapped[float] = mapped_column(Float, nullable=True)


class PerfilCluster(Base):
    """Perfil promedio de cada grupo, en formato largo (cluster, atributo, valor)."""
    __tablename__ = "cluster_profiles"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    cluster: Mapped[int] = mapped_column(Integer, index=True)
    atributo: Mapped[str] = mapped_column(String(40))
    valor: Mapped[float] = mapped_column(Float, nullable=True)


class CambioTemporal(Base):
    """Cambio de grupo de cada entidad en los años de prueba vs su último año de entrenamiento."""
    __tablename__ = "temporal_shift"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    entidad: Mapped[str] = mapped_column(String(60), index=True)
    anio: Mapped[int] = mapped_column(Integer)
    cluster: Mapped[int] = mapped_column(Integer)
    anio_ref: Mapped[int] = mapped_column(Integer)
    cluster_ref: Mapped[int] = mapped_column(Integer)
    cambio: Mapped[int] = mapped_column(Integer)


class SerieMensual(Base):
    """Eventos mensuales por entidad (serie histórica limpia del ETL)."""
    __tablename__ = "serie_mensual"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    anio: Mapped[int] = mapped_column(Integer, index=True)
    mes: Mapped[int] = mapped_column(Integer)
    entidad: Mapped[str] = mapped_column(String(60), index=True)
    eventos: Mapped[float] = mapped_column(Float)


class RegistroMunicipal(Base):
    __tablename__ = "registro_municipal"
    id: Mapped[int] = mapped_column(primary_key=True)
    entidad: Mapped[str] = mapped_column(String(60), index=True)
    municipio: Mapped[str] = mapped_column(String(180))
    anio: Mapped[int] = mapped_column(Integer, index=True)
    mes: Mapped[int] = mapped_column(Integer)
    sexo: Mapped[str] = mapped_column(String(12))
    eventos: Mapped[int] = mapped_column(Integer)


class BitacoraConsulta(Base):
    """Registro de consultas a la API (trazabilidad)."""
    __tablename__ = "request_log"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    creado: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    metodo: Mapped[str] = mapped_column(String(10))
    ruta: Mapped[str] = mapped_column(String(200))
    status: Mapped[int] = mapped_column(Integer)
