"""Plantilla de arqueo de lotes (Excel): lo que sabe el panel + columnas para corregir. Se genera en cada corrida.
Incluye TODOS los lotes: los de la tabla del panel y los que solo aparecen en Estado_lotes o en Siembra y recolección."""
from datetime import date
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, Protection
from openpyxl.worksheet.datavalidation import DataValidation
from .config import DATOS


def _estado(r):
    g = r.get("seg")
    if not g:
        return "Sin registro"
    if g["cat"] == "sembrado":
        return "Sembrado"
    if g.get("entregado"):
        return "Entregado"
    return "En proceso" if g.get("labores") else (g.get("estado_prep") or "Tamo")


def _alerta(r, e):
    g = r.get("seg") or {}
    a = []
    dias, rec, sie = g.get("dias"), g.get("rec"), g.get("siembra")
    if e == "Sin registro":
        a.append("Sin registro")
    if e == "Sembrado":
        if dias is not None and dias > 130 and not rec:
            a.append(f"Sembrado de {dias} días sin recolección")
        if rec and sie and rec > sie:
            a.append("Tiene recolección posterior a la siembra")
    if e == "En proceso" and dias is not None and dias > 120:
        a.append(f"En proceso con {dias} días desde la recolección")
    if e == "Tamo" and dias is not None and dias > 100:
        a.append(f"Tamo con {dias} días")
    if dias is not None and dias < 0:
        a.append("Días negativos")
    if (r.get("concesion") or "Sin concesión") == "Sin concesión":
        a.append("Sin concesión")
    if r.get("_extra"):
        a.append("Lote sin medidas/polígono en el panel")
    return "; ".join(a)


def _leer_csv(n):
    f = DATOS / n
    return pd.read_csv(f, dtype={"lote": str}) if f.exists() else pd.DataFrame()


def generar(T, destino):
    from .correcciones import cargar, ocultos, no_arroz
    corr = cargar()
    oculto = ocultos(corr) | no_arroz(corr)
    sie = _leer_csv("Siembras_abiertas.csv")
    cult, fila_sie = {}, {}
    if not sie.empty:
        sie["lote"] = sie["lote"].astype(str).str.strip().str.upper()
        from .correcciones import alias
        sie["lote"] = sie["lote"].map(lambda z: alias(corr).get(z, z))
        sie = sie.sort_values(["lote", "has"], ascending=[True, False])
        for _, x in sie.iterrows():
            fila_sie.setdefault(x["lote"], x)
            c = str(x.get("cultivo", "") if "cultivo" in sie.columns else "")
            if c and c.lower() != "nan":
                cult.setdefault(x["lote"], c)
    for k, v in corr.items():
        if v["cultivo"]:
            cult[k] = v["cultivo"]
    # lotes que no están en la tabla del panel (sin medidas): Estado_lotes y Siembra y recolección
    conocidos = {str(r["lote"]).strip().upper() for r in T}
    extra = {}
    try:
        g = pd.read_excel(DATOS / "Seguimiento_Lotes.xlsx", sheet_name="Datos", dtype={"Lote": str})
        for _, x in g.iterrows():
            l = str(x.get("Lote", "")).strip().upper()
            if l and l != "NAN" and l not in conocidos and l not in oculto:
                a = x.get("Área (ha)")
                extra[l] = {"lote": l, "hacienda": "" if pd.isna(x.get("Finca")) else str(x.get("Finca")),
                            "area_ha": None if pd.isna(a) else float(a), "estado": "" if pd.isna(x.get("Estado preparación")) else str(x.get("Estado preparación")),
                            "rec": "" if pd.isna(x.get("Fecha de recolección")) else str(x.get("Fecha de recolección"))[:10]}
                lab, fechas = [], []
                for col, nom in (("Rastra 1/Llanta 1", "Rastra 1"), ("Rastra 2/Llanta 2", "Rastra 2"), ("Rastra 3", "Rastra 3"), ("Rastra 4", "Rastra 4"),
                                 ("Cincel", "Cincel"), ("LanPlane", "LanPlane"), ("Caballoneo/Láser / Tubo", "Caballoneo/Láser")):
                    v = x.get(col)
                    if col in g.columns and not pd.isna(v):
                        lab.append(nom)
                        fechas.append(str(v)[:10])
                extra[l]["labores"] = ", ".join(lab)
                extra[l]["ult"] = max(fechas) if fechas else ""
    except Exception as e:  # noqa: BLE001
        print(f"[arqueo] sin Seguimiento_Lotes: {e}")
    for l, x in fila_sie.items():
        if l not in conocidos and l not in oculto:
            e = extra.setdefault(l, {"lote": l, "hacienda": "", "area_ha": None, "estado": "", "rec": ""})
            e["area_ha"] = e["area_ha"] if e["area_ha"] else float(x["has"])
            e["estado"] = "Sembrado"
            e["hacienda"] = e["hacienda"] or (corr.get(l) or {}).get("hacienda", "")
            e["siembra"] = str(x["fecha_siembra"])
    rows = []
    for r in T:
        g = r.get("seg") or {}
        e = _estado(r)
        l = str(r["lote"]).strip().upper()
        rows.append([r["lote"], r["hacienda"], r.get("area_ha"), r.get("concesion") or "Sin concesión", e, cult.get(l, ""), g.get("siembra") or "", g.get("rec") or "",
                     ", ".join(g.get("labores") or []), g.get("ult_fecha") or "", _alerta(r, e)])
    for l, x in extra.items():
        e = x["estado"] or "Sin registro"
        rows.append([l, x["hacienda"] or (corr.get(l) or {}).get("hacienda", ""), x["area_ha"], (corr.get(l) or {}).get("concesion", ""), e, cult.get(l, ""), x.get("siembra", ""), x["rec"], x.get("labores", ""), x.get("ult", ""),
                     "; ".join(filter(None, ["Sin registro" if e == "Sin registro" else "", "Lote sin medidas/polígono en el panel"]))])
    rows.sort(key=lambda x: (x[10] == "", x[1], x[0]))
    wb = Workbook()
    ws = wb.active
    ws.title = "Arqueo"
    thin = Side(style="thin", color="C9D1DC")
    bd = Border(left=thin, right=thin, top=thin, bottom=thin)
    gris = PatternFill("solid", fgColor="EEF1F5")
    bl = PatternFill("solid", fgColor="FFFFFF")
    hg = PatternFill("solid", fgColor="1B2430")
    hb = PatternFill("solid", fgColor="1F6FD1")
    al = PatternFill("solid", fgColor="FFE8CC")
    am = PatternFill("solid", fgColor="FFF9DB")
    ws["A1"] = "Arqueo de lotes – Organización Pajonales"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = "Fecha del arqueo:"
    ws["A2"].font = Font(bold=True)
    ws["C2"] = date.today()
    ws["C2"].number_format = "yyyy-mm-dd"
    ws["C2"].fill = am
    ws["E2"] = "Realizado por:"
    ws["E2"].font = Font(bold=True)
    ws["F2"].fill = am
    ws["A3"] = 'Si el lote está bien déjalo en blanco o pon "Sí". Si algo está mal pon "Corregir" y llena SOLO lo que cambia (lo vacío queda como está). Hacienda, área y cultivo se corrigen en las columnas blancas "real". Fechas: AAAA-MM-DD.'
    ws["A3"].font = Font(italic=True, color="555555")
    H = ["Lote", "Hacienda", "Área (ha)", "Concesión actual", "Estado actual", "Cultivo actual", "Siembra actual", "Recolección actual", "Labores actuales", "Última labor", "Por revisar",
         "¿Correcto?", "Hacienda real", "Área real (ha)", "Concesión real", "Estado real", "Cultivo real", "Siembra real", "Recolección real", "Labores realizadas", "Comentario"]
    NG = 11
    hr = 5
    for i, h in enumerate(H, 1):
        c = ws.cell(hr, i, h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = hg if i <= NG else hb
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = bd
    ws.row_dimensions[hr].height = 32
    for k, r in enumerate(rows):
        n = hr + 1 + k
        for i, v in enumerate(r, 1):
            c = ws.cell(n, i, v)
            c.border = bd
            c.fill = gris
            c.protection = Protection(locked=True)
            if i == 3:
                c.number_format = "0.00"
            if i == NG and v:
                c.fill = al
        for i in range(NG + 1, len(H) + 1):
            c = ws.cell(n, i)
            c.border = bd
            c.fill = bl
            c.protection = Protection(locked=False)
            if i == 14:
                c.number_format = "0.00"
            if i in (18, 19):
                c.number_format = "yyyy-mm-dd"
    last = hr + len(rows)
    dv1 = DataValidation(type="list", formula1='"Sí,Corregir"', allow_blank=True)
    dv2 = DataValidation(type="list", formula1='"Sembrado,Tamo,En proceso,Entregado,Sin registro"', allow_blank=True)
    dv3 = DataValidation(type="date", operator="greaterThan", formula1="36526", allow_blank=True, showErrorMessage=True,
                         errorTitle="Fecha", error="Escribe una fecha válida, por ejemplo 2026-12-29")
    cults = sorted({c for c in cult.values() if c})
    dv4 = DataValidation(type="list", formula1='"' + ",".join(cults) + '"', allow_blank=True, showErrorMessage=False) if cults and len(",".join(cults)) < 250 else None
    haciendas = sorted({str(r[1]) for r in rows if r[1]}) or ["Pajonales", "Triunfo"]
    dv5 = DataValidation(type="list", formula1='"' + ",".join(haciendas) + '"', allow_blank=True, showErrorMessage=False)
    dv6 = DataValidation(type="decimal", operator="greaterThan", formula1="0", allow_blank=True, showErrorMessage=True,
                         errorTitle="Área", error="Escribe el área en hectáreas, por ejemplo 12.5")
    for dv in (dv1, dv2, dv3, dv5, dv6) + ((dv4,) if dv4 else ()):
        ws.add_data_validation(dv)
    concs = sorted({str(r[3]) for r in rows if r[3]})
    dv7 = DataValidation(type="list", formula1='"' + ",".join(concs) + '"', allow_blank=True, showErrorMessage=False) if concs and len(",".join(concs)) < 250 else None
    if dv7:
        ws.add_data_validation(dv7)
        dv7.add(f"O{hr+1}:O{last}")
    dv1.add(f"L{hr+1}:L{last}")
    dv5.add(f"M{hr+1}:M{last}")
    dv6.add(f"N{hr+1}:N{last}")
    dv2.add(f"P{hr+1}:P{last}")
    if dv4:
        dv4.add(f"Q{hr+1}:Q{last}")
    dv3.add(f"R{hr+1}:S{last}")
    for col, w in zip("ABCDEFGHIJKLMNOPQRSTU", [9, 11, 9, 24, 14, 14, 13, 15, 34, 13, 42, 12, 13, 12, 24, 14, 14, 13, 15, 30, 30]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = ws.cell(hr + 1, 2)
    ws.auto_filter.ref = f"A{hr}:U{last}"
    ws.protection.sheet = True
    ws.protection.autoFilter = False
    ws.protection.sort = False
    ws.protection.formatColumns = False
    ws.protection.formatCells = False
    ws.cell(2, 3).protection = Protection(locked=False)
    ws.cell(2, 6).protection = Protection(locked=False)
    wb.save(destino)
    print(f"[arqueo] {destino}: {len(rows)} lotes ({len(extra)} fuera de la tabla), {sum(1 for r in rows if r[10])} con alerta, cultivos: {cults}")
