"use client";
// Verdict card (UI_SPEC §3.9): go / go if / not yet, each with its own look, none styled as an error. The state and
// every figure come from the engine; this only chooses the sentence. The card cross-fades once per state change
// (animation is keyed by the state, never by a number).
import { AnimatePresence, motion } from "motion/react";
import { Valued } from "@/components/ui/Valued";
import { clock, clockEnd } from "@/lib/format";
import { fade } from "@/lib/motion";
import type { PlanView } from "@/lib/plan-view";
import type { TariffSection } from "@/lib/types";

const LOOK = {
  go: "border-recovered",
  go_if_at_most: "border-solar",
  not_yet: "border-peak bg-[color-mix(in_srgb,var(--peak)_6%,transparent)]",
} as const;

function windowPhrase(window: string, tariff: TariffSection): string {
  if (window === "pv") return "on your own solar";
  const w = tariff.windows.find((x) => x.name === window);
  return w ? `in the ${w.name} window (${clock(w.start_min)}–${clockEnd(w.end_min)})` : `in the ${window} window`;
}

export function VerdictCard({ v, window, tariff, offline }: { v: PlanView; window: string; tariff: TariffSection; offline: boolean }) {
  return (
    <AnimatePresence mode="wait" initial={false}>
      <motion.div key={v.state} {...fade} data-verdict-state={v.state} data-testid="verdict-card"
        className={`card border-2 p-5 ${LOOK[v.state]}`} aria-live="polite">
        {v.sizeLimit && v.state !== "not_yet" && (
          <p className="mb-1 font-display text-[18px] font-semibold leading-6" data-testid="verdict-size">
            {v.sizeLimit === "demand_charge"
              ? <>Yes up to <Valued v={v.hp} size="M" /> of heat pump; beyond that, not yet.</>
              : <>Yes up to <Valued v={v.hp} size="M" /> of heat pump; the contract demand allows no more.</>}
          </p>
        )}
        <h2 className="font-display text-[22px] font-semibold leading-[28px]" data-testid="verdict-headline">
          {v.state === "go" && <>Go. Pays back in <Valued v={v.payback} size="M" /> at your quote.</>}
          {v.state === "go_if_at_most" && <>Go if the installed price is ≤ <Valued v={v.breakeven} size="M" />.</>}
          {v.state === "not_yet" && <>Not yet. At <Valued v={v.coal} size="M" /> coal, no heat-pump price pays back in <Valued v={v.target} size="M" />.</>}
        </h2>
        {v.state === "go_if_at_most" && v.gap && (
          <p className="mt-1 text-[13px]" data-testid="verdict-gap">Your quote is <Valued v={v.gap} /> above that.</p>
        )}
        {v.state === "not_yet" && (
          <p className="mt-2 text-[13px]" data-testid="verdict-why">
            {v.sizeLimit === "contract_demand"
              ? "The contract demand leaves no room for a heat pump."
              : v.reasons.includes("no_saving")
              ? `Running ${windowPhrase(window, tariff)} saves nothing at this coal price.`
              : `Running the heat pump ${windowPhrase(window, tariff)} costs more than the coal it saves.`}
          </p>
        )}
        {v.quote && (
          <p className="mt-1 text-[13px] text-muted" data-testid="verdict-payback">
            Payback at your quote: {v.payback ? <Valued v={v.payback} /> : <span data-testid="payback-never">never</span>}
          </p>
        )}

        <dl className="mt-4 space-y-2 text-[13px]" aria-label="Where the yearly figure comes from">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <dt className="text-muted">Fuel saved</dt>
            <dd className="flex flex-wrap items-baseline gap-x-3"><Valued v={v.fuelGj} /><Valued v={v.fuelRs} /></dd>
          </div>
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <dt className="text-muted">Electricity added</dt>
            <dd className="flex flex-wrap items-baseline gap-x-3"><Valued v={v.elecKwh} /><Valued v={v.elecRs} /></dd>
          </div>
          <div className="flex flex-wrap items-baseline justify-between gap-x-3" data-testid="verdict-demand">
            <dt className="text-muted">Demand charge added</dt>
            <dd><Valued v={v.demandRs} /></dd>
          </div>
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 border-t border-line pt-2">
            <dt className="font-semibold">Net</dt>
            <dd><Valued v={v.net} size="M" count /></dd>
          </div>
        </dl>

        {v.sizeLimit === "demand_charge" && v.state !== "not_yet" && (
          <p className="mt-4 text-[13px]" data-testid="verdict-beyond">
            <span className="text-muted">A larger heat pump, </span><Valued v={v.plannedHp} />
            <span className="text-muted">, would net </span><Valued v={v.plannedNet} />
            <span className="text-muted"> after its demand charge.</span>
            {v.fullSizeCoal && <> Above <Valued v={v.fullSizeCoal} /> coal that larger size pays more.</>}
          </p>
        )}

        {v.flip && v.flipDirection && (
          <p className="mt-4 text-[13px]" data-testid="verdict-flip">
            <span className="text-muted">What would change this: </span>
            {v.flipDirection === "below"
              ? <>if coal falls below <Valued v={v.flip} /> this becomes “not yet”.</>
              : <>if coal rises above <Valued v={v.flip} /> this window starts to save money.</>}
          </p>
        )}
        {offline && v.snapped && (
          <p className="mt-3 text-[12px] text-solar" data-testid="verdict-snapped">
            Nearest precomputed point: coal <Valued v={v.coal} />, payback target <Valued v={v.target} />.
          </p>
        )}
      </motion.div>
    </AnimatePresence>
  );
}
