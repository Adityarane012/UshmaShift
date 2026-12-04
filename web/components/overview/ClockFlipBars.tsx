"use client";
// "The same heat, a different price" (UI_SPEC §3.6): ₹ per GJ of useful heat. Bars are coloured by what they are
// (coal boiler, heat pump), not by a comparison; the reference line marks coal after fixes. Bar lengths scale
// the engine's values to the drawing.
import { motion } from "motion/react";
import { Valued } from "@/components/ui/Valued";
import { DUR, EASE_ENTER } from "@/lib/motion";
import type { ClockFlipItem } from "@/lib/types";

const ROWS = [
  { id: "coal_today", label: "Coal boiler, today", bar: "bg-coal" },
  { id: "coal_after_fixes", label: "Coal boiler, after fixes", bar: "bg-coal" },
  { id: "heat_pump_solar", label: "Heat pump, solar hours", bar: "bg-electric" },
  { id: "heat_pump_normal", label: "Heat pump, normal hours", bar: "bg-electric" },
  { id: "heat_pump_peak", label: "Heat pump, evening peak", bar: "bg-electric" },
] as const;

export function ClockFlipBars({ items }: { items: ClockFlipItem[] }) {
  const by = Object.fromEntries(items.map((i) => [i.id, i.rs_per_gj_useful]));
  const max = Math.max(...ROWS.map((r) => by[r.id]?.value ?? 0), Number.MIN_VALUE);
  const line = ((by.coal_after_fixes?.value ?? 0) / max) * 100;
  return (
    <section className="card p-5 lg:col-span-5" aria-label="Cost of a gigajoule of useful heat" data-demo="clock-flip">
      <h2 className="font-display text-[18px] font-semibold leading-6">
        The same heat costs <Valued v={by.heat_pump_solar} chip={false} className="inline-flex align-baseline" /> in solar
        hours and <Valued v={by.heat_pump_peak} chip={false} className="inline-flex align-baseline" /> in the evening peak
      </h2>
      <div className="relative mt-4">
        <ul className="space-y-3">
          {ROWS.map((r, i) => (
            <li key={r.id} data-bar={r.id}>
              <div className="mb-1 flex items-baseline justify-between gap-2 text-[12px]">
                <span className="text-muted">{r.label}</span>
                <Valued v={by[r.id]} />
              </div>
              <div className="h-3 rounded-sm bg-panel-sunk">
                <motion.div className={`h-full w-full rounded-sm ${r.bar}`} style={{ originX: 0, width: `${((by[r.id]?.value ?? 0) / max) * 100}%` }}
                  initial={{ scaleX: 0 }} animate={{ scaleX: 1 }}
                  transition={{ duration: DUR.enter, ease: EASE_ENTER, delay: i * 0.08 }} />
              </div>
            </li>
          ))}
        </ul>
        <div aria-hidden className="pointer-events-none absolute bottom-0 top-0 border-l border-dashed border-text opacity-60"
          style={{ left: `${line}%` }} data-testid="coal-reference-line" />
      </div>
      <p className="mt-3 text-[11px] text-muted">The dashed line marks coal after fixes.</p>
    </section>
  );
}
