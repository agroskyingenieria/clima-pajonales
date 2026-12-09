"""Lectura actual de la estación Davis (WeatherLink API v2) en formato largo.
Llaves SOLO por variables de entorno: WEATHERLINK_KEY y WEATHERLINK_SECRET.
No guarda campos vacíos: un campo ausente NO es lo mismo que 0 mm."""
import os
from datetime import datetime, timezone
import pandas as pd
from .config import WL_BASE, WL_STATION_ID
from .http import pedir


def correr() -> pd.DataFrame:
    key, sec = os.environ.get("WEATHERLINK_KEY"), os.environ.get("WEATHERLINK_SECRET")
    if not key or not sec:
        raise RuntimeError("Faltan WEATHERLINK_KEY / WEATHERLINK_SECRET en el entorno.")
    r = pedir(f"{WL_BASE}/current/{WL_STATION_ID}", params={"api-key": key.strip()},
              headers={"X-Api-Secret": sec.strip()}).json()
    ts = datetime.fromtimestamp(r.get("generated_at", 0), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    filas = []
    for s in r.get("sensors", []):
        for d in s.get("data", []):
            for campo, valor in d.items():
                if isinstance(valor, (int, float)) and not isinstance(valor, bool):
                    filas.append({"ts_utc": ts, "estacion": WL_STATION_ID, "lsid": s.get("lsid"),
                                  "sensor_type": s.get("sensor_type"),
                                  "estructura": s.get("data_structure_type"),
                                  "campo": campo, "valor": valor})
    return pd.DataFrame(filas)
