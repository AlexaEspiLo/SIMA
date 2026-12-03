"""Lectura del cuadro 3.2 de la UPM con conciliación municipal, estatal y nacional."""
import csv
import re
from pathlib import Path

import pandas as pd

from ml.geo import normalizar_entidad

MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
CLAVE = ["anio", "mes", "sexo"]


def leer_cuadro(ruta):
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        filas = list(csv.reader(archivo))
    titulo = next(f[1] for f in filas if len(f) > 1 and "municipio y sexo" in f[1].lower())
    anio = int(re.search(r"\b20\d{2}\b", titulo).group())
    encabezado = next(i for i, f in enumerate(filas) if "Enero" in " ".join(f))
    columnas = []
    for i, nombre in enumerate(filas[encabezado]):
        mes = re.sub(r"[^a-z]", "", nombre.lower())
        if mes in MESES:
            if filas[encabezado + 1][i:i + 2] != ["H", "M"]:
                raise ValueError(f"{ruta.name}: encabezados de sexo inesperados")
            columnas.extend([(MESES.index(mes) + 1, "Hombre", i), (MESES.index(mes) + 1, "Mujer", i + 1)])
    totales, estados, municipios = [], [], []
    entidad = None
    for fila in filas[encabezado + 2:]:
        nombre = fila[1].strip() if len(fila) > 2 else ""
        if not nombre or not "".join(fila[2].split()).isdigit():
            continue
        if nombre.lower() == "total general":
            destino, campos = totales, {}
        elif normalizar_entidad(nombre):
            entidad = normalizar_entidad(nombre)
            destino, campos = estados, {"entidad": entidad}
        else:
            if not entidad:
                raise ValueError(f"Municipio sin entidad: {nombre}")
            destino, campos = municipios, {"entidad": entidad, "municipio": nombre}
        for mes, sexo, i in columnas:
            valor = "".join(fila[i].split())
            if not valor.isdigit():
                raise ValueError(f"{ruta.name}: valor inesperado en {nombre}, mes {mes}: {valor!r}")
            destino.append(dict(anio=anio, mes=mes, sexo=sexo, eventos=int(valor), **campos))
    nacional, estatal, municipal = map(pd.DataFrame, [totales, estados, municipios])
    for detalle, control, claves in [(municipal, estatal, CLAVE + ["entidad"]), (estatal, nacional, CLAVE)]:
        suma = detalle.groupby(claves).eventos.sum().sort_index()
        esperado = control.set_index(claves).eventos.sort_index()
        if not esperado.index.is_unique or not suma.equals(esperado):
            raise ValueError(f"{ruta.name}: los conteos no concilian por {claves}")
    if municipal.duplicated(CLAVE + ["entidad", "municipio"]).any():
        raise ValueError(f"{ruta.name}: municipios duplicados")
    print(f"[UPM] {anio}: {estatal.mes.nunique()} meses, {estatal.entidad.nunique()} entidades, {estatal.eventos.sum()} eventos")
    return estatal, municipal


def leer_directorio(carpeta: Path):
    cuadros = [leer_cuadro(ruta) for ruta in sorted(carpeta.glob("*.csv"))]
    estados, municipios = (pd.concat(partes, ignore_index=True) for partes in zip(*cuadros))
    if estados.duplicated(CLAVE + ["entidad"]).any():
        raise ValueError("Dos cuadros cubren el mismo periodo")
    return estados, municipios
