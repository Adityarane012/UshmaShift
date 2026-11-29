"use client";
// Plan vs the two baselines (UI_SPEC §4.2). The electricity column says "used": the plan uses more than
// "no heat pump" and the table shows that plainly. Savings rows are rupees only (invariant 2).
import { Valued } from "@/components/ui/Valued";
import type { DispatchSection, PlanOut } from "@/lib/types";

const ROWS: [string, (d: DispatchSection) => PlanOut][] = [
  ["This plan", (d) => d.plan],
  ["No heat pump", (d) => d.baselines.no_heat_pump],
  ["Run on demand", (d) => d.baselines.run_on_demand],
];

export function BaselineTable({ dispatch }: { dispatch: DispatchSection }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[12px]">
        <caption className="sr-only">This plan against two baselines on the same day</caption>
        <thead>
          <tr className="text-muted">
            <th scope="col" className="py-1 text-left font-normal">Strategy</th>
            <th scope="col" className="py-1 text-right font-normal">Cost</th>
            <th scope="col" className="py-1 text-right font-normal">Of which demand</th>
            <th scope="col" className="py-1 text-right font-normal">Fuel</th>
            <th scope="col" className="py-1 text-right font-normal">Electricity used</th>
            <th scope="col" className="py-1 text-right font-normal">CO₂</th>
            <th scope="col" className="py-1 text-right font-normal">Peak demand</th>
          </tr>
        </thead>
        <tbody>
          {ROWS.map(([label, pick]) => {
            const p = pick(dispatch);
            const t = p.totals;
            return (
              <tr key={label} className="border-t border-line">
                <th scope="row" className="py-1 text-left font-normal">{label}</th>
                {t ? (
                  <>
                    <td className="py-1 text-right"><Valued v={t.cost_rs_per_day} dot /></td>
                    <td className="py-1 text-right"><Valued v={t.demand_charge_rs_per_day} dot /></td>
                    <td className="py-1 text-right"><Valued v={t.fuel_gj_per_day} dot /></td>
                    <td className="py-1 text-right"><Valued v={t.hp_elec_kwh_per_day} dot /></td>
                    <td className="py-1 text-right"><Valued v={t.co2_t_per_day} dot /></td>
                    <td className="py-1 text-right"><Valued v={t.peak_kva} dot /></td>
                  </>
                ) : (
                  <td colSpan={6} className="py-1 text-right text-peak">{p.status}</td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
