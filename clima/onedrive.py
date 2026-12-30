"""Sincroniza archivos Excel desde OneDrive (Microsoft 365) con Microsoft Graph, sin enlaces públicos.

Autenticación de aplicación (client credentials). Secrets de GitHub que pone el usuario:
  MS_TENANT_ID, MS_CLIENT_ID, MS_CLIENT_SECRET   (registro de la aplicación en Microsoft Entra)
  MS_USUARIO                                       (correo/UPN dueño del OneDrive, p. ej. el de la cuenta de Office 365)
Rutas dentro de ese OneDrive (no son secretas; se pueden cambiar con variables de entorno):
  MS_RUTA_PRECIP       por defecto  Pajonales/Lotes_2027/Precipitaciones.xlsx
  MS_RUTA_SEGUIMIENTO  opcional,    p. ej. Pajonales/Lotes_2027/Seguimiento_Lotes.xlsx
Solo se reemplaza la copia del repositorio si el archivo nuevo se abre y trae las hojas esperadas.
Del seguimiento se guarda ÚNICAMENTE la hoja 'Datos' (el repositorio es público: nunca se publican otras hojas)."""
import io
import json
import os
from datetime import datetime, timezone
from urllib.parse import quote

import pandas as pd
import requests
from .config import DATOS

GRAPH = "https://graph.microsoft.com/v1.0"
VERSION_ESTADO = 10  # súbelo para forzar un reproceso (p. ej. al cambiar el orden de las columnas)
MARCA = DATOS / "onedrive_fuente.json"
ARCHIVOS = [  # (variable de ruta, ruta por defecto, destino, hojas obligatorias, hojas a conservar o None = todas)
    ("MS_RUTA_PRECIP", "Pajonales/Lotes_2027/Precipitaciones.xlsx", DATOS / "Precipitaciones.xlsx", {"Precipitacion", "Ubicaciones"}, None),
    ("MS_RUTA_SEGUIMIENTO", "Pajonales/Lotes_2027/Maquinaria/Estado_lotes.xlsx", DATOS / "Seguimiento_Lotes.xlsx", {"Datos"}, {"Datos"}),
]


def _token() -> str:
    t, c, s = (os.environ.get(k, "").strip() for k in ("MS_TENANT_ID", "MS_CLIENT_ID", "MS_CLIENT_SECRET"))
    r = requests.post(f"https://login.microsoftonline.com/{t}/oauth2/v2.0/token", timeout=60,
                      data={"grant_type": "client_credentials", "client_id": c, "client_secret": s,
                            "scope": "https://graph.microsoft.com/.default"})
    if r.status_code != 200:
        raise RuntimeError(f"Microsoft no entregó el token (HTTP {r.status_code}): revisa MS_TENANT_ID, MS_CLIENT_ID y MS_CLIENT_SECRET "
                           f"({r.json().get('error_description', '')[:160] if r.headers.get('content-type', '').startswith('application/json') else ''})")
    return r.json()["access_token"]


def _solo_hojas(contenido: bytes, conservar: set) -> bytes:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(contenido))
    for n in list(wb.sheetnames):
        if n not in conservar:
            del wb[n]
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _actualizar_estado(h: dict, usuario: str, marcas: dict) -> None:
    """Escribe en Estado_lotes.xlsx (OneDrive) las labores del Reporte_Diario_Maq.xlsx. Requiere Files.ReadWrite.All."""
    from . import estado_lotes
    rrep = (os.environ.get("MS_RUTA_REPORTE") or "Pajonales/Lotes_2027/Maquinaria/Reporte_Diario_Maq.xlsx").strip("/")
    rest = (os.environ.get("MS_RUTA_SEGUIMIENTO") or "Pajonales/Lotes_2027/Maquinaria/Estado_lotes.xlsx").strip("/")
    b = lambda r: f"{GRAPH}/users/{quote(usuario)}/drive/root:/{quote(r)}"
    mr = requests.get(b(rrep), headers=h, timeout=60)
    if mr.status_code != 200:
        raise RuntimeError(f"No se encontró el reporte «{rrep}» (HTTP {mr.status_code})")
    rsr = (os.environ.get("MS_RUTA_SIEMBRA") or "Pajonales/Lotes_2027/Siembra y recolección.xlsx").strip("/")
    msr = requests.get(b(rsr), headers=h, timeout=60)
    hu = lambda m: (m.json().get("file", {}).get("hashes", {}) or {}).get("quickXorHash") or m.json().get("eTag") if m.status_code == 200 else "sin-archivo"
    huella = f"{hu(mr)}|{hu(msr)}"
    prev = marcas.get("reporte_diario", {})
    if huella and huella == prev.get("huella") and prev.get("version") == VERSION_ESTADO:
        print("[estado_lotes] reporte y siembra/recolección sin cambios")
        return
    rep = requests.get(b(rrep) + ":/content", headers=h, timeout=300)
    me = requests.get(b(rest), headers=h, timeout=60)
    if rep.status_code != 200 or me.status_code != 200:
        raise RuntimeError(f"Descarga fallida (reporte HTTP {rep.status_code}, estado HTTP {me.status_code})")
    est = requests.get(b(rest) + ":/content", headers=h, timeout=120)
    labores, con, sin = estado_lotes.labores_por_lote(rep.content)
    cosechas, siembras = {}, {}
    if msr.status_code == 200:
        sr = requests.get(b(rsr) + ":/content", headers=h, timeout=300)
        if sr.status_code == 200:
            cosechas, siembras = estado_lotes.cosechas_y_siembras(sr.content)
            try:  # concesión por lote (columna oculta D del Consolidado): solo lote y concesión, sin datos de personal
                conc = estado_lotes.concesiones(sr.content)
                pd.DataFrame(sorted((k, v) for k, v in conc.items() if k not in estado_lotes.LOTES_RETIRADOS), columns=["lote", "concesion"]).to_csv(DATOS / "Concesiones_lotes.csv", index=False, encoding="utf-8")
                print(f"[estado_lotes] concesiones: {len(conc)} lotes")
            except Exception as e:  # noqa: BLE001
                print(f"[estado_lotes] AVISO: no se pudieron leer las concesiones: {e}")
            try:  # siembras abiertas (Consolidado: FECHA DE SIEMBRA + ESTADO DEL LOTE); la edad se calcula en el panel
                sa = estado_lotes.siembras_abiertas(sr.content)
                sa = sa[~sa["lote"].isin(estado_lotes.LOTES_RETIRADOS)]
                sa.to_csv(DATOS / "Siembras_abiertas.csv", index=False, encoding="utf-8")
                print(f"[estado_lotes] siembras abiertas: {len(sa)} filas, {sa['lote'].nunique()} lotes")
            except Exception as e:  # noqa: BLE001
                print(f"[estado_lotes] AVISO: no se pudieron leer las siembras abiertas: {e}")
            print(f"[estado_lotes] siembra y recolección: {len(cosechas)} lotes con tiquetes, {len(siembras)} con siembra")
        else:
            print(f"[estado_lotes] AVISO: no se pudo descargar «{rsr}» (HTTP {sr.status_code}); sin fechas de siembra/recolección")
    else:
        print(f"[estado_lotes] AVISO: no se encontró «{rsr}» (HTTP {msr.status_code}); sin fechas de siembra/recolección")
    nuevo, res = estado_lotes.aplicar(est.content, labores, cosechas, siembras)
    print(f"[estado_lotes] labores con lote {con}, sin lote {sin} (no asignadas); lotes en el reporte {len(labores)}; cambios {res['cambios']}; filas nuevas {res['nuevos']}; campañas cerradas {res['cerradas']}")
    if nuevo:
        carpeta, nombre = rest.rsplit("/", 1)
        w = requests.put(b(rest) + ":/content", headers={**h, "If-Match": me.json().get("eTag", "*")}, data=nuevo, timeout=120)
        if w.status_code not in (200, 201):
            raise RuntimeError(f"No se pudo escribir Estado_lotes (HTTP {w.status_code}: {w.text[:200]}). Si está abierto en Excel o lo editaron a la vez, se reintenta en 15 min")
        print("[estado_lotes] Estado_lotes.xlsx actualizado en OneDrive")
    marcas["reporte_diario"] = {"huella": huella, "version": VERSION_ESTADO, "procesado_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def sincronizar() -> bool:
    """True si se descargó alguna versión nueva (hay que reprocesar)."""
    usuario = os.environ.get("MS_USUARIO", "").strip()
    if not usuario:
        raise RuntimeError("Falta el Secret MS_USUARIO (correo dueño del OneDrive)")
    h = {"Authorization": f"Bearer {_token()}"}
    marcas = json.loads(MARCA.read_text()) if MARCA.exists() else {}
    hubo = False
    try:
        _actualizar_estado(h, usuario, marcas)
    except Exception as e:  # el panel sigue con lo que ya tenga; el error queda en el log
        print(f"[estado_lotes] ERROR, no se actualizó Estado_lotes: {e}")
    for var, defecto, destino, obligatorias, conservar in ARCHIVOS:
        ruta = (os.environ.get(var) or defecto).strip().strip("/")
        if not ruta:
            continue
        base = f"{GRAPH}/users/{quote(usuario)}/drive/root:/{quote(ruta)}"
        m = requests.get(base, headers=h, timeout=60)
        if m.status_code != 200:
            raise RuntimeError(f"OneDrive no devolvió «{ruta}» (HTTP {m.status_code}). ¿Ruta correcta y permiso Files.Read.All con consentimiento de administrador?")
        meta = m.json()
        huella = (meta.get("file", {}).get("hashes", {}) or {}).get("quickXorHash") or meta.get("eTag")
        if huella and huella == marcas.get(destino.name, {}).get("huella"):
            print(f"[onedrive] {destino.name}: sin cambios (modificado {meta.get('lastModifiedDateTime')})")
            continue
        r = requests.get(base + ":/content", headers=h, timeout=180)
        if r.status_code != 200 or len(r.content) < 5_000:
            raise RuntimeError(f"Descarga fallida de {ruta} (HTTP {r.status_code}, {len(r.content)} bytes)")
        hojas = set(pd.ExcelFile(io.BytesIO(r.content)).sheet_names)
        if not obligatorias <= hojas:
            raise RuntimeError(f"{destino.name} nuevo no trae las hojas {sorted(obligatorias - hojas)}: se conserva la copia anterior")
        datos = _solo_hojas(r.content, conservar) if conservar else r.content
        DATOS.mkdir(exist_ok=True)
        destino.write_bytes(datos)
        marcas[destino.name] = {"huella": huella, "modificado": meta.get("lastModifiedDateTime"),
                                "descargado_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        print(f"[onedrive] {destino.name} actualizado desde OneDrive (modificado {meta.get('lastModifiedDateTime')})")
        hubo = True
    MARCA.write_text(json.dumps(marcas, indent=1))
    return hubo
