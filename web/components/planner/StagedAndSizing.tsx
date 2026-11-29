"use client";
// Staged plan and sizing cards (UI_SPEC §4.3). Fuel levels are drawn as simple descending bars: showing the steps
// between them would need subtraction, which belongs to the engine. Bar lengths scale engine values to the drawing.
import { motion } from "motion/react";
import { Valued } from "@/components/ui/Valued";
import { DUR, EASE_ENTER } from "@/lib/motion";
import type { PlannerSection } from "@/lib/types";

const STAGES = [
  { id: "base", label: "Today" },
  { id: "s1", label: "Stage 1: boiler and steam fixes" },
  { id: "s12", label: "Stage 2: plus effluent heat recovery" },
  { id: "s3", label: "Stage 3: plus the full heat pump and tank" },
] as const;

export function StagedPlan({ planner }: { planner: PlannerSection }) {
  const levels = STAGES.map((s) => planner.fuel_gj_per_day[s.id]);
  const top = Math.max(...levels.map((v) => v?.value ?? 0), Number.MIN_VALUE);
  return (
    <section className="card p-5 lg:col-span-7" aria-label="Fuel burnt after each stage">
      <h2 className="font-display text-[18px] font-semibold leading-6">Coal burnt falls stage by stage</h2>
      <p className="mt-1 text-[12px] text-muted">Fuel input per day after each stage, in order.</p>
      <ul className="mt-3 space-y-3">
        {STAGES.map((s, i) => (
          <li key={s.id} data-stage={s.id}>
            <div className="mb-1 flex items-baseline justify-between gap-2 text-[12px]">
              <span className="text-muted">{s.label}</span>
              <Valued v={planner.fuel_gj_per_day[s.id]} />
            </div>
            <div className="h-3 rounded-sm bg-panel-sunk">
              <motion.div className="h-full rounded-sm bg-coal" style={{ originX: 0, width: `${((levels[i]?.value ?? 0) / top) * 100}%` }}
                initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: DUR.enter, ease: EASE_ENTER, delay: i * 0.08 }} />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** `needsEngine`: offline, for a run window whose sizing is not in the precomputed files (the heat pump is resized
 *  to that window's run hours, so only the plant's own window and own solar can be shown). */
export function Sizing({ planner, needsEngine = false }: { planner: PlannerSection; needsEngine?: boolean }) {
  const s = planner.sizing;
  const rows: [string, typeof s.hp_kw_th][] = [
    ["Heat pump, heat output", s.hp_kw_th],
    ["Heat pump, electric input", s.hp_kw_e],
    ["Hot-water tank", s.tank_m3],
    ["Runs for", s.hp_run_h],
  ];
  return (
    <section className="card p-5 lg:col-span-5" aria-label="Sizing">
      <h2 className="font-display text-[18px] font-semibold leading-6">The full design</h2>
      <p className="mt-1 text-[12px] text-muted">Sized to the heat it could serve. The verdict says how much of it pays.</p>
      {needsEngine ? (
        <p className="mt-3 text-[13px] text-muted" data-testid="sizing-needs-engine">
          Sizing for this run window needs the live engine: the heat pump is resized to the hours it runs.
        </p>
      ) : (
      <dl className="mt-3 space-y-2 text-[13px]">
        {rows.map(([label, v]) => (
          <div key={label} className="flex items-baseline justify-between gap-2">
            <dt className="text-muted">{label}</dt>
            <dd><Valued v={v} /></dd>
          </div>
        ))}
      </dl>
      )}
    </section>
  );
}
