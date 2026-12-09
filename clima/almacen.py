"""Guarda en CSV sin duplicar (clave = columnas indicadas)."""
import pandas as pd
from .config import DATOS


def agregar(nombre: str, nuevo: pd.DataFrame, clave: list):
    if nuevo.empty:
        print(f"[{nombre}] sin filas nuevas")
        return
    DATOS.mkdir(exist_ok=True)
    ruta = DATOS / f"{nombre}.csv"
    nuevo = nuevo.astype(str)
    todo = pd.concat([pd.read_csv(ruta, dtype=str), nuevo], ignore_index=True) if ruta.exists() else nuevo
    todo = todo.drop_duplicates(subset=clave, keep="last")
    todo.to_csv(ruta, index=False)
    print(f"[{nombre}] {len(nuevo)} filas recibidas, {len(todo)} en total")
