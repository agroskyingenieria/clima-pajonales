"""Pronóstico vs lluvia medida por las ESTACIONES AUTOMÁTICAS (Davis El Triunfo / IDEAM Hacienda Pajonales).
Los pluviómetros manuales NO validan el pronóstico (se cargan con retraso): son referencia por zona.
Solo compara días completos de la estación y con un pronóstico emitido ANTES de ese día.
No inventa nada: si no hay días comparables, devuelve vacío y el panel lo dice."""
import numpy as np
import pandas as pd
from .config import DATOS, ESTACION_FINCA


def _leer(nombre):
    r = DATOS / f"{nombre}.csv"
    return pd.read_csv(r, dtype={"estacion": str}) if r.exists() else pd.DataFrame()


def comparar() -> pd.DataFrame:
    obs, ens, met = _leer("lluvia_estaciones_diaria"), _leer("ensemble_historico"), _leer("metno_historico")
    if obs.empty or ens.empty:
        return pd.DataFrame()
    obs = obs[obs.estado == "OK"].copy()
    obs["fecha"] = pd.to_datetime(obs.fecha, errors="coerce").dt.date
    obs["estacion"] = obs.estacion.astype(str)
    filas = []
    for finca, (fuente, est) in ESTACION_FINCA.items():
        g = obs[(obs.fuente == fuente) & (obs.estacion == est)]
        filas.append(pd.DataFrame({"fecha": g.fecha, "finca": finca, "obs_mm": g.mm, "fuente_obs": f"{fuente} {est}"}))
    obs = pd.concat(filas, ignore_index=True) if filas else pd.DataFrame()
    if obs.empty:
        return pd.DataFrame()
    e = ens[ens.modelo == "Combinado"].copy()
    e["fecha"] = pd.to_datetime(e.fecha, errors="coerce").dt.date
    # hora local de Bogotá (UTC-5) en la que se emitió el pronóstico
    e["emitido"] = pd.to_datetime(e.generado_utc, errors="coerce", utc=True).dt.tz_convert("America/Bogota")
    e["lead_dias"] = [(f - g.date()).days if pd.notna(g) and f is not None else None for f, g in zip(e.fecha, e.emitido)]
    e = e[e.lead_dias >= 1].sort_values("emitido").drop_duplicates(["finca", "fecha", "lead_dias"], keep="last")
    e = e.rename(columns={"media_mm": "pron_media_mm", "prob_ge_1mm_pct": "pron_prob_ge1mm_pct", "prob_ge_5mm_pct": "pron_prob_ge5mm_pct"})
    e = e[["finca", "fecha", "lead_dias", "pron_media_mm", "pron_prob_ge1mm_pct", "pron_prob_ge5mm_pct"]]
    if not met.empty:
        m = met.copy()
        m["fecha"] = pd.to_datetime(m.fecha, errors="coerce").dt.date
        m["emitido"] = pd.to_datetime(m.generado_utc, errors="coerce", utc=True).dt.tz_convert("America/Bogota")
        m["lead_dias"] = [(f - g.date()).days if pd.notna(g) and f is not None else None for f, g in zip(m.fecha, m.emitido)]
        m = m[m.lead_dias >= 1].sort_values("emitido").drop_duplicates(["finca", "fecha", "lead_dias"], keep="last")
        e = e.merge(m[["finca", "fecha", "lead_dias", "metno_mm"]], on=["finca", "fecha", "lead_dias"], how="left")
    else:
        e["metno_mm"] = float("nan")
    d = e.merge(obs, on=["finca", "fecha"], how="inner").sort_values(["finca", "fecha", "lead_dias"])
    d.to_csv(DATOS / "verificacion_diaria.csv", index=False)
    return d


def resumen(d: pd.DataFrame) -> pd.DataFrame:
    """Por finca y anticipación: n, error medio absoluto, sesgo y Brier de lluvia ≥1 mm."""
    if d.empty:
        return pd.DataFrame()
    f = []
    for (finca, lead), g in d.groupby(["finca", "lead_dias"]):
        ev = (g.obs_mm >= 1).astype(float)
        p = g.pron_prob_ge1mm_pct / 100.0
        ev5 = (g.obs_mm >= 5).astype(float)
        p5 = g.pron_prob_ge5mm_pct / 100.0
        gm = g.dropna(subset=["metno_mm"])
        f.append({"finca": finca, "lead_dias": int(lead), "n_dias": len(g),
                  "obs_media_mm": round(g.obs_mm.mean(), 2),
                  "mae_ensemble_mm": round((g.pron_media_mm - g.obs_mm).abs().mean(), 2),
                  "sesgo_ensemble_mm": round((g.pron_media_mm - g.obs_mm).mean(), 2),
                  "mae_metno_mm": round((gm.metno_mm - gm.obs_mm).abs().mean(), 2) if len(gm) else None,
                  "brier_ge1mm": round(((p - ev) ** 2).mean(), 3),
                  "brier_ge5mm": round(((p5 - ev5) ** 2).mean(), 3),
                  "p5_pron_media_pct": round(100 * p5.mean(), 1), "p5_real_pct": round(100 * ev5.mean(), 1)})
    r = pd.DataFrame(f)
    r.to_csv(DATOS / "verificacion_resumen.csv", index=False)
    return r


def correr():
    d = comparar()
    r = resumen(d)
    c = curva_p5(d)
    print(f"[verificacion] {len(d)} pares pronóstico-observado; {len(r)} filas de resumen; curva ≥5 mm: {len(c)} tramos")


# ---- Calibración de la probabilidad de lluvia ≥5 mm (se reajusta sola con cada día nuevo medido) ----
BORDES_P5 = [0, 10, 30, 50, 70, 101]   # % que dice el conjunto de modelos
K_PRIOR = 60                          # peso (en pronósticos) de lo que dicen los modelos; los pronósticos de un mismo día son casi repetidos, 60 ≈ 7 días independientes


def curva_p5(d: pd.DataFrame) -> pd.DataFrame:
    """Fiabilidad empírica: cuando el conjunto de modelos dice X % de ≥5 mm, ¿qué % de veces llovió ≥5 mm?
    Solo con días completos de estaciones automáticas. Cada tramo parte de lo que dicen los propios modelos (K_PRIOR pronósticos virtuales) y se mueve hacia lo observado a medida que hay más días y se obliga a que crezca con la probabilidad bruta. Se escribe calibracion_p5.csv."""
    cols = ["desde", "hasta", "n", "llovio_5mm", "x_medio", "real_pct", "ajustada_pct"]
    if d.empty or "pron_prob_ge5mm_pct" not in d:
        return pd.DataFrame(columns=cols)
    g = d.dropna(subset=["pron_prob_ge5mm_pct", "obs_mm"])
    if len(g) < 20:
        return pd.DataFrame(columns=cols)
    base = float((g.obs_mm >= 5).mean())
    f = []
    for lo, hi in zip(BORDES_P5[:-1], BORDES_P5[1:]):
        h = g[(g.pron_prob_ge5mm_pct >= lo) & (g.pron_prob_ge5mm_pct < hi)]
        n, k = len(h), int((h.obs_mm >= 5).sum())
        f.append({"desde": lo, "hasta": min(hi, 100), "n": n, "llovio_5mm": k,
                  "x_medio": round(float(h.pron_prob_ge5mm_pct.mean()), 1) if n else (lo + min(hi, 100)) / 2,
                  "real_pct": round(100 * k / n, 1) if n else None,
                  "ajustada_pct": 100 * (k + K_PRIOR * ((float(h.pron_prob_ge5mm_pct.mean()) / 100) if n else base)) / (n + K_PRIOR)})
    r = pd.DataFrame(f)
    r["ajustada_pct"] = r.ajustada_pct.cummax().round(1)      # nunca baja al subir la probabilidad bruta
    r.to_csv(DATOS / "calibracion_p5.csv", index=False)
    return r


def aplicar_p5(curva: pd.DataFrame, bruta):
    """Probabilidad ≥5 mm ajustada (%) para una probabilidad bruta (%), interpolando entre tramos."""
    if curva is None or curva.empty or bruta is None or pd.isna(bruta):
        return None
    xs, ys = list(curva.x_medio.astype(float)), list(curva.ajustada_pct.astype(float))
    return round(float(np.interp(float(bruta), xs, ys)), 1)
