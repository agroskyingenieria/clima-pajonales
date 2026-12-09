"""Observaciones abiertas del IDEAM (datos.gov.co). Se guardan solo los valores horarios (minuto 00)."""
from datetime import datetime, timedelta, timezone
import pandas as pd
from .config import IDEAM_DATASETS, IDEAM_ESTACIONES
from .http import pedir


def correr(dias: int = 5) -> pd.DataFrame:
    desde = (datetime.now(timezone.utc) - timedelta(days=dias)).strftime("%Y-%m-%dT00:00:00")
    filas = []
    for variable, ds in IDEAM_DATASETS.items():
        for est, nombre in IDEAM_ESTACIONES.items():
            r = pedir(f"https://www.datos.gov.co/resource/{ds}.json", params={
                "$select": "fechaobservacion,valorobservado",
                "$where": f"codigoestacion='{est}' and fechaobservacion>'{desde}'",
                "$order": "fechaobservacion", "$limit": 50000}).json()
            for x in r:
                f = x["fechaobservacion"]
                if f[14:16] != "00":
                    continue
                try:
                    v = float(x["valorobservado"])
                except (TypeError, ValueError):
                    continue
                filas.append({"fecha_local": f[:19], "estacion": est, "nombre": nombre,
                              "variable": variable, "valor": v})
    return pd.DataFrame(filas)
