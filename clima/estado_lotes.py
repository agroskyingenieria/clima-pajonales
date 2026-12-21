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
from .config import DATOS

NUEVAS = ["Nivelación láser", "Pase de tubo", "Pase llanta 3"]
ENTREGA = ["Caballoneada", "Nivelación láser", "Pase de tubo", "Pase llanta 3"]
PROCESO = ["Rastra 1", "Rastra 2", "Landplane"]
RANGO = {"Tamo": 0, "En proceso": 1, "Entregado": 2}


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\s*-\s*(diurno|nocturno|festivo.*)$", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def columna_de(sub) -> str | None:
    s = _norm(sub)
    if s.startswith("rastra 1"):
        return "Rastra 1"
    if s.startswith("rastra 2"):
        return "Rastra 2"
    if s.startswith("nivelacion landplane"):
        return "Landplane"
    if s.startswith("caballoneo"):
        return "Caballoneada"
    if s.startswith("nivelacion laser"):
        return "Nivelación láser"
    if "tubo" in s and s.startswith("pase"):
        return "Pase de tubo"
    if re.match(r"pase.*llanta\s*3", s):
        return "Pase llanta 3"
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


def aplicar(estado_bytes: bytes, labores: dict, hoy: datetime | None = None):
    """Devuelve (bytes_nuevos | None si no hay cambios, resumen). No modifica nada fuera de la hoja Datos."""
    wb = openpyxl.load_workbook(io.BytesIO(estado_bytes))
    ws = wb["Datos"]
    hdr = next(r for r in range(1, 6) if {"lote", "finca"} <= {str(ws.cell(r, c).value or "").strip().lower() for c in range(1, ws.max_column + 1)})
    cab = {str(ws.cell(hdr, c).value or "").strip().lower(): c for c in range(1, ws.max_column + 1) if ws.cell(hdr, c).value}
    ult = max(cab.values())
    modelo = cab["caballoneada"]
    for n in NUEVAS:
        if n.lower() not in cab:
            ult += 1
            cab[n.lower()] = ult
            c = ws.cell(hdr, ult, n)
            o = ws.cell(hdr, modelo)
            c.font, c.fill, c.border, c.alignment, c.number_format = copy(o.font), copy(o.fill), copy(o.border), copy(o.alignment), o.number_format
            ws.column_dimensions[openpyxl.utils.get_column_letter(ult)].width = 14
    if ws.auto_filter.ref:
        ws.auto_filter.ref = f"A{hdr}:{openpyxl.utils.get_column_letter(max(cab.values()))}{hdr}"
    C = lambda nombre: cab[nombre.lower()]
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
                        ws.cell(r, cfsie, f).number_format = ws.cell(r, modelo).number_format
                        cambios += 1
                    if str(ws.cell(r, csie).value or "").strip().lower()[:5] != "sembr":
                        ws.cell(r, csie, "Sembrado")
                        cambios += 1
                    continue
                cel = ws.cell(r, C(col))
                act = fecha(cel.value)
                if act is None or f > act:
                    cel.value = f
                    cel.number_format = ws.cell(r, modelo).number_format
                    cambios += 1
            tiene = lambda cols: any(fecha(ws.cell(r, C(c)).value) for c in cols)
            nuevo = "Entregado" if tiene(ENTREGA) else ("En proceso" if tiene(PROCESO) else "")
            actual = str(ws.cell(r, cprep).value or "").strip()
            if RANGO.get(nuevo, -1) > RANGO.get(actual, -1):
                ws.cell(r, cprep, nuevo)
                cambios += 1
    if not cambios:
        return None, {"cambios": 0, "nuevos": []}
    for r in range(1, hdr):
        for c in range(1, ws.max_column):
            if str(ws.cell(r, c).value or "").strip().lower().startswith("fecha actualiz"):
                ws.cell(r, c + 1, hoy or datetime.now()).number_format = "yyyy-mm-dd"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), {"cambios": cambios, "nuevos": nuevos}
