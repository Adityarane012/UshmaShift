"use client";
// One readout for the shared cursor (UI_SPEC §4.2): every chart's value at the selected slot.
import { at } from "@/components/charts/PlanCharts";
import { Valued } from "@/components/ui/Valued";
import { slotClock } from "@/lib/format";
import type { PlanSlots, TariffSection } from "@/lib/types";

export function Readout({ slots, tariff, slotMinutes, cursor }: { slots: PlanSlots; tariff: TariffSection; slotMinutes: number; cursor: number }) {
  const minute = cursor * slotMinutes;
  const window = tariff.windows.find((w) => minute >= w.start_min && minute < w.end_min)?.name ?? "";
  const items: [string, keyof PlanSlots][] = [
    ["price", "price_rs_per_kwh"],
    ["heat pump", "hp_kw_th"],
    ["tank → process", "tank_to_process_kw_th"],
    ["boiler", "boiler_kw_th"],
    ["tank", "tank_soc_kwh_th"],
    ["plant", "plant_kva"],
  ];
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-md bg-panel-sunk px-3 py-1 text-[12px]" aria-live="polite" data-testid="readout">
      <span className="font-mono text-text">{slotClock(cursor, slotMinutes)}</span>
      <span className="font-mono uppercase text-muted">{window}</span>
      {items.map(([label, k]) => (
        <span key={k} className="flex items-center gap-1">
          <span className="text-muted">{label}</span>
          <Valued v={at(slots[k], cursor)} dot />
        </span>
      ))}
      <span className="ml-auto text-[11px] text-muted">← → move · Shift jumps an hour · T table · D delay</span>
    </div>
  );
}
