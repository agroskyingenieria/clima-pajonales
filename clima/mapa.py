"""Datos del mapa de pluviómetros para el dashboard: coordenadas (hoja Ubicaciones) + lecturas por fecha.
Reglas: blanco = 0 mm; '-' = sin lectura; día sin fila = 0 mm; dudosa = sin lectura (ver pluviometros.py)."""
import pandas as pd
from . import pluviometros
from .config import DATOS, FINCAS

CODIGO = {"LECTURA": "L", "SIN_LECTURA": "S", "DUDOSA": "D"}


def construir() -> dict | None:
    ruta = DATOS / "pluviometros_diario.csv"
    if not ruta.exists():
        return None
    d = pd.read_csv(ruta, parse_dates=["fecha"])
    if d.empty:
        return None
    ub = pluviometros.ubicaciones()
    ultimo = d.fecha.max()
    desde = (ultimo - pd.DateOffset(months=13)).replace(day=1)   # meses completos: los acumulados mensuales son exactos
    puntos = []
    for nombre, u in ub.iterrows():
        if nombre in pluviometros.EXCLUIR:
            continue
        g = d[(d.pluviometro == nombre) & (d.fecha >= desde)].sort_values("fecha")
        serie = [[f.strftime("%Y-%m-%d"), None if pd.isna(mm) else round(float(mm), 1), CODIGO.get(est, "S")]
                 for f, mm, est in zip(g.fecha, g.mm, g.estado)]
        puntos.append({"nombre": nombre, "finca": u["finca"], "lat": round(float(u["Latitud"]), 6),
                       "lon": round(float(u["Longitud"]), 6),
                       "elev": None if pd.isna(u.get("Elevación")) else round(float(u["Elevación"])),
                       "dist_km": round(float(u["dist_finca_km"]), 1), "serie": serie})
    cal = DATOS / "pluviometros_calidad.csv"
    avisos = pd.read_csv(cal).to_dict("records") if cal.exists() and cal.stat().st_size > 5 else []
    inc = sorted(f.strftime("%Y-%m-%d") for f in pluviometros.dias_inciertos())
    return {"ultimo_dia": ultimo.strftime("%Y-%m-%d"), "desde": desde.strftime("%Y-%m-%d"),
            "fincas": {k: list(v) for k, v in FINCAS.items()}, "puntos": puntos, "avisos": avisos, "inciertos": inc}
