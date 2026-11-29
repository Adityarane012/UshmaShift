// The API contract for the web app. CONTRACT FILE: hand-written mirror of api/schemas.py.
// Change it in the same commit as api/schemas.py and engine/ushma/types.py.
// api/tests/test_api_contract.py fails if an interface here drifts from its pydantic model.
//
// Every number is a Valued or a ValuedSeries, except structural integers (slots, ranks, minutes).
// Render numbers only through components/ui/Valued.tsx.

export type Provenance = "measured" | "simulated" | "estimated" | "benchmark" | "assumption";

// ---------------------------------------------------------------- numbers
export interface Valued {
  value: number;
  unit: string;
  provenance: Provenance;
  source: string | null;
}

export interface ValuedSeries {
  values: number[];
  unit: string;
  provenance: Provenance;
  source: string | null;
}

// ---------------------------------------------------------------- scenario sections
export interface ScenarioInfo {
  id: string;
  title: string;
  description: string;
}

export interface PlantInput {
  field: string;
  key: string;
  value: Valued;
}

export interface PlantSection {
  id: string;
  name: string;
  cluster: string;
  inputs: PlantInput[];
}

export interface TariffWindow {
  name: string;
  start_min: number;
  end_min: number;
  price_rs_per_kwh: Valued;
}

export interface DemandTariff {
  rs_per_kva_month: Valued;
  billing_floor_frac: Valued;
  billing_days_per_month: Valued;
  md_start_min: number;
  md_end_min: number;
}

export interface TariffSection {
  id: string;
  billing_basis: string;
  verified: boolean;
  season: string;
  wheeling_rs_per_kvah: Valued | null;
  demand: DemandTariff | null;
  windows: TariffWindow[];
}

export interface BatchStep {
  seq: number;
  name: string;
  band: "low" | "mid" | "high";
  heat_start_min: number;
  heat_min: Valued;
  hold_min: Valued;
  drain_min: Valued;
  fill_temp_c: Valued;
  target_temp_c: Valued;
  heating_kwh_th: Valued;
  hold_loss_kwh_th: Valued;
  eligible_kwh_th: Valued;
  boiler_only_kwh_th: Valued;
  ramp_clamped: boolean;
}

export interface BatchOut {
  id: string;
  machine_id: string;
  recipe_id: string;
  fibre: string;
  kg_fabric: Valued;
  start_min: number;
  end_min: number;
  wraps_midnight: boolean;
  heat_kwh_th: Valued;
  eligible_kwh_th: Valued;
  boiler_only_kwh_th: Valued;
  steps: BatchStep[];
}

export interface EffluentDrain {
  slot: number;
  batch_id: string;
  step_name: string;
  temp_c: Valued;
  volume_m3: Valued;
}

export interface DemandTotals {
  bath_heat_gj_per_day: Valued;
  eligible_gj_per_day: Valued;
  boiler_only_gj_per_day: Valued;
  eligible_share: Valued;
  bath_heat_mj_per_kg_fabric: Valued;
  kg_fabric: Valued;
}

export interface DemandSection {
  slot_minutes: number;
  eligible_kw_th: ValuedSeries;
  boiler_only_kw_th: ValuedSeries;
  low_kw_th: ValuedSeries;
  mid_kw_th: ValuedSeries;
  high_kw_th: ValuedSeries;
  totals: DemandTotals;
  warnings: string[];
}

export interface PlanTotals {
  cost_rs_per_day: Valued;
  fuel_cost_rs_per_day: Valued;
  electricity_cost_rs_per_day: Valued;
  demand_charge_rs_per_day: Valued;
  md_kva: Valued;
  billed_kva: Valued;
  fuel_gj_per_day: Valued;
  hp_elec_kwh_per_day: Valued;
  hp_heat_gj_per_day: Valued;
  boiler_heat_gj_per_day: Valued;
  recovered_gj_per_day: Valued;
  tank_loss_kwh_th_per_day: Valued;
  co2_t_per_day: Valued;
  peak_kva: Valued;
  peak_boiler_output_kw_th: Valued;
}

export interface PlanSlots {
  price_rs_per_kwh: ValuedSeries;
  demand_eligible_kw_th: ValuedSeries;
  demand_boiler_only_kw_th: ValuedSeries;
  demand_non_recipe_kw_th: ValuedSeries;
  recovered_kw_th: ValuedSeries;
  hp_kw_e: ValuedSeries;
  hp_kw_th: ValuedSeries;
  hp_to_process_kw_th: ValuedSeries;
  hp_to_tank_kw_th: ValuedSeries;
  tank_to_process_kw_th: ValuedSeries;
  tank_soc_kwh_th: ValuedSeries;
  boiler_eligible_kw_th: ValuedSeries;
  boiler_only_kw_th: ValuedSeries;
  boiler_kw_th: ValuedSeries;
  boiler_output_kw_th: ValuedSeries;
  plant_kva: ValuedSeries;
  demand_total_kw_th: ValuedSeries;
}

export interface Check {
  id: string;
  status: "ok" | "warning" | "fail";
  message: string;
  margin: Valued | null;
}

// One piece of an engine sentence that holds numbers: plain text, a clock time ("09:00"), or a Valued (exactly one is set).
// Print a quantity through Valued; never parse a number out of a string.
export interface MessagePart {
  text: string | null;
  clock: string | null;
  quantity: Valued | null;
}

export interface PlanOut {
  strategy: "dispatch" | "no_heat_pump" | "run_on_demand";
  status: "optimal" | "fallback" | "infeasible";
  message: string;
  warnings: string[];
  binding: string[];
  totals: PlanTotals | null;
  slots: PlanSlots | null;
  checks: Check[];
  message_parts: MessagePart[] | null;
  check_parts: Record<string, MessagePart[]>;
}

export interface Baselines {
  no_heat_pump: PlanOut;
  run_on_demand: PlanOut;
}

export interface Comparison {
  saving_rs_per_day: Valued;
  fuel_saved_gj_per_day: Valued;
  electricity_added_kwh_per_day: Valued;
  demand_charge_saved_rs_per_day: Valued;
}

export interface Comparisons {
  vs_no_heat_pump: Comparison | null;
  vs_run_on_demand: Comparison | null;
}

export interface DispatchSection {
  season: string;
  plan: PlanOut;
  baselines: Baselines;
  comparison: Comparisons;
  hp_heat_gj_by_window: Record<string, Valued> | null;
  tank_capacity_kwh_th: Valued;
  billing_floor_kva: Valued;
}

export interface ClockFlipItem {
  id: string;
  rs_per_gj_useful: Valued;
}

export interface Sizing {
  hp_kw_th: Valued;
  hp_kw_e: Valued;
  tank_m3: Valued;
  hp_elec_kwh_per_day: Valued;
  hp_run_h: Valued;
}

export interface Headroom {
  contract_demand_kva: Valued;
  billing_floor_kva: Valued;
  base_md_kva: Valued;
  free_headroom_kva: Valued;
  fits_hp_kw_th: Valued;
  contract_allows_hp_kw_th: Valued;
  headroom_charge_rs_per_year: Valued;
}

export interface EnergyOnlyReference {
  window_cost_rs_per_gj: Record<string, Valued>;
  s3_net_rs_per_year: Record<string, Valued>;
  breakeven_capex_rs: Record<string, Valued>;
}

export type SizeLimit = "demand_charge" | "contract_demand";

export interface PlannerSection {
  season: string;
  run_window: string;
  payback_target_years: Valued;
  useful_gj_per_day: Valued;
  low_temp_gj_per_day: Valued;
  recovered_gj_per_day: Valued;
  hp_heat_gj_per_day: Valued;
  fuel_gj_per_day: Record<string, Valued>;
  coal_t_per_day_base: Valued;
  fuel_cost_rs_per_year_base: Valued;
  saving_rs_per_year: Record<string, Valued>;
  s3_net_rs_per_year: Record<string, Valued>;
  breakeven_capex_rs: Record<string, Valued>;
  sec_mj_per_kg: Record<string, Valued>;
  co2_t_per_year: Record<string, Valued>;
  co2_kg_per_kg_fabric: Record<string, Valued>;
  sizing: Sizing;
  clock_flip: ClockFlipItem[];
  window_cost_rs_per_gj: Record<string, Valued>;
  demand: Headroom;
  energy_only_reference: EnergyOnlyReference;
  assumption_keys: string[];
}

export interface Kpi {
  id: string;
  value: Valued;
}

export type VerdictState = "go" | "go_if_at_most" | "not_yet";

export interface Action {
  rank: number;
  id: string;
  net_rs_per_year: Valued;
  needs: string;
  screen: string;
  verdict: VerdictState | null;
  size_limit: SizeLimit | null;
  hp_kw_th: Valued | null;
}

export interface OverviewSection {
  kpis: Kpi[];
  actions: Action[];
  sec_mj_per_kg: Record<string, Valued>;
}

export interface DelayGroup {
  batch_ids: string[];
  delay_min: Valued;
}

export interface PlanDiffOut {
  changed_slots: number[];
  cost_rs_per_day: Valued;
  fuel_gj_per_day: Valued;
  hp_elec_kwh_per_day: Valued;
  demand_charge_rs_per_day: Valued;
}

export interface Disruption {
  delays: DelayGroup[];
  diff: PlanDiffOut | null;
}

export interface CurvePoint {
  enthalpy_gj: Valued;
  temp_c: Valued;
}

export interface ClosestApproach {
  enthalpy_gj: Valued;
  hot_c: Valued;
  cold_c: Valued;
}

export interface Placement {
  source_outside_pinch_streams: boolean;
  sink_above_pinch: boolean;
  source_inlet_c: Valued;
  sink_temp_c: Valued;
}

export interface Intensity {
  fuel_mj_per_kg_fabric: Valued;
  low_mj_per_kg: Valued;
  high_mj_per_kg: Valued;
  within_published_range: boolean;
}

export interface PinchSection {
  dt_min_k: Valued;
  effluent_target_temp_c: Valued;
  hot_curve: CurvePoint[];
  cold_curve: CurvePoint[];
  cold_offset_gj: Valued;
  overlap_start_gj: Valued | null;
  overlap_end_gj: Valued | null;
  closest: ClosestApproach | null;
  pinch_shifted_low_c: Valued | null;
  pinch_shifted_high_c: Valued | null;
  recoverable_gj_per_day: Valued;
  hot_utility_gj_per_day: Valued;
  claimed_gj_per_day: Valued;
  claimed_share_of_recoverable: Valued | null;
  placement: Placement | null;
  intensity: Intensity;
}

export interface ScenarioPayload {
  schema_version: number;
  scenario: ScenarioInfo;
  plant: PlantSection;
  tariff: TariffSection;
  batches: BatchOut[];
  effluent: EffluentDrain[];
  demand: DemandSection;
  pinch: PinchSection;
  dispatch: DispatchSection;
  planner: PlannerSection;
  overview: OverviewSection;
  disruption: Disruption | null;
}

export interface GridPoint {
  coal_rs_per_kg: Valued;
  payback_target_years: Valued;
  s3_net_rs_per_year: Record<string, Valued>;
  breakeven_capex_rs: Record<string, Valued>;
  hp_kw_th: Record<string, Valued>;
  fuel_saved_gj_per_day: Record<string, Valued>;
  fuel_saved_rs_per_year: Record<string, Valued>;
  electricity_added_kwh_per_day: Record<string, Valued>;
  electricity_cost_rs_per_year: Record<string, Valued>;
  demand_charge_rs_per_year: Record<string, Valued>;
  planned_net_rs_per_year: Record<string, Valued>;
  size_limit: Record<string, SizeLimit | null>;
  verdict_state: Record<string, VerdictState>;
  flip_direction: Record<string, "above" | "below">;
}

export interface PlannerGrid {
  schema_version: number;
  season: string;
  windows: string[];
  points: GridPoint[];
  planned_hp_kw_th: Record<string, Valued>;
  flip_coal_rs_per_kg: Record<string, Valued>;
  full_size_coal_rs_per_kg: Record<string, Valued>;
}

// ---------------------------------------------------------------- requests and responses
export interface Status {
  status: "ok";
  schema_version: number;
}

export interface ScenarioList {
  scenarios: ScenarioInfo[];
}

export interface OverviewResponse {
  scenario_id: string;
  overview: OverviewSection;
}

export interface DispatchResponse {
  scenario_id: string;
  tariff: TariffSection;
  dispatch: DispatchSection;
}

export interface RecipesResponse {
  scenario_id: string;
  batches: BatchOut[];
  effluent: EffluentDrain[];
  demand: DemandSection;
}

export interface ReplanDelay {
  batch_id: string;
  delay_min: number;
}

export interface ReplanRequest {
  scenario?: string;
  delays: ReplanDelay[];
}

export interface ReplanResponse {
  scenario_id: string;
  batches: BatchOut[];
  demand: DemandSection;
  dispatch: DispatchSection;
  disruption: Disruption | null;
}

export interface PlanRequest {
  coal_rs_per_kg: number;
  run_window: string;
  payback_target_years: number;
  quote_rs?: number | null;
  month?: number | null;
}

export interface VerdictOut {
  state: VerdictState;
  gap_rs: Valued | null;
  reasons: string[];
}

export interface Decision {
  run_window: string;
  net_rs_per_year: Valued;
  breakeven_capex_rs: Valued;
  quote_rs: Valued | null;
  payback_years: Valued | null;
  payback_note: string | null;
  fuel_saved_gj_per_day: Valued;
  fuel_saved_rs_per_year: Valued;
  electricity_added_kwh_per_day: Valued;
  electricity_cost_rs_per_year: Valued;
  demand_charge_rs_per_year: Valued;
  hp_kw_th: Valued;
  planned_hp_kw_th: Valued;
  planned_net_rs_per_year: Valued;
  planned_demand_charge_rs_per_year: Valued;
  size_limit: SizeLimit | null;
  full_size_coal_rs_per_kg: Valued | null;
  flip_coal_rs_per_kg: Valued | null;
  flip_direction: "above" | "below" | null;
  verdict: VerdictOut;
}

export interface PlanResponse {
  planner: PlannerSection;
  decision: Decision;
}

// ---------------------------------------------------------------- evidence (UI_SPEC §4.6)
export interface Band {
  median: Valued;
  p10: Valued;
  p90: Valued;
}

export interface EvidenceRow {
  id: string;
  label: string;
  median: Valued;
  p10: Valued;
  p90: Valued;
}

export interface EvidenceComparison {
  id: string;
  label: string;
  rows: EvidenceRow[];
}

export interface EvidenceRun {
  date: string;
  head_commit: string;
  freeze_commit: string;
  freeze_tag: string;
  runs: Valued;
  days_per_run: Valued;
}

export interface EvidenceDayCounts {
  evaluated: Valued;
  infeasible: Valued;
  losing_vs_no_heat_pump: Valued;
  losing_vs_run_on_demand: Valued;
}

export interface EvidenceDay {
  seq: number;
  saved: Valued;
}

export interface EvidenceDayStrip {
  title: string;
  days: EvidenceDay[];
}

export interface EvidenceDetector {
  id: string;
  label: string;
  secondary: boolean;
  precision: Valued | null;
  recall: Valued;
  hits: Valued;
  logged: Valued;
}

export interface EvidenceFouling {
  flagged: Valued;
  logged: Valued;
  lead_days: Band;
  cleaning_day_error_days: Band;
}

export interface EvidenceMv {
  cv_rmse_pct: Band;
  cv_limit_pct: Valued;
  estimated_fuel_saved_gj: Band;
  true_fuel_saved_gj: Band;
  error_pct_of_true: Band;
  reporting_days: Valued;
  fits_refused: Valued;
  interval_holds_truth: Valued;
  runs_with_interval: Valued;
  autocorrelation_warnings: Valued;
}

export interface EvidenceCaveat {
  id: string;
  text: string;
}

export interface EvidenceNotReported {
  item: string;
  reason: string;
}

export interface EvidencePayload {
  schema_version: number;
  available: boolean;
  run: EvidenceRun | null;
  comparisons: EvidenceComparison[];
  day_counts: EvidenceDayCounts | null;
  day_strip: EvidenceDayStrip | null;
  detectors: EvidenceDetector[];
  false_alarms_per_30_days: Band | null;
  fouling: EvidenceFouling | null;
  mv: EvidenceMv | null;
  demand_charge: Valued | null;
  caveats: EvidenceCaveat[];
  not_reported: EvidenceNotReported[];
}

// ---------------------------------------------------------------- health (UI_SPEC §4.5)
export interface HealthEvent {
  kind: string;
  label: string;
  start_min: number;
  end_min: number;
  duration: Valued;
  baseline: Valued | null;
  observed: Valued | null;
}

export interface StackDay {
  seq: number;
  stack_temp: Valued;
}

export interface FoulingPoint {
  day: Valued;
  stack_temp: Valued;
}

export interface FoulingForecast {
  seq: number;
  state: "predicted" | "no_date" | "insufficient_data" | "overdue";
  history_days: Valued;
  cleaning_day: Valued | null;
  last_cleaning_day: Valued | null;
  rise_per_day: Valued | null;
  rise_now: Valued | null;
  extra_rs_per_day: Valued | null;
  cumulative_extra_rs: Valued | null;
  line: FoulingPoint[];
}

export interface HealthPayload {
  schema_version: number;
  days: Valued;
  efficiency_available: boolean;
  efficiency_reason: string;
  min_history_days: Valued;
  cleaning_cost: Valued;
  events: HealthEvent[];
  stack_daily: StackDay[];
  forecasts: FoulingForecast[];
}
