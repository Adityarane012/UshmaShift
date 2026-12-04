"use client";
// Dispatcher charts (UI_SPEC §3.4, §3.5, §4.2): supply stack, tank state of charge, plant kVA.
// One time axis and one cursor for all three. The UI only arranges engine series; it adds nothing up.
import {
  Area, Bar, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { ReactNode } from "react";
import type { SlotRun } from "@/lib/diff";
import { slotClock } from "@/lib/format";
import type { PlanSlots, TariffSection, Valued as V, ValuedSeries } from "@/lib/types";
import { CHART_MARGIN, Y_AXIS_WIDTH } from "./layout";
import { TariffRibbon } from "./TariffRibbon";
import { ProvenanceChip, Valued } from "@/components/ui/Valued";

export const at = (s: ValuedSeries, i: number): V => ({
  value: s.values[i] ?? Number.NaN, unit: s.unit, provenance: s.provenance, source: s.source,
});

interface Props {
  slots: PlanSlots;
  tariff: TariffSection;
  slotMinutes: number;
  tankCapacity: V;
  contractKva: V | undefined;
  billingFloorKva: V;
  cursor: number;
  onCursor: (slot: number) => void;
  highlight: SlotRun[];
  ghostHp: number[] | null;
}

const tick = (slotMinutes: number) => (slot: number) => slotClock(Number(slot), slotMinutes).slice(0, 2);
const intFmt = (v: number) => new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(v);

function guides(tariff: TariffSection, slotMinutes: number) {
  return tariff.windows.filter((w) => w.start_min > 0).map((w) => (
    <ReferenceLine key={w.start_min} x={w.start_min / slotMinutes} stroke="var(--line)" strokeDasharray="3 3" position="start" />
  ));
}

function ChartTitle({ text, series, children }: { text: string; series: ValuedSeries; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-2 px-1 text-[12px] text-muted">
      <span>{text}</span>
      <ProvenanceChip v={series} />
      {children}
    </div>
  );
}

export function PlanCharts(p: Props) {
  const s = p.slots;
  const rows = s.hp_kw_th.values.map((_, i) => ({
    slot: i,
    boiler: s.boiler_kw_th.values[i],
    hpProcess: s.hp_to_process_kw_th.values[i],
    tankProcess: s.tank_to_process_kw_th.values[i],
    hpTank: s.hp_to_tank_kw_th.values[i],
    demand: s.demand_total_kw_th.values[i],
    soc: s.tank_soc_kwh_th.values[i],
    kva: s.plant_kva.values[i],
    ghost: p.ghostHp ? p.ghostHp[i] : undefined,
  }));
  const common = {
    data: rows,
    margin: CHART_MARGIN,
    syncId: "plan",
    onMouseMove: (st: { activeTooltipIndex?: number | string | null }) => {
      const i = Number(st?.activeTooltipIndex);
      if (Number.isInteger(i) && i >= 0) p.onCursor(i);
    },
  };
  const x = (hide: boolean) => (
    <XAxis dataKey="slot" interval={11} tickFormatter={tick(p.slotMinutes)} tickLine={false}
      axisLine={{ stroke: "var(--line)" }} hide={hide} />
  );
  const y = (unitLabel: string) => (
    <YAxis width={Y_AXIS_WIDTH} tickFormatter={intFmt} tickLine={false} axisLine={false}
      label={{ value: unitLabel, angle: -90, position: "insideLeft", fill: "var(--muted)", fontSize: 10, dx: 4 }} />
  );
  const cursor = <ReferenceLine x={p.cursor} stroke="var(--text)" strokeOpacity={0.5} />;
  const noTip = <Tooltip content={() => null} cursor={false} isAnimationActive={false} />;

  return (
    <div className="flex flex-col gap-1">
      <TariffRibbon tariff={p.tariff} />
      <ChartTitle text="Heat supply by source, kW_th — the stack meets the demand line in every slot" series={s.boiler_kw_th} />
      <div className="h-[200px]" role="img"
        aria-label="Heat supply: the heat pump and tank carry the day; the boiler covers what is left, including heat above 80 °C.">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart {...common} barCategoryGap={1}>
            <defs>
              <pattern id="hatch-electric" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <rect width="4" height="4" fill="var(--panel-sunk)" />
                <line x1="0" y1="0" x2="0" y2="4" stroke="var(--electric)" strokeWidth="2" />
              </pattern>
            </defs>
            {x(false)}
            {y("kW_th")}
            {guides(p.tariff, p.slotMinutes)}
            {noTip}
            <Bar dataKey="boiler" stackId="s" fill="var(--coal)" isAnimationActive={false} name="Boiler" />
            <Bar dataKey="hpProcess" stackId="s" fill="var(--electric)" isAnimationActive={false} name="Heat pump to process" />
            <Bar dataKey="tankProcess" stackId="s" fill="var(--recovered)" fillOpacity={0.55} stroke="var(--recovered)"
              strokeDasharray="2 2" isAnimationActive={false} name="Tank to process" />
            <Bar dataKey="hpTank" stackId="s" fill="url(#hatch-electric)" isAnimationActive={false} name="Heat pump to tank" />
            <Line dataKey="demand" type="stepAfter" stroke="var(--text)" strokeWidth={1.5} dot={false} isAnimationActive={false} name="Demand" />
            {p.ghostHp && (
              <Line dataKey="ghost" type="stepAfter" stroke="var(--electric)" strokeOpacity={0.45} strokeDasharray="4 3"
                dot={false} isAnimationActive={false} name="Heat pump before re-plan" className="ghost-line" />
            )}
            {p.highlight.map((r) => (
              <ReferenceArea key={r.first} x1={r.first} x2={r.last} fill="var(--ember)" fillOpacity={0.08}
                stroke="var(--ember)" strokeWidth={2} ifOverflow="extendDomain" className="changed-run" />
            ))}
            {cursor}
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      <ChartTitle text="Tank state of charge, kWh_th" series={s.tank_soc_kwh_th} />
      <div className="h-[86px]" role="img" aria-label="The tank fills during solar hours and empties into the evening.">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart {...common}>
            {x(true)}
            {y("kWh_th")}
            {guides(p.tariff, p.slotMinutes)}
            {noTip}
            <Area dataKey="soc" type="stepAfter" stroke="var(--recovered)" fill="var(--recovered)" fillOpacity={0.12} isAnimationActive={false} />
            <ReferenceLine y={p.tankCapacity.value} stroke="var(--muted)" strokeDasharray="4 3" />
            {cursor}
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      <ChartTitle text="Plant demand, kVA, with dashed lines at" series={s.plant_kva}>
        <span className="flex flex-wrap items-baseline gap-x-4" data-testid="demand-lines">
          <span className="flex items-baseline gap-1">contract <Valued v={p.contractKva} dot /></span>
          <span className="flex items-baseline gap-1">billed floor <Valued v={p.billingFloorKva} dot /></span>
        </span>
      </ChartTitle>
      <div className="h-[70px]" role="img" aria-label="Plant demand stays under the contract demand in every slot.">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart {...common}>
            {x(true)}
            {y("kVA")}
            {guides(p.tariff, p.slotMinutes)}
            {noTip}
            <Line dataKey="kva" type="stepAfter" stroke="var(--electric)" dot={false} isAnimationActive={false} />
            {p.contractKva && <ReferenceLine y={p.contractKva.value} stroke="var(--peak)" strokeDasharray="4 3" ifOverflow="extendDomain" />}
            <ReferenceLine y={p.billingFloorKva.value} stroke="var(--muted)" strokeDasharray="2 3" />
            {cursor}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
