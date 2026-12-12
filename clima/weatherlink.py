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


PARES = (("principal", "WEATHERLINK_KEY", "WEATHERLINK_SECRET"),
         ("sistemas", "WEATHERLINK_KEY_SISTEMAS", "WEATHERLINK_SECRET_SISTEMAS"),
         ("pajonales", "WEATHERLINK_KEY_PAJONALES", "WEATHERLINK_SECRET_PAJONALES"))


def listar_estaciones():
    """Estaciones visibles con cada par de llaves. Devuelve (estaciones, estado).
    'estado' dice por par si la llave funciona; nunca incluye llaves ni secretos."""
    filas, estado = [], []
    for etiqueta, k, s in PARES:
        key, sec = os.environ.get(k, "").strip(), os.environ.get(s, "").strip()
        if not key or not sec:
            estado.append({"llave": etiqueta, "estado": "sin_llaves", "n_estaciones": 0, "detalle": ""})
            continue
        try:
            r = pedir(f"{WL_BASE}/stations", params={"api-key": key},
                      headers={"X-Api-Secret": sec}, intentos=1).json()
        except Exception as e:  # noqa: BLE001
            det = str(e).replace(key, "***").replace(sec, "***")[:160]
            estado.append({"llave": etiqueta, "estado": "error", "n_estaciones": 0, "detalle": det})
            print(f"[wl_estaciones] '{etiqueta}': {det}")
            continue
        n = 0
        for st in r.get("stations", []):
            n += 1
            filas.append({"llave": etiqueta, "station_id": st.get("station_id"), "nombre": st.get("station_name"),
                          "latitud": st.get("latitude"), "longitud": st.get("longitude"),
                          "ciudad": st.get("city"), "activa": st.get("active")})
        estado.append({"llave": etiqueta, "estado": "ok", "n_estaciones": n, "detalle": ""})
        print(f"[wl_estaciones] '{etiqueta}': {n} estación(es)")
    return pd.DataFrame(filas), pd.DataFrame(estado)
