"""Pluviómetros manuales (Precipitaciones.xlsx) -> tablas limpias.

Reglas (confirmadas por Santiago):
  * celda en blanco  = no llovió (0 mm)
  * '-'              = sin lectura (NO es 0)
  * día sin fila     = no llovió en ningún pluviómetro (0 mm)
  * lectura dudosa   = sin lectura: un 0 mm en un pluviómetro cuando >= MIN_VECINOS pluviómetros
                       cercanos (<= RADIO_KM) registraron >= UMBRAL_VECINOS_MM ese día.
                       Esos tres valores son decisión de este código (no del usuario): ajústelos abajo.
  * Se excluyen pluviómetros sin coordenadas o marcados 'No tener en cuenta' en la hoja Ubicaciones,
    y los que están fuera de las haciendas (EXCLUIR).
"""
import math
import numpy as np
import pandas as pd
from .config import DATOS, FINCAS

ARCHIVO = DATOS / "Precipitaciones.xlsx"
EXCLUIR = {"DESMOTOLIMA"}                      # tiene registros pero queda fuera de ambas haciendas
ALIAS = {"CANELO": "CANELO TRIUNFO", "617A TRIUNFO": "617 TRIUNFO"}  # columna del Excel -> 'Nombre nuevo'
RADIO_KM, MIN_VECINOS, UMBRAL_VECINOS_MM = 5.0, 2, 10.0


def _km(a, b):
    R, r = 6371.0, math.pi / 180
    dlat, dlon = (b[0] - a[0]) * r, (b[1] - a[1]) * r
    h = math.sin(dlat / 2) ** 2 + math.cos(a[0] * r) * math.cos(b[0] * r) * math.sin(dlon / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def ubicaciones(ruta=ARCHIVO) -> pd.DataFrame:
    u = pd.read_excel(ruta, sheet_name="Ubicaciones")
    u.columns = [c.strip() for c in u.columns]
    u = u[(u["Estado"] == "Ok") & u["Latitud"].notna()].copy()
    u["finca"] = u.apply(lambda r: min(FINCAS, key=lambda f: _km((r.Latitud, r.Longitud), FINCAS[f])), axis=1)
    u["dist_finca_km"] = u.apply(lambda r: _km((r.Latitud, r.Longitud), FINCAS[r.finca]), axis=1)
    return u.set_index("Nombre nuevo")


def leer(ruta=ARCHIVO) -> pd.DataFrame:
    """Tabla larga: fecha, pluviometro, finca, estado (LECTURA / SIN_LECTURA / DUDOSA), mm."""
    ub = ubicaciones(ruta)
    ancho = pd.read_excel(ruta, sheet_name="Precipitacion")
    ancho["FECHA"] = pd.to_datetime(ancho["FECHA"])
    cols = [c for c in ancho.columns[4:] if c not in EXCLUIR and ALIAS.get(c, c) in ub.index]
    filas = []
    for c in cols:
        nombre = ALIAS.get(c, c)
        s = ancho[c]
        for fecha, v in zip(ancho["FECHA"], s):
            if isinstance(v, str):
                v = v.strip()
                if v == "":
                    v = np.nan
            if v == "-":
                estado, mm = "SIN_LECTURA", np.nan
            elif v is None or (isinstance(v, float) and np.isnan(v)):
                estado, mm = "LECTURA", 0.0          # blanco = no llovió
            else:
                estado, mm = "LECTURA", float(v)
            filas.append((fecha, nombre, ub.loc[nombre, "finca"], estado, mm))
    d = pd.DataFrame(filas, columns=["fecha", "pluviometro", "finca", "estado", "mm"])
    return marcar_dudosas(d, ub)


def marcar_dudosas(d: pd.DataFrame, ub: pd.DataFrame) -> pd.DataFrame:
    coord = {n: (r.Latitud, r.Longitud) for n, r in ub.iterrows()}
    d = d.copy()
    d["dudosa_por"] = ""
    for fecha, g in d[d.estado == "LECTURA"].groupby("fecha"):
        for i, r in g[g.mm == 0].iterrows():
            vec = g[(g.pluviometro != r.pluviometro) & (g.mm >= UMBRAL_VECINOS_MM)]
            cerca = [v for v in vec.pluviometro if _km(coord[r.pluviometro], coord[v]) <= RADIO_KM]
            if len(cerca) >= MIN_VECINOS:
                d.loc[i, "estado"], d.loc[i, "mm"] = "DUDOSA", np.nan
                d.loc[i, "dudosa_por"] = ";".join(cerca[:4])
    return d


def lluvia_finca_diaria(d: pd.DataFrame) -> pd.DataFrame:
    """Promedio diario por finca de las lecturas válidas. Día sin fila = 0 mm; fila con todo
    sin lectura/dudoso = sin dato (vacío, NO 0)."""
    dias = pd.date_range(d.fecha.min(), d.fecha.max(), freq="D")
    con_fila = set(d.fecha)
    ok = d[d.estado == "LECTURA"]
    res = []
    for finca in FINCAS:
        m = ok[ok.finca == finca].groupby("fecha").mm.agg(["mean", "count"])
        for f in dias:
            if f not in con_fila:
                res.append((f, finca, 0.0, 0, "SIN_FILA=0"))
            elif f in m.index:
                res.append((f, finca, round(m.loc[f, "mean"], 1), int(m.loc[f, "count"]), "OK"))
            else:
                res.append((f, finca, np.nan, 0, "SIN_DATO"))
    return pd.DataFrame(res, columns=["fecha", "finca", "mm_promedio", "n_pluviometros", "origen"])


def correr():
    d = leer()
    DATOS.mkdir(exist_ok=True)
    d.to_csv(DATOS / "pluviometros_diario.csv", index=False, date_format="%Y-%m-%d")
    f = lluvia_finca_diaria(d)
    f.to_csv(DATOS / "lluvia_finca_diaria.csv", index=False, date_format="%Y-%m-%d")
    print(f"[pluviometros] {len(d)} lecturas; estados: {d.estado.value_counts().to_dict()}; "
          f"{d.fecha.min():%Y-%m-%d} a {d.fecha.max():%Y-%m-%d}")
