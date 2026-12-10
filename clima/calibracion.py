"""Calibración de los modelos con tu histórico: pronóstico pasado (Open-Meteo Historical Forecast API)
frente a la lluvia diaria observada por los pluviómetros de cada finca.

OJO con lo que significa:
  * La API entrega pronósticos de CORTO plazo (primeras horas de cada corrida del modelo), no del día 5 o 7.
  * La observación es el promedio de los pluviómetros de la finca ('-' = sin lectura y no se usa; vacío = 0 mm).
  * Es un ajuste HISTÓRICO por zona; no es validación en tiempo real.
Se ejecuta si no hay resultados o si tienen más de 30 días (o con: python run.py calibracion)."""
import time
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
from .config import DATOS, FINCAS, ZONA
from .http import pedir

URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
MODELOS = {"ecmwf_ifs025": "ECMWF IFS", "gfs_seamless": "GFS"}
INICIOS = [2022, 2023, 2024, 2025]          # se prueba desde el año más antiguo disponible
BINS = [(0, 0.2), (0.2, 1), (1, 3), (3, 6), (6, 10), (10, 20), (20, 1e9)]
MAX_EDAD_DIAS = 30


def totales_diarios(hourly: dict, clave="precipitation") -> pd.Series:
    """Suma diaria (mm) exigiendo 24 h con dato; días con huecos se descartan (no se rellenan con 0)."""
    t = pd.to_datetime(hourly["time"])
    s = pd.Series(hourly[clave], index=t, dtype="float64")
    g = s.groupby(s.index.date)
    tot = g.sum(min_count=24)
    cnt = g.count()
    tot[cnt < 24] = np.nan
    tot.index = pd.to_datetime(tot.index)
    return tot.dropna()


def bajar(finca, lat, lon, modelo, fin: datetime) -> pd.Series:
    for anio in INICIOS:
        ini = datetime(anio, 1, 1)
        try:
            r = pedir(URL, params={"latitude": lat, "longitude": lon, "start_date": ini.strftime("%Y-%m-%d"),
                                   "end_date": fin.strftime("%Y-%m-%d"), "hourly": "precipitation",
                                   "models": modelo, "timezone": ZONA}).json()
            s = totales_diarios(r["hourly"])
            if len(s) > 200:
                print(f"[calibracion] {finca} {modelo}: {len(s)} días desde {s.index.min().date()}")
                return s
            print(f"[calibracion] {finca} {modelo}: muy pocos días con inicio {anio} ({len(s)})")
        except Exception as e:  # sin datos para ese rango: se prueba un inicio más reciente
            print(f"[calibracion] {finca} {modelo} inicio {anio}: {type(e).__name__}: {str(e)[:160]}")
        time.sleep(1)
    return pd.Series(dtype="float64")


def _obs():
    r = DATOS / "lluvia_finca_diaria.csv"
    if not r.exists():
        return pd.DataFrame()
    d = pd.read_csv(r, parse_dates=["fecha"])
    # Solo hasta la última fecha con lectura real: después, "sin fila" aún no significa "no llovió" (Excel sin actualizar).
    ultima = d.loc[d.origen == "OK", "fecha"].max()
    d = d[d.fecha <= ultima]
    return d[d.origen != "SIN_DATO"][["fecha", "finca", "mm_promedio"]].rename(columns={"mm_promedio": "obs_mm"})


def _cat(p, o, u):
    """tabla de contingencia para el umbral u (mm)."""
    a, b, c = ((p >= u) & (o >= u)).sum(), ((p >= u) & (o < u)).sum(), ((p < u) & (o >= u)).sum()
    return a, b, c


def metricas(par: pd.DataFrame) -> pd.DataFrame:
    f = []
    for (finca, modelo), g in par.groupby(["finca", "modelo"]):
        grupos = [("todo", g)] + [(f"mes {m:02d}", h) for m, h in g.groupby(g.fecha.dt.month)]
        for nombre, h in grupos:
            if len(h) < 20:
                continue
            fila = {"finca": finca, "modelo": modelo, "grupo": nombre, "n_dias": len(h),
                    "obs_total_mm": round(h.obs_mm.sum(), 0), "pron_total_mm": round(h.pron_mm.sum(), 0),
                    "sesgo_razon": round(h.pron_mm.sum() / h.obs_mm.sum(), 2) if h.obs_mm.sum() > 0 else None,
                    "mae_mm": round((h.pron_mm - h.obs_mm).abs().mean(), 2),
                    "corr": round(h.pron_mm.corr(h.obs_mm), 2) if h.pron_mm.std() > 0 and h.obs_mm.std() > 0 else None}
            for u in (1, 5, 10):
                a, b, c = _cat(h.pron_mm, h.obs_mm, u)
                fila[f"pod_{u}mm"] = round(a / (a + c), 2) if a + c else None        # aciertos sobre eventos reales
                fila[f"far_{u}mm"] = round(b / (a + b), 2) if a + b else None        # falsas alarmas sobre alertas
                fila[f"sesgo_frec_{u}mm"] = round((a + b) / (a + c), 2) if a + c else None  # >1 = pronostica de más
            f.append(fila)
    return pd.DataFrame(f)


def tabla_bins(par: pd.DataFrame) -> pd.DataFrame:
    """Cuando el modelo pronostica X mm, ¿qué se observó en la finca? (fiabilidad empírica)."""
    f = []
    for (finca, modelo), g in par.groupby(["finca", "modelo"]):
        for lo, hi in BINS:
            h = g[(g.pron_mm >= lo) & (g.pron_mm < hi)]
            if len(h) >= 10:
                f.append({"finca": finca, "modelo": modelo, "pron_desde_mm": lo, "pron_hasta_mm": None if hi > 1e8 else hi,
                          "n_dias": len(h), "pron_medio_mm": round(h.pron_mm.mean(), 1), "obs_medio_mm": round(h.obs_mm.mean(), 1),
                          "p_obs_ge1mm_pct": round(100 * (h.obs_mm >= 1).mean()), "p_obs_ge5mm_pct": round(100 * (h.obs_mm >= 5).mean()),
                          "p_obs_ge10mm_pct": round(100 * (h.obs_mm >= 10).mean())})
    return pd.DataFrame(f)


def ajuste(par: pd.DataFrame, min_dias=45, tope=(0.3, 1.5)) -> pd.DataFrame:
    """Factor mensual = lluvia observada / lluvia pronosticada (por finca y modelo), acotado.
    Si un mes tiene pocos días, se usa el factor de todo el año de esa finca y modelo."""
    f = []
    for (finca, modelo), g in par.groupby(["finca", "modelo"]):
        glob = g.obs_mm.sum() / g.pron_mm.sum() if g.pron_mm.sum() > 0 else 1.0
        for mes in range(1, 13):
            h = g[g.fecha.dt.month == mes]
            ok = len(h) >= min_dias and h.pron_mm.sum() > 0
            fac = h.obs_mm.sum() / h.pron_mm.sum() if ok else glob
            f.append({"finca": finca, "modelo": modelo, "mes": mes, "n_dias": len(h), "factor": round(float(min(max(fac, tope[0]), tope[1])), 2),
                      "origen": "mes" if ok else "global"})
    return pd.DataFrame(f)


def necesita_correr() -> bool:
    r = DATOS / "calibracion_ajuste.csv"
    return (not r.exists()) or (datetime.now().timestamp() - r.stat().st_mtime > MAX_EDAD_DIAS * 86400)


def correr(forzar=True):
    marca = DATOS / "calibracion_intento.txt"
    if not forzar:
        if not necesita_correr():
            print("[calibracion] resultados recientes; no se repite")
            return
        try:
            ultimo = datetime.fromisoformat(marca.read_text().split()[0])
        except Exception:
            ultimo = None
        if ultimo and (datetime.now() - ultimo).total_seconds() < 24 * 3600 and "fallo" in marca.read_text():
            print("[calibracion] último intento fallido hace menos de 24 h; se reintenta más tarde")
            return
    DATOS.mkdir(exist_ok=True)
    obs = _obs()
    if obs.empty:
        raise RuntimeError("Falta data/lluvia_finca_diaria.csv (corra pluviometros primero).")
    fin = min(obs.fecha.max().to_pydatetime(), datetime.now() - timedelta(days=2))
    pares = []
    for finca, (lat, lon) in FINCAS.items():
        o = obs[obs.finca == finca].set_index("fecha").obs_mm
        for m, etiqueta in MODELOS.items():
            s = bajar(finca, round(lat, 4), round(lon, 4), m, fin)
            if s.empty:
                continue
            x = pd.concat([s.rename("pron_mm"), o], axis=1, join="inner").dropna().reset_index(names="fecha")
            x["finca"], x["modelo"] = finca, etiqueta
            pares.append(x)
    if not pares:
        marca.write_text(datetime.now().isoformat() + " fallo")
        raise RuntimeError("La API histórica no devolvió datos para ningún modelo (ver registro).")
    par = pd.concat(pares, ignore_index=True)
    par.to_csv(DATOS / "calibracion_pares.csv", index=False)
    met, bins = metricas(par), tabla_bins(par)
    met.to_csv(DATOS / "calibracion_metricas.csv", index=False)
    bins.to_csv(DATOS / "calibracion_bins.csv", index=False)
    ajuste(par).to_csv(DATOS / "calibracion_ajuste.csv", index=False)
    marca.unlink(missing_ok=True)
    print(f"[calibracion] {len(par)} pares; {len(met)} métricas; {len(bins)} bins")
