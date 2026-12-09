import time
import requests
from .config import USER_AGENT


def pedir(url, params=None, headers=None, intentos=3, espera=3, timeout=60):
    """GET con reintentos. Lanza excepción con el cuerpo (recortado) si falla."""
    h = {"User-Agent": USER_AGENT}
    if headers:
        h.update(headers)
    ultimo = None
    for i in range(intentos):
        try:
            r = requests.get(url, params=params, headers=h, timeout=timeout)
            if r.status_code == 200:
                return r
            ultimo = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code in (400, 401, 403, 404):
                break  # reintentar no ayuda
        except requests.RequestException as e:
            ultimo = str(e)
        time.sleep(espera * (i + 1))
    raise RuntimeError(f"Fallo al consultar {url.split('?')[0]}: {ultimo}")
