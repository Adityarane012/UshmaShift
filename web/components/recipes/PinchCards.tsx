"use client";
// The range sanity bar, the "how much we bank" card and the heat-pump placement check (UI_SPEC §4.4). The checks and
// the share are the engine's; only positions on the bar are worked out here.
import { Valued } from "@/components/ui/Valued";
import type { Intensity, PinchSection } from "@/lib/types";

export function RangeBar({ intensity }: { intensity: Intensity }) {
  const low = intensity.low_mj_per_kg.value;
  const high = intensity.high_mj_per_kg.value;
  const at = Math.min(100, Math.max(0, ((intensity.fuel_mj_per_kg_fabric.value - low) / (high - low)) * 100));
  return (
    <div className="mt-4" data-testid="range-bar" data-within={intensity.within_published_range}>
      <p className="text-[13px]">
        Compiled bath heat, as fuel: <Valued v={intensity.fuel_mj_per_kg_fabric} />{" "}
        {intensity.within_published_range ? (
          <span>is inside the published range.</span>
        ) : (
          <span className="text-solar">is outside the published range — check recipes.</span>
        )}
      </p>
      <div className="relative mt-2 h-2 rounded-full bg-panel-sunk" aria-hidden>
        <div className={`absolute -inset-y-1 w-[3px] ${intensity.within_published_range ? "bg-text" : "bg-solar"}`} style={{ left: `calc(${at}% - 1px)` }} />
      </div>
      <div className="mt-1 flex justify-between text-[12px] text-muted">
        <span><Valued v={intensity.low_mj_per_kg} /></span>
        <span><Valued v={intensity.high_mj_per_kg} /></span>
      </div>
    </div>
  );
}

const REASONS = [
  "Batches drain when the next fill is not ready.",
  "Dye liquor fouls the exchanger.",
  "The treatment plant limits what can be held back.",
  "There is little room for tanks and pipework.",
];

export function BankCard({ pinch }: { pinch: PinchSection }) {
  return (
    <section className="card p-4" aria-labelledby="bank-h" data-testid="bank-card">
      <h2 id="bank-h" className="font-display text-[18px] font-semibold">How much of it the plan counts on</h2>
      <dl className="mt-2 text-[13px]">
        <div className="flex justify-between gap-2 py-1"><dt className="text-muted">Recoverable in theory</dt><dd><Valued v={pinch.recoverable_gj_per_day} /></dd></div>
        <div className="flex justify-between gap-2 border-t border-line py-1"><dt className="text-muted">Stage two plan claims</dt><dd><Valued v={pinch.claimed_gj_per_day} /></dd></div>
        {pinch.claimed_share_of_recoverable && (
          <div className="flex justify-between gap-2 border-t border-line py-1"><dt className="text-muted">Share claimed</dt><dd><Valued v={pinch.claimed_share_of_recoverable} size="M" /></dd></div>
        )}
      </dl>
      <ul className="mt-2 list-disc pl-4 text-[12px] text-muted">
        {REASONS.map((r) => <li key={r}>{r}</li>)}
      </ul>
    </section>
  );
}

export function PlacementCheck({ pinch }: { pinch: PinchSection }) {
  const p = pinch.placement;
  if (!p) return null;
  const row = (ok: boolean, words: string, children: React.ReactNode) => (
    <li className="relative border-t border-line py-2" data-ok={ok}>
      <span aria-hidden className={ok ? "text-recovered" : "text-peak"}>{ok ? "✓" : "✗"}</span>{" "}
      <span>{words}</span> <span className="sr-only left-0 top-0">{ok ? "passes" : "fails"}</span>
      <div className="text-[12px] text-muted">{children}</div>
    </li>
  );
  return (
    <section className="card p-4" aria-labelledby="place-h" data-testid="placement">
      <h2 id="place-h" className="font-display text-[18px] font-semibold">Check where the heat pump sits</h2>
      <ul className="mt-2 text-[13px]">
        {row(p.source_outside_pinch_streams, "Its source is effluent below the discharge target",
          <>cooled further from <Valued v={p.source_inlet_c} /></>)}
        {row(p.sink_above_pinch, "Its sink is above the pinch region", <>water up to <Valued v={p.sink_temp_c} /></>)}
      </ul>
    </section>
  );
}
