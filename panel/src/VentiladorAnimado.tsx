// El ventilador dibujado en En vivo: gira más rápido con más velocidad y se queda quieto en pausa o sin datos
// recientes. Ilustrativo: el ventilador real no reporta sus RPM (velocidad.ts, vueltaS).
import type { CSSProperties } from "react";

export function Aspas({ vuelta }: { vuelta: number | null }) {
  const estilo = vuelta != null ? ({ "--vuelta": `${vuelta}s` } as CSSProperties) : undefined;
  return (
    <svg className={`aspas${vuelta != null ? " gira" : ""}`} viewBox="-20 -20 40 40" aria-hidden style={estilo}>
      <circle r="19" className="aro" />
      <g className="rotor">
        {[0, 90, 180, 270].map((a) => (
          <path key={a} transform={`rotate(${a})`} d="M0 0C-3-6-2-14 4-16C7-10 4-4 0 0Z" />
        ))}
      </g>
      <circle r="2.6" className="eje" />
    </svg>
  );
}

/** Barra de 0 a 100 % con la marca del mínimo calibrado (debajo, el ventilador se para). */
export function BarraVent({ duty, min }: { duty: number; min: number | null | undefined }) {
  const d = Math.max(0, Math.min(100, duty));
  return (
    <div className="barra-vent-caja">
      <div
        className="barra-vent"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={d}
        aria-label="Velocidad del ventilador"
        style={{ "--d": d / 100 } as CSSProperties}
      >
        <span className="lleno" />
        {min != null && min > 0 && min < 100 && <span className="barra-vent-min" style={{ left: `${min}%` }} />}
      </div>
      <div className="barra-vent-et">
        <span>0</span>
        {min != null && min > 0 && min < 100 && <span style={{ left: `${min}%` }}>mín. {min} %</span>}
        <span>100 %</span>
      </div>
    </div>
  );
}
