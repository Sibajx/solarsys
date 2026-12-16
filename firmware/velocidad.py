# velocidad.py — Velocidad del ventilador por temperatura (placa con PWM, secador-2). Python puro (placa y PC).
#
# Curva proporcional por tramos sobre la sonda de control (config.VENT_SENSOR):
#   ≤ t_normal (26 °C)       duty_normal (el mínimo calibrado: nunca se para)
#   t_normal → t_alta (32)   rampa a duty_alto (70 %)
#   t_alta → t_max (40)      rampa a 100 %
#   ≥ t_max                  100 %
# Sin lectura de la sonda de control: 100 % (falla segura). Al bajar, histéresis de vent_hist_c para no oscilar.
# Los umbrales llegan en los parámetros del secador (claves vent_*); config.py solo trae el mínimo calibrado.
# Diseño: docs/superpowers/specs/2026-12-14-ventilador-pwm-secador2-design.md

DEFECTOS = {"vent_t_normal_c": 26.0, "vent_t_alta_c": 32.0, "vent_t_max_c": 40.0,
            "vent_duty_normal": None, "vent_duty_alto": 70, "vent_hist_c": 0.5}
T_MIN_C, T_MAX_C = 0.0, 90.0
HIST_MAX_C = 5.0


def _numero(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"),
                                                                                           float("-inf"))


def _en(v, lo, hi):
    return v if _numero(v) and lo <= v <= hi else None


def _redondo(x):
    return int(x + 0.5)  # igual en la placa y en la PC (round() de Python redondea al par)


def params_curva(valores, duty_min):
    """Parámetros de la curva ya válidos: lo que falte o esté fuera de rango toma el valor por omisión."""
    valores = valores or {}
    duty_min = max(0, min(100, int(duty_min)))
    p = {}
    for k in ("vent_t_normal_c", "vent_t_alta_c", "vent_t_max_c"):
        v = _en(valores.get(k), T_MIN_C, T_MAX_C)
        p[k] = float(v) if v is not None else DEFECTOS[k]
    if not p["vent_t_normal_c"] < p["vent_t_alta_c"] < p["vent_t_max_c"]:
        for k in ("vent_t_normal_c", "vent_t_alta_c", "vent_t_max_c"):
            p[k] = DEFECTOS[k]
    normal = _en(valores.get("vent_duty_normal"), 0, 100)
    p["vent_duty_normal"] = max(duty_min, int(normal) if normal is not None else duty_min)
    alto = _en(valores.get("vent_duty_alto"), 0, 100)
    p["vent_duty_alto"] = max(p["vent_duty_normal"], int(alto) if alto is not None else DEFECTOS["vent_duty_alto"])
    hist = _en(valores.get("vent_hist_c"), 0, HIST_MAX_C)
    p["vent_hist_c"] = float(hist) if hist is not None else DEFECTOS["vent_hist_c"]
    return p


def curva(p, t):
    """Duty (0–100) para la temperatura t con los parámetros p de params_curva()."""
    tn, ta, tm = p["vent_t_normal_c"], p["vent_t_alta_c"], p["vent_t_max_c"]
    dn, da = p["vent_duty_normal"], p["vent_duty_alto"]
    if t <= tn:
        return dn
    if t < ta:
        return _redondo(dn + (t - tn) / (ta - tn) * (da - dn))
    if t < tm:
        return _redondo(da + (t - ta) / (tm - ta) * (100 - da))
    return 100


class Regulador:
    def __init__(self, duty_min, sensor):
        self.duty_min = duty_min
        self.sensor = sensor
        self.t_usada = None  # la temperatura con la que se calculó la curva (histéresis)

    def base(self, crudas, valores):
        """(duty, motivo) de la ventilación de fondo según la sonda de control."""
        d = (crudas or {}).get(self.sensor) or {}
        t = d.get("t")
        if not _numero(t):
            self.t_usada = None
            return 100, "falla_sensor"
        p = params_curva(valores, self.duty_min)
        if self.t_usada is None or t > self.t_usada or t < self.t_usada - p["vent_hist_c"]:
            self.t_usada = t
        return curva(p, self.t_usada), "curva"


def duties(regulador, crudas, valores, modo, duty_pulso, en_pulso):
    """(duty de fondo, duty del pulso, motivo). En pausa el fondo es 0 (ventilador apagado); un pulso sin duty
    pedido va al 100 % y uno pedido nunca baja del mínimo calibrado (el ventilador se pararía)."""
    pulso = 100 if duty_pulso is None else max(regulador.duty_min, duty_pulso)
    if modo == "detenido":
        regulador.t_usada = None
        return 0, pulso, "detenido"
    base, motivo = regulador.base(crudas, valores)
    return base, pulso, ("pulso" if en_pulso else motivo)
