"""Uso:  python run.py pluviometros | climatologia | calibracion | pronostico | drive | sincronizar | davis | wl_estaciones | ideam | estaciones | verificacion | panel | dashboard | todo"""
import sys
import traceback
import pandas as pd
from clima import drive, mapa, ensemble, metno, weatherlink, ideam, panel, dashboard, calibracion, climatologia, pluviometros, verificacion, estaciones
from clima.almacen import agregar
from clima.config import DATOS


def t_pronostico():
    # Instantánea histórica (se agrega, no se borra): sirve luego para medir la precisión.
    agregar("ensemble_historico", ensemble.correr(), ["generado_utc", "finca", "modelo", "fecha"])
    agregar("metno_historico", metno.correr(), ["generado_utc", "finca", "fecha"])


def t_davis():
    """La estación principal (El Triunfo) sigue en davis_actual; cada estación adicional de la cuenta va en davis_<id>.
    Deja data/davis_estado.csv con el resultado por estación (sin llaves) para saber por qué falla una."""
    from clima.config import WL_STATION_ID
    est = []
    agregar("davis_actual", weatherlink.correr(), ["ts_utc", "estacion", "lsid", "campo"])
    est.append({"estacion": str(WL_STATION_ID), "resultado": "ok", "detalle": ""})
    try:
        otras = [i for i, _ in weatherlink.ids_estaciones() if i != str(WL_STATION_ID)]
    except Exception as e:  # noqa: BLE001
        print(f"[davis] no se pudo listar estaciones: {str(e)[:150]}")
        est.append({"estacion": "lista", "resultado": "error", "detalle": str(e)[:160]})
        otras = []
    for i in otras:
        try:
            df = weatherlink.correr(i)
            if df.empty:
                est.append({"estacion": i, "resultado": "sin_datos", "detalle": "la API no devolvió sensores"})
                continue
            agregar(f"davis_{i}", df, ["ts_utc", "estacion", "lsid", "campo"])
            est.append({"estacion": i, "resultado": "ok", "detalle": ""})
        except Exception as e:  # noqa: BLE001
            print(f"[davis] estación {i}: {str(e)[:150]}")
            est.append({"estacion": i, "resultado": "error", "detalle": str(e)[:160]})
    pd.DataFrame(est).assign(revisado_utc=pd.Timestamp.now("UTC").strftime("%Y-%m-%dT%H:%MZ")).to_csv(DATOS / "davis_estado.csv", index=False)


def t_wl_estaciones():
    d, estado = weatherlink.listar_estaciones()
    d.to_csv(DATOS / "weatherlink_estaciones.csv", index=False)   # siempre: refleja las llaves de HOY
    estado.insert(0, "revisado_utc", pd.Timestamp.now("UTC").strftime("%Y-%m-%dT%H:%MZ"))
    estado.to_csv(DATOS / "weatherlink_estado.csv", index=False)


def t_sincronizar():
    """Rutina rápida (cada 15 min): si el Excel de Drive cambió, lo baja y reprocesa solo lo que depende de él."""
    if drive.sincronizar():
        for n in ("pluviometros", "climatologia", "calibracion_auto", "verificacion", "panel", "dashboard"):
            TAREAS[n]()


def t_ideam():
    agregar("ideam_horario", ideam.correr(), ["fecha_local", "estacion", "variable"])
    agregar("ideam_precip_10min", ideam.correr_precip(), ["fecha_local", "estacion"])


TAREAS = {"drive": drive.sincronizar, "sincronizar": t_sincronizar, "pluviometros": pluviometros.correr, "pronostico": t_pronostico, "davis": t_davis, "wl_estaciones": t_wl_estaciones, "ideam": t_ideam, "estaciones": estaciones.correr, "verificacion": verificacion.correr, "climatologia": climatologia.correr, "calibracion": calibracion.correr, "calibracion_auto": lambda: calibracion.correr(forzar=False), "panel": panel.construir, "dashboard": dashboard.construir}

if __name__ == "__main__":
    pedido = sys.argv[1] if len(sys.argv) > 1 else "todo"
    nombres = ["drive", "pluviometros", "climatologia", "calibracion_auto", "pronostico", "davis", "wl_estaciones", "ideam", "estaciones", "verificacion", "panel", "dashboard"] if pedido == "todo" else [pedido]
    fallos = 0
    for n in nombres:
        try:
            TAREAS[n]()
        except Exception:  # una fuente caída no debe tumbar las demás
            fallos += 1
            print(f"[{n}] ERROR:\n{traceback.format_exc(limit=2)}")
    sys.exit(1 if fallos == len(nombres) else 0)
