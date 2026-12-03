"""Catálogo de entidades federativas, coordenadas aproximadas (para el mapa)
y normalización de nombres (quita acentos, alias como 'Distrito Federal')."""
import re
import unicodedata

# (latitud, longitud) aproximadas del centro de cada entidad; sirven solo para dibujar puntos.
COORDS = {
    "Aguascalientes": (21.88, -102.29), "Baja California": (30.50, -115.30),
    "Baja California Sur": (25.80, -111.90), "Campeche": (18.90, -90.40),
    "Chiapas": (16.50, -92.50), "Chihuahua": (28.80, -106.40),
    "Ciudad de México": (19.43, -99.13), "Coahuila": (27.30, -102.00),
    "Colima": (19.10, -103.90), "Durango": (24.90, -104.90),
    "Guanajuato": (21.00, -101.00), "Guerrero": (17.60, -99.90),
    "Hidalgo": (20.50, -98.90), "Jalisco": (20.60, -103.60),
    "México": (19.40, -99.60), "Michoacán": (19.20, -101.90),
    "Morelos": (18.70, -99.10), "Nayarit": (21.80, -105.00),
    "Nuevo León": (25.60, -99.90), "Oaxaca": (17.00, -96.70),
    "Puebla": (19.00, -97.90), "Querétaro": (20.80, -99.90),
    "Quintana Roo": (19.60, -88.00), "San Luis Potosí": (22.60, -100.40),
    "Sinaloa": (25.00, -107.40), "Sonora": (29.70, -110.80),
    "Tabasco": (17.90, -92.60), "Tamaulipas": (24.30, -98.70),
    "Tlaxcala": (19.40, -98.20), "Veracruz": (19.40, -96.70),
    "Yucatán": (20.80, -89.00), "Zacatecas": (23.30, -102.70),
}
ENTIDADES = list(COORDS)


def _norm(texto) -> str:
    s = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


_ALIAS = {
    "distrito federal": "Ciudad de México", "cdmx": "Ciudad de México",
    "coahuila de zaragoza": "Coahuila", "michoacan de ocampo": "Michoacán",
    "veracruz de ignacio de la llave": "Veracruz",
    "estado de mexico": "México", "edo de mexico": "México", "edomex": "México",
    "mexico": "México", "queretaro de arteaga": "Querétaro",
}
_NORM2CANON = {_norm(k): k for k in COORDS}
_NORM2CANON.update(_ALIAS)


def normalizar_entidad(nombre):
    """Devuelve el nombre canónico de la entidad o None si no se reconoce."""
    return _NORM2CANON.get(_norm(nombre))
