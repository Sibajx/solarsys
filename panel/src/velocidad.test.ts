import { describe, expect, it } from "vitest";
import {
  comparaDuty, diagnosticoControl, dutiesCalculados, dutyDe, errorDe, errorVoltaje, erroresVent, ganancias,
  resumenError, soloVent, ventPorOmision, ventiladorEnVivo, voltajeDe, vueltaS,
} from "./velocidad";

describe("curva del ventilador", () => {
  it("da los mismos duty que la placa (velocidad.py)", () => {
    const v = ventPorOmision(35);
    expect([18, 26, 29, 32, 36, 40, 55].map((t) => dutyDe(v, t, 35))).toEqual([35, 35, 53, 70, 85, 100, 100]);
  });

  it("nunca baja del mínimo calibrado", () => {
    expect(dutyDe({ ...ventPorOmision(35), vent_duty_normal: 10 }, 20, 35)).toBe(35);
  });

  it("valida rangos y orden como el servidor", () => {
    expect(erroresVent(ventPorOmision(35))).toEqual([]);
    expect(erroresVent({ ...ventPorOmision(35), vent_t_max_c: 95 })).toEqual(["Al 100 % desde"]);
    expect(erroresVent({ ...ventPorOmision(35), vent_duty_alto: "" })).toEqual(["Velocidad al entrar en alta"]);
    expect(erroresVent({ ...ventPorOmision(35), vent_t_normal_c: 33 })[0]).toMatch(/en orden/);
    expect(erroresVent({ ...ventPorOmision(35), vent_duty_normal: 80 })[0]).toMatch(/no puede pasar/);
  });

  it("toma solo las claves vent_* de los parámetros", () => {
    expect(soloVent({ umbral_g_kg: 2, vent_t_max_c: 38, vent_x: "a" })).toEqual({ vent_t_max_c: 38 });
    expect(soloVent(null)).toEqual({});
  });
});

describe("ventilador en En vivo", () => {
  const base = { hay: true, pwm: true, conLectura: true, vieja: false, ventOn: false, duty: 50, motivo: "curva" };

  it("gira más rápido con más velocidad y se queda quieto sin ella", () => {
    expect([30, 50, 100].map(vueltaS)).toEqual([1, 0.6, 0.3]);
    expect([0, null, undefined, NaN].map(vueltaS)).toEqual([null, null, null, null]);
    expect(vueltaS(5)).toBe(3);
  });

  it("muestra el duty y el motivo de la placa PWM", () => {
    expect(ventiladorEnVivo(base)).toMatchObject({ valor: "50", unidad: "%", detalle: "Según la temperatura", vuelta: 0.6, duty: 50 });
    expect(ventiladorEnVivo({ ...base, duty: 100, motivo: "falla_sensor" }).detalle).toMatch(/^Sin lectura de la sonda/);
    expect(ventiladorEnVivo({ ...base, motivo: "__proto__" }).detalle).toBe("Según la temperatura");
  });

  it("en pausa o sin datos recientes no finge que gira", () => {
    expect(ventiladorEnVivo({ ...base, duty: 0, motivo: "detenido" })).toMatchObject({ valor: "En pausa", vuelta: null });
    expect(ventiladorEnVivo({ ...base, vieja: true })).toMatchObject({ valor: "50", vuelta: null });
    expect(ventiladorEnVivo({ ...base, duty: null })).toMatchObject({ valor: "Sin dato", vuelta: null });
    expect(ventiladorEnVivo({ ...base, conLectura: false }).vuelta).toBeNull();
  });

  it("la placa de relé gira solo durante el pulso", () => {
    const rele = { ...base, pwm: false, duty: null, motivo: null };
    expect(ventiladorEnVivo({ ...rele, ventOn: true })).toMatchObject({ valor: "Encendido", vuelta: 0.35, duty: null });
    expect(ventiladorEnVivo(rele)).toMatchObject({ valor: "Apagado", vuelta: null });
    expect(ventiladorEnVivo({ ...rele, hay: false }).valor).toBe("Sin ventilador");
  });
});

describe("control del ventilador: error y voltaje", () => {
  const v = ventPorOmision(35);

  it("reconstruye el duty con la histéresis de la placa", () => {
    // sube a 29 (53 %), baja a 28.7 (dentro de 0.5 °C: se queda en 53 %), baja a 28.4 (sale: 49 %)
    expect(dutiesCalculados([25, 29, 28.7, 28.4, null, 20], v, 35)).toEqual([35, 53, 53, 49, 100, 35]);
  });

  it("calcula voltaje y error", () => {
    expect(voltajeDe(50, 12)).toBe(6);
    expect(voltajeDe(35, 11.8)).toBe(4.13);
    expect(voltajeDe(null, 12)).toBeNull();
    expect(errorDe([27.5, null, 24], 26)).toEqual([1.5, null, -2]);
  });

  it("da la ganancia proporcional de cada tramo", () => {
    const g = ganancias(v, 12, 35);
    expect(g.k1).toBeCloseTo(35 / 6);
    expect(g.k2).toBeCloseTo(30 / 8);
    expect(g.k1V).toBeCloseTo(0.7);
  });

  it("resume el error del rango", () => {
    const r = resumenError([0, 3600], [1, -1], [100, 35], 1);
    expect(r).toMatchObject({ n: 2, actual: -1, media: 0, rms: 1, dentro: 1, saturado: 0.5, crucesHora: 1 });
  });

  it("compara el duty aplicado con el calculado", () => {
    expect(comparaDuty(53, 53, "curva", v, 35).estado).toBe("coincide");
    expect(comparaDuty(56, 53, "curva", v, 35).estado).toBe("coincide"); // dentro de la histéresis
    expect(comparaDuty(80, 53, "curva", v, 35)).toMatchObject({ estado: "difiere", diferencia: 27 });
    expect(comparaDuty(100, 53, "pulso", v, 35).estado).toBe("no_aplica");
  });

  it("concluye si hace falta otro control", () => {
    const sat = resumenError([0, 3600, 7200, 10800, 14400, 18000], [5, 6, 5, 6, 5, 6], [100, 100, 100, 100, 100, 100]);
    expect(diagnosticoControl(sat, 1, null, 0, 0)[0].tono).toBe("mal");
    const bien = resumenError([0, 1, 2, 3, 4, 5], [0.2, 0.1, 0.3, 0.2, 0.1, 0.2], [40, 40, 40, 40, 40, 40]);
    expect(diagnosticoControl(bien, 1, 2, 3, 0).map((c) => c.tono)).toEqual(["ok", "ok", "ok"]);
    expect(diagnosticoControl(bien, 1, 12, 0, 0).at(-1)!.tono).toBe("mal");
    expect(errorVoltaje(5.7, 6)).toBeCloseTo(-5);
  });
});
