// One shape for the Planner's verdict card, assembled from either the live engine answer or an offline grid point.
// Assembly only: every field is an engine value or a key choosing among engine values. Nothing is calculated.
import type { Decision, GridPoint, PlannerGrid, Valued, VerdictState } from "./types";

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
    flip: d.flip_coal_rs_per_kg, flipDirection: d.flip_direction, coal, target, snapped: false,
  };
}

export function viewFromGrid(grid: PlannerGrid, pt: GridPoint, window: string): PlanView | null {
  const state = pt.verdict_state[window];
  const breakeven = pt.breakeven_capex_rs[window];
  const net = pt.s3_net_rs_per_year[window];
  const elecRs = pt.electricity_cost_rs_per_year[window];
  if (!state || !breakeven || !net || !elecRs) return null;
  return {
    state, reasons: [], breakeven, net, quote: null, payback: null, gap: null,
    fuelGj: grid.fuel_saved_gj_per_day, fuelRs: pt.fuel_saved_rs_per_year,
    elecKwh: grid.electricity_added_kwh_per_day, elecRs,
    flip: grid.flip_coal_rs_per_kg[window] ?? null, flipDirection: pt.flip_direction[window] ?? null,
    coal: pt.coal_rs_per_kg, target: pt.payback_target_years, snapped: true,
  };
}
