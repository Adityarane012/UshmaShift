"use client";
// Four KPI tiles (UI_SPEC §4.1). The numbers count up once; when the plan is infeasible the plan tile
// says so and links to the Dispatcher instead of showing a figure.
import { motion } from "motion/react";
import Link from "next/link";
import { Valued } from "@/components/ui/Valued";
import { enter } from "@/lib/motion";
import type { Kpi } from "@/lib/types";

const TILES = [
  { id: "fuel_cost_per_year", label: "Fuel cost per year", context: "Coal bought at today's efficiency" },
  { id: "coal_per_day", label: "Coal burnt per day", context: "Before any fixes" },
  { id: "co2_per_kg_fabric", label: "CO₂ per kg of fabric", context: "Fuel plus grid electricity, today" },
] as const;

export function KpiTiles({ kpis }: { kpis: Kpi[] }) {
  const by = Object.fromEntries(kpis.map((k) => [k.id, k.value]));
  const plan = by.plan_cost_per_day;
  const onDemand = by.on_demand_cost_per_day;
  return (
    <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:col-span-12 lg:grid-cols-4" aria-label="Key figures">
      {TILES.map((t, i) => (
        <motion.li key={t.id} {...enter(i + 1)} className="card p-4" data-kpi={t.id}>
          <div className="text-[12px] text-muted">{t.label}</div>
          <div className="mt-1"><Valued v={by[t.id]} size="L" count fromZero className="[&>span:first-child]:text-[28px] [&>span:first-child]:leading-[32px]" /></div>
          <div className="mt-1 text-[12px] leading-4 text-muted">{t.context}</div>
        </motion.li>
      ))}
      <motion.li {...enter(4)} className="card p-4" data-kpi="plan_cost_per_day">
        <div className="text-[12px] text-muted">Planned cost, tomorrow, demand charge included</div>
        {plan ? (
          <>
            <div className="mt-1"><Valued v={plan} size="L" count fromZero className="[&>span:first-child]:text-[28px] [&>span:first-child]:leading-[32px]" /></div>
            {onDemand && (
              <div className="mt-1 flex flex-wrap items-center gap-x-2 text-[12px] leading-4 text-muted">
                run on demand <Valued v={onDemand} />
              </div>
            )}
          </>
        ) : (
          <div className="mt-2 text-[13px]" data-testid="no-plan">
            <div className="font-display text-[18px] font-semibold text-peak">No plan yet</div>
            <Link href="/dispatch" className="mt-1 inline-block underline">Open the Dispatcher for the reason</Link>
          </div>
        )}
      </motion.li>
    </ul>
  );
}
