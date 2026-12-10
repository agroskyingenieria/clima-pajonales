"""Configuración central. Aquí NO van llaves ni correos: se leen de variables de entorno."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "data"
DOCS = RAIZ / "docs"
ZONA = "America/Bogota"

# MET Norway exige un contacto real en el User-Agent. Defínalo en la variable
# de entorno CLIMA_CONTACTO (en GitHub: Settings > Secrets > CLIMA_CONTACTO).
CONTACTO = os.environ.get("CLIMA_CONTACTO", "sin-contacto")
USER_AGENT = f"PajonalesClima/2.0 ({CONTACTO})"

FINCAS = {
    "Pajonales": (4.7595, -74.8277),
    "El Triunfo": (4.8747, -74.8111),
}

# Umbrales de lluvia diaria (mm) para las probabilidades.
UMBRALES_MM = (1, 5, 10, 20)

# Modelos de conjunto de Open-Meteo: nombre en la API -> etiqueta.
MODELOS_ENSEMBLE = {"ecmwf_ifs025": "ECMWF", "gfs025": "GEFS"}

# IDEAM (datos abiertos, datos.gov.co / Socrata).
IDEAM_DATASETS = {
    "temperatura_C": "sbwg-7ju4",
    "viento_vel_ms": "sgfv-3yp8",
    "viento_dir_grados": "kiw7-v9ta",
    "precipitacion_mm": "s54a-sgyg",
}
IDEAM_ESTACIONES = {
    "0021255160": "HACIENDA PAJONALES (Ambalema)",
    "0021255090": "ARMERO GRANJA (Armero)",
}

# WeatherLink v2 (Davis). Llaves SOLO por variables de entorno / Secrets.
WL_BASE = "https://api.weatherlink.com/v2"
WL_STATION_ID = os.environ.get("WEATHERLINK_STATION_ID", "201705")  # El Triunfo

# Estación automática que valida el pronóstico de cada finca (NO los pluviómetros manuales,
# que se cargan con retraso y quedan solo como referencia histórica/por zona).
ESTACION_FINCA = {
    "Pajonales": ("IDEAM", "0021255160"),
    "El Triunfo": ("DAVIS", "201705"),
}
