"use client";
// Compiled bath heat over the day by temperature band (stacked), on the shared axis under the tariff ribbon, with the
// day's totals and the two inputs the dispatcher takes from it. All series and totals are the engine's.
import { Area, AreaChart, ResponsiveContainer, XAxis, YAxis } from "recharts";
import { TariffRibbon } from "@/components/charts/TariffRibbon";
import { CHART_MARGIN, Y_AXIS_WIDTH } from "@/components/charts/layout";
import { ProvenanceChip, Unit, Valued } from "@/components/ui/Valued";
import { slotClock } from "@/lib/format";
import type { DemandSection, TariffSection } from "@/lib/types";

const BANDS = [["low_kw_th", "Low band", "var(--band-low)"], ["mid_kw_th", "Middle band", "var(--band-mid)"],
  ["high_kw_th", "High band", "var(--band-high)"]] as const;

export function CompiledHeat({ demand, tariff }: { demand: DemandSection; tariff: TariffSection }) {
  const rows = demand.low_kw_th.values.map((low, slot) => ({ slot, low_kw_th: low, mid_kw_th: demand.mid_kw_th.values[slot],
    high_kw_th: demand.high_kw_th.values[slot] }));
  const t = demand.totals;
  const totals = [["All bath heat", t.bath_heat_gj_per_day], ["Heat pump may serve", t.eligible_gj_per_day],
    ["Boiler only", t.boiler_only_gj_per_day], ["Share the heat pump may serve", t.eligible_share]] as const;
  return (
    <div className="mt-2 grid gap-4 xl:grid-cols-12" data-testid="compiled-heat">
      <div className="min-w-0 xl:col-span-9">
        <div className="flex flex-wrap items-center gap-3 text-[12px] text-muted">
          {BANDS.map(([key, label, colour]) => (
            <span key={key} className="flex items-center gap-1">
              <span aria-hidden className="inline-block h-3 w-3 rounded-sm" style={{ background: colour }} />{label}
            </span>
          ))}
          <span className="flex items-center gap-1"><Unit unit={demand.low_kw_th.unit} /><ProvenanceChip v={demand.low_kw_th} dot /></span>
        </div>
        <div className="mt-2">
          <TariffRibbon tariff={tariff} showPrices={false} />
          <div className="h-[200px]" role="img"
            aria-label="Bath heat through the day by temperature band. Demand comes in bursts when batches heat up.">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={rows} margin={CHART_MARGIN}>
                <XAxis dataKey="slot" type="number" domain={[0, rows.length - 1]} ticks={[0, 24, 48, 72]}
                  tickFormatter={(s: number) => slotClock(s, demand.slot_minutes)}
                  stroke="var(--muted)" tick={{ fontSize: 10 }} />
                <YAxis width={Y_AXIS_WIDTH} stroke="var(--muted)" tick={{ fontSize: 10 }} />
                {BANDS.map(([key, , colour]) => (
                  <Area key={key} dataKey={key} stackId="heat" type="stepAfter" stroke={colour} fill={colour} fillOpacity={0.8} isAnimationActive={false} />
                ))}
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
      <dl className="text-[12px] xl:col-span-3">
        {totals.map(([label, value]) => (
          <div key={label} className="flex items-baseline justify-between gap-2 border-t border-line py-1">
            <dt className="text-muted">{label}</dt>
            <dd><Valued v={value} /></dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
