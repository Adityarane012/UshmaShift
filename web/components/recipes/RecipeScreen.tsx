"use client";
// Recipe & Pinch (UI_SPEC §4.4): where does the heat go, and how much can come back? Everything shown is the engine's:
// the compiled day, its pinch curves already placed on one axis, the Stage 2 share and the range check.
import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { demoScroll, useDemoStep } from "@/components/demo/DemoProvider";
import { BatchGantt } from "@/components/recipes/BatchGantt";
import { CompiledHeat } from "@/components/recipes/CompiledHeat";
import { CompositeChart } from "@/components/recipes/CompositeChart";
import { BankCard, PlacementCheck, RangeBar } from "@/components/recipes/PinchCards";
import { loadScenario } from "@/lib/api";
import { enter } from "@/lib/motion";
import { useSource } from "@/lib/source-context";
import type { ScenarioPayload } from "@/lib/types";

export function RecipeScreen() {
  const { setSource, setHeader } = useSource();
  const [data, setData] = useState<ScenarioPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    loadScenario("reference_day")
      .then(({ data: d, source }) => {
        if (!alive) return;
        setData(d);
        setSource(source);
        setHeader({ plantName: d.plant.name, cluster: d.plant.cluster, tariffId: d.tariff.id,
          tariffVerified: d.tariff.verified, scenarioTitle: "Recipe & Pinch" });
      })
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => { alive = false; };
  }, [setHeader, setSource]);

  useDemoStep("recipes", data !== null, () => demoScroll("compiled-heat"));
  useDemoStep("pinch", data !== null, () => demoScroll("pinch"));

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
  if (!data) return <div className="m-4 h-[420px] rounded-md bg-panel-sunk" aria-busy="true" aria-label="Loading the recipes" />;

  return (
    <div className="h-full overflow-y-auto p-4 sm:p-6">
      <h1 className="mb-4 font-display text-[28px] font-semibold leading-[34px]">Where does the heat go, and how much can come back?</h1>
      {data.batches.length === 0 ? (
        <p className="card max-w-xl p-4" data-testid="no-batches">There are no batches in this day&apos;s plan.</p>
      ) : (
        <div className="grid gap-4 lg:grid-cols-12">
          <motion.section {...enter(0)} className="card p-4 lg:col-span-12" aria-labelledby="gantt-h">
            <h2 id="gantt-h" className="font-display text-[18px] font-semibold">Each batch asks for heat at its own time</h2>
            <BatchGantt batches={data.batches} effluent={data.effluent} tariff={data.tariff} />
          </motion.section>
          <motion.section {...enter(1)} className="card p-4 lg:col-span-12" aria-labelledby="heat-h" data-demo="compiled-heat">
            <h2 id="heat-h" className="font-display text-[18px] font-semibold">The day's bath heat, by temperature</h2>
            <CompiledHeat demand={data.demand} tariff={data.tariff} />
            <RangeBar intensity={data.pinch.intensity} />
          </motion.section>
          <motion.section {...enter(2)} className="card p-4 lg:col-span-8" aria-labelledby="pinch-h" data-demo="pinch">
            <h2 id="pinch-h" className="font-display text-[18px] font-semibold">Hot drains can warm cold fills</h2>
            <CompositeChart pinch={data.pinch} />
          </motion.section>
          <motion.div {...enter(3)} className="space-y-4 lg:col-span-4">
            <BankCard pinch={data.pinch} />
            <PlacementCheck pinch={data.pinch} />
          </motion.div>
        </div>
      )}
    </div>
  );
}
