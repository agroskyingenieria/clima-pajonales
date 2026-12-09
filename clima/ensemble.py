"""Probabilidad de lluvia diaria con los conjuntos (ensembles) de Open-Meteo.

Cada miembro es un posible futuro. Para cada día se suma la lluvia horaria de
cada miembro y se calcula: media, P10, mediana, P90 y la fracción de miembros
con lluvia >= 1, 5, 10 y 20 mm (esa fracción es la probabilidad).
El 'Combinado' junta todos los miembros de los modelos (peso = nº de miembros).
"""
from datetime import datetime, timezone
import numpy as np
import pandas as pd
from .config import FINCAS, MODELOS_ENSEMBLE, UMBRALES_MM, ZONA
from .http import pedir

URL = "https://ensemble-api.open-meteo.com/v1/ensemble"


def totales_diarios(hourly: dict) -> dict:
    """{fecha: array de totales (mm) por miembro}. Se exigen >=20 h con dato por día."""
    claves = [k for k in hourly if k.startswith("precipitation")]
    tiempos = [t[:10] for t in hourly["time"]]
    out = {}
    for f in sorted(set(tiempos)):
        idx = [i for i, t in enumerate(tiempos) if t == f]
        tot = []
        for k in claves:
            vals = [hourly[k][i] for i in idx if hourly[k][i] is not None]
            if len(vals) >= 20:
                tot.append(float(np.sum(vals)))
        if tot:
            out[f] = np.array(tot)
    return out


def resumen(miembros: np.ndarray) -> dict:
    r = {
        "miembros": int(miembros.size),
        "media_mm": round(float(miembros.mean()), 2),
        "p10_mm": round(float(np.percentile(miembros, 10)), 2),
        "mediana_mm": round(float(np.percentile(miembros, 50)), 2),
        "p90_mm": round(float(np.percentile(miembros, 90)), 2),
    }
    for u in UMBRALES_MM:
        r[f"prob_ge_{u}mm_pct"] = round(float((miembros >= u).mean() * 100), 1)
    return r


def pronostico_finca(finca: str, lat: float, lon: float, dias: int = 10) -> pd.DataFrame:
    generado = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    por_modelo = {}
    for api, etiqueta in MODELOS_ENSEMBLE.items():
        r = pedir(URL, params={
            "latitude": lat, "longitude": lon, "hourly": "precipitation",
            "models": api, "forecast_days": dias, "timezone": ZONA,
        }).json()
        por_modelo[etiqueta] = totales_diarios(r["hourly"])
    filas = []
    for f in sorted(set().union(*[set(d) for d in por_modelo.values()])):
        arrs = []
        for etiqueta, d in por_modelo.items():
            if f in d:
                filas.append({"generado_utc": generado, "finca": finca, "modelo": etiqueta,
                              "fecha": f, **resumen(d[f])})
                arrs.append(d[f])
        if len(arrs) > 1:
            filas.append({"generado_utc": generado, "finca": finca, "modelo": "Combinado",
                          "fecha": f, **resumen(np.concatenate(arrs))})
    return pd.DataFrame(filas)


def correr(dias: int = 10) -> pd.DataFrame:
    return pd.concat([pronostico_finca(n, *c, dias=dias) for n, c in FINCAS.items()],
                     ignore_index=True)
