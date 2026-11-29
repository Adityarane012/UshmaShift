"""The API contract (pydantic). CONTRACT FILE: change together with engine/ushma/types.py and
web/lib/types.ts, in one commit. A test fails if web/lib/types.ts drifts from these models.

Every number is a Valued or a ValuedSeries, except structural integers (slots, ranks, minutes).
extra="forbid" everywhere, so a payload key the schema does not know is an error, not a silent drop.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Provenance = Literal["measured", "simulated", "estimated", "benchmark", "assumption"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- numbers
class Valued(Model):
    value: float
    unit: str
    provenance: Provenance
    source: str | None


class ValuedSeries(Model):
    values: list[float]
    unit: str
    provenance: Provenance
    source: str | None


# ---------------------------------------------------------------- scenario sections
class ScenarioInfo(Model):
    id: str
    title: str
    description: str


class PlantInput(Model):
    field: str
    key: str
    value: Valued


class PlantSection(Model):
    id: str
    name: str
    cluster: str
    inputs: list[PlantInput]


class TariffWindow(Model):
    name: str
    start_min: int
    end_min: int
    price_rs_per_kwh: Valued


class DemandTariff(Model):
    """The demand charge and how billed demand is set (D47)."""
    rs_per_kva_month: Valued
    billing_floor_frac: Valued
    billing_days_per_month: Valued
    md_start_min: int
    md_end_min: int


class TariffSection(Model):
    id: str
    billing_basis: str
    verified: bool
    season: str
    wheeling_rs_per_kvah: Valued | None
    demand: DemandTariff | None
    windows: list[TariffWindow]


class BatchStep(Model):
    seq: int
    name: str
    band: Literal["low", "mid", "high"]
    heat_start_min: float
    heat_min: Valued
    hold_min: Valued
    drain_min: Valued
    fill_temp_c: Valued
    target_temp_c: Valued
    heating_kwh_th: Valued
    hold_loss_kwh_th: Valued
    eligible_kwh_th: Valued
    boiler_only_kwh_th: Valued
    ramp_clamped: bool


class BatchOut(Model):
    id: str
    machine_id: str
    recipe_id: str
    fibre: str
    kg_fabric: Valued
    start_min: float
    end_min: float
    wraps_midnight: bool
    heat_kwh_th: Valued
    eligible_kwh_th: Valued
    boiler_only_kwh_th: Valued
    steps: list[BatchStep]


class EffluentDrain(Model):
    slot: int
    batch_id: str
    step_name: str
    temp_c: Valued
    volume_m3: Valued


class DemandTotals(Model):
    bath_heat_gj_per_day: Valued
    eligible_gj_per_day: Valued
    boiler_only_gj_per_day: Valued
    eligible_share: Valued
    bath_heat_mj_per_kg_fabric: Valued
    kg_fabric: Valued


class DemandSection(Model):
    slot_minutes: int
    eligible_kw_th: ValuedSeries
    boiler_only_kw_th: ValuedSeries
    low_kw_th: ValuedSeries
    mid_kw_th: ValuedSeries
    high_kw_th: ValuedSeries
    totals: DemandTotals
    warnings: list[str]


class PlanTotals(Model):
    cost_rs_per_day: Valued
    fuel_cost_rs_per_day: Valued
    electricity_cost_rs_per_day: Valued
    demand_charge_rs_per_day: Valued
    md_kva: Valued
    billed_kva: Valued
    fuel_gj_per_day: Valued
    hp_elec_kwh_per_day: Valued
    hp_heat_gj_per_day: Valued
    boiler_heat_gj_per_day: Valued
    recovered_gj_per_day: Valued
    tank_loss_kwh_th_per_day: Valued
    co2_t_per_day: Valued
    peak_kva: Valued
    peak_boiler_output_kw_th: Valued


class PlanSlots(Model):
    price_rs_per_kwh: ValuedSeries
    demand_eligible_kw_th: ValuedSeries
    demand_boiler_only_kw_th: ValuedSeries
    demand_non_recipe_kw_th: ValuedSeries
    recovered_kw_th: ValuedSeries
    hp_kw_e: ValuedSeries
    hp_kw_th: ValuedSeries
    hp_to_process_kw_th: ValuedSeries
    hp_to_tank_kw_th: ValuedSeries
    tank_to_process_kw_th: ValuedSeries
    tank_soc_kwh_th: ValuedSeries
    boiler_eligible_kw_th: ValuedSeries
    boiler_only_kw_th: ValuedSeries
    boiler_kw_th: ValuedSeries
    boiler_output_kw_th: ValuedSeries
    plant_kva: ValuedSeries
    demand_total_kw_th: ValuedSeries


class Check(Model):
    id: str
    status: Literal["ok", "warning", "fail"]
    message: str
    margin: Valued | None


class MessagePart(Model):
    """One piece of an engine sentence that holds numbers: plain text, a clock time ("09:00"), or a Valued.
    Exactly one of the three is set. The UI prints a quantity through Valued and never parses a number out of a string."""
    text: str | None
    clock: str | None
    quantity: Valued | None


class PlanOut(Model):
    strategy: Literal["dispatch", "no_heat_pump", "run_on_demand"]
    status: Literal["optimal", "fallback", "infeasible"]
    message: str
    warnings: list[str]
    binding: list[str]
    totals: PlanTotals | None
    slots: PlanSlots | None
    checks: list[Check]
    message_parts: list[MessagePart] | None      # `message` as parts; None when it holds no number
    check_parts: dict[str, list[MessagePart]]    # a check's `message` as parts, by check id; only checks with a number


class Baselines(Model):
    no_heat_pump: PlanOut
    run_on_demand: PlanOut


class Comparison(Model):
    saving_rs_per_day: Valued
    fuel_saved_gj_per_day: Valued
    electricity_added_kwh_per_day: Valued
    demand_charge_saved_rs_per_day: Valued


class Comparisons(Model):
    vs_no_heat_pump: Comparison | None
    vs_run_on_demand: Comparison | None


class DispatchSection(Model):
    season: str
    plan: PlanOut
    baselines: Baselines
    comparison: Comparisons
    hp_heat_gj_by_window: dict[str, Valued] | None
    tank_capacity_kwh_th: Valued
    billing_floor_kva: Valued


class ClockFlipItem(Model):
    id: str
    rs_per_gj_useful: Valued


class Sizing(Model):
    hp_kw_th: Valued
    hp_kw_e: Valued
    tank_m3: Valued
    hp_elec_kwh_per_day: Valued
    hp_run_h: Valued


class Headroom(Model):
    """Free demand headroom and the heat-pump sizes it and the contract demand allow (D47)."""
    contract_demand_kva: Valued
    billing_floor_kva: Valued
    base_md_kva: Valued
    free_headroom_kva: Valued
    fits_hp_kw_th: Valued
    contract_allows_hp_kw_th: Valued
    headroom_charge_rs_per_year: Valued


class EnergyOnlyReference(Model):
    """SPEC §9 view: energy charge only, no wheeling, no demand charge. Not what the plant pays (D47)."""
    window_cost_rs_per_gj: dict[str, Valued]
    s3_net_rs_per_year: dict[str, Valued]
    breakeven_capex_rs: dict[str, Valued]


SizeLimit = Literal["demand_charge", "contract_demand"]


class PlannerSection(Model):
    season: str
    run_window: str
    payback_target_years: Valued
    useful_gj_per_day: Valued
    low_temp_gj_per_day: Valued
    recovered_gj_per_day: Valued
    hp_heat_gj_per_day: Valued
    fuel_gj_per_day: dict[str, Valued]
    coal_t_per_day_base: Valued
    fuel_cost_rs_per_year_base: Valued
    saving_rs_per_year: dict[str, Valued]
    s3_net_rs_per_year: dict[str, Valued]
    breakeven_capex_rs: dict[str, Valued]
    sec_mj_per_kg: dict[str, Valued]
    co2_t_per_year: dict[str, Valued]
    co2_kg_per_kg_fabric: dict[str, Valued]
    sizing: Sizing
    clock_flip: list[ClockFlipItem]
    window_cost_rs_per_gj: dict[str, Valued]
    demand: Headroom
    energy_only_reference: EnergyOnlyReference
    assumption_keys: list[str]


class Kpi(Model):
    id: str
    value: Valued


VerdictState = Literal["go", "go_if_at_most", "not_yet"]


class Action(Model):
    rank: int
    id: str
    net_rs_per_year: Valued
    needs: str
    screen: str
    verdict: VerdictState | None
    size_limit: SizeLimit | None         # heat-pump action only: why the recommended size is smaller than planned
    hp_kw_th: Valued | None              # heat-pump action only: the recommended size


class OverviewSection(Model):
    kpis: list[Kpi]
    actions: list[Action]
    sec_mj_per_kg: dict[str, Valued]


class DelayGroup(Model):
    batch_ids: list[str]
    delay_min: Valued


class PlanDiffOut(Model):
    changed_slots: list[int]
    cost_rs_per_day: Valued
    fuel_gj_per_day: Valued
    hp_elec_kwh_per_day: Valued
    demand_charge_rs_per_day: Valued


class Disruption(Model):
    delays: list[DelayGroup]
    diff: PlanDiffOut | None


class CurvePoint(Model):
    enthalpy_gj: Valued
    temp_c: Valued


class ClosestApproach(Model):
    enthalpy_gj: Valued
    hot_c: Valued
    cold_c: Valued


class Placement(Model):
    source_outside_pinch_streams: bool
    sink_above_pinch: bool
    source_inlet_c: Valued
    sink_temp_c: Valued


class Intensity(Model):
    fuel_mj_per_kg_fabric: Valued
    low_mj_per_kg: Valued
    high_mj_per_kg: Valued
    within_published_range: bool


class PinchSection(Model):
    dt_min_k: Valued
    effluent_target_temp_c: Valued
    hot_curve: list[CurvePoint]
    cold_curve: list[CurvePoint]
    cold_offset_gj: Valued
    overlap_start_gj: Valued | None
    overlap_end_gj: Valued | None
    closest: ClosestApproach | None
    pinch_shifted_low_c: Valued | None
    pinch_shifted_high_c: Valued | None
    recoverable_gj_per_day: Valued
    hot_utility_gj_per_day: Valued
    claimed_gj_per_day: Valued
    claimed_share_of_recoverable: Valued | None
    placement: Placement | None
    intensity: Intensity


class ScenarioPayload(Model):
    schema_version: int
    scenario: ScenarioInfo
    plant: PlantSection
    tariff: TariffSection
    batches: list[BatchOut]
    effluent: list[EffluentDrain]
    demand: DemandSection
    pinch: PinchSection
    dispatch: DispatchSection
    planner: PlannerSection
    overview: OverviewSection
    disruption: Disruption | None


class GridPoint(Model):
    coal_rs_per_kg: Valued
    payback_target_years: Valued
    s3_net_rs_per_year: dict[str, Valued]
    breakeven_capex_rs: dict[str, Valued]
    hp_kw_th: dict[str, Valued]
    fuel_saved_gj_per_day: dict[str, Valued]
    fuel_saved_rs_per_year: dict[str, Valued]
    electricity_added_kwh_per_day: dict[str, Valued]
    electricity_cost_rs_per_year: dict[str, Valued]
    demand_charge_rs_per_year: dict[str, Valued]
    planned_net_rs_per_year: dict[str, Valued]
    size_limit: dict[str, SizeLimit | None]
    verdict_state: dict[str, VerdictState]
    flip_direction: dict[str, Literal["above", "below"]]


class PlannerGrid(Model):
    schema_version: int
    season: str
    windows: list[str]
    points: list[GridPoint]
    planned_hp_kw_th: dict[str, Valued]
    flip_coal_rs_per_kg: dict[str, Valued]
    full_size_coal_rs_per_kg: dict[str, Valued]


# ---------------------------------------------------------------- evidence (UI_SPEC §4.6)
class Band(Model):
    median: Valued
    p10: Valued
    p90: Valued


class EvidenceRow(Band):
    id: str
    label: str


class EvidenceComparison(Model):
    id: str
    label: str
    rows: list[EvidenceRow]


class EvidenceRun(Model):
    date: str
    head_commit: str
    freeze_commit: str
    freeze_tag: str
    runs: Valued
    days_per_run: Valued


class EvidenceDayCounts(Model):
    evaluated: Valued
    infeasible: Valued
    losing_vs_no_heat_pump: Valued
    losing_vs_run_on_demand: Valued


class EvidenceDay(Model):
    seq: int
    saved: Valued


class EvidenceDayStrip(Model):
    title: str
    days: list[EvidenceDay]


class EvidenceDetector(Model):
    id: str
    label: str
    secondary: bool
    precision: Valued | None
    recall: Valued
    hits: Valued
    logged: Valued


class EvidenceFouling(Model):
    flagged: Valued
    logged: Valued
    lead_days: Band
    cleaning_day_error_days: Band


class EvidenceMv(Model):
    cv_rmse_pct: Band
    cv_limit_pct: Valued
    estimated_fuel_saved_gj: Band
    true_fuel_saved_gj: Band
    error_pct_of_true: Band
    reporting_days: Valued
    fits_refused: Valued
    interval_holds_truth: Valued
    runs_with_interval: Valued
    autocorrelation_warnings: Valued


class EvidenceCaveat(Model):
    id: str
    text: str


class EvidenceNotReported(Model):
    item: str
    reason: str


class EvidencePayload(Model):
    schema_version: int
    available: bool
    run: EvidenceRun | None
    comparisons: list[EvidenceComparison]
    day_counts: EvidenceDayCounts | None
    day_strip: EvidenceDayStrip | None
    detectors: list[EvidenceDetector]
    false_alarms_per_30_days: Band | None
    fouling: EvidenceFouling | None
    mv: EvidenceMv | None
    demand_charge: Valued | None
    caveats: list[EvidenceCaveat]
    not_reported: list[EvidenceNotReported]


# ---------------------------------------------------------------- health (UI_SPEC §4.5)
class HealthEvent(Model):
    kind: str
    label: str
    start_min: float
    end_min: float
    duration: Valued
    baseline: Valued | None
    observed: Valued | None


class StackDay(Model):
    seq: int
    stack_temp: Valued


class FoulingPoint(Model):
    day: Valued
    stack_temp: Valued


class FoulingForecast(Model):
    seq: int
    state: Literal["predicted", "no_date", "insufficient_data", "overdue"]
    history_days: Valued
    cleaning_day: Valued | None
    last_cleaning_day: Valued | None
    rise_per_day: Valued | None
    rise_now: Valued | None
    extra_rs_per_day: Valued | None
    cumulative_extra_rs: Valued | None
    line: list[FoulingPoint]


class HealthPayload(Model):
    schema_version: int
    days: Valued
    efficiency_available: bool
    efficiency_reason: str
    min_history_days: Valued
    cleaning_cost: Valued
    events: list[HealthEvent]
    stack_daily: list[StackDay]
    forecasts: list[FoulingForecast]


# ---------------------------------------------------------------- requests and responses
class Status(Model):
    status: Literal["ok"]
    schema_version: int


class ScenarioList(Model):
    scenarios: list[ScenarioInfo]


class OverviewResponse(Model):
    scenario_id: str
    overview: OverviewSection


class DispatchResponse(Model):
    scenario_id: str
    tariff: TariffSection
    dispatch: DispatchSection


class RecipesResponse(Model):
    scenario_id: str
    batches: list[BatchOut]
    effluent: list[EffluentDrain]
    demand: DemandSection


class ReplanDelay(Model):
    batch_id: str = Field(min_length=1)
    delay_min: int


class ReplanRequest(Model):
    scenario: str = "reference_day"
    delays: list[ReplanDelay]            # replaces the scenario's own delays; [] means none (see replan_payload)


class ReplanResponse(Model):
    scenario_id: str
    batches: list[BatchOut]
    demand: DemandSection
    dispatch: DispatchSection
    disruption: Disruption | None


class PlanRequest(Model):
    coal_rs_per_kg: float
    run_window: str
    payback_target_years: float
    quote_rs: float | None = None
    month: int | None = None


class VerdictOut(Model):
    state: VerdictState
    gap_rs: Valued | None
    reasons: list[str]


class Decision(Model):
    run_window: str
    net_rs_per_year: Valued
    breakeven_capex_rs: Valued
    quote_rs: Valued | None
    payback_years: Valued | None
    payback_note: str | None
    fuel_saved_gj_per_day: Valued
    fuel_saved_rs_per_year: Valued
    electricity_added_kwh_per_day: Valued
    electricity_cost_rs_per_year: Valued
    demand_charge_rs_per_year: Valued
    hp_kw_th: Valued
    planned_hp_kw_th: Valued
    planned_net_rs_per_year: Valued
    planned_demand_charge_rs_per_year: Valued
    size_limit: SizeLimit | None
    full_size_coal_rs_per_kg: Valued | None
    flip_coal_rs_per_kg: Valued | None
    flip_direction: Literal["above", "below"] | None
    verdict: VerdictOut


class PlanResponse(Model):
    planner: PlannerSection
    decision: Decision
