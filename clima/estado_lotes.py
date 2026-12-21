"""Alimenta Estado_lotes.xlsx (OneDrive) con las labores del Reporte_Diario_Maq.xlsx (hoja Formato_Diario).

Reglas acordadas con el usuario:
  * El lote sale de la columna «AUX Lote» del reporte (se lee de «Observaciones»); si una fila trae varios lotes,
    la misma fecha se marca en todos. Las labores sin lote no se asignan a ninguno (se cuentan en el log).
  * Solo cuentan filas con ESTADO = TERMINADA.
  * Para cada lote y labor se guarda la ÚLTIMA fecha (nunca se retrocede una fecha que ya estaba en el archivo).
  * Labores -> columnas: Rastra 1er pase -> «Rastra 1»; Rastra 2do pase -> «Rastra 2»; Nivelación Landplane -> «Landplane»;
    Caballoneo -> «Caballoneada»; Nivelación láser -> «Nivelación láser»; pase de tubo -> «Pase de tubo»;
    pase de llanta 3 -> «Pase llanta 3»; Siembra arroz -> «Estado siembra» = Sembrado y «Fecha siembra».
  * Estado preparación: Entregado si tiene caballoneo, nivelación láser, pase de tubo o pase de llanta 3;
    En proceso si ya tiene alguna otra labor de preparación (rastra 1 o 2, landplane); Tamo si no tiene ninguna.
    Nunca se baja de estado (Tamo < En proceso < Entregado) lo que ya estuviera escrito.
  * Un lote del reporte que no está en Estado_lotes se agrega como fila nueva (finca y área de data/Medidas_lotes.xlsx).
  * No se tocan: Mes siembra, fechas de recolección, días, observaciones.
Los datos de personal del reporte (nombres, cédulas, incapacidades) NO se leen ni se guardan: solo fecha, subactividad, estado y lote."""
import io
import re
import unicodedata
from datetime import datetime
from copy import copy

import pandas as pd
import openpyxl
from openpyxl.styles.cell_style import StyleArray
from .config import DATOS

C_R1, C_R2, C_R3, C_LAN, C_CAB = "Rastra 1/Llanta 1", "Rastra 2/Llanta 2", "Rastra 3", "LanPlane", "Caballoneo/Láser"
ENTREGA = [C_CAB]
PROCESO = [C_R1, C_R2, C_R3, C_LAN]
RANGO = {"Tamo": 0, "En proceso": 1, "Entregado": 2}


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\s*-\s*(diurno|nocturno|festivo.*)$", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def columna_de(sub) -> str | None:
    s = _norm(sub)
    m = re.match(r"pase.*llanta\s*(\d)", s)
    if m:
        return {"1": C_R1, "2": C_R2}.get(m.group(1), C_CAB)
    if s.startswith("rastra 1"):
        return C_R1
    if s.startswith("rastra 2"):
        return C_R2
    if s.startswith("rastra 3"):
        return C_R3
    if s.startswith("nivelacion landplane"):
        return C_LAN
    if s.startswith("caballoneo") or s.startswith("nivelacion laser") or (s.startswith("pase") and "tubo" in s):
        return C_CAB
    if s.startswith("siembra arroz"):
        return "SIEMBRA"
    return None


def _lotes_de(fila) -> list[str]:
    txt = fila.get("AUX Lote")
    if not isinstance(txt, str) or not txt.strip():
        o = fila.get("OBSERVACIONES")
        m = re.search(r"lotes?\s+((?:\d{3}[A-Za-z]?[\s,y/-]*)+)", str(o or ""), re.I)
        txt = m.group(1) if m else ""
    return sorted({t.upper() for t in re.findall(r"\d{3}[A-Za-z]?", txt)})


def labores_por_lote(reporte_bytes: bytes):
    """-> ({lote: {columna: ultima_fecha}}, n_labores_con_lote, n_labores_sin_lote)"""
    cols = ["FECHA", "ACTIVIDAD", "SUBACTIVIDAD", "ESTADO", "OBSERVACIONES", "AUX Lote"]
    d = pd.read_excel(io.BytesIO(reporte_bytes), sheet_name="Formato_Diario", usecols=lambda c: c in cols, dtype={"AUX Lote": str, "OBSERVACIONES": str})
    d["FECHA"] = pd.to_datetime(d["FECHA"], errors="coerce")
    d = d[d["FECHA"].notna() & d["ESTADO"].astype(str).str.upper().str.startswith("TERMINADA")]
    res, con, sin = {}, 0, 0
    for _, f in d.iterrows():
        col = columna_de(f["SUBACTIVIDAD"])
        if not col:
            continue
        lotes = _lotes_de(f)
        if not lotes:
            sin += 1
            continue
        con += 1
        for l in lotes:
            a = res.setdefault(l, {})
            if col not in a or f["FECHA"] > a[col]:
                a[col] = f["FECHA"].to_pydatetime()
    return res, con, sin


def _medidas() -> dict:
    f = DATOS / "Medidas_lotes.xlsx"
    if not f.exists():
        return {}
    m = pd.read_excel(f, dtype={"LOTE": str})
    return {str(r["LOTE"]).strip().upper(): (r.get("HACIENDA"), r.get("AREA")) for _, r in m.iterrows()}


NUEVO_ORDEN = ["Mes siembra", "Finca", "Lote", "Área (ha)", "Fecha de recolección", "Dias depues de recolectado", "Estado preparación",
               C_R1, C_R2, C_R3, C_LAN, C_CAB, "Observaciones", "Estado siembra", "Fecha siembra"]


def _migrar(ws, hdr, cab):
    """Deja la hoja Datos en el orden acordado; fusiona Caballoneada, Nivelación láser, Pase de tubo y Pase llanta 3 en «Caballoneo/Láser»."""
    def col(*pref):
        for k, v in cab.items():
            if any(k.startswith(p) for p in pref):
                return v
        return None
    org = {"mes siembra": col("mes siembra"), "finca": col("finca"), "lote": col("lote"), "área (ha)": col("área", "area"),
           "fecha de recolección": col("fecha de recol"), "dias depues de recolectado": col("dias"), "estado preparación": col("estado prep"),
           C_R1.lower(): col("rastra 1"), C_R2.lower(): col("rastra 2"), C_LAN.lower(): col("landplane", "lanplane"),
           "observaciones": col("observ"), "estado siembra": col("estado siembra"), "fecha siembra": col("fecha siembra")}
    cab_cols = [c for c in (col("caballoneada", "caballoneo"), col("nivelación láser", "nivelacion l"), col("pase de tubo"), col("pase llanta 3")) if c]
    ancho = {c: ws.column_dimensions[openpyxl.utils.get_column_letter(c)].width for c in range(1, ws.max_column + 1)}
    n0 = ws.max_column
    instant = []
    for r in range(hdr, ws.max_row + 1):
        fila = {}
        for c in range(1, n0 + 1):
            x = ws.cell(r, c)
            fila[c] = (x.value, copy(x._style))
        instant.append((r, fila))
    for r, fila in instant:
        for j, nombre in enumerate(NUEVO_ORDEN, start=1):
            x = ws.cell(r, j)
            key = nombre.lower()
            if nombre == C_CAB:
                vals = [fila[c][0] for c in cab_cols if fila[c][0] is not None]
                fechas = [v for v in vals if isinstance(v, datetime)]
                v = max(fechas) if fechas else (vals[0] if vals else None)
                st = fila[cab_cols[0]][1] if cab_cols else fila[org[C_LAN.lower()]][1]
            elif nombre == C_R3:
                v, st = None, fila[org[C_R2.lower()]][1]
            else:
                o = org.get(key)
                v, st = fila[o] if o else (None, fila[1][1])
            x.value = v
            x._style = copy(st)
            if r == hdr:
                x.value = nombre
    for r in range(hdr, ws.max_row + 1):
        for j in range(len(NUEVO_ORDEN) + 1, n0 + 1):
            ws.cell(r, j).value = None
            ws.cell(r, j)._style = StyleArray()
    for j, nombre in enumerate(NUEVO_ORDEN, start=1):
        o = org.get(nombre.lower())
        ws.column_dimensions[openpyxl.utils.get_column_letter(j)].width = (ancho.get(o) if o else None) or (16 if nombre in (C_R3, C_CAB, C_R1, C_R2) else 12)
    for j in range(len(NUEVO_ORDEN) + 1, n0 + 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(j)].width = 8.43
    if ws.auto_filter.ref:
        ws.auto_filter.ref = f"A{hdr}:{openpyxl.utils.get_column_letter(len(NUEVO_ORDEN))}{ws.max_row}"
    cab.clear()


def _resumen(wb):
    """Ajusta las fórmulas de la hoja Resumen a las columnas nuevas (Landplane J->K, Caballoneada K->L) y suma Rastra 3 en «sin ninguna labor»."""
    if "Resumen" not in wb.sheetnames:
        return
    rs = wb["Resumen"]
    cam = {"J": "K", "K": "L"}
    for row in rs.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("=") and "Datos!" in c.value:
                c.value = re.sub(r"(?<![A-Za-z])\$([JK])\$(?=\d)", lambda m: f"${cam[m.group(1)]}$", c.value)
    for r in range(1, 12):
        a = str(rs.cell(r, 1).value or "")
        if a == "Rastra 1":
            rs.cell(r, 1, C_R1)
        elif a == "Rastra 2":
            rs.cell(r, 1, C_R2)
        elif a == "Landplane":
            rs.cell(r, 1, C_LAN)
        elif a == "Caballoneada":
            rs.cell(r, 1, C_CAB)
        elif a.startswith("Lotes sin ninguna"):
            for c in (2, 3):
                v = rs.cell(r, c).value
                if isinstance(v, str) and 'Datos!$L$' in v and 'Datos!$J$' not in v:
                    m = re.search(r'\(Datos!\$L\$(\d+):\$L\$(\d+)<>""\)', v)
                    if m:
                        rs.cell(r, c, v.replace(m.group(0), m.group(0) + f'+(Datos!$J${m.group(1)}:$J${m.group(2)}<>"")'))


def aplicar(estado_bytes: bytes, labores: dict, hoy: datetime | None = None):
    """Devuelve (bytes_nuevos | None si no hay cambios, resumen). No modifica nada fuera de la hoja Datos."""
    wb = openpyxl.load_workbook(io.BytesIO(estado_bytes))
    ws = wb["Datos"]
    hdr = next(r for r in range(1, 6) if {"lote", "finca"} <= {str(ws.cell(r, c).value or "").strip().lower() for c in range(1, ws.max_column + 1)})
    cab = {str(ws.cell(hdr, c).value or "").strip().lower(): c for c in range(1, ws.max_column + 1) if ws.cell(hdr, c).value}
    if not any(k.startswith("rastra 1/") for k in cab):
        _migrar(ws, hdr, cab)
        cab = {str(ws.cell(hdr, c).value or "").strip().lower(): c for c in range(1, ws.max_column + 1) if ws.cell(hdr, c).value}
        _resumen(wb)
        migrado = True
    else:
        migrado = False
    pref = {C_R1: ("rastra 1",), C_R2: ("rastra 2",), C_R3: ("rastra 3",), C_LAN: ("lanplane", "landplane"), C_CAB: ("caballoneo",)}

    def C(nombre):  # tolera que el usuario renombre encabezados (p. ej. «Caballoneo/Láser / Tubo»)
        for p_ in pref.get(nombre, (nombre.lower(),)):
            for k, v in cab.items():
                if k.startswith(p_):
                    return v
        raise KeyError(nombre)

    cprep = next(v for k, v in cab.items() if k.startswith("estado prep"))
    csie = next(v for k, v in cab.items() if k.startswith("estado siembra"))
    cfsie = next(v for k, v in cab.items() if k.startswith("fecha siembra"))
    filas = {}
    ultima = hdr
    for r in range(hdr + 1, ws.max_row + 1):
        v = ws.cell(r, C("lote")).value
        if v is not None and str(v).strip():
            filas.setdefault(str(v).strip().upper(), []).append(r)
            ultima = r
    medidas = _medidas()
    cambios, nuevos = 0, []

    def fecha(c):
        return c if isinstance(c, datetime) else None

    for lote, lab in sorted(labores.items()):
        if lote not in filas:
            ultima += 1
            r = ultima
            for c in range(1, max(cab.values()) + 1):
                o, n = ws.cell(r - 1, c), ws.cell(r, c)
                n.font, n.fill, n.border, n.alignment, n.number_format = copy(o.font), copy(o.fill), copy(o.border), copy(o.alignment), o.number_format
            ws.cell(r, C("lote"), lote)
            fin, area = medidas.get(lote, (None, None))
            if fin and str(fin) != "nan":
                ws.cell(r, C("finca"), "El Triunfo" if "TRIUNFO" in str(fin).upper() else "Pajonales" if "PAJONALES" in str(fin).upper() else str(fin))
            if area is not None and str(area) != "nan":
                ws.cell(r, C("área (ha)"), float(area))
            filas[lote] = [r]
            nuevos.append(lote)
            cambios += 1
        for r in filas[lote]:
            for col, f in lab.items():
                if col == "SIEMBRA":
                    act = fecha(ws.cell(r, cfsie).value)
                    if act is None or f > act:
                        ws.cell(r, cfsie, f).number_format = "d-mmm"
                        cambios += 1
                    if str(ws.cell(r, csie).value or "").strip().lower()[:5] != "sembr":
                        ws.cell(r, csie, "Sembrado")
                        cambios += 1
                    continue
                cel = ws.cell(r, C(col))
                act = fecha(cel.value)
                if act is None or f > act:
                    cel.value = f
                    cel.number_format = "d-mmm"
                    cambios += 1
            tiene = lambda cols: any(fecha(ws.cell(r, C(c)).value) for c in cols)
            nuevo = "Entregado" if tiene(ENTREGA) else ("En proceso" if tiene(PROCESO) else "")
            actual = str(ws.cell(r, cprep).value or "").strip()
            if RANGO.get(nuevo, -1) > RANGO.get(actual, -1):
                ws.cell(r, cprep, nuevo)
                cambios += 1
    if not cambios and not migrado:
        return None, {"cambios": 0, "nuevos": [], "migrado": False}
    for r in range(1, hdr):
        for c in range(1, ws.max_column):
            if str(ws.cell(r, c).value or "").strip().lower().startswith("fecha actualiz"):
                ws.cell(r, c + 1, hoy or datetime.now()).number_format = "yyyy-mm-dd"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), {"cambios": cambios, "nuevos": nuevos, "migrado": migrado}
