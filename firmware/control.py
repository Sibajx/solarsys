# control.py — Estrategias de pulsos de aire. Python puro (placa y PC).
#
# decidir() no toca hardware, red ni reloj: recibe las lecturas, los parámetros y la hora
# (segundos), y devuelve una Decision. La seguridad (seguridad.py) filtra la decisión después.
#
# lecturas: {"TH1": {"t": °C, "ha": g/kg}, "TH2": {...}, "TH3": {...}, ...}; valores None si
# el sensor no respondió. TH1 es siempre el aire exterior de referencia.

ESTRATEGIAS = ("testigo", "tiempo", "humedad", "exploracion", "manual")
EXTERIOR = "TH1"
MOTIVO_MANUAL = "manual"
MOTIVO_TOPE = "temperatura_alta"  # pulso para no pasar el tope de la fruta (arriba se oscurece y no se vende)
T_MAX_FRUTA_C = 55.0  # tope por omisión, el mismo del servidor (aprendizaje/bloques.py)
T_MIN_TOPE_C, T_MAX_TOPE_C = 30.0, 90.0  # rango válido del tope, igual que en el servidor
MARGEN_TOPE_C = 2.0  # se ventila desde tope − margen
MARGEN_MAX_C = 10.0
ESPERA_TOPE_S = 120  # espera máxima entre pulsos por tope (la de la estrategia si es menor)
ENFRIA_C = 3.0  # el pulso por tope se corta cuando la charola baja de tope − margen − esto


class Decision:
    def __init__(self, encender, motivo, dur_objetivo_s=None, params_usados=None):
        self.encender = encender
        self.motivo = motivo
        self.dur_objetivo_s = dur_objetivo_s  # solo al iniciar un pulso
        self.params_usados = params_usados  # solo al iniciar un pulso

    def __repr__(self):
        return "Decision(%s, %s)" % (self.encender, self.motivo)


class EstadoPulso:
    """Memoria mínima que las estrategias necesitan entre ciclos."""

    def __init__(self):
        self.en_pulso = False
        self.inicio_s = None
        self.t_inicio = None  # T interior al iniciar, para medir la caída
        self.dur_objetivo_s = None
        self.motivo = None
        self.params_usados = None
        self.ultimo_inicio_s = None
        self.ultimo_fin_s = None
        self.umbral_siguiente = None  # estrategia "exploracion"

    def iniciar(self, ahora_s, t_inicio, dur_objetivo_s, motivo, params_usados):
        self.en_pulso = True
        self.inicio_s = ahora_s
        self.t_inicio = t_inicio
        self.dur_objetivo_s = dur_objetivo_s
        self.motivo = motivo
        self.params_usados = params_usados or {}
        self.ultimo_inicio_s = ahora_s

    def terminar(self, ahora_s):
        """Cierra el pulso y devuelve su registro."""
        registro = {"inicio": self.inicio_s, "fin": ahora_s, "motivo": self.motivo,
                    "params_usados": self.params_usados}
        self.en_pulso = False
        self.inicio_s = None
        self.t_inicio = None
        self.dur_objetivo_s = None
        self.motivo = None
        self.params_usados = None
        self.ultimo_fin_s = ahora_s
        return registro


# ---------------- auxiliares ----------------
def _valor(lecturas, sensor, campo):
    d = lecturas.get(sensor)
    if not d:
        return None
    return d.get(campo)


def interior(lecturas, sensor_interior, campo):
    """Valor interior: de un sensor o el promedio de TH2 y TH3 disponibles."""
    if sensor_interior == "promedio":
        vals = [v for v in (_valor(lecturas, "TH2", campo), _valor(lecturas, "TH3", campo)) if v is not None]
        if not vals:
            return None
        return sum(vals) / len(vals)
    return _valor(lecturas, sensor_interior, campo)


def _num(params, clave, defecto):
    v = params.get(clave, defecto)
    if not isinstance(v, (int, float)) or isinstance(v, bool) or v != v:  # v != v: NaN
        return defecto
    return v


def preparar_exploracion(pulso, params, aleatorio):
    """Sortea el umbral del próximo pulso de la estrategia exploracion."""
    umin = _num(params, "umbral_min_g_kg", 1.0)
    umax = _num(params, "umbral_max_g_kg", umin)
    pulso.umbral_siguiente = round(umin + aleatorio.random() * (umax - umin), 2)


def _sortear_duracion(params, aleatorio):
    dmin = int(_num(params, "dur_min_s", 60))
    dmax = int(_num(params, "dur_max_s", dmin))
    if dmax <= dmin:
        return dmin
    return min(dmax, dmin + int(aleatorio.random() * (dmax - dmin + 1)))


# ---------------- pulso en curso ----------------
def _seguir_pulso(estrategia, params, lecturas, pulso, ahora_s):
    transcurrido = ahora_s - pulso.inicio_s
    if pulso.motivo == MOTIVO_MANUAL:
        if transcurrido >= pulso.dur_objetivo_s:
            return Decision(False, "fin_manual")
        return Decision(True, "en_pulso")
    if estrategia in ("testigo", "manual") or estrategia not in ESTRATEGIAS:
        return Decision(False, "cambio_estrategia")
    if transcurrido >= pulso.dur_objetivo_s:
        return Decision(False, "fin_duracion")
    if pulso.motivo == MOTIVO_TOPE:
        # no se corta por caída ni por falta de datos: enfriar es lo que busca; se corta al enfriar la charola
        tope, margen = _tope_y_margen(pulso.params_usados or params)
        t_cal = _charola_caliente(lecturas)[0]
        if t_cal is not None and t_cal < tope - margen - ENFRIA_C:
            return Decision(False, "enfriada")
        return Decision(True, "en_pulso")
    if estrategia in ("humedad", "exploracion"):
        t_int = interior(lecturas, params.get("sensor_interior", "TH3"), "t")
        if t_int is None or _valor(lecturas, EXTERIOR, "ha") is None:
            return Decision(False, "sin_datos")
        if pulso.t_inicio is not None and pulso.t_inicio - t_int > _num(params, "caida_max_c", 3.0):
            return Decision(False, "caida_temperatura")
    return Decision(True, "en_pulso")


# ---------------- inicio de pulso ----------------
def _tope_y_margen(params):
    """(tope, margen) válidos. Un tope ausente o fuera de [30, 90] °C usa T_MAX_FRUTA_C: la protección de la fruta
    nunca queda apagada en silencio (parámetros viejos, servidor sin corrida). Margen fuera de [0, 10] °C: 2."""
    tope = _num(params, "t_max_fruta_c", None)
    if tope is None or not T_MIN_TOPE_C <= tope <= T_MAX_TOPE_C:
        tope = T_MAX_FRUTA_C
    margen = _num(params, "margen_tope_c", None)
    if margen is None or not 0 <= margen <= MARGEN_MAX_C:
        margen = MARGEN_TOPE_C
    return tope, margen


# Constante (no parámetro) a propósito: el servidor repite la regla para sus alertas y una prueba exige que sean iguales
AVANCE_BAJA_TOPE = 0.5  # desde esta fracción del secado el tope baja hacia `t_max_fruta_fin_c`


def _numero(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v  # sin NaN


def tope_por_avance(params, avance, retenido=None):
    """(tope, extra) de la fruta en esta etapa del secado. Casi seca y caliente, la fruta se oscurece más fácil: con
    `t_max_fruta_fin_c` válido y el avance conocido (0 al empezar, 1 al terminar, medido con la báscula), el tope se
    queda en el inicial hasta la mitad del secado y de ahí baja en línea recta hasta el final. Sin avance (sin
    báscula) o con un final inválido (fuera de [30, 90] °C, NaN o mayor que el inicial): el inicial.
    `retenido`: el tope más bajo que ya alcanzó esta corrida (ciclo.py lo guarda). En la corrida el tope nunca vuelve
    a subir: si la báscula se pierde o se tara al final, justo cuando la fruta más se oscurece, se queda donde iba.
    Nunca sube del inicial ni baja del final. La misma regla está en el servidor (app/servicios/tope_fruta.py).
    `extra` deja en el pulso con qué se decidió (avance None = sin báscula)."""
    base = _tope_y_margen(params)[0]
    if params.get("t_max_fruta_fin_c") is None:
        return base, {}
    fin = _num(params, "t_max_fruta_fin_c", None)
    if fin is None or not T_MIN_TOPE_C <= fin <= T_MAX_TOPE_C or fin > base:
        return base, {"t_max_fruta_fin_invalido": True}
    extra = {"t_max_fruta_inicial_c": base, "t_max_fruta_fin_c": fin, "avance": None}
    tope = base
    if _numero(avance):
        a = min(1.0, max(0.0, avance))
        extra["avance"] = round(a, 3)
        if a > AVANCE_BAJA_TOPE:
            tope = round(base - (a - AVANCE_BAJA_TOPE) / (1 - AVANCE_BAJA_TOPE) * (base - fin), 1)
    if _numero(retenido):
        retenido = min(base, max(fin, retenido))
        extra["t_max_fruta_retenido_c"] = retenido
        tope = min(tope, retenido)
    return tope, extra


def _t_valida(lecturas, sensor):
    v = _valor(lecturas, sensor, "t")
    return v if isinstance(v, (int, float)) and v == v else None  # sin NaN


def _charola_caliente(lecturas):
    """(t, sensor) del sensor más caliente de las charolas (TH2, TH3; no el promedio), o (None, None)."""
    calientes = [(v, s) for v, s in ((_t_valida(lecturas, s), s) for s in ("TH2", "TH3")) if v is not None]
    return max(calientes) if calientes else (None, None)


def _por_tope(estrategia, params, lecturas, pulso, ahora_s, aleatorio, avance=None, tope_retenido=None):
    """Pulso si la charola más caliente llega al tope de la fruta (el de esta etapa del secado) menos el margen.
    None: manda la estrategia."""
    t_cal, sensor = _charola_caliente(lecturas)
    if t_cal is None:
        return None
    tope, extra = tope_por_avance(params, avance, tope_retenido)
    margen = _tope_y_margen(params)[1]
    if t_cal < tope - margen:
        return None
    t_ext = _t_valida(lecturas, EXTERIOR)
    if t_ext is not None and t_ext >= t_cal:
        return None  # el aire de afuera no enfría
    espera_s = ESPERA_TOPE_S
    if estrategia != "tiempo":
        espera_s = min(_num(params, "espera_min_min", 10) * 60, ESPERA_TOPE_S)
    if pulso.ultimo_fin_s is not None and 0 <= ahora_s - pulso.ultimo_fin_s < espera_s:
        return None
    if estrategia == "tiempo":
        dur = _num(params, "dur_s", 60)
    elif estrategia == "exploracion" and aleatorio is not None:
        dur = _sortear_duracion(params, aleatorio)
    else:
        dur = _num(params, "dur_max_s", 300)
    if dur <= 0:
        return None
    usados = {"t_max_fruta_c": tope, "margen_tope_c": margen, "dur_s": dur, "t_caliente": round(t_cal, 2),
              "sensor_caliente": sensor, "t_ext": t_ext if t_ext is None else round(t_ext, 2)}
    usados.update(extra)  # el pulso sigue con este tope (params_usados): no se recalcula a medio pulso
    return Decision(True, MOTIVO_TOPE, dur, usados)


def _por_tiempo(params, pulso, ahora_s):
    periodo_s = _num(params, "periodo_min", 30) * 60
    dur = _num(params, "dur_s", 60)
    ultimo = pulso.ultimo_inicio_s
    if ultimo is None or ultimo > ahora_s or ahora_s - ultimo >= periodo_s:
        return Decision(True, "periodo", dur, {"periodo_min": periodo_s // 60, "dur_s": dur})
    return Decision(False, "espera")


def _por_humedad(params, lecturas, pulso, ahora_s, umbral, dur_s, extra):
    sensor = params.get("sensor_interior", "TH3")
    ha_int = interior(lecturas, sensor, "ha")
    t_int = interior(lecturas, sensor, "t")
    ha_ext = _valor(lecturas, EXTERIOR, "ha")
    if ha_int is None or t_int is None or ha_ext is None:
        return Decision(False, "sin_datos")
    espera_s = _num(params, "espera_min_min", 10) * 60
    if pulso.ultimo_fin_s is not None and 0 <= ahora_s - pulso.ultimo_fin_s < espera_s:
        return Decision(False, "espera")
    if t_int < _num(params, "t_min_c", 35.0):
        return Decision(False, "temperatura_baja")
    if ha_int - ha_ext < umbral:
        return Decision(False, "diferencia_baja")
    usados = {"umbral_g_kg": umbral, "dur_s": dur_s, "sensor_interior": sensor,
              "ha_int": round(ha_int, 2), "ha_ext": round(ha_ext, 2)}
    usados.update(extra)
    return Decision(True, "humedad", dur_s, usados)


UMBRAL_FIN_MAX = 30.0  # g/kg, igual que el panel y el servidor


def umbral_por_avance(params, avance):
    """(umbral, extra) de la estrategia humedad. Con `umbral_fin_g_kg` > 0 y el avance del secado conocido (0 al
    empezar, 1 al terminar, medido con la báscula), el umbral va de `umbral_g_kg` a `umbral_fin_g_kg`: al final del
    secado el agua sale despacio de la fruta y cada pulso tira más calor que humedad (Hernández-Flores). El umbral
    nunca baja del inicial. `extra` deja en el pulso con qué se decidió (avance None = sin báscula)."""
    base = _num(params, "umbral_g_kg", 2.0)
    if "umbral_fin_g_kg" in params and _num(params, "umbral_fin_g_kg", None) is None:
        return base, {"umbral_fin_invalido": True}
    fin = _num(params, "umbral_fin_g_kg", 0)
    if fin <= 0:
        return base, {}
    fin = min(max(fin, base), UMBRAL_FIN_MAX)
    extra = {"umbral_base_g_kg": base, "umbral_fin_g_kg": fin, "avance": None}
    if avance is None:
        return base, extra
    a = min(1.0, max(0.0, avance))
    extra["avance"] = round(a, 3)
    return round(base + a * (fin - base), 2), extra


def decidir(estrategia, params, lecturas, pulso, ahora_s, aleatorio=None, avance=None, tope_retenido=None):
    """Decisión de la estrategia (antes de la seguridad). `avance`: fracción del secado hecha (o None).
    `tope_retenido`: el tope de la fruta más bajo que ya alcanzó la corrida (o None)."""
    if pulso.en_pulso:
        return _seguir_pulso(estrategia, params, lecturas, pulso, ahora_s)
    if estrategia not in ESTRATEGIAS:
        return Decision(False, "estrategia_desconocida")
    if estrategia == "testigo":
        return Decision(False, "testigo")
    if estrategia == "manual":
        return Decision(False, "manual_sin_pedido")
    d = _por_tope(estrategia, params, lecturas, pulso, ahora_s, aleatorio, avance, tope_retenido)
    if d is not None:
        return d
    if estrategia == "tiempo":
        return _por_tiempo(params, pulso, ahora_s)
    if estrategia == "humedad":
        umbral, extra = umbral_por_avance(params, avance)
        return _por_humedad(params, lecturas, pulso, ahora_s, umbral, _num(params, "dur_max_s", 300), extra)
    # exploracion
    if pulso.umbral_siguiente is None or aleatorio is None:
        return Decision(False, "sin_umbral")
    d = _por_humedad(params, lecturas, pulso, ahora_s, pulso.umbral_siguiente, 0, {"exploracion": True})
    if d.encender:
        dur = _sortear_duracion(params, aleatorio)
        d.dur_objetivo_s = dur
        d.params_usados["dur_s"] = dur
        d.motivo = "exploracion"
    return d
