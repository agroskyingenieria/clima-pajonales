"""Sincroniza data/Precipitaciones.xlsx desde Google Drive cuando el archivo cambia.

Credencial: Secret GDRIVE_SA_JSON (cuenta de servicio de Google; el archivo debe estar compartido con su correo
como Lector). Si no existe el Secret, no hace nada y se sigue usando la copia que está en el repositorio.
Detecta el cambio por la suma de verificación (md5) de Drive; solo reemplaza la copia si el archivo nuevo
se puede abrir y trae las hojas Precipitacion y Ubicaciones."""
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from .config import DATOS

ARCHIVO_ID = os.environ.get("DRIVE_PRECIP_ID", "1DQC_zV_BkyN333WviMaLJ2So-V7yO5kC")   # Precipitaciones.xlsx (no es secreto)
DESTINO = DATOS / "Precipitaciones.xlsx"
MARCA = DATOS / "precipitaciones_fuente.json"
API = "https://www.googleapis.com/drive/v3/files"
HOJAS = {"Precipitacion", "Ubicaciones"}


def _token(info: dict) -> str:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    cred = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    cred.refresh(Request())
    return cred.token


def sincronizar() -> bool:
    """True si se descargó una versión nueva (hay que reprocesar). Si hay credenciales de OneDrive (MS_CLIENT_ID) se usa OneDrive."""
    if os.environ.get("MS_CLIENT_ID", "").strip():
        from . import onedrive
        return onedrive.sincronizar()
    crudo = os.environ.get("GDRIVE_SA_JSON", "").strip()
    if not crudo:
        print("[drive] sin credencial GDRIVE_SA_JSON: se usa la copia del repositorio")
        return False
    h = {"Authorization": f"Bearer {_token(json.loads(crudo))}"}
    m = requests.get(f"{API}/{ARCHIVO_ID}", headers=h, timeout=60,
                     params={"fields": "name,modifiedTime,md5Checksum", "supportsAllDrives": "true"})
    if m.status_code != 200:
        raise RuntimeError(f"Drive no devolvió el archivo (HTTP {m.status_code}). "
                           "¿Está compartido con la cuenta de servicio como Lector?")
    meta = m.json()
    previo = json.loads(MARCA.read_text()) if MARCA.exists() else {}
    if meta.get("md5Checksum") and meta.get("md5Checksum") == previo.get("md5Checksum"):
        print(f"[drive] sin cambios (modificado {meta.get('modifiedTime')})")
        return False
    r = requests.get(f"{API}/{ARCHIVO_ID}", headers=h, params={"alt": "media", "supportsAllDrives": "true"}, timeout=180)
    if r.status_code != 200 or len(r.content) < 10_000:
        raise RuntimeError(f"Descarga fallida (HTTP {r.status_code}, {len(r.content)} bytes)")
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as t:
        t.write(r.content)
        tmp = Path(t.name)
    try:
        hojas = set(pd.ExcelFile(tmp).sheet_names)
        if not HOJAS <= hojas:
            raise RuntimeError(f"El archivo nuevo no trae las hojas {sorted(HOJAS - hojas)}: se conserva la copia anterior")
        DATOS.mkdir(exist_ok=True)
        DESTINO.write_bytes(r.content)
    finally:
        tmp.unlink(missing_ok=True)
    MARCA.write_text(json.dumps({"md5Checksum": meta.get("md5Checksum"), "modifiedTime": meta.get("modifiedTime"),
                                 "descargado_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, indent=1))
    print(f"[drive] Precipitaciones.xlsx actualizado desde Drive (modificado {meta.get('modifiedTime')})")
    return True
