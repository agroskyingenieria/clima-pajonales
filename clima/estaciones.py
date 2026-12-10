"""Lluvia diaria medida por ESTACIONES AUTOMÁTICAS (Davis El Triunfo, IDEAM Hacienda Pajonales).
Es la verdad con la que se valida el pronóstico. Un día solo cuenta si la serie está completa;
si faltan registros queda SIN_LECTURA (nunca se rellena con 0)."""
import pandas as pd
from .config import DATOS

ZONA = "America/Bogota"
IDEAM_REGISTROS_DIA = 144      # 24 h × 6 registros de 10 min
IDEAM_MIN_COBERTURA = 0.90
DAVIS_MIN_LECTURAS = 18        # lecturas horarias mínimas en el día local


def _leer(n):
    r = DATOS / f"{n}.csv"
    return pd.read_csv(r, dtype={"estacion": str}) if r.exists() else pd.DataFrame()


def ideam_diaria() -> pd.DataFrame:
    d = _leer("ideam_precip_10min")
    if d.empty:
        return pd.DataFrame()
    d["t"] = pd.to_datetime(d.fecha_local, errors="coerce")
    d = d.dropna(subset=["t"])
    # el valor de las 00:10 corresponde al intervalo 00:00–00:10; el de las 24:00 (00:00) cierra el día anterior
    d["dia"] = (d.t - pd.Timedelta(minutes=10)).dt.date
    hoy = pd.Timestamp.now(tz=ZONA).date()
    f = []
    for (est, dia), g in d.groupby(["estacion", "dia"]):
        if dia >= hoy:
            continue  # día en curso: incompleto
        n = g.t.nunique()
        ok = n >= IDEAM_MIN_COBERTURA * IDEAM_REGISTROS_DIA
        f.append({"fecha": dia, "estacion": est, "fuente": "IDEAM", "mm": round(g.valor_mm.sum(), 2) if ok else None,
                  "n_registros": n, "estado": "OK" if ok else "SIN_LECTURA"})
    return pd.DataFrame(f)


def davis_diaria() -> pd.DataFrame:
    """Usa la hora REAL de la observación (campo ts del sensor), no la hora en que se consultó la API:
    si la consola se desconecta, la API devuelve el último dato viejo y no debe contarse como lectura nueva."""
    d = _leer("davis_actual")
    if d.empty:
        return pd.DataFrame()
    ll = d[d.campo == "rainfall_day_mm"][["ts_utc", "estacion", "lsid", "valor"]].copy()
    ts = d[d.campo == "ts"][["ts_utc", "estacion", "lsid", "valor"]].rename(columns={"valor": "ts_obs"})
    d = ll.merge(ts, on=["ts_utc", "estacion", "lsid"], how="inner")
    if d.empty:
        return pd.DataFrame()
    d["t"] = pd.to_datetime(d.ts_obs, unit="s", utc=True).dt.tz_convert(ZONA)
    d["dia"] = d.t.dt.date
    hoy = pd.Timestamp.now(tz=ZONA).date()
    f = []
    for (est, dia), g in d.groupby(["estacion", "dia"]):
        if dia >= hoy:
            continue
        n = g.ts_obs.nunique()
        ok = n >= DAVIS_MIN_LECTURAS
        # rainfall_day_mm acumula desde las 00:00 y se reinicia: el máximo del día es el total
        f.append({"fecha": dia, "estacion": str(est), "fuente": "DAVIS", "mm": round(g.valor.max(), 2) if ok else None,
                  "n_registros": n, "estado": "OK" if ok else "SIN_LECTURA"})
    return pd.DataFrame(f)


def correr():
    partes = [x for x in (ideam_diaria(), davis_diaria()) if not x.empty]
    if not partes:
        print("[estaciones] sin días completos todavía")
        return
    t = pd.concat(partes, ignore_index=True)
    t.sort_values(["fuente", "estacion", "fecha"]).to_csv(DATOS / "lluvia_estaciones_diaria.csv", index=False)
    print(f"[estaciones] {len(t)} días-estación ({(t.estado == 'OK').sum()} completos)")
