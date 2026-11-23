"use client";
// Heat clock (UI_SPEC §3.3): a 24-hour ring, midnight at the top. The outer ring is the tariff windows; each of the
// day's 96 slots is a tick whose segments are the plan's own boiler / heat pump / tank series. Scaling the series
// to a tick length is drawing, not calculation. One focusable ring: arrow keys and the pointer pick the slot, and
// the readout below shows that slot's engine values. Without a plan (infeasible) only the tariff ring is drawn.
import { motion } from "motion/react";
import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { at } from "@/components/charts/PlanCharts";
import { Valued } from "@/components/ui/Valued";
import { slotClock } from "@/lib/format";
import { enter } from "@/lib/motion";
import type { PlanSlots, TariffSection } from "@/lib/types";

const SIZE = 260;
const C = SIZE / 2;
const R_RING = 118;
const R_IN = 66;
const R_OUT = 104;
const TAU = 2 * Math.PI;
const WINDOW_STROKE: Record<string, string> = { solar: "var(--solar)", peak: "var(--peak)" };

export function HeatClock({ tariff, slots, slotMinutes }: { tariff: TariffSection; slots: PlanSlots | null; slotMinutes: number }) {
  const n = slots?.hp_kw_th.values.length ?? 0;
  const [slot, setSlot] = useState(Math.floor(540 / slotMinutes));
  const ref = useRef<SVGSVGElement>(null);
  const circ = TAU * R_RING;

  const segs = slots
    ? slots.hp_kw_th.values.map((_, i) => ({
        boiler: slots.boiler_kw_th.values[i] ?? 0,
        hp: slots.hp_to_process_kw_th.values[i] ?? 0,
        tank: slots.tank_to_process_kw_th.values[i] ?? 0,
      }))
    : [];
  const top = Math.max(...segs.map((s) => s.boiler + s.hp + s.tank), Number.MIN_VALUE);

  const move = (delta: number) => setSlot((s) => (s + delta + n) % n);
  const onKey = (e: KeyboardEvent) => {
    if (!n) return;
    if (e.key === "ArrowRight" || e.key === "ArrowUp") { e.preventDefault(); move(e.shiftKey ? 4 : 1); }
    if (e.key === "ArrowLeft" || e.key === "ArrowDown") { e.preventDefault(); move(e.shiftKey ? -4 : -1); }
  };
  const onPointer = (e: PointerEvent<SVGSVGElement>) => {
    if (!n || !ref.current) return;
    const r = ref.current.getBoundingClientRect();
    const dx = e.clientX - (r.left + r.width / 2);
    const dy = e.clientY - (r.top + r.height / 2);
    const angle = (Math.atan2(dy, dx) + Math.PI / 2 + TAU) % TAU;
    setSlot(Math.min(n - 1, Math.floor((angle / TAU) * n)));
  };

  const minute = slot * slotMinutes;
  const window = tariff.windows.find((w) => minute >= w.start_min && minute < w.end_min)?.name ?? "";
  const tick = (i: number, from: number, to: number) => {
    const a = (i / n) * TAU - Math.PI / 2 + TAU / n / 2;
    return { x1: C + Math.cos(a) * from, y1: C + Math.sin(a) * from, x2: C + Math.cos(a) * to, y2: C + Math.sin(a) * to };
  };

  return (
    <motion.section {...enter(4)} className="card p-5 lg:col-span-4" aria-label="Heat clock">
      <h2 className="font-display text-[18px] font-semibold leading-6">Who makes the heat, hour by hour</h2>
      <svg ref={ref} viewBox={`0 0 ${SIZE} ${SIZE}`} className="mx-auto mt-3 block w-full max-w-[300px] touch-none"
        tabIndex={n ? 0 : -1} role="img" onKeyDown={onKey} onPointerMove={onPointer} onPointerDown={onPointer}
        aria-label="Heat clock: boiler, heat pump and tank supply in each 15-minute slot around the day, inside the tariff windows. Arrow keys move through the day.">
        <circle cx={C} cy={C} r={R_RING} fill="none" stroke="var(--line)" strokeWidth={10} />
        {tariff.windows.map((w) => {
          const len = ((w.end_min - w.start_min) / 1440) * circ;
          return (
            <circle key={`${w.name}-${w.start_min}`} cx={C} cy={C} r={R_RING} fill="none" strokeWidth={10}
              stroke={WINDOW_STROKE[w.name] ?? "var(--coal)"} opacity={w.name in WINDOW_STROKE ? 0.9 : 0.5}
              strokeDasharray={`${len} ${circ - len}`} transform={`rotate(${-90 + (w.start_min / 1440) * 360} ${C} ${C})`} />
          );
        })}
        {segs.map((s, i) => {
          const scale = (R_OUT - R_IN) / top;
          const a = R_IN + s.boiler * scale;
          const b = a + s.hp * scale;
          const c = b + s.tank * scale;
          return (
            <g key={i} strokeWidth={2.2} strokeLinecap="butt" opacity={i === slot ? 1 : 0.85} data-slot={i}>
              <line {...tick(i, R_IN, a)} stroke="var(--coal)" />
              <line {...tick(i, a, b)} stroke="var(--electric)" />
              <line {...tick(i, b, c)} stroke="var(--recovered)" />
            </g>
          );
        })}
        {n > 0 && <line {...tick(slot, R_IN - 6, R_RING + 8)} stroke="var(--text)" strokeWidth={1.5} />}
        {[["00", 0], ["06", 0.25], ["12", 0.5], ["18", 0.75]].map(([label, f]) => {
          const a = Number(f) * TAU - Math.PI / 2;
          return <text key={String(label)} x={C + Math.cos(a) * 38} y={C + Math.sin(a) * 38 + 4} textAnchor="middle" fontSize={10} fill="var(--muted)" className="font-mono">{label}</text>;
        })}
      </svg>
      {slots ? (
        <div className="mt-2 space-y-1 text-[12px]" aria-live="polite" data-testid="heat-clock-readout">
          <div className="flex items-center gap-2">
            <span className="font-mono text-text">{slotClock(slot, slotMinutes)}</span>
            <span className="font-mono uppercase text-muted">{window}</span>
          </div>
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            <span className="flex items-center gap-1"><span aria-hidden className="inline-block h-2 w-2 bg-coal" /> boiler <Valued v={at(slots.boiler_kw_th, slot)} dot /></span>
            <span className="flex items-center gap-1"><span aria-hidden className="inline-block h-2 w-2 bg-electric" /> heat pump <Valued v={at(slots.hp_to_process_kw_th, slot)} dot /></span>
            <span className="flex items-center gap-1"><span aria-hidden className="inline-block h-2 w-2 bg-recovered" /> tank <Valued v={at(slots.tank_to_process_kw_th, slot)} dot /></span>
          </div>
        </div>
      ) : (
        <p className="mt-2 text-[12px] text-muted" data-testid="heat-clock-empty">No plan for this day, so there is no supply to show. The tariff windows are drawn alone.</p>
      )}
    </motion.section>
  );
}
