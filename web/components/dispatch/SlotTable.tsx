"use client";
// "View as table" for the charts (UI_SPEC §6): the same series as a real <table>, one row per slot.
import { at } from "@/components/charts/PlanCharts";
import { Valued } from "@/components/ui/Valued";
import { slotClock } from "@/lib/format";
import type { PlanSlots, ValuedSeries } from "@/lib/types";

const COLUMNS: [keyof PlanSlots, string][] = [
  ["price_rs_per_kwh", "Price"],
  ["demand_total_kw_th", "Demand"],
  ["hp_kw_th", "Heat pump"],
  ["tank_to_process_kw_th", "Tank → process"],
  ["boiler_kw_th", "Boiler"],
  ["tank_soc_kwh_th", "Tank"],
  ["plant_kva", "Plant kVA"],
];

export function SlotTable({ slots, slotMinutes, cursor }: { slots: PlanSlots; slotMinutes: number; cursor: number }) {
  return (
    <div className="max-h-[420px] overflow-auto rounded-md border border-line">
      <table className="w-full text-[12px]">
        <caption className="sr-only">Plan by 15-minute slot</caption>
        <thead className="sticky top-0 bg-panel">
          <tr>
            <th scope="col" className="px-2 py-1 text-left text-muted">Time</th>
            {COLUMNS.map(([k, label]) => (
              <th key={k} scope="col" className="px-2 py-1 text-right text-muted">{label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {slots.hp_kw_th.values.map((_, i) => (
            <tr key={i} className={i === cursor ? "bg-panel-sunk" : ""}>
              <th scope="row" className="px-2 py-[2px] text-left font-mono font-normal">{slotClock(i, slotMinutes)}</th>
              {COLUMNS.map(([k]) => (
                <td key={k} className="px-2 py-[2px] text-right">
                  <Valued v={at(slots[k] as ValuedSeries, i)} dot />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
