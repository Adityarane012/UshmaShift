"use client";
// Rows are machines, x is the shared 00–24 axis under the tariff ribbon. A segment runs from the step's heat start to
// its drain time (engine minutes); colour is the heat band, hatching marks a step the boiler alone must finish.
// A step past midnight wraps to the start of the day.
import { useState } from "react";
import { TariffRibbon } from "@/components/charts/TariffRibbon";
import { MINUTES_PER_DAY, PLOT_LEFT, PLOT_RIGHT } from "@/components/charts/layout";
import { Valued } from "@/components/ui/Valued";
import { clock, formatValued } from "@/lib/format";
import type { BatchOut, EffluentDrain, TariffSection } from "@/lib/types";

const BAND: Record<string, string> = { low: "var(--band-low)", mid: "var(--band-mid)", high: "var(--band-high)" };
const BAND_WORDS: Record<string, string> = { low: "low band", mid: "middle band", high: "high band, needs the boiler" };
const pct = (min: number) => `${(min / MINUTES_PER_DAY) * 100}%`;

/** A clock span as one or two pieces of the cyclic day. */
export function dayPieces(start: number, end: number): [number, number][] {
  const s = ((start % MINUTES_PER_DAY) + MINUTES_PER_DAY) % MINUTES_PER_DAY;
  const length = Math.min(Math.max(end - start, 0), MINUTES_PER_DAY);
  return s + length <= MINUTES_PER_DAY ? [[s, length]] : [[s, MINUTES_PER_DAY - s], [0, s + length - MINUTES_PER_DAY]];
}

export function BatchGantt({ batches, effluent, tariff }: { batches: BatchOut[]; effluent: EffluentDrain[]; tariff: TariffSection }) {
  const [table, setTable] = useState(false);
  const machines = [...new Set(batches.map((b) => b.machine_id))].sort();
  const top = Math.max(...effluent.map((e) => e.volume_m3.value), 0);
  const slotsPerDay = 96;
  const wraps = batches.filter((b) => b.wraps_midnight).length > 0;
  return (
    <div className="mt-2" data-testid="gantt">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-muted">
        <span className="flex flex-wrap gap-3">
          {Object.entries(BAND_WORDS).map(([band, words]) => (
            <span key={band} className="flex items-center gap-1">
              <span aria-hidden className="inline-block h-3 w-3 rounded-sm" style={{ background: BAND[band] }} />{words}
            </span>
          ))}
          <span>triangles: hot water drained</span>
          {wraps && <span>a batch past midnight continues at the start of the day</span>}
        </span>
        <button type="button" onClick={() => setTable((t) => !t)} aria-pressed={table} className="min-h-11 rounded-md border border-line px-3">
          {table ? "View as chart" : "View as table"}
        </button>
      </div>
      {table ? (
        <div className="mt-2 max-h-80 overflow-auto" tabIndex={0} role="region" aria-label="Batches table">
          <table className="w-full text-[12px]">
            <caption className="sr-only">Batches with machine, start and heat</caption>
            <thead>
              <tr className="text-muted">
                {["Batch", "Machine", "Starts", "Fabric", "Heat", "Boiler only"].map((h) => <th key={h} scope="col" className="pr-3 text-left font-normal">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {batches.map((b) => (
                <tr key={b.id} className="border-t border-line">
                  <th scope="row" className="pr-3 text-left font-normal">{b.id}</th>
                  <td className="pr-3">{b.machine_id}</td>
                  <td className="pr-3 font-mono">{clock(b.start_min)}</td>
                  <td className="pr-3"><Valued v={b.kg_fabric} dot /></td>
                  <td className="pr-3"><Valued v={b.heat_kwh_th} dot /></td>
                  <td><Valued v={b.boiler_only_kwh_th} dot /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="mt-3 overflow-x-auto">
          <div className="min-w-[640px]">
            <TariffRibbon tariff={tariff} showPrices={false} />
            <div role="img" aria-label="Batches by machine over the day. Heating overlaps on several machines at once, and drains happen all day.">
              {machines.map((m) => (
                <div key={m} className="flex items-center border-b border-line py-1" data-machine={m}>
                  <span className="shrink-0 font-mono text-[11px] text-muted" style={{ width: PLOT_LEFT }}>{m}</span>
                  <div className="relative h-6 flex-1" style={{ marginRight: PLOT_RIGHT }}>
                    {batches.filter((b) => b.machine_id === m).flatMap((b) =>
                      b.steps.flatMap((s) =>
                        dayPieces(s.heat_start_min, s.drain_min.value).map(([from, length], i) => (
                          <span key={`${b.id}-${s.seq}-${i}`} data-segment={b.id} className="absolute inset-y-1 rounded-[2px] border border-panel"
                            title={`${b.id} ${s.name}: ${clock(s.heat_start_min)} to ${clock(s.drain_min.value)}, ${formatValued(s.target_temp_c).number} °C`}
                            style={{ left: pct(from), width: pct(length), background: s.boiler_only_kwh_th.value > 0
                              ? `repeating-linear-gradient(45deg, ${BAND[s.band]} 0 3px, var(--panel) 3px 5px)` : BAND[s.band] }} />
                        ))))}
                    {effluent.filter((e) => batches.find((b) => b.id === e.batch_id)?.machine_id === m).map((e) => {
                      const size = top > 0 ? 4 + 5 * (e.volume_m3.value / top) : 4;
                      return (
                        <span key={`${e.batch_id}-${e.step_name}`} data-drain="" className="absolute -bottom-1"
                          title={`${e.batch_id} drains at ${formatValued(e.temp_c).number} °C`}
                          style={{ left: `calc(${(e.slot / slotsPerDay) * 100}% - ${size / 2}px)`, width: 0, height: 0,
                            borderLeft: `${size / 2}px solid transparent`, borderRight: `${size / 2}px solid transparent`,
                            borderTop: `${size}px solid var(--text)` }} />
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
            <div className="flex justify-between font-mono text-[10px] text-muted" style={{ marginLeft: PLOT_LEFT, marginRight: PLOT_RIGHT }} aria-hidden>
              {["00:00", "06:00", "12:00", "18:00", "24:00"].map((t) => <span key={t}>{t}</span>)}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
