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
C_R4, C_CIN = "Rastra 4", "Cincel"
ENTREGA = [C_CAB]
PROCESO = [C_R1, C_R2, C_R3, C_R4, C_CIN, C_LAN]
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
    if s.startswith("rastra 4"):
        return C_R4
    if s.startswith("cincel"):
        return C_CIN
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
    """-> ({lote: {columna: [fechas...]}}, n_labores_con_lote, n_labores_sin_lote). La siembra del reporte NO se usa (sale del Consolidado)."""
    cols = ["FECHA", "ACTIVIDAD", "SUBACTIVIDAD", "ESTADO", "OBSERVACIONES", "AUX Lote"]
    d = pd.read_excel(io.BytesIO(reporte_bytes), sheet_name="Formato_Diario", usecols=lambda c: c in cols, dtype={"AUX Lote": str, "OBSERVACIONES": str})
    d["FECHA"] = pd.to_datetime(d["FECHA"], errors="coerce")
    d = d[d["FECHA"].notna() & d["ESTADO"].astype(str).str.upper().str.startswith("TERMINADA")]
    res, con, sin = {}, 0, 0
    for _, f in d.iterrows():
        col = columna_de(f["SUBACTIVIDAD"])
        if not col or col == "SIEMBRA":
            continue
        lotes = _lotes_de(f)
        if not lotes:
            sin += 1
            continue
        con += 1
        for l in lotes:
            res.setdefault(l, {}).setdefault(col, []).append(f["FECHA"].to_pydatetime())
    return res, con, sin


def _lote_norm(v) -> str:
    s = str(v).strip().upper()
    return s[:-2] if s.endswith(".0") else s


def cosechas_y_siembras(sr_bytes: bytes, hoy: datetime | None = None, hueco_dias: int = 60):
    """Lee «Siembra y recolección.xlsx». -> ({lote: [(primer_tiquete, ultimo_tiquete), ...]}, {lote: [fechas de siembra]}).
    Cosecha = tiquetes de la hoja «Recolección»; tiquetes separados por más de `hueco_dias` días son cosechas distintas.
    Siembra = «FECHA DE SIEMBRA» de la hoja «Consolidado» (solo CULTIVO = ARROZ, sin repetidos).
    El lote se cruza por el código EXACTO (mayúsculas), nunca por prefijo."""
    hoy = hoy or datetime.now()
    r = pd.read_excel(io.BytesIO(sr_bytes), sheet_name="Recolección", header=1, usecols="B,I", nrows=80000)
    r.columns = ["FECHA", "LOTE"]
    r["FECHA"] = pd.to_datetime(r["FECHA"], errors="coerce")
    r = r[r["FECHA"].notna() & r["LOTE"].notna() & (r["FECHA"] >= "2015-01-01") & (r["FECHA"] <= hoy)]
    r["L"] = r["LOTE"].map(_lote_norm)
    cos = {}
    for l, g in r.groupby("L"):
        fs = sorted(set(g["FECHA"].dt.to_pydatetime()))
        grupos = [[fs[0], fs[0]]]
        for f in fs[1:]:
            if (f - grupos[-1][1]).days > hueco_dias:
                grupos.append([f, f])
            else:
                grupos[-1][1] = f
        cos[l] = [(a, b) for a, b in grupos]
    c = pd.read_excel(io.BytesIO(sr_bytes), sheet_name="Consolidado", usecols=["LOTE", "CULTIVO", "FECHA DE SIEMBRA"], nrows=80000)
    c = c[c["LOTE"].notna()]
    c["FECHA DE SIEMBRA"] = pd.to_datetime(c["FECHA DE SIEMBRA"], errors="coerce")
    c = c[c["FECHA DE SIEMBRA"].notna() & (c["FECHA DE SIEMBRA"] <= hoy) & c["CULTIVO"].astype(str).str.strip().str.upper().eq("ARROZ")]
    sie = {}
    for l, g in c.groupby(c["LOTE"].map(_lote_norm)):
        sie[l] = sorted(set(g["FECHA DE SIEMBRA"].dt.to_pydatetime()))
    return cos, sie


def concesiones(sr_bytes: bytes) -> dict:
    """{lote: concesión} desde la columna oculta «CONCESIÓN» de la hoja «Consolidado» de «Siembra y recolección.xlsx».
    Cada lote tiene una fila por ciclo; la concesión del lote es la que más se repite en sus filas (ignora celdas vacías y
    valores que no son texto, como fechas escritas por error). En empate gana la fila más reciente. Cruce por código EXACTO."""
    from collections import Counter
    c = pd.read_excel(io.BytesIO(sr_bytes), sheet_name="Consolidado", usecols=["LOTE", "CONCESIÓN"], nrows=80000)
    c = c[c["LOTE"].notna() & c["CONCESIÓN"].map(lambda v: isinstance(v, str) and bool(v.strip()))]
    por = {}
    for l, v in zip(c["LOTE"].map(_lote_norm), c["CONCESIÓN"].str.strip().str.upper()):
        por.setdefault(l, []).append(v)
    return {l: max(Counter(vs).items(), key=lambda kv: (kv[1], max(i for i, x in enumerate(vs) if x == kv[0])))[0] for l, vs in por.items()}


def siembras_abiertas(sr_bytes: bytes) -> "pd.DataFrame":
    """Siembras con ciclo abierto desde la hoja «Consolidado» de «Siembra y recolección.xlsx» (mismas filas del reporte
    «Estado del lote»: SEMBRADO o con edad 0-30 … 90-120, con hectáreas > 0). Columnas: lote, has, fecha_siembra (FECHA DE SIEMBRA tal cual).
    La edad se calcula en el panel como hoy − (fecha de siembra + 8 días). No incluye datos de personal."""
    c = pd.read_excel(io.BytesIO(sr_bytes), sheet_name="Consolidado", nrows=80000,
                      usecols=["LOTE", "CULTIVO", "FECHA DE SIEMBRA", "FECHA DE COSECHA REAL", "ESTADO", "ESTADO DEL LOTE", "HAS DEL ESTADO"])
    c = c[c["LOTE"].notna()].copy()
    est = c["ESTADO DEL LOTE"].astype(str).str.strip().str.upper().str.replace(" ", "", regex=False)
    # OJO: la columna ESTADO del Excel cambió de significado (hoy dice TERMINADO en lotes sembrados), por eso ya no se usa.
    ok = est.isin({"SEMBRADO", "0-30", "30-60", "60-90", "90-120"}) & (pd.to_numeric(c["HAS DEL ESTADO"], errors="coerce").fillna(0) > 0)
    c = c[ok]
    c["fecha_siembra"] = pd.to_datetime(c["FECHA DE SIEMBRA"], errors="coerce")
    c = c[c["fecha_siembra"].notna()]
    # fecha de recolección posterior a la siembra: «FECHA DE COSECHA REAL» del Consolidado o tiquetes de la hoja «Recolección»
    tiq = {}
    try:
        t = pd.read_excel(io.BytesIO(sr_bytes), sheet_name="Recolección", header=1, nrows=40000, usecols=["FECHA", "LOTE"])
        t["F"] = pd.to_datetime(t["FECHA"], errors="coerce")
        for l, f in zip(t["LOTE"][t["F"].notna()].map(_lote_norm), t["F"][t["F"].notna()]):
            tiq.setdefault(l, []).append(f)
    except Exception:  # noqa: BLE001
        pass
    cr = pd.to_datetime(c["FECHA DE COSECHA REAL"], errors="coerce")
    fc = []
    for l, fs, r in zip(c["LOTE"].map(_lote_norm), c["fecha_siembra"], cr):
        cand = [d for d in tiq.get(l, []) if d >= fs] + ([r] if pd.notna(r) and r >= fs else [])
        fc.append(max(cand).strftime("%Y-%m-%d") if cand else "")
    out = pd.DataFrame({"lote": c["LOTE"].map(_lote_norm), "has": pd.to_numeric(c["HAS DEL ESTADO"], errors="coerce"),
                        "fecha_siembra": c["fecha_siembra"].dt.strftime("%Y-%m-%d"), "fecha_cosecha": fc,
                        "cultivo": c["CULTIVO"].fillna("").astype(str).str.strip().str.upper().replace("NAN", "")})
    return out.sort_values(["lote", "fecha_siembra"]).reset_index(drop=True)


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


def _insertar_rastra4_cincel(wb, ws, hdr, cab):
    """Inserta las columnas «Rastra 4» y «Cincel» justo después de «Rastra 3», corriendo lo que esté a su derecha
    (anchos, filtro y fórmulas de Resumen)."""
    L = openpyxl.utils.get_column_letter
    i3 = next(v for k, v in cab.items() if k.startswith("rastra 3"))
    pos = i3 + 1
    n0 = ws.max_column
    anchos = {c: ws.column_dimensions[L(c)].width for c in range(1, n0 + 1)}
    filtro = ws.auto_filter.ref
    ws.insert_cols(pos, 2)
    for k, nom in enumerate((C_R4, C_CIN)):
        j = pos + k
        for r in range(hdr, ws.max_row + 1):
            ws.cell(r, j)._style = copy(ws.cell(r, i3)._style)
        ws.cell(hdr, j, nom)
    for c in range(1, n0 + 3):
        o = c if c < pos else (i3 if c < pos + 2 else c - 2)
        ws.column_dimensions[L(c)].width = anchos.get(o) or 12
    if filtro:
        ws.auto_filter.ref = f"A{hdr}:{L(n0 + 2)}{ws.max_row}"
    corte = pos
    def mover(m):
        letra = m.group(1)
        return f"${L(openpyxl.utils.column_index_from_string(letra) + 2)}$" if openpyxl.utils.column_index_from_string(letra) >= corte else m.group(0)
    if "Resumen" in wb.sheetnames:
        for row in wb["Resumen"].iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("=") and "Datos!" in c.value:
                    v = re.sub(r"(?<![A-Za-z])\$([A-Z]{1,2})\$(?=\d)", mover, c.value)
                    ref = f'(Datos!${L(i3)}$2:${L(i3)}$1999<>"")'
                    if ref in v:
                        v = v.replace(ref, ref + f'+(Datos!${L(i3 + 1)}$2:${L(i3 + 1)}$1999<>"")+(Datos!${L(i3 + 2)}$2:${L(i3 + 2)}$1999<>"")')
                    c.value = v


def _campanas_cols(ws, hdr, cab):
    """Agrega al final las columnas «Campaña» y «Campaña cerrada»."""
    ult = max(cab.values())
    modelo = ws.cell(hdr, ult)
    for j, n in ((ult + 1, "Campaña"), (ult + 2, "Campaña cerrada")):
        c = ws.cell(hdr, j, n)
        c.font, c.fill, c.border, c.alignment = copy(modelo.font), copy(modelo.fill), copy(modelo.border), copy(modelo.alignment)
        ws.column_dimensions[openpyxl.utils.get_column_letter(j)].width = 16
        for r in range(hdr + 1, ws.max_row + 1):
            o, x = ws.cell(r, ult), ws.cell(r, j)
            x._style = copy(o._style)
            x.number_format = "General"


def _resumen_ok(wb) -> bool:
    if "Resumen" not in wb.sheetnames:
        return True
    return any(isinstance(c.value, str) and "$1999" in c.value for row in wb["Resumen"].iter_rows() for c in row)


def _resumen_campanas(wb, letra="Q"):
    """Resumen cuenta solo las filas VIGENTES (sin «Campaña cerrada», columna Q) y mira hasta la fila 1999."""
    if "Resumen" not in wb.sheetnames or _resumen_ok(wb):
        return
    Q = f'Datos!${letra}$2:${letra}$1999'
    for row in wb["Resumen"].iter_rows():
        for c in row:
            v = c.value
            if not (isinstance(v, str) and v.startswith("=") and "Datos!" in v):
                continue
            v = re.sub(r"(Datos!\$[A-Z]\$2:\$[A-Z]\$)199\b", r"\g<1>1999", v)
            v = re.sub(r"COUNT\((Datos!\$[A-Z]\$2:\$[A-Z]\$1999)\)", rf'SUMPRODUCT(--ISNUMBER(\1),--({Q}=""))', v)
            v = re.sub(r"SUMPRODUCT\(--ISNUMBER\((Datos!\$[A-Z]\$2:\$[A-Z]\$1999)\),(Datos!\$D\$2:\$D\$1999)\)", rf'SUMPRODUCT(--ISNUMBER(\1),\2,--({Q}=""))', v)
            v = re.sub(r">0\)\)", rf'>0),--({Q}=""))', v)
            v = re.sub(r">0\),(Datos!\$D\$2:\$D\$1999)\)", rf'>0),\1,--({Q}=""))', v)
            v = re.sub(r"COUNTA\(Datos!\$C\$2:\$C\$1999\)", rf'SUMPRODUCT(--(Datos!$C$2:$C$1999<>""),--({Q}=""))', v)
            v = re.sub(r"=SUM\(Datos!\$D\$2:\$D\$1999\)", rf'=SUMPRODUCT(Datos!$D$2:$D$1999,--({Q}=""))', v)
            v = re.sub(r"(COUNTIFS|SUMIFS)\(([^()]*)\)", lambda m: f'{m.group(1)}({m.group(2)},{Q},"")', v)
            v = re.sub(r"COUNTIF\(([^()]*)\)", lambda m: f'COUNTIFS({m.group(1)},{Q},"")', v)
            c.value = v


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


MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9,
         "octubre": 10, "noviembre": 11, "diciembre": 12}


def campana_num(siembra, inicio, mes_texto, siembras_lote, hoy) -> int:
    """Campaña 1 o 2 DEL LOTE EN EL AÑO: 1 si es la primera siembra del lote en ese año, 2 si es la segunda (tope 2).
    Año de referencia: el de la siembra; si aún no se siembra, el de la próxima vez que llega el «Mes siembra»
    (a partir del inicio de la campaña; si no hay mes, el año del inicio). Cuenta las siembras de ARROZ del Consolidado de ese año anteriores a esta (siembras a menos de 60 días cuentan como una)."""
    base = inicio or hoy
    if siembra:
        anio = siembra.year
    else:
        m = MESES.get(_norm(mes_texto)) if mes_texto else None
        anio = (base.year if m >= base.month else base.year + 1) if m else base.year
    corte = siembra or base
    grupos = []  # siembras del mismo lote con menos de 60 días entre sí son UNA sola siembra (siembra por partes)
    for d in sorted(siembras_lote):
        if grupos and (d - grupos[-1][1]).days <= 60:
            grupos[-1][1] = d
        else:
            grupos.append([d, d])
    previas = [g for g in grupos if g[0].year == anio and g[0] < corte and not (siembra is not None and g[0] <= siembra <= g[1])]
    return min(len(previas) + 1, 2)


# Lotes que el usuario pidió quitar de todas partes (ya no existen o no son arroz): se borran de Estado_lotes y se ignoran en el reporte.
LOTES_RETIRADOS = {"132", "414", "484", "610", "616", "619", "709A"}


def aplicar(estado_bytes: bytes, labores: dict, cosechas: dict | None = None, siembras: dict | None = None, hoy: datetime | None = None):
    """Devuelve (bytes_nuevos | None si no hay cambios, resumen). Solo toca la hoja Datos (y las fórmulas de Resumen al migrar).

    Campañas: cada lote tiene una fila por campaña (columna «Campaña» = 1 si es la primera siembra del lote en el año, 2 si es la segunda).
    La fila vigente es la que no tiene «Campaña cerrada». Una campaña se cierra cuando el lote se cosecha DESPUÉS de sus
    labores/siembra; entonces se abre una fila nueva con «Fecha de recolección» = último tiquete de esa cosecha.
    Solo se asignan a la fila vigente las labores y la siembra posteriores a su fecha de recolección."""
    cosechas, siembras = cosechas or {}, siembras or {}
    labores = {k: v for k, v in labores.items() if k not in LOTES_RETIRADOS}
    cosechas = {k: v for k, v in cosechas.items() if k not in LOTES_RETIRADOS}
    siembras = {k: v for k, v in siembras.items() if k not in LOTES_RETIRADOS}
    wb = openpyxl.load_workbook(io.BytesIO(estado_bytes))
    ws = wb["Datos"]
    hdr = next(r for r in range(1, 6) if {"lote", "finca"} <= {str(ws.cell(r, c).value or "").strip().lower() for c in range(1, ws.max_column + 1)})
    leer = lambda: {str(ws.cell(hdr, c).value or "").strip().lower(): c for c in range(1, ws.max_column + 1) if ws.cell(hdr, c).value}
    cab = leer()
    migrado = False
    if not any(k.startswith("rastra 1/") for k in cab):
        _migrar(ws, hdr, cab)
        cab = leer()
        _resumen(wb)
        migrado = True
    if "campaña" not in cab:
        _campanas_cols(ws, hdr, cab)
        cab = leer()
        migrado = True
    if not _resumen_ok(wb):
        _resumen_campanas(wb, openpyxl.utils.get_column_letter(cab["campaña cerrada"]))
        migrado = True
    if not any(k.startswith("rastra 4") for k in cab):
        _insertar_rastra4_cincel(wb, ws, hdr, cab)
        cab = leer()
        migrado = True
    quitadas = [r for r in range(hdr + 1, ws.max_row + 1) if _lote_norm(ws.cell(r, cab["lote"]).value) in LOTES_RETIRADOS]
    for r in reversed(quitadas):
        ws.delete_rows(r)
    if quitadas:
        migrado = True
        cdd = next((v for k, v in cab.items() if k.startswith("dias")), None)
        if cdd:
            for r in range(hdr + 1, ws.max_row + 1):
                if isinstance(ws.cell(r, cdd).value, str) and ws.cell(r, cdd).value.startswith("="):
                    ws.cell(r, cdd).value = f'=IF(E{r}="","",TODAY()-E{r})'
        print(f"[estado_lotes] filas quitadas de Estado_lotes: {len(quitadas)}")
    pref = {C_R1: ("rastra 1",), C_R2: ("rastra 2",), C_R3: ("rastra 3",), C_R4: ("rastra 4",), C_CIN: ("cincel",), C_LAN: ("lanplane", "landplane"), C_CAB: ("caballoneo",)}

    def C(nombre):  # tolera que el usuario renombre encabezados (p. ej. «Caballoneo/Láser / Tubo»)
        for p_ in pref.get(nombre, (nombre.lower(),)):
            for k, v in cab.items():
                if k.startswith(p_):
                    return v
        raise KeyError(nombre)

    cprep = next(v for k, v in cab.items() if k.startswith("estado prep"))
    csie = next(v for k, v in cab.items() if k.startswith("estado siembra"))
    cfsie = next(v for k, v in cab.items() if k.startswith("fecha siembra"))
    crec = next(v for k, v in cab.items() if k.startswith("fecha de recol"))
    cdias = next(v for k, v in cab.items() if k.startswith("dias"))
    ccamp, ccerr = cab["campaña"], cab["campaña cerrada"]
    cmes = next((v for k, v in cab.items() if k.startswith("mes siembra")), None)
    ahora = hoy or datetime.now()
    laborcols = [C_R1, C_R2, C_R3, C_R4, C_CIN, C_LAN, C_CAB]
    fecha = lambda c: c if isinstance(c, datetime) else None
    filas = {}
    ultima = hdr
    for r in range(hdr + 1, ws.max_row + 1):
        v = ws.cell(r, C("lote")).value
        if v is not None and str(v).strip():
            filas.setdefault(_lote_norm(v), []).append(r)
            ultima = r
    medidas = _medidas()
    cambios, nuevos, abiertas, cerradas = 0, [], [], []
    nmax = len(cab)

    def nueva_fila(lote, modelo_r, rec=None):
        nonlocal ultima
        ultima += 1
        r = ultima
        for c in range(1, nmax + 1):
            o, n = ws.cell(modelo_r or r - 1, c), ws.cell(r, c)
            n.font, n.fill, n.border, n.alignment, n.number_format = copy(o.font), copy(o.fill), copy(o.border), copy(o.alignment), o.number_format
        ws.cell(r, C("lote"), lote)
        if modelo_r:
            for k in ("finca", "área (ha)"):
                ws.cell(r, C(k), ws.cell(modelo_r, C(k)).value)
        else:
            fin, area = medidas.get(lote, (None, None))
            if fin and str(fin) != "nan":
                ws.cell(r, C("finca"), "El Triunfo" if "TRIUNFO" in str(fin).upper() else "Pajonales" if "PAJONALES" in str(fin).upper() else str(fin))
            if area is not None and str(area) != "nan":
                ws.cell(r, C("área (ha)"), float(area))
        ws.cell(r, crec).number_format = "d-mmm"
        return r

    lotes_proc = set(labores) | set(filas)
    for lote in sorted(lotes_proc):
        lab = labores.get(lote, {})
        if lote not in filas:
            if not lab:
                continue
            filas[lote] = [nueva_fila(lote, None)]
            nuevos.append(lote)
            cambios += 1
        cos = sorted(cosechas.get(lote, []), key=lambda t: t[1])
        hf, hl = cos[-1] if cos else (None, None)
        vig = [r for r in filas[lote] if not str(ws.cell(r, ccerr).value or "").strip()]
        if not vig:
            vig = [nueva_fila(lote, filas[lote][-1])]
            filas[lote].append(vig[0])
            cambios += 1
        actuales = []
        for r in vig:
            fechas = [fecha(ws.cell(r, C(c)).value) for c in laborcols] + [fecha(ws.cell(r, cfsie).value)]
            fechas = [f for f in fechas if f]
            rec = fecha(ws.cell(r, crec).value)
            if hf and fechas and max(fechas) < hf and (rec is None or rec < hl):
                if not isinstance(ws.cell(r, ccamp).value, (int, float)):
                    ws.cell(r, ccamp, campana_num(fecha(ws.cell(r, cfsie).value), rec or min(fechas), ws.cell(r, cmes).value if cmes else None, siembras.get(lote, []), ahora))
                ws.cell(r, ccerr, "Sí")  # el lote se cosechó después de sus labores y siembra: campaña cerrada
                cerradas.append(lote)
                r2 = nueva_fila(lote, r)
                ws.cell(r2, cprep, "Tamo")
                filas[lote].append(r2)
                actuales.append(r2)
                cambios += 2
            else:
                actuales.append(r)
        for r in actuales:
            rec = fecha(ws.cell(r, crec).value)
            fechas = [fecha(ws.cell(r, C(c)).value) for c in laborcols] + [fecha(ws.cell(r, cfsie).value)]
            fechas = [f for f in fechas if f]
            if rec is None and hl and (not fechas or min(fechas) >= hf):
                rec = hl
                ws.cell(r, crec, rec).number_format = "d-mmm"
                cambios += 1
            for col in laborcols:
                nuevas = [f for f in lab.get(col, []) if rec is None or f > rec]
                if nuevas:
                    f = max(nuevas)
                    act = fecha(ws.cell(r, C(col)).value)
                    if act is None or f > act:
                        ws.cell(r, C(col), f).number_format = "d-mmm"
                        cambios += 1
            piso = rec or (min([f for f in (fecha(ws.cell(r, C(c)).value) for c in laborcols) if f], default=None))
            ss = [f for f in siembras.get(lote, []) if piso is not None and f > piso]
            if ss:
                f = max(ss)
                act = fecha(ws.cell(r, cfsie).value)
                if act is None or f > act:
                    ws.cell(r, cfsie, f).number_format = "d-mmm"
                    cambios += 1
                if str(ws.cell(r, csie).value or "").strip().lower()[:5] != "sembr":
                    ws.cell(r, csie, "Sembrado")
                    cambios += 1
            tiene = lambda cols: any(fecha(ws.cell(r, C(c)).value) for c in cols)
            nuevo = "Entregado" if tiene(ENTREGA) else ("En proceso" if tiene(PROCESO) else "")
            actual = str(ws.cell(r, cprep).value or "").strip()
            if RANGO.get(nuevo, -1) > RANGO.get(actual, -1):
                ws.cell(r, cprep, nuevo)
                cambios += 1
            rec = fecha(ws.cell(r, crec).value)
            fechas = [fecha(ws.cell(r, C(c)).value) for c in laborcols]
            fechas = [f for f in fechas if f]
            num = campana_num(fecha(ws.cell(r, cfsie).value), rec or (min(fechas) if fechas else None), ws.cell(r, cmes).value if cmes else None, siembras.get(lote, []), ahora)
            if ws.cell(r, ccamp).value != num:
                ws.cell(r, ccamp, num).number_format = "0"
                cambios += 1
            if rec and ws.cell(r, cdias).value in (None, ""):
                ws.cell(r, cdias, f'=IF(E{r}="","",TODAY()-E{r})').number_format = "0"
                cambios += 1
            abiertas.append(lote)
    if not cambios and not migrado:
        return None, {"cambios": 0, "nuevos": [], "migrado": False, "cerradas": []}
    for r in range(1, hdr):
        for c in range(1, ws.max_column):
            if str(ws.cell(r, c).value or "").strip().lower().startswith("fecha actualiz"):
                ws.cell(r, c + 1, hoy or datetime.now()).number_format = "yyyy-mm-dd"
    if ws.auto_filter.ref:
        ws.auto_filter.ref = f"A{hdr}:{openpyxl.utils.get_column_letter(max(cab.values()))}{ws.max_row}"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), {"cambios": cambios, "nuevos": nuevos, "migrado": migrado, "cerradas": cerradas}
