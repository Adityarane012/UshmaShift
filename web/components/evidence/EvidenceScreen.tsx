"use client";
// Evidence (UI_SPEC §4.6): why should anyone believe this? The committed final evaluation, as the engine tagged it,
// with its limits beside the figures. Nothing is computed here except bar positions. Rupees, fuel and electricity
// stay in separate rows (invariant 2).
import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { demoScroll, useDemoStep } from "@/components/demo/DemoProvider";
import { AssumptionRegister } from "@/components/evidence/AssumptionRegister";
import { ComparisonTable } from "@/components/evidence/ComparisonTable";
import { DayStrip } from "@/components/evidence/DayStrip";
import { DetectorTable, FoulingAndMv } from "@/components/evidence/Checks";
import { Valued } from "@/components/ui/Valued";
import { loadEvidence, loadScenario } from "@/lib/api";
import { enter } from "@/lib/motion";
import { useSource } from "@/lib/source-context";
import type { EvidencePayload, PlantInput } from "@/lib/types";

export function EvidenceScreen() {
  const { setSource, setHeader } = useSource();
  const [data, setData] = useState<EvidencePayload | null>(null);
  const [inputs, setInputs] = useState<PlantInput[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    Promise.all([loadEvidence(), loadScenario("reference_day")])
      .then(([ev, ref]) => {
        if (!alive) return;
        setData(ev.data);
        setInputs(ref.data.plant.inputs);
        setSource(ev.source === "api" && ref.source === "api" ? "api" : "offline");
        setHeader({ plantName: ref.data.plant.name, cluster: ref.data.plant.cluster, tariffId: ref.data.tariff.id,
          tariffVerified: ref.data.tariff.verified, scenarioTitle: "Evidence" });
      })
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => { alive = false; };
  }, [setHeader, setSource]);

  useDemoStep("close", data !== null, () => demoScroll("evaluation"));

  if (error) {
    return (
      <div className="p-6">
        <div className="card max-w-xl border-peak p-4" role="alert" data-testid="engine-error">
          <div className="font-display font-semibold text-peak">The data could not be shown</div>
          <p className="mt-1 text-[13px]">{error}</p>
        </div>
      </div>
    );
  }
  if (!data) {
    return <div className="m-4 h-[420px] rounded-md bg-panel-sunk" aria-busy="true" aria-label="Loading the evidence" />;
  }

  return (
    <div className="h-full overflow-y-auto p-4 sm:p-6">
      <h1 className="mb-1 font-display text-[28px] font-semibold leading-[34px]">How far can these numbers be trusted?</h1>
      {!data.available || !data.run || !data.day_counts || !data.day_strip || !data.mv || !data.fouling ? (
        <p className="card mt-4 max-w-xl p-4" data-testid="no-evaluation">The final evaluation has not been run yet.</p>
      ) : (
        <>
          <p className="mb-4 text-[13px] text-muted" data-testid="run-line">
            One simulated evaluation: <Valued v={data.run.runs} dot /> of <Valued v={data.run.days_per_run} dot /> each. Detectors
            frozen at <span className="font-mono">{data.run.freeze_tag}</span> before the evaluation seed was made.
          </p>
          <div className="grid gap-4 lg:grid-cols-12">
            <motion.section {...enter(0)} className="card p-4 lg:col-span-12" aria-labelledby="limits-h" data-testid="caveats">
              <h2 id="limits-h" className="font-display text-[18px] font-semibold">Read these limits first</h2>
              <ul className="mt-2 grid gap-x-6 gap-y-1 text-[13px] lg:grid-cols-2">
                {data.caveats.map((c) => (
                  <li key={c.id} data-caveat={c.id} className={c.id === "demand_charge" || c.id === "not_blind" ? "text-solar" : ""}>
                    {c.text}
                    {c.id === "demand_charge" && data.demand_charge && (
                      <> The tariff&apos;s demand charge rate is <Valued v={data.demand_charge} />.</>
                    )}
                  </li>
                ))}
              </ul>
            </motion.section>

            <motion.section {...enter(1)} className="card p-4 lg:col-span-12" aria-labelledby="money-h" data-demo="evaluation">
              <h2 id="money-h" className="font-display text-[18px] font-semibold">The plan against two baselines, day by day</h2>
              <p className="mt-1 text-[12px] text-muted">
                Typical day, with the low and high ends of the spread across runs. Days costlier than no heat pump:{" "}
                <Valued v={data.day_counts.losing_vs_no_heat_pump} dot />; costlier than run on demand:{" "}
                <Valued v={data.day_counts.losing_vs_run_on_demand} dot />; infeasible: <Valued v={data.day_counts.infeasible} dot />; out
                of <Valued v={data.day_counts.evaluated} dot />.
              </p>
              <div className="mt-3 grid gap-4 xl:grid-cols-2">
                {data.comparisons.map((c) => <ComparisonTable key={c.id} comparison={c} />)}
              </div>
              <DayStrip strip={data.day_strip} />
            </motion.section>

            <motion.section {...enter(2)} className="card p-4 lg:col-span-7" aria-labelledby="detect-h">
              <h2 id="detect-h" className="font-display text-[18px] font-semibold">How many faults the detectors catch</h2>
              <DetectorTable detectors={data.detectors} falseAlarms={data.false_alarms_per_30_days} />
            </motion.section>

            <motion.section {...enter(3)} className="card p-4 lg:col-span-5" aria-labelledby="mv-h">
              <h2 id="mv-h" className="font-display text-[18px] font-semibold">Savings check and fouling forecast</h2>
              <FoulingAndMv mv={data.mv} fouling={data.fouling} />
            </motion.section>

            <motion.section {...enter(4)} className="card p-4 lg:col-span-12" aria-labelledby="register-h">
              <h2 id="register-h" className="font-display text-[18px] font-semibold">Every input number is tagged</h2>
              <AssumptionRegister inputs={inputs} />
            </motion.section>

            <section className="card p-4 lg:col-span-12" aria-labelledby="missing-h" data-testid="not-reported">
              <h2 id="missing-h" className="font-display text-[18px] font-semibold">What this evaluation does not show</h2>
              <ul className="mt-2 text-[13px]">
                {data.not_reported.map((n) => <li key={n.item}><span className="font-semibold">{n.item}:</span> {n.reason}</li>)}
              </ul>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
