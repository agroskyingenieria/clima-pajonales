"""Clima base de cada finca con el histórico manual de pluviómetros (2009–hoy).
Es REFERENCIA histórica por zona: no valida pronósticos en tiempo real.
Regla del usuario: día sin fila = 0 mm; '-' / dudoso = sin lectura (no se cuenta).
Se usan solo años completos (ver ANIO_INI/ANIO_FIN) para que los meses sean comparables."""
import numpy as np
import pandas as pd
from .config import DATOS, FINCAS

ANIO_INI = 2010
VENTANA_DIAS = 7  # ± días alrededor de cada fecha para la climatología diaria


def _leer(n):
    r = DATOS / f"{n}.csv"
    return pd.read_csv(r, parse_dates=["fecha"]) if r.exists() else pd.DataFrame()


def _serie():
    d = _leer("lluvia_finca_diaria")
    if d.empty:
        return d
    d = d[d.origen != "SIN_DATO"].copy()
    d["a"], d["m"], d["d"] = d.fecha.dt.year, d.fecha.dt.month, d.fecha.dt.day
    return d


def anio_fin(d):
    """Último año completo en los datos (si el último dato ya es 31-dic, ese año cuenta)."""
    u = d.fecha.max()
    return u.year if (u.month == 12 and u.day == 31) else u.year - 1


def mensual(d, a1):
    f = []
    for finca, g in d.groupby("finca"):
        g = g[(g.a >= ANIO_INI) & (g.a <= a1)]
        for m, h in g.groupby("m"):
            tot = h.groupby("a").mm_promedio.sum()
            llu = h[h.mm_promedio >= 1]
            f.append({"finca": finca, "mes": int(m), "anios": int(tot.size),
                      "total_medio_mm": round(tot.mean(), 1), "total_mediana_mm": round(tot.median(), 1),
                      "total_p10_mm": round(tot.quantile(.10), 1), "total_p90_mm": round(tot.quantile(.90), 1),
                      "dias_lluvia_medios": round((h.mm_promedio >= 1).groupby(h.a).sum().mean(), 1),
                      "mm_por_dia_de_lluvia": round(llu.mm_promedio.mean(), 1) if len(llu) else None,
                      "prob_dia_ge1mm_pct": round(100 * (h.mm_promedio >= 1).mean(), 1),
                      "prob_dia_ge5mm_pct": round(100 * (h.mm_promedio >= 5).mean(), 1),
                      "prob_dia_ge10mm_pct": round(100 * (h.mm_promedio >= 10).mean(), 1),
                      "prob_dia_ge20mm_pct": round(100 * (h.mm_promedio >= 20).mean(), 1)})
    return pd.DataFrame(f)


def diaria(d, a1):
    """Por finca y día del año (mes-día): prob ≥1/≥5/≥10 mm y media, con ventana ±VENTANA_DIAS."""
    f = []
    base = pd.Timestamp("2001-01-01")
    for finca, g in d.groupby("finca"):
        g = g[(g.a >= ANIO_INI) & (g.a <= a1)].copy()
        g["k"] = [(pd.Timestamp(2001, m, min(dd, 28 if m == 2 else dd)) - base).days for m, dd in zip(g.m, g.d)]
        for k in range(365):
            dif = (g.k - k + 182) % 365 - 182
            h = g[dif.abs() <= VENTANA_DIAS]
            fe = base + pd.Timedelta(days=k)
            f.append({"finca": finca, "mes": fe.month, "dia": fe.day, "n": len(h),
                      "p1": round(100 * (h.mm_promedio >= 1).mean(), 1), "p5": round(100 * (h.mm_promedio >= 5).mean(), 1),
                      "p10": round(100 * (h.mm_promedio >= 10).mean(), 1), "media_mm": round(h.mm_promedio.mean(), 2)})
    return pd.DataFrame(f)


def acumulado_a_la_fecha(d, a1, mes, dia):
    """Por finca: lista de totales mm del 1 al `dia` del `mes` en cada año completo (para comparar el mes en curso)."""
    out = {}
    for finca, g in d.groupby("finca"):
        g = g[(g.a >= ANIO_INI) & (g.a <= a1) & (g.m == mes) & (g.d <= dia)]
        out[finca] = g.groupby("a").mm_promedio.sum().round(1).to_dict()
    return out


def relacion_pluviometros():
    """Correlación de la lluvia diaria y razón de volumen entre pluviómetros (solo días con lectura válida de ambos)."""
    r = DATOS / "pluviometros_diario.csv"
    if not r.exists():
        return pd.DataFrame()
    p = pd.read_csv(r, parse_dates=["fecha"])
    p = p[p.estado == "LECTURA"]
    w = p.pivot_table(index="fecha", columns="pluviometro", values="mm", aggfunc="mean")
    f = []
    for finca in FINCAS:
        nombres = p[p.finca == finca].pluviometro.unique()
        for n in nombres:
            for o in w.columns:
                if o == n or o not in nombres and False:
                    continue
            ref = w[[c for c in nombres if c != n]].mean(axis=1) if len(nombres) > 1 else None
            if ref is None:
                continue
            x = pd.concat([w[n], ref], axis=1, keys=["a", "b"]).dropna()
            x = x[(x.a > 0) | (x.b > 0)]
            if len(x) >= 30:
                f.append({"finca": finca, "pluviometro": n, "dias_comparados": len(x),
                          "correlacion": round(x.a.corr(x.b), 2),
                          "razon_vs_resto_de_la_finca": round(x.a.sum() / x.b.sum(), 2) if x.b.sum() else None})
    return pd.DataFrame(f)


def correr():
    d = _serie()
    if d.empty:
        print("[climatologia] sin lluvia_finca_diaria.csv")
        return
    a1 = anio_fin(d)
    m, di = mensual(d, a1), diaria(d, a1)
    m.to_csv(DATOS / "climatologia_mensual.csv", index=False)
    di.to_csv(DATOS / "climatologia_diaria.csv", index=False)
    r = relacion_pluviometros()
    if not r.empty:
        r.to_csv(DATOS / "pluviometros_relacion.csv", index=False)
    print(f"[climatologia] años {ANIO_INI}-{a1}; mensual {len(m)} filas, diaria {len(di)}, relación {len(r)}")
