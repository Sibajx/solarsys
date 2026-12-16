import pytest

import psicrometria as ps

NIVEL_MAR = 101.325
OAXACA = 84.0


def test_presion_saturacion_25c():
    # Tablas: 3.169 kPa a 25 °C
    assert ps.presion_saturacion_kpa(25.0) == pytest.approx(3.169, rel=0.01)


def test_humedad_absoluta_25c_50hr_nivel_mar():
    # Carta psicrométrica ASHRAE: 9.88 g/kg
    assert ps.humedad_absoluta_g_kg(25.0, 50.0, NIVEL_MAR) == pytest.approx(9.88, rel=0.01)


def test_humedad_absoluta_sube_con_altitud():
    mar = ps.humedad_absoluta_g_kg(25.0, 50.0, NIVEL_MAR)
    oax = ps.humedad_absoluta_g_kg(25.0, 50.0, OAXACA)
    assert oax == pytest.approx(11.96, rel=0.01)
    assert oax > mar


def test_humedad_absoluta_cero_con_hr_cero():
    assert ps.humedad_absoluta_g_kg(30.0, 0.0, OAXACA) == 0.0


def test_hr_fuera_de_rango_se_recorta():
    assert ps.humedad_absoluta_g_kg(30.0, 105.0, OAXACA) == ps.humedad_absoluta_g_kg(30.0, 100.0, OAXACA)
    assert ps.humedad_absoluta_g_kg(30.0, -3.0, OAXACA) == 0.0


def test_temperatura_bajo_cero():
    assert ps.humedad_absoluta_g_kg(-5.0, 80.0, OAXACA) == pytest.approx(2.5, rel=0.05)


@pytest.mark.parametrize("t,hr", [(None, 50.0), (25.0, None), (None, None)])
def test_datos_faltantes_devuelven_none(t, hr):
    assert ps.humedad_absoluta_g_kg(t, hr, OAXACA) is None
    assert ps.presion_vapor_kpa(t, hr) is None
    assert ps.punto_rocio_c(t, hr) is None


def test_presion_vapor_igual_o_mayor_que_la_total_es_invalida():
    # 100 °C saturado a 84 kPa: el vapor supera la presión total
    assert ps.humedad_absoluta_g_kg(100.0, 100.0, OAXACA) is None


def test_punto_rocio():
    assert ps.punto_rocio_c(25.0, 50.0) == pytest.approx(13.86, abs=0.1)
    assert ps.punto_rocio_c(20.0, 100.0) == pytest.approx(20.0, abs=0.01)
    assert ps.punto_rocio_c(20.0, 0.0) is None
