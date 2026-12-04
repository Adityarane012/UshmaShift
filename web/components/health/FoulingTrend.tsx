"use client";
// Daily stack temperature up to a chosen day, the engine's fitted line and its cleaning forecast made on that day with
// only the data up to it. The latest day is shown first; the slider replays earlier days.
import { useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, XAxis, YAxis } from "recharts";
import { demoScroll, useDemoStep } from "@/components/demo/DemoProvider";
import { Valued } from "@/components/ui/Valued";
import type { FoulingForecast, HealthPayload } from "@/lib/types";

function Verdict({ f, data }: { f: FoulingForecast; data: HealthPayload }) {
  if (f.state === "insufficient_data") {
    return <p>Need <Valued v={data.min_history_days} dot /> of readings since the last cleaning to project a date.</p>;
  }
  if (f.state === "no_date") return <p>No rising trend, so no cleaning date.</p>;
  return (
    <>
      <p className="text-[15px] font-semibold">
        {f.state === "overdue" ? "Cleaning is overdue: it paid" : "Cleaning pays"}{" "}
        {f.cleaning_day && <span><Valued v={f.cleaning_day} size="M" /> after the month began</span>}
      </p>
      <p className="text-muted">
        {f.extra_rs_per_day && <>Extra coal now <Valued v={f.extra_rs_per_day} />. </>}
        {f.cumulative_extra_rs && <>Spent so far <Valued v={f.cumulative_extra_rs} />. </>}
        A cleaning is taken to cost <Valued v={data.cleaning_cost} />.
      </p>
    </>
  );
}

export function FoulingTrend({ data }: { data: HealthPayload }) {
  const last = data.forecasts.length;
  const [day, setDay] = useState(last);
  const [table, setTable] = useState(false);
  // demo step 6: the latest day on which a cleaning date can be given. The first such forecast rests on a rise of a
  // fraction of a degree and lands far off; the latest has the most readings behind it
  useDemoStep("health", true, () => {
    const dated = data.forecasts.reduce((at, x, i) => (x.cleaning_day !== null ? i : at), -1);
    if (dated >= 0) setDay(dated + 1);
    setTable(false);
    demoScroll("fouling");
  });
  const f = data.forecasts[day - 1];
  if (!f) return <p className="mt-2">No forecast.</p>;
  const points = data.stack_daily.filter((p) => p.seq <= day).map((p) => ({ x: p.seq - 0.5, t: p.stack_temp.value }));
  const fitted = f.line.map((p) => ({ x: p.day.value, t: p.stack_temp.value }));
  const temps = [...points.map((p) => p.t), ...fitted.map((p) => p.t)];
  const range: [number, number] = [Math.floor(Math.min(...temps) - 2), Math.ceil(Math.max(...temps) + 2)];
  return (
    <div className="mt-2 text-[13px]" data-testid="fouling" data-state={f.state}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="flex min-h-11 items-center gap-2">
          <span>As of day <span className="font-mono">{day}</span></span>
          <input type="range" min={1} max={last} step={1} value={day} onChange={(e) => setDay(Number(e.target.value))}
            aria-label="As of day" className="h-11 w-40" />
        </label>
        <button type="button" onClick={() => setTable((t) => !t)} aria-pressed={table} className="min-h-11 rounded-md border border-line px-3 text-[12px]">
          {table ? "View as chart" : "View as table"}
        </button>
      </div>
      <div aria-live="polite" data-testid="forecast"><Verdict f={f} data={data} /></div>
      {table ? (
        <div className="mt-2 max-h-64 overflow-auto" tabIndex={0} role="region" aria-label="Daily stack temperature table">
          <table className="text-[12px]">
            <caption className="sr-only">Mean stack temperature per day</caption>
            <thead>
              <tr className="text-muted">
                <th scope="col" className="pr-6 text-left font-normal">Day</th>
                <th scope="col" className="text-right font-normal">Stack temperature</th>
              </tr>
            </thead>
            <tbody>
              {data.stack_daily.filter((p) => p.seq <= day).map((p) => (
                <tr key={p.seq} className="border-t border-line">
                  <th scope="row" className="pr-6 text-left font-normal">{p.seq}</th>
                  <td className="text-right"><Valued v={p.stack_temp} dot /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="mt-2 h-[240px]" role="img"
          aria-label="Daily stack temperature. A steady rise means the boiler is fouling; a sharp fall means it was cleaned.">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart margin={{ top: 8, right: 12, bottom: 18, left: 0 }}>
              <CartesianGrid stroke="var(--line)" />
              <XAxis dataKey="x" type="number" domain={[0, last]} stroke="var(--muted)" tick={{ fontSize: 10 }}
                label={{ value: "days into the month", position: "bottom", fontSize: 11, fill: "var(--muted)" }} />
              <YAxis dataKey="t" type="number" domain={range} width={56} stroke="var(--muted)" tick={{ fontSize: 10 }}
                label={{ value: "°C", position: "insideTopLeft", fontSize: 11, fill: "var(--muted)" }} />
              <Line data={points} dataKey="t" stroke="var(--ember)" strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />
              {fitted.length > 0 && <Line data={fitted} dataKey="t" stroke="var(--text)" strokeDasharray="4 3" dot={false} isAnimationActive={false} />}
              {f.last_cleaning_day && <ReferenceLine x={f.last_cleaning_day.value} stroke="var(--recovered)" />}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="mt-1 text-[12px] text-muted">
        Orange: daily mean. Dashed: the fitted rise. Green line: the last cleaning seen. No uncertainty band: the model gives none.
        {f.last_cleaning_day && <> Last cleaning <Valued v={f.last_cleaning_day} dot /> into the month.</>}
      </p>
    </div>
  );
}
