"use client";
// Hot and cold composite curves, temperature against cumulative heat, already placed on one axis by the engine: the
// shaded width is what can be recovered, the band is the pinch region (shifted temperatures), and the bracket marks
// the closest approach. Colours carry meaning: hot ember, cold electric, recoverable recovered.
import { useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, XAxis, YAxis } from "recharts";
import { Valued } from "@/components/ui/Valued";
import type { CurvePoint, PinchSection } from "@/lib/types";

const points = (curve: CurvePoint[]) => curve.map((p) => ({ h: p.enthalpy_gj.value, t: p.temp_c.value }));

export function CompositeChart({ pinch }: { pinch: PinchSection }) {
  const [table, setTable] = useState(false);
  const hot = points(pinch.hot_curve);
  const cold = points(pinch.cold_curve);
  const widest = Math.max(...hot.map((p) => p.h), ...cold.map((p) => p.h), 0);
  const overlap = pinch.overlap_start_gj && pinch.overlap_end_gj
    ? [pinch.overlap_start_gj.value, pinch.overlap_end_gj.value] as const : null;
  if (hot.length === 0 && cold.length === 0) return <p className="mt-2" data-testid="no-curves">No streams to compare today.</p>;
  return (
    <div className="mt-2" data-testid="composite">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
        <span className="flex flex-wrap gap-x-4 gap-y-1">
          <span className="text-ember">Hot drains</span>
          <span className="text-electric">Cold fills</span>
          {overlap ? (
            <span className="text-recovered">Can be recovered: <Valued v={pinch.recoverable_gj_per_day} /></span>
          ) : (
            <span data-testid="no-overlap">The curves do not overlap: nothing can be recovered.</span>
          )}
        </span>
        <button type="button" onClick={() => setTable((t) => !t)} aria-pressed={table} className="min-h-11 rounded-md border border-line px-3">
          {table ? "View as chart" : "View as table"}
        </button>
      </div>
      {table ? (
        <div className="mt-2 grid gap-4 sm:grid-cols-2">
          {([["Hot drains", pinch.hot_curve], ["Cold fills", pinch.cold_curve]] as const).map(([title, curve]) => (
            <table key={title} className="text-[12px]">
              <caption className="text-left font-semibold">{title}</caption>
              <thead>
                <tr className="text-muted">
                  <th scope="col" className="text-left font-normal">Heat so far</th>
                  <th scope="col" className="text-left font-normal">Temperature</th>
                </tr>
              </thead>
              <tbody>
                {curve.map((p, i) => (
                  <tr key={i} className="border-t border-line">
                    <td className="pr-4"><Valued v={p.enthalpy_gj} dot /></td>
                    <td><Valued v={p.temp_c} dot /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          ))}
        </div>
      ) : (
        <div className="mt-2 h-[300px]" role="img"
          aria-label="Composite curves. Where the hot drain curve lies above the cold fill curve, drained heat can warm the fills.">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart margin={{ top: 8, right: 12, bottom: 18, left: 0 }}>
              <CartesianGrid stroke="var(--line)" />
              <XAxis dataKey="h" type="number" domain={[0, widest]} stroke="var(--muted)" tick={{ fontSize: 10 }}
                tickFormatter={(v: number) => v.toFixed(0)} label={{ value: "heat, GJ per day", position: "bottom", fontSize: 11, fill: "var(--muted)" }} />
              <YAxis dataKey="t" type="number" width={56} stroke="var(--muted)" tick={{ fontSize: 10 }}
                label={{ value: "°C", position: "insideTopLeft", fontSize: 11, fill: "var(--muted)" }} />
              {overlap && <ReferenceArea x1={overlap[0]} x2={overlap[1]} fill="var(--recovered)" fillOpacity={0.15} />}
              {pinch.pinch_shifted_low_c && pinch.pinch_shifted_high_c && (
                <ReferenceArea y1={pinch.pinch_shifted_low_c.value} y2={pinch.pinch_shifted_high_c.value} fill="var(--muted)" fillOpacity={0.18} />
              )}
              <Line data={hot} dataKey="t" name="Hot drains" stroke="var(--ember)" strokeWidth={2} dot={false} isAnimationActive={false} />
              <Line data={cold} dataKey="t" name="Cold fills" stroke="var(--electric)" strokeWidth={2} dot={false} isAnimationActive={false} />
              {pinch.closest && (
                <ReferenceLine stroke="var(--text)" strokeWidth={2}
                  segment={[{ x: pinch.closest.enthalpy_gj.value, y: pinch.closest.cold_c.value },
                    { x: pinch.closest.enthalpy_gj.value, y: pinch.closest.hot_c.value }]} />
              )}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="mt-2 text-[12px] text-muted">
        {pinch.pinch_shifted_low_c && pinch.pinch_shifted_high_c && (
          <>Grey band, the pinch region on shifted temperatures: <Valued v={pinch.pinch_shifted_low_c} dot /> to{" "}
            <Valued v={pinch.pinch_shifted_high_c} dot />. </>
        )}
        {pinch.closest && (
          <>White bracket, the closest approach: <Valued v={pinch.closest.cold_c} dot /> against <Valued v={pinch.closest.hot_c} dot />,
            with at least <Valued v={pinch.dt_min_k} dot /> required.</>
        )}
      </p>
    </div>
  );
}
