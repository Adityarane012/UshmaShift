"use client";
// Decision column (UI_SPEC §4.2): cost and savings first, then fuel / electricity / peak as separate rows
// (never "kWh saved", invariant 2), the engine's checks, and Accept / Modify / Reject (invariant 9).
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useId, useState } from "react";
import { Sentence } from "@/components/ui/Sentence";
import { Valued } from "@/components/ui/Valued";
import { clock } from "@/lib/format";
import { enter, fade } from "@/lib/motion";
import type { Check, DispatchSection, MessagePart } from "@/lib/types";

const ICON = { ok: "✓", warning: "!", fail: "✕" } as const;
const TONE = { ok: "text-text", warning: "text-solar", fail: "text-peak" } as const;

export function Checks({ checks, parts }: { checks: Check[]; parts: Record<string, MessagePart[]> }) {
  return (
    <ul className="space-y-1" aria-label="Constraints checked">
      {checks.map((c, i) => (
        <motion.li {...enter(i)} key={c.id} data-check={c.id} data-status={c.status} className="flex gap-2 text-[12px] leading-[17px]">
          <span aria-label={c.status} className={`w-3 shrink-0 font-mono ${TONE[c.status]}`}>{ICON[c.status]}</span>
          <span className="min-w-0">
            <Sentence message={c.message} parts={parts[c.id]} />
            {c.margin && <> <Valued v={c.margin} /></>}
          </span>
        </motion.li>
      ))}
    </ul>
  );
}

type Decision = { kind: "none" } | { kind: "accepted"; at: string } | { kind: "rejected"; reason: string };

export function DecisionPanel({ dispatch }: { dispatch: DispatchSection }) {
  const plan = dispatch.plan;
  const t = plan.totals;
  const [decision, setDecision] = useState<Decision>({ kind: "none" });
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const blockedId = useId();
  const modifyId = useId();
  const infeasible = plan.status === "infeasible";

  // a decision belongs to one plan: a re-plan clears it (the numbers stay mounted so they can ease)
  useEffect(() => {
    setDecision({ kind: "none" });
    setRejecting(false);
  }, [dispatch]);

  return (
    <motion.aside {...enter(2)} className="card flex min-h-0 flex-col gap-3 p-4 xl:overflow-y-auto" aria-label="Decision">
      {t ? (
        <>
          <div>
            <div className="text-[12px] text-muted">Plan cost</div>
            <Valued v={t.cost_rs_per_day} size="M" count fromZero />
            <p className="mt-1 text-[11px] leading-4 text-muted">
              Coal, heat-pump electricity with wheeling, and the plant&apos;s whole demand charge.
            </p>
          </div>
          <dl className="space-y-1 text-[12px]">
            {dispatch.comparison.vs_no_heat_pump && (
              <div className="flex items-baseline justify-between gap-2">
                <dt className="text-muted">Saving vs no heat pump</dt>
                <dd><Valued v={dispatch.comparison.vs_no_heat_pump.saving_rs_per_day} count fromZero /></dd>
              </div>
            )}
            {dispatch.comparison.vs_run_on_demand && (
              <div className="flex items-baseline justify-between gap-2">
                <dt className="text-muted">Saving vs run on demand</dt>
                <dd><Valued v={dispatch.comparison.vs_run_on_demand.saving_rs_per_day} count fromZero /></dd>
              </div>
            )}
          </dl>
          <dl className="space-y-1 border-t border-line pt-2 text-[12px]">
            <div className="flex items-baseline justify-between gap-2"><dt className="text-muted">Fuel</dt><dd><Valued v={t.fuel_gj_per_day} count /></dd></div>
            <div className="flex items-baseline justify-between gap-2"><dt className="text-muted">Electricity used</dt><dd><Valued v={t.hp_elec_kwh_per_day} count /></dd></div>
            <div className="flex items-baseline justify-between gap-2"><dt className="text-muted">Peak demand</dt><dd><Valued v={t.peak_kva} count /></dd></div>
            <div className="flex items-baseline justify-between gap-2"><dt className="text-muted">Billed demand</dt><dd><Valued v={t.billed_kva} count /></dd></div>
            <div className="flex items-baseline justify-between gap-2"><dt className="text-muted">Demand charge</dt><dd><Valued v={t.demand_charge_rs_per_day} count /></dd></div>
          </dl>
        </>
      ) : (
        <div className="rounded-md border border-peak bg-[color-mix(in_srgb,var(--peak)_8%,transparent)] p-3 text-[13px]" data-testid="infeasible-card">
          <div className="font-display font-semibold text-peak">No workable plan for this day</div>
          <p className="mt-1"><Sentence message={plan.message} parts={plan.message_parts} /></p>
        </div>
      )}

      <div className="border-t border-line pt-2">
        <Checks checks={plan.checks} parts={plan.check_parts} />
      </div>

      <div className="mt-auto space-y-2 border-t border-line pt-3">
        <div className="flex gap-2">
          <button type="button" className="min-h-11 flex-1 rounded-md bg-ember px-3 font-semibold text-bg disabled:cursor-not-allowed disabled:opacity-40"
            disabled={infeasible} aria-describedby={infeasible ? blockedId : undefined}
            onClick={() => setDecision({ kind: "accepted", at: clock(new Date().getHours() * 60 + new Date().getMinutes()) })}>
            Accept
          </button>
          <button type="button" className="min-h-11 flex-1 rounded-md border border-line px-3 text-muted disabled:cursor-not-allowed"
            disabled aria-describedby={modifyId}>
            Modify
          </button>
          <button type="button" className="min-h-11 flex-1 rounded-md border border-line px-3"
            onClick={() => setRejecting(true)}>
            Reject
          </button>
        </div>
        {infeasible && <p id={blockedId} className="text-[11px] text-peak">Nothing to accept: the engine found no workable plan.</p>}
        <p id={modifyId} className="text-[11px] text-muted">Modify needs engine support for a heat-pump cap and a cut-off time; not built yet.</p>
        {rejecting && (
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setDecision({ kind: "rejected", reason: reason.trim() || "no reason given" }); setRejecting(false); }}>
            <label className="sr-only" htmlFor="reject-reason">Reason for rejecting</label>
            <input id="reject-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="One line: why reject?"
              className="min-h-11 min-w-0 flex-1 rounded-md border border-line bg-panel-sunk px-2 text-[13px]" />
            <button type="submit" className="min-h-11 rounded-md border border-line px-3">Reject plan</button>
          </form>
        )}
        <p role="status" className="min-h-[18px] text-[12px] text-muted" data-testid="decision-status">
          <AnimatePresence mode="wait" initial={false}>
            {decision.kind !== "none" && (
              <motion.span key={decision.kind} {...fade} className="block">
                {decision.kind === "accepted" && `Accepted ${decision.at}. Nothing is sent to equipment in this prototype.`}
                {decision.kind === "rejected" && `Rejected: ${decision.reason}. The plan stays as it was; nothing is sent to equipment.`}
              </motion.span>
            )}
          </AnimatePresence>
        </p>
      </div>
    </motion.aside>
  );
}
