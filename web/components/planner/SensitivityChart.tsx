"use client";
// Breakeven capex against the coal price (UI_SPEC §4.3): one line per run window at the current payback target, from
// the engine's precomputed grid. The cursor follows the slider; each window's flip price (engine value) is marked where
// it falls inside the axis, and listed in text for all windows, including ones off the chart.
import { useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceDot, ReferenceLine, ResponsiveContainer, XAxis, YAxis } from "recharts";
import { Valued } from "@/components/ui/Valued";
import { formatNumber } from "@/lib/format";
import { pointsForPayback } from "@/lib/grid";
import { COAL_LIMITS } from "@/lib/limits";
import type { PlannerGrid, Valued as V } from "@/lib/types";

const LINES: Record<string, { label: string; stroke: string }> = {
  solar: { label: "Solar", stroke: "var(--solar)" },
  normal: { label: "Normal", stroke: "var(--muted)" },
  peak: { label: "Peak", stroke: "var(--peak)" },
  pv: { label: "Own PV", stroke: "var(--electric)" },
};

export function SensitivityChart({ grid, payback, coal, quote }: { grid: PlannerGrid; payback: number; coal: number; quote: V | null }) {
  const [table, setTable] = useState(false);
  const points = pointsForPayback(grid, payback);
  const rows = points.map((p) => ({
    coal: p.coal_rs_per_kg.value,
    ...Object.fromEntries(grid.windows.map((w) => [w, p.breakeven_capex_rs[w]?.value])),
  }));
  const rupees = (v: number) => formatNumber(v, "₹").number;
  const inAxis = (x: number) => x >= COAL_LIMITS.min && x <= COAL_LIMITS.max;
  return (
    <section className="card p-5 lg:col-span-12" aria-label="Breakeven against coal price">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-[18px] font-semibold leading-6">Dearer coal makes a heat pump worth more</h2>
        <button type="button" onClick={() => setTable((t) => !t)} aria-pressed={table} className="min-h-11 rounded-md border border-line px-3 text-[13px]">
          {table ? "Show chart" : "View as table"}
        </button>
      </div>
      <p className="mt-1 text-[12px] text-muted">Most you can pay for the heat pump and still meet the payback target, by coal price.</p>
      {table ? (
        <div className="mt-3 max-h-[320px] overflow-auto">
          <table className="w-full text-[12px]">
            <caption className="sr-only">Breakeven capex by coal price and run window</caption>
            <thead className="sticky top-0 bg-panel">
              <tr>
                <th scope="col" className="px-2 py-1 text-left text-muted">Coal price</th>
                {grid.windows.map((w) => <th key={w} scope="col" className="px-2 py-1 text-right text-muted">{LINES[w]?.label ?? w}</th>)}
              </tr>
            </thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.coal_rs_per_kg.value} className="border-t border-line">
                  <th scope="row" className="px-2 py-1 text-left font-normal"><Valued v={p.coal_rs_per_kg} dot /></th>
                  {grid.windows.map((w) => <td key={w} className="px-2 py-1 text-right"><Valued v={p.breakeven_capex_rs[w]} dot /></td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="mt-3 h-[260px]" role="img"
          aria-label="Breakeven capex rises with the coal price for every run window. Below the zero line the heat pump does not pay back; each window crosses it at its own flip price.">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
              <CartesianGrid stroke="var(--line)" strokeDasharray="3 3" />
              <XAxis type="number" dataKey="coal" domain={[COAL_LIMITS.min, COAL_LIMITS.max]} ticks={rows.map((r) => r.coal).filter((_, i) => i % 2 === 0)}
                tickFormatter={(v: number) => formatNumber(v, "₹/kg").number} tickLine={false} axisLine={{ stroke: "var(--line)" }} />
              <YAxis width={64} tickFormatter={rupees} tickLine={false} axisLine={false} />
              <ReferenceLine y={0} stroke="var(--text)" strokeOpacity={0.7}
                label={{ value: "not yet below here", position: "insideBottomRight", fill: "var(--muted)", fontSize: 11 }} />
              <ReferenceLine x={coal} stroke="var(--text)" strokeOpacity={0.5} strokeDasharray="4 3" />
              {quote && <ReferenceLine y={quote.value} stroke="var(--recovered)" strokeDasharray="6 3"
                label={{ value: "your quote", position: "insideTopLeft", fill: "var(--recovered)", fontSize: 11 }} />}
              {grid.windows.map((w) => (
                <Line key={w} type="linear" dataKey={w} stroke={LINES[w]?.stroke ?? "var(--muted)"} strokeWidth={w === "solar" ? 2.5 : 1.75}
                  dot={false} isAnimationActive={false} name={LINES[w]?.label ?? w} />
              ))}
              {grid.windows.map((w) => {
                const f = grid.flip_coal_rs_per_kg[w]?.value;
                return f !== undefined && inAxis(f)
                  ? <ReferenceDot key={w} x={f} y={0} r={4} fill={LINES[w]?.stroke ?? "var(--muted)"} stroke="var(--bg)" />
                  : null;
              })}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[12px]" aria-label="Coal price at which each window stops saving money" data-testid="flip-list">
        {grid.windows.map((w) => (
          <li key={w} className="flex items-center gap-1">
            <span aria-hidden className="inline-block h-[3px] w-4" style={{ background: LINES[w]?.stroke }} />
            <span className="text-muted">{LINES[w]?.label ?? w} flips at</span>
            <Valued v={grid.flip_coal_rs_per_kg[w]} />
          </li>
        ))}
      </ul>
      <p className="mt-1 text-[11px] text-muted">Dots mark the flip prices inside the chart; a flip price off the chart is listed above.</p>
    </section>
  );
}
