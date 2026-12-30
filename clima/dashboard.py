"""Dashboard dinámico: escribe docs/datos.json (datos listos) y docs/index.html (página que lee el JSON
y se refresca sola cada 5 min). No inventa datos: lo que falta se muestra como «sin dato»."""
import json
import math
from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd
from .config import DATOS, DOCS, FINCAS, ESTACION_FINCA, ZONA
from . import mapa as _mapa
from .verificacion import curva_p5 as _curva_p5, aplicar_p5 as _aplicar_p5

IDEAM_REG_DIA = 144


def _leer(n, **kw):
    r = DATOS / f"{n}.csv"
    return pd.read_csv(r, dtype={"estacion": str}, **kw) if r.exists() else pd.DataFrame()


def _num(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else round(x, 2)


def _ahora():
    return pd.Timestamp.now(tz=ZONA)


def _clim_diaria():
    d = _leer("climatologia_diaria")
    if d.empty:
        return {}
    return {(r.finca, int(r.mes), int(r.dia)): r for r in d.itertuples()}


def _factores():
    a = _leer("calibracion_ajuste")
    if a.empty:
        return {}
    return {(r.finca, r.modelo, int(r.mes)): float(r.factor) for r in a.itertuples()}


def pronostico(hoy):
    cd = _clim_diaria()
    fac = _factores()
    _vd = _leer("verificacion_diaria")
    cur5 = _curva_p5(_vd[_vd.finca == "El Triunfo"] if not _vd.empty else _vd)   # solo Davis El Triunfo (tiempo real); IDEAM llega tarde
    pm = {}
    if not _leer("ensemble_historico").empty:
        _e = _leer("ensemble_historico")
        _e = _e[_e.generado_utc == _e.generado_utc.max()]
        pm = {(r.finca, str(pd.to_datetime(r.fecha).date()), r.modelo): _num(r.media_mm) for r in _e.itertuples() if r.modelo in ("ECMWF", "GEFS")}
    ens, met = _leer("ensemble_historico"), _leer("metno_historico")
    out = {}
    if ens.empty:
        return out
    ens = ens[ens.generado_utc == ens.generado_utc.max()]
    ensc = ens[ens.modelo == "Combinado"]
    if ensc.empty:
        ensc = ens.drop_duplicates(["finca", "fecha"])
    for finca in FINCAS:
        e = ensc[ensc.finca == finca].copy()
        e["f"] = pd.to_datetime(e.fecha, errors="coerce").dt.date
        e = e[e.f >= hoy].sort_values("f").head(7)
        m = {}
        if not met.empty:
            mm = met[(met.finca == finca) & (met.generado_utc == met.generado_utc.max())]
            m = {str(pd.to_datetime(r.fecha).date()): r for r in mm.itertuples()}
        dias = []
        for r in e.itertuples():
            k = str(r.f)
            x = m.get(k)
            fe = pd.Timestamp(r.f)
            c = cd.get((finca, fe.month, fe.day))
            aj = None
            fe_, fm = pm.get((finca, k, "ECMWF")), pm.get((finca, k, "GEFS"))
            f1, f2 = fac.get((finca, "ECMWF IFS", pd.Timestamp(r.f).month)), fac.get((finca, "GFS", pd.Timestamp(r.f).month))
            if None not in (fe_, fm, f1, f2):
                aj = round((51 * fe_ * f1 + 31 * fm * f2) / 82, 1)
            dias.append({"media_aj_mm": aj, "clim_p1": _num(c.p1) if c is not None else None,
                         "clim_media_mm": _num(c.media_mm) if c is not None else None,
                         "fecha": k, "media_mm": _num(r.media_mm), "p10_mm": _num(r.p10_mm), "p90_mm": _num(r.p90_mm),
                         "p1": _num(r.prob_ge_1mm_pct), "p5": _num(r.prob_ge_5mm_pct),
                         "p10": _num(r.prob_ge_10mm_pct), "p20": _num(r.prob_ge_20mm_pct),
                         "p5_aj": _aplicar_p5(cur5, r.prob_ge_5mm_pct),
                         "metno_mm": _num(getattr(x, "metno_mm", None)) if x is not None else None,
                         "tmin": _num(getattr(x, "tmin_c", None)) if x is not None else None,
                         "tmax": _num(getattr(x, "tmax_c", None)) if x is not None else None,
                         "viento": _num(getattr(x, "viento_ms_media", None)) if x is not None else None})
        out[finca] = {"generado_utc": str(ens.generado_utc.iloc[0]), "dias": dias,
                      "curva5": [{"desde": int(c.desde), "hasta": int(c.hasta), "n": int(c.n), "k": int(c.llovio_5mm), "real": _num(c.real_pct),
                                  "aj": _num(c.ajustada_pct)} for c in cur5.itertuples()]}
    return out


def davis():
    d = _leer("davis_actual")
    if d.empty:
        return None
    ult = d[d.ts_utc == d.ts_utc.max()]
    v = dict(zip(ult.campo, ult.valor))
    ll = ult[ult.campo == "rainfall_day_mm"]
    lsid = ll.lsid.iloc[0] if not ll.empty else None
    ts = ult[(ult.campo == "ts") & ((ult.lsid == lsid) if lsid is not None else True)]
    ts_obs = float(ts.valor.max()) if not ts.empty else None
    obs = pd.to_datetime(ts_obs, unit="s", utc=True).tz_convert(ZONA) if ts_obs else None
    edad_min = int((_ahora() - obs).total_seconds() // 60) if obs is not None else None
    f2c = lambda x: None if x is None else round((x - 32) / 1.8, 1)
    g = lambda k: _num(v.get(k))
    return {"estacion": str(ult.estacion.iloc[0]), "obs_local": obs.strftime("%Y-%m-%d %H:%M") if obs is not None else None,
            "edad_min": edad_min, "al_dia": edad_min is not None and edad_min <= 120,
            "temp_c": f2c(g("temp")), "hum": g("hum"),
            "viento_ms": None if g("wind_speed_last") is None else round(g("wind_speed_last") * 0.44704, 1),
            "viento10_ms": None if g("wind_speed_avg_last_10_min") is None else round(g("wind_speed_avg_last_10_min") * 0.44704, 1),
            "dir_deg": g("wind_dir_last"), "lluvia_hoy_mm": g("rainfall_day_mm"), "lluvia_mes_mm": g("rainfall_month_mm")}


def lluvia_ahora():
    """Estado de lluvia de cada estación Davis de la cuenta: davis_actual (El Triunfo) y davis_<id> (las demás).
    Una estación sin lecturas hace más de 30 días se considera abandonada y no se muestra; una que la API lista
    pero no entrega datos se muestra como «sin datos» (no se inventa nada)."""
    import glob
    from .config import DATOS, WL_STATION_ID
    nom = {}
    try:
        for r in pd.read_csv(DATOS / "weatherlink_estaciones.csv").itertuples():
            nom[str(r.station_id)] = str(r.nombre)
    except Exception:  # noqa: BLE001
        pass
    nom[str(WL_STATION_ID)] = "El Triunfo (" + nom.get(str(WL_STATION_ID), "PAJONALES_CONSOLE1") + ")"
    arch = [("davis_actual", None)] + [(Path(f).stem, Path(f).stem.split("_")[1]) for f in sorted(glob.glob(str(DATOS / "davis_[0-9]*.csv")))]
    out, vistas = [], set()
    for nombre_arch, _ in arch:
        d = _leer(nombre_arch)
        if d.empty:
            continue
        ult = d[d.ts_utc == d.ts_utc.max()]
        v = dict(zip(ult.campo, ult.valor))
        est = str(ult.estacion.iloc[0])
        vistas.add(est)
        ts = ult[ult.campo == "ts"].valor.max() if (ult.campo == "ts").any() else None
        obs = pd.to_datetime(ts, unit="s", utc=True).tz_convert(ZONA) if ts is not None and not pd.isna(ts) else None
        edad = int((_ahora() - obs).total_seconds() // 60) if obs is not None else None
        if edad is not None and edad > 30 * 1440:
            continue
        g = lambda k: _num(v.get(k))
        tasa, m15, m60 = g("rain_rate_last_mm"), g("rainfall_last_15_min_mm"), g("rainfall_last_60_min_mm")
        out.append({"estacion": est, "nombre": nom.get(est, "Estación " + est),
                    "obs_local": obs.strftime("%Y-%m-%d %H:%M") if obs is not None else None, "edad_min": edad,
                    "al_dia": edad is not None and edad <= 120, "sin_datos": False,
                    "llueve": bool((tasa or 0) > 0 or (m15 or 0) > 0), "tasa_mm_h": tasa, "mm_15min": m15, "mm_60min": m60,
                    "mm_hoy": g("rainfall_day_mm"), "mm_24h": g("rainfall_last_24_hr_mm")})
    try:
        for r in pd.read_csv(DATOS / "davis_estado.csv").itertuples():
            i = str(r.estacion)
            if i.isdigit() and i not in vistas and r.resultado == "sin_datos":
                out.append({"estacion": i, "nombre": nom.get(i, "Estación " + i), "sin_datos": True, "al_dia": False, "llueve": False,
                            "obs_local": None, "edad_min": None, "tasa_mm_h": None, "mm_15min": None, "mm_60min": None,
                            "mm_hoy": None, "mm_24h": None})
    except Exception:  # noqa: BLE001
        pass
    return out


def davis_serie(horas=72):
    d = _leer("davis_actual")
    if d.empty:
        return []
    t = d[d.campo == "temp"][["ts_utc", "lsid", "valor"]].rename(columns={"valor": "temp"})
    w = d[d.campo == "wind_speed_avg_last_10_min"][["ts_utc", "lsid", "valor"]].rename(columns={"valor": "w"})
    o = d[d.campo == "ts"][["ts_utc", "lsid", "valor"]].rename(columns={"valor": "ts"})
    x = t.merge(o, on=["ts_utc", "lsid"]).merge(w, on=["ts_utc", "lsid"], how="left").drop_duplicates("ts")
    x["t"] = pd.to_datetime(x.ts, unit="s", utc=True).dt.tz_convert(ZONA)
    x = x[x.t >= _ahora() - pd.Timedelta(hours=horas)].sort_values("t")
    return [{"t": r.t.strftime("%Y-%m-%dT%H:%M"), "temp_c": round((r.temp - 32) / 1.8, 1),
             "viento_ms": None if pd.isna(r.w) else round(r.w * 0.44704, 1)} for r in x.itertuples()]


def _area_ha(anillo):
    """Área aproximada (ha) de un anillo [[lon, lat], ...] con proyección local plana."""
    if len(anillo) < 3:
        return 0.0
    lat0 = sum(p[1] for p in anillo) / len(anillo)
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110574
    a = 0.0
    for (x1, y1), (x2, y2) in zip(anillo, anillo[1:] + anillo[:1]):
        a += (x1 * kx) * (y2 * ky) - (x2 * kx) * (y1 * ky)
    return abs(a) / 2 / 10000


def seguimiento():
    """Estado de preparación/siembra por lote desde data/Seguimiento_Lotes.xlsx (hoja 'Datos').
    Categorías (se calculan solo con lo que trae el Excel; nada se estima):
      sembrado (Estado siembra = Sembrado o con Fecha siembra) · entregado (Estado preparación = Entregado)
      · pendiente por rango de días desde la recolección (Estado preparación = Tamo) · en_proceso · sin_fecha.
    Los días salen de 'Fecha de recolección' (o de 'Dias depues de recolectado' si solo viene ese número)."""
    f = DATOS / "Seguimiento_Lotes.xlsx"
    if not f.exists():
        return {}
    try:
        raw = pd.read_excel(f, sheet_name="Datos", header=None, nrows=8)
        fh = next((i for i in range(len(raw)) if {"lote", "finca"} <= {str(v).strip().lower() for v in raw.iloc[i]}), 1)  # el encabezado puede estar en la fila 1 o 2
        d = pd.read_excel(f, sheet_name="Datos", header=fh)
    except Exception as e:  # noqa: BLE001
        print(f"[seguimiento] AVISO: no se pudo leer {f.name}: {e}")
        return {}
    d.columns = [str(c).strip() for c in d.columns]
    hoy = _ahora().date()
    def col(*ns):
        for c in d.columns:
            if any(c.lower().startswith(n) for n in ns):
                return c
        return None
    c_lote, c_fin, c_rec, c_dias, c_est, c_obs = col("lote"), col("finca"), col("fecha de recol"), col("dias"), col("estado prep"), col("observ")
    c_ests, c_fs, c_area = col("estado siembra"), col("fecha siembra"), col("área", "area")
    c_cerr = col("campaña cerrada")
    c_lab = [(n, col(k)) for n, k in (("Rastra 1", "rastra 1"), ("Rastra 2", "rastra 2"), ("Rastra 3", "rastra 3"), ("Rastra 4", "rastra 4"), ("Cincel", "cincel"), ("LanPlane", "lanplane"), ("Caballoneo/Láser", "caballoneo"))]
    out = {}
    for _, r in d.iterrows():
        lote = str(r[c_lote]).strip() if pd.notna(r[c_lote]) else ""
        if not lote or lote.lower() == "nan":
            continue
        if c_cerr and pd.notna(r[c_cerr]) and str(r[c_cerr]).strip():
            continue  # campaña anterior ya cerrada: el mapa muestra solo la campaña vigente de cada lote
        if lote.endswith(".0") and lote[:-2].isdigit():
            lote = lote[:-2]
        est = str(r[c_est]).strip() if c_est and pd.notna(r[c_est]) else ""
        ests = str(r[c_ests]).strip() if c_ests and pd.notna(r[c_ests]) else ""
        fs = pd.to_datetime(r[c_fs], errors="coerce") if c_fs else pd.NaT
        fr = pd.to_datetime(r[c_rec], errors="coerce") if c_rec else pd.NaT
        labs = []
        for nom, cc in c_lab:
            v = pd.to_datetime(r[cc], errors="coerce") if cc else pd.NaT
            if pd.notna(v):
                labs.append((nom, v))
        ult = max(enumerate(labs), key=lambda t: (t[1][1], t[0]))[1] if labs else None  # si varias labores tienen la misma fecha, gana la de la etapa más avanzada
        ent = next((v for nom, v in labs if nom.startswith("Caballoneo")), None)
        if ent is None and ult:
            ent = ult[1]  # entregado por otra vía (p. ej. pase de tubo): se toma la fecha de la última labor
        dias = None
        if pd.notna(fr):
            dias = (hoy - fr.date()).days
        elif c_dias and pd.notna(r[c_dias]) and _num(r[c_dias]) is not None:
            dias = int(_num(r[c_dias]))
        if True:  # la siembra ya no sale del Estado_lotes sino del Consolidado (Siembras_abiertas.csv, más abajo)
            if est.lower() == "entregado":  # los días de un lote entregado quedan fijos: de la recolección a la entrega (caballoneo/láser)
                dias = (ent.date() - fr.date()).days if (ent is not None and pd.notna(fr)) else None
            cat = "sin_fecha" if dias is None else "p30" if dias <= 30 else "p60" if dias <= 60 else "p90" if dias <= 90 else "p120" if dias <= 120 else "p120m"
        reg = {"finca": str(r[c_fin]).strip() if c_fin and pd.notna(r[c_fin]) else None, "estado_prep": est or None, "estado_siembra": ests or None,
               "area": _num(r[c_area]) if c_area else None, "dias": dias, "cat": cat,
               "obs": str(r[c_obs]).strip() if c_obs and pd.notna(r[c_obs]) else None,
               "labores": [n for n, _ in labs], "ult_labor": ult[0] if ult else None, "ult_fecha": ult[1].strftime("%Y-%m-%d") if ult else None,
               "entregado": est.lower() == "entregado", "rec": fr.strftime("%Y-%m-%d") if pd.notna(fr) else None, "siembra": fs.strftime("%Y-%m-%d") if pd.notna(fs) else None}
        out.setdefault(lote.upper(), []).append(reg)
    _siembras_consolidado(out, hoy)
    return out


def _siembras_consolidado(out, hoy):
    """Siembra = «FECHA DE SIEMBRA» de la hoja Consolidado (ciclo ABIERTO, mismas filas del reporte «Estado del lote»).
    Edad = hoy − (fecha de siembra + 8 días). Un lote con varias siembras abiertas toma el color de la de mayor área y el popup las lista todas."""
    f = DATOS / "Siembras_abiertas.csv"
    if not f.exists():
        return
    try:
        sa = pd.read_csv(f, dtype={"lote": str})
    except Exception as e:  # noqa: BLE001
        print(f"[seguimiento] AVISO: no se pudo leer {f.name}: {e}")
        return
    from .correcciones import cargar as _cc, alias as _al
    _corr_all = _cc()
    _corr_alias = _al(_corr_all)
    por, cosech = {}, {}
    for r in sa.itertuples(index=False):
        fs = pd.to_datetime(r.fecha_siembra, errors="coerce")
        if pd.isna(fs) or not str(r.lote).strip():
            continue
        edad = (hoy - (fs + pd.Timedelta(days=8)).date()).days
        fc = pd.to_datetime(getattr(r, "fecha_cosecha", None), errors="coerce")
        lt = str(r.lote).strip().upper()
        lt = _corr_alias.get(lt, lt)
        _ro = (_corr_all.get(lt) or {}).get("recoleccion")
        if _ro and pd.to_datetime(_ro) >= fs:  # recolección corregida en el arqueo, posterior a la siembra: ya no es «sembrado»
            fc, edad = pd.to_datetime(_ro), 999
        if edad > 130 and pd.notna(fc):  # más de 130 días y ya tiene fecha de recolección: ya no es «sembrado», pasa a poscosecha
            cosech.setdefault(lt, []).append(fc)
            continue
        por.setdefault(lt, []).append({"siembra": fs.strftime("%Y-%m-%d"), "has": None if pd.isna(r.has) else round(float(r.has), 2), "edad": max(edad, 0), "sin_emerg": edad < 0})
    for lote, fcs in cosech.items():
        if lote in por or lote in out:
            continue  # sigue con otras siembras abiertas, o ya tiene su fila de preparación en el Estado_lotes
        d = (hoy - max(fcs).date()).days
        out[lote] = [{"finca": None, "estado_prep": "Tamo", "estado_siembra": None, "area": None, "dias": d, "cat": "p30" if d <= 30 else "p60" if d <= 60 else "p90" if d <= 90 else "p120" if d <= 120 else "p120m",
                      "obs": None, "labores": [], "ult_labor": None, "ult_fecha": None, "entregado": False, "rec": max(fcs).strftime("%Y-%m-%d"), "siembra": None}]
    for lote, filas in por.items():
        top = max(filas, key=lambda x: (x["has"] or 0, x["siembra"]))
        base = (out.get(lote) or [{}])[0]
        reg = {"finca": base.get("finca"), "estado_prep": base.get("estado_prep"), "estado_siembra": "Sembrado", "area": base.get("area"), "dias": top["edad"], "cat": "sembrado",
               "obs": base.get("obs"), "labores": [], "ult_labor": None, "ult_fecha": None, "entregado": False, "rec": base.get("rec"), "siembra": top["siembra"],
               "sin_emerg": top["sin_emerg"], "filas": sorted(filas, key=lambda x: x["siembra"])}
        out[lote] = [reg]


def lotes():
    """Lotes: geometría de data/lotes_geometria.geojson (WGS84) + medidas de data/Medidas_lotes.xlsx (LOTE, HACIENDA, AREA).
    El área y la hacienda que se muestran son las del Excel. El área del dibujo se calcula solo como verificación.
    Cruce EXACTO por código de lote; si no hay coincidencia no se adivina (queda 'sin_excel'). Un lote con
    diferencia > 20 % entre Excel y dibujo queda marcado 'revisar'. Devuelve {'mapa': [...], 'tabla': [...]}."""
    xl = DATOS / "Medidas_lotes.xlsx"
    gj = DATOS / "lotes_geometria.geojson"
    medidas = {}
    if xl.exists():
        try:
            d = pd.read_excel(xl, dtype={"LOTE": str})
            for r in d.itertuples(index=False):
                cod = str(r.LOTE).strip()
                if cod and cod.lower() != "nan":
                    medidas[cod.upper()] = {"lote": cod, "hacienda": str(r.HACIENDA).strip().title(), "area_ha": _num(r.AREA)}
        except Exception as e:  # noqa: BLE001
            print(f"[lotes] AVISO: no se pudo leer {xl.name}: {e}")
    textura = {}
    xs = DATOS / "Textura_suelo.xlsx"
    if xs.exists():  # textura del suelo por lote (cruce exacto por código); por ahora solo se guarda en los datos, no se muestra
        try:
            for r in pd.read_excel(xs, sheet_name="Lotes", dtype={"Lote": str}).itertuples(index=False):
                cod = str(r[0]).strip().upper()
                if cod and cod != "NAN" and pd.notna(r[3]):
                    textura[cod] = str(r[3]).strip()
        except Exception as e:  # noqa: BLE001
            print(f"[lotes] AVISO: no se pudo leer {xs.name}: {e}")
    conc = {}
    xc = DATOS / "Concesiones_lotes.csv"
    if xc.exists():  # concesión por lote (sale de la columna oculta D del Consolidado de «Siembra y recolección»)
        try:
            for r in pd.read_csv(xc, dtype=str).itertuples(index=False):
                if str(r[0]).strip() and pd.notna(r[1]):
                    conc[str(r[0]).strip().upper()] = str(r[1]).strip()
        except Exception as e:  # noqa: BLE001
            print(f"[lotes] AVISO: no se pudo leer {xc.name}: {e}")
    from .correcciones import cargar as _corr_cargar, aplicar_seg as _corr_seg, ocultos as _corr_ocultos
    corr = _corr_cargar()
    from .correcciones import no_arroz as _corr_noarroz
    oculto = _corr_ocultos(corr) | _corr_noarroz(corr)
    for k, v in corr.items():
        if v.get("concesion"):
            conc[k] = v["concesion"]
        if v.get("hacienda") and k in medidas:
            medidas[k]["hacienda"] = v["hacienda"]
    seg = _corr_seg(seguimiento(), corr, _ahora().date())
    for _k in oculto:
        seg.pop(_k, None)
    mapa, usados = [], set()
    if gj.exists():
        try:
            feats = json.load(open(gj, encoding="utf-8")).get("features", [])
        except Exception:  # noqa: BLE001
            feats = []
        for ft in feats:
            pr, g = ft.get("properties") or {}, ft.get("geometry") or {}
            polys = [g["coordinates"]] if g.get("type") == "Polygon" else g.get("coordinates", []) if g.get("type") == "MultiPolygon" else []
            if not polys:
                continue
            cod = str(pr.get("lote", "")).strip()
            if cod.upper() in oculto:
                continue
            m = medidas.get(cod.upper())
            usados.add(cod.upper()) if m else None
            ad = pr.get("area_dibujo_ha")
            ae = m["area_ha"] if m else None
            est = "sin_excel" if not m else ("revisar" if ae and ad and abs(ad - ae) / ae > 0.20 else "ok")
            ext = polys[0][0]
            lon, lat = sum(p[0] for p in ext) / len(ext), sum(p[1] for p in ext) / len(ext)
            cerca = min(FINCAS.items(), key=lambda kv: (kv[1][0] - lat) ** 2 + ((kv[1][1] - lon) * math.cos(math.radians(lat))) ** 2)
            mapa.append({"lote": cod, "archivo": pr.get("archivo"), "nombre_shp": pr.get("nombre_en_shapefile"),
                         "hacienda": m["hacienda"] if m else ("Triunfo" if "TRIUNFO" in str(pr.get("grupo","")).upper() else "Pajonales"), "hacienda_fuente": "Excel" if m else "según la carpeta del archivo cargado", "grupo": pr.get("grupo"),
                         "area_excel": ae, "area_dibujo": ad, "estado": est, "seg": seg.get(cod.upper()), "textura": textura.get(cod.upper()), "concesion": conc.get(cod.upper()),
                         "polys": [[[[round(p[1], 6), round(p[0], 6)] for p in ring] for ring in poly] for poly in polys]})
    tabla = [{"lote": v["lote"], "hacienda": v["hacienda"], "area_ha": v["area_ha"], "en_mapa": k in usados, "textura": textura.get(k), "concesion": conc.get(k), "cultivo": (corr.get(k) or {}).get("cultivo") or None, "seg": (seg.get(v["lote"].upper()) or [None])[0]} for k, v in medidas.items() if k not in oculto]
    tabla.sort(key=lambda r: (r["hacienda"], r["lote"].upper().zfill(6) if not r["lote"][:1].isdigit() else r["lote"].upper()))
    en_mapa = {m["lote"].upper() for m in mapa}
    seg_sin_dibujo = sorted(k for k in seg if k not in en_mapa)
    return {"mapa": mapa, "tabla": tabla, "seg_sin_dibujo": seg_sin_dibujo, "seg_total": sum(len(v) for v in seg.values())}


def tipico_diurno(serie, dias=30, ventana=0):
    """Promedio por hora del día (0-23, hora Colombia) de lo medido en los últimos `dias` días.
    Solo usa lo que hay guardado: si hay menos de `dias` días de historia, usa los que existan
    (y lo informa en 'dias'). `ventana` = horas a cada lado que se promedian junto a cada hora (la Davis se
    guarda solo ~cada 2 h, por eso usa 1). Una hora con menos de 2 lecturas queda sin valor (no se inventa)."""
    df = pd.DataFrame(serie)
    if df.empty:
        return None
    df["t"] = pd.to_datetime(df["t"])
    df = df[df.t >= df.t.max() - pd.Timedelta(days=dias)].copy()
    df["h"] = df.t.dt.hour
    out = {}
    for k in ("temp_c", "viento_ms"):
        d = df.dropna(subset=[k])
        v = []
        for h in range(24):
            x = d[((d.h - h + 12) % 24 - 12).abs() <= ventana][k]
            v.append(round(float(x.mean()), 1) if len(x) >= 2 else None)
        out[k] = v
    out["dias"] = int(df.t.dt.normalize().nunique())
    out["desde"] = df.t.min().strftime("%Y-%m-%d")
    out["dias_pedidos"] = dias
    return out


def ideam_serie(est="0021255160", horas=72):
    d = _leer("ideam_horario")
    if d.empty:
        return []
    d = d[d.estacion == est].copy()
    d["t"] = pd.to_datetime(d.fecha_local, errors="coerce")
    d = d[d.t >= pd.Timestamp.now(tz=ZONA).tz_localize(None) - pd.Timedelta(hours=horas)]
    p = d.pivot_table(index="t", columns="variable", values="valor", aggfunc="last").sort_index()
    return [{"t": t.strftime("%Y-%m-%dT%H:%M"), "temp_c": _num(r.get("temperatura_C")),
             "viento_ms": _num(r.get("viento_vel_ms")), "dir_deg": _num(r.get("viento_dir_grados"))}
            for t, r in p.iterrows()]


def estado_estaciones(dv):
    """Última conexión de cada estación: hora del último dato recibido y su antigüedad."""
    ahora = _ahora().replace(tzinfo=None)
    out = []
    if dv:
        out.append({"nombre": "Davis PAJONALES_CONSOLE1", "finca": "El Triunfo", "fuente": "WeatherLink",
                    "ultima": dv["obs_local"], "edad_min": dv["edad_min"], "limite_min": 120, "estado": "ok" if dv["al_dia"] else "sin_reportar"})
    for cod, nombre, finca in (("0021255160", "IDEAM Hacienda Pajonales", "Pajonales"), ("0021255090", "IDEAM Armero Granja", "referencia")):
        ts = []
        for n in ("ideam_horario", "ideam_precip_10min"):
            d = _leer(n)
            if not d.empty and "estacion" in d:
                t = pd.to_datetime(d[d.estacion == cod].fecha_local, errors="coerce").dropna()
                if not t.empty:
                    ts.append(t.max())
        if ts:
            u = max(ts)
            e = int((ahora - u.to_pydatetime().replace(tzinfo=None)).total_seconds() // 60)
            out.append({"nombre": nombre, "finca": finca, "fuente": "IDEAM (datos abiertos)", "ultima": u.strftime("%Y-%m-%d %H:%M"),
                        "edad_min": e, "limite_min": 36 * 60, "estado": "ok" if e <= 36 * 60 else "sin_reportar"})
    out.append({"nombre": "Davis Pajonales_new", "finca": "Pajonales", "fuente": "WeatherLink", "ultima": None, "edad_min": None,
                "limite_min": 120, "estado": "sin_acceso"})
    return out


def verificacion():
    """Pronóstico vs lluvia medida por estaciones automáticas (calculado por verificacion.py)."""
    d, r, e = _leer("verificacion_diaria"), _leer("verificacion_resumen"), _leer("lluvia_estaciones_diaria")
    out = {}
    for finca, (fuente, est) in ESTACION_FINCA.items():
        ok = e[(e.estacion.astype(str) == str(est)) & (e.estado == "OK")] if not e.empty else e
        item = {"fuente": f"{fuente} {est}", "obs_hasta": str(ok.fecha.max()) if not ok.empty else None, "dias": [], "resumen": []}
        if not d.empty:
            x = d[d.finca == finca].sort_values(["fecha", "lead_dias"], ascending=[False, True]).head(90)
            item["dias"] = [{"fecha": str(r_.fecha), "lead": int(r_.lead_dias), "pron": _num(r_.pron_media_mm), "prob": _num(r_.pron_prob_ge1mm_pct), "prob5": _num(getattr(r_, "pron_prob_ge5mm_pct", None)),
                             "met": _num(getattr(r_, "metno_mm", None)), "obs": _num(r_.obs_mm)} for r_ in x.itertuples()]
        if not r.empty:
            item["resumen"] = [{"lead": int(q.lead_dias), "n": int(q.n_dias), "obs": _num(q.obs_media_mm), "mae": _num(q.mae_ensemble_mm),
                                "sesgo": _num(q.sesgo_ensemble_mm), "mae_met": _num(q.mae_metno_mm), "brier": _num(q.brier_ge1mm), "brier5": _num(getattr(q, "brier_ge5mm", None)),
                                "p5m": _num(getattr(q, "p5_pron_media_pct", None)), "p5r": _num(getattr(q, "p5_real_pct", None))}
                               for q in r[r.finca == finca].itertuples()]
        out[finca] = item
    return out


def lluvia_mes(hoy):
    """Lluvia del mes en curso por ESTACIÓN (Pajonales: IDEAM 10 min; El Triunfo: Davis). Con cobertura."""
    mes = hoy.strftime("%Y-%m")
    out = {}
    p = _leer("ideam_precip_10min")
    fuente, est = ESTACION_FINCA["Pajonales"]
    if not p.empty:
        p = p[p.estacion == est].copy()
        p["t"] = pd.to_datetime(p.fecha_local, errors="coerce")
        p = p.dropna(subset=["t"]).drop_duplicates("fecha_local")
        p["dia"] = (p.t - pd.Timedelta(minutes=10)).dt.date
        p = p[[str(x)[:7] == mes for x in p.dia]]
        dias = []
        for dia, g in p.groupby("dia"):
            esperado = IDEAM_REG_DIA if dia < hoy else None
            cob = round(100 * g.t.nunique() / IDEAM_REG_DIA, 0) if esperado else None
            dias.append({"fecha": str(dia), "mm": round(g.valor_mm.sum(), 2), "registros": int(g.t.nunique()),
                         "cobertura_pct": cob, "parcial": dia >= hoy})
        completo = bool(dias) and all(x["parcial"] or (x["cobertura_pct"] or 0) >= 90 for x in dias)
        out["Pajonales"] = {"fuente": "IDEAM Hacienda Pajonales (10 min)", "dias": dias,
                            "total_mm": round(sum(x["mm"] for x in dias), 1) if dias else None,
                            "desde": dias[0]["fecha"] if dias else None, "serie_completa": completo}
    dv = davis()
    ed = _leer("lluvia_estaciones_diaria")
    dias = []
    if not ed.empty:
        e = ed[(ed.fuente == "DAVIS") & (ed.estado == "OK")]
        dias = [{"fecha": str(r.fecha), "mm": _num(r.mm), "parcial": False} for r in e.itertuples() if str(r.fecha)[:7] == mes]
    out["El Triunfo"] = {"fuente": "Davis PAJONALES_CONSOLE1", "dias": dias,
                         "total_mm": dv["lluvia_mes_mm"] if dv else None,
                         "al_dia": bool(dv and dv["al_dia"]), "obs_local": dv["obs_local"] if dv else None}
    return out


def contexto_mes(hoy, lm):
    """Mes en curso (medido por estaciones) frente al histórico de pluviómetros del mismo mes y mismos días."""
    from . import climatologia as cl
    mens = _leer("climatologia_mensual")
    ser = cl._serie()
    if mens.empty or ser.empty:
        return {}
    a1 = cl.anio_fin(ser)
    out = {}
    for finca in FINCAS:
        m = mens[(mens.finca == finca) & (mens.mes == hoy.month)]
        if m.empty:
            continue
        m = m.iloc[0]
        x = lm.get(finca) or {}
        if finca == "Pajonales":
            comp = [q for q in x.get("dias", []) if not q.get("parcial")]
            dia = int(comp[-1]["fecha"][8:]) if comp else None
            actual = round(sum(q["mm"] for q in comp), 1) if comp else None
        else:
            actual = x.get("total_mm") if x.get("al_dia") else None
            dia = hoy.day - 1 if actual is not None else None
        hist = cl.acumulado_a_la_fecha(ser, a1, hoy.month, dia).get(finca, {}) if dia else {}
        vals = sorted(hist.values())
        r = {"mes": hoy.month, "anios": int(m.anios), "normal_mediana_mm": _num(m.total_mediana_mm),
             "normal_p10_mm": _num(m.total_p10_mm), "normal_p90_mm": _num(m.total_p90_mm),
             "normal_dias_lluvia": _num(m.dias_lluvia_medios), "actual_mm": actual, "hasta_dia": dia}
        if vals and actual is not None:
            r["hist_a_la_fecha_media_mm"] = round(sum(vals) / len(vals), 1)
            r["percentil"] = round(100 * sum(1 for v in vals if v <= actual) / len(vals))
        out[finca] = r
    return out


def calibracion():
    m, b = _leer("calibracion_metricas"), _leer("calibracion_bins")
    if m.empty:
        return None
    g = lambda x: None if pd.isna(x) else round(float(x), 2)
    out = {}
    for finca in FINCAS:
        lst = []
        for r in m[(m.finca == finca) & (m.grupo == "todo")].itertuples():
            bb = b[(b.finca == finca) & (b.modelo == r.modelo)] if not b.empty else b
            lst.append({"modelo": r.modelo, "n": int(r.n_dias), "sesgo": g(r.sesgo_razon), "mae": g(r.mae_mm), "corr": g(r.corr),
                        "pod1": g(r.pod_1mm), "far1": g(r.far_1mm), "pod5": g(r.pod_5mm), "far5": g(r.far_5mm),
                        "bins": [{"desde": g(x.pron_desde_mm), "hasta": g(x.pron_hasta_mm), "n": int(x.n_dias), "obs": g(x.obs_medio_mm),
                                  "p1": g(x.p_obs_ge1mm_pct), "p5": g(x.p_obs_ge5mm_pct)} for x in bb.itertuples()]})
        out[finca] = lst
    return out


def referencia_pluviometros(hoy):
    d = _leer("lluvia_finca_diaria")
    if d.empty:
        return None
    d["f"] = pd.to_datetime(d.fecha, errors="coerce")
    u = d.f.max()
    r = {"ultimo_dia_cargado": str(u.date()), "meses": {}}
    for finca in FINCAS:
        g = d[(d.finca == finca) & (d.f.dt.strftime("%Y-%m") == u.strftime("%Y-%m")) & (d.origen != "SIN_DATO")]
        r["meses"][finca] = {"mes": u.strftime("%Y-%m"), "mm": round(g.mm_promedio.sum(), 1)}
    return r


def construir():
    DOCS.mkdir(exist_ok=True)
    ahora = _ahora()
    hoy = ahora.date()
    datos = {"generado_local": ahora.strftime("%Y-%m-%d %H:%M"), "zona": ZONA,
             "fincas": list(FINCAS), "pronostico": pronostico(hoy), "lluvia_mes": lluvia_mes(hoy),
             "davis": (dv := davis()), "lluvia_ahora": lluvia_ahora(), "estaciones": estado_estaciones(dv), "davis_serie": davis_serie(), "lotes": lotes(), "fincas_xy": {k: list(v) for k, v in FINCAS.items()}, "tipico_davis": tipico_diurno(davis_serie(horas=30 * 24), ventana=1), "tipico_ideam": tipico_diurno(ideam_serie(horas=30 * 24)), "ideam": {"nombre": "IDEAM Hacienda Pajonales", "serie": ideam_serie()},
             "ref_pluviometros": referencia_pluviometros(hoy)}
    datos["contexto_mes"] = contexto_mes(hoy, datos["lluvia_mes"])
    datos["calibracion"] = calibracion()
    datos["verificacion"] = verificacion()
    try:
        datos["mapa"] = _mapa.construir()
    except Exception as e:  # el mapa nunca debe impedir que el resto del panel se publique
        print(f"[dashboard] mapa omitido: {type(e).__name__}: {str(e)[:200]}")
        datos["mapa"] = None
    (DOCS / "datos.json").write_text(json.dumps(datos, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    (DOCS / "index.html").write_text(HTML, encoding="utf-8")
    try:
        from .arqueo import generar as _arqueo
        _arqueo(datos.get("lotes", {}).get("tabla", []), DOCS / "Arqueo_lotes.xlsx")
    except Exception as e:
        print(f"[arqueo] no se pudo generar: {e}")
    print("[dashboard] docs/index.html y docs/datos.json generados")


HTML = r'''<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Gestión Agrícola Organización Pajonales</title>
<link rel=stylesheet href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<link rel=preconnect href="https://fonts.googleapis.com"><link rel=stylesheet href="https://fonts.googleapis.com/css2?family=Merriweather:wght@700&family=Oswald:wght@500;600&family=Open+Sans:wght@400;600;700&display=swap">
<style>
:root{--nv:#1b2c3d;--nv2:#244057;--tl:#14587a;--tl2:#1d6a8f;--cl:#d9eefb;--az:#1f6fd1;--gr:#5d6b7a;--bd:#d5dde6;--ac:#7ed1f2}
*{box-sizing:border-box}body{font:15px 'Open Sans',system-ui,sans-serif;margin:0;background:#e9eff5;color:#1b2c3d}
.num{font-family:'Oswald','Arial Narrow',sans-serif;font-weight:500;letter-spacing:.2px}
header{background:var(--nv);color:#fff;padding:14px 16px;text-align:center;position:sticky;top:0;z-index:2000}
header h1{margin:0;font:700 18px 'Merriweather',serif}header small{display:block;opacity:.8;margin-top:2px;font-size:13px}
main{max-width:1100px;margin:0 auto;padding:0 0 24px}
@media(min-width:1300px){main{max-width:1500px}}
.tabs{display:flex;gap:8px;margin:12px 12px 0}.tabs button{flex:1;padding:11px;border:0;background:#fff;color:var(--nv);box-shadow:0 1px 4px #0002;border-radius:22px;font:600 15px 'Open Sans',sans-serif;cursor:pointer}
.tabs button.on{background:#1f6fd1;color:#fff;box-shadow:0 1px 4px #0003}
#hero{margin:12px 0 0;border-radius:0;background:linear-gradient(135deg,#5d92c9 0%,#9fb4c7 55%,#d8c3a4 100%);color:#fff;padding:18px 18px 14px}
#hero .t{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:flex-end}
#hero .big{font:500 84px/1 'Oswald',sans-serif}#hero .big small{font-size:38px;vertical-align:top}
#hero .mm{text-align:right;font-size:14px;line-height:1.5}#hero .mm b{font:600 15px 'Open Sans',sans-serif}
#hero .sub{margin-top:6px;font-size:13px;opacity:.95}
.tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:0;background:linear-gradient(180deg,#8fa5ba,#cdbba3);color:#fff;padding:14px 8px}
.tiles>div{padding:6px 12px;border-left:1px solid #fff8}.tiles>div:first-child{border-left:0}
.tiles .k{display:flex;align-items:center;gap:8px;margin:7px 0}.tiles .k i{width:26px;text-align:center;font-style:normal;font-size:20px}
.tiles .k span{font-size:12px;opacity:.95;display:block}.tiles .k b{font:600 17px 'Open Sans',sans-serif}
section{background:#fff;border:0;border-radius:0;padding:0;margin:14px 0;box-shadow:0 1px 3px #0002}
section>h2{background:var(--nv);color:#fff;font:700 15px 'Merriweather',serif;text-align:center;margin:0;padding:13px 14px}
section>div,section>p,section>table{margin-left:12px;margin-right:12px}section>div:first-of-type{margin-top:10px}section>*:last-child{margin-bottom:12px}
section.dk{background:var(--tl);color:#fff}section.dk .meta,section.dk .legend{color:#cfe6f2}
section.dk svg line{stroke:#ffffff30}section.dk svg text{fill:#dff1fa}section.dk svg rect{fill:#e7f6fd}
section.dk svg line[stroke="#1b2430"]{stroke:var(--ac)}
section.dk svg polyline{fill:none;stroke:#fff}section.dk svg polyline[stroke="#e8590c"]{stroke:#ffb36b}
section.dk svg circle{fill:#fff}section.dk svg circle[fill="#e8590c"]{fill:#ffb36b}
section.dk .kpi{color:#1b2c3d}
section.dk table{color:#1b2c3d;background:#fff}
.meta{color:var(--gr);font-size:13px}
.kpis{display:flex;flex-wrap:wrap;gap:10px}.kpi{flex:1 1 140px;border:0;border-radius:6px;padding:10px 12px;background:var(--cl)}
.kpi b{display:block;font:500 28px 'Oswald',sans-serif}.kpi span{color:var(--gr);font-size:12px;display:block}
.warn{background:#fff3cd;border:1px solid #ffe08a;border-radius:6px;padding:6px 10px;margin:6px 0;font-size:13px}
table{border-collapse:collapse;width:100%;margin-top:8px}td,th{border:0;border-bottom:1px solid var(--bd);padding:6px 6px;text-align:center;font-size:13px}th{background:#e3edf5;color:var(--nv);font-weight:600}
section table{display:block;overflow-x:auto;white-space:nowrap}
svg{width:100%;height:auto;display:block}.leaflet-container svg{width:auto;height:auto;max-width:none;max-height:none;display:inline}.cols{display:block}
@media(min-width:900px){.cols{display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:start}.cols>section{margin:14px 0}}
@media(min-width:900px){.cols3{grid-template-columns:repeat(3,minmax(0,1fr))}.cols3 table{font-size:12.5px}.cols3 th,.cols3 td{padding:6px 4px;white-space:normal}}
.legend{font-size:12px;color:var(--gr)}
/* panel de lluvia estilo app */
.rain{background:var(--nv);color:#fff;margin:10px 12px 12px;border-radius:4px}
.rain .hd{display:flex;justify-content:space-between;align-items:center;padding:12px 14px;border-bottom:1px solid #ffffff30;font:700 14px 'Merriweather',serif}
.pill{font:700 12px 'Open Sans',sans-serif;padding:3px 10px;border-radius:12px;color:#fff}
.rain .r{display:flex;justify-content:space-between;align-items:baseline;padding:11px 14px;border-bottom:1px solid #ffffff40;text-transform:uppercase;font-size:13px;letter-spacing:.3px}
.rain .r b{font:500 26px 'Oswald',sans-serif;text-transform:none}.rain .r b small{font-size:14px;margin-left:3px}
.rains{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:0 4px}.rains .rain{margin:10px 8px 12px}
.rain .ft{padding:9px 14px;font-size:12px;opacity:.85}
#mapa,#mlotes{height:540px;border-radius:4px;margin-top:8px}
#vistas{margin-top:12px}
.leaflet-tooltip.lt{background:#000a;color:#fff;border:0;font-weight:700;font-size:12px;box-shadow:none;padding:1px 5px}.leaflet-tooltip.lt::before{display:none}.sinlt .leaflet-tooltip.lt{display:none}
.lbar{position:sticky;top:0;z-index:5;background:#fff;padding-bottom:6px;border-bottom:1px solid #e3e8ef}.lcard{display:flex;gap:10px;flex-wrap:wrap;margin:6px 12px 0}.lcard>div{background:#eef4fb;border-radius:8px;padding:6px 14px;min-width:120px}.lcard b{display:block;font-size:20px;color:#1b2430}.lcard span{font-size:12px;color:#556}.ltab{max-height:calc(100vh - 210px);min-height:300px;font-size:12.5px;overflow:auto;margin:0 12px}.ltab table{width:100%;border-collapse:collapse}.ltab th{position:sticky;top:0;z-index:2;background:#1b2430;color:#fff}.ltab td,.ltab th{padding:6px 8px;text-align:left}.ltab tr.go{cursor:pointer}.ltab tr.go:hover{background:#eef4fb}.lwrap{display:block}.lside{margin:8px 0;font-size:13px;line-height:1.5}.lside .it{display:flex;gap:6px;align-items:flex-start;padding:5px 0;border-bottom:1px solid #eee}.lside .it .chipl{margin:3px 0 0;flex:none}.lside .it small{color:#666;display:block}.lside h3{margin:0 0 6px;font-size:14px}@media(min-width:900px){.lwrap{display:grid;grid-template-columns:minmax(0,1fr) 270px;gap:12px;align-items:start;margin:0 12px}.lwrap #mlotes{margin-top:8px}}.chipl{display:inline-block;width:12px;height:12px;border-radius:3px;margin:0 4px -1px 10px}
#tabs{margin:20px 12px 0;gap:0;padding:3px;background:#dfe5ee;border-radius:10px;max-width:420px}
#tabs button{padding:7px 10px;font-size:14px;font-weight:600;border-radius:8px;box-shadow:none;background:transparent;color:#4a5a70}
#tabs button.on{background:#fff;color:#1f6fd1;box-shadow:0 1px 3px #0003}
#vistas button{font-size:16px}
@media(min-width:900px){#mlotes{height:calc(100vh - 230px);min-height:480px}}
.mctl{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}
.mctl button,.mctl input,.mctl select{padding:8px 11px;border:1px solid var(--bd);border-radius:18px;background:#fff;font:14px 'Open Sans',sans-serif}
.mctl button{cursor:pointer}
.pm{border-radius:50%;border:2px solid #fff;box-shadow:0 0 3px #0008;text-align:center;font-weight:700;font-size:12px}
.chip{display:inline-block;width:12px;height:12px;border-radius:50%;margin:0 3px 0 10px;vertical-align:-1px;border:1px solid #fff;box-shadow:0 0 2px #0007}
.leaflet-popup-content{font:13px 'Open Sans',system-ui,sans-serif;max-height:300px;overflow:auto}
.leaflet-popup-content table{margin:4px 0}
p.meta{margin:8px 12px}
</style>
<header><h1>Gestión Agrícola Organización Pajonales</h1><small id=gen>Cargando…</small></header>
<main>
<div class=tabs id=vistas><button id=vb_lotes class=on onclick="vista('lotes')">Lotes</button><button id=vb_clima onclick="vista('clima')">Clima</button></div>
<div id=vclima hidden>
<div class=tabs id=tabs></div>
<div id=herow></div>
<section class=dk><h2>Pronóstico de lluvia – próximos 7 días</h2>
<div class=meta>Barras: lluvia esperada (media, mm) con rango P10–P90. Línea naranja (franja superior): probabilidad de lluvia ≥5 mm (ajustada con la lluvia real medida por las estaciones automáticas). Probabilidad bruta = % de miembros de los modelos (ECMWF + GEFS) con lluvia diaria ≥ umbral.</div>
<div id=pron></div></section>
<section><h2>¿Está lloviendo ahora? (estaciones Davis)</h2><div id=llahora class=rains></div></section>
<div class=cols>
<section><h2>Estado de las estaciones</h2><div id=est></div></section>
<section><h2>Ahora en las estaciones</h2><div id=ahora></div></section>
</div>
<section><h2>Mapa de pluviómetros</h2>
<div class=meta>Cada punto es un pluviómetro con su ubicación real. Toca un punto para ver sus lecturas por fecha. Cambia la fecha o el modo (lluvia del día / acumulado del mes).</div>
<div class=mctl><button id=mprev title="Día anterior">◀</button><input type=date id=mfecha><button id=mnext title="Día siguiente">▶</button>
<select id=mmodo><option value=dia>Lluvia del día (mm)</option><option value=mes>Acumulado del mes hasta la fecha (mm)</option></select>
<button id=mult>Último día cargado</button></div>
<div id=mavisos></div><div id=mapa></div><div class=legend id=mleyenda></div></section>
<div class=cols>
<section class=dk><h2>Temperatura (°C)</h2><div id=gtemp></div></section>
<section class=dk><h2>Velocidad del viento (m/s)</h2><div id=gviento></div></section>
</div>
<section><h2>¿Qué tan normal es este mes?</h2><div id=ctx></div></section>
<section><h2>¿Acertó el pronóstico? (contra estaciones automáticas)</h2><div id=ver></div></section>
<p class=meta>Pluviómetros manuales: solo referencia por zona e histórico (no validan el pronóstico). <a href="detalle.html">Ver tablas de detalle</a>. La página se actualiza sola cada 5 min.</p>
</div>
<div id=vlotes>
<section><h2>Lotes</h2>
<div class=meta>Mapa para navegar por las haciendas y sus lotes. Toca un lote para ver sus datos. Hacienda y área salen del Excel de medidas.</div>
<div class=mctl id=lctl></div>
<div class=lwrap><div id=mlotes></div><div id=lley class=lside></div></div></section>
<section><h2>Información de los lotes</h2>
<div class=lbar><div class=mctl><select id=lthac></select><select id=lte><option value="">Todos los estados</option><option>Tamo</option><option>En proceso</option><option>Entregado</option><option>Sembrado</option><option>Sin registro</option></select><select id=ltc></select><select id=lts><option value="">Todas las siembras</option><option value="s30">Sembrado · 0 a 30 días</option><option value="s60">Sembrado · 31 a 60 días</option><option value="s90">Sembrado · 61 a 90 días</option><option value="s110">Sembrado · 91 a 110 días</option><option value="s120">Sembrado · 111 días o más</option><option value="no">Sin siembra registrada</option></select><input id=ltq placeholder="Buscar lote…"></div>
<div id=lcard class=lcard></div></div>
<div id=lttab class=ltab></div></section>
</div>
</main>
<script>
let D=null,F=null;
const $=id=>document.getElementById(id);
const nf=(x,d=1)=>x==null?'–':Number(x).toFixed(d);
const DIA=['dom','lun','mar','mié','jue','vie','sáb'];
function dl(f){const d=new Date(f+'T12:00:00');return DIA[d.getDay()]+' '+f.slice(8)+'/'+f.slice(5,7)}
function svgBars(vals,labels,opt={}){
  const W=640,pl=40,pr=10,pb=34,n=vals.length,pt=opt.prob?62:14,H=opt.prob?278:230;
  const mx=Math.max(1,...vals.map(v=>v==null?0:v),...(opt.hi||[]).map(v=>v||0))*1.15;
  const bw=(W-pl-pr)/Math.max(n,1);let s=`<svg viewBox="0 0 ${W} ${H}">`;
  for(let i=0;i<=4;i++){const y=pt+(H-pt-pb)*(1-i/4);s+=`<line x1="${pl}" x2="${W-pr}" y1="${y}" y2="${y}" stroke="#e5e9ef"/><text x="${pl-4}" y="${y+4}" font-size="11" text-anchor="end" fill="#666">${(mx*i/4).toFixed(mx<10?1:0)}</text>`}
  vals.forEach((v,i)=>{const x=pl+i*bw+bw*.2,w=bw*.6;
    if(v!=null){const h=(H-pt-pb)*v/mx;s+=`<rect x="${x}" y="${H-pb-h}" width="${w}" height="${h}" fill="${opt.color||'#1f6fd1'}"/>`;
      if(!(opt.lo&&opt.hi&&opt.lo[i]!=null))s+=`<text x="${x+w/2}" y="${H-pb-h-3}" font-size="11" text-anchor="middle">${v.toFixed(1)}</text>`}
    if(opt.lo&&opt.hi&&opt.lo[i]!=null){const yl=H-pb-(H-pt-pb)*opt.lo[i]/mx,yh=H-pb-(H-pt-pb)*opt.hi[i]/mx,cx=x+w/2;
      s+=`<line x1="${cx}" x2="${cx}" y1="${yl}" y2="${yh}" stroke="#1b2430" stroke-width="1.5"/><line x1="${cx-5}" x2="${cx+5}" y1="${yh}" y2="${yh}" stroke="#1b2430"/><line x1="${cx-5}" x2="${cx+5}" y1="${yl}" y2="${yl}" stroke="#1b2430"/>`;
      if(v!=null){const ty=H-pb-(H-pt-pb)*v/mx;s+=`<text x="${cx+5}" y="${ty+5}" text-anchor="start" style="fill:#000;stroke:#fff;stroke-width:3px;paint-order:stroke;stroke-linejoin:round;font:600 12px Arial,Helvetica,sans-serif">${v.toFixed(1)}</text>`}}
    s+=`<text x="${pl+i*bw+bw/2}" y="${H-pb+14}" font-size="11" text-anchor="middle" fill="#444">${labels[i]}</text>`;});
  if(opt.prob){let pts='';const y0=50,y1=16;
    opt.prob.forEach((p,i)=>{if(p==null)return;const x=pl+i*bw+bw/2,y=y0-(y0-y1)*p/100;pts+=`${x},${y} `;s+=`<circle cx="${x}" cy="${y}" r="4" fill="#e8590c"/><text x="${x}" y="${y-8}" font-size="11" text-anchor="middle" fill="#e8590c">${Math.round(p)}%</text>`});
    s+=`<polyline points="${pts}" fill="none" stroke="#e8590c" stroke-width="2"/>`}
  return s+'</svg>'}
function svgLine(pts,unit,color,ref){
  const v=pts.filter(p=>p.y!=null);if(v.length<2)return '<p class=meta>Sin suficientes datos de la estación todavía.</p>';
  const W=640,H=220,pl=40,pr=10,pt=10,pb=28;const t0=Math.min(...v.map(p=>p.t)),t1=Math.max(...v.map(p=>p.t));
  const rf=(ref||[]).filter(p=>p.y!=null&&p.t>=t0&&p.t<=t1);
  let lo=Math.min(...v.concat(rf).map(p=>p.y)),hi=Math.max(...v.concat(rf).map(p=>p.y));if(hi-lo<1){hi+=.5;lo-=.5}
  const X=t=>pl+(W-pl-pr)*(t-t0)/Math.max(1,t1-t0),Y=y=>pt+(H-pt-pb)*(1-(y-lo)/(hi-lo));
  let s=`<svg viewBox="0 0 ${W} ${H}">`;
  for(let i=0;i<=4;i++){const y=pt+(H-pt-pb)*i/4;s+=`<line x1="${pl}" x2="${W-pr}" y1="${y}" y2="${y}" stroke="#e5e9ef"/><text x="${pl-4}" y="${y+4}" font-size="11" text-anchor="end" fill="#666">${(hi-(hi-lo)*i/4).toFixed(1)}</text>`}
  for(let k=0;k<=4;k++){const t=t0+(t1-t0)*k/4,d=new Date(t);s+=`<text x="${X(t)}" y="${H-8}" font-size="11" text-anchor="middle" fill="#444">${d.getDate()}/${d.getMonth()+1} ${String(d.getHours()).padStart(2,'0')}h</text>`}
  // promedio típico por hora (línea punteada gris, detrás de lo medido)
  {let g=[];rf.forEach((p,i)=>{g.push(`${X(p.t)},${Y(p.y)}`);const n=rf[i+1];if(!n||n.t-p.t>90*60e3){if(g.length>1)s+=`<polyline points="${g.join(' ')}" fill="none" stroke="#868e96" stroke-width="2" stroke-dasharray="5 4"/>`;g=[]}})}
  // separa tramos con huecos > 3 h
  let seg=[],prev=null;v.forEach(p=>{if(prev&&p.t-prev>3*3600e3){seg.push(' ')}seg.push(`${X(p.t)},${Y(p.y)}`);prev=p.t});
  seg.join(' ').split('  ').forEach(g=>{if(g.trim().includes(' '))s+=`<polyline points="${g.trim()}" fill="none" stroke="${color}" stroke-width="2"/>`});
  v.forEach(p=>s+=`<circle cx="${X(p.t)}" cy="${Y(p.y)}" r="2" fill="${color}"/>`);
  return s+'</svg>'}
function pts(arr,k){return arr.map(r=>({t:new Date(r.t).getTime(),y:r[k]}))}
function render(){
  if(!D)return;$('gen').textContent='Actualizado '+D.generado_local;
  $('tabs').innerHTML=D.fincas.map(f=>`<button class="${f===F?'on':''}" onclick="F='${f}';render()">${f}</button>`).join('');
  // pronóstico
  const p=(D.pronostico[F]||{}).dias||[];
  if(!p.length)$('pron').innerHTML='<p>Sin pronóstico guardado todavía.</p>';
  else{const lab=p.map(x=>dl(x.fecha));
    $('pron').innerHTML=svgBars(p.map(x=>x.media_mm),lab,{lo:p.map(x=>x.p10_mm),hi:p.map(x=>x.p90_mm),prob:p.map(x=>x.p5_aj!=null?x.p5_aj:x.p5)})+
    '<table><tr><th>Día</th><th>Lluvia media (mm)</th><th>Ajustada con tu histórico (mm, exp.)</th><th>Rango P10–P90</th><th>MET Norway (mm)</th><th>≥5 mm ajustada</th><th>≥1 mm (bruta)</th><th>≥5 mm (bruta)</th><th>≥10 mm</th><th>≥20 mm</th><th>Normal histórica: ≥1 mm</th><th>Normal: mm/día</th></tr>'+
    p.map(x=>`<tr><td>${dl(x.fecha)}</td><td><b>${nf(x.media_mm)}</b></td><td>${nf(x.media_aj_mm)}</td><td>${nf(x.p10_mm)} – ${nf(x.p90_mm)}</td><td>${nf(x.metno_mm)}</td>`+[x.p5_aj,x.p1,x.p5,x.p10,x.p20].map(q=>`<td style="background:rgba(31,111,209,${(q||0)/130})">${q==null?'–':Math.round(q)+'%'}</td>`).join('')+`<td>${x.clim_p1==null?'–':Math.round(x.clim_p1)+'%'}</td><td>${nf(x.clim_media_mm)}</td></tr>`).join('')+'</table>'+
    `<p class=meta>«Normal histórica» = promedio 2010–2025 de los pluviómetros de la finca para esa época (±7 días); sirve para comparar, no para validar. «Ajustada» = media de cada modelo × su factor mensual (lluvia observada / pronosticada en tus pluviómetros); experimental. Pronóstico generado ${(D.pronostico[F]||{}).generado_utc||''} (UTC).</p>`+(((D.pronostico[F]||{}).curva5||[]).length?`<p class=meta><b>Ajuste de ≥5 mm con lluvia real</b> (solo datos de la estación Davis de El Triunfo, que llega en tiempo real; se aplica a ambas fincas y se recalcula con cada día nuevo; 1 a 9 días de anticipación): `+D.pronostico[F].curva5.map(c=>`si los modelos dicen ${c.desde}–${c.hasta} % → llovió ≥5 mm ${c.n?Math.round(c.real)+' % ('+c.k+' de '+c.n+' pronósticos)':'sin días'} → se muestra ${Math.round(c.aj)} %`).join(' · ')+`. El ajuste parte de lo que dicen los modelos y se mueve hacia lo observado a medida que se acumulan días con lluvia real.</p><p class=meta><b>Límite del pronóstico:</b> el valor es un promedio de un área de unos 25 km; un aguacero localizado puede superarlo varias veces (30-dic: 42,8 mm medidos en El Triunfo con 4,4 mm previstos). Para eso mira también la columna ≥10 mm y el rango P10–P90, y ten presente que una probabilidad de 10–30 % de ≥5 mm no descarta un aguacero fuerte.</p>`:'')}
  // verificación
  const V=(D.verificacion||{})[F];
  if(V&&V.dias.length){
    const l1=V.dias.filter(x=>x.lead===1&&x.obs!=null);
    const l5=l1.filter(x=>x.prob5!=null),ac=l5.filter(x=>(x.prob5>=50)===(x.obs>=5)).length;
    let t=`<p>Estación de referencia: <b>${V.fuente}</b>. Días comparados (pronóstico de 1 día antes): <b>${l1.length}</b>`+(l1.length?` · acertó si llovería o no (≥5 mm) en <b>${ac}</b> de ${l5.length} días (${l5.length?Math.round(100*ac/l5.length):0} %)`:'')+'.</p>';
    if(V.resumen.length)t+='<table><tr><th>Días de anticipación</th><th>Días comparados</th><th>Lluvia medida (media mm)</th><th>Error medio (mm)</th><th>Sesgo (mm; + = pronostica de más)</th><th>Error MET Norway (mm)</th><th>Brier ≥5 mm (0 mejor)</th><th>Dijo ≥5 mm (media bruta)</th><th>Llovió ≥5 mm (real)</th></tr>'+V.resumen.map(q=>`<tr><td>${q.lead}</td><td>${q.n}</td><td>${nf(q.obs)}</td><td>${nf(q.mae)}</td><td>${nf(q.sesgo)}</td><td>${nf(q.mae_met)}</td><td>${nf(q.brier5,3)}</td><td>${q.p5m==null?'–':Math.round(q.p5m)+'%'}</td><td>${q.p5r==null?'–':Math.round(q.p5r)+'%'}</td></tr>`).join('')+'</table>';
    t+='<p><b>Día a día</b> (más recientes primero)</p><table><tr><th>Día</th><th>Anticipación</th><th>Pronóstico (mm)</th><th>Prob. ≥5 mm (bruta)</th><th>MET Norway (mm)</th><th>Medido (mm)</th><th>Resultado</th></tr>'+V.dias.slice(0,30).map(x=>`<tr><td>${dl(x.fecha)}</td><td>${x.lead} d</td><td>${nf(x.pron)}</td><td>${x.prob5==null?'–':Math.round(x.prob5)+'%'}</td><td>${nf(x.met)}</td><td><b>${nf(x.obs)}</b></td><td>${x.obs==null||x.prob5==null?'–':((x.prob5>=50)===(x.obs>=5)?'✔ acertó':'✘ falló')}</td></tr>`).join('')+'</table><p class=meta>Solo días completos de la estación. Resultado: acierta si la probabilidad de ≥5 mm fue ≥ 50 % y llovió ≥ 5 mm, o fue < 50 % y no llegó a 5 mm.</p>';
    $('ver').innerHTML=t}
  else $('ver').innerHTML=`<p>Todavía no hay días comparables para ${F}. Se compara contra <b>${V?V.fuente:'la estación'}</b>, solo con días completos y pronósticos emitidos antes de cada día.</p><p class=meta>Último día con lectura completa de esa estación: ${V&&V.obs_hasta?V.obs_hasta:'ninguno aún'}. Los pronósticos guardados empiezan el 2026-12-09.</p>`;
  // estado de las estaciones
  const dur=m=>m==null?'':m<90?Math.round(m)+' min':m<2880?nf(m/60,1)+' h':nf(m/1440,1)+' días';
  $('est').innerHTML='<table><tr><th>Estación</th><th>Finca</th><th>Fuente</th><th>Última conexión (hora Colombia)</th><th>Hace</th><th>Estado</th></tr>'+(D.estaciones||[]).map(e=>{const b=e.estado==='ok'?['#2b8a3e','Conectada']:e.estado==='sin_reportar'?['#c92a2a','Sin reportar']:['#868e96','Sin acceso por API'];
    return `<tr><td>${e.nombre}</td><td>${e.finca}</td><td>${e.fuente}</td><td>${e.ultima||'–'}</td><td>${dur(e.edad_min)}</td><td><b style="color:${b[0]}">● ${b[1]}</b></td></tr>`}).join('')+'</table><p class=meta>Davis: se considera sin reportar pasadas 2 h. IDEAM publica con cerca de un día de retraso, por eso su límite es 36 h. </p>';
  // ¿llueve ahora? (panel estilo app WeatherLink)
  $('llahora').innerHTML=(D.lluvia_ahora||[]).length?D.lluvia_ahora.map(e=>{const c=!e.al_dia?'#868e96':e.llueve?'#2f9be8':'#2b9a4b',t=e.sin_datos?'SIN DATOS':!e.al_dia?'SIN REPORTAR':e.llueve?'LLOVIENDO':'NO LLUEVE';
    const r=(n,v,u)=>`<div class=r><span>${n}</span><b>${nf(v)}<small>${u}</small></b></div>`;
    return `<div class=rain><div class=hd><span>${e.nombre} · ${e.estacion}</span><span class=pill style="background:${c}">● ${t}</span></div>${r('Tasa actual',e.tasa_mm_h,'mm/h')}${r('Últimos 15 min',e.mm_15min,'mm')}${r('Última hora',e.mm_60min,'mm')}${r('Día actual',e.mm_hoy,'mm')}${r('24 horas',e.mm_24h,'mm')}<div class=ft>${e.sin_datos?'WeatherLink lista esta estación pero su API no entrega lecturas (consola sin enviar datos a la nube o sin acceso a datos actuales). No se estima nada.':'Lectura '+(e.obs_local||'–')+' (hora Colombia). Se actualiza cada hora; sin reporte por más de 2 h se marca en gris.'}</div></div>`}).join(''):'<p class=meta>Sin lecturas de estación todavía.</p>';
  // cabecera tipo app (temperatura grande + tarjetas)
  const card=(ic,n,v)=>`<div class=k><i>${ic}</i><div><span>${n}</span><b>${v}</b></div></div>`;
  const cardinal=g=>g==null?'':['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSO','SO','OSO','O','ONO','NO','NNO'][Math.round(g/22.5)%16];
  let hero='';
  if(F==='El Triunfo'&&D.davis){const v=D.davis,hoy=(D.generado_local||'').slice(0,10),sh=(D.davis_serie||[]).filter(x=>x.t.slice(0,10)===hoy&&x.temp_c!=null),tx=sh.length?Math.max(...sh.map(x=>x.temp_c)):null,tn=sh.length?Math.min(...sh.map(x=>x.temp_c)):null;
    hero=`<div id=hero><div class=t><div><div class=big>${nf(v.temp_c)}<small>°C</small></div><div class=sub>Davis PAJONALES_CONSOLE1 · lectura ${v.obs_local||'–'}${v.al_dia?'':' · <b>sin reportar</b>'}</div></div><div class=mm>Hoy Máx/Mín<br><b>Máx: ${nf(tx)} °C</b><br><b>Mín: ${nf(tn)} °C</b></div></div></div><div class=tiles><div>${card('💧','Humedad',nf(v.hum,0)+' %')}${card('🌧','Lluvia hoy',nf(v.lluvia_hoy_mm)+' mm')}</div><div>${card('💨','Viento '+cardinal(v.dir_deg),nf(v.viento_ms)+' m/s')}${card('🧭','Dirección',nf(v.dir_deg,0)+'°')}</div><div>${card('📅','Lluvia del mes',nf(v.lluvia_mes_mm)+' mm')}${card('💨','Viento 10 min',nf(v.viento10_ms)+' m/s')}</div></div>`}
  else if(F==='Pajonales'&&D.ideam.serie.length){const u=D.ideam.serie[D.ideam.serie.length-1];
    hero=`<div id=hero><div class=t><div><div class=big>${nf(u.temp_c)}<small>°C</small></div><div class=sub>IDEAM Hacienda Pajonales · dato horario ${(u.t||'').replace('T',' ')}</div></div></div></div><div class=tiles><div>${card('💨','Viento '+cardinal(u.dir_deg),nf(u.viento_ms)+' m/s')}</div><div>${card('🧭','Dirección',nf(u.dir_deg,0)+'°')}</div><div>${card('🌧','Lluvia del mes',nf(((D.lluvia_mes||{})[F]||{}).total_mm)+' mm')}</div></div>`}
  $('herow').innerHTML=hero;
  // ahora
  let a='';const dv=D.davis,id=D.ideam.serie;
  if(F==='El Triunfo'&&dv){a=(dv.al_dia?'':`<div class=warn>Davis sin reportar desde ${dv.obs_local} (hace ${Math.round((dv.edad_min||0)/60)} h). Se muestra la última lectura.</div>`)+
    `<div class=kpis><div class=kpi><b>${nf(dv.temp_c)} °C</b><span>Temperatura</span></div><div class=kpi><b>${nf(dv.viento_ms)} m/s</b><span>Viento (${nf(dv.viento_ms*3.6,0)} km/h)</span></div><div class=kpi><b>${nf(dv.dir_deg,0)}°</b><span>Dirección</span></div><div class=kpi><b>${nf(dv.hum,0)} %</b><span>Humedad</span></div></div><p class=meta>Davis PAJONALES_CONSOLE1 · lectura ${dv.obs_local}</p>`}
  else if(F==='Pajonales'&&id.length){const u=id[id.length-1];a=`<div class=kpis><div class=kpi><b>${nf(u.temp_c)} °C</b><span>Temperatura</span></div><div class=kpi><b>${nf(u.viento_ms)} m/s</b><span>Viento (${nf(u.viento_ms==null?null:u.viento_ms*3.6,0)} km/h)</span></div><div class=kpi><b>${nf(u.dir_deg,0)}°</b><span>Dirección</span></div></div><p class=meta>IDEAM Hacienda Pajonales · dato horario ${u.t.replace('T',' ')}</p>`}
  else a='<p>Sin lecturas de estación todavía.</p>';
  $('ahora').innerHTML=a;
  // gráficas (últimas 72 h)
  const ser=F==='El Triunfo'?D.davis_serie:id;
  const tp=F==='El Triunfo'?D.tipico_davis:D.tipico_ideam;
  const refSerie=k=>{if(!tp||!ser.length)return [];const a=pts(ser,k).map(p=>p.t),t0=Math.min(...a),t1=Math.max(...a),o=[],d=new Date(t0);d.setMinutes(0,0,0);
    for(let t=d.getTime();t<=t1;t+=3600e3)o.push({t,y:tp[k][new Date(t).getHours()]});return o};
  const leyTp=tp?` · <span style="color:#868e96">- - -</span> promedio por hora de los últimos ${tp.dias} día${tp.dias===1?'':'s'} medidos (desde ${tp.desde}${tp.dias<tp.dias_pedidos?'; aún no hay '+tp.dias_pedidos+' días guardados':''})`:'';
  $('gtemp').innerHTML=svgLine(pts(ser,'temp_c'),'°C','#e8590c',refSerie('temp_c'))+`<p class=meta>${F==='El Triunfo'?'Davis':'IDEAM Hacienda Pajonales'} · últimas 72 h${leyTp}</p>`;
  $('gviento').innerHTML=svgLine(pts(ser,'viento_ms'),'m/s','#1f6fd1',refSerie('viento_ms'))+`<p class=meta>${F==='El Triunfo'?'Davis (prom. 10 min)':'IDEAM Hacienda Pajonales (dato horario)'}${leyTp}</p>`;
  const c=(D.contexto_mes||{})[F];
  if(c){let t=`<p>Normal de ${['','enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre'][c.mes]} (${c.anios} años): mediana <b>${nf(c.normal_mediana_mm,0)} mm</b> en el mes (rango típico P10–P90: ${nf(c.normal_p10_mm,0)}–${nf(c.normal_p90_mm,0)} mm), con unos ${nf(c.normal_dias_lluvia,0)} días de lluvia.</p>`;
    if(c.actual_mm!=null&&c.hist_a_la_fecha_media_mm!=null)t+=`<div class=kpis><div class=kpi><b>${nf(c.actual_mm)} mm</b><span>medidos por la estación hasta el día ${c.hasta_dia}</span></div><div class=kpi><b>${nf(c.hist_a_la_fecha_media_mm)} mm</b><span>promedio histórico hasta ese día</span></div><div class=kpi><b>${c.percentil}</b><span>percentil (de 100): ${c.percentil<=25?'más seco de lo normal':c.percentil>=75?'más lluvioso de lo normal':'dentro de lo normal'}</span></div></div><p class=meta>Comparación aproximada: la estación es un punto y el histórico es el promedio de varios pluviómetros de la finca.</p>`;
    else t+='<p class=meta>Sin dato de estación al día para comparar con el histórico.</p>';
    $('ctx').innerHTML=t}else $('ctx').innerHTML='<p class=meta>Sin histórico cargado.</p>';
}

// ---------- Mapa de pluviómetros ----------
let MAP=null,CAPA=null,MFECHA=null,MAJUSTADO=false;
const ymd=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
function sumaDias(f,n){const d=new Date(f+'T12:00:00');d.setDate(d.getDate()+n);return ymd(d)}
function valorPunto(p,f,modo){
  const inc=D.mapa.inciertos||[];
  if(modo==='dia'){
    const r=p.serie.find(x=>x[0]===f);
    if(r)return r[2]==='L'?{mm:r[1],e:'L'}:{mm:null,e:r[2]};
    if(inc.includes(f))return {mm:null,e:'I'};
    return {mm:0,e:'F'};            // día sin fila = no llovió
  }
  const ini=f.slice(0,8)+'01';let suma=0,sinl=0;
  for(const x of p.serie){if(x[0]>=ini&&x[0]<=f){if(x[2]==='L')suma+=x[1];else sinl++}}
  const ni=inc.filter(x=>x>=ini&&x<=f&&!p.serie.some(y=>y[0]===x)).length;
  return {mm:Math.round(suma*10)/10,e:'A',sinl:sinl+ni};
}
function colorMm(v){if(v.mm==null)return ['#9aa3ad','#fff'];const m=v.mm;
  if(m<=0)return ['#bcd9f5','#1b2430'];if(m<=5)return ['#6fb1f0','#fff'];if(m<=15)return ['#1f6fd1','#fff'];
  if(m<=30)return ['#6a3fb5','#fff'];return ['#c2185b','#fff']}
function txtVal(v){
  if(v.e==='L')return v.mm===0?'0 mm (sin lluvia)':nf(v.mm)+' mm';
  if(v.e==='F')return '0 mm (sin fila en el Excel: no llovió)';
  if(v.e==='S')return 'sin lectura';
  if(v.e==='D')return 'lectura dudosa (se trata como sin lectura)';
  if(v.e==='I')return 'sin confirmar (fila con fecha errónea en el Excel)';
  return nf(v.mm)+' mm'}
function popupPunto(p,f){
  const a=valorPunto(p,f,'mes'),d=valorPunto(p,f,'dia');
  const ult=[...p.serie].reverse().find(x=>x[2]==='L');
  let h=`<b>${p.nombre}</b><br><span class=meta>${p.finca} · ${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}${p.elev?' · '+p.elev+' m':''}</span>`;
  h+=`<p style="margin:6px 0"><b>${dl(f)}:</b> ${txtVal(d)}<br><b>Acumulado del mes hasta esa fecha:</b> ${nf(a.mm)} mm${a.sinl?` <span class=meta>(sin contar ${a.sinl} día(s) sin lectura o sin confirmar)</span>`:''}</p>`;
  if(ult)h+=`<p class=meta style="margin:4px 0">Última lectura válida: ${dl(ult[0])} (${nf(ult[1])} mm)</p>`;
  h+='<table><tr><th>Fecha</th><th>Lluvia</th></tr>';
  for(let i=0;i<10;i++){const g=sumaDias(f,-i);if(g<D.mapa.desde)break;h+=`<tr><td>${dl(g)}</td><td>${txtVal(valorPunto(p,g,'dia'))}</td></tr>`}
  return h+'</table>'}
function renderMapa(){
  const M=D.mapa,sec=$('mapa');
  if(!M||!M.puntos||!M.puntos.length){sec.innerHTML='<p class=meta>Sin pluviómetros con coordenadas cargados todavía.</p>';return}
  if(typeof L==='undefined'){sec.innerHTML='<p class=meta>No se pudo cargar el mapa (sin acceso a la librería de mapas). Los datos siguen en las tablas de detalle.</p>';return}
  const fi=$('mfecha');fi.min=M.desde;fi.max=M.ultimo_dia;
  if(!MFECHA||MFECHA>M.ultimo_dia)MFECHA=M.ultimo_dia;
  fi.value=MFECHA;
  if(!MAP){
    const calles=L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© OpenStreetMap'});
    const sat=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:19,attribution:'Imágenes © Esri'});
    MAP=L.map('mapa',{layers:[sat]});L.control.layers({'Satélite':sat,'Calles':calles}).addTo(MAP);
    CAPA=L.layerGroup().addTo(MAP);
    $('mprev').onclick=()=>{MFECHA=sumaDias(MFECHA,-1);if(MFECHA<D.mapa.desde)MFECHA=D.mapa.desde;renderMapa()};
    $('mnext').onclick=()=>{MFECHA=sumaDias(MFECHA,1);if(MFECHA>D.mapa.ultimo_dia)MFECHA=D.mapa.ultimo_dia;renderMapa()};
    $('mult').onclick=()=>{MFECHA=D.mapa.ultimo_dia;renderMapa()};
    fi.onchange=()=>{if(fi.value){MFECHA=fi.value;renderMapa()}};
    $('mmodo').onchange=()=>renderMapa();
  }
  const modo=$('mmodo').value;CAPA.clearLayers();const pts=[];
  Object.entries(M.fincas||{}).forEach(([n,c])=>{L.circleMarker(c,{radius:4,color:'#000',weight:1,fillColor:'#fff',fillOpacity:1}).bindTooltip('Hacienda '+n,{permanent:false}).addTo(CAPA)});
  M.puntos.forEach(p=>{
    const v=valorPunto(p,MFECHA,modo),[bg,tc]=colorMm(v),s=v.mm==null?24:Math.min(48,24+Math.sqrt(v.mm)*4.5);
    const txt=v.mm==null?'–':(v.mm>=10?String(Math.round(v.mm)):v.mm.toFixed(1));
    const ic=L.divIcon({className:'',iconSize:[s,s],html:`<div class=pm style="width:${s}px;height:${s}px;line-height:${s-4}px;background:${bg};color:${tc}">${txt}</div>`});
    const mk=L.marker([p.lat,p.lon],{icon:ic,title:p.nombre}).bindTooltip(`${p.nombre}: ${txtVal(v)}`).bindPopup(()=>popupPunto(p,MFECHA),{maxWidth:320});
    mk.addTo(CAPA);pts.push([p.lat,p.lon]);
  });
  if(!MAJUSTADO){MAP.fitBounds(pts,{padding:[30,30],maxZoom:15});MAJUSTADO=true}
  setTimeout(()=>MAP.invalidateSize(),50);
  $('mleyenda').innerHTML=`${modo==='dia'?'Lluvia del día':'Acumulado del mes'} · <b>${dl(MFECHA)}</b>`+
    ['<span class=chip style="background:#bcd9f5"></span>0 mm','<span class=chip style="background:#6fb1f0"></span>≤5','<span class=chip style="background:#1f6fd1"></span>5–15','<span class=chip style="background:#6a3fb5"></span>15–30','<span class=chip style="background:#c2185b"></span>&gt;30','<span class=chip style="background:#9aa3ad"></span>sin lectura / dudosa / sin confirmar'].join(' ')+
    `<br>Blanco en el Excel = no llovió (0 mm) · «-» = sin lectura · día sin fila = no llovió. Último día cargado: ${dl(M.ultimo_dia)}.`;
  $('mavisos').innerHTML=(M.avisos||[]).map(a=>`<div class=warn>Fila ${a.fila_excel} del Excel tiene la fecha <b>${a.fecha_en_excel}</b>, que está en el futuro: no se usó y no se corrigió por mi cuenta. ${a.dias_inciertos?'Los días '+a.dias_inciertos.split(';').map(dl).join(', ')+' quedan como «sin confirmar», no como 0 mm. ':''}Corrige esa fecha en Precipitaciones.xlsx y se arregla sola.</div>`).join('');
}
let LMAP=null,LCAPA=null,LFIT=false,LPOLY={},LMODO='est',LF={h:'',c:'',e:'',s:'',q:''};
function setF(k,v){LF[k]=v;[['h','lthac','lfin'],['c','ltc','lconc'],['e','lte','lmest'],['s','lts','lsie'],['q','ltq','ltq']].forEach(([kk,a,b])=>{if(kk===k){if($(a))$(a).value=v;if($(b))$(b).value=v}});renderLotes();if(k!=='q'&&LCAPA&&LCAPA.getLayers().length)LMAP.fitBounds(LCAPA.getBounds(),{padding:[40,40],maxZoom:17,animate:false})}
function sBand(g){if(!g||g.cat!=='sembrado'||g.dias==null)return 'no';const d=g.dias;return d<=30?'s30':d<=60?'s60':d<=90?'s90':d<=110?'s110':'s120'}
function pasa(r){const g=Array.isArray(r.seg)?r.seg[0]:r.seg;return(!LF.h||r.hacienda===LF.h)&&(!LF.c||(r.concesion||'Sin concesión')===LF.c)&&(!LF.e||estadoLote({seg:g||null})===LF.e)&&(!LF.s||sBand(g)===LF.s)&&(!LF.q||String(r.lote).toUpperCase().includes(LF.q.toUpperCase()))}
function vista(v){
  $('vclima').hidden=v!=='clima';$('vlotes').hidden=v!=='lotes';
  $('vb_clima').className=v==='clima'?'on':'';$('vb_lotes').className=v==='lotes'?'on':'';
  try{history.replaceState(null,'',v==='clima'?'#clima':location.pathname+location.search)}catch(e){}
  if(v==='lotes')renderLotes();else if(MAP)setTimeout(()=>MAP.invalidateSize(),50)}
function renderLotes(){
  const el=$('mlotes');
  if(typeof L==='undefined'){el.innerHTML='<p class=meta>No se pudo cargar el mapa (sin acceso a la librería de mapas).</p>';return}
  const fc=(D&&(D.fincas_xy||(D.mapa&&D.mapa.fincas)))||{};
  if(!LMAP){
    const calles=L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© OpenStreetMap'});
    const sat=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:19,attribution:'Imágenes © Esri'});
    LMAP=L.map('mlotes',{layers:[sat]});L.control.layers({'Satélite':sat,'Calles':calles}).addTo(LMAP);L.control.scale({imperial:false}).addTo(LMAP);LMAP.on('zoomend',()=>LMAP.getContainer().classList.toggle('sinlt',LMAP.getZoom()<14));
    const ps=Object.values(fc);
    if(ps.length)LMAP.fitBounds(ps,{padding:[60,60],maxZoom:14});else LMAP.setView([4.82,-74.82],11);
    Object.entries(fc).forEach(([n,c])=>L.marker(c).bindTooltip('Hacienda '+n,{permanent:true,direction:'top'}).addTo(LMAP));
    $('lctl').innerHTML='<button id=lall>Ver todo</button><button id=lm_est>Mapa preparación</button><button id=lm_sie>Mapa siembras</button><button id=lm_con>Mapa concesiones</button><select id=lfin></select><select id=lconc></select><select id=lmest></select><select id=lsie></select><button id=lclr>Quitar filtros</button>';
    const mb=()=>{[['est','lm_est'],['sie','lm_sie'],['con','lm_con']].forEach(([m,i])=>{$(i).style.fontWeight=LMODO===m?'700':'400';$(i).style.outline=LMODO===m?'2px solid #1c7ed6':''})};
    [['est','lm_est'],['sie','lm_sie'],['con','lm_con']].forEach(([m,i])=>$(i).onclick=()=>{LMODO=m;mb();renderLotes()});$('lfin').onchange=()=>setF('h',$('lfin').value);$('lconc').onchange=()=>setF('c',$('lconc').value);$('lmest').onchange=()=>setF('e',$('lmest').value);$('lsie').onchange=()=>setF('s',$('lsie').value);$('lclr').onclick=()=>{LF={h:'',c:'',e:'',s:'',q:''};['lthac','lfin','ltc','lconc','lte','lmest','lts','lsie','ltq'].forEach(i=>{if($(i))$(i).value=''});renderLotes();if(LCAPA&&LCAPA.getLayers().length)LMAP.fitBounds(LCAPA.getBounds(),{padding:[40,40],maxZoom:17,animate:false})};mb();
    $('lall').onclick=()=>{const q=Object.values(fc);if(q.length)LMAP.fitBounds(q,{padding:[60,60],maxZoom:14})};
  }
  // lotes: geometría + medidas del Excel
  LMAP.invalidateSize({animate:false});
  if(LCAPA)LCAPA.remove();LCAPA=L.featureGroup().addTo(LMAP);LPOLY={};
  const LD=(D&&D.lotes)||{mapa:[],tabla:[]},LT=LD.mapa||[],TB=LD.tabla||[];
  const COL={ok:'#ffd43b',revisar:'#ff922b',sin_excel:'#74c0fc'};
  const PC={sembrado:['#1c7ed6','Sembrado'],p30:['#2f9e44','0 a 30 días después de la recolección'],p60:['#94d82d','31 a 60 días'],p90:['#fcc419','61 a 90 días'],p120:['#fd7e14','91 a 120 días'],p120m:['#e03131','Más de 120 días'],entregado:['#7e22ce','Entregado'],sin_fecha:['#868e96','Sin fecha de recolección'],nada:['#e9ecef','Sin registro en el seguimiento']};
  const SIC={s30:['#8b4513','Sembrado · 0 a 30 días'],s60:['#0b5d1e','31 a 60 días'],s90:['#2bff6e','61 a 90 días'],s110:['#ffe600','91 a 110 días'],s120:['#e03131','111 días en adelante'],no:['#adb5bd','Sin siembra registrada']};
  const cn=l=>l.concesion||'Sin concesión',CPAL=['#e03131','#1c7ed6','#2f9e44','#f08c00','#7048e8','#0c8599','#c2255c','#5c940d','#9c36b5','#e8590c','#495057','#d6336c'];
  const CC={};[...new Set(LT.map(cn))].filter(k=>k!=='Sin concesión').sort().forEach((k,i)=>CC[k]=[CPAL[i%CPAL.length],k]);CC['Sin concesión']=['#adb5bd','Sin concesión'];
  const sel0=$('lconc');if(sel0&&!sel0.dataset.ok&&LT.length){sel0.dataset.ok=1;$('lfin').innerHTML='<option value="">Todas las haciendas</option>'+[...new Set(TB.map(r=>r.hacienda))].sort().map(h=>'<option>'+h+'</option>').join('');$('lmest').innerHTML=$('lte').innerHTML;$('lsie').innerHTML='<option value="">Todas las siembras</option><option value="s30">Sembrado · 0 a 30 días</option><option value="s60">Sembrado · 31 a 60 días</option><option value="s90">Sembrado · 61 a 90 días</option><option value="s110">Sembrado · 91 a 110 días</option><option value="s120">Sembrado · 111 días o más</option><option value="no">Sin siembra registrada</option>';sel0.innerHTML='<option value="">Todas las concesiones</option>'+Object.keys(CC).map(k=>'<option>'+k+'</option>').join('')}
  const sc=x=>{if(!x||x.cat!=='sembrado')return 'no';const d=x.dias;return d==null?'no':d<=30?'s30':d<=60?'s60':d<=90?'s90':d<=110?'s110':'s120'};
  const cnt={};
  LT.forEach(l=>{
    const sg=l.seg&&l.seg.length?l.seg[0]:null;if(!pasa(l))return;let cat=sg?sg.cat:'nada';if(LMODO==='sie')cat=sc(sg);if(LMODO==='con')cat=cn(l);if(LMODO==='est'&&sg&&sg.entregado&&sg.cat!=='sembrado')cat='entregado';cnt[cat]=(cnt[cat]||0)+1;
    const T=LMODO==='sie'?SIC:LMODO==='con'?CC:PC,mapaEst=LMODO!=='ver',vacio=cat==='nada'||cat==='no';
    const c=mapaEst?T[cat][0]:(COL[l.estado]||COL.ok);
    const pg=L.polygon(l.polys,{color:mapaEst&&vacio?'#868e96':c,weight:mapaEst&&vacio?1.5:(LMODO==='sie'?3:2.5),fillColor:c,fillOpacity:mapaEst?(vacio?(LMODO==='sie'?.4:.12):(LMODO==='sie'?.9:.55)):.2});
    const dtxt=sg&&sg.dias!=null?(cat==='sembrado'?sg.dias+' d de edad':sg.dias+' d tras recolección'):null;
    pg.bindTooltip(l.lote+(sg&&sg.dias!=null&&!vacio?' · '+sg.dias+' d':''),{permanent:true,direction:'center',className:'lt'});
    const av=l.estado==='revisar'?'<br><b style="color:#d9480f">Revisar:</b> el área del Excel y la del dibujo difieren más de 20 %.':l.estado==='sin_excel'?'<br><b style="color:#1971c2">Este lote no está en el Excel de medidas</b> (no se inventa su área).':'';
    const ar=l.area_excel!=null?l.area_excel:(sg&&sg.area!=null?sg.area:null);
    const av2=l.estado==='revisar'?'<br><b style="color:#d9480f">Revisar:</b> el área del Excel y la del dibujo difieren más de 20 %.':'';
    let pop;
    if(LMODO==='ver')pop='<b style="font-size:15px">Lote '+l.lote+'</b><br><b>Hacienda:</b> '+l.hacienda+' <span style="color:#666">('+l.hacienda_fuente+')</span><br><b>Área (Excel):</b> '+(l.area_excel==null?'–':nf(l.area_excel,2)+' ha')+'<br><b>Área del dibujo:</b> '+(l.area_dibujo==null?'–':nf(l.area_dibujo,2)+' ha')+av;
    else{
      pop='<b style="font-size:15px">Lote '+l.lote+'</b><br><b>Área:</b> '+(ar==null?'–':nf(ar,2)+' ha')+'<br><b>Concesión:</b> '+cn(l);
      if(!sg)pop+='<br><span style="color:#666">Sin fila en el seguimiento.</span>';
      else{
        if(sg.obs)pop+='<br><b>Observación:</b> '+sg.obs;
        if(sg.cat==='sembrado'){pop+='<br><b>Siembra:</b> '+(sg.siembra||'–')+(sg.dias!=null?'<br><b>Edad (siembra + 8 días):</b> '+sg.dias+' días'+(sg.sin_emerg?' <span style="color:#666">(aún no cumple los 8 días)</span>':''):'');if((sg.filas||[]).length>1)pop+='<br><b>Siembras abiertas:</b><br>'+sg.filas.map(x=>x.siembra+' · '+(x.has==null?'–':nf(x.has,2)+' ha')+' · '+x.edad+' d').join('<br>')}
        else{
          pop+='<br><b>Estado preparación:</b> '+(sg.entregado?'Entregado':(sg.labores&&sg.labores.length?sg.labores.join(', '):(sg.estado_prep||'Tamo')));
          if(!sg.entregado)pop+='<br><b>Última labor:</b> '+(sg.ult_fecha?sg.ult_fecha+' <span style="color:#666">('+sg.ult_labor+')</span>':'sin labores');
          pop+='<br><b>Días:</b> '+(sg.dias!=null?sg.dias+(sg.entregado?' <span style="color:#666">(de la recolección a la entrega)</span>':' <span style="color:#666">(desde la recolección)</span>'):'–');
        }
        if((l.seg||[]).length>1)pop+='<div style="color:#d9480f;margin-top:4px">Este lote aparece '+l.seg.length+' veces en el seguimiento; se usa la primera fila.</div>';
      }
    }
    pg.bindPopup('<div style="font-size:13px;line-height:1.55;text-align:left">'+pop+'</div>',{maxWidth:300});
    pg.addTo(LCAPA);LPOLY[l.lote]=pg});
  const hs=[...new Set(TB.map(r=>r.hacienda))].sort();
  const tot=h=>{const x=TB.filter(r=>r.hacienda===h);return x.length+' lotes · '+nf(x.reduce((a,r)=>a+(r.area_ha||0),0),1)+' ha'};
  const TL=LMODO==='sie'?SIC:LMODO==='con'?CC:PC;
  const ha={};LT.forEach(l=>{if(!pasa(l))return;const sg=l.seg&&l.seg.length?l.seg[0]:null;let c=sg?sg.cat:'nada';if(LMODO==='sie')c=sc(sg);if(LMODO==='con')c=cn(l);if(LMODO==='est'&&sg&&sg.entregado&&sg.cat!=='sembrado')c='entregado';const a=l.area_excel!=null?l.area_excel:(sg&&sg.area!=null?sg.area:0);ha[c]=(ha[c]||0)+a});
  const nota=LMODO==='con'?'Concesión de cada lote según la hoja Consolidado de «Siembra y recolección» (la más frecuente en sus ciclos).':LMODO==='sie'?'Días desde la siembra hasta hoy.':'Días desde la recolección hasta hoy (cambian a diario); en lotes entregados, de la recolección a la entrega (fijos). Los lotes sembrados van en azul.';
  const nT=Object.values(cnt).reduce((a,b)=>a+b,0),aT=Object.values(ha).reduce((a,b)=>a+b,0),fl=[LF.h,LF.c,LF.e,LF.s&&$('lsie').selectedOptions[0].text,LF.q&&('lote «'+LF.q+'»')].filter(Boolean).join(' · ');
  $('lley').innerHTML=!LT.length?'':LMODO!=='ver'?'<h3>Convenciones</h3><div class=it style="background:#eef4fb;border-radius:8px;padding:6px 8px"><span><b style="font-size:17px">Área total: '+nf(aT,1)+' ha</b><small><b>'+nT+'</b> lotes'+(fl?' · Filtros: '+fl:' · sin filtros')+'</small></span></div>'+Object.keys(TL).filter(k=>cnt[k]).map(k=>'<div class=it><span class=chipl style="background:'+TL[k][0]+'"></span><span>'+TL[k][1]+'<small><b>'+cnt[k]+'</b> lotes · <b>'+nf(ha[k]||0,1)+'</b> ha</small></span></div>').join('')+(((LD.seg_sin_dibujo||[]).length)?'<div style="margin-top:6px"><b>Sin dibujo en el mapa:</b> '+LD.seg_sin_dibujo.join(', ')+'.</div>':''):'<h3>Convenciones</h3><div class=it><span class=chipl style="background:#ffd43b"></span>Excel y dibujo coinciden</div><div class=it><span class=chipl style="background:#ff922b"></span>Revisar (difieren &gt; 20 %)</div><div class=it><span class=chipl style="background:#74c0fc"></span>Sin medida en el Excel</div>';
  LMAP.getContainer().classList.toggle('sinlt',LMAP.getZoom()<14);
  if(LT.length&&!LFIT){LMAP.fitBounds(LCAPA.getBounds(),{padding:[40,40],maxZoom:17,animate:false});LFIT=true}
  LCAPA.eachLayer(l=>l.redraw&&l.redraw());
  // tabla de medidas
  const sel=$('lthac');if(sel&&!sel.dataset.ok){sel.dataset.ok=1;sel.innerHTML='<option value="">Todas las haciendas</option>'+hs.map(h=>'<option>'+h+'</option>').join('');sel.onchange=()=>setF('h',sel.value);$('lte').onchange=()=>setF('e',$('lte').value);$('lts').onchange=()=>setF('s',$('lts').value);{const cs=[...new Set(TB.map(r=>r.concesion||'Sin concesión'))].sort((a,b)=>a==='Sin concesión'?1:b==='Sin concesión'?-1:a.localeCompare(b));$('ltc').innerHTML='<option value="">Todas las concesiones</option>'+cs.map(k=>'<option>'+k+'</option>').join('');$('ltc').onchange=()=>setF('c',$('ltc').value)}$('ltq').oninput=()=>setF('q',$('ltq').value.trim())}
  pintaTabla()}
function estadoLote(r){const g=r.seg||null;return !g?'Sin registro':g.cat==='sembrado'?'Sembrado':g.entregado?'Entregado':(g.labores&&g.labores.length?'En proceso':(g.estado_prep||'Tamo'))}
function pintaTabla(){
  const TB=((D&&D.lotes)||{}).tabla||[],h=LF.h;
  const x=TB.filter(pasa);
  const base=TB.filter(r=>!h||r.hacienda===h),ha=a=>a.reduce((t,r)=>t+(r.area_ha||0),0),sa=x.filter(r=>r.area_ha==null).length;
  $('lcard').innerHTML='<div><b>'+nf(ha(x),1)+' ha</b><span>Área según los filtros'+(sa?' ('+sa+' sin área)':'')+'</span></div><div><b>'+x.length+'</b><span>Lotes</span></div><div><b>'+(ha(base)?nf(100*ha(x)/ha(base),1)+' %':'–')+'</b><span>del área de '+(h||'todas las fincas')+' ('+nf(ha(base),1)+' ha)</span></div>';
  const fila=r=>{const g=r.seg||null,sem=g&&g.cat==='sembrado';
    const est=estadoLote(r);
    const lab=!g?'–':sem?'–':(g.labores&&g.labores.length?g.labores.join(', '):'–');
    const ul=!g||sem||g.entregado?'–':(g.ult_fecha||'–');
    const d=!g||g.dias==null?'–':g.dias+(sem?' (edad)':g.entregado?' (a la entrega)':'');
    return `<tr class="${r.en_mapa?'go':''}" ${r.en_mapa?`onclick="irLote('${r.lote}')"`:''}><td><b>${r.lote}</b></td><td>${r.hacienda}</td><td>${nf(r.area_ha,2)}</td><td>${r.concesion||'Sin concesión'}</td><td>${est}</td><td>${lab}</td><td>${ul}</td><td>${g&&g.rec||'–'}</td><td>${d}</td><td>${g&&g.siembra||'–'}</td><td>${g&&g.obs||''}</td></tr>`};
  window.LEXP=x.map(r=>{const g=r.seg||null,sem=g&&g.cat==='sembrado';return [r.lote,r.hacienda,r.area_ha==null?'':r.area_ha,r.concesion||'Sin concesión',estadoLote(r),!g||sem?'':(g.labores||[]).join(', '),!g||sem||g.entregado?'':(g.ult_fecha||''),g&&g.rec||'',!g||g.dias==null?'':g.dias,g&&g.siembra||'',g&&g.obs||'']});
  $('lttab').innerHTML='<div class=meta style="margin:6px 0"><button id=lexp onclick="exportaLotes()">⬇ Exportar tabla filtrada (Excel/CSV)</button> <a id=larq href="Arqueo_lotes.xlsx" download style="display:inline-block;padding:4px 10px;border:1px solid #1f6fd1;border-radius:6px;background:#1f6fd1;color:#fff;text-decoration:none;font-size:13px">⬇ Descargar plantilla de arqueo</a> '+x.length+' lotes</div><table><thead><tr><th>Lote</th><th>Hacienda</th><th>Área (ha)</th><th>Concesión</th><th>Estado</th><th>Labores</th><th>Última labor</th><th>Recolección</th><th>Días</th><th>Siembra</th><th>Observación</th></tr></thead><tbody>'+x.map(fila).join('')+'</tbody></table>'}
function exportaLotes(){const H=['Lote','Hacienda','Área (ha)','Concesión','Estado','Labores','Última labor','Recolección','Días','Siembra','Observación'];
  const q=v=>{v=String(v==null?'':v);return /[";\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v};
  const fl=[LF.h&&'Hacienda: '+LF.h,LF.c&&'Concesión: '+LF.c,LF.e&&'Estado: '+LF.e,LF.s&&'Siembra: '+LF.s,LF.q&&'Búsqueda: '+LF.q].filter(Boolean);
  const csv='\ufeff'+[H].concat(window.LEXP||[]).map(r=>r.map(q).join(';')).join('\r\n')+'\r\n';
  const b=new Blob([csv],{type:'text/csv;charset=utf-8'}),a=document.createElement('a'),d=new Date().toISOString().slice(0,10);
  a.href=URL.createObjectURL(b);a.download='Lotes_filtrados_'+d+(fl.length?'_'+fl.join('_').replace(/[^\w\-ÁÉÍÓÚáéíóúñÑ]+/g,'-'):'')+'.csv';document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},500)}
function irLote(c){const pg=LPOLY[c];if(!pg||!LMAP)return;$('mlotes').scrollIntoView({behavior:'smooth',block:'center'});LMAP.fitBounds(pg.getBounds(),{padding:[60,60],maxZoom:17,animate:false});setTimeout(()=>pg.openPopup(),150)}
async function cargar(){try{const r=await fetch('datos.json?'+Date.now());D=await r.json();if(!F)F=D.fincas[0];render();try{renderMapa()}catch(e2){$('mapa').innerHTML='<p class=meta>Error al dibujar el mapa: '+e2.message+'</p>'}}catch(e){$('gen').textContent='No se pudo cargar datos.json'}}
cargar().then(()=>vista(location.hash==='#clima'?'clima':'lotes'));setInterval(cargar,300000);
</script></html>'''
