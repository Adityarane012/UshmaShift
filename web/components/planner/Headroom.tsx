// Free demand headroom (D47): how large a heat pump can be before it adds to the demand charge, and the condition
// under which that room is free. Also the energy-only reference prices, labelled. Every figure is the engine's.
import { Valued } from "@/components/ui/Valued";
import type { PlannerSection } from "@/lib/types";

const WINDOWS = [
  ["solar", "solar"],
  ["normal", "normal"],
  ["peak", "peak"],
] as const;

export function Headroom({ planner }: { planner: PlannerSection }) {
  const d = planner.demand;
  const reference = planner.energy_only_reference.window_cost_rs_per_gj;
  const rows: [string, typeof d.free_headroom_kva][] = [
    ["Contract demand", d.contract_demand_kva],
    ["Billed demand never below", d.billing_floor_kva],
    ["The plant's own peak", d.base_md_kva],
    ["Free demand headroom", d.free_headroom_kva],
    ["Heat pump that fits under it", d.fits_hp_kw_th],
  ];
  return (
    <section className="card p-5 lg:col-span-12" aria-label="Free demand headroom" data-testid="headroom">
      <h2 className="font-display text-[18px] font-semibold leading-6">Room under the demand charge</h2>
      <dl className="mt-3 grid gap-x-6 gap-y-2 text-[13px] sm:grid-cols-2 lg:grid-cols-5">
        {rows.map(([label, v]) => (
          <div key={label}>
            <dt className="text-muted">{label}</dt>
            <dd className="mt-1"><Valued v={v} /></dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-[13px] text-solar" data-testid="headroom-condition">
        This room is free only if the plant holds that contract demand with or without a heat pump. If it takes the contract
        for the heat pump, the demand charge on this room, <Valued v={d.headroom_charge_rs_per_year} />, is a cost of the heat
        pump and the answer above is too favourable.
      </p>
      <p className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-[12px] text-muted" data-testid="energy-only">
        <span>Energy-only reference per GJ of heat, without wheeling or demand charge (not what the plant pays):</span>
        {WINDOWS.map(([id, label]) => (
          <span key={id} className="flex items-baseline gap-1">{label} <Valued v={reference[id]} dot /></span>
        ))}
      </p>
    </section>
  );
}
