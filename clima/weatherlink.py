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


def listar_estaciones():
    """Estaciones visibles con cada par de llaves (id, nombre, ubicación). No guarda llaves ni datos de la cuenta.
    Pares: WEATHERLINK_KEY/SECRET y WEATHERLINK_KEY_SISTEMAS/SECRET_SISTEMAS (los que existan)."""
    filas = []
    for etiqueta, k, s in (("principal", "WEATHERLINK_KEY", "WEATHERLINK_SECRET"),
                           ("sistemas", "WEATHERLINK_KEY_SISTEMAS", "WEATHERLINK_SECRET_SISTEMAS")):
        key, sec = os.environ.get(k), os.environ.get(s)
        if not key or not sec:
            print(f"[wl_estaciones] sin llaves para '{etiqueta}'")
            continue
        try:
            r = pedir(f"{WL_BASE}/stations", params={"api-key": key.strip()},
                      headers={"X-Api-Secret": sec.strip()}).json()
        except Exception as e:  # noqa: BLE001
            print(f"[wl_estaciones] '{etiqueta}': {str(e)[:150]}")
            continue
        for st in r.get("stations", []):
            filas.append({"llave": etiqueta, "station_id": st.get("station_id"), "nombre": st.get("station_name"),
                          "latitud": st.get("latitude"), "longitud": st.get("longitude"),
                          "ciudad": st.get("city"), "activa": st.get("active")})
        print(f"[wl_estaciones] '{etiqueta}': {sum(1 for f in filas if f['llave']==etiqueta)} estación(es)")
    return pd.DataFrame(filas)
