"""Prueba integral con SQLite ya cargada. Ejecutar desde la raíz con python -m tests.verificar_local."""
import os
import socket
import threading
import time
from pathlib import Path

import requests
import uvicorn
from streamlit.testing.v1 import AppTest
from api.main import app


def main():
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
            tablero = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
            interfaz = AppTest.from_file(str(tablero), default_timeout=600).run()
            assert not interfaz.exception and not interfaz.error, (list(interfaz.exception), list(interfaz.error))
            assert any(control.label == "Municipio de registro" for control in interfaz.selectbox)
            print("API, OpenAPI, inferencia, conciliación de Puebla y tablero verificados.")
            print(asignaciones)
        finally:
            servidor.should_exit = True
            hilo.join(timeout=20)


if __name__ == "__main__":
    main()
