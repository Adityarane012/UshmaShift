"use client";
// After a re-plan (UI_SPEC §3.8): what moved, with rupees, fuel and electricity as three separate figures.
import { motion } from "motion/react";
import { Valued } from "@/components/ui/Valued";
import { DUR, EASE_REPLAN } from "@/lib/motion";
import type { DelayGroup, PlanDiffOut } from "@/lib/types";

export function DiffSummary({ diff, delays, onDismiss }: { diff: PlanDiffOut; delays: DelayGroup[]; onDismiss: () => void }) {
  // batches that moved by the same amount read as one group: "B01, B02, B03 by 3 h 0 min"
  const byDelay = new Map<number, string[]>();
  for (const d of delays) byDelay.set(d.delay_min.value, [...(byDelay.get(d.delay_min.value) ?? []), ...d.batch_ids]);
  const who = [...byDelay].map(([m, ids]) => `${ids.join(", ")} by ${Math.floor(m / 60)} h ${m % 60} min`).join("; ");
  return (
    <motion.div role="status" data-testid="diff-summary"
      initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }}
      transition={{ duration: DUR.replan, ease: EASE_REPLAN }}
      className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-md border border-ember px-3 py-2 text-[12px]">
      <span>Delayed {who} → <span className="font-mono" data-testid="changed-count">{diff.changed_slots.length}</span> slots changed</span>
      <span className="flex items-center gap-1 text-muted">cost <Valued v={diff.cost_rs_per_day} count fromZero /></span>
      <span className="flex items-center gap-1 text-muted">fuel <Valued v={diff.fuel_gj_per_day} /></span>
      <span className="flex items-center gap-1 text-muted">electricity <Valued v={diff.hp_elec_kwh_per_day} /></span>
      <span className="flex items-center gap-1 text-muted">demand charge <Valued v={diff.demand_charge_rs_per_day} /></span>
      <button type="button" onClick={onDismiss} className="ml-auto min-h-9 rounded-md px-2 text-muted underline">Back to the original plan</button>
    </motion.div>
  );
}
