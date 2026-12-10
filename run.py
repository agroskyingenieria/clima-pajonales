"""Uso:  python run.py pluviometros | climatologia | calibracion | pronostico | davis | wl_estaciones | ideam | estaciones | verificacion | panel | dashboard | todo"""
import sys
import traceback
from clima import ensemble, metno, weatherlink, ideam, panel, dashboard, calibracion, climatologia, pluviometros, verificacion, estaciones
from clima.almacen import agregar
from clima.config import DATOS


def t_pronostico():
    # Instantánea histórica (se agrega, no se borra): sirve luego para medir la precisión.
    agregar("ensemble_historico", ensemble.correr(), ["generado_utc", "finca", "modelo", "fecha"])
    agregar("metno_historico", metno.correr(), ["generado_utc", "finca", "fecha"])


def t_davis():
    agregar("davis_actual", weatherlink.correr(), ["ts_utc", "estacion", "lsid", "campo"])


def t_wl_estaciones():
    d = weatherlink.listar_estaciones()
    if not d.empty:
        d.to_csv(DATOS / "weatherlink_estaciones.csv", index=False)


def t_ideam():
    agregar("ideam_horario", ideam.correr(), ["fecha_local", "estacion", "variable"])
    agregar("ideam_precip_10min", ideam.correr_precip(), ["fecha_local", "estacion"])


TAREAS = {"pluviometros": pluviometros.correr, "pronostico": t_pronostico, "davis": t_davis, "wl_estaciones": t_wl_estaciones, "ideam": t_ideam, "estaciones": estaciones.correr, "verificacion": verificacion.correr, "climatologia": climatologia.correr, "calibracion": calibracion.correr, "calibracion_auto": lambda: calibracion.correr(forzar=False), "panel": panel.construir, "dashboard": dashboard.construir}

if __name__ == "__main__":
    pedido = sys.argv[1] if len(sys.argv) > 1 else "todo"
    nombres = ["pluviometros", "climatologia", "calibracion_auto", "pronostico", "davis", "wl_estaciones", "ideam", "estaciones", "verificacion", "panel", "dashboard"] if pedido == "todo" else [pedido]
    fallos = 0
    for n in nombres:
        try:
            TAREAS[n]()
        except Exception:  # una fuente caída no debe tumbar las demás
            fallos += 1
            print(f"[{n}] ERROR:\n{traceback.format_exc(limit=2)}")
    sys.exit(1 if fallos == len(nombres) else 0)
