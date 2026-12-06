"""Entrenamiento y evaluación del agrupamiento no supervisado.

Uso:  python -m ml.train --train-end 2023 [--k 4] [--s3-bucket mi-bucket]

Qué hace (en orden):
 1. Construye atributos por entidad-año (proporciones, no conteos).
 2. Parte los datos en el tiempo: ENTRENAMIENTO = años <= train-end; PRUEBA = años posteriores.
 3. Ajusta StandardScaler + PCA (90% de varianza) SOLO con entrenamiento.
 4. Compara K-Means, Ward y Mezcla Gaussiana con k = 2..8 (silueta, Davies-Bouldin, Calinski-Harabasz)
    y mide estabilidad por remuestreo (ARI promedio).
 5. Elige k, ajusta el modelo final y asigna grupos a todos los años (incluidos los de prueba).
 6. Mide el cambio de régimen: cuántas entidades cambian de grupo después de train-end.
 7. Revisa si los grupos solo reflejan el tamaño de la entidad (chequeo de equidad/sesgo).
"""
import argparse
import json
import os
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.cluster import AgglomerativeClustering, KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import (adjusted_rand_score, calinski_harabasz_score,
                             davies_bouldin_score, silhouette_score)
from sklearn.mixture import GaussianMixture
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler

from ml.features import columnas_interpretables, columnas_modelo, construir_features

PROCESADO = Path("data/processed")
ARTEFACTOS = Path("ml/artifacts")
SEMILLA = 42


def preparar(Xtr, var=0.90):
    sc = StandardScaler().fit(Xtr)
    pca = PCA(n_components=var, svd_solver="full", random_state=SEMILLA).fit(sc.transform(Xtr))
    return sc, pca


def metricas(Z, labels):
    try:
        return (silhouette_score(Z, labels), davies_bouldin_score(Z, labels), calinski_harabasz_score(Z, labels))
    except ValueError:
        return (np.nan, np.nan, np.nan)


def estabilidad(fabrica, Z, ref, B=50, frac=0.8, semilla=0):
    """Ajusta el modelo en B submuestras del 80% y compara (ARI) cómo etiqueta TODOS los puntos contra la
    etiqueta de referencia. 1 = idéntico; cerca de 0 = inestable."""
    rng = np.random.default_rng(semilla)
    out = []
    for _ in range(B):
        idx = rng.choice(len(Z), size=max(int(frac * len(Z)), 3), replace=False)
        try:
            m = fabrica().fit(Z[idx])
            out.append(adjusted_rand_score(ref, m.predict(Z)))
        except Exception:
            continue
    return float(np.mean(out)) if out else np.nan


def evaluar_candidatos(Z, k_max=8):
    filas = []
    for k in range(2, min(k_max, len(Z) - 1) + 1):
        km = KMeans(n_clusters=k, n_init=20, random_state=SEMILLA).fit(Z)
        s, d, c = metricas(Z, km.labels_)
        est = estabilidad(lambda k=k: KMeans(n_clusters=k, n_init=10, random_state=SEMILLA), Z, km.labels_)
        filas.append(("kmeans", k, s, d, c, est))

        wl = AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(Z)
        s, d, c = metricas(Z, wl)
        filas.append(("ward", k, s, d, c, np.nan))  # Ward no tiene predict(): sin prueba de estabilidad

        gm = GaussianMixture(n_components=k, covariance_type="diag", n_init=5, random_state=SEMILLA).fit(Z)
        gl = gm.predict(Z)
        s, d, c = metricas(Z, gl)
        est = estabilidad(lambda k=k: GaussianMixture(n_components=k, covariance_type="diag", random_state=SEMILLA), Z, gl)
        filas.append(("gmm", k, s, d, c, est))
    return pd.DataFrame(filas, columns=["algoritmo", "k", "silhouette", "davies_bouldin", "calinski_harabasz", "estabilidad"])



def validar_kmeans(muestra, k):
    """Silueta en pliegues de entrenamiento reservados, con escalado y PCA propios."""
    siluetas = []
    for ajuste, prueba in KFold(n_splits=3, shuffle=True, random_state=SEMILLA).split(muestra):
        escala, proyeccion = preparar(muestra.iloc[ajuste])
        z_ajuste = proyeccion.transform(escala.transform(muestra.iloc[ajuste]))
        z_prueba = proyeccion.transform(escala.transform(muestra.iloc[prueba]))
        etiquetas = KMeans(n_clusters=k, n_init=20, random_state=SEMILLA).fit(z_ajuste).predict(z_prueba)
        valor = metricas(z_prueba, etiquetas)[0]
        siluetas.append(float(valor) if np.isfinite(valor) else None)
    return siluetas


def asignar_grupos(Ztr, Zall, pesos, k):
    modelo = KMeans(n_clusters=k, n_init=20, random_state=SEMILLA).fit(Ztr)
    # Ordénalos por peso nacional medio para conservar la convención de etiquetas.
    orden = pesos.groupby(modelo.labels_).mean().sort_values(ascending=False).index
    mapa = np.zeros(k, dtype=int)
    mapa[orden] = np.arange(len(orden))
    return modelo, mapa, mapa[modelo.predict(Zall)]


def comparar_periodos(asignaciones, corte):
    """Contrasta pares de años y una cohorte fija con observaciones en todos los años mostrados."""
    tabla = asignaciones.pivot(index="entidad", columns="anio", values="cluster")
    entrenamiento = [int(anio) for anio in tabla.columns if anio <= corte]
    referencia = entrenamiento[-1]
    pares = [(referencia, int(anio)) for anio in tabla.columns if anio > corte]
    if len(entrenamiento) > 1:
        pares.insert(0, (entrenamiento[-2], referencia))
    visibles = sorted({anio for par in pares for anio in par})
    cohorte = tabla[visibles].dropna()
    filas = []
    for anterior, posterior in pares:
        par = tabla[[anterior, posterior]].dropna()
        filas.append({
            "anio_ref": anterior, "anio": posterior, "es_linea_base": posterior <= corte,
            "comparables": len(par), "cambios": int(par[anterior].ne(par[posterior]).sum()),
            "cohorte": len(cohorte), "cambios_cohorte": int(cohorte[anterior].ne(cohorte[posterior]).sum()),
        })
    return filas


def respaldo_grupos(entrenamiento, meses):
    cols_mes = [f"mes_{mes:02d}" for mes in meses]
    filas = []
    for grupo, muestra in entrenamiento.groupby("cluster"):
        perfil = muestra[cols_mes].mean()
        pico = perfil.idxmax()
        filas.append({
            "cluster": int(grupo), "observaciones": len(muestra), "entidades": int(muestra.entidad.nunique()),
            "eventos_min": int(muestra.eventos_anio.min()), "eventos_mediana": float(muestra.eventos_anio.median()),
            "observaciones_menos_100": int(muestra.eventos_anio.lt(100).sum()),
            "mes_pico": int(pico[-2:]), "proporcion_pico": float(perfil[pico]),
        })
    return filas



def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train-end", type=int, default=2023, help="último año de ENTRENAMIENTO")
    ap.add_argument("--k", type=int, default=None, help="fijar k manualmente (si no, se elige por silueta)")
    ap.add_argument("--k-min-select", type=int, default=3, help="k mínimo al elegir automáticamente (interpretabilidad)")
    ap.add_argument("--s3-bucket", default=os.getenv("S3_BUCKET", ""))
    args = ap.parse_args()

    ARTEFACTOS.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(PROCESADO / "eventos.csv")
    origen = (PROCESADO / "ORIGEN.txt").read_text().strip() if (PROCESADO / "ORIGEN.txt").exists() else "desconocido"

    coberturas = df.groupby("anio").mes.apply(set)
    meses = sorted(set.intersection(*coberturas))
    if not meses:
        raise SystemExit("Los años no tienen meses comunes.")
    print(f"[ML] meses comparables: {meses}")
    F = construir_features(df[df.mes.isin(meses)])
    cols = [c for c in columnas_modelo(F) if not c.startswith("mes_") or int(c[-2:]) in meses]
    train = F["anio"] <= args.train_end
    n_tr, n_te = int(train.sum()), int((~train).sum())
    print(f"[ML] filas entidad-año: {len(F)} | entrenamiento (<= {args.train_end}): {n_tr} | prueba: {n_te}")
    if n_tr < 12:
        raise SystemExit("Muy pocas filas de entrenamiento: sube --train-end o revisa que el ETL tenga varios años.")

    sc, pca = preparar(F.loc[train, cols])
    Ztr = pca.transform(sc.transform(F.loc[train, cols]))
    print(f"[ML] PCA: {pca.n_components_} componentes, varianza explicada = {pca.explained_variance_ratio_.sum():.1%}")

    cand = evaluar_candidatos(Ztr)
    candidatos_kmeans = cand[cand.algoritmo == "kmeans"]
    elegibles = candidatos_kmeans[candidatos_kmeans.k >= args.k_min_select]
    k = args.k or int(elegibles.sort_values("silhouette", ascending=False).iloc[0]["k"])
    cand["es_final"] = (cand.algoritmo == "kmeans") & (cand.k == k)
    print(f"[ML] k elegido: {k}")
    print(cand.round(3).to_string(index=False))

    Zall = pca.transform(sc.transform(F[cols]))
    muestra = F.loc[train, cols].reset_index(drop=True)
    pesos = F.loc[train, "log_share_nacional"]
    auditoria = []
    for candidato in candidatos_kmeans[candidatos_kmeans.k.isin({4, 5, 8, k})].itertuples():
        modelo, mapa, etiquetas = asignar_grupos(Ztr, Zall, pesos, candidato.k)
        asignaciones = F[["entidad", "anio", "eventos_anio", *[f"mes_{m:02d}" for m in meses]]].assign(
            cluster=etiquetas,
        )
        siluetas = validar_kmeans(muestra, candidato.k)
        auditoria.append({
            "k": candidato.k, "silueta": float(candidato.silhouette),
            "ari_remuestreo": float(candidato.estabilidad), "siluetas_validacion": siluetas,
            "grupos": respaldo_grupos(asignaciones.loc[train], meses),
            "transiciones": comparar_periodos(asignaciones, args.train_end),
        })
        if candidato.k == k:
            km, label_map, cv = modelo, mapa, siluetas
            F["cluster"] = etiquetas
    F["split"] = np.where(train, "entrenamiento", "prueba")

    # Cambio de régimen: comparar cada entidad en los años de prueba contra su último año de entrenamiento
    ref = (F[train].sort_values("anio").groupby("entidad").tail(1)
           [["entidad", "anio", "cluster"]].rename(columns={"anio": "anio_ref", "cluster": "cluster_ref"}))
    cambios = F[~train][["entidad", "anio", "cluster"]].merge(ref, on="entidad", how="inner")
    cambios["cambio"] = (cambios["cluster"] != cambios["cluster_ref"]).astype(int)
    if len(cambios):
        print("\n[ML] Porcentaje de entidades que cambian de grupo respecto a su último año de entrenamiento:")
        print((cambios.groupby("anio")["cambio"].mean() * 100).round(1).to_string())

    # Chequeo de sesgo: ¿los grupos solo reflejan el tamaño de la entidad?
    y = F.loc[train, "log_share_nacional"]
    sst = ((y - y.mean()) ** 2).sum()
    ssb = sum(len(g) * (g.mean() - y.mean()) ** 2 for _, g in y.groupby(F.loc[train, "cluster"]))
    eta2 = float(ssb / sst) if sst > 0 else np.nan
    cols_sin = [c for c in cols if c != "log_share_nacional"]
    sc2, pca2 = preparar(F.loc[train, cols_sin])
    Z2 = pca2.transform(sc2.transform(F.loc[train, cols_sin]))
    lab_sin = KMeans(n_clusters=k, n_init=20, random_state=SEMILLA).fit_predict(Z2)
    ari_sin = float(adjusted_rand_score(F.loc[train, "cluster"], lab_sin))
    print(f"\n[ML] Tamaño vs grupos: eta^2 = {eta2:.2f} (1 = los grupos son solo tamaño) | "
          f"ARI con y sin variable de tamaño = {ari_sin:.2f}")

    # Perfiles de grupo
    inter = [c for c in columnas_interpretables(F) if not c.startswith("mes_") or c in cols]
    perf = F[train].groupby("cluster")[inter].mean()
    perf.insert(0, "n_filas", F[train].groupby("cluster").size())
    perf = perf.reset_index()

    fin = cand[cand.es_final].iloc[0]
    resumen = {
        "meses_comparables": meses, "silueta_validacion_3_pliegues": cv,
        "origen_datos": origen, "k": k, "train_end": args.train_end,
        "seleccion_k": "fijado" if args.k else "mayor_silueta", "auditoria_kmeans": auditoria,
        "n_entrenamiento": n_tr, "n_prueba": n_te, "n_componentes_pca": int(pca.n_components_),
        "varianza_pca": float(pca.explained_variance_ratio_.sum()),
        "silhouette": float(fin.silhouette), "davies_bouldin": float(fin.davies_bouldin),
        "calinski_harabasz": float(fin.calinski_harabasz), "estabilidad": float(fin.estabilidad),
        "eta2_tamano": eta2, "ari_sin_tamano": ari_sin, "columnas_modelo": cols,
    }

    joblib.dump({"scaler": sc, "pca": pca, "kmeans": km, "label_map": label_map,
                 "feature_cols": cols, "train_end": args.train_end, "k": k}, ARTEFACTOS / "model.joblib")
    cand.to_csv(ARTEFACTOS / "metrics.csv", index=False)
    F[["entidad", "anio", "split", "cluster"] + inter + ["eventos_anio"]].to_csv(ARTEFACTOS / "assignments.csv", index=False)
    perf.to_csv(ARTEFACTOS / "profiles.csv", index=False)
    cambios.to_csv(ARTEFACTOS / "temporal_shift.csv", index=False)
    (ARTEFACTOS / "summary.json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False))
    print(f"\n[ML] artefactos guardados en {ARTEFACTOS}/ (origen de datos: {origen})")

    if args.s3_bucket:
        from etl.s3_utils import subir_directorio
        subir_directorio(args.s3_bucket, str(ARTEFACTOS), "models")


if __name__ == "__main__":
    main()
