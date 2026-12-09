import numpy as np
from clima.ensemble import totales_diarios, resumen
from clima.metno import lluvia_diaria


def _hourly(miembros):
    tiempos = [f"2026-12-10T{h:02d}:00" for h in range(24)] + [f"2026-12-11T{h:02d}:00" for h in range(24)]
    d = {"time": tiempos}
    for i, mm_dia in enumerate(miembros):
        d["precipitation" if i == 0 else f"precipitation_member{i:02d}"] = (
            [mm_dia / 24] * 24 + [0.0] * 24)
    return d


def test_totales_y_probabilidad():
    t = totales_diarios(_hourly([0, 2, 6, 12, 25]))
    assert np.allclose(sorted(t["2026-12-10"]), [0, 2, 6, 12, 25])
    r = resumen(t["2026-12-10"])
    assert r["prob_ge_1mm_pct"] == 80.0 and r["prob_ge_5mm_pct"] == 60.0
    assert r["prob_ge_10mm_pct"] == 40.0 and r["prob_ge_20mm_pct"] == 20.0


def test_dia_incompleto_se_descarta():
    h = {"time": [f"2026-12-10T{x:02d}:00" for x in range(10)], "precipitation": [1.0] * 10}
    assert totales_diarios(h) == {}


def test_hora_sin_dato_no_es_cero():
    h = _hourly([24])
    h["precipitation"][0:6] = [None] * 6  # 18 h con dato < 20 -> día descartado
    assert "2026-12-10" not in totales_diarios(h)


def test_metno_dia_local():
    serie = [{"time": "2026-12-10T04:00:00Z", "data": {"next_1_hours": {"details": {"precipitation_amount": 2.0}}}},
             {"time": "2026-12-10T06:00:00Z", "data": {"next_1_hours": {"details": {"precipitation_amount": 1.0}}}}]
    # 04:00Z = 23:00 del 9-dic local; 06:00Z = 01:00 del 10-dic local
    assert lluvia_diaria(serie) == {"2026-12-09": 2.0, "2026-12-10": 1.0}


def test_pluviometros_dudosa_y_reglas():
    import pandas as pd
    from clima.pluviometros import marcar_dudosas, lluvia_finca_diaria
    ub = pd.DataFrame({"Latitud": [4.7500, 4.7510, 4.7520, 4.7530], "Longitud": [-74.83] * 4},
                      index=["A", "B", "C", "D"])
    f = pd.Timestamp("2026-10-01")
    d = pd.DataFrame({"fecha": [f] * 4, "pluviometro": list("ABCD"), "finca": "Pajonales",
                      "estado": "LECTURA", "mm": [0.0, 20.0, 15.0, 30.0]})
    r = marcar_dudosas(d, ub)
    assert r.loc[r.pluviometro == "A", "estado"].iloc[0] == "DUDOSA"
    assert (r[r.pluviometro != "A"].estado == "LECTURA").all()
    # día sin fila = 0; fila con todo dudoso = sin dato
    d2 = pd.concat([r[r.pluviometro == "A"], pd.DataFrame({"fecha": [pd.Timestamp("2026-10-03")], "pluviometro": ["A"],
                    "finca": "Pajonales", "estado": "LECTURA", "mm": [5.0], "dudosa_por": ""})])
    out = lluvia_finca_diaria(d2)
    p = out[out.finca == "Pajonales"].set_index("fecha")
    assert pd.isna(p.loc["2026-10-01", "mm_promedio"]) and p.loc["2026-10-02", "mm_promedio"] == 0.0
