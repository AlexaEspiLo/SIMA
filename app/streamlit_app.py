"""Tablero de tipologías territoriales de eventos migratorios.

Arranque local:  streamlit run app/streamlit_app.py
(La API debe estar corriendo; la URL se toma de la variable API_URL.)
"""
import os
import sys
from html import escape
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import requests
import streamlit as st
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ml.geo import COORDS  # noqa: E402

load_dotenv()
API = os.getenv("API_URL", "http://localhost:8000")
RESULTADOS = os.getenv("RESULTS_URL") or "http://localhost:8000/resultados"
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

st.set_page_config(page_title="Tipologías de eventos migratorios", page_icon="🗺️", layout="wide")


@st.cache_data(ttl=120)
def get(ruta, **params):
    r = requests.get(f"{API}{ruta}", params=params or None, timeout=20)
    r.raise_for_status()
    return r.json()


def post(ruta, cuerpo):
    r = requests.post(f"{API}{ruta}", json=cuerpo, timeout=60)
    r.raise_for_status()
    return r.json()


def tabla_municipal(entidad, anio):
    datos = get(f"/municipios/{entidad}", anio=int(anio))
    umbral = datos.get("umbral_base_baja", 30)
    detalle = pd.DataFrame(datos["registros"])
    if detalle.empty:
        return pd.DataFrame(columns=["Hombre", "Mujer", "Total", "% mujeres"]), umbral
    tabla = detalle.pivot(index="municipio", columns="sexo", values="eventos").fillna(0)
    tabla = tabla.reindex(columns=["Hombre", "Mujer"], fill_value=0)
    tabla["Total"] = tabla.sum(axis=1)
    tabla["% mujeres"] = (100 * tabla["Mujer"] / tabla["Total"].replace(0, np.nan)).round(1)
    tabla["Base del porcentaje"] = np.select(
        [tabla["Total"].eq(0), tabla["Total"].lt(umbral)], ["Sin eventos", "Pocos eventos"], default="",
    )
    return tabla.sort_values("Total", ascending=False), umbral



def tabla_respaldo(grupos):
    return pd.DataFrame([
        {"Grupo": g["cluster"], "Observaciones (entidad y año)": g["observaciones"],
         "Entidades distintas": g["entidades"], "Menor conteo de eventos": g["eventos_min"],
         "Mediana de eventos": g["eventos_mediana"],
         "Observaciones con menos de 100 eventos": g["observaciones_menos_100"],
         "Mes de mayor concentración": MESES[g["mes_pico"] - 1],
         "% en ese mes": round(g["proporcion_pico"] * 100, 1)}
        for g in grupos
    ])



try:
    salud = get("/health")
    resumen = get("/resumen")
    auditoria = resumen.get("auditoria_kmeans", [])
    diagnostico = next((item for item in auditoria if item["k"] == resumen["k"]), {})
except Exception as e:
    st.error(f"No pude conectar con la API en {API}. ¿Está corriendo? Detalle: {e}")
    st.stop()

st.title("🗺️ Tipologías territoriales de los eventos migratorios irregulares registrados en México")
st.markdown(
    f'<a href="{escape(RESULTADOS, quote=True)}" target="_self" '
    'style="display:inline-block;padding:.4rem .75rem;border:1px solid currentColor;'
    'border-radius:.5rem;font-weight:600;text-decoration:none">← Volver a resultados</a>',
    unsafe_allow_html=True,
)
st.caption("Aprendizaje no supervisado sobre registros administrativos de la Unidad de Política Migratoria. "
           "Enfoque: Equidad social y de género. Foco de lectura: Puebla.")
if salud.get("origen_datos") != "real":
    st.warning("⚠️ Los datos cargados son SINTÉTICOS (de prueba). No son cifras oficiales ni deben interpretarse.")

with st.sidebar:
    st.header("Filtros")
    asign_all = pd.DataFrame(get("/clusters"))
    anios = sorted(asign_all["anio"].unique())
    anio = st.select_slider("Año", options=anios, value=anios[-1])
    entidad_foco = st.selectbox("Entidad a resaltar", sorted(COORDS), index=sorted(COORDS).index("Puebla"))
    st.markdown("---")
    st.caption("**Cómo leer esto:** los eventos son registros de la autoridad, no el flujo real de personas. "
               "Los grupos describen perfiles (proporciones), no tamaños.")

t1, t2, t3, t4, t5, caso = st.tabs(["1. Contexto", "2. Mapa de tipologías", "3. Perfiles y equidad",
                              "4. Cambio de régimen", "5. Asistente de interpretación", "Caso Puebla"])

with t1:
    st.subheader("Serie histórica nacional de eventos registrados")
    serie = pd.DataFrame(get("/serie/nacional"))
    serie["fecha"] = pd.to_datetime(dict(year=serie["anio"], month=serie["mes"], day=1))
    st.plotly_chart(px.line(serie, x="fecha", y="eventos", labels={"eventos": "Eventos registrados", "fecha": ""}),
                    use_container_width=True)
    comunes = resumen.get("meses_comparables", list(range(1, 13)))
    st.caption("Meses comparados en todos los años: " + ", ".join(MESES[m-1] for m in comunes))
    anual = serie[serie.mes.isin(comunes)].groupby("anio", as_index=False)["eventos"].sum()
    st.plotly_chart(px.bar(anual, x="anio", y="eventos", labels={"anio": "Año", "eventos": "Eventos del periodo común"}),
                    use_container_width=True)
    st.info("Un cambio tan abrupto en el volumen hace que los totales nacionales digan poco sobre la estructura "
            "territorial. Por eso se comparan proporciones y perfiles estacionales.")

with t2:
    st.subheader(f"Tipología territorial, {anio}")
    d = asign_all[asign_all["anio"] == anio].copy()
    d["lat"] = d["entidad"].map(lambda e: COORDS[e][0])
    d["lon"] = d["entidad"].map(lambda e: COORDS[e][1])
    d["Grupo"] = d["cluster"].astype(str)
    d["tam"] = np.where(d["entidad"] == entidad_foco, 22, 11)
    fig = px.scatter_geo(d, lat="lat", lon="lon", color="Grupo", size="tam", size_max=22,
                         hover_name="entidad", hover_data={"lat": False, "lon": False, "tam": False,
                                                            "eventos_anio": True, "split": True})
    fig.update_geos(lonaxis_range=[-119, -85], lataxis_range=[14, 33.5], showcountries=True,
                    showland=True, landcolor="#f0f0f0")
    fig.update_layout(height=520, margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(fig, use_container_width=True)
    ya = asign_all[asign_all["entidad"] == entidad_foco].sort_values("anio")
    if len(ya):
        st.markdown(f"**{entidad_foco} a lo largo del tiempo:** " +
                    " → ".join(f"{int(r.anio)}: grupo {int(r.cluster)}" for r in ya.itertuples()))
    else:
        st.caption(f"{entidad_foco} no tiene registros suficientes en el periodo.")
    asignaciones_visibles = d[["entidad", "cluster", "split", "eventos_anio"]].sort_values(["cluster", "entidad"])
    asignaciones_visibles = asignaciones_visibles.assign(
        split=asignaciones_visibles["split"].replace({
            "entrenamiento": "Formación de grupos", "prueba": "Comparación posterior",
        }),
    ).rename(columns={
        "entidad": "Entidad federativa", "cluster": "Grupo asignado",
        "split": "Uso del año", "eventos_anio": "Eventos registrados",
    })
    st.dataframe(asignaciones_visibles, use_container_width=True, hide_index=True)

with t3:
    st.subheader("Perfil de cada grupo")
    perf = pd.DataFrame(get("/perfiles")["perfiles"]).set_index("cluster")
    meses_cols = [c for c in perf.columns if c.startswith("mes_")]
    if meses_cols:
        est = perf[meses_cols].copy()
        est = est.reindex(sorted(est.columns), axis=1) * 100
        est.columns = [MESES[int(c[-2:])-1] for c in est.columns]
        st.plotly_chart(px.imshow(est, aspect="auto", color_continuous_scale="Blues",
                                  labels=dict(x="Mes", y="Grupo", color="% del periodo")),
                        use_container_width=True)
    eq = [c for c in ("share_mujeres", "share_menores", "share_nacional") if c in perf.columns]
    if diagnostico.get("grupos"):
        st.markdown("**Cuántas observaciones respaldan cada grupo**")
        st.dataframe(tabla_respaldo(diagnostico["grupos"]), use_container_width=True, hide_index=True)
        st.caption("Una observación corresponde a una entidad en un año de entrenamiento. La mediana y el mínimo "
                   "son conteos de eventos por observación. El porcentaje del mes se obtiene al promediar "
                   "los perfiles de sus integrantes.")
    tabla, umbral_municipal = tabla_municipal(entidad_foco, anio)
    if not tabla.empty:
        st.subheader(f"Eventos por municipio y sexo en {entidad_foco}, {anio}")
        st.caption("Municipio donde se registró el procedimiento. Periodo común: " + ", ".join(MESES[m-1] for m in comunes))
        st.dataframe(tabla.rename_axis("Municipio de registro").rename(columns={
            "Hombre": "Eventos de hombres", "Mujer": "Eventos de mujeres",
            "Total": "Total de eventos", "% mujeres": "% de eventos de mujeres",
        }))
        st.caption(f"Menos de {umbral_municipal} eventos se marcan como pocos eventos. Con una base "
                   "pequeña, uno o dos registros pueden cambiar mucho el porcentaje.")
        municipio = st.selectbox("Municipio de registro", tabla.index)
        st.bar_chart(tabla.loc[municipio, ["Hombre", "Mujer"]])

    st.subheader(f"Eventos registrados de mujeres por grupo · {anio}")
    datos_equidad = get("/equidad/grupos", anio=int(anio))
    equidad = pd.DataFrame(datos_equidad["grupos"])
    if equidad.empty or not equidad["eventos_con_sexo"].any():
        st.info("No hay desglose por sexo disponible para los grupos del año seleccionado.")
    else:
        base = equidad["eventos_con_sexo"].replace(0, np.nan)
        equidad["% de eventos de mujeres"] = (100 * equidad["eventos_mujeres"] / base).round(1)
        equidad["Entidades con datos"] = (
            equidad["entidades_con_datos"].astype(str) + " de " + equidad["entidades_asignadas"].astype(str)
        )
        umbral_grupo = datos_equidad["umbral_base_baja"]
        equidad["Base del porcentaje"] = np.select(
            [base.isna(), base.lt(umbral_grupo)], ["Sin registros", "Pocos eventos"], default="",
        )
        st.dataframe(equidad.rename(columns={
            "grupo": "Grupo", "eventos_mujeres": "Eventos de mujeres", "eventos_con_sexo": "Eventos con sexo registrado",
        })[["Grupo", "Entidades con datos", "Eventos de mujeres", "Eventos con sexo registrado",
           "% de eventos de mujeres", "Base del porcentaje"]], use_container_width=True, hide_index=True)
        st.caption("Se suman los eventos de las entidades asignadas al grupo en el año seleccionado. El porcentaje "
                   "divide los eventos de mujeres entre todos los eventos con sexo registrado. "
                   "Es una proporción de eventos y describe su composición.")

    if eq:
        st.markdown("**Composición media de los perfiles de entrenamiento** (cada entidad y año cuenta por igual)")

        etiquetas = {"share_mujeres": "Mujeres", "share_menores": "Menores de edad", "share_nacional": "Peso nacional"}
        long = perf[eq].reset_index().melt(id_vars="cluster", var_name="indicador", value_name="proporcion")
        long["indicador"] = long["indicador"].map(etiquetas)
        long["Grupo"] = long["cluster"].astype(str)
        st.plotly_chart(px.bar(long, x="indicador", y="proporcion", color="Grupo", barmode="group"),
                        use_container_width=True)
    st.markdown("**¿Los grupos solo reflejan el tamaño de la entidad?**")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("k elegido", resumen["k"])
    c2.metric("Silueta", f"{resumen['silhouette']:.2f}")
    c3.metric("Estabilidad (ARI)", f"{resumen['estabilidad']:.2f}")
    c4.metric("η² tamaño", f"{resumen['eta2_tamano']:.2f}")
    st.caption(f"ARI al entrenar sin la variable de tamaño: {resumen['ari_sin_tamano']:.2f} "
               "(cerca de 1: los grupos se mantienen aunque se quite el tamaño; cerca de 0: dependían de él).")
    with st.expander("Comparación de métodos y número de grupos"):
        metricas = pd.DataFrame(get("/metrics")).drop(columns=["es_final"]).round(3)
        metricas["algoritmo"] = metricas["algoritmo"].replace({
            "kmeans": "K-Means", "ward": "Método de Ward", "gmm": "Mezcla gaussiana",
        })
        st.dataframe(metricas.rename(columns={
            "algoritmo": "Método de agrupación", "k": "Número de grupos",
            "silhouette": "Separación entre grupos",
            "davies_bouldin": "Similitud entre grupos vecinos",
            "calinski_harabasz": "Separación respecto a la dispersión interna",
            "estabilidad": "Estabilidad al repetir el análisis",
        }), use_container_width=True, hide_index=True)
        st.caption("Las medidas de separación son Silueta y Calinski-Harabasz. Valores más altos indican "
                   "mayor separación. Para la similitud entre grupos vecinos se usa Davies-Bouldin, "
                   "donde un valor más bajo es preferible. La estabilidad se mide con el índice ARI.")


    if auditoria:
        with st.expander("Comparación de K-Means con 4, 5 y 8 grupos"):
            filas_auditoria = []
            for candidato in auditoria:
                siluetas = [valor for valor in candidato["siluetas_validacion"] if valor is not None]
                fila = {
                    "Número de grupos": candidato["k"],
                    "Modelo en uso": "Sí" if candidato["k"] == resumen["k"] else "",
                    "Silueta en entrenamiento": candidato["silueta"],
                    "Silueta media de validación": sum(siluetas) / len(siluetas) if siluetas else None,
                    "Estabilidad al repetir el análisis (ARI)": candidato["ari_remuestreo"],
                    "Observaciones del grupo más pequeño": min(g["observaciones"] for g in candidato["grupos"]),
                }
                for prueba in candidato["transiciones"]:
                    fila[f'{prueba["anio_ref"]} a {prueba["anio"]}'] = f'{prueba["cambios"]} de {prueba["comparables"]}'
                filas_auditoria.append(fila)
            st.dataframe(pd.DataFrame(filas_auditoria).round(3), use_container_width=True, hide_index=True)
            if resumen.get("seleccion_k") == "fijado":
                st.caption(f"Se fijó el modelo en {resumen['k']} grupos. Para la corrida oficial se consideraron "
                           "el respaldo del grupo más pequeño y la silueta de los pliegues reservados. "
                           "Las tasas de 2025 y 2026 se muestran como diagnóstico descriptivo posterior.")
            anterior = next((item for item in auditoria if item["k"] == 8), None)
            if anterior and resumen["k"] != 8:
                st.markdown("**Tamaño de los grupos del modelo anterior**")
                st.dataframe(tabla_respaldo(anterior["grupos"]), use_container_width=True, hide_index=True)
                st.caption("Los picos de los grupos con pocas observaciones deben leerse junto con el número "
                           "de entidades y eventos.")


with t4:
    st.subheader("Cambios de grupo antes y después del año de corte")
    historico = pd.DataFrame(get(f"/seasonality/{entidad_foco}")["serie"])
    historico = historico[historico.mes.isin(comunes)].copy()
    denominador = historico.groupby("anio").eventos.transform("sum")
    historico["Porcentaje del periodo"] = 100 * historico.eventos / denominador.replace(0, np.nan)
    historico["Año"] = historico.anio.astype(str)
    comparacion_mensual = px.line(
        historico, x="mes", y="Porcentaje del periodo", color="Año", line_dash="Año", markers=True,
        color_discrete_sequence=["#0072B2", "#C65D00", "#007A5E", "#70459C"],
        line_dash_sequence=["solid", "dash", "dot", "dashdot"],
        labels={"mes": "Mes"},
        title=f"Distribución mensual de los eventos en {entidad_foco}",
    )
    comparacion_mensual.update_xaxes(tickvals=comunes, ticktext=[MESES[m - 1] for m in comunes])
    comparacion_mensual.update_traces(line_width=3)
    st.plotly_chart(comparacion_mensual)
    st.caption(f"El modelo se entrenó con datos hasta {resumen['train_end']}. Los años posteriores "
               "se comparan con las asignaciones del último año de entrenamiento.")
    transiciones = diagnostico.get("transiciones", [])
    if transiciones:
        cambios_resumen = pd.DataFrame(transiciones)
        cambios_resumen["Comparación"] = (
            cambios_resumen["anio_ref"].astype(str) + " a " + cambios_resumen["anio"].astype(str)
        )
        cambios_resumen["% que cambió de grupo"] = (
            100 * cambios_resumen["cambios"] / cambios_resumen["comparables"].replace(0, np.nan)
        ).round(1)
        cambios_resumen["Tipo"] = np.where(cambios_resumen["es_linea_base"], "Línea base", "Periodo posterior")
        cambios_resumen["Cohorte fija (cambios / total)"] = (
            cambios_resumen["cambios_cohorte"].astype(str) + " de " + cambios_resumen["cohorte"].astype(str)
        )
        st.plotly_chart(px.bar(cambios_resumen, x="Comparación", y="% que cambió de grupo",
                               color="Tipo", color_discrete_map={"Línea base": "#0072B2", "Periodo posterior": "#007A5E"},
                               range_y=[0, 100]), use_container_width=True)
        st.dataframe(cambios_resumen.rename(columns={
            "cambios": "Entidades que cambiaron", "comparables": "Entidades comparables",
        })[["Comparación", "Tipo", "Entidades que cambiaron", "Entidades comparables",
           "% que cambió de grupo", "Cohorte fija (cambios / total)"]], use_container_width=True, hide_index=True)
        st.caption("La línea base compara dos años usados para entrenar el mismo modelo. La cohorte fija conserva "
                   "las mismas entidades en todas las comparaciones. Las reasignaciones describen sensibilidad "
                   "de los grupos; por sí solas no demuestran un cambio en la geografía de los eventos.")
    cam = pd.DataFrame(get("/cambios"))
    if not cam.empty:
        cam = cam.loc[cam["anio_ref"] == resumen["train_end"]]
    if not cam.empty:
        if not transiciones:
            pct = cam.groupby("anio", as_index=False)["cambio"].mean()
            pct["% de entidades que cambian de grupo"] = (pct["cambio"] * 100).round(1)
            st.plotly_chart(px.bar(pct, x="anio", y="% de entidades que cambian de grupo"), use_container_width=True)
        st.markdown("**Detalle por entidad de los periodos posteriores**")

        solo = st.checkbox("Mostrar solo entidades que cambiaron", value=True)
        cambios_visibles = cam.loc[cam["cambio"] == 1] if solo else cam
        cambios_visibles = cambios_visibles.assign(
            cambio=cambios_visibles["cambio"].map({0: "No", 1: "Sí"}),
        )[["entidad", "anio_ref", "cluster_ref", "anio", "cluster", "cambio"]].rename(columns={
            "entidad": "Entidad federativa", "anio_ref": "Año de referencia",
            "cluster_ref": "Grupo de referencia", "anio": "Año comparado",
            "cluster": "Grupo del año comparado", "cambio": "¿Cambió de grupo?",
        })
        st.dataframe(cambios_visibles, use_container_width=True, hide_index=True)
    else:
        st.info("No hay años de prueba posteriores al corte.")

with t5:
    st.subheader("Explicación en lenguaje natural")
    st.caption("La explicación se genera únicamente a partir de las estadísticas del grupo. "
               "No sustituye el análisis de un especialista.")
    g = st.selectbox("Grupo a explicar", sorted(asign_all["cluster"].unique()))
    if st.button("Explicar este grupo"):
        with st.spinner("Generando explicación..."):
            try:
                out = post("/explain", {"cluster": int(g)})
                st.write(out["explicacion"])
                st.caption("Generada con Google Gemini a partir del perfil del grupo." if out["fuente"] == "llm"
                           else "Explicación de plantilla. El servicio de IA no produjo esta respuesta.")
            except Exception as e:
                st.error(f"No se pudo generar la explicación: {e}")


with caso:
    st.subheader(f"Puebla para la toma de decisiones · {anio}")
    st.caption("Selecciona el año en la barra lateral. El caso usa siempre Puebla.")
    datos_puebla = asign_all.loc[asign_all["entidad"] == "Puebla"].set_index("anio")
    if anio not in datos_puebla.index:
        st.info("Puebla no tiene una asignación para el periodo seleccionado.")
    else:
        periodo = datos_puebla.loc[anio]
        previo = datos_puebla.loc[datos_puebla.index < anio].sort_index()
        total = int(periodo["eventos_anio"])
        grupo = int(periodo["cluster"])
        serie_puebla = pd.DataFrame(get("/seasonality/Puebla")["serie"])
        mensual = serie_puebla.loc[(serie_puebla["anio"] == anio) & serie_puebla["mes"].isin(comunes)]
        pico = mensual.loc[mensual["eventos"].idxmax()]
        mes_pico = MESES[int(pico["mes"]) - 1]

        st.markdown("#### 1. Observa el cambio")
        total_col, mes_col, grupo_col = st.columns(3)
        total_col.metric("Eventos registrados", f"{total:,}")
        mes_col.metric("Mes con más registros", mes_pico)
        grupo_col.metric("Grupo territorial", str(grupo))
        st.caption(f"{int(pico['eventos']):,} eventos en {mes_pico}, "
                   f"{100 * pico['eventos'] / total:.1f} % del periodo comparable.")
        st.plotly_chart(px.bar(mensual, x="mes", y="eventos",
                               labels={"mes": "Mes", "eventos": "Eventos registrados"},
                               title=f"Eventos registrados en Puebla en {anio}"),
                        use_container_width=True)
        if not previo.empty:
            anio_ref = previo.index[-1]
            referencia = previo.iloc[-1]
            st.markdown(f"**Comparación con {anio_ref}, año anterior con datos.** "
                        f"Puebla registró {total:,} eventos en {anio} y "
                        f"{int(referencia['eventos_anio']):,} en {anio_ref}. "
                        f"Se ubicó en el grupo {grupo} en {anio} y "
                        f"en el grupo {int(referencia['cluster'])} en {anio_ref}.")

        st.markdown("#### 2. Revisa la sede y el desglose por sexo")
        sedes, umbral_sede = tabla_municipal("Puebla", anio)
        sedes = sedes.loc[sedes["Total"] > 0]
        if sedes.empty:
            st.info("Este periodo no tiene desglose municipal disponible.")
        else:
            sede = st.selectbox("Municipio para revisar", sedes.index)
            fila = sedes.loc[sede]
            st.write(f"**{sede}** registró **{int(fila['Total']):,} eventos** en el periodo, "
                     f"de los cuales **{int(fila['Mujer']):,}** fueron registros de mujeres "
                     f"(**{fila['% mujeres']:.1f} %**).")
            if fila["Total"] < umbral_sede:
                st.warning(f"La sede tiene menos de {umbral_sede} eventos. Uno o dos registros pueden "
                           "cambiar mucho el porcentaje. Consulta el conteo junto con la proporción.")
            st.caption("El municipio identifica la sede o el inicio del procedimiento. "
                       "El porcentaje usa como denominador todos los eventos de esa sede en el periodo.")

        st.markdown("#### 3. Contrasta antes de decidir")
        st.markdown(
            "- **Recursos.** Compara el mes y la sede con turnos disponibles y carga de trabajo.\n"
            "- **Atención humanitaria.** Contrasta con ocupación de albergues, solicitudes de atención y capacidad.\n"
            "- **Coordinación entre estados.** Usa el mapa para encontrar perfiles parecidos y verifica "
            "las derivaciones con los equipos locales antes de coordinar una respuesta."
        )


st.markdown("---")
st.caption("Limitaciones: son registros administrativos de eventos de detección. Dependen de la actividad "
           "operativa de la autoridad, un evento no equivale a una persona distinta y los resultados no implican causalidad.")
