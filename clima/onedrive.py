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
MARCA = DATOS / "onedrive_fuente.json"
ARCHIVOS = [  # (variable de ruta, ruta por defecto, destino, hojas obligatorias, hojas a conservar o None = todas)
    ("MS_RUTA_PRECIP", "Pajonales/Lotes_2027/Precipitaciones.xlsx", DATOS / "Precipitaciones.xlsx", {"Precipitacion", "Ubicaciones"}, None),
    ("MS_RUTA_SEGUIMIENTO", "", DATOS / "Seguimiento_Lotes.xlsx", {"Datos"}, {"Datos"}),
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


def sincronizar() -> bool:
    """True si se descargó alguna versión nueva (hay que reprocesar)."""
    usuario = os.environ.get("MS_USUARIO", "").strip()
    if not usuario:
        raise RuntimeError("Falta el Secret MS_USUARIO (correo dueño del OneDrive)")
    h = {"Authorization": f"Bearer {_token()}"}
    marcas = json.loads(MARCA.read_text()) if MARCA.exists() else {}
    hubo = False
    for var, defecto, destino, obligatorias, conservar in ARCHIVOS:
        ruta = os.environ.get(var, defecto).strip().strip("/")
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
