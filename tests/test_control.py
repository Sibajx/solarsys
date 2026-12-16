import random

import pytest

import control as c

HUM = {"umbral_g_kg": 2.0, "t_min_c": 35.0, "caida_max_c": 3.0, "dur_max_s": 300,
       "espera_min_min": 10, "sensor_interior": "TH3"}


def lect(t_ext=25.0, ha_ext=10.0, t_int=45.0, ha_int=13.0, t2=None, ha2=None):
    return {
        "TH1": {"t": t_ext, "ha": ha_ext},
        "TH2": {"t": t2 if t2 is not None else t_int, "ha": ha2 if ha2 is not None else ha_int},
        "TH3": {"t": t_int, "ha": ha_int},
    }


def en_pulso(inicio=0, t_inicio=45.0, dur=300, motivo="humedad"):
    p = c.EstadoPulso()
    p.iniciar(inicio, t_inicio, dur, motivo, {})
    return p


# ---------- testigo y manual ----------
def test_testigo_nunca_enciende():
    d = c.decidir("testigo", {}, lect(ha_int=30.0), c.EstadoPulso(), 0)
    assert not d.encender and d.motivo == "testigo"


def test_manual_sin_pedido_no_enciende():
    assert not c.decidir("manual", {}, lect(), c.EstadoPulso(), 0).encender


def test_pulso_manual_en_curso_sigue_hasta_su_duracion_en_cualquier_estrategia():
    p = en_pulso(inicio=0, dur=60, motivo="manual")
    assert c.decidir("testigo", {}, lect(), p, 59).encender
    d = c.decidir("testigo", {}, lect(), p, 60)
    assert not d.encender and d.motivo == "fin_manual"


def test_estrategia_desconocida_no_enciende():
    d = c.decidir("inventada", {}, lect(), c.EstadoPulso(), 0)
    assert not d.encender and d.motivo == "estrategia_desconocida"


# ---------- tiempo ----------
def test_tiempo_primer_pulso_inmediato_y_luego_periodico():
    params = {"periodo_min": 30, "dur_s": 120}
    p = c.EstadoPulso()
    d = c.decidir("tiempo", params, lect(), p, 0)
    assert d.encender and d.motivo == "periodo" and d.dur_objetivo_s == 120
    p.iniciar(0, 45.0, 120, "periodo", {})
    assert c.decidir("tiempo", params, lect(), p, 119).encender
    assert c.decidir("tiempo", params, lect(), p, 120).motivo == "fin_duracion"
    p.terminar(120)
    assert not c.decidir("tiempo", params, lect(), p, 1799).encender
    assert c.decidir("tiempo", params, lect(), p, 1800).encender


# ---------- humedad ----------
def test_humedad_enciende_si_diferencia_suficiente():
    d = c.decidir("humedad", HUM, lect(ha_ext=10.0, ha_int=12.5), c.EstadoPulso(), 0)
    assert d.encender and d.motivo == "humedad" and d.dur_objetivo_s == 300
    assert d.params_usados["umbral_g_kg"] == 2.0


def test_humedad_no_enciende_con_diferencia_baja():
    d = c.decidir("humedad", HUM, lect(ha_ext=10.0, ha_int=11.9), c.EstadoPulso(), 0)
    assert not d.encender and d.motivo == "diferencia_baja"


def test_humedad_no_enciende_con_temperatura_baja():
    d = c.decidir("humedad", HUM, lect(t_int=34.0, ha_int=20.0), c.EstadoPulso(), 0)
    assert d.motivo == "temperatura_baja"


def test_humedad_respeta_espera_entre_pulsos():
    p = en_pulso(inicio=0)
    p.terminar(100)
    assert c.decidir("humedad", HUM, lect(ha_int=20.0), p, 100 + 599).motivo == "espera"
    assert c.decidir("humedad", HUM, lect(ha_int=20.0), p, 100 + 600).encender


def test_humedad_corta_por_caida_de_temperatura():
    p = en_pulso(t_inicio=45.0)
    assert c.decidir("humedad", HUM, lect(t_int=42.1), p, 60).encender
    d = c.decidir("humedad", HUM, lect(t_int=41.9), p, 60)
    assert not d.encender and d.motivo == "caida_temperatura"


def test_humedad_corta_por_duracion():
    p = en_pulso(dur=300)
    assert c.decidir("humedad", HUM, lect(), p, 300).motivo == "fin_duracion"


@pytest.mark.parametrize("roto", ["TH1", "TH3"])
def test_sin_datos_no_hay_pulso_automatico(roto):
    l = lect(ha_int=20.0)
    l[roto] = {"t": None, "ha": None}
    d = c.decidir("humedad", HUM, l, c.EstadoPulso(), 0)
    assert not d.encender and d.motivo == "sin_datos"


def test_sin_datos_durante_pulso_lo_corta():
    l = lect()
    l["TH3"] = {"t": None, "ha": None}
    assert c.decidir("humedad", HUM, l, en_pulso(), 30).motivo == "sin_datos"


def test_sensor_interior_promedio():
    params = dict(HUM, sensor_interior="promedio")
    l = lect(ha_ext=10.0, ha_int=13.0, ha2=11.0, t2=45.0)  # promedio 12.0 → diferencia 2.0
    assert c.decidir("humedad", params, l, c.EstadoPulso(), 0).encender


def test_promedio_usa_el_sensor_que_quede_si_uno_falla():
    params = dict(HUM, sensor_interior="promedio")
    l = lect(ha_ext=10.0, ha_int=13.0)
    l["TH2"] = {"t": None, "ha": None}
    assert c.decidir("humedad", params, l, c.EstadoPulso(), 0).encender


# ---------- exploración ----------
EXP = dict(HUM, umbral_min_g_kg=1.0, umbral_max_g_kg=3.0, dur_min_s=60, dur_max_s=300)


def test_exploracion_reproducible_con_semilla():
    def correr(semilla):
        rng = random.Random(semilla)
        p = c.EstadoPulso()
        c.preparar_exploracion(p, EXP, rng)
        return p.umbral_siguiente, c.decidir("exploracion", EXP, lect(ha_int=20.0), p, 0, rng)

    u1, d1 = correr(7)
    u2, d2 = correr(7)
    assert u1 == u2 and d1.dur_objetivo_s == d2.dur_objetivo_s
    assert 1.0 <= u1 <= 3.0
    assert 60 <= d1.dur_objetivo_s <= 300
    assert d1.params_usados["umbral_g_kg"] == u1
    assert d1.params_usados["dur_s"] == d1.dur_objetivo_s


def test_exploracion_usa_su_umbral_sorteado():
    p = c.EstadoPulso()
    p.umbral_siguiente = 2.5
    rng = random.Random(1)
    assert c.decidir("exploracion", EXP, lect(ha_ext=10.0, ha_int=12.4), p, 0, rng).motivo == "diferencia_baja"
    assert c.decidir("exploracion", EXP, lect(ha_ext=10.0, ha_int=12.6), p, 0, rng).encender


def test_exploracion_sin_umbral_preparado_no_enciende():
    d = c.decidir("exploracion", EXP, lect(ha_int=20.0), c.EstadoPulso(), 0, random.Random(1))
    assert not d.encender and d.motivo == "sin_umbral"


# ---------- EstadoPulso ----------
def test_estado_pulso_ciclo_de_vida():
    p = c.EstadoPulso()
    assert not p.en_pulso
    p.iniciar(10, 40.0, 120, "humedad", {"a": 1})
    assert p.en_pulso and p.inicio_s == 10
    r = p.terminar(70)
    assert r == {"inicio": 10, "fin": 70, "motivo": "humedad", "params_usados": {"a": 1}}
    assert not p.en_pulso and p.ultimo_fin_s == 70 and p.ultimo_inicio_s == 10


# ---------- umbral que sube con el avance del secado ----------
@pytest.mark.parametrize("params, avance, umbral", [
    (HUM, 0.5, 2.0),  # sin umbral final: fijo
    (dict(HUM, umbral_fin_g_kg=0), 0.5, 2.0),  # 0 = apagado
    (dict(HUM, umbral_fin_g_kg=4.0), None, 2.0),  # sin báscula: el de siempre
    (dict(HUM, umbral_fin_g_kg=4.0), 0.0, 2.0),
    (dict(HUM, umbral_fin_g_kg=4.0), 0.5, 3.0),
    (dict(HUM, umbral_fin_g_kg=4.0), 1.7, 4.0),  # más allá del final: el final
    (dict(HUM, umbral_fin_g_kg=4.0), -0.2, 2.0),
    (dict(HUM, umbral_fin_g_kg="4"), 0.5, 2.0),  # basura: apagado
    (dict(HUM, umbral_fin_g_kg=0.01), 1.0, 2.0),  # nunca baja del inicial
    (dict(HUM, umbral_fin_g_kg=1e9), 1.0, 30.0),  # tope
])
def test_umbral_por_avance(params, avance, umbral):
    assert c.umbral_por_avance(params, avance)[0] == umbral


def test_humedad_con_avance_usa_el_umbral_subido_y_lo_registra():
    p = dict(HUM, umbral_fin_g_kg=4.0)
    # diferencia de 3 g/kg: pasa el umbral inicial (2) pero no el de media corrida (3.5)
    assert c.decidir("humedad", p, lect(ha_int=13.0), c.EstadoPulso(), 0, avance=0.0).encender
    d = c.decidir("humedad", p, lect(ha_int=13.0), c.EstadoPulso(), 0, avance=0.75)
    assert not d.encender and d.motivo == "diferencia_baja"
    d = c.decidir("humedad", p, lect(ha_int=14.0), c.EstadoPulso(), 0, avance=0.75)
    assert d.encender and d.params_usados["umbral_g_kg"] == 3.5
    assert d.params_usados["umbral_base_g_kg"] == 2.0 and d.params_usados["avance"] == 0.75


def test_exploracion_no_usa_el_avance():
    p = c.EstadoPulso()
    p.umbral_siguiente = 2.0
    d = c.decidir("exploracion", dict(HUM, umbral_fin_g_kg=6.0), lect(ha_int=13.0), p, 0,
                  random.Random(1), avance=1.0)
    assert d.encender and d.params_usados["umbral_g_kg"] == 2.0


def test_umbral_final_deja_rastro_en_el_pulso():
    assert c.umbral_por_avance(dict(HUM, umbral_fin_g_kg="4"), 0.5)[1] == {"umbral_fin_invalido": True}
    assert c.umbral_por_avance(dict(HUM, umbral_fin_g_kg=4.0), None)[1] == {
        "umbral_base_g_kg": 2.0, "umbral_fin_g_kg": 4.0, "avance": None}  # activo pero sin báscula
    assert c.umbral_por_avance(HUM, 0.5)[1] == {}


def test_parametro_nan_usa_el_de_omision():
    assert c.umbral_por_avance(dict(HUM, umbral_g_kg=float("nan"), umbral_fin_g_kg=float("nan")), 0.5) == (
        2.0, {"umbral_fin_invalido": True})


# ---------- tope de temperatura de la fruta ----------
TOPE = {"t_max_fruta_c": 55.0}
NAN = float("nan")


@pytest.mark.parametrize("estrategia,params,dur", [
    ("tiempo", {"periodo_min": 30, "dur_s": 120}, 120),
    ("humedad", HUM, 300),
])
def test_tope_de_la_fruta_ventila_aunque_la_estrategia_no_lo_pida(estrategia, params, dur):
    p = c.EstadoPulso()
    p.ultimo_inicio_s = 0  # la estrategia tiempo todavía espera su período
    # sin diferencia de humedad, pero TH2 a 53,5 °C (tope 55 − margen 2 = 53)
    d = c.decidir(estrategia, dict(params, **TOPE), lect(ha_int=10.0, t_int=45.0, t2=53.5), p, 600)
    assert d.encender and d.motivo == "temperatura_alta" and d.dur_objetivo_s == dur
    u = d.params_usados
    assert u["t_max_fruta_c"] == 55.0 and u["margen_tope_c"] == 2.0 and u["dur_s"] == dur
    assert u["t_caliente"] == 53.5 and u["sensor_caliente"] == "TH2" and u["t_ext"] == 25.0


def test_tope_usa_el_sensor_mas_caliente_no_el_promedio():
    params = dict(HUM, sensor_interior="promedio", **TOPE)
    # promedio 49,5 °C, pero TH3 ya está a 53
    d = c.decidir("humedad", params, lect(ha_int=10.0, t_int=53.0, t2=46.0), c.EstadoPulso(), 0)
    assert d.encender and d.motivo == "temperatura_alta" and d.params_usados["sensor_caliente"] == "TH3"


def test_tope_bajo_el_umbral_sigue_la_estrategia():
    d = c.decidir("humedad", dict(HUM, **TOPE), lect(ha_int=10.0, t_int=52.9), c.EstadoPulso(), 0)
    assert not d.encender and d.motivo == "diferencia_baja"


@pytest.mark.parametrize("margen,usado", [(5.0, 5.0), (0, 0), (10, 10), (-1, 2.0), (11, 2.0), (NAN, 2.0),
                                          (True, 2.0), ("3", 2.0), (float("inf"), 2.0)])
def test_margen_del_tope_acotado(margen, usado):
    params = dict(HUM, t_max_fruta_c=55.0, margen_tope_c=margen)
    d = c.decidir("humedad", params, lect(ha_int=10.0, t_int=55.0), c.EstadoPulso(), 0)
    assert d.motivo == "temperatura_alta" and d.params_usados["margen_tope_c"] == usado


def test_tope_espera_como_mucho_dos_minutos_desde_el_ultimo_pulso():
    p = c.EstadoPulso()
    p.ultimo_fin_s = 0
    params = dict(HUM, **TOPE)  # la estrategia espera 10 min; el tope, 2
    assert not c.decidir("humedad", params, lect(ha_int=10.0, t_int=56.0), p, 119).encender
    assert c.decidir("humedad", params, lect(ha_int=10.0, t_int=56.0), p, 120).motivo == "temperatura_alta"


def test_tope_con_espera_cero_de_la_estrategia():
    p = c.EstadoPulso()
    p.ultimo_fin_s = 0
    params = dict(HUM, espera_min_min=0, **TOPE)
    assert c.decidir("humedad", params, lect(ha_int=10.0, t_int=56.0), p, 0).motivo == "temperatura_alta"


def test_tope_en_tiempo_no_depende_de_espera_min_min():
    p = c.EstadoPulso()
    p.ultimo_inicio_s = p.ultimo_fin_s = 0
    params = {"periodo_min": 30, "dur_s": 60, "espera_min_min": 60, **TOPE}
    assert not c.decidir("tiempo", params, lect(t_int=56.0), p, 119).encender
    assert c.decidir("tiempo", params, lect(t_int=56.0), p, 120).motivo == "temperatura_alta"


def test_tope_con_ultimo_fin_en_el_futuro_no_espera():
    """Un reloj que retrocedió (ajuste NTP) no deja la fruta sin protección."""
    p = c.EstadoPulso()
    p.ultimo_fin_s = 5000
    assert c.decidir("humedad", dict(HUM, **TOPE), lect(ha_int=10.0, t_int=56.0), p, 100).motivo == "temperatura_alta"


@pytest.mark.parametrize("tope", [None, "55", True, NAN, float("inf"), 29.9, 90.1])
def test_tope_ausente_o_invalido_usa_el_de_omision(tope):
    params = dict(HUM) if tope is None else dict(HUM, t_max_fruta_c=tope)
    d = c.decidir("humedad", params, lect(ha_int=10.0, t_int=53.0), c.EstadoPulso(), 0)
    assert d.motivo == "temperatura_alta" and d.params_usados["t_max_fruta_c"] == c.T_MAX_FRUTA_C == 55.0
    assert not c.decidir("humedad", params, lect(ha_int=10.0, t_int=52.9), c.EstadoPulso(), 0).encender


def test_tope_no_aplica_a_testigo_ni_manual():
    for e in ("testigo", "manual"):
        assert not c.decidir(e, TOPE, lect(t_int=70.0), c.EstadoPulso(), 0).encender


def test_tope_sin_lecturas_interiores_sigue_la_estrategia():
    lecturas = {"TH1": {"t": 25.0, "ha": 10.0}, "TH2": {"t": None, "ha": None}, "TH3": {"t": NAN, "ha": None}}
    d = c.decidir("humedad", dict(HUM, **TOPE), lecturas, c.EstadoPulso(), 0)
    assert not d.encender and d.motivo == "sin_datos"


def test_tope_ignora_lecturas_nan():
    d = c.decidir("humedad", dict(HUM, **TOPE), lect(ha_int=10.0, t_int=NAN, t2=54.0), c.EstadoPulso(), 0)
    assert d.motivo == "temperatura_alta" and d.params_usados["sensor_caliente"] == "TH2"
    d = c.decidir("humedad", dict(HUM, **TOPE), lect(t_ext=NAN, ha_int=10.0, t_int=54.0), c.EstadoPulso(), 0)
    assert d.motivo == "temperatura_alta" and d.params_usados["t_ext"] is None


def test_tope_no_ventila_si_afuera_esta_igual_o_mas_caliente():
    for t_ext in (54.0, 60.0):
        d = c.decidir("humedad", dict(HUM, **TOPE), lect(t_ext=t_ext, ha_int=10.0, t_int=54.0), c.EstadoPulso(), 0)
        assert not d.encender and d.motivo != "temperatura_alta"


@pytest.mark.parametrize("estrategia,params", [("tiempo", {"dur_s": 0}), ("humedad", dict(HUM, dur_max_s=0))])
def test_tope_sin_duracion_no_da_pulso(estrategia, params):
    p = c.EstadoPulso()
    p.ultimo_inicio_s = 0
    d = c.decidir(estrategia, dict(params, **TOPE), lect(ha_int=10.0, t_int=56.0), p, 60)
    assert d.motivo != "temperatura_alta"


def test_tope_en_exploracion_sortea_la_duracion():
    p = c.EstadoPulso()
    p.umbral_siguiente = 5.0
    params = dict(HUM, dur_min_s=60, dur_max_s=60, **TOPE)
    d = c.decidir("exploracion", params, lect(ha_int=10.0, t_int=54.0), p, 0, random.Random(1))
    assert d.encender and d.motivo == "temperatura_alta" and d.dur_objetivo_s == 60


def _pulso_tope(t_inicio=54.0):
    p = en_pulso(inicio=0, t_inicio=t_inicio, dur=300, motivo="temperatura_alta")
    p.params_usados = {"t_max_fruta_c": 55.0, "margen_tope_c": 2.0}
    return p


def test_pulso_por_temperatura_no_se_corta_por_caida_ni_sin_datos_solo_por_duracion():
    params = dict(HUM, **TOPE)
    p = _pulso_tope()
    d = c.decidir("humedad", params, lect(t_int=51.0), p, 100)  # cayó 3 °C largos: es lo que se busca
    assert d.encender and d.motivo == "en_pulso"
    sin_ext = lect(t_int=51.0)
    sin_ext["TH1"] = {"t": None, "ha": None}
    assert c.decidir("humedad", params, sin_ext, p, 100).encender
    assert c.decidir("humedad", params, lect(t_int=51.0), p, 300).motivo == "fin_duracion"


@pytest.mark.parametrize("estrategia", ["tiempo", "humedad"])
def test_pulso_por_temperatura_se_corta_al_enfriar_la_charola(estrategia):
    params = dict(HUM, **TOPE)
    p = _pulso_tope()
    assert c.decidir(estrategia, params, lect(t_int=50.0), p, 100).encender  # 55 − 2 − 3 = 50: aún no
    d = c.decidir(estrategia, params, lect(t_int=49.9), p, 110)
    assert not d.encender and d.motivo == "enfriada"


# ---------- tope que baja al final del secado ----------
FIN = dict(TOPE, t_max_fruta_fin_c=50.0)


@pytest.mark.parametrize("avance, tope", [
    (0.0, 55.0), (0.25, 55.0), (0.5, 55.0),  # hasta la mitad del secado, el tope inicial
    (0.75, 52.5), (1.0, 50.0),  # de ahí baja en línea recta hasta el final
    (None, 55.0), (NAN, 55.0), ("0.9", 55.0), (True, 55.0),  # sin avance (sin báscula): el inicial
    (-0.3, 55.0), (1.7, 50.0),  # fuera de 0–1 se acota: nunca sube del inicial ni baja del final
])
def test_tope_por_avance(avance, tope):
    assert c.tope_por_avance(FIN, avance)[0] == tope


@pytest.mark.parametrize("fin", [NAN, float("inf"), 29.9, 90.1, 55.1, "50", True])
def test_tope_final_invalido_se_ignora(fin):
    tope, extra = c.tope_por_avance(dict(TOPE, t_max_fruta_fin_c=fin), 1.0)
    assert tope == 55.0 and extra == {"t_max_fruta_fin_invalido": True}


def test_tope_final_ausente_o_igual():
    assert c.tope_por_avance(TOPE, 1.0) == (55.0, {})
    assert c.tope_por_avance(dict(TOPE, t_max_fruta_fin_c=None), 1.0) == (55.0, {})
    assert c.tope_por_avance(dict(TOPE, t_max_fruta_fin_c=55.0), 1.0)[0] == 55.0
    # el tope inicial inválido vale 55: el final se compara contra ese
    assert c.tope_por_avance({"t_max_fruta_c": 200, "t_max_fruta_fin_c": 50.0}, 1.0)[0] == 50.0
    assert c.tope_por_avance({"t_max_fruta_fin_c": 30.0}, 0.75)[0] == 42.5


def test_tope_final_deja_rastro():
    assert c.tope_por_avance(FIN, 0.75)[1] == {"t_max_fruta_inicial_c": 55.0, "t_max_fruta_fin_c": 50.0,
                                               "avance": 0.75}
    assert c.tope_por_avance(FIN, None)[1] == {"t_max_fruta_inicial_c": 55.0, "t_max_fruta_fin_c": 50.0,
                                               "avance": None}


def test_pulso_por_tope_usa_el_tope_de_la_etapa_y_lo_registra():
    params = dict(HUM, **FIN)
    calor = lect(ha_int=10.0, t_int=45.0, t2=51.0)  # tope de la etapa 52.5 − margen 2 = 50.5
    d = c.decidir("humedad", params, calor, c.EstadoPulso(), 600, avance=0.75)
    assert d.encender and d.motivo == "temperatura_alta"
    u = d.params_usados
    assert u["t_max_fruta_c"] == 52.5 and u["avance"] == 0.75
    assert u["t_max_fruta_inicial_c"] == 55.0 and u["t_max_fruta_fin_c"] == 50.0
    # sin báscula, o a la mitad del secado, el mismo calor todavía no pide aire
    assert c.decidir("humedad", params, calor, c.EstadoPulso(), 600).motivo != "temperatura_alta"
    assert c.decidir("humedad", params, calor, c.EstadoPulso(), 600, avance=0.5).motivo != "temperatura_alta"


def test_pulso_por_tope_de_la_etapa_se_corta_con_ese_tope():
    params = dict(HUM, **FIN)
    d = c.decidir("tiempo", params, lect(t_int=51.0), c.EstadoPulso(), 0, avance=1.0)  # tope 50 − 2 = 48
    assert d.motivo == "temperatura_alta" and d.params_usados["t_max_fruta_c"] == 50.0
    p = c.EstadoPulso()
    p.iniciar(0, 51.0, d.dur_objetivo_s, d.motivo, d.params_usados)
    assert c.decidir("tiempo", params, lect(t_int=45.0), p, 10, avance=1.0).encender  # 50 − 2 − 3 = 45: aún no
    assert c.decidir("tiempo", params, lect(t_int=44.9), p, 20, avance=1.0).motivo == "enfriada"


# ---------- el tope de la etapa nunca vuelve a subir en la corrida ----------
@pytest.mark.parametrize("avance, retenido, tope", [
    (None, 51.0, 51.0),  # se perdió la báscula: se queda en lo más bajo alcanzado
    (0.0, 51.0, 51.0),  # tras una tara el avance vuelve a 0: tampoco sube
    (0.9, 52.0, 51.0),  # el calculado ya es menor: manda el calculado
    (None, 40.0, 50.0),  # nunca baja del final
    (None, 70.0, 55.0),  # nunca sube del inicial
    (None, NAN, 55.0), (None, "51", 55.0), (None, True, 55.0),  # retenido inválido: no cuenta
])
def test_tope_retenido(avance, retenido, tope):
    assert c.tope_por_avance(FIN, avance, retenido)[0] == tope


def test_tope_retenido_sin_final_valido_no_cuenta():
    assert c.tope_por_avance(TOPE, None, 51.0) == (55.0, {})
    assert c.tope_por_avance(dict(TOPE, t_max_fruta_fin_c=60.0), None, 51.0)[0] == 55.0


def test_pulso_por_tope_usa_el_retenido_y_lo_registra():
    params = dict(HUM, **FIN)
    calor = lect(ha_int=10.0, t_int=45.0, t2=49.5)  # 51 − margen 2 = 49
    d = c.decidir("humedad", params, calor, c.EstadoPulso(), 600, avance=None, tope_retenido=51.0)
    assert d.motivo == "temperatura_alta" and d.params_usados["t_max_fruta_c"] == 51.0
    assert d.params_usados["t_max_fruta_retenido_c"] == 51.0 and d.params_usados["avance"] is None
