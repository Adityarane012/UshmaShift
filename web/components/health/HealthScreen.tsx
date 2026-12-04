"use client";
// Health (UI_SPEC §4.5): is the boiler wasting coal, and when should it be cleaned? A simulated month from the
// development seed, run through the frozen detectors by the engine. What the engine cannot work out is said, not filled in.
import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { EventList } from "@/components/health/EventList";
import { FoulingTrend } from "@/components/health/FoulingTrend";
import { Valued } from "@/components/ui/Valued";
import { loadHealth, loadScenario } from "@/lib/api";
import { enter } from "@/lib/motion";
import { useSource } from "@/lib/source-context";
import type { HealthPayload } from "@/lib/types";

export function HealthScreen() {
  const { setSource, setHeader } = useSource();
  const [data, setData] = useState<HealthPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    Promise.all([loadHealth(), loadScenario("reference_day")])
      .then(([health, ref]) => {
        if (!alive) return;
        setData(health.data);
        setSource(health.source === "api" && ref.source === "api" ? "api" : "offline");
        setHeader({ plantName: ref.data.plant.name, cluster: ref.data.plant.cluster, tariffId: ref.data.tariff.id,
          tariffVerified: ref.data.tariff.verified, scenarioTitle: "Boiler health" });
      })
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => { alive = false; };
  }, [setHeader, setSource]);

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
  if (!data) return <div className="m-4 h-[420px] rounded-md bg-panel-sunk" aria-busy="true" aria-label="Loading boiler health" />;

  return (
    <div className="h-full overflow-y-auto p-4 sm:p-6">
      <h1 className="mb-1 font-display text-[28px] font-semibold leading-[34px]">Is the boiler wasting coal, and when should it be cleaned?</h1>
      <p className="mb-4 text-[13px] text-muted" data-testid="sim-line">
        A simulated month of <Valued v={data.days} dot />, made with the development seed. No plant data, and not the evaluation.
      </p>
      <div className="grid gap-4 lg:grid-cols-12">
        <motion.section {...enter(0)} className="card p-4 lg:col-span-7" aria-labelledby="trend-h" data-demo="fouling">
          <h2 id="trend-h" className="font-display text-[18px] font-semibold">The stack temperature shows when to clean</h2>
          <FoulingTrend data={data} />
        </motion.section>
        <motion.section {...enter(1)} className="card p-4 lg:col-span-5" aria-labelledby="events-h">
          <h2 id="events-h" className="font-display text-[18px] font-semibold">What the detectors flagged</h2>
          <EventList events={data.events} />
        </motion.section>
        <motion.section {...enter(2)} className="card p-4 lg:col-span-12" aria-labelledby="eff-h" data-testid="efficiency">
          <h2 id="eff-h" className="font-display text-[18px] font-semibold">Boiler efficiency is not shown yet</h2>
          <p className="mt-1 text-[13px] text-muted">{data.efficiency_reason}</p>
        </motion.section>
      </div>
    </div>
  );
}
