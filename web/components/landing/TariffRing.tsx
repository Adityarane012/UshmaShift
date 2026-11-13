// 24-hour ring, midnight at the top, clockwise, coloured by tariff window (UI_SPEC §4.9 final frame).
// Geometry only: arc angles come from each window's own start and end minutes.
import type { TariffSection, Valued as V } from "@/lib/types";
import { Valued } from "@/components/ui/Valued";

const STROKE: Record<string, string> = { solar: "var(--solar)", peak: "var(--peak)" };
const R = 120;
const C = 2 * Math.PI * R;

export function TariffRing({ tariff, tankCapacity }: { tariff: TariffSection; tankCapacity: V }) {
  return (
    <figure className="relative">
      <svg viewBox="0 0 300 300" width={300} height={300} role="img"
        aria-label="Tariff windows around the clock: cheaper solar hours by day, an evening peak after 17:00.">
        <circle cx={150} cy={150} r={R} fill="none" stroke="var(--line)" strokeWidth={22} />
        {tariff.windows.map((w) => {
          const len = ((w.end_min - w.start_min) / 1440) * C;
          const offset = -(w.start_min / 1440) * C;
          return (
            <circle key={`${w.name}-${w.start_min}`} cx={150} cy={150} r={R} fill="none"
              stroke={STROKE[w.name] ?? "var(--coal)"} strokeWidth={22}
              strokeDasharray={`${len} ${C - len}`} strokeDashoffset={offset}
              transform="rotate(-90 150 150)" opacity={w.name in STROKE ? 0.9 : 0.5} />
          );
        })}
        {["00", "06", "12", "18"].map((h, i) => {
          const a = (i / 4) * 2 * Math.PI - Math.PI / 2;
          return (
            <text key={h} x={150 + Math.cos(a) * 92} y={154 + Math.sin(a) * 92} textAnchor="middle"
              className="font-mono" fontSize={11} fill="var(--muted)">{h}</text>
          );
        })}
        <rect x={132} y={110} width={36} height={80} rx={6} fill="none" stroke="var(--muted)" strokeWidth={1.5} />
        <rect x={135} y={140} width={30} height={47} rx={4} fill="var(--recovered)" opacity={0.7} />
      </svg>
      <figcaption className="mt-2 flex items-center justify-center gap-2 text-[12px] text-muted">
        Hot-water tank <Valued v={tankCapacity} />
      </figcaption>
    </figure>
  );
}
