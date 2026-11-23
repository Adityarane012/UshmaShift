"use client";
// The Planner's inputs (UI_SPEC §4.3): coal price, run window, payback target, vendor quote. Slider steps and ranges
// come from lib/limits.ts. Every window option shows the engine's ₹/GJ for that window; the quote field takes lakh.
import { useId, useState, type KeyboardEvent } from "react";
import { ProvenanceChip, Valued } from "@/components/ui/Valued";
import { formatNumber } from "@/lib/format";
import { COAL_LIMITS, PAYBACK_LIMITS, QUOTE_LIMITS } from "@/lib/limits";
import { entered } from "@/lib/plan-view";
import type { QuoteInput } from "@/lib/quote";
import type { Valued as V } from "@/lib/types";

const WINDOWS = [
  { id: "solar", label: "Solar" },
  { id: "normal", label: "Normal" },
  { id: "peak", label: "Peak" },
  { id: "pv", label: "Own PV" },
] as const;

interface Limits { min: number; max: number; step: number }

function NumberSlider({ label, unit, value, onChange, limits, mark, markLabel }: {
  label: string; unit: string; value: number; onChange: (v: number) => void; limits: Limits; mark: number; markLabel: string;
}) {
  const id = useId();
  const [text, setText] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const clamp = (n: number) => Math.min(limits.max, Math.max(limits.min, Math.round(n / limits.step) * limits.step));
  const commit = (raw: string) => {
    const n = Number(raw);
    setText(null);
    if (!Number.isFinite(n) || raw.trim() === "") return setNote(null);
    const c = clamp(n);
    setNote(c === n ? null : `Set to ${formatNumber(c, unit).number}, the nearest step in ${formatNumber(limits.min, unit).number}–${formatNumber(limits.max, unit).number}.`);
    onChange(c);
  };
  const markPct = ((mark - limits.min) / (limits.max - limits.min)) * 100;
  return (
    <div>
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={id} className="text-[13px] text-muted">{label}</label>
        <input aria-label={`${label}, typed`} inputMode="decimal" value={text ?? String(value)}
          onChange={(e) => setText(e.target.value)} onBlur={(e) => commit(e.target.value)}
          onKeyDown={(e: KeyboardEvent<HTMLInputElement>) => e.key === "Enter" && commit(e.currentTarget.value)}
          className="min-h-11 w-20 rounded-md border border-line bg-panel-sunk px-2 text-right font-mono tabular-nums" />
      </div>
      <input id={id} type="range" min={limits.min} max={limits.max} step={limits.step} value={value}
        onChange={(e) => { setNote(null); onChange(Number(e.target.value)); }}
        className="mt-1 h-11 w-full accent-[var(--ember)]" aria-valuetext={formatNumber(value, unit).number} />
      <div className="relative -mt-1 h-4 text-[11px] text-muted" aria-hidden>
        <span className="absolute -translate-x-1/2 whitespace-nowrap" style={{ left: `${markPct}%` }}>▲ {markLabel}</span>
      </div>
      {note && <p className="mt-1 text-[11px] text-muted" data-testid={`${id}-note`}>{note}</p>}
    </div>
  );
}

export interface ControlsProps {
  coal: number; onCoal: (v: number) => void; plantCoal: number;
  payback: number; onPayback: (v: number) => void; plantPayback: number;
  window: string; onWindow: (w: string) => void;
  windowCost: Record<string, V>; pvPrice: V | undefined;
  quoteText: string; onQuoteText: (t: string) => void; quote: QuoteInput;
  offline: boolean;
}

const QUOTE_REASON: Record<string, string> = {
  not_a_number: "Enter a number, in lakh.",
  not_positive: "Enter an amount above zero, in lakh.",
  too_large: `Too large: the most accepted is ${formatNumber(QUOTE_LIMITS.max, "₹").number}.`,
};

export function Controls(p: ControlsProps) {
  const quoteId = useId();
  const onRadioKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const i = WINDOWS.findIndex((w) => w.id === p.window);
    const next = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
    if (!next) return;
    e.preventDefault();
    const target = WINDOWS[(i + next + WINDOWS.length) % WINDOWS.length]!;
    p.onWindow(target.id);
    e.currentTarget.querySelector<HTMLElement>(`[data-window="${target.id}"]`)?.focus();
  };
  return (
    <section className="card space-y-5 p-5" aria-label="Planner inputs">
      <NumberSlider label="Coal price" unit="₹/kg" value={p.coal} onChange={p.onCoal} limits={COAL_LIMITS}
        mark={p.plantCoal} markLabel="your plant" />

      <div>
        <div id="window-label" className="mb-1 text-[13px] text-muted">Run the heat pump in</div>
        <div role="radiogroup" aria-labelledby="window-label" onKeyDown={onRadioKey} className="grid grid-cols-2 gap-2">
          {WINDOWS.map((w) => {
            const selected = p.window === w.id;
            const cost = p.windowCost[w.id];
            return (
              <div key={w.id} className="relative">
                <button type="button" role="radio" aria-checked={selected} data-window={w.id}
                  tabIndex={selected ? 0 : -1} onClick={() => p.onWindow(w.id)}
                  className={`min-h-14 w-full rounded-md border px-3 py-2 text-left ${selected ? "border-ember bg-panel-sunk" : "border-line"}`}>
                  <span className="block text-[13px]">{w.label}</span>
                  <Valued v={cost} chip={false} />
                </button>
                {cost && <span className="absolute right-2 top-2"><ProvenanceChip v={cost} dot /></span>}
              </div>
            );
          })}
        </div>
        {p.window === "pv" && p.pvPrice && (
          <p className="mt-2 flex flex-wrap items-center gap-x-2 text-[12px] text-muted" data-testid="pv-price">
            Own solar electricity is assumed to cost <Valued v={p.pvPrice} />
          </p>
        )}
      </div>

      <NumberSlider label="Payback target" unit="years" value={p.payback} onChange={p.onPayback} limits={PAYBACK_LIMITS}
        mark={p.plantPayback} markLabel="your target" />

      <div>
        <label htmlFor={quoteId} className="text-[13px] text-muted">Vendor quote, in lakh</label>
        <input id={quoteId} inputMode="decimal" value={p.quoteText} onChange={(e) => p.onQuoteText(e.target.value)}
          disabled={p.offline} placeholder="e.g. 30"
          aria-invalid={p.quote.kind === "invalid"} aria-describedby={`${quoteId}-hint`}
          className="mt-1 min-h-11 w-full rounded-md border border-line bg-panel-sunk px-2 font-mono tabular-nums disabled:opacity-50" />
        <p id={`${quoteId}-hint`} className="mt-1 text-[11px] text-muted">
          {p.offline
            ? "Needs the live engine: payback for a quote is calculated there."
            : "Enter a quote to see payback."}
        </p>
        {p.quote.kind === "invalid" && (
          <p role="alert" className="mt-1 text-[12px] text-peak" data-testid="quote-error">{QUOTE_REASON[p.quote.reason]}</p>
        )}
        {p.quote.kind === "ok" && <p className="mt-1 text-[11px] text-muted">Sent as <Valued v={entered(p.quote.rupees, "₹")} chip={false} /></p>}
      </div>
    </section>
  );
}

