"""Carga a la base de datos los resultados del ETL y del modelo.

Uso:  python -m api.load_data
(Actualiza las tablas de resultados en una transacción y conserva la bitácora.)
"""
from datetime import datetime
from pathlib import Path

import pandas as pd

from api.db import engine
from api.models import Base

PROCESADO = Path("data/processed")
ARTEFACTOS = Path("ml/artifacts")


def main():
    Base.metadata.create_all(engine)

    eventos = pd.read_csv(PROCESADO / "eventos.csv")
    serie = eventos.groupby(["anio", "mes", "entidad"], as_index=False)["eventos"].sum()

    asign = pd.read_csv(ARTEFACTOS / "assignments.csv")
    asign = asign[["entidad", "anio", "split", "cluster", "eventos_anio"]]

    perf = pd.read_csv(ARTEFACTOS / "profiles.csv")
    largo = perf.melt(id_vars="cluster", var_name="atributo", value_name="valor")

    cambios = pd.read_csv(ARTEFACTOS / "temporal_shift.csv")

    met = pd.read_csv(ARTEFACTOS / "metrics.csv")
    met["creado"] = datetime.utcnow()
    municipal = PROCESADO / "municipios.csv"
    tablas = {"registro_municipal": pd.read_csv(municipal) if municipal.exists() else pd.DataFrame(),
              "serie_mensual": serie, "cluster_assignments": asign, "cluster_profiles": largo,
              "temporal_shift": cambios, "model_runs": met}
    with engine.begin() as conexion:
        for tabla, datos in tablas.items():
            conexion.execute(Base.metadata.tables[tabla].delete())
            if not datos.empty:
                datos.to_sql(tabla, conexion, if_exists="append", index=False)

    print(f"[DB] cargado: {len(serie)} filas de serie, {len(asign)} asignaciones, "
          f"{len(largo)} valores de perfil, {len(cambios)} cambios, {len(met)} corridas de modelo")


if __name__ == "__main__":
    main()
