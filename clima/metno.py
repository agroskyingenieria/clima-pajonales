"""Pronóstico determinista de MET Norway (mm por día local). Respeta sus términos:
User-Agent con contacto y coordenadas con máximo 4 decimales.
Nota: los bloques de 6 h (días lejanos) se asignan al día local en que empiezan (aprox.)."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import pandas as pd
from .config import FINCAS, ZONA
from .http import pedir

URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"


def lluvia_diaria(serie: list) -> dict:
    tz = ZoneInfo(ZONA)
    out = {}
    for p in serie:
        t = datetime.fromisoformat(p["time"].replace("Z", "+00:00"))
        d = p["data"]
        if "next_1_hours" in d:
            mm = d["next_1_hours"]["details"].get("precipitation_amount")
        elif "next_6_hours" in d and t.hour % 6 == 0:
            mm = d["next_6_hours"]["details"].get("precipitation_amount")
        else:
            continue
        if mm is None:
            continue
        f = t.astimezone(tz).strftime("%Y-%m-%d")
        out[f] = out.get(f, 0.0) + float(mm)
    return out


def correr() -> pd.DataFrame:
    generado = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    filas = []
    for finca, (lat, lon) in FINCAS.items():
        r = pedir(URL, params={"lat": round(lat, 4), "lon": round(lon, 4)}).json()
        for f, mm in sorted(lluvia_diaria(r["properties"]["timeseries"]).items()):
            filas.append({"generado_utc": generado, "finca": finca, "fecha": f, "metno_mm": round(mm, 2)})
    return pd.DataFrame(filas)
