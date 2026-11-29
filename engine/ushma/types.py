"""Every data shape the engine accepts or returns (PROJECT §7).

CONTRACT FILE. Change deliberately, together with api/schemas.py and
web/lib/types.ts. No other module defines a dataclass.

Units live in field names: `_th` thermal, `_e` electric, `_c` °C, `_k` kelvin.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Literal, Mapping, Union

Provenance = Literal["measured", "simulated", "estimated", "benchmark", "assumption"]
PROVENANCES: tuple[str, ...] = ("measured", "simulated", "estimated", "benchmark", "assumption")


@dataclass(frozen=True)
class Valued:
    """A number as it crosses the API: value + unit + provenance (+ source). Invariant 5."""
    value: float
    unit: str
    provenance: Provenance
    source: str | None = None

    def __post_init__(self) -> None:
        if self.provenance not in PROVENANCES:
            raise ValueError(f"unknown provenance {self.provenance!r}; use one of {PROVENANCES}")


@dataclass(frozen=True)
class ValuedSeries:
    """A run of numbers sharing one unit, provenance and source — e.g. 96 slot values of one quantity."""
    values: tuple[float, ...]
    unit: str
    provenance: Provenance
    source: str | None = None

    def __post_init__(self) -> None:
        if self.provenance not in PROVENANCES:
            raise ValueError(f"unknown provenance {self.provenance!r}; use one of {PROVENANCES}")


def derive_provenance(input_tags: Iterable[str]) -> Provenance:
    """The tag of a number the engine computes from inputs carrying `input_tags`. The only place
    provenance is decided for an output; routes and builders never set an output tag by hand.

    Precedence measured > benchmark > simulated > estimated, applied so that nothing is upgraded:
      - measured  only if every input is measured
      - benchmark only if every input is benchmark (a unit conversion of a published figure)
      - simulated if any input came from the simulator or a simulated batch plan
      - estimated otherwise: the engine's own estimate from assumptions and benchmarks
    A raw config value passed through unchanged keeps its own tag and does not come through here.
    """
    tags = set(input_tags)
    if not tags:
        raise ValueError("an output needs at least one input to take its provenance from")
    unknown = tags - set(PROVENANCES)
    if unknown:
        raise ValueError(f"unknown provenance {sorted(unknown)}; use one of {PROVENANCES}")
    if tags == {"measured"}:
        return "measured"
    if tags == {"benchmark"}:
        return "benchmark"
    if "simulated" in tags:
        return "simulated"
    return "estimated"


# ---------------------------------------------------------------- plant
@dataclass(frozen=True)
class Machine:
    id: str
    type: str
    capacity_kg: float
    liquor_ratio: float
    mass_kg: float
    max_ramp_c_per_min: float
    ua_kw_per_k: float = 0.0                 # heat-loss coefficient while holding, from machine_types
    recipe_ids: tuple[str, ...] = ()         # recipes this machine can run, from machine_types


@dataclass(frozen=True)
class Plant:
    """One process house, as loaded from config/plant_*.yaml."""
    id: str
    name: str
    cluster: str
    tariff_id: str
    provenance: Provenance
    # production
    fabric_t_per_day: float
    operating_days_per_year: int
    # fuel
    fuel_type: str
    coal_rs_per_kg: float
    coal_gcv_kcal_per_kg: float
    fuel_mj_per_kg_fabric: float
    # boiler and distribution
    boiler_eff_base: float
    boiler_eff_after_fixes: float
    distribution_eff_base: float
    distribution_eff_after_fixes: float
    boiler_min_turndown_frac: float
    boiler_rated_kw_th: float
    # heat demand split (top-down planner assumption, D18)
    low_temp_share: float
    # stage 2: effluent heat recovery
    recovery_share_of_low_temp: float
    pinch_dt_min_k: float
    # stage 3: heat pump + tank
    hp_cop: float
    hp_eta_carnot_fraction: float
    hp_max_delivery_temp_c: float
    max_preheat_temp_c: float        # heat-pump heat is credited to a bath only up to here (D26)
    hp_share_of_remaining_low: float
    hp_run_window: str
    hp_run_window_provenance: str        # the planner's run window is a choice (D33)
    hp_kw_th_max: float
    tank_m3: float
    tank_delta_t_k: float
    tank_loss_per_day: float
    pv_rs_per_kwh: float
    payback_target_years: float
    # electricity
    plant_kwh_per_kg_fabric: float
    contract_kva: float
    pf: float
    md_interval_min: int
    # emission factors (CEA v22, D7)
    grid_ef_t_per_mwh: float
    fuel_ef_t_per_gj: float
    # recipe-to-heat compiler inputs (SPEC §5)
    step_changeover_min: float
    ambient_temp_c: float
    cp_steel_kj_per_kg_k: float
    cp_fabric_kj_per_kg_k: float
    non_recipe_heat_gj_per_day: float    # flat boiler-only load outside the recipes (D30)
    fibre_mix: Mapping[str, float] = field(default_factory=dict)   # fibre -> share of daily fabric
    base_load_shape: tuple[float, ...] = ()                        # 24 hourly shares of the plant's own kWh
    base_load_shape_provenance: str = "assumption"
    machines_provenance: str = "assumption"                         # one tag for the whole fleet
    machines: tuple[Machine, ...] = ()
    # field name -> the tagged value as loaded from config (unit, provenance, source). For the API.
    # Describes the file: a copy made with dataclasses.replace keeps the original tags.
    inputs: Mapping[str, Valued] = field(default_factory=dict)

    @property
    def eff_base(self) -> float:
        """η_boiler × η_distribution today (fraction)."""
        return self.boiler_eff_base * self.distribution_eff_base

    @property
    def eff_after_fixes(self) -> float:
        """η_boiler × η_distribution after Stage 1 fixes (fraction)."""
        return self.boiler_eff_after_fixes * self.distribution_eff_after_fixes


# ---------------------------------------------------------------- tariff
@dataclass(frozen=True)
class TariffWindow:
    """A time-of-day window, local time, [start_min, end_min) in minutes after midnight."""
    name: str
    start_min: int
    end_min: int


@dataclass(frozen=True)
class Tariff:
    id: str
    billing_basis: str
    energy_rs_per_kvah: float
    windows: tuple[TariffWindow, ...]
    multipliers: Mapping[str, Mapping[str, float]]   # season -> window name -> multiplier, on the energy charge only
    demand_rs_per_kva_month: float | None
    provenance: Provenance
    verified: bool
    wheeling_rs_per_kvah: float = 0.0                # flat network charge on every kVAh bought, no ToD (D47)
    # demand charge (D47): billed kVA = max(MD over [md_start_min, md_end_min), billing_floor_frac x contract demand)
    md_start_min: int = 0
    md_end_min: int = 1440
    billing_floor_frac: float = 0.0
    billing_days_per_month: float | None = None      # to spread a month's charge over one day
    # field name -> the tagged value as loaded, for values whose tag differs from the file's own (D47)
    inputs: Mapping[str, Valued] = field(default_factory=dict)


# ---------------------------------------------------------------- recipes and batches
@dataclass(frozen=True)
class RecipeStep:
    seq: int
    name: str
    fill_temp_c: float
    target_temp_c: float
    ramp_c_per_min: float
    hold_min: float
    drain_temp_c: float


@dataclass(frozen=True)
class Recipe:
    id: str
    fibre: str
    steps: tuple[RecipeStep, ...]


@dataclass(frozen=True)
class Batch:
    id: str
    machine_id: str
    recipe_id: str
    kg_fabric: float
    planned_start_min: int      # minutes after midnight
    flexible: bool = False


@dataclass(frozen=True)
class BatchPlan:
    """One day's batches. planned_start_min of every batch is within [0, 1440)."""
    id: str
    provenance: Provenance
    batches: tuple[Batch, ...]
    seed: int | None = None          # set when the plan came from simulate.generate_batch_plan


Band = Literal["low", "mid", "high"]


@dataclass(frozen=True)
class HeatSlot:
    slot: int
    band: Band
    demand_kwh_th: float


@dataclass(frozen=True)
class EffluentSlot:
    """One bath drained to effluent. slot is within the cyclic day."""
    slot: int
    temp_c: float
    volume_m3: float
    batch_id: str = ""
    step_name: str = ""


@dataclass(frozen=True)
class StepHeat:
    """Heat for one bath of one batch (SPEC §5, D17). Minutes count from the plan day's midnight
    and may exceed 1440 when the batch runs past midnight; slots wrap, these do not."""
    batch_id: str
    seq: int
    name: str
    band: Band
    heat_start_min: float
    heat_min: float                  # ramp duration after any clamp to the machine's limit
    hold_min: float
    drain_min: float                 # when the bath is drained = end of hold
    heating_kwh_th: float
    hold_loss_kwh_th: float
    eligible_heating_kwh_th: float   # the part of heating_kwh_th below the preheat limit
    eligible_kwh_th: float           # eligible heating, plus the hold loss when target ≤ the preheat limit
    boiler_only_kwh_th: float
    liquor_m3: float
    drain_temp_c: float
    ramp_clamped: bool

    @property
    def total_kwh_th(self) -> float:
        return self.heating_kwh_th + self.hold_loss_kwh_th


@dataclass(frozen=True)
class BatchHeat:
    batch_id: str
    machine_id: str
    recipe_id: str
    kg_fabric: float
    start_min: float
    end_min: float                   # machine free again (after the last changeover); may exceed 1440
    steps: tuple[StepHeat, ...]
    wraps_midnight: bool

    @property
    def total_kwh_th(self) -> float:
        return sum(s.total_kwh_th for s in self.steps)

    @property
    def eligible_kwh_th(self) -> float:
        return sum(s.eligible_kwh_th for s in self.steps)

    @property
    def boiler_only_kwh_th(self) -> float:
        return sum(s.boiler_only_kwh_th for s in self.steps)


@dataclass(frozen=True)
class DemandSlot:
    """Heat demand in one slot. Two views of the same heat:
    eligible + boiler_only (what the dispatcher uses, D17) = low + mid + high (chart bands)."""
    slot: int
    eligible_kwh_th: float
    boiler_only_kwh_th: float
    low_kwh_th: float
    mid_kwh_th: float
    high_kwh_th: float

    @property
    def total_kwh_th(self) -> float:
        return self.eligible_kwh_th + self.boiler_only_kwh_th


@dataclass(frozen=True)
class CompiledDay:
    """E1 output: one day's heat demand and effluent, from a batch plan."""
    slots: tuple[DemandSlot, ...]
    effluent: tuple[EffluentSlot, ...]
    batches: tuple[BatchHeat, ...]
    warnings: tuple[str, ...]

    @property
    def total_kwh_th(self) -> float:
        return sum(s.total_kwh_th for s in self.slots)

    @property
    def eligible_kwh_th(self) -> float:
        return sum(s.eligible_kwh_th for s in self.slots)

    @property
    def boiler_only_kwh_th(self) -> float:
        return sum(s.boiler_only_kwh_th for s in self.slots)

    @property
    def kg_fabric(self) -> float:
        return sum(b.kg_fabric for b in self.batches)


# ---------------------------------------------------------------- pinch
@dataclass(frozen=True)
class Stream:
    """A process stream for the problem table. Hot if t_supply_c > t_target_c."""
    t_supply_c: float
    t_target_c: float
    cp_mj_per_k: float


@dataclass(frozen=True)
class PinchResult:
    q_hot_min_gj: float
    q_cold_min_gj: float
    pinch_shifted_c: float          # coldest shifted temperature with zero heat flow
    pinch_shifted_top_c: float      # hottest; equals pinch_shifted_c unless the pinch is a region
    cold_duty_gj: float
    max_recovery_gj: float


@dataclass(frozen=True)
class TimeSlicePinchResult:
    """Time-slice pinch (SPEC §6 P1). recovery_gj: heat recovered by direct exchange inside slices, summed over slices.
    required_tank_gj: stored heat (GJ_th) needed to move recoverable heat across slices, defined as the PEAK cumulative
    stored heat (the largest running surplus of heat released over heat used), counting only heat that is later used."""
    recovery_gj: float
    required_tank_gj: float


@dataclass(frozen=True)
class HeatPumpPlacement:
    """Heat-pump placement check (SPEC §6, D24). source_outside_pinch_streams: source inlet <= effluent target temperature.
    sink_above_pinch: sink temperature shifted by +dt_min/2 is >= pinch_shifted_top_c."""
    source_outside_pinch_streams: bool
    sink_above_pinch: bool


@dataclass(frozen=True)
class PlacedComposites:
    """Composite curves on one enthalpy axis (SPEC §6). Points are (enthalpy_gj, temp_c), actual (unshifted) temperatures.
    The hot curve starts at H = 0; the cold curve is shifted right by cold_offset_gj = Q_c,min, so the horizontal overlap
    [overlap_start_gj, overlap_end_gj] is the maximum recovery. closest_*: where the vertical gap in the overlap is smallest.
    The overlap and closest-approach fields are None when no heat can be recovered."""
    hot: tuple[tuple[float, float], ...]
    cold: tuple[tuple[float, float], ...]
    cold_offset_gj: float
    overlap_start_gj: float | None
    overlap_end_gj: float | None
    closest_gj: float | None
    closest_hot_c: float | None
    closest_cold_c: float | None


# ---------------------------------------------------------------- dispatch and events
@dataclass(frozen=True)
class DispatchInput:
    """Everything the dispatcher needs for one day, per slot and as plant limits (SPEC §8).
    Built by dispatch.build_input; tests vary single fields with dataclasses.replace."""
    eligible_kwh_th: tuple[float, ...]        # E1: heat the heat pump may serve (D17, D26)
    boiler_only_kwh_th: tuple[float, ...]     # E1: heat only the boiler can serve
    recovered_kwh_th: tuple[float, ...]       # Stage 2 effluent recovery, taken off eligible demand (D18)
    price_rs_per_kwh: tuple[float, ...]       # electricity, already per kWh (kVAh billing folded in)
    base_kva: tuple[float, ...]               # the plant's own load, before the heat pump
    slot_h: float
    cop: float
    hp_kw_th_max: float
    tank_capacity_kwh_th: float
    tank_loss_per_slot: float
    contract_kva: float
    pf: float
    boiler_rs_per_kwh_th: float               # coal cost of one useful kWh_th from the boiler
    boiler_eff: float                         # boiler × distribution, fraction
    distribution_eff: float
    boiler_rated_kw_th: float
    boiler_min_turndown_frac: float
    fuel_ef_t_per_gj: float
    grid_ef_t_per_mwh: float
    non_recipe_kwh_th: tuple[float, ...] = ()  # flat boiler-only heat outside the recipes (D30); empty = none
    demand_rs_per_kva_day: float = 0.0        # one day's share of the monthly demand charge, per billed kVA (D47)
    billing_floor_kva: float = 0.0            # billed demand is never below this
    md_slots: tuple[bool, ...] = ()           # slots counted for maximum demand; empty = every slot

    @property
    def n_slots(self) -> int:
        return len(self.eligible_kwh_th)


@dataclass(frozen=True)
class DispatchSlot:
    """One slot of a plan. Powers are slot averages. Heat balance, every slot:
    demand_eligible − recovered = hp_to_process + tank_to_process + boiler_eligible."""
    slot: int
    price_rs_per_kwh: float
    demand_eligible_kw_th: float
    demand_boiler_only_kw_th: float
    demand_non_recipe_kw_th: float  # dryers, stenters: boiler-only, not in the recipes (D30)
    recovered_kw_th: float
    hp_kw_e: float
    hp_kw_th: float                 # = hp_to_process + hp_to_tank
    hp_to_process_kw_th: float
    hp_to_tank_kw_th: float
    tank_to_process_kw_th: float
    tank_soc_kwh_th: float          # at the start of the slot
    boiler_eligible_kw_th: float    # boiler covering heat the heat pump could have served
    boiler_only_kw_th: float        # recipe heat above the preheat limit
    boiler_kw_th: float             # useful heat from the boiler = boiler_eligible + boiler_only + non-recipe
    boiler_output_kw_th: float      # at the boiler, before distribution loss; compared with the rating
    plant_kva: float

    @property
    def demand_total_kw_th(self) -> float:
        """Heat the plan must deliver in this slot: eligible − recovered + boiler-only + non-recipe   [kW_th].
        Equals hp_to_process + tank_to_process + boiler_kw_th in every feasible plan."""
        return (self.demand_eligible_kw_th - self.recovered_kw_th + self.demand_boiler_only_kw_th
                + self.demand_non_recipe_kw_th)


@dataclass(frozen=True)
class DispatchTotals:
    """A day's totals. Rupees, fuel and electricity are separate on purpose (invariant 2)."""
    cost_rs: float
    fuel_cost_rs: float
    electricity_cost_rs: float      # heat pump only
    fuel_gj: float
    hp_elec_kwh: float
    hp_heat_kwh_th: float
    boiler_heat_kwh_th: float       # useful
    recovered_kwh_th: float
    tank_loss_kwh_th: float
    co2_t: float                    # fuel + heat-pump electricity at the grid factor (location-based)
    peak_kva: float                 # highest of all slots
    peak_boiler_output_kw_th: float
    md_kva: float = 0.0             # highest of the slots counted for maximum demand (D47)
    billed_kva: float = 0.0         # max(md_kva, billing floor)
    demand_charge_rs: float = 0.0   # the plant's whole demand charge for the day, with or without a heat pump; in cost_rs


@dataclass(frozen=True)
class DispatchPlan:
    """status: optimal | fallback (solver gave no answer; the run-on-demand plan is returned) | infeasible.
    An infeasible plan has no slots; `message` says which limit failed and when, in plain words."""
    strategy: str                   # dispatch | no_heat_pump | run_on_demand
    status: str
    message: str
    slots: tuple[DispatchSlot, ...]
    totals: DispatchTotals | None
    warnings: tuple[str, ...] = ()
    binding: tuple[str, ...] = ()   # limits the plan runs into, plain words


@dataclass(frozen=True)
class PlanDiff:
    """What changed between two plans. Three separate deltas, never one 'energy saved' (invariant 2)."""
    changed_slots: tuple[int, ...]
    cost_rs: float
    fuel_gj: float
    hp_elec_kwh: float
    demand_charge_rs: float = 0.0   # part of cost_rs


@dataclass(frozen=True)
class Event:
    ts: str
    kind: str
    severity: str
    rs_per_day: float
    kg_coal_per_day: float
    evidence: str


# ---------------------------------------------------------------- planner
@dataclass(frozen=True)
class StagedPlan:
    """Fuel-Switch Planner output (SPEC §9). All values are estimates, never 'results'.

    Fuel saved, electricity added and rupees stay in separate fields (invariant 2).
    Stage 1 = boiler/distribution fixes, Stage 2 = effluent heat recovery,
    Stage 3 = heat pump + tank.
    """
    # useful heat, GJ/day
    useful_gj_per_day: float
    low_temp_gj_per_day: float
    recovered_gj_per_day: float
    hp_heat_gj_per_day: float
    # fuel input, GJ/day
    fuel_base_gj_per_day: float
    fuel_s1_gj_per_day: float
    fuel_s12_gj_per_day: float
    fuel_s3_gj_per_day: float
    coal_base_t_per_day: float
    # rupees per year
    fuel_cost_base_rs_per_year: float
    saving_s1_rs_per_year: float
    saving_s2_rs_per_year: float
    saving_s12_rs_per_year: float
    s3_net_rs_per_year_by_window: Mapping[str, float]   # heat pump run entirely in that tariff window
    s3_net_pv_rs_per_year: float
    payback_target_years: float
    breakeven_capex_rs_run_window: float
    breakeven_capex_rs_pv: float
    # specific energy consumption, final energy, MJ per kg fabric
    sec_base_mj_per_kg: float
    sec_s12_mj_per_kg: float
    sec_s3_mj_per_kg: float
    # carbon
    co2_base_t_per_year: float
    co2_s12_t_per_year: float
    co2_s3_grid_t_per_year: float
    co2_s3_pv_t_per_year: float
    co2_base_kg_per_kg_fabric: float
    co2_s12_kg_per_kg_fabric: float
    co2_s3_grid_kg_per_kg_fabric: float
    co2_s3_pv_kg_per_kg_fabric: float
    # heat pump and tank sizing
    hp_elec_kwh_per_day: float
    hp_run_h: float
    hp_kw_e: float
    hp_kw_th: float
    tank_m3: float


# ---------------------------------------------------------------- planner verdict (D36)
VerdictState = Literal["go", "go_if_at_most", "not_yet"]


@dataclass(frozen=True)
class Verdict:
    """The Fuel-Switch Planner's decision for one run window (D6, D20, D36).

    go             the quote pays back within the owner's target
    go_if_at_most  worth doing at or below breakeven_capex_rs (gap_rs is how far a quote is above it)
    not_yet        running in this window saves nothing: no price pays back
    reasons are codes, not sentences: window_dearer_than_coal | no_saving.
    """
    state: VerdictState
    breakeven_capex_rs: float
    payback_years: float | None
    gap_rs: float | None
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Stage3Breakdown:
    """Stage 3 for one run window with its parts kept apart (invariant 2): fuel saved, electricity added, demand, net.

    net_rs_per_year = fuel_saved_rs_per_year − electricity_cost_rs_per_year − demand_charge_rs_per_year.
    hp_kw_th and demand_charge_rs_per_year are filled only for a sized heat pump (planner.stage3_at_size, D47).
    """
    window: str
    fuel_saved_gj_per_day: float
    fuel_saved_rs_per_year: float
    electricity_added_kwh_per_day: float
    electricity_cost_rs_per_year: float
    net_rs_per_year: float
    hp_kw_th: float = 0.0
    demand_charge_rs_per_year: float = 0.0     # the demand charge this heat pump adds


@dataclass(frozen=True)
class DemandHeadroom:
    """What the contract demand leaves for a heat pump (SPEC §8a, D47). Free headroom costs no demand charge only if the
    contract demand exists whether or not the heat pump is bought."""
    contract_kva: float
    floor_kva: float            # billed demand is never below this
    base_md_kva: float          # the plant's own maximum demand, no heat pump
    headroom_kva: float         # floor − base_md, never negative
    fit_kw_th: float            # heat-pump heat that adds no demand charge
    cap_kw_th: float            # most the contract demand allows
    headroom_charge_rs_per_year: float = 0.0   # what the headroom costs if the contract exists only for the heat pump


SizeLimit = Literal["demand_charge", "contract_demand"]


@dataclass(frozen=True)
class Stage3Decision:
    """The size the Planner recommends for one run window (SPEC §8a).

    planned      the planner's size, capped by the contract demand
    recommended  the size the verdict is taken on
    size_limit   why recommended is smaller than the planner's own size, or None
    """
    window: str
    planned: Stage3Breakdown
    recommended: Stage3Breakdown
    size_limit: SizeLimit | None


@dataclass(frozen=True)
class Stage3Footprint:
    """Fuel, electricity, SEC and CO2 with a fraction of Stage 3's heat pump built (0 = Stages 1–2 only)."""
    fuel_gj_per_day: float
    hp_elec_kwh_per_day: float
    sec_mj_per_kg: float
    co2_t_per_year: float
    co2_kg_per_kg_fabric: float


# ---------------------------------------------------------------- simulator: telemetry and faults (SPEC §7a)
SAMPLE_INTERVAL_MIN = 1
"""Minutes between telemetry samples. Sample m is the plant's state averaged over minute [m, m+1)."""

TELEMETRY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("time_min", "min since the start of run day 0 (00:00); integer, strictly increasing by SAMPLE_INTERVAL_MIN"),
    ("boiler_load_kw_th", "kW_th, boiler thermal output = (compiled recipe heat + non-recipe heat) / distribution efficiency"),
    ("stack_temp_c", "°C, flue-gas temperature at the stack"),
    ("o2_pct", "% O2 in dry flue gas by volume"),
    ("ambient_temp_c", "°C, boiler-house air"),
    ("condensate_return_pct", "% of steam condensate returned to the boiler feed"),
    ("fuel_rate_kg_per_h", "kg coal per hour = boiler_load_kw_th / boiler efficiency, in kg/h via the plant GCV"),
    ("ramp_attainment_frac", "-, lowest ratio of achieved to compiled heating ramp among machines ramping now; 1 when none is"),
)
"""The telemetry columns, in order, as (name, unit and meaning). Detectors import this, not simulate.py."""


@dataclass(frozen=True)
class ExcessAirFault:
    """Too much combustion air for [start_min, end_min): flue-gas O2 reads `o2_rise_pct` percentage points higher."""
    start_min: int
    end_min: int
    o2_rise_pct: float


@dataclass(frozen=True)
class CondensateDumpFault:
    """Condensate sent to drain for [start_min, end_min): the returned share falls by `return_drop_pct` points."""
    start_min: int
    end_min: int
    return_drop_pct: float


@dataclass(frozen=True)
class SteamTrapFault:
    """A steam trap stuck `mode` ("open" or "closed") for [start_min, end_min): the returned share falls
    by `return_drop_pct` points."""
    start_min: int
    end_min: int
    mode: Literal["open", "closed"]
    return_drop_pct: float


@dataclass(frozen=True)
class HxFoulingFault:
    """Dyeing-machine heat exchanger fouled: batches on `machine_id` that START inside [start_min, end_min)
    can ramp at only `ramp_factor` (0 < f <= 1) of the machine's maximum ramp."""
    start_min: int
    end_min: int
    machine_id: str
    ramp_factor: float


@dataclass(frozen=True)
class BoilerFoulingFault:
    """Gradual soot/scale fouling from start_min; stack temperature climbs linearly to `stack_rise_c` above
    normal at the last minute of the window. The window's end is a cleaning: it returns to normal at end_min."""
    start_min: int
    end_min: int
    stack_rise_c: float


@dataclass(frozen=True)
class BatchSlipFault:
    """Named batches start `delay_min` late on every plant day whose midnight falls in [start_min, end_min)."""
    start_min: int
    end_min: int
    batch_ids: tuple[str, ...]
    delay_min: int


Fault = Union[ExcessAirFault, CondensateDumpFault, SteamTrapFault, HxFoulingFault, BoilerFoulingFault, BatchSlipFault]
FAULT_KINDS: tuple[str, ...] = ("excess_air", "condensate_dump", "steam_trap", "hx_fouling", "boiler_fouling", "batch_slip")
"""The kind name of each Fault class, in the order of the Union (see fault_kind in simulate.py)."""


@dataclass(frozen=True)
class SimulationRun:
    """What simulate() returns. `telemetry` is what a detector may see; `truth` is the ground-truth fault
    log, for scoring only.

    telemetry: column name -> tuple of samples, one key per TELEMETRY_COLUMNS name, every tuple n_days × 1440
               long (SAMPLE_INTERVAL_MIN apart). Plain tuples; treat the mapping as read-only. Two runs
               compare with ==. pandas is not in the locked environment; where it is installed,
               pandas.DataFrame(dict(run.telemetry)) gives the table.
    truth:     the faults actually applied, in the order given or drawn.
    """
    telemetry: Mapping[str, tuple[float, ...]]
    truth: tuple[Fault, ...]
    seed: int
    n_days: int


@dataclass(frozen=True)
class Range:
    """A closed range a drawn value or count comes from (config/faults.yaml)."""
    min: float
    max: float


@dataclass(frozen=True)
class FaultConfig:
    """config/faults.yaml: fault-free telemetry baselines and the ranges simulate() draws faults from."""
    stack_temp_c: float
    o2_pct: float
    condensate_return_pct: float
    fouling_stack_rise_c_per_efficiency_pp: float
    ranges: Mapping[str, Range]         # "<kind>.<parameter>" -> Range; every value is an assumption
    max_fraction_of_run: float = 1.0    # a drawn fault lasts at most this fraction of the run (config: 0.4, D42)


# ---------------------------------------------------------------- detectors (SPEC §7, §7a)
DETECTED_EVENT_KINDS: tuple[str, ...] = ("excess_air", "condensate_dump", "hx_fouling", "batch_slip")
"""Kinds boiler.detect_waste_events can return. SPEC §7a: a condensate dump and a steam trap (open or closed) look
alike in telemetry, so one kind, "condensate_dump", stands for both. boiler fouling is a trend (health.py), not an event."""

CleaningState = Literal["predicted", "no_date", "insufficient_data", "overdue"]


@dataclass(frozen=True)
class DetectedEvent:
    """One waste event found in telemetry (SPEC §7a symptoms). The window is [start_min, end_min) in time_min units.

    channel   the telemetry column the symptom was read from
    baseline  that channel's typical value over the run (None where the rule has no baseline)
    observed  the channel's median value inside the window; for batch_slip, the mean delay of the day's load
              centroid in minutes
    Both are `simulated` while the telemetry is. Rupees and coal are not here: SPEC gives no formula for them.
    """
    kind: str
    start_min: float
    end_min: float
    channel: str
    baseline: Valued | None
    observed: Valued | None
    evidence: str


@dataclass(frozen=True)
class CleaningForecast:
    """Boiler-fouling forecast (SPEC §7 "Fouling (E6)"). Days count from time_min == 0 (day 0 = 00:00 of the first run day).

    state  predicted | no_date (flat or falling stack temperature) | insufficient_data | overdue (payback already passed)
    cleaning_day  the day cumulative extra coal cost reaches the cleaning cost; None unless predicted or overdue
    The other fields describe the current trend since the last cleaning and are None when no trend was fitted.
    """
    state: CleaningState
    cleaning_day: float | None
    history_days: float
    last_cleaning_day: float | None
    trend_onset_day: float | None
    stack_rise_c_per_day: float | None
    stack_rise_now_c: float | None
    extra_coal_rs_per_day_now: float | None
    cumulative_extra_coal_rs: float | None
    provenance: Provenance = "simulated"


MvStatus = Literal["ok", "refused", "too_noisy", "insufficient_data"]


@dataclass(frozen=True)
class BaselineFit:
    """M&V baseline regression (SPEC §10): fuel_gj_per_day = a + b * kg_fabric + c * compiled_heat_gj, fitted by OLS.

    status  ok | refused (no usable fit: too few days, no held-out days, ...) | too_noisy (CV(RMSE) above the limit;
            the coefficients and the CV are still filled in so the UI can show the pass/fail line)
    kg_heat_correlation  Pearson r between kg_fabric and compiled heat over the fit days (None when undefined)
    residual_autocorr_lag1  lag-1 autocorrelation of the fit-day residuals in day order (None when it cannot be computed);
                         verify_savings copies it into the SavingsReport and sets the interval warning from it
    collinear_fallback   True when |r| exceeded config/mv.yaml collinearity.max_abs_r, so the fit used compiled heat only
                         (D43: stable predictions matter, interpretable coefficients do not); `note` says so
    reason  plain-words explanation, None when ok
    regressors  names kept in the fit; a dropped one has coefficient 0.0 (note says why)
    cv_rmse_pct  CV(RMSE) on the held-out days; None when refused
    n_baseline_days / n_heldout_days  valid (non-NaN) days used
    residual_sd_gj_per_day / residual_dof  pooled residual SD of the fit days and held-out days, with its degrees of freedom
    coef_cov_gj2  3x3 covariance of (intercept, kg coefficient, heat coefficient), rows and columns in that order, already
                  multiplied by the residual variance; zero rows/columns for a dropped regressor. Used for the interval.
    The numbers above are `provenance`-tagged as a whole (types.derive_provenance over the input series)."""
    status: MvStatus
    reason: str | None
    n_baseline_days: int
    intercept_gj_per_day: float | None
    kg_coef_gj_per_kg: float | None
    heat_coef_gj_per_gj: float | None
    regressors: tuple[str, ...]
    cv_rmse_pct: float | None
    note: str | None
    provenance: Provenance
    n_heldout_days: int = 0
    residual_sd_gj_per_day: float | None = None
    residual_dof: int = 0
    coef_cov_gj2: tuple[tuple[float, ...], ...] = ()
    kg_heat_correlation: float | None = None
    collinear_fallback: bool = False
    residual_autocorr_lag1: float | None = None


@dataclass(frozen=True)
class SavingsReport:
    """Verified fuel savings over a reporting period (SPEC §10): savings_t = baseline_pred_t - metered_t, summed, with a
    90 % prediction interval. Fuel only: electricity and rupees are not computed here (SPEC §10 has no rule for them).

    status  ok | refused | too_noisy | insufficient_data; anything but ok has no savings figure (the fuel_saved_* fields are
            None / empty). insufficient_data: fewer valid reporting days than config/mv.yaml reporting.min_days (D43)
    fuel_saved_gj_per_day  one value per VALID reporting day, in input order (days with NaN input are dropped and counted
                           in n_days_dropped); negative savings stay negative
    fuel_saved_low_gj / fuel_saved_high_gj  the 90 % prediction interval of fuel_saved_gj
    baseline_gj  the summed baseline prediction over the same days
    residual_autocorr_lag1  lag-1 autocorrelation of the baseline-fit residuals (None when it cannot be computed)
    interval_may_be_narrow  True when that autocorrelation is above config/mv.yaml autocorrelation.warn_above_lag1: the
                            interval assumes independent daily noise, so positive autocorrelation makes it too narrow (D43)
    The counterfactual (baseline_gj, fuel_saved_gj) is `estimated` even when every input is measured (D43).
    """
    status: MvStatus
    reason: str | None
    fuel_saved_gj: float | None
    fuel_saved_gj_per_day: tuple[float, ...]
    fuel_saved_low_gj: float | None
    fuel_saved_high_gj: float | None
    baseline_gj: float | None
    provenance: Provenance
    n_reporting_days: int = 0
    n_days_dropped: int = 0
    note: str | None = None
    residual_autocorr_lag1: float | None = None
    interval_may_be_narrow: bool = False


@dataclass(frozen=True)
class DetectorConfig:
    """config/detectors.yaml: detection thresholds, minimum durations and de-bounce gaps (every one an assumption), and
    the SPEC §7 stack-rise-per-efficiency-point rule of thumb. Units live in the names; `inputs` keeps the tags."""
    excess_air_o2_rise_pct: float
    excess_air_min_duration_min: float
    excess_air_debounce_gap_min: float
    condensate_return_drop_pct: float
    condensate_min_duration_min: float
    condensate_debounce_gap_min: float
    hx_ramp_attainment_shortfall_frac: float
    hx_min_duration_min: float
    hx_debounce_gap_min: float
    batch_slip_min_reference_days: float
    batch_slip_min_displaced_energy_frac: float
    batch_slip_min_centroid_lag_min: float
    batch_slip_hx_guard_days: float
    fouling_min_history_days: float
    fouling_min_segment_days: float
    fouling_cleaning_drop_c: float
    fouling_min_trend_c_per_day: float
    fouling_bin_min: float
    fouling_onset_step_min: float
    fouling_min_ramp_days: float
    stack_rise_c_per_efficiency_pp: float
    inputs: Mapping[str, Valued] = field(default_factory=dict)
