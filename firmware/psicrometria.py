# psicrometria.py — Propiedades del aire húmedo a partir de T y HR.
# Python puro: corre igual en MicroPython (placa) y en CPython (pruebas en PC).
# Fórmula de Magnus (Alduchov y Eskridge, 1996), válida de −40 a 60 °C con error < 0,4 %.

import math

PRESION_ESTANDAR_KPA = 101.325  # nivel del mar
_A = 17.625
_B = 243.04  # °C
_E0 = 0.61094  # kPa
_EPSILON_G_KG = 621.97  # 1000 × (masa molar agua / masa molar aire seco)


def _recortar_hr(hr):
    if hr < 0.0:
        return 0.0
    if hr > 100.0:
        return 100.0
    return hr


def presion_saturacion_kpa(t_c):
    """Presión de vapor de saturación sobre agua líquida, en kPa."""
    if t_c is None:
        return None
    return _E0 * math.exp(_A * t_c / (t_c + _B))


def presion_vapor_kpa(t_c, hr):
    """Presión parcial del vapor de agua, en kPa. HR en % (se recorta a 0–100)."""
    if t_c is None or hr is None:
        return None
    return presion_saturacion_kpa(t_c) * _recortar_hr(hr) / 100.0


def humedad_absoluta_g_kg(t_c, hr, p_kpa=PRESION_ESTANDAR_KPA):
    """Razón de humedad: gramos de agua por kilogramo de aire seco.

    Devuelve None si falta un dato o si la presión de vapor no es menor que la total
    (condición físicamente imposible en el secador; indica una lectura errónea).
    """
    pv = presion_vapor_kpa(t_c, hr)
    if pv is None or pv >= p_kpa:
        return None
    return _EPSILON_G_KG * pv / (p_kpa - pv)


def punto_rocio_c(t_c, hr):
    """Temperatura de rocío en °C. None si falta un dato o la HR es 0."""
    if t_c is None or hr is None:
        return None
    hr = _recortar_hr(hr)
    if hr <= 0.0:
        return None
    g = math.log(hr / 100.0) + _A * t_c / (_B + t_c)
    return _B * g / (_A - g)
