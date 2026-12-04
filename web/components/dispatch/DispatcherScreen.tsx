"use client";
// Dispatcher (UI_SPEC §4.2): what runs when, tomorrow. Shows engine output only; re-plans through the API,
// or the pre-solved delay scenario when the engine is down.
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { demoScroll, useDemoStep } from "@/components/demo/DemoProvider";
import { PlanCharts } from "@/components/charts/PlanCharts";
import { BaselineTable } from "@/components/dispatch/BaselineTable";
import { DecisionPanel } from "@/components/dispatch/DecisionPanel";
import { DelayPicker, type DelayPreset } from "@/components/dispatch/DelayPicker";
import { DiffSummary } from "@/components/dispatch/DiffSummary";
import { Readout } from "@/components/dispatch/Readout";
import { SlotTable } from "@/components/dispatch/SlotTable";
import { Sentence } from "@/components/ui/Sentence";
import { ApiError, loadScenario, loadScenarioFile, replan } from "@/lib/api";
import { changedRuns, type SlotRun } from "@/lib/diff";
import { enter, fade } from "@/lib/motion";
import { useSource } from "@/lib/source-context";
import type { BatchOut, DelayGroup, DispatchSection, PlanDiffOut, ScenarioPayload } from "@/lib/types";

const OFFLINE_DELAY_SCENARIO = "delay_3h";
const HIGHLIGHT_MS = 4000;

interface View {
  dispatch: DispatchSection;
  batches: BatchOut[];
}

interface Replanned {
  diff: PlanDiffOut;
  delays: DelayGroup[];
  ghostHp: number[] | null;
}

export function DispatcherScreen({ scenarioId }: { scenarioId: string }) {
  const { source, setSource, setHeader } = useSource();
  const [base, setBase] = useState<ScenarioPayload | null>(null);
  const [view, setView] = useState<View | null>(null);
  const [replanned, setReplanned] = useState<Replanned | null>(null);
  const [highlight, setHighlight] = useState<SlotRun[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [picker, setPicker] = useState(false);
  const [preset, setPreset] = useState<DelayPreset | null>(null);
  const [pending, setPending] = useState(false);
  const [pickerError, setPickerError] = useState<string | null>(null);
  const [offlineTitle, setOfflineTitle] = useState<string | null>(null);
  const [table, setTable] = useState(false);
  const [cursor, setCursor] = useState(40);
  const pendingRef = useRef(false);

  useEffect(() => {
    let live = true;
    loadScenario(scenarioId)
      .then(({ data, source: src }) => {
        if (!live) return;
        setBase(data);
        setView({ dispatch: data.dispatch, batches: data.batches });
        setSource(src);
        setHeader({ plantName: data.plant.name, cluster: data.plant.cluster, tariffId: data.tariff.id,
          tariffVerified: data.tariff.verified, scenarioTitle: data.scenario.title });
      })
      .catch((e: unknown) => live && setError(e instanceof Error ? e.message : String(e)));
    return () => { live = false; };
  }, [scenarioId, setHeader, setSource]);

  useEffect(() => {
    if (source !== "offline" || offlineTitle) return;
    loadScenarioFile(OFFLINE_DELAY_SCENARIO).then((s) => setOfflineTitle(s.scenario.title), () => undefined);
  }, [source, offlineTitle]);

  const showReplan = useCallback((next: View, diff: PlanDiffOut | null, delays: DelayGroup[]) => {
    const ghost = view?.dispatch.plan.slots?.hp_kw_th.values ?? null;
    setView(next);
    if (diff) {
      setReplanned({ diff, delays, ghostHp: ghost });
      setHighlight(changedRuns(diff.changed_slots));
      window.setTimeout(() => setHighlight([]), HIGHLIGHT_MS);
    }
    setPicker(false);
    setPreset(null);
  }, [view]);

  const onReplan = useCallback(async (ids: string[], delayMin: number) => {
    if (pendingRef.current) return; // a double click sends one request
    pendingRef.current = true;
    setPending(true);
    setPickerError(null);
    try {
      const r = await replan(scenarioId, ids.map((batch_id) => ({ batch_id, delay_min: delayMin })));
      showReplan({ dispatch: r.dispatch, batches: r.batches }, r.disruption?.diff ?? null, r.disruption?.delays ?? []);
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) {
        setSource("offline");
        setPickerError("The engine stopped answering. Showing offline data; only the pre-solved delay is available.");
      } else {
        setPickerError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      pendingRef.current = false;
      setPending(false);
    }
  }, [scenarioId, setSource, showReplan]);

  const onLoadOffline = useCallback(async () => {
    if (pendingRef.current) return;
    pendingRef.current = true;
    setPending(true);
    try {
      const s = await loadScenarioFile(OFFLINE_DELAY_SCENARIO);
      showReplan({ dispatch: s.dispatch, batches: s.batches }, s.disruption?.diff ?? null, s.disruption?.delays ?? []);
    } catch (e) {
      setPickerError(e instanceof Error ? e.message : String(e));
    } finally {
      pendingRef.current = false;
      setPending(false);
    }
  }, [showReplan]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && ["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName)) return;
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        const step = (e.shiftKey ? 4 : 1) * (e.key === "ArrowRight" ? 1 : -1);
        setCursor((c) => (c + step + 96) % 96);
      } else if (e.key === "t" || e.key === "T") setTable((v) => !v);
      else if (e.key === "d" || e.key === "D") setPicker(true);
      else if (e.key === "Escape") setPicker(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // demo mode: step 3 shows the day as planned; step 4 opens the delay with the scripted batches already chosen
  const showOriginal = useCallback(() => {
    if (base) setView({ dispatch: base.dispatch, batches: base.batches });
    setReplanned(null);
    setHighlight([]);
    setPicker(false);
    setPickerError(null);
    setPreset(null);
  }, [base]);
  useDemoStep("dispatch", base !== null, () => {
    showOriginal();
    demoScroll("plan");
  });
  useDemoStep("delay", base !== null, () => {
    showOriginal();
    demoScroll("plan");
    loadScenarioFile(OFFLINE_DELAY_SCENARIO).then((s) => {
      const group = s.disruption?.delays[0];
      if (!group) return;
      setPreset({ batchIds: group.batch_ids, delayMin: group.delay_min.value });
      setPicker(true);
    }, (e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  });

  const contractKva = useMemo(() => base?.plant.inputs.find((i) => i.field === "contract_kva")?.value, [base]);

  if (error) {
    return (
      <div className="p-6">
        <div className="card max-w-xl border-peak p-4" role="alert" data-testid="engine-error">
          <div className="font-display font-semibold text-peak">The data could not be shown</div>
          <p className="mt-1 text-[13px]">{error}</p>
          <button type="button" className="mt-2 min-h-11 rounded-md border border-line px-3"
            onClick={() => navigator.clipboard?.writeText(error)}>Copy details</button>
        </div>
      </div>
    );
  }
  if (!base || !view) {
    return (
      <div className="grid gap-3 p-4" aria-busy="true" aria-label="Loading the plan">
        {[200, 86, 70].map((h) => <div key={h} className="rounded-md bg-panel-sunk" style={{ height: h }} />)}
      </div>
    );
  }

  const plan = view.dispatch.plan;
  const slotMinutes = base.demand.slot_minutes;
  const neverRuns = plan.totals !== null && plan.totals.hp_heat_gj_per_day.value === 0;

  return (
    <div className="relative flex h-full flex-col gap-2 p-3 xl:grid xl:grid-cols-[minmax(0,1fr)_300px] xl:grid-rows-[auto_minmax(0,1fr)]">
      <motion.div {...enter(0)} className="flex items-center gap-3 xl:col-span-2" data-demo="plan">
        <h1 className="font-display text-[20px] font-semibold leading-tight">Make heat at noon. Use it into the evening.</h1>
        <div className="ml-auto flex items-center gap-2">
          <button type="button" onClick={() => setTable((v) => !v)} aria-pressed={table}
            className="min-h-11 rounded-md border border-line px-3 text-[13px]">{table ? "Show charts" : "View as table"}</button>
          <button type="button" onClick={() => setPicker(true)} disabled={plan.status === "infeasible"}
            className="min-h-11 rounded-md border border-ember px-3 text-[13px] text-ember disabled:opacity-40">Simulate a delay</button>
        </div>
      </motion.div>

      <motion.section {...enter(1)} className="flex min-h-0 min-w-0 flex-col gap-2 xl:overflow-y-auto" aria-label="Plan">
        <AnimatePresence initial={false}>
          {replanned && (
            <DiffSummary key="diff" diff={replanned.diff} delays={replanned.delays}
              onDismiss={() => { setView({ dispatch: base.dispatch, batches: base.batches }); setReplanned(null); setHighlight([]); }} />
          )}
        </AnimatePresence>
        {plan.slots ? (
          <>
            {neverRuns && (
              <p className="rounded-md border border-line px-3 py-2 text-[13px]">At these prices the cheapest plan is all boiler.</p>
            )}
            <AnimatePresence mode="wait" initial={false}>
              {table ? (
                <motion.div key="table" {...fade}>
                  <SlotTable slots={plan.slots} slotMinutes={slotMinutes} cursor={cursor} />
                </motion.div>
              ) : (
                <motion.div key="charts" {...fade}>
                  <PlanCharts slots={plan.slots} tariff={base.tariff} slotMinutes={slotMinutes}
                    tankCapacity={view.dispatch.tank_capacity_kwh_th} contractKva={contractKva}
                    billingFloorKva={view.dispatch.billing_floor_kva}
                    cursor={cursor} onCursor={setCursor} highlight={highlight} ghostHp={replanned?.ghostHp ?? null} />
                </motion.div>
              )}
            </AnimatePresence>
            <Readout slots={plan.slots} tariff={base.tariff} slotMinutes={slotMinutes} cursor={cursor} />
          </>
        ) : (
          <div className="rounded-md border border-peak p-4 text-[13px]" data-testid="infeasible-plan">
            <div className="font-display font-semibold text-peak">The dispatcher could not make a plan</div>
            <p className="mt-1"><Sentence message={plan.message} parts={plan.message_parts} /></p>
          </div>
        )}
        <BaselineTable dispatch={view.dispatch} />
      </motion.section>

      <DecisionPanel dispatch={view.dispatch} />

      <AnimatePresence>
        {picker && (
          <DelayPicker key={preset ? "preset" : "picker"} preset={preset} batches={view.batches} offline={source === "offline"} pending={pending} error={pickerError}
            offlineTitle={offlineTitle} onReplan={onReplan} onLoadOffline={onLoadOffline}
            onClose={() => { setPicker(false); setPickerError(null); setPreset(null); }} />
        )}
      </AnimatePresence>
    </div>
  );
}
