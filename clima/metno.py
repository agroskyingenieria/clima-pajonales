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


def clima_diario(serie: list) -> dict:
    """{fecha local: (tmin, tmax, viento medio m/s, n puntos)} con los instantes del pronóstico.
    En días lejanos MET entrega 1 punto cada 6 h: son valores aproximados (n puntos bajo)."""
    tz = ZoneInfo(ZONA)
    acum = {}
    for p in serie:
        det = p["data"].get("instant", {}).get("details", {})
        t = datetime.fromisoformat(p["time"].replace("Z", "+00:00")).astimezone(tz)
        a = acum.setdefault(t.strftime("%Y-%m-%d"), {"t": [], "v": []})
        if det.get("air_temperature") is not None:
            a["t"].append(float(det["air_temperature"]))
        if det.get("wind_speed") is not None:
            a["v"].append(float(det["wind_speed"]))
    out = {}
    for f, a in acum.items():
        if len(a["t"]) >= 3 and len(a["v"]) >= 3:
            out[f] = (round(min(a["t"]), 1), round(max(a["t"]), 1), round(sum(a["v"]) / len(a["v"]), 1), len(a["t"]))
    return out


def correr() -> pd.DataFrame:
    generado = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    filas = []
    for finca, (lat, lon) in FINCAS.items():
        r = pedir(URL, params={"lat": round(lat, 4), "lon": round(lon, 4)}).json()
        ts = r["properties"]["timeseries"]
        cd = clima_diario(ts)
        for f, mm in sorted(lluvia_diaria(ts).items()):
            fila = {"generado_utc": generado, "finca": finca, "fecha": f, "metno_mm": round(mm, 2)}
            if f in cd:
                fila.update({"tmin_c": cd[f][0], "tmax_c": cd[f][1], "viento_ms_media": cd[f][2], "puntos_dia": cd[f][3]})
            filas.append(fila)
    return pd.DataFrame(filas)
