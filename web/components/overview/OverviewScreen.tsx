"use client";
// Owner Overview (UI_SPEC §4.1): what is my heat costing me, and what do I do first? Loads the whole scenario
// (live or offline); every figure is the engine's.
import { useEffect, useState } from "react";
import { demoScroll, useDemoStep } from "@/components/demo/DemoProvider";
import { ActionsList } from "@/components/overview/ActionsList";
import { ClockFlipBars } from "@/components/overview/ClockFlipBars";
import { HeatClock } from "@/components/overview/HeatClock";
import { KpiTiles } from "@/components/overview/KpiTiles";
import { SecHero } from "@/components/overview/SecHero";
import { loadScenario } from "@/lib/api";
import { useSource } from "@/lib/source-context";
import type { ScenarioPayload } from "@/lib/types";

export function OverviewScreen({ scenarioId }: { scenarioId: string }) {
  const { setSource, setHeader } = useSource();
  const [s, setS] = useState<ScenarioPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    loadScenario(scenarioId)
      .then(({ data, source }) => {
        if (!live) return;
        setS(data);
        setSource(source);
        setHeader({ plantName: data.plant.name, cluster: data.plant.cluster, tariffId: data.tariff.id,
          tariffVerified: data.tariff.verified, scenarioTitle: data.scenario.title });
      })
      .catch((e: unknown) => live && setError(e instanceof Error ? e.message : String(e)));
    return () => { live = false; };
  }, [scenarioId, setHeader, setSource]);

  useDemoStep("clock", s !== null, () => demoScroll("clock-flip"));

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
  if (!s) {
    return (
      <div className="grid gap-3 p-4 lg:grid-cols-12" aria-busy="true" aria-label="Loading the overview">
        {[220, 220, 160].map((h, i) => <div key={i} className="rounded-md bg-panel-sunk lg:col-span-4" style={{ height: h }} />)}
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-4 sm:p-6">
      <h1 className="mb-4 font-display text-[28px] font-semibold leading-[34px]">What is the heat costing us?</h1>
      <div className="grid gap-4 lg:grid-cols-12">
        <SecHero sec={s.overview.sec_mj_per_kg}
          recommended={s.overview.actions.some((a) => a.id === "heat_pump_and_tank" && a.verdict !== "not_yet")} />
        <ClockFlipBars items={s.planner.clock_flip} />
        <KpiTiles kpis={s.overview.kpis} />
        <HeatClock tariff={s.tariff} slots={s.dispatch.plan.slots} slotMinutes={s.demand.slot_minutes} />
        <ActionsList actions={s.overview.actions} heatPumpBreakeven={s.planner.breakeven_capex_rs[s.planner.run_window]} />
      </div>
    </div>
  );
}
