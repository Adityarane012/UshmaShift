"use client";
// "Do these first" (UI_SPEC §4.1): the engine's actions, already ranked by net rupees a year. The heat-pump row
// says what the verdict is instead of a bare number.
import { motion } from "motion/react";
import Link from "next/link";
import { Valued } from "@/components/ui/Valued";
import { enter } from "@/lib/motion";
import type { Action, Valued as V } from "@/lib/types";

const LABEL: Record<string, string> = {
  boiler_fixes: "Fix the boiler and steam losses",
  effluent_recovery: "Recover heat from the hot effluent",
  heat_pump_and_tank: "Add a heat pump and hot-water tank",
};
const BUILT = new Set(["planner", "recipes", "health"]);

export function ActionsList({ actions, heatPumpBreakeven }: { actions: Action[]; heatPumpBreakeven: V | undefined }) {
  return (
    <motion.section {...enter(5)} className="card p-5 lg:col-span-8" aria-label="Do these first">
      <h2 className="font-display text-[18px] font-semibold leading-6">Do these first</h2>
      <p className="mt-1 text-[12px] text-muted">Ranked by net rupees saved per year.</p>
      <ol className="mt-3 divide-y divide-line">
        {actions.map((a) => (
          <li key={a.id} data-action={a.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3">
            <span className="w-5 font-mono text-muted">{a.rank}</span>
            <div className="min-w-[200px] flex-1">
              <div className="text-[14px]">{LABEL[a.id] ?? a.id}</div>
              <div className="text-[12px] text-muted">
                {a.needs}
                {a.size_limit && a.verdict !== "not_yet" && a.hp_kw_th && (
                  <> · yes up to <Valued v={a.hp_kw_th} />, {a.size_limit === "demand_charge" ? "beyond that not yet" : "all the contract allows"}</>
                )}
                {a.verdict === "go_if_at_most" && heatPumpBreakeven && <> · go if the installed price is at most <Valued v={heatPumpBreakeven} /></>}
                {a.verdict === "not_yet" && (a.size_limit === "contract_demand"
                  ? <> · the contract demand leaves no room for it</>
                  : <> · not yet at this coal price</>)}
                {a.verdict === "go" && <> · go</>}
              </div>
            </div>
            <Valued v={a.net_rs_per_year} size="M" />
            {BUILT.has(a.screen) ? (
              <Link href={`/${a.screen}`} className="min-h-11 content-center text-[13px] underline">Open the {a.screen}</Link>
            ) : (
              <span className="text-[12px] text-muted">screen coming later</span>
            )}
          </li>
        ))}
      </ol>
    </motion.section>
  );
}
