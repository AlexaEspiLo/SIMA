"""ETL de eventos migratorios (UPM).

Uso (desde la raíz del repo):
    python -m etl.etl --input data/raw            # datos reales
    python -m etl.etl --synthetic                 # datos SINTÉTICOS solo para probar el pipeline
    python -m etl.etl --input data/raw --s3-bucket mi-bucket

Formato final (data/processed/eventos.csv), una fila por combinación:
    anio, mes, entidad, eventos [, sexo] [, grupo_edad] [, nacionalidad]

Cada archivo de entrada debe ser una partición COMPLETA de los eventos (por ejemplo, todas las
entidades por mes con desglose por sexo). No mezcles en una misma carpeta tablas que cuenten lo
mismo con desgloses distintos, porque los eventos se sumarían dos veces.
"""
import argparse
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

from ml import geo

PROCESADO = Path("data/processed")

# Nombres de columna aceptados (ya normalizados: sin acentos, minúsculas, con guion bajo).
ALIAS_COLUMNAS = {
    "anio": ["anio", "ano", "year", "periodo"],
    "mes": ["mes", "month"],
    "entidad": ["entidad", "entidad_federativa", "estado", "entidad_de_registro", "entidad_federativa_de_registro"],
    "eventos": ["eventos", "total", "cantidad", "personas", "numero_de_eventos", "eventos_totales"],
    "sexo": ["sexo", "genero"],
    "grupo_edad": ["grupo_edad", "grupo_de_edad", "edad", "grupo_etario"],
    "nacionalidad": ["nacionalidad", "pais_nacionalidad", "nacionalidad_de_la_persona"],
}
MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dic": 12,
}


def _col(c) -> str:
    return geo._norm(c).replace(" ", "_")


def _mes_a_num(valor):
    """Convierte 'Enero', 'ene', '1' o 1 en el número de mes (o NaN)."""
    if pd.isna(valor):
        return np.nan
    v = geo._norm(valor)
    if v in MESES:
        return MESES[v]
    try:
        m = int(float(v))
        return m if 1 <= m <= 12 else np.nan
    except ValueError:
        return np.nan


def leer_archivo(ruta: Path) -> pd.DataFrame:
    if ruta.suffix.lower() in (".xlsx", ".xls"):
        hojas = pd.read_excel(ruta, sheet_name=None)
        partes = []
        for nombre, d in hojas.items():
            d = d.copy()
            d["_hoja"] = nombre
            partes.append(d)
        df = pd.concat(partes, ignore_index=True)
    else:
        try:
            df = pd.read_csv(ruta, encoding="utf-8")
        except UnicodeDecodeError:
            df = pd.read_csv(ruta, encoding="latin-1")
    df["_fuente"] = ruta.name
    return df


def estandarizar(df: pd.DataFrame) -> pd.DataFrame:
    """Renombra columnas a nombres canónicos y convierte formato ancho (meses en columnas) a largo."""
    mapa = {}
    for c in df.columns:
        nc = _col(c)
        for canon, alias in ALIAS_COLUMNAS.items():
            if nc in alias and canon not in mapa.values():
                mapa[c] = canon
                break
    df = df.rename(columns=mapa)

    # Formato ancho: una columna por mes (Enero, Febrero, ...)
    cols_mes = [c for c in df.columns if isinstance(c, str) and geo._norm(c) in MESES]
    if "mes" not in df.columns and len(cols_mes) >= 6:
        df = df.drop(columns=["eventos"], errors="ignore")  # una columna 'Total' se recalcula sumando meses
        ids = [c for c in df.columns if c not in cols_mes]
        df = df.melt(id_vars=ids, value_vars=cols_mes, var_name="mes", value_name="eventos")

    # Año: columna 'anio' o, si no existe, se busca en el nombre del archivo / hoja
    if "anio" not in df.columns:
        def _anio(fila):
            for campo in ("_hoja", "_fuente"):
                m = re.search(r"(19|20)\d{2}", str(fila.get(campo, "")))
                if m:
                    return int(m.group(0))
            return np.nan
        df["anio"] = df.apply(_anio, axis=1)

    faltan = [c for c in ("anio", "mes", "entidad", "eventos") if c not in df.columns]
    if faltan:
        raise ValueError(
            f"Faltan columnas {faltan}. Columnas encontradas: {list(df.columns)}. "
            "Ajusta ALIAS_COLUMNAS en etl/etl.py o prepara el archivo con esos nombres."
        )
    return df


def limpiar(df: pd.DataFrame):
    n0 = len(df)
    df = df.copy()
    df["mes"] = df["mes"].map(_mes_a_num)
    df["anio"] = pd.to_numeric(df["anio"], errors="coerce")
    if df["eventos"].dtype == object:
        df["eventos"] = df["eventos"].astype(str).str.replace(",", "", regex=False).str.strip()
    df["eventos"] = pd.to_numeric(df["eventos"], errors="coerce")
    df["entidad_original"] = df["entidad"]
    df["entidad"] = df["entidad"].map(geo.normalizar_entidad)

    no_reconocidas = df.loc[df["entidad"].isna(), "entidad_original"].dropna().astype(str).value_counts()
    df = df.dropna(subset=["anio", "mes", "entidad", "eventos"])
    df = df[df["eventos"] >= 0]
    df["anio"] = df["anio"].astype(int)
    df["mes"] = df["mes"].astype(int)

    dims = [c for c in ("sexo", "grupo_edad", "nacionalidad") if c in df.columns]
    df = df.groupby(["anio", "mes", "entidad"] + dims, as_index=False)["eventos"].sum()
    print(f"[ETL] filas de entrada: {n0} | filas limpias: {len(df)}")
    return df, no_reconocidas


def validar(df: pd.DataFrame, no_reconocidas: pd.Series):
    print("\n=== REPORTE DE CALIDAD ===")
    print(f"Años: {df['anio'].min()} - {df['anio'].max()}")
    print(f"Entidades reconocidas: {df['entidad'].nunique()} de 32")
    faltantes = set(geo.ENTIDADES) - set(df["entidad"].unique())
    if faltantes:
        print(f"  Sin datos: {sorted(faltantes)}")
    if len(no_reconocidas):
        print("Nombres de entidad NO reconocidos (revisa si son totales/notas):")
        print(no_reconocidas.head(10).to_string())
    meses = df.groupby("anio")["mes"].nunique()
    incompletos = meses[meses < 12]
    if len(incompletos):
        print(f"Años con menos de 12 meses (serie incompleta): {incompletos.to_dict()}")
    print("Eventos por año:")
    print(df.groupby("anio")["eventos"].sum().to_string())
    print("Columnas de desglose disponibles:", [c for c in ("sexo", "grupo_edad", "nacionalidad") if c in df.columns])


def generar_sintetico(semilla: int = 42) -> pd.DataFrame:
    """Datos FICTICIOS con estructura parecida a la real para probar todo el pipeline.
    NO son datos oficiales y no deben presentarse como resultados."""
    rng = np.random.default_rng(semilla)
    sur = ["Chiapas", "Tabasco", "Oaxaca", "Veracruz", "Quintana Roo", "Campeche"]
    norte = ["Baja California", "Sonora", "Chihuahua", "Coahuila", "Nuevo León", "Tamaulipas"]
    centro = ["Ciudad de México", "México", "Puebla", "Tlaxcala", "Hidalgo", "Morelos", "Querétaro", "Guanajuato", "Jalisco"]
    arquetipo = {e: "sur" for e in sur} | {e: "norte" for e in norte} | {e: "centro" for e in centro}
    pico = {"sur": 7, "norte": 2, "centro": 5, "resto": 9}
    amplitud = {"sur": 0.5, "norte": 0.4, "centro": 0.15, "resto": 0.25}
    peso = {"sur": 40, "norte": 18, "centro": 8, "resto": 2}
    p_mujer = {"sur": 0.30, "norte": 0.22, "centro": 0.35, "resto": 0.25}
    p_menor = {"sur": 0.14, "norte": 0.09, "centro": 0.18, "resto": 0.10}
    escala = {2019: 1.0, 2020: 0.5, 2021: 1.3, 2022: 2.0, 2023: 3.5, 2024: 8.0, 2025: 1.0}

    filas = []
    for e in geo.ENTIDADES:
        a = arquetipo.get(e, "resto")
        for anio, esc in escala.items():
            mult = 1.0
            if anio >= 2025:  # cambio de régimen ficticio: se redistribuye la geografía
                mult = {"sur": 0.8, "norte": 0.2, "centro": 1.6, "resto": 1.0}[a]
            for mes in range(1, 13):
                est = 1 + amplitud[a] * np.cos(2 * np.pi * (mes - pico[a]) / 12)
                total = rng.poisson(peso[a] * esc * mult * est * 10)
                mu, me = p_mujer[a], p_menor[a]
                probs = [mu * me, mu * (1 - me), (1 - mu) * me, (1 - mu) * (1 - me)]
                partes = rng.multinomial(total, probs)
                for (sexo, edad), n in zip(
                    [("Mujer", "Menor"), ("Mujer", "Adulto"), ("Hombre", "Menor"), ("Hombre", "Adulto")], partes
                ):
                    filas.append((anio, mes, e, sexo, edad, int(n)))
    return pd.DataFrame(filas, columns=["anio", "mes", "entidad", "sexo", "grupo_edad", "eventos"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", default="data/raw", help="archivo o carpeta con .csv/.xlsx")
    ap.add_argument("--synthetic", action="store_true", help="genera datos ficticios de prueba")
    ap.add_argument("--s3-bucket", default=os.getenv("S3_BUCKET", ""), help="si se indica, sube a S3")
    args = ap.parse_args()

    PROCESADO.mkdir(parents=True, exist_ok=True)
    municipios = None
    if args.synthetic:
        print("[ETL] ATENCIÓN: usando datos SINTÉTICOS (no oficiales).")
        df, no_rec, origen = generar_sintetico(), pd.Series(dtype=int), "sintetico"
    elif (Path(args.input) / "cuadro32").is_dir() or Path(args.input).name == "cuadro32":
        from etl.cuadro32 import leer_directorio
        carpeta = Path(args.input)
        if carpeta.name != "cuadro32":
            carpeta = carpeta / "cuadro32"
        df, municipios = leer_directorio(carpeta)
        no_rec, origen = pd.Series(dtype=int), "real"
    else:
        ruta = Path(args.input)
        archivos = [ruta] if ruta.is_file() else sorted(
            p for p in ruta.glob("*") if p.suffix.lower() in (".csv", ".xlsx", ".xls")
        )
        if not archivos:
            raise SystemExit(f"No hay archivos .csv/.xlsx en {ruta}. Descarga los datos de la UPM o usa --synthetic.")
        partes = [estandarizar(leer_archivo(p)) for p in archivos]
        df, no_rec = limpiar(pd.concat(partes, ignore_index=True))
        origen = "real"

    validar(df, no_rec)
    df.to_csv(PROCESADO / "eventos.csv", index=False)
    ruta_municipal = PROCESADO / "municipios.csv"
    if municipios is None:
        ruta_municipal.unlink(missing_ok=True)
    else:
        municipios.to_csv(ruta_municipal, index=False)
    (PROCESADO / "ORIGEN.txt").write_text(origen)
    print(f"\n[ETL] listo -> {PROCESADO / 'eventos.csv'} (origen: {origen})")

    if args.s3_bucket:
        from etl.s3_utils import subir_directorio
        if not args.synthetic and Path(args.input).is_dir():
            subir_directorio(args.s3_bucket, str(Path(args.input)), "raw")
        subir_directorio(args.s3_bucket, str(PROCESADO), "processed")


if __name__ == "__main__":
    main()
