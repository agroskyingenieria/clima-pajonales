"""Correcciones del arqueo (data/Correcciones_arqueo.csv). Se aplican sobre lo que sale del seguimiento; no se toca OneDrive.
Columnas: lote, oculto (1 = no mostrar), estado, cultivo, labores (separadas por ;), ult_labor, ult_fecha (AAAA-MM-DD)."""
import pandas as pd
from datetime import date
from .config import DATOS

_VACIO = {"finca": None, "estado_prep": None, "estado_siembra": None, "area": None, "dias": None, "cat": "sin_fecha", "obs": None, "labores": [],
          "ult_labor": None, "ult_fecha": None, "entregado": False, "rec": None, "siembra": None}


def cargar():
    f = DATOS / "Correcciones_arqueo.csv"
    if not f.exists():
        return {}
    t = pd.read_csv(f, dtype=str).fillna("")
    d = {str(r.lote).strip().upper(): {"oculto": str(r.oculto).strip() == "1", "estado": r.estado.strip(), "cultivo": r.cultivo.strip().upper(),
                                          "labores": [x.strip() for x in r.labores.split(";") if x.strip()], "ult_labor": r.ult_labor.strip(), "ult_fecha": r.ult_fecha.strip(),
                                          "concesion": r.concesion.strip().upper(), "hacienda": r.hacienda.strip().title(), "nuevo_nombre": r.nuevo_nombre.strip().upper(), "recoleccion": str(getattr(r, "recoleccion", "")).strip()}
            for r in t.itertuples(index=False) if str(r.lote).strip()}
    for v in list(d.values()):
        if v["nuevo_nombre"]:
            d.setdefault(v["nuevo_nombre"], v)
    return d


def alias(corr):
    return {k: v["nuevo_nombre"] for k, v in corr.items() if v.get("nuevo_nombre")}


def ocultos(corr):
    return {k for k, v in corr.items() if v["oculto"]}


def _cat(d):
    return "sin_fecha" if d is None else "p30" if d <= 30 else "p60" if d <= 60 else "p90" if d <= 90 else "p120" if d <= 120 else "p120m"


def aplicar_seg(seg, corr, hoy=None):
    for lt, c in corr.items():
        if c["oculto"]:
            seg.pop(lt, None)
            continue
        if not (c["estado"] or c["labores"] or c.get("recoleccion")):
            continue
        filas = seg.get(lt) or []
        reg = dict(_VACIO)
        reg.update(filas[0] if filas else {})
        if c["labores"]:
            reg["labores"] = list(c["labores"])
            reg["ult_labor"] = c["ult_labor"] or c["labores"][-1]
            reg["ult_fecha"] = c["ult_fecha"] or None
        if c.get("recoleccion") and reg.get("cat") != "sembrado":
            reg["rec"] = c["recoleccion"]
            reg["estado_siembra"] = None
            reg["siembra"] = None
            if not c["estado"] or c["estado"].lower() != "entregado":
                reg["dias"] = ((hoy or date.today()) - pd.to_datetime(c["recoleccion"]).date()).days
                reg["cat"] = _cat(reg["dias"])
        if c["estado"] and reg.get("cat") != "sembrado":
            reg["estado_prep"] = c["estado"]
            reg["entregado"] = c["estado"].lower() == "entregado"
            if reg["entregado"]:
                try:
                    ent = pd.to_datetime(reg["ult_fecha"], errors="coerce")
                    rec = pd.to_datetime(reg["rec"], errors="coerce")
                    reg["dias"] = (ent - rec).days if pd.notna(ent) and pd.notna(rec) else None
                except Exception:  # noqa: BLE001
                    reg["dias"] = None
                reg["cat"] = _cat(reg["dias"])
        seg[lt] = [reg] + filas[1:]
    return seg


def no_arroz(corr):
    """Lotes cuyo cultivo NO es arroz (Siembras_abiertas.csv; la corrección del arqueo manda). El panel solo trabaja con arroz."""
    f = DATOS / "Siembras_abiertas.csv"
    por = {}
    if f.exists() and "cultivo" in pd.read_csv(f, nrows=1).columns:
        for r in pd.read_csv(f, dtype=str).fillna("").itertuples(index=False):
            por.setdefault(str(r.lote).strip().upper(), set()).add(str(r.cultivo).strip().upper())
    out = {k for k, v in por.items() if v and "ARROZ" not in v}
    for k, v in corr.items():
        if v.get("cultivo"):
            (out.discard if v["cultivo"] == "ARROZ" else out.add)(k)
    return out
