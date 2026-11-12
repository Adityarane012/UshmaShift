"""Every data shape the engine accepts or returns (PROJECT §7).

CONTRACT FILE. Change deliberately, together with api/schemas.py and
web/lib/types.ts. No other module defines a dataclass.

Units live in field names: `_th` thermal, `_e` electric, `_c` °C, `_k` kelvin.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Mapping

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


# ---------------------------------------------------------------- plant
@dataclass(frozen=True)
class Machine:
    id: str
    type: str
    capacity_kg: float
    liquor_ratio: float
    mass_kg: float
    max_ramp_c_per_min: float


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
    hp_share_of_remaining_low: float
    hp_run_window: str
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
    multipliers: Mapping[str, Mapping[str, float]]   # season -> window name -> multiplier
    demand_rs_per_kva_month: float | None
    provenance: Provenance
    verified: bool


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
class HeatSlot:
    slot: int
    band: Literal["low", "mid", "high"]
    demand_kwh_th: float


@dataclass(frozen=True)
class EffluentSlot:
    slot: int
    temp_c: float
    volume_m3: float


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


# ---------------------------------------------------------------- dispatch and events
@dataclass(frozen=True)
class DispatchSlot:
    slot: int
    price_rs_per_kwh: float
    hp_kw_e: float
    hp_kw_th: float
    tank_soc_kwh_th: float
    boiler_kw_th: float
    plant_kva: float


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
