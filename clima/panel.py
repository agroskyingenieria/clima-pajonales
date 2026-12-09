"""Genera docs/index.html (un solo archivo, sin dependencias) con los últimos datos."""
import html
from datetime import datetime
import pandas as pd
from .config import DATOS, DOCS, FINCAS, UMBRALES_MM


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


def construir():
    DOCS.mkdir(exist_ok=True)
    pagina = f"""<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Clima Pajonales</title>
<style>body{{font:15px system-ui,sans-serif;margin:16px;max-width:980px}}table{{border-collapse:collapse;margin:8px 0;width:100%}}
td,th{{border:1px solid #ccc;padding:4px 8px;text-align:center}}th{{background:#1f4e78;color:#fff}}.meta{{color:#666}}h1{{font-size:22px}}</style>
<h1>Clima Pajonales – lluvia esperada y probabilidad</h1>
<p class=meta>Actualizado: {datetime.now().strftime('%Y-%m-%d %H:%M')} (hora del servidor). Probabilidad = % de miembros del conjunto con lluvia diaria ≥ umbral.</p>
<h2>Pronóstico de lluvia por finca</h2>{seccion_lluvia()}
<h2>Estación Davis (El Triunfo) – última lectura</h2>{seccion_davis()}
<h2>IDEAM – último dato horario</h2>{seccion_ideam()}
</html>"""
    (DOCS / "index.html").write_text(pagina, encoding="utf-8")
    print("[panel] docs/index.html generado")
