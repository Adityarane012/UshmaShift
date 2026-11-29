"""Solver-independent checker for dispatcher output (SPEC §4, §5 and §8; DECISIONS D26, D28, D30; invariants 2-4).

`validate_plan(plan, inputs)` returns a list of `Violation`. An empty list means the plan obeys every rule below.
It is written from the SPEC and from `ushma/types.py` only. It does not import the dispatcher, the compiler or the
planner, and it never calls anything that produced the plan: every expected value is recomputed here from the plan's own
numbers and from `PlanInputs`.

Why it exists: the `checks` in `payloads.checks_section` are product output computed by the engine itself, so they are
not independent evidence (docs/TESTING.md section 1).

Units: `_kw_th` / `_kw_e` are slot-average powers, `_kwh_th` / `_kwh` energies over one slot or one day, `_kva` apparent
power, `_c` degrees Celsius. A slot is `slot_h` hours long, so energy = power x slot_h.

Tolerances. SPEC is silent on numerical tolerances, so they are chosen here and kept in `Tolerance`:
  the value in the plan and the value we recompute may differ by `abs_floor + rel x max(|a|, |b|)`;
  scenario JSON carries about 9 significant figures, and an LP solver is exact to about 1e-9 relative, so the defaults
  (abs_floor 1e-3, rel 1e-6) are far below any real modelling error (a 1% mistake is 1e4 times larger) and far above
  serialisation noise (observed worst balance residual on the shipped scenarios is about 6e-6 kW_th).
  A flow may sit `negative_floor` below zero (solver and rounding noise), no more. A tank state (kWh_th) is a sum of many flows
  and is judged like the recursion and the upper bound: it may sit `abs_floor + rel x capacity` below zero.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from ushma.types import DispatchPlan, DispatchSlot, DispatchTotals

# ---- unit definitions quoted in SPEC_MODELS.md (header and section 2); these are not plant data -------------------
KWH_PER_GJ = 277.78                 # SPEC header: GJ = 277.78 kWh
KJ_PER_KCAL = 4.1868                # SPEC header: 1 kcal = 4.1868 kJ
# Invariant 4 / D5 / SPEC section 3: the heat pump never serves water hotter than this, whatever the config says.
HP_SINK_LIMIT_C = 90.0

# ---- constraint names (stable strings; tests assert on them) --------------------------------------------------------
SLOT_LAYOUT = "slot_layout"
STATUS_SHAPE = "status_shape"
DEMAND_UNCHANGED_ELIGIBLE = "demand_unchanged_eligible_kw_th"
DEMAND_UNCHANGED_BOILER_ONLY = "demand_unchanged_boiler_only_kw_th"
DEMAND_UNCHANGED_NON_RECIPE = "demand_unchanged_non_recipe_kw_th"
PRICE_MATCHES_TARIFF = "price_matches_tariff_rs_per_kwh"
HEAT_BALANCE_ELIGIBLE = "heat_balance_eligible_kw_th"
HEAT_BALANCE_TOTAL = "heat_balance_total_kw_th"
BOILER_ONLY_BY_BOILER = "boiler_only_served_by_boiler_kw_th"
BOILER_TOTAL = "boiler_kw_th_is_sum_of_parts"
BOILER_OUTPUT = "boiler_output_kw_th_is_useful_over_distribution_eff"
HP_SPLIT = "hp_kw_th_is_process_plus_tank"
HP_ELECTRIC = "hp_kw_e_is_thermal_over_cop"
HP_CAPACITY = "hp_kw_th_over_capacity"
HP_ONLY_ELIGIBLE_HEAT = "hp_serves_only_eligible_heat_kw_th"
HP_TEMPERATURE_CONFIG = "hp_temperature_limits_c"
TANK_SOC_RECURSION = "tank_soc_recursion_kwh_th"
TANK_SOC_RANGE = "tank_soc_within_capacity_kwh_th"
TANK_CYCLIC = "tank_soc_cyclic_kwh_th"
PLANT_KVA_CONTRACT = "plant_kva_over_contract_kva"
PLANT_KVA_BASE = "plant_kva_covers_heat_pump_kva"
PLANT_KVA_DECOMPOSED = "plant_kva_is_base_plus_hp_kva"
HP_KVA_LIMIT = "hp_kw_th_over_kva_limit"
RUN_ON_DEMAND_RULE = "run_on_demand_hp_is_min_of_demand_and_limits_kw_th"
RECOVERED_MATCHES_INPUT = "recovered_matches_input_kw_th"
NEGATIVE_FLOW = "negative_flow"
BASELINE_NO_HEAT_PUMP = "baseline_no_heat_pump_uses_no_hp_kw_th"
BASELINE_NO_TANK = "baseline_no_tank_uses_no_tank_kw_th"
TOTAL_PREFIX = "total_"
STEP_SPLIT_ELIGIBLE = "step_preheat_split_eligible_kwh_th"
STEP_SPLIT_BOILER_ONLY = "step_preheat_split_boiler_only_kwh_th"
ENERGY_CONSERVED = "demand_energy_conserved_kwh_th"


@dataclass(frozen=True)
class Violation:
    """One broken rule. `slot` is None for whole-day rules. `detail` names the object when a slot is not enough."""
    slot: int | None
    constraint: str
    expected: float
    actual: float
    tolerance: float
    detail: str = ""


@dataclass(frozen=True)
class Tolerance:
    """Numerical slack (see the module docstring for the reasoning)."""
    abs_floor: float = 1e-3          # kW_th, kW_e, kVA, kWh, GJ, rupees, tonnes: absolute part
    rel: float = 1e-6                # relative part, of the larger of the two compared values
    negative_floor: float = 1e-6     # a flow may be this far below zero

    def band(self, a: float, b: float) -> float:
        return self.abs_floor + self.rel * max(abs(a), abs(b))


@dataclass(frozen=True)
class PlanInputs:
    """Everything the checker needs besides the plan. All of it comes from config or from the compiled day."""
    slot_h: float                              # slot length, hours
    eligible_kw_th: Sequence[float]            # E1 demand the heat pump may serve (D17, D26)
    boiler_only_kw_th: Sequence[float]         # E1 demand only the boiler may serve
    non_recipe_kw_th: Sequence[float]          # D30: heat outside the recipes, boiler only
    price_rs_per_kwh: Sequence[float]          # tariff price per slot, SPEC section 1
    cop: float                                 # SPEC section 3
    hp_kw_th_max: float
    tank_capacity_kwh_th: float                # SPEC section 4: volume x 1.163 x dT
    tank_loss_per_day: float                   # SPEC section 4: loss_per_day
    contract_kva: float
    pf: float
    boiler_eff: float                          # boiler x distribution, fraction (after fixes: the plan runs after fixes)
    distribution_eff: float
    coal_rs_per_kg: float                      # SPEC section 2
    coal_gcv_kcal_per_kg: float
    fuel_ef_t_per_gj: float
    grid_ef_t_per_mwh: float
    max_preheat_temp_c: float                  # D26: heat-pump heat is credited to a bath only up to here
    hp_max_delivery_temp_c: float              # SPEC section 3
    # Optional series. Empty = not supplied, and the checks that need them are skipped.
    recovered_kw_th: Sequence[float] = ()      # Stage 2 effluent recovery per slot (D18); a DispatchInput's kWh per slot / slot_h
    base_kva: Sequence[float] = ()             # the plant's own load per slot, before the heat pump (SPEC section 8 'existing_kva_t')
    demand_rs_per_kva_day: float = 0.0         # SPEC section 1 (D47): rate per kVA a month / billing days per month
    billing_floor_kva: float = 0.0             # floor fraction x contract demand
    md_slots: Sequence[bool] = ()              # slots that count for maximum demand; empty = all


@dataclass(frozen=True)
class StepSplit:
    """One compiled recipe step, for the preheat-split check (SPEC section 5 with the D26 limit)."""
    fill_temp_c: float
    target_temp_c: float
    heating_kwh_th: float
    hold_loss_kwh_th: float
    eligible_kwh_th: float
    boiler_only_kwh_th: float
    detail: str = ""


# ---------------------------------------------------------------- small formulas from the SPEC
def tank_loss_per_slot(tank_loss_per_day: float, slot_h: float) -> float:
    """loss_per_slot = 1 - (1 - loss_per_day)^(1/slots_per_day), slots_per_day = 24 / slot_h.   (SPEC section 4; fraction)"""
    return 1.0 - (1.0 - tank_loss_per_day) ** (slot_h / 24.0)


def coal_rs_per_gj_fuel(coal_rs_per_kg: float, coal_gcv_kcal_per_kg: float) -> float:
    """coal_rs_per_gj_fuel = coal_rs_per_kg / (gcv_kcal_per_kg x 4.1868 / 1000) x 1000.   (SPEC section 2; rupees per GJ of fuel)"""
    return coal_rs_per_kg / (coal_gcv_kcal_per_kg * KJ_PER_KCAL / 1000.0) * 1000.0


def _near(actual: float, expected: float, tol: Tolerance) -> bool:
    return abs(actual - expected) <= tol.band(actual, expected)


def _slot_values(slots: Sequence[DispatchSlot], name: str) -> list[float]:
    return [float(getattr(s, name)) for s in slots]


# ---------------------------------------------------------------- the checks
def check_status_shape(plan: DispatchPlan) -> list[Violation]:
    """An infeasible plan has no slots and no totals but must say why; a feasible one needs both.   (SPEC section 8; types.DispatchPlan)"""
    out: list[Violation] = []
    if plan.status == "infeasible":
        if plan.slots or plan.totals is not None:
            out.append(Violation(None, STATUS_SHAPE, 0.0, float(len(plan.slots)), 0.0, "infeasible plan must have no slots or totals"))
        if not plan.message.strip():
            out.append(Violation(None, STATUS_SHAPE, 1.0, 0.0, 0.0, "infeasible plan must say which limit failed"))
    else:
        if not plan.slots or plan.totals is None:
            out.append(Violation(None, STATUS_SHAPE, 1.0, 0.0, 0.0, f"status {plan.status!r} needs slots and totals"))
    return out


def check_config_temperatures(inputs: PlanInputs) -> list[Violation]:
    """max_preheat_temp_c <= hp_max_delivery_temp_c <= 90 degC.   (SPEC section 3 'reject configs with T_sink_c > 90'; invariant 4; D5, D26)

    The plan carries no temperatures, so this is the only place the 90 degC rule can be tested on the inputs."""
    out: list[Violation] = []
    if inputs.hp_max_delivery_temp_c > HP_SINK_LIMIT_C:
        out.append(Violation(None, HP_TEMPERATURE_CONFIG, HP_SINK_LIMIT_C, inputs.hp_max_delivery_temp_c, 0.0, "hp_max_delivery_temp_c"))
    if inputs.max_preheat_temp_c > inputs.hp_max_delivery_temp_c:
        out.append(Violation(None, HP_TEMPERATURE_CONFIG, inputs.hp_max_delivery_temp_c, inputs.max_preheat_temp_c, 0.0, "max_preheat_temp_c"))
    return out


def check_slot_layout(slots: Sequence[DispatchSlot], inputs: PlanInputs) -> list[Violation]:
    """Slots are numbered 0..n-1 in order and every input series has one value per slot.   (SPEC section 8: slots t = 0..n-1)"""
    out: list[Violation] = []
    n = len(slots)
    series = {
        "eligible_kw_th": inputs.eligible_kw_th, "boiler_only_kw_th": inputs.boiler_only_kw_th,
        "non_recipe_kw_th": inputs.non_recipe_kw_th, "price_rs_per_kwh": inputs.price_rs_per_kwh,
    }
    if inputs.recovered_kw_th:
        series["recovered_kw_th"] = inputs.recovered_kw_th
    if inputs.base_kva:
        series["base_kva"] = inputs.base_kva
    for name, values in series.items():
        if len(values) != n:
            out.append(Violation(None, SLOT_LAYOUT, float(n), float(len(values)), 0.0, f"input {name} has {len(values)} values"))
    for position, slot in enumerate(slots):
        if slot.slot != position:
            out.append(Violation(position, SLOT_LAYOUT, float(position), float(slot.slot), 0.0, "slot index out of order"))
    return out


def check_demand_unchanged(slots: Sequence[DispatchSlot], inputs: PlanInputs, tol: Tolerance) -> list[Violation]:
    """The plan restates the compiled demand and tariff exactly: nothing is moved, dropped or re-priced.
    (Invariant 3: recipes and throughput are hard constraints; SPEC section 8 'equality: demand is never unmet or moved';
    D30 for the non-recipe load; SPEC section 1 for price.)"""
    out: list[Violation] = []
    pairs = (
        (DEMAND_UNCHANGED_ELIGIBLE, "demand_eligible_kw_th", inputs.eligible_kw_th),
        (DEMAND_UNCHANGED_BOILER_ONLY, "demand_boiler_only_kw_th", inputs.boiler_only_kw_th),
        (DEMAND_UNCHANGED_NON_RECIPE, "demand_non_recipe_kw_th", inputs.non_recipe_kw_th),
        (PRICE_MATCHES_TARIFF, "price_rs_per_kwh", inputs.price_rs_per_kwh),
    )
    if inputs.recovered_kw_th:
        pairs += ((RECOVERED_MATCHES_INPUT, "recovered_kw_th", inputs.recovered_kw_th),)
    for name, attr, expected_series in pairs:
        for slot, expected in zip(slots, expected_series):
            actual = float(getattr(slot, attr))
            if not _near(actual, expected, tol):
                out.append(Violation(slot.slot, name, expected, actual, tol.band(actual, expected)))
    return out


def check_heat_balance(slots: Sequence[DispatchSlot], inputs: PlanInputs, tol: Tolerance) -> list[Violation]:
    """Every slot (SPEC section 8; types.DispatchSlot docstring):
        eligible - recovered = hp_to_process + tank_to_process + boiler_eligible                    (equality)
        boiler-only demand   = boiler_only_kw_th                                                    (boiler alone, constant)
        boiler_kw_th         = boiler_eligible + boiler_only + non_recipe                           (D30)
        boiler_output        = boiler_kw_th / distribution_eff                                      (D28)
        eligible - recovered + boiler_only + non_recipe = hp_to_process + tank_to_process + boiler_kw_th
    All in kW_th."""
    out: list[Violation] = []
    for s in slots:
        supplied = s.hp_to_process_kw_th + s.tank_to_process_kw_th + s.boiler_eligible_kw_th
        needed = s.demand_eligible_kw_th - s.recovered_kw_th
        if not _near(supplied, needed, tol):
            out.append(Violation(s.slot, HEAT_BALANCE_ELIGIBLE, needed, supplied, tol.band(supplied, needed)))
        if not _near(s.boiler_only_kw_th, s.demand_boiler_only_kw_th, tol):
            out.append(Violation(s.slot, BOILER_ONLY_BY_BOILER, s.demand_boiler_only_kw_th, s.boiler_only_kw_th,
                                 tol.band(s.boiler_only_kw_th, s.demand_boiler_only_kw_th)))
        parts = s.boiler_eligible_kw_th + s.boiler_only_kw_th + s.demand_non_recipe_kw_th
        if not _near(s.boiler_kw_th, parts, tol):
            out.append(Violation(s.slot, BOILER_TOTAL, parts, s.boiler_kw_th, tol.band(s.boiler_kw_th, parts)))
        output = s.boiler_kw_th / inputs.distribution_eff
        if not _near(s.boiler_output_kw_th, output, tol):
            out.append(Violation(s.slot, BOILER_OUTPUT, output, s.boiler_output_kw_th, tol.band(s.boiler_output_kw_th, output)))
        total_needed = (s.demand_eligible_kw_th - s.recovered_kw_th + s.demand_boiler_only_kw_th + s.demand_non_recipe_kw_th)
        total_supplied = s.hp_to_process_kw_th + s.tank_to_process_kw_th + s.boiler_kw_th
        if not _near(total_supplied, total_needed, tol):
            out.append(Violation(s.slot, HEAT_BALANCE_TOTAL, total_needed, total_supplied, tol.band(total_supplied, total_needed)))
    return out


def check_heat_pump(slots: Sequence[DispatchSlot], inputs: PlanInputs, tol: Tolerance) -> list[Violation]:
    """Heat-pump rules, every slot.
        hp_kw_th = hp_to_process + hp_to_tank                    (types.DispatchSlot)
        hp_kw_e  = hp_kw_th / COP                                 (SPEC section 3, fixed COP; kW_e)
        hp_kw_th <= hp_kw_th_max                                  (SPEC section 8 q_t limit; kW_th)
        hp_to_process + tank_to_process <= eligible - recovered   (the heat pump and the tank only ever serve heat at or below
                                                                   max_preheat_temp_c, which is what `eligible` means: D17, D26,
                                                                   invariant 4; the plan has no temperatures to test directly)
    """
    out: list[Violation] = []
    for s in slots:
        split = s.hp_to_process_kw_th + s.hp_to_tank_kw_th
        if not _near(s.hp_kw_th, split, tol):
            out.append(Violation(s.slot, HP_SPLIT, split, s.hp_kw_th, tol.band(s.hp_kw_th, split)))
        electric = s.hp_kw_th / inputs.cop
        if not _near(s.hp_kw_e, electric, tol):
            out.append(Violation(s.slot, HP_ELECTRIC, electric, s.hp_kw_e, tol.band(s.hp_kw_e, electric)))
        if s.hp_kw_th > inputs.hp_kw_th_max + tol.band(s.hp_kw_th, inputs.hp_kw_th_max):
            out.append(Violation(s.slot, HP_CAPACITY, inputs.hp_kw_th_max, s.hp_kw_th, tol.band(s.hp_kw_th, inputs.hp_kw_th_max)))
        served = s.hp_to_process_kw_th + s.tank_to_process_kw_th
        ceiling = s.demand_eligible_kw_th - s.recovered_kw_th
        if served > ceiling + tol.band(served, ceiling):
            out.append(Violation(s.slot, HP_ONLY_ELIGIBLE_HEAT, ceiling, served, tol.band(served, ceiling)))
    return out


def check_tank(slots: Sequence[DispatchSlot], inputs: PlanInputs, tol: Tolerance) -> list[Violation]:
    """Tank rules (SPEC section 4 and section 8). soc is kWh_th at the start of a slot; charge/discharge are kW_th x slot_h.
        soc[t+1] = soc[t] x (1 - loss_per_slot) + hp_to_tank x slot_h - tank_to_process x slot_h
        0 <= soc[t] <= capacity_kwh_th, including the end-of-day state
        soc[n] = soc[0]                         (cyclic day: SPEC section 8 'soc_96 = soc_0')
    The end-of-day state soc[n] is not in the plan; it is the recursion applied to the last slot."""
    out: list[Violation] = []
    if not slots:
        return out
    loss = tank_loss_per_slot(inputs.tank_loss_per_day, inputs.slot_h)
    n = len(slots)
    soc = [s.tank_soc_kwh_th for s in slots]

    def after(t: int) -> float:
        s = slots[t]
        return soc[t] * (1.0 - loss) + (s.hp_to_tank_kw_th - s.tank_to_process_kw_th) * inputs.slot_h

    for t in range(n - 1):
        expected = after(t)
        if not _near(soc[t + 1], expected, tol):
            out.append(Violation(t + 1, TANK_SOC_RECURSION, expected, soc[t + 1], tol.band(soc[t + 1], expected), f"soc[{t + 1}] from soc[{t}]"))
    end = after(n - 1)
    if not _near(end, soc[0], tol):
        out.append(Violation(n - 1, TANK_CYCLIC, soc[0], end, tol.band(end, soc[0]), "end-of-day soc against soc[0]"))
    # State quantity (kWh_th): the lower bound gets the same slack as the upper bound and the recursion, abs_floor + rel x capacity,
    # not the tighter flow `negative_floor`. LP/CBC noise on the state (observed -3.2e-6 kWh_th on a 121 kWh_th tank) is not a
    # real violation; a tank clearly below empty still is.
    empty_slack_kwh_th = tol.band(0.0, inputs.tank_capacity_kwh_th)
    for t, value in enumerate(soc):
        if value < -empty_slack_kwh_th:
            out.append(Violation(t, TANK_SOC_RANGE, 0.0, value, empty_slack_kwh_th, "below empty"))
        if value > inputs.tank_capacity_kwh_th + tol.band(value, inputs.tank_capacity_kwh_th):
            out.append(Violation(t, TANK_SOC_RANGE, inputs.tank_capacity_kwh_th, value, tol.band(value, inputs.tank_capacity_kwh_th), "above capacity"))
    if end < -empty_slack_kwh_th or end > inputs.tank_capacity_kwh_th + tol.band(end, inputs.tank_capacity_kwh_th):
        out.append(Violation(n - 1, TANK_SOC_RANGE, inputs.tank_capacity_kwh_th, end, tol.band(end, inputs.tank_capacity_kwh_th), "end-of-day state out of range"))
    return out


def check_contract(slots: Sequence[DispatchSlot], inputs: PlanInputs, tol: Tolerance) -> list[Violation]:
    """plant_kva <= contract_kva in every slot (SPEC section 8: existing_kva_t + p_t / PF <= contract_kva), and the plant's kVA
    covers at least the heat pump's own draw hp_kw_e / pf (the plant's base load cannot be negative).

    When `inputs.base_kva` is given (the plant's own load, e.g. the no-heat-pump baseline's plant_kva, where hp = 0 so
    plant_kva = base), two more rules use it, so a wrong kVA formula in the plan cannot hide:
        plant_kva = base_kva + hp_kw_e / pf                                           (kVA)
        hp_kw_th <= (contract_kva - base_kva) x pf x COP    (SPEC section 8 q_t limit, with x slot_h on both sides; kW_th)"""
    out: list[Violation] = []
    for s in slots:
        if s.plant_kva > inputs.contract_kva + tol.band(s.plant_kva, inputs.contract_kva):
            out.append(Violation(s.slot, PLANT_KVA_CONTRACT, inputs.contract_kva, s.plant_kva, tol.band(s.plant_kva, inputs.contract_kva)))
        hp_kva = s.hp_kw_e / inputs.pf
        if s.plant_kva < hp_kva - tol.band(s.plant_kva, hp_kva):
            out.append(Violation(s.slot, PLANT_KVA_BASE, hp_kva, s.plant_kva, tol.band(s.plant_kva, hp_kva)))
    if inputs.base_kva:
        for s, base in zip(slots, inputs.base_kva):
            decomposed = base + s.hp_kw_e / inputs.pf
            if not _near(s.plant_kva, decomposed, tol):
                out.append(Violation(s.slot, PLANT_KVA_DECOMPOSED, decomposed, s.plant_kva, tol.band(s.plant_kva, decomposed)))
            limit = max(0.0, inputs.contract_kva - base) * inputs.pf * inputs.cop
            if s.hp_kw_th > limit + tol.band(s.hp_kw_th, limit):
                out.append(Violation(s.slot, HP_KVA_LIMIT, limit, s.hp_kw_th, tol.band(s.hp_kw_th, limit)))
    return out


_NON_NEGATIVE = (
    "demand_eligible_kw_th", "demand_boiler_only_kw_th", "demand_non_recipe_kw_th", "recovered_kw_th",
    "hp_kw_e", "hp_kw_th", "hp_to_process_kw_th", "hp_to_tank_kw_th", "tank_to_process_kw_th",
    "boiler_eligible_kw_th", "boiler_only_kw_th", "boiler_kw_th", "boiler_output_kw_th", "plant_kva",
)


def check_non_negative(slots: Sequence[DispatchSlot], tol: Tolerance) -> list[Violation]:
    """No flow or demand is below zero (to `negative_floor`).   (SPEC section 8: variables >= 0)
    The tank state `tank_soc_kwh_th` is not here: `check_tank` bounds it below by 0 with the state tolerance instead."""
    out: list[Violation] = []
    for s in slots:
        for name in _NON_NEGATIVE:
            value = float(getattr(s, name))
            if value < -tol.negative_floor:
                out.append(Violation(s.slot, NEGATIVE_FLOW, 0.0, value, tol.negative_floor, name))
    return out


def _run_on_demand_limits(plan: DispatchPlan, inputs: PlanInputs) -> list[float | None]:
    """limit_t = min(hp_kw_th_max, (contract_kva - base_kva_t) x pf x COP) for baseline (b); None when it cannot be evaluated."""
    if plan.strategy != "run_on_demand" or not inputs.base_kva:
        return [None] * len(plan.slots)
    return [min(inputs.hp_kw_th_max, max(0.0, inputs.contract_kva - base) * inputs.pf * inputs.cop) for base in inputs.base_kva]


def check_strategy(plan: DispatchPlan, inputs: PlanInputs, tol: Tolerance) -> list[Violation]:
    """Baselines are defined by what they leave out (SPEC section 8): (a) no heat pump at all, (b) run on demand, no tank.
        (b): hp_kw_th = min(eligible - recovered, limit_t), limit_t = min(hp_kw_th_max, (contract_kva - base_kva) x pf x COP)
             (needs `inputs.base_kva`; kW_th)"""
    out: list[Violation] = []
    for s, limit_kw_th in zip(plan.slots, _run_on_demand_limits(plan, inputs)):
        if limit_kw_th is not None:
            want = min(s.demand_eligible_kw_th - s.recovered_kw_th, limit_kw_th)
            if not _near(s.hp_kw_th, want, tol):
                out.append(Violation(s.slot, RUN_ON_DEMAND_RULE, want, s.hp_kw_th, tol.band(s.hp_kw_th, want)))
        if plan.strategy == "no_heat_pump":
            for value in (s.hp_kw_th, s.hp_kw_e, s.hp_to_process_kw_th, s.hp_to_tank_kw_th):
                if abs(value) > tol.negative_floor:
                    out.append(Violation(s.slot, BASELINE_NO_HEAT_PUMP, 0.0, value, tol.negative_floor))
        if plan.strategy in ("no_heat_pump", "run_on_demand"):
            for value in (s.hp_to_tank_kw_th, s.tank_to_process_kw_th, s.tank_soc_kwh_th):
                if abs(value) > tol.negative_floor:
                    out.append(Violation(s.slot, BASELINE_NO_TANK, 0.0, value, tol.negative_floor))
    return out


def check_totals(slots: Sequence[DispatchSlot], totals: DispatchTotals, inputs: PlanInputs, tol: Tolerance) -> list[Violation]:
    """Reported day totals equal the sums over slots (types.DispatchTotals; SPEC sections 2, 3, 4, 8).  Whole-day rules, slot=None.
        boiler_heat_kwh_th   = sum boiler_kw_th x slot_h
        fuel_gj              = boiler_heat_kwh_th / boiler_eff / 277.78                       (boiler_eff = boiler x distribution)
        hp_elec_kwh          = sum hp_kw_e x slot_h                  hp_heat_kwh_th = sum hp_kw_th x slot_h
        recovered_kwh_th     = sum recovered_kw_th x slot_h
        tank_loss_kwh_th     = sum soc[t] x loss_per_slot            (loss acts on the start-of-slot state, SPEC section 4)
        fuel_cost_rs         = fuel_gj x coal_rs_per_gj_fuel                                  (SPEC section 2)
        electricity_cost_rs  = sum price x hp_kw_e x slot_h          (price is already per kWh: SPEC section 1)
        md_kva               = max plant_kva over the counted slots                           (SPEC section 1, D47)
        billed_kva           = max(md_kva, billing_floor_kva)
        demand_charge_rs     = demand_rs_per_kva_day x billed_kva
        cost_rs              = fuel_cost_rs + electricity_cost_rs + demand_charge_rs
        co2_t                = fuel_gj x fuel_ef_t_per_gj + hp_elec_kwh / 1000 x grid_ef_t_per_mwh   (SPEC sections 2 and 3)
        peak_kva             = max plant_kva               peak_boiler_output_kw_th = max boiler_output_kw_th
    """
    h = inputs.slot_h
    boiler_heat = sum(s.boiler_kw_th for s in slots) * h
    fuel_gj = boiler_heat / inputs.boiler_eff / KWH_PER_GJ
    hp_elec = sum(s.hp_kw_e for s in slots) * h
    loss = tank_loss_per_slot(inputs.tank_loss_per_day, inputs.slot_h)
    fuel_cost = fuel_gj * coal_rs_per_gj_fuel(inputs.coal_rs_per_kg, inputs.coal_gcv_kcal_per_kg)
    elec_cost = sum(s.price_rs_per_kwh * s.hp_kw_e for s in slots) * h
    counted = inputs.md_slots or (True,) * len(slots)
    md_kva = max((s.plant_kva for s, on in zip(slots, counted) if on), default=0.0)
    billed = max(md_kva, inputs.billing_floor_kva)
    demand = inputs.demand_rs_per_kva_day * billed
    expected = {
        "md_kva": (md_kva, totals.md_kva),
        "billed_kva": (billed, totals.billed_kva),
        "demand_charge_rs": (demand, totals.demand_charge_rs),
        "boiler_heat_kwh_th": (boiler_heat, totals.boiler_heat_kwh_th),
        "fuel_gj": (fuel_gj, totals.fuel_gj),
        "hp_elec_kwh": (hp_elec, totals.hp_elec_kwh),
        "hp_heat_kwh_th": (sum(s.hp_kw_th for s in slots) * h, totals.hp_heat_kwh_th),
        "recovered_kwh_th": (sum(s.recovered_kw_th for s in slots) * h, totals.recovered_kwh_th),
        "tank_loss_kwh_th": (sum(s.tank_soc_kwh_th for s in slots) * loss, totals.tank_loss_kwh_th),
        "fuel_cost_rs": (fuel_cost, totals.fuel_cost_rs),
        "electricity_cost_rs": (elec_cost, totals.electricity_cost_rs),
        "cost_rs": (fuel_cost + elec_cost + demand, totals.cost_rs),
        "co2_t": (fuel_gj * inputs.fuel_ef_t_per_gj + hp_elec / 1000.0 * inputs.grid_ef_t_per_mwh, totals.co2_t),
        "peak_kva": (max((s.plant_kva for s in slots), default=0.0), totals.peak_kva),
        "peak_boiler_output_kw_th": (max((s.boiler_output_kw_th for s in slots), default=0.0), totals.peak_boiler_output_kw_th),
    }
    out: list[Violation] = []
    for name, (want, got) in expected.items():
        if not _near(got, want, tol):
            out.append(Violation(None, TOTAL_PREFIX + name, want, got, tol.band(got, want)))
    return out


def check_step_preheat_split(steps: Sequence[StepSplit], max_preheat_temp_c: float, tol: Tolerance) -> list[Violation]:
    """Compiled steps split their heat at the preheat limit (SPEC section 5 'eligible share', with the limit set by D26 to
    max_preheat_temp_c, not the 90 degC written in section 5):
        share            = max(0, min(T_target, limit) - T_fill) / (T_target - T_fill)       (0 when T_target <= T_fill)
        eligible_kwh_th  = heating x share            + (hold_loss if T_target <= limit else 0)
        boiler_only_kwh_th = heating x (1 - share)    + (hold_loss if T_target >  limit else 0)
    This is the only place a temperature can be tied to the heat the heat pump may serve."""
    out: list[Violation] = []
    for index, step in enumerate(steps):
        rise = step.target_temp_c - step.fill_temp_c
        share = max(0.0, min(step.target_temp_c, max_preheat_temp_c) - step.fill_temp_c) / rise if rise > 0 else 0.0
        in_limit = step.target_temp_c <= max_preheat_temp_c
        eligible = step.heating_kwh_th * share + (step.hold_loss_kwh_th if in_limit else 0.0)
        boiler_only = step.heating_kwh_th * (1.0 - share) + (0.0 if in_limit else step.hold_loss_kwh_th)
        if not _near(step.eligible_kwh_th, eligible, tol):
            out.append(Violation(None, STEP_SPLIT_ELIGIBLE, eligible, step.eligible_kwh_th, tol.band(step.eligible_kwh_th, eligible), step.detail or f"step {index}"))
        if not _near(step.boiler_only_kwh_th, boiler_only, tol):
            out.append(Violation(None, STEP_SPLIT_BOILER_ONLY, boiler_only, step.boiler_only_kwh_th, tol.band(step.boiler_only_kwh_th, boiler_only), step.detail or f"step {index}"))
    return out


def check_energy_conserved(slots: Sequence[DispatchSlot], expected_eligible_kwh_th: float, expected_boiler_only_kwh_th: float,
                           slot_h: float, tol: Tolerance) -> list[Violation]:
    """The day's eligible and boiler-only heat in the plan equals the compiled batches' total: no recipe heat is dropped or invented
    (invariant 3; SPEC section 5 outputs). Energies in kWh_th."""
    out: list[Violation] = []
    for name, attr, want in ((ENERGY_CONSERVED + "_eligible", "demand_eligible_kw_th", expected_eligible_kwh_th),
                             (ENERGY_CONSERVED + "_boiler_only", "demand_boiler_only_kw_th", expected_boiler_only_kwh_th)):
        got = sum(getattr(s, attr) for s in slots) * slot_h
        if not _near(got, want, tol):
            out.append(Violation(None, name, want, got, tol.band(got, want)))
    return out


# ---------------------------------------------------------------- the entry point
def validate_plan(plan: DispatchPlan, inputs: PlanInputs, tol: Tolerance = Tolerance()) -> list[Violation]:
    """Run every check on one plan and return all violations (empty list = the plan is valid).

    An infeasible plan is valid when it has the right shape (no slots, no totals, a plain-words message): there is nothing else
    to verify."""
    out = check_status_shape(plan) + check_config_temperatures(inputs)
    if plan.status == "infeasible" or not plan.slots:
        return out
    slots = plan.slots
    layout = check_slot_layout(slots, inputs)
    out += layout
    if layout:
        return out          # series do not line up; later checks would only add noise
    out += check_demand_unchanged(slots, inputs, tol)
    out += check_heat_balance(slots, inputs, tol)
    out += check_heat_pump(slots, inputs, tol)
    out += check_tank(slots, inputs, tol)
    out += check_contract(slots, inputs, tol)
    out += check_non_negative(slots, tol)
    out += check_strategy(plan, inputs, tol)
    if plan.totals is not None:
        out += check_totals(slots, plan.totals, inputs, tol)
    return out


def constraint_names(violations: Sequence[Violation]) -> set[str]:
    """The distinct constraint names in a result (handy in tests and reports)."""
    return {v.constraint for v in violations}


