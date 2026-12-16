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
from .config import DATOS, FINCAS, ZONA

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


def _separar_fechas_invalidas(ancho: pd.DataFrame) -> pd.DataFrame:
    """Una fecha en el futuro (p. ej. año 2626 por un error de digitación) NO se corrige ni se adivina:
    esa fila se deja fuera y queda anotada en data/pluviometros_calidad.csv para que se corrija en el Excel.
    Los días sin fila que quedan entre la fila válida anterior y la siguiente ya no se pueden dar por 'sin lluvia'
    (la fila excluida pudo ser uno de ellos): se marcan como dias_inciertos y salen como SIN DATO, no como 0 mm."""
    limite = pd.Timestamp.now(tz=ZONA).tz_localize(None).normalize() + pd.Timedelta(days=1)
    malas = ancho[ancho["FECHA"] > limite]
    validas = ancho[ancho["FECHA"].notna() & (ancho["FECHA"] <= limite)]
    con_fila = set(validas["FECHA"])
    filas = []
    for i, r in malas.iterrows():
        ant, sig = validas[validas.index < i]["FECHA"].max(), validas[validas.index > i]["FECHA"].min()
        if pd.isna(ant) or pd.isna(sig):
            inc = []
        else:
            inc = [f for f in pd.date_range(ant + pd.Timedelta(days=1), sig - pd.Timedelta(days=1)) if f not in con_fila]
        filas.append({"fila_excel": i + 2, "fecha_en_excel": r["FECHA"].strftime("%Y-%m-%d"),
                      "dias_inciertos": ";".join(f.strftime("%Y-%m-%d") for f in inc),
                      "motivo": "fecha en el futuro: fila excluida hasta que se corrija en el Excel"})
    cal = pd.DataFrame(filas, columns=["fila_excel", "fecha_en_excel", "dias_inciertos", "motivo"])
    DATOS.mkdir(exist_ok=True)
    cal.to_csv(DATOS / "pluviometros_calidad.csv", index=False)
    if len(cal):
        print(f"[pluviometros] AVISO: {len(cal)} fila(s) con fecha futura excluida(s): {cal.fecha_en_excel.tolist()}; "
              f"días inciertos: {sorted(set(';'.join(cal.dias_inciertos.fillna('')).split(';')) - {''})}")
    return validas.copy()


def dias_inciertos() -> set:
    ruta = DATOS / "pluviometros_calidad.csv"
    if not ruta.exists() or ruta.stat().st_size < 5:
        return set()
    c = pd.read_csv(ruta)
    return {pd.Timestamp(x) for x in ";".join(c["dias_inciertos"].fillna("")).split(";") if x}


ILEGIBLES: list = []   # (fecha, pluviómetro, valor) de celdas no numéricas tratadas como SIN_LECTURA


def leer(ruta=ARCHIVO) -> pd.DataFrame:
    """Tabla larga: fecha, pluviometro, finca, estado (LECTURA / SIN_LECTURA / DUDOSA), mm."""
    ILEGIBLES.clear()
    ub = ubicaciones(ruta)
    ancho = pd.read_excel(ruta, sheet_name="Precipitacion", keep_default_na=False, na_values=[])
    ancho["FECHA"] = pd.to_datetime(ancho["FECHA"], errors="coerce")
    ancho = _separar_fechas_invalidas(ancho)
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
                try:
                    estado, mm = "LECTURA", float(v)
                except (TypeError, ValueError):
                    # celda con error de Excel (#REF!, #N/A...) o texto no numérico: lectura dudosa = SIN LECTURA (no 0)
                    estado, mm = "SIN_LECTURA", np.nan
                    ILEGIBLES.append((str(fecha)[:10], nombre, str(v)))
            filas.append((fecha, nombre, ub.loc[nombre, "finca"], estado, mm))
    if ILEGIBLES:
        print(f"[pluviometros] AVISO: {len(ILEGIBLES)} celda(s) no numérica(s) tratadas como sin lectura: {ILEGIBLES[:15]}")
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
    inciertos = dias_inciertos()
    ok = d[d.estado == "LECTURA"]
    res = []
    for finca in FINCAS:
        m = ok[ok.finca == finca].groupby("fecha").mm.agg(["mean", "count"])
        for f in dias:
            if f not in con_fila and f in inciertos:
                res.append((f, finca, np.nan, 0, "SIN_DATO"))   # pudo ser la fila con fecha errónea: no se asume 0
            elif f not in con_fila:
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
