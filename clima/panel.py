"""Genera docs/index.html (un solo archivo, sin dependencias) con los últimos datos."""
import html
from datetime import datetime
import pandas as pd
from .config import DATOS, DOCS, FINCAS, UMBRALES_MM
from . import verificacion


def _leer(nombre):
    ruta = DATOS / f"{nombre}.csv"
    return pd.read_csv(ruta) if ruta.exists() else pd.DataFrame()


def _color(p):
    return "#fff" if p < 20 else "#cfe8ff" if p < 40 else "#8fc6ff" if p < 60 else "#4a9bf0" if p < 80 else "#1f6fd1"


def seccion_lluvia() -> str:
    ens, met = _leer("ensemble_historico"), _leer("metno_historico")
    if ens.empty:
        return "<p>Aún no hay pronóstico guardado. Ejecute <code>python run.py pronostico</code>.</p>"
    ens = ens[ens.generado_utc == ens.generado_utc.max()]
    out = [f"<p class=meta>Pronóstico generado: {html.escape(str(ens.generado_utc.iloc[0]))} (UTC)</p>"]
    for finca in FINCAS:
        d = ens[(ens.finca == finca) & (ens.modelo == "Combinado")]
        if d.empty:
            d = ens[ens.finca == finca].drop_duplicates("fecha")
        m = {}
        if not met.empty:
            mm = met[(met.finca == finca) & (met.generado_utc == met.generado_utc.max())]
            m = dict(zip(mm.fecha, mm.metno_mm))
        cab = "".join(f"<th>≥{u} mm</th>" for u in UMBRALES_MM)
        filas = []
        for _, r in d.sort_values("fecha").iterrows():
            celdas = "".join(
                f"<td style='background:{_color(r[f'prob_ge_{u}mm_pct'])}'>{r[f'prob_ge_{u}mm_pct']:.0f}%</td>"
                for u in UMBRALES_MM)
            filas.append(f"<tr><td>{r.fecha}</td><td>{r.media_mm:.1f}</td>"
                         f"<td>{r.p10_mm:.1f} – {r.p90_mm:.1f}</td>{celdas}"
                         f"<td>{m.get(r.fecha, '–')}</td></tr>")
        out.append(f"<h3>{html.escape(finca)}</h3><table><tr><th>Fecha</th><th>Media (mm)</th>"
                   f"<th>Rango P10–P90 (mm)</th>{cab}<th>MET Norway (mm)</th></tr>{''.join(filas)}</table>")
    return "".join(out)


def seccion_davis() -> str:
    d = _leer("davis_actual")
    if d.empty:
        return "<p>Sin lecturas de la Davis todavía.</p>"
    ult = d[d.ts_utc == d.ts_utc.max()]
    f = "".join(f"<tr><td>{html.escape(str(r.campo))}</td><td>{r.valor}</td></tr>" for r in ult.itertuples())
    return f"<p class=meta>Estación {html.escape(str(ult.estacion.iloc[0]))} – {html.escape(str(ult.ts_utc.iloc[0]))} UTC</p><table><tr><th>Campo</th><th>Valor</th></tr>{f}</table>"


def seccion_ideam() -> str:
    d = _leer("ideam_horario")
    if d.empty:
        return "<p>Sin datos IDEAM todavía.</p>"
    filas = []
    for (nombre, var), g in d.groupby(["nombre", "variable"]):
        u = g.sort_values("fecha_local").iloc[-1]
        filas.append(f"<tr><td>{html.escape(nombre)}</td><td>{html.escape(var)}</td><td>{u.valor}</td><td>{u.fecha_local}</td></tr>")
    return f"<table><tr><th>Estación</th><th>Variable</th><th>Último valor</th><th>Fecha local</th></tr>{''.join(filas)}</table>"



def _davis_ultimo():
    """Última lectura y su hora REAL de observación (campo ts), que puede ser vieja si la consola no reporta."""
    d = _leer("davis_actual")
    if d.empty:
        return None, {}
    ult = d[d.ts_utc == d.ts_utc.max()]
    v = dict(zip(ult.campo, ult.valor))
    obs = ult[(ult.campo == "ts") & (ult.lsid == ult[ult.campo == "rainfall_day_mm"].lsid.max())] if (ult.campo == "rainfall_day_mm").any() else ult[ult.campo == "ts"]
    ts_obs = pd.to_datetime(obs.valor.max(), unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ") if not obs.empty else ult.ts_utc.iloc[0]
    return ts_obs, v


def _hace(ts_utc):
    try:
        t = pd.to_datetime(ts_utc, utc=True)
        m = int((pd.Timestamp.now(tz="UTC") - t).total_seconds() // 60)
        return f"hace {m} min" if m < 120 else f"hace {m // 60} h – SIN REPORTAR, dato viejo"
    except Exception:
        return ""


def _f2c(f):
    return (f - 32) / 1.8


def seccion_estado() -> str:
    """Tarjetas con lo que miden HOY las estaciones activas (sin umbrales ni alertas)."""
    tarjetas = []
    ts, v = _davis_ultimo()
    if v:
        it = []
        # La API de WeatherLink v2 entrega °F, mph, inHg; aquí se convierten.
        for campo, et, fn, u in [("temp", "Temperatura", _f2c, "°C"), ("hum", "Humedad", lambda x: x, "%"),
                                 ("dew_point", "Punto de rocío", _f2c, "°C"),
                                 ("wind_speed_last", "Viento actual", lambda x: x * 0.44704, "m/s"),
                                 ("wind_speed_avg_last_10_min", "Viento prom. 10 min", lambda x: x * 0.44704, "m/s"),
                                 ("wind_dir_last", "Dirección viento", lambda x: x, "°"),
                                 ("bar_sea_level", "Presión (nivel mar)", lambda x: x * 33.8639, "hPa"),
                                 ("uv_index", "Índice UV", lambda x: x, ""),
                                 ("solar_rad", "Radiación solar", lambda x: x, "W/m²"),
                                 ("rain_rate_last_mm", "Intensidad lluvia", lambda x: x, "mm/h"),
                                 ("rainfall_last_60_min_mm", "Lluvia última hora", lambda x: x, "mm"),
                                 ("rainfall_day_mm", "Lluvia hoy", lambda x: x, "mm"),
                                 ("rainfall_last_24_hr_mm", "Lluvia últimas 24 h", lambda x: x, "mm")]:
            if campo in v:
                it.append((et, f"{fn(float(v[campo])):.1f} {u}".strip()))
        tarjetas.append(("Davis – El Triunfo", f"{ts} UTC ({_hace(ts)})", it))
    i = _leer("ideam_horario")
    if not i.empty:
        for est, g in i.groupby("nombre"):
            it, ult = [], g.fecha_local.max()
            for var, et, u in [("temperatura_C", "Temperatura", "°C"), ("viento_vel_ms", "Viento", "m/s"),
                               ("viento_dir_grados", "Dirección viento", "°"), ("__nada__", "", "")]:
                h = g[g.variable == var].sort_values("fecha_local")
                if not h.empty:
                    it.append((f"{et} ({h.iloc[-1].fecha_local[11:16]})", f"{h.iloc[-1].valor:.1f} {u}"))
            pr = _leer("ideam_precip_10min")
            pr = pr[pr.nombre == est].sort_values("fecha_local") if not pr.empty else pr
            if not pr.empty:
                it.append((f"Lluvia últimas 6 lecturas de 10 min (hasta {pr.iloc[-1].fecha_local[11:16]})",
                           f"{pr.tail(6).valor_mm.sum():.1f} mm"))
            if it:
                tarjetas.append((f"IDEAM – {est}", f"último dato {ult} (hora local)", it))
    if not tarjetas:
        return "<p>Sin lecturas de estaciones todavía.</p>"
    html_t = "".join(
        f"<div class=card><h3>{html.escape(t)}</h3><p class=meta>{html.escape(sub)}</p>"
        + "".join(f"<div class=row><span>{html.escape(a)}</span><b>{html.escape(b)}</b></div>" for a, b in it)
        + "</div>" for t, sub, it in tarjetas)
    return f"<div class=cards>{html_t}</div>"


def seccion_observada() -> str:
    d = _leer("lluvia_finca_diaria")
    if d.empty:
        return "<p>Sin lluvia observada (cargue data/Precipitaciones.xlsx).</p>"
    out = []
    for finca in FINCAS:
        g = d[d.finca == finca].sort_values("fecha").tail(10)
        filas = "".join(f"<tr><td>{r.fecha}</td><td>{r.mm_promedio:.1f}</td><td>{int(r.n_pluviometros)}</td>"
                        f"<td>{html.escape(str(r.origen))}</td></tr>" for r in g.itertuples())
        out.append(f"<h3>{html.escape(finca)}</h3><table><tr><th>Fecha</th><th>mm (promedio pluviómetros)</th>"
                   f"<th>Pluviómetros</th><th>Origen</th></tr>{filas}</table>")
    return (f"<p class=meta>Solo referencia por zona e histórico: NO se usa para validar el pronóstico (se carga con retraso). Último día con datos en el Excel: {d.fecha.max()}. Un día sin fila cuenta como 0 mm "
            f"dentro del rango cargado; no se asume nada después de esa fecha.</p>" + "".join(out))


def seccion_verificacion() -> str:
    d = verificacion.comparar()
    r = verificacion.resumen(d)
    if r.empty:
        return ("<p>Todavía no hay días comparables. Se valida con la Davis (El Triunfo) y la estación IDEAM Hacienda "
                "Pajonales, solo con días completos y pronósticos emitidos antes de ese día. Los pronósticos guardados "
                "empiezan el 2026-12-09, así que la primera comparación aparece al cerrar un día completo.</p>")
    f = "".join(f"<tr><td>{x.finca}</td><td>{x.lead_dias}</td><td>{x.n_dias}</td><td>{x.obs_media_mm}</td>"
                f"<td>{x.mae_ensemble_mm}</td><td>{x.sesgo_ensemble_mm}</td>"
                f"<td>{'–' if pd.isna(x.mae_metno_mm) else x.mae_metno_mm}</td><td>{x.brier_ge1mm}</td></tr>"
                for x in r.itertuples())
    return ("<table><tr><th>Finca</th><th>Anticipación (días)</th><th>Días</th><th>Lluvia estación media (mm)</th>"
            "<th>Error abs. ensamble (mm)</th><th>Sesgo ensamble (mm)</th><th>Error abs. MET (mm)</th>"
            f"<th>Brier ≥1 mm (0 = perfecto)</th></tr>{f}</table>")


def construir():
    DOCS.mkdir(exist_ok=True)
    pagina = f"""<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Clima Pajonales</title>
<style>body{{font:15px system-ui,sans-serif;margin:16px;max-width:980px}}table{{border-collapse:collapse;margin:8px 0;width:100%}}
td,th{{border:1px solid #ccc;padding:4px 8px;text-align:center}}th{{background:#1f4e78;color:#fff}}.meta{{color:#666}}h1{{font-size:22px}}.cards{{display:flex;flex-wrap:wrap;gap:12px}}.card{{flex:1 1 280px;border:1px solid #ccc;border-radius:8px;padding:8px 12px}}.card h3{{margin:2px 0}}.row{{display:flex;justify-content:space-between;border-top:1px solid #eee;padding:3px 0}}</style>
<h1>Clima Pajonales – lluvia esperada y probabilidad</h1>
<p class=meta>Actualizado: {datetime.now().strftime('%Y-%m-%d %H:%M')} (hora del servidor). Probabilidad = % de miembros del conjunto con lluvia diaria ≥ umbral.</p>
<h2>Estado actual de las estaciones</h2>{seccion_estado()}
<h2>Pronóstico de lluvia por finca</h2>{seccion_lluvia()}
<h2>Lluvia de referencia por zona (pluviómetros manuales, histórico)</h2>{seccion_observada()}
<h2>Pronóstico vs lluvia medida por estaciones automáticas</h2>{seccion_verificacion()}
<h2>Davis – todos los campos de la última lectura</h2><details><summary>Mostrar</summary>{seccion_davis()}</details>
<h2>IDEAM – último dato horario</h2>{seccion_ideam()}
</html>"""
    (DOCS / "detalle.html").write_text(pagina, encoding="utf-8")
    print("[panel] docs/detalle.html generado")
