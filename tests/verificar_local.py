"""Prueba integral con SQLite ya cargada. Ejecutar desde la raíz con python -m tests.verificar_local."""
import csv
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import requests
import uvicorn
from streamlit.testing.v1 import AppTest
from api.main import app
from etl.cuadro32 import leer_cuadro


def verificar_conciliacion_invalida():
    original = Path("data/raw/cuadro32/cuadro_3_2_2023.csv")
    with original.open(encoding="utf-8-sig", newline="") as archivo:
        filas = list(csv.reader(archivo))
    puebla = next(fila for fila in filas if len(fila) > 2 and fila[1].strip() == "Puebla, Pue.")
    puebla[2] = str(int("".join(puebla[2].split())) + 1)
    with tempfile.TemporaryDirectory() as temporal:
        alterado = Path(temporal) / original.name
        with alterado.open("w", encoding="utf-8", newline="") as archivo:
            csv.writer(archivo).writerows(filas)
        try:
            leer_cuadro(alterado)
        except ValueError as exc:
            assert "los conteos no concilian" in str(exc), str(exc)
        else:
            raise AssertionError("El ETL no detectó el conteo municipal alterado")


def main():
    verificar_conciliacion_invalida()
    # Un puerto efímero permite comprobar la aplicación sin interrumpir otra sesión.
    with socket.socket() as escucha:
        escucha.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{escucha.getsockname()[1]}"
        os.environ["API_URL"] = url
        servidor = uvicorn.Server(uvicorn.Config(app, log_level="info"))
        hilo = threading.Thread(target=servidor.run, kwargs={"sockets": [escucha]}, daemon=True)
        hilo.start()
        try:
            limite = time.monotonic() + 600
            while not servidor.started:
                if not hilo.is_alive() or time.monotonic() > limite:
                    raise RuntimeError("La API no inició")
                time.sleep(0.2)

            def consultar(ruta):
                respuesta = requests.get(url + ruta, timeout=20)
                respuesta.raise_for_status()
                return respuesta.json()

            assert consultar("/health")["modelo_cargado"]
            pagina = requests.get(url + "/resultados", timeout=20)
            pagina.raise_for_status()
            assert "Resultados de Puebla" in pagina.text
            resumen = consultar("/resumen")
            asignaciones = consultar("/clusters/Puebla")
            for fila in asignaciones:
                datos = consultar(f"/municipios/Puebla?anio={fila['anio']}")
                assert sum(r["eventos"] for r in datos["registros"]) == fila["eventos_anio"]
            assert len(consultar("/metrics")) > 0
            assert "/predict" in consultar("/openapi.json")["paths"]
            import pandas as pd
            from ml.features import construir_features
            eventos = pd.read_csv("data/processed/eventos.csv")
            original = pd.read_csv("data/raw/cuadro_3_1_2024_2025.csv")
            clave = ["anio", "mes", "entidad"]
            control = original.set_index(clave).eventos.sort_index()
            comparable = eventos[eventos.anio.isin(original.anio.unique())].groupby(clave).eventos.sum()
            pd.testing.assert_series_equal(comparable.groupby(level="anio").sum(),
                                          control.groupby(level="anio").sum(), check_dtype=False)
            print("Celdas entidad-mes diferentes entre 3.1 y 3.2:", int((comparable != control).sum()))
            atributos = construir_features(eventos[eventos.mes.isin(resumen["meses_comparables"])])
            referencia = asignaciones[-1]
            puebla = atributos[(atributos.entidad == "Puebla") & (atributos.anio == referencia["anio"])]
            entrada = puebla[resumen["columnas_modelo"]].iloc[0].to_dict()
            respuesta = requests.post(url + "/predict", json={"features": entrada}, timeout=20)
            respuesta.raise_for_status()
            assert respuesta.json()["cluster"] == referencia["cluster"]
            auditoria = {item["k"]: item for item in resumen["auditoria_kmeans"]}
            assert {4, 5, 8}.issubset(auditoria)
            final = auditoria[resumen["k"]]
            assert sum(g["observaciones"] for g in final["grupos"]) == resumen["n_entrenamiento"]
            tabla_pares = pd.DataFrame(consultar("/clusters")).pivot(index="entidad", columns="anio", values="cluster")
            cohortes = tabla_pares[[2023, 2024, 2025, 2026]].dropna()
            for fila in final["transiciones"]:
                a, b = fila["anio_ref"], fila["anio"]
                par = tabla_pares[[a, b]].dropna()
                assert (fila["comparables"], fila["cambios"]) == (len(par), int(par[a].ne(par[b]).sum()))
                assert (fila["cohorte"], fila["cambios_cohorte"]) == (
                    len(cohortes), int(cohortes[a].ne(cohortes[b]).sum()),
                )
            assert any(fila["es_linea_base"] and fila["anio_ref"] == 2023 and fila["anio"] == 2024
                       for fila in final["transiciones"])

            desglose = pd.read_csv("data/processed/municipios.csv")
            umbral = consultar("/municipios/Puebla?anio=2026")["umbral_base_baja"]
            for anio in (2023, 2024, 2025, 2026):
                mapa = pd.DataFrame(consultar(f"/clusters?anio={anio}"))[["entidad", "cluster"]]
                registros = desglose.loc[desglose.anio.eq(anio) & desglose.mes.isin(resumen["meses_comparables"])
                                         & desglose.sexo.isin(["Mujer", "Hombre"])]
                regiones = registros.merge(mapa, on="entidad")
                totales = regiones.groupby("cluster").eventos.sum()
                mujeres = regiones.loc[regiones.sexo == "Mujer"].groupby("cluster").eventos.sum()
                equidad = consultar(f"/equidad/grupos?anio={anio}")
                assert equidad["umbral_base_baja"] == umbral
                assert {fila["grupo"] for fila in equidad["grupos"]} == set(mapa["cluster"])
                for fila in equidad["grupos"]:
                    grupo = fila["grupo"]
                    assert fila["eventos_con_sexo"] == int(totales.get(grupo, 0))
                    assert fila["eventos_mujeres"] == int(mujeres.get(grupo, 0))
            tablero = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
            interfaz = AppTest.from_file(str(tablero), default_timeout=600).run()
            assert not interfaz.exception and not interfaz.error, (list(interfaz.exception), list(interfaz.error))
            assert any(control.label == "Municipio de registro" for control in interfaz.selectbox)
            assert any(control.label == "Municipio para revisar" for control in interfaz.selectbox)
            assert any("Volver a resultados" in bloque.value for bloque in interfaz.markdown)
            assert any("Puebla para la toma de decisiones" in titulo.value for titulo in interfaz.subheader)
            tablas = [tabla.value for tabla in interfaz.dataframe]
            assert any(list(tabla.columns) == [
                "Entidad federativa", "Grupo asignado", "Uso del año", "Eventos registrados",
            ] for tabla in tablas)
            municipal = next(tabla for tabla in tablas if tabla.index.name == "Municipio de registro")
            assert "% de eventos de mujeres" in municipal and "Base del porcentaje" in municipal
            assert municipal.loc[municipal["Total de eventos"].between(1, umbral - 1),
                                 "Base del porcentaje"].eq("Pocos eventos").all()
            assert any("Método de agrupación" in tabla.columns for tabla in tablas)
            assert any({"Eventos de mujeres", "Eventos con sexo registrado"}.issubset(tabla.columns)
                       for tabla in tablas)
            assert any("Cohorte fija (cambios / total)" in tabla.columns for tabla in tablas)

            def tabla_cambios():
                return next(tabla.value for tabla in interfaz.dataframe if "¿Cambió de grupo?" in tabla.value)

            assert list(tabla_cambios().columns) == [
                "Entidad federativa", "Año de referencia", "Grupo de referencia",
                "Año comparado", "Grupo del año comparado", "¿Cambió de grupo?",
            ]
            assert set(tabla_cambios()["¿Cambió de grupo?"]) == {"Sí"}
            interfaz.checkbox[0].uncheck().run()
            assert set(tabla_cambios()["¿Cambió de grupo?"]) == {"Sí", "No"}
            for anio, actual, anio_ref, previo in [
                (2026, "293", 2025, "867"), (2025, "867", 2024, "7,401"),
            ]:
                interfaz.select_slider[0].set_value(anio).run()
                assert not interfaz.exception and not interfaz.error
                assert any(f"Puebla para la toma de decisiones · {anio}" == titulo.value
                           for titulo in interfaz.subheader)
                assert any(
                    f"**Comparación con {anio_ref}, año anterior con datos.**" in bloque.value
                    and f"{actual} eventos en {anio} y {previo} en {anio_ref}" in bloque.value
                    for bloque in interfaz.markdown
                )
            print("API, inferencia, conciliación, tablas y comparación de años verificados.")
            print(asignaciones)
        finally:
            servidor.should_exit = True
            hilo.join(timeout=20)


if __name__ == "__main__":
    main()
