"use client";
// Fuel-Switch Planner (UI_SPEC §4.3): should I buy a heat pump, and what is the most I should pay?
// Live: every change asks the engine (one request at a time, newest wins). Offline: sliders select the nearest
// precomputed grid point. Either way the UI shows engine values only.
import { motion } from "motion/react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { demoScroll, useDemoStep } from "@/components/demo/DemoProvider";
import { Controls } from "@/components/planner/Controls";
import { Headroom } from "@/components/planner/Headroom";
import { SensitivityChart } from "@/components/planner/SensitivityChart";
import { Sizing, StagedPlan } from "@/components/planner/StagedAndSizing";
import { VerdictCard } from "@/components/planner/VerdictCard";
import { ApiError, loadPlannerGrid, loadScenario, plan } from "@/lib/api";
import { coalSweep } from "@/lib/demo";
import { nearestGridPoint } from "@/lib/grid";
import { latestOnly } from "@/lib/latest-only";
import { enter } from "@/lib/motion";
import { entered, viewFromDecision, viewFromGrid, type PlanView } from "@/lib/plan-view";
import { parseQuoteLakh } from "@/lib/quote";
import { useSource } from "@/lib/source-context";
import type { PlanRequest, PlanResponse, PlannerGrid, ScenarioPayload } from "@/lib/types";

interface Answer {
  res: PlanResponse;
  coalValue: number;
  paybackValue: number;
}

export function PlannerScreen() {
  const { setSource, setHeader } = useSource();
  const [ref, setRef] = useState<ScenarioPayload | null>(null);
  const [grid, setGrid] = useState<PlannerGrid | null>(null);
  const [mode, setMode] = useState<"api" | "offline">("api");
  const [error, setError] = useState<string | null>(null);
  const [coal, setCoal] = useState<number | null>(null);
  const [payback, setPayback] = useState<number | null>(null);
  const [window, setWindow] = useState("solar");
  const [quoteText, setQuoteText] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [liveError, setLiveError] = useState<string | null>(null);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    Promise.all([loadScenario("reference_day"), loadPlannerGrid()])
      .then(([{ data, source }, { data: g, source: gridSource }]) => {
        if (!alive.current) return;
        const src = source === "api" && gridSource === "api" ? "api" : "offline";
        setRef(data);
        setGrid(g);
        setMode(src);
        setSource(src);
        setHeader({ plantName: data.plant.name, cluster: data.plant.cluster, tariffId: data.tariff.id,
          tariffVerified: data.tariff.verified, scenarioTitle: "Fuel-switch planner" });
        setCoal(data.plant.inputs.find((i) => i.field === "coal_rs_per_kg")?.value.value ?? null);
        setPayback(data.planner.payback_target_years.value);
        setWindow(data.planner.run_window);
      })
      .catch((e: unknown) => alive.current && setError(e instanceof Error ? e.message : String(e)));
    return () => { alive.current = false; };
  }, [setHeader, setSource]);

  const quote = useMemo(() => parseQuoteLakh(quoteText), [quoteText]);
  const quoteRs = quote.kind === "ok" ? quote.rupees : undefined;
  const quoteBlocked = quote.kind === "invalid";

  const runner = useMemo(() => latestOnly<PlanRequest, PlanResponse>(
    (body) => plan(body),
    (res, body) => {
      if (!alive.current) return;
      setLiveError(null);
      setAnswer({ res, coalValue: body.coal_rs_per_kg, paybackValue: body.payback_target_years });
    },
    (e) => {
      if (!alive.current) return;
      if (e instanceof ApiError && e.status === 0) {
        setMode("offline");
        setSource("offline");
      } else setLiveError(e instanceof Error ? e.message : String(e));
    },
  ), [setSource]);

  useEffect(() => {
    if (mode !== "api" || coal === null || payback === null || quoteBlocked) return;
    runner.schedule({ coal_rs_per_kg: coal, run_window: window, payback_target_years: payback, ...(quoteRs ? { quote_rs: quoteRs } : {}) });
  }, [mode, coal, payback, window, quoteRs, quoteBlocked, runner]);

  const view: PlanView | null = useMemo(() => {
    if (!ref || !grid || coal === null || payback === null) return null;
    if (mode === "offline") {
      const pt = nearestGridPoint(grid, coal, payback);
      return pt ? viewFromGrid(grid, pt, window) : null;
    }
    return answer ? viewFromDecision(answer.res.decision, entered(answer.coalValue, "₹/kg"), answer.res.planner.payback_target_years) : null;
  }, [ref, grid, mode, coal, payback, window, answer]);

  // demo step 7: walk the coal price from the bottom of the slider to the top and back to the plant's price.
  // `window` here is the chosen run window, so the browser's timers are reached through globalThis.
  const sweep = useRef<ReturnType<typeof setTimeout> | null>(null);
  const stopSweep = useCallback(() => {
    if (sweep.current !== null) globalThis.clearTimeout(sweep.current);
    sweep.current = null;
  }, []);
  useEffect(() => stopSweep, [stopSweep]);
  useDemoStep("planner", ref !== null && grid !== null && coal !== null, () => {
    if (!ref) return;
    stopSweep();
    setWindow(ref.planner.run_window);
    setPayback(ref.planner.payback_target_years.value);
    setQuoteText("");
    demoScroll("verdict");
    const stops = coalSweep(ref.plant.inputs.find((i) => i.field === "coal_rs_per_kg")?.value.value ?? coal!);
    const show = (i: number) => {
      const { coalRsPerKg, holdMs } = stops[i]!;
      setCoal(coalRsPerKg);
      sweep.current = i + 1 < stops.length ? globalThis.setTimeout(() => show(i + 1), holdMs) : null;
    };
    show(0);
  });
  /** Any change by hand ends the walk. */
  const byHand = <T,>(set: (v: T) => void) => (v: T) => {
    stopSweep();
    set(v);
  };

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
  if (!ref || !grid || coal === null || payback === null) {
    return (
      <div className="grid gap-3 p-4 lg:grid-cols-12" aria-busy="true" aria-label="Loading the planner">
        <div className="h-[420px] rounded-md bg-panel-sunk lg:col-span-4" />
        <div className="h-[420px] rounded-md bg-panel-sunk lg:col-span-8" />
      </div>
    );
  }

  const planner = mode === "api" && answer ? answer.res.planner : ref.planner;
  const plantCoal = ref.plant.inputs.find((i) => i.field === "coal_rs_per_kg")?.value.value ?? coal;
  const pvPrice = ref.plant.inputs.find((i) => i.field === "pv_rs_per_kwh")?.value;

  return (
    <div className="h-full overflow-y-auto p-4 sm:p-6" data-mode={mode}>
      <h1 className="mb-4 font-display text-[28px] font-semibold leading-[34px]">Should we buy a heat pump?</h1>
      <div className="grid gap-4 lg:grid-cols-12">
        <motion.div {...enter(0)} className="lg:col-span-4">
          <Controls coal={coal} onCoal={byHand(setCoal)} plantCoal={plantCoal} payback={payback} onPayback={byHand(setPayback)}
            plantPayback={ref.planner.payback_target_years.value} window={window} onWindow={byHand(setWindow)}
            windowCost={planner.window_cost_rs_per_gj} pvPrice={pvPrice} quoteText={quoteText} onQuoteText={byHand(setQuoteText)}
            quote={quote} offline={mode === "offline"} />
        </motion.div>
        <motion.div {...enter(1)} className="space-y-3 lg:col-span-8" aria-busy={view === null} data-demo="verdict">
          {view ? (
            <VerdictCard v={view} window={window} tariff={ref.tariff} offline={mode === "offline"} />
          ) : (
            <div className="h-[260px] rounded-md bg-panel-sunk" aria-label="Waiting for the engine" />
          )}
          {liveError && <p role="alert" className="text-[13px] text-peak" data-testid="plan-error">{liveError}</p>}
          <p className="text-[12px] text-muted" data-testid="honesty-line">
            Estimate from a top-down model with {planner.assumption_keys.length} assumptions. The dispatcher&apos;s
            day-by-day result differs: <Link href="/dispatch" className="underline">see the Dispatcher</Link>.
          </p>
        </motion.div>
        <StagedPlan planner={planner} />
        <Sizing planner={planner} needsEngine={mode === "offline" && window !== ref.planner.run_window && window !== "pv"} />
        <Headroom planner={planner} />
        <SensitivityChart grid={grid} payback={view ? view.target.value : payback} coal={view ? view.coal.value : coal}
          quote={view?.quote ?? null} />
      </div>
    </div>
  );
}
