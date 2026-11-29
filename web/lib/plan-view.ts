// One shape for the Planner's verdict card, assembled from either the live engine answer or an offline grid point.
// Assembly only: every field is an engine value or a key choosing among engine values. Nothing is calculated.
import type { Decision, GridPoint, PlannerGrid, SizeLimit, Valued, VerdictState } from "./types";

export interface PlanView {
  state: VerdictState;
  reasons: string[];
  breakeven: Valued;
  net: Valued;
  quote: Valued | null;
  payback: Valued | null;
  gap: Valued | null;
  fuelGj: Valued;
  fuelRs: Valued;
  elecKwh: Valued;
  elecRs: Valued;
  demandRs: Valued;
  /** The recommended heat pump, the planner's own size, and why they differ (null when they do not). */
  hp: Valued;
  plannedHp: Valued;
  plannedNet: Valued;
  sizeLimit: SizeLimit | null;
  fullSizeCoal: Valued | null;
  flip: Valued | null;
  flipDirection: "above" | "below" | null;
  coal: Valued;
  target: Valued;
  /** Offline only: the sliders were snapped to this precomputed point. */
  snapped: boolean;
}

/** A number the user typed or slid to: their own assumption (the engine tags it the same way). */
export function entered(value: number, unit: string): Valued {
  return { value, unit, provenance: "assumption", source: "entered in the request" };
}

export function viewFromDecision(d: Decision, coal: Valued, target: Valued): PlanView {
  return {
    state: d.verdict.state, reasons: d.verdict.reasons, breakeven: d.breakeven_capex_rs, net: d.net_rs_per_year,
    quote: d.quote_rs, payback: d.payback_years, gap: d.verdict.gap_rs,
    fuelGj: d.fuel_saved_gj_per_day, fuelRs: d.fuel_saved_rs_per_year,
    elecKwh: d.electricity_added_kwh_per_day, elecRs: d.electricity_cost_rs_per_year,
    demandRs: d.demand_charge_rs_per_year, hp: d.hp_kw_th, plannedHp: d.planned_hp_kw_th,
    plannedNet: d.planned_net_rs_per_year, sizeLimit: d.size_limit, fullSizeCoal: d.full_size_coal_rs_per_kg,
    flip: d.flip_coal_rs_per_kg, flipDirection: d.flip_direction, coal, target, snapped: false,
  };
}

export function viewFromGrid(grid: PlannerGrid, pt: GridPoint, window: string): PlanView | null {
  const state = pt.verdict_state[window];
  const breakeven = pt.breakeven_capex_rs[window];
  const net = pt.s3_net_rs_per_year[window];
  const elecRs = pt.electricity_cost_rs_per_year[window];
  const fuelGj = pt.fuel_saved_gj_per_day[window];
  const fuelRs = pt.fuel_saved_rs_per_year[window];
  const elecKwh = pt.electricity_added_kwh_per_day[window];
  const demandRs = pt.demand_charge_rs_per_year[window];
  const hp = pt.hp_kw_th[window];
  const plannedHp = grid.planned_hp_kw_th[window];
  const plannedNet = pt.planned_net_rs_per_year[window];
  if (!state || !breakeven || !net || !elecRs || !fuelGj || !fuelRs || !elecKwh || !demandRs || !hp || !plannedHp || !plannedNet) return null;
  return {
    state, reasons: [], breakeven, net, quote: null, payback: null, gap: null,
    fuelGj, fuelRs, elecKwh, elecRs, demandRs, hp, plannedHp, plannedNet,
    sizeLimit: pt.size_limit[window] ?? null, fullSizeCoal: grid.full_size_coal_rs_per_kg[window] ?? null,
    flip: grid.flip_coal_rs_per_kg[window] ?? null, flipDirection: pt.flip_direction[window] ?? null,
    coal: pt.coal_rs_per_kg, target: pt.payback_target_years, snapped: true,
  };
}
