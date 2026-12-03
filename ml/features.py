"""Construcción de atributos (features) por entidad y año.

Idea central: comparar PERFILES, no tamaños. Por eso todo se expresa como proporción:
  - share_nacional: qué fracción de los eventos del país ocurrió en la entidad ese año
  - mes_01..mes_12: cómo se reparten los eventos de la entidad a lo largo del año (suman 1)
  - share_mujeres / share_menores: composición (solo si el ETL trae esos desgloses)
"""
import numpy as np
import pandas as pd

from ml import geo

MESES_COLS = [f"mes_{m:02d}" for m in range(1, 13)]
MIN_EVENTOS = 30  # entidad-año con menos eventos se descarta: sus proporciones son ruido


def _proporcion(df, col, es_objetivo, nombre):
    d = df.dropna(subset=[col]).copy()
    d["_obj"] = d[col].map(lambda v: bool(es_objetivo(geo._norm(v))))
    d["_ev_obj"] = d["eventos"].where(d["_obj"], 0)
    g = d.groupby(["entidad", "anio"])[["_ev_obj", "eventos"]].sum()
    g[nombre] = np.where(g["eventos"] > 0, g["_ev_obj"] / g["eventos"], np.nan)
    return g[[nombre]].reset_index()


def _es_mujer(n):
    return n.startswith("muj") or n.startswith("fem")


def _es_menor(n):
    return any(t in n for t in ("menor", "nna", "nino", "adolesc")) or n in {"0 11", "12 17", "0 17"}


def construir_features(df: pd.DataFrame, min_eventos: int = MIN_EVENTOS) -> pd.DataFrame:
    base = df.groupby(["entidad", "anio", "mes"], as_index=False)["eventos"].sum()
    piv = base.pivot_table(index=["entidad", "anio"], columns="mes", values="eventos", aggfunc="sum", fill_value=0)
    for m in range(1, 13):
        if m not in piv.columns:
            piv[m] = 0
    piv = piv[list(range(1, 13))]
    piv.columns = MESES_COLS

    F = piv.copy()
    F["eventos_anio"] = F[MESES_COLS].sum(axis=1)
    F = F.reset_index()
    nacional = F.groupby("anio")["eventos_anio"].sum().rename("eventos_nacional").reset_index()
    F = F.merge(nacional, on="anio")
    F = F[F["eventos_anio"] >= min_eventos].copy()

    F[MESES_COLS] = F[MESES_COLS].div(F["eventos_anio"], axis=0)
    F["share_nacional"] = F["eventos_anio"] / F["eventos_nacional"]
    F["log_share_nacional"] = np.log1p(100 * F["share_nacional"])  # suaviza el sesgo de las entidades grandes

    if "sexo" in df.columns:
        F = F.merge(_proporcion(df, "sexo", _es_mujer, "share_mujeres"), on=["entidad", "anio"], how="left")
    if "grupo_edad" in df.columns:
        F = F.merge(_proporcion(df, "grupo_edad", _es_menor, "share_menores"), on=["entidad", "anio"], how="left")

    # Si una proporción opcional quedó incompleta, se rellena con la mediana (y se documenta en el README)
    for c in ("share_mujeres", "share_menores"):
        if c in F.columns:
            F[c] = F[c].fillna(F[c].median())
    return F.sort_values(["anio", "entidad"]).reset_index(drop=True)


def columnas_modelo(F: pd.DataFrame, incluir_tamano: bool = True):
    cols = (["log_share_nacional"] if incluir_tamano else []) + MESES_COLS
    cols += [c for c in ("share_mujeres", "share_menores") if c in F.columns]
    return cols


def columnas_interpretables(F: pd.DataFrame):
    return [c for c in ["share_nacional"] + MESES_COLS + ["share_mujeres", "share_menores"] if c in F.columns]
