// Curva del ventilador de velocidad variable (secador-2, firmware ≥ 1.8.0). La misma regla que velocidad.py de la
// placa y la validación de esquemas.errores_vent del servidor.

export interface CampoVent {
  clave: string;
  nombre: string;
  unidad: string;
  min: number;
  max: number;
  paso: number;
}

export const CAMPOS_VENT: CampoVent[] = [
  { clave: "vent_t_normal_c", nombre: "Normal hasta", unidad: "°C", min: 0, max: 90, paso: 0.5 },
  { clave: "vent_t_alta_c", nombre: "Alta desde", unidad: "°C", min: 0, max: 90, paso: 0.5 },
  { clave: "vent_t_max_c", nombre: "Al 100 % desde", unidad: "°C", min: 0, max: 90, paso: 0.5 },
  { clave: "vent_duty_normal", nombre: "Velocidad normal", unidad: "%", min: 0, max: 100, paso: 1 },
  { clave: "vent_duty_alto", nombre: "Velocidad al entrar en alta", unidad: "%", min: 0, max: 100, paso: 1 },
  { clave: "vent_hist_c", nombre: "Histéresis al bajar", unidad: "°C", min: 0, max: 5, paso: 0.1 },
];

export type ValoresVent = Record<string, number | "">;

/** Valores por omisión; la velocidad normal es el mínimo calibrado de la placa (VENT_DUTY_MIN). */
export function ventPorOmision(dutyMin: number | null | undefined): ValoresVent {
  return {
    vent_t_normal_c: 26,
    vent_t_alta_c: 32,
    vent_t_max_c: 40,
    vent_duty_normal: dutyMin ?? 30,
    vent_duty_alto: 70,
    vent_hist_c: 0.5,
  };
}

/** Solo las claves vent_* de unos parámetros guardados. */
export function soloVent(valores: Record<string, number | string> | null | undefined): Record<string, number> {
  const r: Record<string, number> = {};
  for (const [k, v] of Object.entries(valores ?? {})) if (k.startsWith("vent_") && typeof v === "number") r[k] = v;
  return r;
}

const numero = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

export function erroresVent(v: ValoresVent): string[] {
  const e = CAMPOS_VENT.filter((c) => {
    const x = v[c.clave];
    return !(numero(x) && x >= c.min && x <= c.max);
  }).map((c) => c.nombre);
  if (e.length) return e;
  const [tn, ta, tm] = [v.vent_t_normal_c, v.vent_t_alta_c, v.vent_t_max_c] as number[];
  if (!(tn < ta && ta < tm)) e.push("Las temperaturas deben ir en orden: normal < alta < 100 %");
  if ((v.vent_duty_normal as number) > (v.vent_duty_alto as number)) e.push("La velocidad normal no puede pasar de la alta");
  return e;
}

/** Duty de la curva a la temperatura t (igual que la placa, sin histéresis); la placa nunca baja de dutyMin. */
export function dutyDe(v: ValoresVent, t: number, dutyMin = 0): number {
  const tn = v.vent_t_normal_c as number, ta = v.vent_t_alta_c as number, tm = v.vent_t_max_c as number;
  const dn = Math.max(dutyMin, v.vent_duty_normal as number);
  const da = Math.max(dn, v.vent_duty_alto as number);
  if (t <= tn) return dn;
  if (t < ta) return Math.floor(dn + ((t - tn) / (ta - tn)) * (da - dn) + 0.5);
  if (t < tm) return Math.floor(da + ((t - ta) / (tm - ta)) * (100 - da) + 0.5);
  return 100;
}

export const MOTIVO_VENT: Record<string, string> = {
  curva: "según la temperatura",
  falla_sensor: "sin lectura de la sonda: al 100 % por seguridad",
  falla_curva: "la curva falló en la placa: al 100 % por seguridad",
  pulso: "pulso en curso",
  detenido: "control en pausa: apagado",
};

/** Segundos por vuelta del ventilador dibujado: proporcional a la velocidad (30 % ≈ 1 s, 100 % = 0.3 s).
 *  null = quieto (0 %, sin dato). Es una ilustración: el ventilador real no reporta sus RPM. */
export function vueltaS(duty: number | null | undefined): number | null {
  if (!numero(duty) || duty <= 0) return null;
  return Math.round(Math.min(3, Math.max(0.3, 30 / Math.min(duty, 100))) * 100) / 100;
}

export interface VentVivo {
  valor: string;
  unidad?: string;
  detalle: string;
  vuelta: number | null; // segundos por vuelta del dibujo; null = quieto
  duty: number | null; // para la barra (solo PWM)
}

/** Qué mostrar del ventilador en En vivo. Si la placa no está enviando, el dibujo se queda quieto: no sabemos si gira. */
export function ventiladorEnVivo(p: {
  hay: boolean;
  pwm: boolean;
  conLectura: boolean;
  vieja: boolean;
  ventOn: boolean;
  duty: number | null | undefined;
  motivo: string | null | undefined;
}): VentVivo {
  if (!p.hay) return { valor: "Sin ventilador", detalle: "Solo sol: el secador no tiene ventilador instalado", vuelta: null, duty: null };
  if (!p.conLectura) return { valor: "Sin dato", detalle: "Todavía no llega ninguna lectura", vuelta: null, duty: null };
  if (p.pwm) {
    if (!numero(p.duty)) return { valor: "Sin dato", detalle: "La placa no reporta su velocidad", vuelta: null, duty: null };
    const d = Math.max(0, Math.min(100, Math.round(p.duty)));
    if (p.vieja) return { valor: String(d), unidad: "%", detalle: "Último dato: la placa no está enviando", vuelta: null, duty: d };
    if (d === 0) return { valor: "En pausa", detalle: "Control en pausa: apagado", vuelta: null, duty: 0 };
    const motivo = p.motivo && Object.hasOwn(MOTIVO_VENT, p.motivo) ? MOTIVO_VENT[p.motivo] : "según la temperatura";
    return { valor: String(d), unidad: "%", detalle: motivo.charAt(0).toUpperCase() + motivo.slice(1), vuelta: vueltaS(d), duty: d };
  }
  if (p.ventOn)
    return { valor: "Encendido", detalle: p.vieja ? "Último dato: la placa no está enviando" : "Pulso en curso", vuelta: p.vieja ? null : 0.35, duty: null };
  return { valor: "Apagado", detalle: "Espera el siguiente pulso", vuelta: null, duty: null };
}

// ---------- Control del ventilador: error de temperatura y voltaje (apartado de En vivo) ----------
// La placa no guarda el duty por lectura: la historia se reconstruye con la MISMA regla de la placa (curva +
// histéresis) sobre la temperatura de la sonda de control. El duty que la placa reporta en vivo sirve para
// comprobar que la reconstrucción (nuestros cálculos) coincide con lo que de verdad aplica.

type Col = (number | null)[];

/** Duty de la curva punto a punto, con la histéresis de la placa (velocidad.py, Regulador.base). Sin lectura: 100 %. */
export function dutiesCalculados(t: Col, v: ValoresVent, dutyMin = 0): Col {
  const hist = numero(v.vent_hist_c) ? v.vent_hist_c : 0.5;
  let usada: number | null = null;
  return t.map((x) => {
    if (!numero(x)) {
      usada = null;
      return 100;
    }
    if (usada === null || x > usada || x < usada - hist) usada = x;
    return dutyDe(v, usada, dutyMin);
  });
}

/** Voltaje promedio en el ventilador con PWM del lado bajo: V = D · V_fuente. */
export const voltajeDe = (duty: number | null | undefined, vFuente: number): number | null =>
  numero(duty) ? Math.round((duty / 100) * vFuente * 100) / 100 : null;

/** Error e = T_medida − T_referencia (positivo: más caliente que la referencia). */
export const errorDe = (t: Col, tRef: number): Col => t.map((x) => (numero(x) ? x - tRef : null));

/** Ganancia proporcional de cada tramo de la curva, en %/°C y V/°C. */
export function ganancias(v: ValoresVent, vFuente: number, dutyMin = 0) {
  const tn = v.vent_t_normal_c as number, ta = v.vent_t_alta_c as number, tm = v.vent_t_max_c as number;
  const dn = Math.max(dutyMin, v.vent_duty_normal as number);
  const da = Math.max(dn, v.vent_duty_alto as number);
  const k1 = (da - dn) / (ta - tn), k2 = (100 - da) / (tm - ta);
  return { k1, k2, k1V: (k1 / 100) * vFuente, k2V: (k2 / 100) * vFuente };
}

export interface ResumenError {
  n: number;
  actual: number | null;
  media: number | null;
  rms: number | null;
  max: number | null;
  min: number | null;
  /** fracción del tiempo con |e| ≤ banda */
  dentro: number | null;
  /** fracción del tiempo con la curva al 100 % */
  saturado: number | null;
  /** veces que la temperatura cruza la referencia, por hora */
  crucesHora: number | null;
}

export function resumenError(x: number[], e: Col, duty: Col, banda = 1): ResumenError {
  const vals: number[] = [];
  let sat = 0, cruces = 0, prev: number | null = null, actual: number | null = null;
  e.forEach((v, i) => {
    if (!numero(v)) return;
    vals.push(v);
    actual = v;
    if (duty[i] === 100) sat++;
    const s = Math.sign(v);
    if (prev !== null && s !== 0 && s !== prev) cruces++;
    if (s !== 0) prev = s;
  });
  const n = vals.length;
  if (!n) return { n, actual: null, media: null, rms: null, max: null, min: null, dentro: null, saturado: null, crucesHora: null };
  const horas = x.length > 1 ? (x[x.length - 1] - x[0]) / 3600 : 0;
  return {
    n,
    actual,
    media: vals.reduce((a, b) => a + b, 0) / n,
    rms: Math.sqrt(vals.reduce((a, b) => a + b * b, 0) / n),
    max: Math.max(...vals),
    min: Math.min(...vals),
    dentro: vals.filter((v) => Math.abs(v) <= banda).length / n,
    saturado: sat / n,
    crucesHora: horas > 0 ? cruces / horas : null,
  };
}

/** Comparación del duty que la placa dice aplicar con el que calculamos. Con histéresis la placa puede ir un poco
 *  arriba de la curva al bajar la temperatura: la tolerancia es lo que sube la curva en vent_hist_c, más 1 % de
 *  redondeo. Pulsos y pausa no siguen la curva: no se comparan. */
export function comparaDuty(
  aplicado: number | null | undefined,
  calculado: number | null | undefined,
  motivo: string | null | undefined,
  v: ValoresVent,
  dutyMin = 0,
): { estado: "coincide" | "difiere" | "no_aplica"; diferencia: number | null; tolerancia: number } {
  const g = ganancias(v, 1, dutyMin);
  const hist = numero(v.vent_hist_c) ? v.vent_hist_c : 0.5;
  const tolerancia = Math.ceil(Math.max(g.k1, g.k2) * hist) + 1;
  if (!numero(aplicado) || !numero(calculado)) return { estado: "no_aplica", diferencia: null, tolerancia };
  const diferencia = aplicado - calculado;
  if (motivo && motivo !== "curva" && motivo !== "falla_sensor") return { estado: "no_aplica", diferencia, tolerancia };
  return { estado: Math.abs(diferencia) <= tolerancia ? "coincide" : "difiere", diferencia, tolerancia };
}

/** Error relativo (%) entre el voltaje medido con multímetro y el calculado. */
export const errorVoltaje = (medido: number | null | undefined, calculado: number | null | undefined): number | null =>
  numero(medido) && numero(calculado) && calculado > 0 ? ((medido - calculado) / calculado) * 100 : null;

export interface Conclusion {
  tono: "ok" | "aviso" | "mal";
  texto: string;
}

/** ¿La curva (control proporcional en lazo abierto de voltaje) basta, o hace falta otro control? */
export function diagnosticoControl(r: ResumenError, banda: number, errVolt: number | null, coinciden: number, difieren: number): Conclusion[] {
  const c: Conclusion[] = [];
  if (r.n < 6) {
    c.push({ tono: "aviso", texto: "Aún hay pocas lecturas de la sonda de control en este rango para concluir." });
  } else {
    if ((r.saturado ?? 0) > 0.5 && (r.media ?? 0) > banda)
      c.push({
        tono: "mal",
        texto:
          "El ventilador pasa más de la mitad del tiempo al 100 % y la temperatura sigue arriba de la referencia. " +
          "Ningún control (P, PI ni PID) lo corrige: el ventilador ya da todo. Falta capacidad de aire o sobra calor.",
      });
    else if ((r.media ?? 0) < -banda)
      c.push({
        tono: "ok",
        texto:
          "La temperatura está por debajo de la referencia: el ventilador va al mínimo, como debe. Un error negativo no " +
          "lo corrige el ventilador (no calienta), así que no hace falta otro control.",
      });
    else if ((r.dentro ?? 0) >= 0.8)
      c.push({
        tono: "ok",
        texto: `La temperatura se mantiene a ±${banda} °C de la referencia el ${Math.round((r.dentro ?? 0) * 100)} % del tiempo: la curva proporcional basta.`,
      });
    else
      c.push({
        tono: "aviso",
        texto:
          `Error medio ${(r.media ?? 0).toFixed(1)} °C sin saturar el ventilador: es el error estacionario típico de un ` +
          "control proporcional (la curva). Si se necesita la temperatura exactamente en la referencia, un término " +
          "integral (PI) lo quitaría; sube la «Velocidad al entrar en alta» si solo quieres reducirlo.",
      });
    if ((r.crucesHora ?? 0) > 6)
      c.push({
        tono: "aviso",
        texto: `La temperatura cruza la referencia ${(r.crucesHora ?? 0).toFixed(0)} veces por hora: oscila. Sube la histéresis o baja la pendiente de la curva.`,
      });
  }
  if (difieren > 0)
    c.push({
      tono: "mal",
      texto: `En ${difieren} de ${coinciden + difieren} comprobaciones el duty de la placa no coincide con el calculado: revisa que la placa tenga la última curva (versión de parámetros) y la sonda de control.`,
    });
  else if (coinciden > 0)
    c.push({ tono: "ok", texto: `El duty de la placa coincide con el calculado en ${coinciden} de ${coinciden} comprobaciones: nuestros cálculos son correctos.` });
  if (errVolt != null)
    c.push(
      Math.abs(errVolt) <= 5
        ? { tono: "ok", texto: `El voltaje medido difiere ${errVolt.toFixed(1)} % del calculado: el PWM en lazo abierto es suficientemente preciso (≤ 5 %).` }
        : {
            tono: "mal",
            texto:
              `El voltaje medido difiere ${errVolt.toFixed(1)} % del calculado. Primero mide la fuente de 12 V y ponla en «Fuente»; ` +
              "si sigue lejos, el voltaje no basta como medida: hace falta medir la velocidad (ventilador de 3 hilos con " +
              "tacómetro) y cerrar el lazo para que sea preciso.",
          },
    );
  return c;
}
