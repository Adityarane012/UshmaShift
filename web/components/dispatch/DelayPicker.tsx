"use client";
// "Simulate a delay" (UI_SPEC §4.2, demo step 4). Live: pick batches and a delay, the engine re-plans.
// Offline: only the pre-solved delay scenario is available, and the panel says so.
import { motion } from "motion/react";
import { useState } from "react";
import { Valued } from "@/components/ui/Valued";
import { clock } from "@/lib/format";
import { DELAY_OPTIONS_MIN } from "@/lib/limits";
import { pop } from "@/lib/motion";
import type { BatchOut } from "@/lib/types";

/** Batches and delay chosen in advance (demo step 4), so that one key press re-plans. */
export interface DelayPreset {
  batchIds: string[];
  delayMin: number;
}

interface Props {
  preset?: DelayPreset | null;
  batches: BatchOut[];
  offline: boolean;
  pending: boolean;
  error: string | null;
  offlineTitle: string | null;
  onReplan: (ids: string[], delayMin: number) => void;
  onLoadOffline: () => void;
  onClose: () => void;
}

export function DelayPicker(p: Props) {
  const [picked, setPicked] = useState<string[]>(() => p.preset?.batchIds ?? []);
  const [delay, setDelay] = useState<number>(p.preset?.delayMin ?? DELAY_OPTIONS_MIN[11] ?? DELAY_OPTIONS_MIN[0] ?? 0);
  const toggle = (id: string) => setPicked((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  return (
    <motion.section {...pop} style={{ transformOrigin: "top right" }} role="dialog" aria-label="Simulate a delay"
      className="card absolute right-4 top-12 z-40 w-[380px] max-w-[calc(100vw-2rem)] p-4">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="font-display text-[16px] font-semibold">Simulate a delay</h2>
        <button type="button" onClick={p.onClose} className="min-h-11 min-w-11 rounded-md text-muted" aria-label="Close">✕</button>
      </div>
      {p.offline ? (
        <div className="space-y-3 text-[13px]">
          <p>The engine is not reachable, so only the pre-solved disruption can be shown{p.offlineTitle ? `: ${p.offlineTitle}.` : "."}</p>
          <button type="button" className="min-h-11 w-full rounded-md bg-ember font-semibold text-bg disabled:opacity-40"
            disabled={p.pending} onClick={p.onLoadOffline} autoFocus={Boolean(p.preset)}>
            {p.pending ? "Loading…" : "Show the pre-solved delay"}
          </button>
        </div>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); if (!p.pending && picked.length) p.onReplan(picked, delay); }} className="space-y-3">
          <fieldset>
            <legend className="mb-1 text-[12px] text-muted">Batches to start later</legend>
            <div className="max-h-[220px] space-y-1 overflow-y-auto pr-1">
              {p.batches.map((b) => (
                <label key={b.id} className="flex min-h-9 cursor-pointer items-center gap-2 rounded-md px-1 text-[12px] hover:bg-panel-sunk">
                  <input type="checkbox" checked={picked.includes(b.id)} onChange={() => toggle(b.id)} data-batch={b.id} />
                  <span className="w-8 font-mono">{b.id}</span>
                  <span className="w-8 font-mono text-muted">{b.machine_id}</span>
                  <span className="w-12 font-mono">{clock(b.start_min)}</span>
                  <Valued v={b.kg_fabric} dot />
                </label>
              ))}
            </div>
          </fieldset>
          <label className="flex items-center justify-between gap-2 text-[12px]">
            <span className="text-muted">Delay</span>
            <select value={delay} onChange={(e) => setDelay(Number(e.target.value))}
              className="min-h-11 rounded-md border border-line bg-panel-sunk px-2 font-mono" aria-label="Delay in minutes">
              {DELAY_OPTIONS_MIN.map((m) => <option key={m} value={m}>{`${Math.floor(m / 60)} h ${m % 60} min`}</option>)}
            </select>
          </label>
          <button type="submit" disabled={p.pending || picked.length === 0} autoFocus={Boolean(p.preset)}
            className="min-h-11 w-full rounded-md bg-ember font-semibold text-bg disabled:opacity-40" data-testid="replan">
            {p.pending ? "Re-planning…" : "Re-plan"}
          </button>
        </form>
      )}
      {p.error && <p role="alert" className="mt-2 text-[12px] text-peak">{p.error}</p>}
    </motion.section>
  );
}
