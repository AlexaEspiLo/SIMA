"""Carga a la base de datos los resultados del ETL y del modelo.

Uso:  python -m api.load_data
(Recrea las tablas: es seguro repetirlo cada vez que reentrenes.)
"""
from datetime import datetime
from pathlib import Path

import pandas as pd

from api.db import engine
from api.models import Base

PROCESADO = Path("data/processed")
ARTEFACTOS = Path("ml/artifacts")


def main():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    eventos = pd.read_csv(PROCESADO / "eventos.csv")
    serie = eventos.groupby(["anio", "mes", "entidad"], as_index=False)["eventos"].sum()
    serie.to_sql("serie_mensual", engine, if_exists="append", index=False)

    asign = pd.read_csv(ARTEFACTOS / "assignments.csv")
    asign[["entidad", "anio", "split", "cluster", "eventos_anio"]].to_sql(
        "cluster_assignments", engine, if_exists="append", index=False)

    perf = pd.read_csv(ARTEFACTOS / "profiles.csv")
    largo = perf.melt(id_vars="cluster", var_name="atributo", value_name="valor")
    largo.to_sql("cluster_profiles", engine, if_exists="append", index=False)

    cambios = pd.read_csv(ARTEFACTOS / "temporal_shift.csv")
    if len(cambios):
        cambios.to_sql("temporal_shift", engine, if_exists="append", index=False)

    met = pd.read_csv(ARTEFACTOS / "metrics.csv")
    met["creado"] = datetime.utcnow()
    met.to_sql("model_runs", engine, if_exists="append", index=False)

    print(f"[DB] cargado: {len(serie)} filas de serie, {len(asign)} asignaciones, "
          f"{len(largo)} valores de perfil, {len(cambios)} cambios, {len(met)} corridas de modelo")


if __name__ == "__main__":
    main()
