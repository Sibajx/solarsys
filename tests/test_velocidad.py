import velocidad
from velocidad import Regulador, curva, duties, params_curva


def lect(t, sensor="TH2", repetida=False):
    d = {"t": t, "hr": None}
    if repetida:
        d["repetida"] = True
    return {"TH1": {"t": 22.0, "hr": None}, sensor: d, "TH3": {"t": 23.0, "hr": None}}


def test_curva_por_omision_en_los_puntos_del_profesor():
    p = params_curva({}, 35)
    assert curva(p, 18.0) == 35  # bajo lo normal: sigue girando al mínimo
    assert curva(p, 20.0) == 35
    assert curva(p, 26.0) == 35
    assert curva(p, 29.0) == 53  # mitad (52,5 redondea arriba) de la rampa 35 → 70
    assert curva(p, 32.0) == 70
    assert curva(p, 36.0) == 85  # mitad de 70 → 100
    assert curva(p, 40.0) == 100
    assert curva(p, 55.0) == 100


def test_duty_normal_nunca_baja_del_minimo_calibrado():
    p = params_curva({"vent_duty_normal": 10}, 35)
    assert p["vent_duty_normal"] == 35
    p = params_curva({"vent_duty_normal": 50}, 35)
    assert curva(p, 20.0) == 50


def test_parametros_editables():
    p = params_curva({"vent_t_normal_c": 24, "vent_t_alta_c": 30, "vent_t_max_c": 35, "vent_duty_alto": 60}, 30)
    assert curva(p, 24.0) == 30 and curva(p, 30.0) == 60 and curva(p, 35.0) == 100


def test_temperaturas_desordenadas_usan_la_curva_por_omision():
    p = params_curva({"vent_t_normal_c": 35, "vent_t_alta_c": 30}, 35)
    assert (p["vent_t_normal_c"], p["vent_t_alta_c"], p["vent_t_max_c"]) == (26.0, 32.0, 40.0)


def test_valores_raros_se_ignoran():
    p = params_curva({"vent_t_max_c": float("nan"), "vent_duty_alto": True, "vent_hist_c": 99}, 35)
    assert p["vent_t_max_c"] == 40.0 and p["vent_duty_alto"] == 70 and p["vent_hist_c"] == 0.5


def test_duty_alto_no_queda_bajo_el_normal():
    p = params_curva({"vent_duty_normal": 80, "vent_duty_alto": 60}, 35)
    assert p["vent_duty_alto"] == 80


def test_falla_del_sensor_de_control_es_100():
    r = Regulador(35, "TH2")
    assert r.base(lect(None), {}) == (100, "falla_sensor")
    assert r.base({}, {}) == (100, "falla_sensor")
    assert r.base(lect(float("nan")), {}) == (100, "falla_sensor")


def test_sensor_equivocado_es_falla_segura():
    r = Regulador(35, "TH9")
    assert r.base(lect(20.0), {}) == (100, "falla_sensor")


def test_valor_repetido_sigue_mandando():
    r = Regulador(35, "TH2")
    assert r.base(lect(20.0, repetida=True), {}) == (35, "curva")


def test_histeresis_al_bajar():
    r = Regulador(35, "TH2")
    assert r.base(lect(32.0), {})[0] == 70
    assert r.base(lect(31.7), {})[0] == 70  # bajó 0,3 °C: no se mueve
    assert r.base(lect(31.4), {})[0] == 67  # bajó más de 0,5: sigue la curva
    assert r.base(lect(31.6), {})[0] == 68  # al subir sigue al instante


def test_histeresis_editable():
    r = Regulador(35, "TH2")
    r.base(lect(32.0), {"vent_hist_c": 0})
    assert r.base(lect(31.9), {"vent_hist_c": 0})[0] < 70


def test_tras_una_falla_retoma_sin_histeresis():
    r = Regulador(35, "TH2")
    r.base(lect(40.0), {})
    r.base(lect(None), {})
    assert r.base(lect(26.0), {}) == (35, "curva")


def test_duties_combina_pulso_y_pausa():
    r = Regulador(35, "TH2")
    assert duties(r, lect(20.0), {}, "libre", None, False) == (35, 100, "curva")
    assert duties(r, lect(20.0), {}, "libre", None, True) == (35, 100, "pulso")
    assert duties(r, lect(20.0), {}, "corrida", 50, True) == (35, 50, "pulso")
    assert duties(r, lect(20.0), {}, "detenido", None, False) == (0, 100, "detenido")


def test_defectos_documentados():
    assert velocidad.DEFECTOS["vent_t_normal_c"] == 26.0 and velocidad.DEFECTOS["vent_t_max_c"] == 40.0


def test_pulso_nunca_bajo_el_minimo_calibrado():
    # un pulso al 5 % dejaría parado un ventilador que no arranca por debajo del 30 %
    r = Regulador(30, "TH2")
    assert duties(r, lect(20.0), {}, "libre", 5, True) == (30, 30, "pulso")
    assert duties(r, lect(20.0), {}, "libre", 60, True) == (30, 60, "pulso")
