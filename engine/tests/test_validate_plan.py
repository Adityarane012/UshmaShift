"""Tests for the plan validator (`validate_plan.py`), and the validator run over every committed scenario.

Two layers:
  1. The validator is itself tested on hand-built plans: one valid (so the broken ones cannot pass vacuously) and several broken in one
     way each. The hand plan's numbers are typed here from SPEC sections 1-4 and 8 and checked by hand; none comes from the code under test.
  2. The validator is run over every plan in `data/scenarios/*.json` (the plan and the two baselines of each scenario). The scenario files
     are committed output of `ushma.scenarios build` (a freshness test elsewhere keeps them equal to what the code produces), so reading
     them does not call the dispatcher. Their plans are checked against inputs taken from the same file's plant block, demand block and
     tariff block (config values written there by the engine's loader), never from the dispatcher.

The hand plan: 4 slots of 6 h (one day), COP 4, pf 0.8, boiler 0.75 x distribution 0.8, loss per slot 0.1 (loss per day 1 - 0.9^4 = 0.3439).
"""
from __future__ import annotations

import dataclasses
import glob
import json
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import validate_plan as vp
from ushma import config
from ushma.types import DispatchPlan, DispatchSlot, DispatchTotals

ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = ROOT / "data" / "scenarios"
SPEC_KWH_TH_PER_M3_K = 1.163        # SPEC header and section 4: 1 m3 water over 1 K = 1.163 kWh_th


# ================================================================ the hand-built plan
def _slot(slot, price, elig, only, nonrec, rec, hp_e, hp_th, proc, to_tank, from_tank, soc, b_elig, b_only, boiler, out, kva) -> DispatchSlot:
    return DispatchSlot(
        slot=slot, price_rs_per_kwh=price, demand_eligible_kw_th=elig, demand_boiler_only_kw_th=only, demand_non_recipe_kw_th=nonrec,
        recovered_kw_th=rec, hp_kw_e=hp_e, hp_kw_th=hp_th, hp_to_process_kw_th=proc, hp_to_tank_kw_th=to_tank,
        tank_to_process_kw_th=from_tank, tank_soc_kwh_th=soc, boiler_eligible_kw_th=b_elig, boiler_only_kw_th=b_only,
        boiler_kw_th=boiler, boiler_output_kw_th=out, plant_kva=kva)


# columns: slot, price, elig, only, nonrec, rec, hp_e, hp_th, proc, to_tank, from_tank, soc, b_elig, b_only, boiler, output, kva
HAND_SLOTS = (
    _slot(0, 5.0, 100.0, 10.0, 5.0, 10.0, 30.0, 120.0, 80.0, 40.0, 0.0, 0.0, 10.0, 10.0, 25.0, 31.25, 87.5),
    _slot(1, 5.0, 100.0, 0.0, 5.0, 10.0, 30.0, 120.0, 90.0, 30.0, 0.0, 240.0, 0.0, 0.0, 5.0, 6.25, 87.5),
    _slot(2, 10.0, 100.0, 0.0, 5.0, 10.0, 0.0, 0.0, 0.0, 0.0, 40.0, 396.0, 50.0, 0.0, 55.0, 68.75, 60.0),
    _slot(3, 10.0, 100.0, 10.0, 5.0, 10.0, 0.0, 0.0, 0.0, 0.0, 17.46, 116.4, 72.54, 10.0, 87.54, 109.425, 60.0),
)
# Hand arithmetic, slot_h = 6 h:
#   soc: 0 -> 0.9*0 + 6*40 = 240 -> 0.9*240 + 6*30 = 396 -> 0.9*396 - 6*40 = 116.4 -> 0.9*116.4 - 6*17.46 = 0 (cyclic).
#   boiler heat = (25 + 5 + 55 + 87.54) * 6 = 1035.24 kWh_th;  fuel = 1035.24 / 0.6 / 277.78 = 6.21139 GJ.
#   coal = 10 / (5000 * 4.1868 / 1000) * 1000 = 477.6918 Rs/GJ;  fuel cost = 6.21139 * 477.6918 = 2967.13 Rs.
#   hp electricity = (30 + 30) * 6 = 360 kWh;  cost = 6 * (5*30 + 5*30) = 1800 Rs;  tank loss = 0.1 * (0 + 240 + 396 + 116.4) = 75.24 kWh_th.
#   co2 = 6.21139 * 0.0906 + 0.36 * 0.675 = 0.80575 t.
HAND_TOTALS = DispatchTotals(
    cost_rs=4767.130175254, fuel_cost_rs=2967.130175254, electricity_cost_rs=1800.0, fuel_gj=6.2113903088775, hp_elec_kwh=360.0,
    hp_heat_kwh_th=1440.0, boiler_heat_kwh_th=1035.24, recovered_kwh_th=240.0, tank_loss_kwh_th=75.24, co2_t=0.80575196198,
    peak_kva=87.5, peak_boiler_output_kw_th=109.425, md_kva=87.5, billed_kva=87.5)
HAND_PLAN = DispatchPlan(strategy="dispatch", status="optimal", message="", slots=HAND_SLOTS, totals=HAND_TOTALS)
HAND_INPUTS = vp.PlanInputs(
    slot_h=6.0, eligible_kw_th=(100.0,) * 4, boiler_only_kw_th=(10.0, 0.0, 0.0, 10.0), non_recipe_kw_th=(5.0,) * 4,
    price_rs_per_kwh=(5.0, 5.0, 10.0, 10.0), cop=4.0, hp_kw_th_max=120.0, tank_capacity_kwh_th=500.0, tank_loss_per_day=0.3439,
    contract_kva=100.0, pf=0.8, boiler_eff=0.6, distribution_eff=0.8, coal_rs_per_kg=10.0, coal_gcv_kcal_per_kg=5000.0,
    fuel_ef_t_per_gj=0.0906, grid_ef_t_per_mwh=0.675, max_preheat_temp_c=80.0, hp_max_delivery_temp_c=90.0)


def _with_slot(plan: DispatchPlan, index: int, **changes) -> DispatchPlan:
    slots = list(plan.slots)
    slots[index] = dataclasses.replace(slots[index], **changes)
    return dataclasses.replace(plan, slots=tuple(slots))


def _found(violations, constraint, slot=None):
    return [v for v in violations if v.constraint == constraint and (slot is None or v.slot == slot)]


# ---------------------------------------------------------------- the validator accepts a valid plan
def test_valid_hand_plan_has_no_violations():
    assert vp.validate_plan(HAND_PLAN, HAND_INPUTS) == []


def test_hand_plan_loss_per_slot_is_one_tenth():
    """SPEC section 4: loss_per_slot = 1 - (1 - loss_per_day)^(1/slots_per_day); here 1 - 0.6561^(1/4) = 0.1."""
    assert vp.tank_loss_per_slot(0.3439, 6.0) == pytest.approx(0.1, abs=1e-12)


def test_coal_rs_per_gj_fuel_matches_spec_section_2_by_hand():
    """10 Rs/kg at 5000 kcal/kg: 10 / (5000 x 4.1868 / 1000) x 1000 = 477.6918 Rs/GJ."""
    assert vp.coal_rs_per_gj_fuel(10.0, 5000.0) == pytest.approx(477.6918, abs=1e-4)


def test_plan_exactly_at_hp_capacity_and_exactly_at_contract_is_valid():
    inputs = dataclasses.replace(HAND_INPUTS, hp_kw_th_max=120.0, contract_kva=87.5)
    assert vp.validate_plan(HAND_PLAN, inputs) == []


# ---------------------------------------------------------------- the validator catches each break (SPEC section 8 rules)
def test_heat_balance_break_is_caught():
    broken = _with_slot(HAND_PLAN, 2, boiler_eligible_kw_th=40.0)       # eligible 100 - recovered 10 = 90 but only 40 + 40 delivered
    hits = _found(vp.validate_plan(broken, HAND_INPUTS), vp.HEAT_BALANCE_ELIGIBLE, slot=2)
    assert len(hits) == 1
    assert hits[0].expected == pytest.approx(90.0) and hits[0].actual == pytest.approx(80.0)
    assert hits[0].tolerance < 0.01


def test_heat_balance_slot_with_all_flows_scaled_up_is_caught():
    broken = _with_slot(HAND_PLAN, 1, hp_to_process_kw_th=100.0)        # delivers 100 kW_th where 90 is needed
    assert _found(vp.validate_plan(broken, HAND_INPUTS), vp.HEAT_BALANCE_ELIGIBLE, slot=1)


def test_boiler_only_demand_served_by_heat_pump_is_caught():
    broken = _with_slot(HAND_PLAN, 3, boiler_only_kw_th=0.0)            # 10 kW_th of >80 degC heat no longer on the boiler
    hits = _found(vp.validate_plan(broken, HAND_INPUTS), vp.BOILER_ONLY_BY_BOILER, slot=3)
    assert len(hits) == 1 and hits[0].expected == pytest.approx(10.0) and hits[0].actual == 0.0


def test_heat_pump_serving_more_than_eligible_demand_is_caught():
    """The preheat limit in kW terms: heat pump + tank cannot serve more than eligible - recovered (D17, D26, invariant 4)."""
    broken = _with_slot(HAND_PLAN, 1, hp_to_process_kw_th=100.0, hp_kw_th=130.0, hp_kw_e=32.5)
    assert _found(vp.validate_plan(broken, HAND_INPUTS), vp.HP_ONLY_ELIGIBLE_HEAT, slot=1)


def test_tank_soc_recursion_break_is_caught():
    broken = _with_slot(HAND_PLAN, 2, tank_soc_kwh_th=300.0)            # recursion from slot 1 gives 396
    hits = _found(vp.validate_plan(broken, HAND_INPUTS), vp.TANK_SOC_RECURSION, slot=2)
    assert len(hits) == 1 and hits[0].expected == pytest.approx(396.0) and hits[0].actual == pytest.approx(300.0)


def test_tank_not_cyclic_is_caught_and_nothing_else_is():
    """Discharge 10 instead of 17.46 in the last slot (boiler covers the rest), so the day ends with 44.76 kWh_th in the tank, not 0."""
    broken = _with_slot(HAND_PLAN, 3, tank_to_process_kw_th=10.0, boiler_eligible_kw_th=80.0, boiler_kw_th=95.0, boiler_output_kw_th=118.75)
    # Totals recomputed by hand for this plan so that only the cycle is wrong: boiler heat (25 + 5 + 55 + 95) * 6 = 1080 kWh_th,
    # fuel = 1080 / 0.6 / 277.78 = 6.47995 GJ, fuel cost = 6.47995 * 477.6918 = 3095.418 Rs, cost = 3095.418 + 1800, co2 = 6.47995 * 0.0906 + 0.243.
    totals = dataclasses.replace(HAND_TOTALS, boiler_heat_kwh_th=1080.0, fuel_gj=6.479948160415, fuel_cost_rs=3095.418056948,
                                 cost_rs=4895.418056948, co2_t=0.830083303334, peak_boiler_output_kw_th=118.75)
    broken = dataclasses.replace(broken, totals=totals)
    violations = vp.validate_plan(broken, HAND_INPUTS)
    assert vp.constraint_names(violations) == {vp.TANK_CYCLIC}
    assert violations[0].slot == 3
    assert violations[0].expected == pytest.approx(0.0) and violations[0].actual == pytest.approx(44.76)


def test_tank_above_capacity_is_caught_and_nothing_else_is():
    violations = vp.validate_plan(HAND_PLAN, dataclasses.replace(HAND_INPUTS, tank_capacity_kwh_th=300.0))
    assert vp.constraint_names(violations) == {vp.TANK_SOC_RANGE}
    assert [v.slot for v in violations] == [2]


def test_tank_below_empty_is_caught():
    broken = _with_slot(HAND_PLAN, 0, tank_soc_kwh_th=-5.0)
    assert _found(vp.validate_plan(broken, HAND_INPUTS), vp.TANK_SOC_RANGE, slot=0)


def _one_slot_plan_and_inputs(soc_kwh_th: float, tank_to_process_kw_th: float, capacity_kwh_th: float = 121.0):
    """A single 1 h slot on a 121 kWh_th tank: eligible demand 10 kW_th, no heat pump, tank drawn by `tank_to_process_kw_th`,
    boiler covers the rest. End-of-day state (derived) = soc x (1 - loss_per_slot) - tank_to_process x 1 h."""
    slot = _slot(0, 1.0, 10.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, tank_to_process_kw_th, soc_kwh_th,
                 10.0 - tank_to_process_kw_th, 0.0, 10.0 - tank_to_process_kw_th, (10.0 - tank_to_process_kw_th) / 0.8, 0.0)
    inputs = dataclasses.replace(
        HAND_INPUTS, slot_h=1.0, eligible_kw_th=(10.0,), boiler_only_kw_th=(0.0,), non_recipe_kw_th=(0.0,), price_rs_per_kwh=(1.0,),
        tank_capacity_kwh_th=capacity_kwh_th, tank_loss_per_day=0.1)
    return (slot,), inputs


def test_derived_end_of_day_soc_of_minus_3e_6_kwh_th_on_a_121_kwh_th_tank_is_solver_noise_and_accepted():
    """State tolerance is abs_floor + rel x capacity = 1e-3 + 1e-6 x 121 = 1.121e-3 kWh_th; -3e-6 is far inside it."""
    slots, inputs = _one_slot_plan_and_inputs(soc_kwh_th=0.0, tank_to_process_kw_th=3e-6)      # end = 0 - 3e-6 x 1 h = -3e-6 kWh_th
    assert vp.check_tank(slots, inputs, vp.Tolerance()) == []


def test_stored_soc_of_minus_3e_6_kwh_th_on_a_121_kwh_th_tank_is_solver_noise_and_accepted():
    slots, inputs = _one_slot_plan_and_inputs(soc_kwh_th=-3e-6, tank_to_process_kw_th=0.0)
    assert vp.check_tank(slots, inputs, vp.Tolerance()) == []
    assert vp.NEGATIVE_FLOW not in vp.constraint_names(vp.check_non_negative(slots, vp.Tolerance()))


def test_stored_soc_of_minus_3e_6_kwh_th_in_the_hand_plan_is_accepted_by_the_full_validator():
    assert vp.validate_plan(_with_slot(HAND_PLAN, 0, tank_soc_kwh_th=-3e-6), HAND_INPUTS) == []


def test_derived_end_of_day_soc_of_minus_half_kwh_th_is_still_flagged_as_below_empty():
    slots, inputs = _one_slot_plan_and_inputs(soc_kwh_th=0.0, tank_to_process_kw_th=0.5)       # end = -0.5 kWh_th
    hits = _found(vp.check_tank(slots, inputs, vp.Tolerance()), vp.TANK_SOC_RANGE, slot=0)
    assert len(hits) == 1 and hits[0].detail == "end-of-day state out of range"
    assert hits[0].actual == pytest.approx(-0.5, abs=1e-9)
    assert hits[0].tolerance == pytest.approx(1e-3 + 1e-6 * 121.0)


def test_stored_soc_of_minus_half_kwh_th_is_still_flagged_as_below_empty():
    slots, inputs = _one_slot_plan_and_inputs(soc_kwh_th=-0.5, tank_to_process_kw_th=0.0)
    assert _found(vp.check_tank(slots, inputs, vp.Tolerance()), vp.TANK_SOC_RANGE, slot=0)


def test_state_tolerance_does_not_loosen_the_flow_floor():
    """A flow 3e-6 below zero is still over the 1e-6 negative_floor, whatever the tank's capacity."""
    assert _found(vp.validate_plan(_with_slot(HAND_PLAN, 2, boiler_eligible_kw_th=-3e-6), HAND_INPUTS), vp.NEGATIVE_FLOW, slot=2)


def test_plant_kva_over_contract_is_caught_and_nothing_else_is():
    violations = vp.validate_plan(HAND_PLAN, dataclasses.replace(HAND_INPUTS, contract_kva=80.0))
    assert vp.constraint_names(violations) == {vp.PLANT_KVA_CONTRACT}
    assert sorted(v.slot for v in violations) == [0, 1]
    assert violations[0].expected == 80.0 and violations[0].actual == pytest.approx(87.5)


def test_heat_pump_above_capacity_is_caught_and_nothing_else_is():
    """Capacity alone: the balance, COP and kVA relations of the plan stay consistent."""
    violations = vp.validate_plan(HAND_PLAN, dataclasses.replace(HAND_INPUTS, hp_kw_th_max=100.0))
    assert vp.constraint_names(violations) == {vp.HP_CAPACITY}
    assert sorted(v.slot for v in violations) == [0, 1]
    assert violations[0].expected == 100.0 and violations[0].actual == pytest.approx(120.0)


def test_heat_pump_electric_not_thermal_over_cop_is_caught():
    broken = _with_slot(HAND_PLAN, 0, hp_kw_e=40.0)                     # 120 / 4 = 30, not 40
    hits = _found(vp.validate_plan(broken, HAND_INPUTS), vp.HP_ELECTRIC, slot=0)
    assert len(hits) == 1 and hits[0].expected == pytest.approx(30.0) and hits[0].actual == pytest.approx(40.0)


def test_heat_pump_thermal_not_process_plus_tank_is_caught():
    broken = _with_slot(HAND_PLAN, 0, hp_kw_th=110.0)
    assert _found(vp.validate_plan(broken, HAND_INPUTS), vp.HP_SPLIT, slot=0)


def test_boiler_output_not_useful_over_distribution_efficiency_is_caught():
    broken = _with_slot(HAND_PLAN, 2, boiler_output_kw_th=55.0)         # 55 / 0.8 = 68.75
    assert _found(vp.validate_plan(broken, HAND_INPUTS), vp.BOILER_OUTPUT, slot=2)


def test_negative_flow_is_caught():
    broken = _with_slot(HAND_PLAN, 2, boiler_eligible_kw_th=-0.5)
    assert _found(vp.validate_plan(broken, HAND_INPUTS), vp.NEGATIVE_FLOW, slot=2)


def test_negative_flow_within_noise_floor_is_allowed():
    """A flow may sit 1e-6 below zero (rounding), no more; 5e-7 passes, 5e-5 does not."""
    assert vp.validate_plan(_with_slot(HAND_PLAN, 2, hp_to_tank_kw_th=-5e-7), HAND_INPUTS) == []
    assert _found(vp.validate_plan(_with_slot(HAND_PLAN, 2, hp_to_tank_kw_th=-5e-5), HAND_INPUTS), vp.NEGATIVE_FLOW, slot=2)


def test_moved_demand_is_caught():
    """Invariant 3: the plan may not change the compiled demand."""
    broken = _with_slot(HAND_PLAN, 1, demand_eligible_kw_th=90.0, recovered_kw_th=0.0)
    violations = vp.validate_plan(broken, HAND_INPUTS)
    assert _found(violations, vp.DEMAND_UNCHANGED_ELIGIBLE, slot=1)


def test_wrong_price_in_plan_is_caught():
    broken = _with_slot(HAND_PLAN, 2, price_rs_per_kwh=9.0)
    assert _found(vp.validate_plan(broken, HAND_INPUTS), vp.PRICE_MATCHES_TARIFF, slot=2)


def test_slot_index_out_of_order_is_caught():
    broken = _with_slot(HAND_PLAN, 1, slot=5)
    assert _found(vp.validate_plan(broken, HAND_INPUTS), vp.SLOT_LAYOUT, slot=1)


def test_input_series_of_wrong_length_is_caught():
    inputs = dataclasses.replace(HAND_INPUTS, price_rs_per_kwh=(5.0, 5.0, 10.0))
    assert _found(vp.validate_plan(HAND_PLAN, inputs), vp.SLOT_LAYOUT)


@pytest.mark.parametrize("field,scale", [
    ("cost_rs", 1.01), ("fuel_cost_rs", 1.01), ("electricity_cost_rs", 1.01), ("fuel_gj", 1.01), ("hp_elec_kwh", 1.01),
    ("hp_heat_kwh_th", 1.01), ("boiler_heat_kwh_th", 1.01), ("recovered_kwh_th", 1.01), ("tank_loss_kwh_th", 1.01),
    ("co2_t", 1.01), ("peak_kva", 1.01), ("peak_boiler_output_kw_th", 1.01),
])
def test_reported_total_that_is_not_the_sum_of_slots_is_caught(field, scale):
    totals = dataclasses.replace(HAND_TOTALS, **{field: getattr(HAND_TOTALS, field) * scale})
    violations = vp.validate_plan(dataclasses.replace(HAND_PLAN, totals=totals), HAND_INPUTS)
    assert vp.constraint_names(violations) == {vp.TOTAL_PREFIX + field}
    assert violations[0].slot is None


def test_baseline_without_heat_pump_that_uses_one_is_caught():
    violations = vp.validate_plan(dataclasses.replace(HAND_PLAN, strategy="no_heat_pump"), HAND_INPUTS)
    assert vp.BASELINE_NO_HEAT_PUMP in vp.constraint_names(violations)


def test_run_on_demand_baseline_that_uses_the_tank_is_caught():
    violations = vp.validate_plan(dataclasses.replace(HAND_PLAN, strategy="run_on_demand"), HAND_INPUTS)
    assert vp.BASELINE_NO_TANK in vp.constraint_names(violations)


def test_preheat_limit_above_heat_pump_delivery_limit_is_caught():
    violations = vp.validate_plan(HAND_PLAN, dataclasses.replace(HAND_INPUTS, max_preheat_temp_c=95.0, hp_max_delivery_temp_c=95.0))
    assert [v.detail for v in _found(violations, vp.HP_TEMPERATURE_CONFIG)] == ["hp_max_delivery_temp_c"]
    violations = vp.validate_plan(HAND_PLAN, dataclasses.replace(HAND_INPUTS, max_preheat_temp_c=88.0, hp_max_delivery_temp_c=85.0))
    assert [v.detail for v in _found(violations, vp.HP_TEMPERATURE_CONFIG)] == ["max_preheat_temp_c"]


def test_infeasible_plan_with_message_and_no_slots_is_valid():
    plan = DispatchPlan(strategy="dispatch", status="infeasible", message="Contract demand: own load above 10 kVA in 96 slots",
                        slots=(), totals=None)
    assert vp.validate_plan(plan, HAND_INPUTS) == []


def test_infeasible_plan_without_message_or_with_slots_is_caught():
    silent = DispatchPlan(strategy="dispatch", status="infeasible", message="", slots=(), totals=None)
    assert _found(vp.validate_plan(silent, HAND_INPUTS), vp.STATUS_SHAPE)
    with_slots = dataclasses.replace(HAND_PLAN, status="infeasible", message="no")
    assert _found(vp.validate_plan(with_slots, HAND_INPUTS), vp.STATUS_SHAPE)


def test_optimal_plan_without_slots_is_caught():
    assert _found(vp.validate_plan(DispatchPlan("dispatch", "optimal", "", (), None), HAND_INPUTS), vp.STATUS_SHAPE)


def test_tolerance_band_accepts_noise_and_rejects_real_errors():
    tight = _with_slot(HAND_PLAN, 2, boiler_eligible_kw_th=50.0 + 1e-6)
    assert not _found(vp.validate_plan(tight, HAND_INPUTS), vp.HEAT_BALANCE_ELIGIBLE)
    real = _with_slot(HAND_PLAN, 2, boiler_eligible_kw_th=50.0 + 0.05)
    assert _found(vp.validate_plan(real, HAND_INPUTS), vp.HEAT_BALANCE_ELIGIBLE, slot=2)


# ---------------------------------------------------------------- optional inputs: base kVA (SPEC section 8) and recovered heat (D18)
HAND_BASE_KVA = (50.0, 50.0, 60.0, 60.0)          # plant_kva - hp_kw_e / pf: 87.5 - 30 / 0.8 = 50 and 60 - 0 = 60
HAND_RECOVERED_KW_TH = (10.0,) * 4
HAND_FULL_INPUTS = dataclasses.replace(HAND_INPUTS, base_kva=HAND_BASE_KVA, recovered_kw_th=HAND_RECOVERED_KW_TH)


def test_valid_hand_plan_passes_with_base_kva_and_recovered_supplied():
    assert vp.validate_plan(HAND_PLAN, HAND_FULL_INPUTS) == []


def test_plant_kva_that_forgets_the_power_factor_is_caught_even_when_under_contract():
    """plant_kva = base + hp_kw_e / pf. A plan reporting base + hp_kw_e (50 + 30 = 80) is under the 100 kVA contract, so only the
    decomposition can see it."""
    broken = _with_slot(_with_slot(HAND_PLAN, 0, plant_kva=80.0), 1, plant_kva=80.0)
    violations = vp.validate_plan(broken, HAND_FULL_INPUTS)
    assert not _found(violations, vp.PLANT_KVA_CONTRACT)
    hits = _found(violations, vp.PLANT_KVA_DECOMPOSED, slot=0)
    assert len(hits) == 1 and hits[0].expected == pytest.approx(87.5) and hits[0].actual == pytest.approx(80.0)


def test_heat_pump_above_the_kva_limit_is_caught():
    """SPEC section 8: q <= (contract - base) x pf x COP. Contract 80 with base 50 gives (80 - 50) x 0.8 x 4 = 96 kW_th < 120."""
    violations = vp.validate_plan(HAND_PLAN, dataclasses.replace(HAND_FULL_INPUTS, contract_kva=80.0))
    hits = _found(violations, vp.HP_KVA_LIMIT)
    assert sorted(v.slot for v in hits) == [0, 1]
    assert hits[0].expected == pytest.approx(96.0) and hits[0].actual == pytest.approx(120.0)


def test_recovered_heat_that_differs_from_the_input_is_caught():
    broken = _with_slot(HAND_PLAN, 3, recovered_kw_th=20.0)
    assert _found(vp.validate_plan(broken, HAND_FULL_INPUTS), vp.RECOVERED_MATCHES_INPUT, slot=3)


# Baseline (b), run on demand, no tank (SPEC section 8): q = min(eligible - recovered, limit_t); limit_t = min(120, (100 - base) x 0.8 x 4)
# = 120 in every slot, eligible - recovered = 90, so q = 90 kW_th. Hand totals over 6 h slots: boiler (15 + 5 + 5 + 15) x 6 = 240 kWh_th,
# fuel 240 / 0.6 / 277.78 = 1.43999 GJ, fuel cost 1.43999 x 477.6918 = 687.871 Rs, electricity 22.5 x 4 x 6 = 540 kWh costing
# 6 x 22.5 x (5 + 5 + 10 + 10) = 4050 Rs, heat pump heat 90 x 4 x 6 = 2160 kWh_th, co2 = 1.43999 x 0.0906 + 0.54 x 0.675 = 0.49496 t.
_ROD_BOILER_ONLY = (10.0, 0.0, 0.0, 10.0)
_ROD_SLOTS = tuple(
    _slot(t, price, 100.0, only, 5.0, 10.0, 22.5, 90.0, 90.0, 0.0, 0.0, 0.0, 0.0, only, 5.0 + only, (5.0 + only) / 0.8, base + 28.125)
    for t, (price, only, base) in enumerate(zip((5.0, 5.0, 10.0, 10.0), _ROD_BOILER_ONLY, HAND_BASE_KVA)))
_ROD_TOTALS = DispatchTotals(
    cost_rs=4737.870679322, fuel_cost_rs=687.870679322, electricity_cost_rs=4050.0, fuel_gj=1.43998848009, hp_elec_kwh=540.0,
    hp_heat_kwh_th=2160.0, boiler_heat_kwh_th=240.0, recovered_kwh_th=240.0, tank_loss_kwh_th=0.0, co2_t=0.494962956296,
    peak_kva=88.125, peak_boiler_output_kw_th=18.75, md_kva=88.125, billed_kva=88.125)
RUN_ON_DEMAND_PLAN = DispatchPlan(strategy="run_on_demand", status="optimal", message="", slots=_ROD_SLOTS, totals=_ROD_TOTALS)


def test_valid_run_on_demand_baseline_has_no_violations():
    assert vp.validate_plan(RUN_ON_DEMAND_PLAN, HAND_FULL_INPUTS) == []


def test_run_on_demand_that_runs_less_than_the_limits_allow_is_caught():
    """A tighter heat pump (60 kW_th) would give q = 60, not the 90 this plan runs: the baseline rule fires in every slot."""
    violations = vp.validate_plan(RUN_ON_DEMAND_PLAN, dataclasses.replace(HAND_FULL_INPUTS, hp_kw_th_max=60.0))
    assert sorted(v.slot for v in _found(violations, vp.RUN_ON_DEMAND_RULE)) == [0, 1, 2, 3]


# ---------------------------------------------------------------- step split and energy conservation (SPEC section 5, D26)
def _step(fill, target, heating, hold, eligible, boiler_only):
    return vp.StepSplit(fill_temp_c=fill, target_temp_c=target, heating_kwh_th=heating, hold_loss_kwh_th=hold,
                        eligible_kwh_th=eligible, boiler_only_kwh_th=boiler_only, detail=f"{fill}->{target}")


def test_step_split_at_the_preheat_limit_by_hand():
    """Limit 80: 30 -> 130 degC, heating 454, hold 7.5. Share (80 - 30) / (130 - 30) = 0.5, so eligible 227, boiler-only 227 + 7.5 (hold above limit)."""
    tol = vp.Tolerance()
    assert vp.check_step_preheat_split([_step(30, 130, 454.0, 7.5, 227.0, 234.5)], 80.0, tol) == []
    assert vp.check_step_preheat_split([_step(30, 60, 100.0, 2.0, 102.0, 0.0)], 80.0, tol) == []     # whole step below the limit, hold eligible
    assert vp.check_step_preheat_split([_step(30, 30, 0.0, 3.0, 3.0, 0.0)], 80.0, tol) == []         # a hold with no heating, no division by zero


def test_step_split_using_90_instead_of_the_preheat_limit_is_caught():
    wrong = _step(30, 130, 454.0, 7.5, 272.4, 189.1)          # split at 90 degC: share 0.6
    hits = vp.check_step_preheat_split([wrong], 80.0, vp.Tolerance())
    assert {v.constraint for v in hits} == {vp.STEP_SPLIT_ELIGIBLE, vp.STEP_SPLIT_BOILER_ONLY}


def test_energy_conserved_by_hand():
    """Eligible: 4 slots x 100 kW_th x 6 h = 2400 kWh_th; boiler-only: (10 + 0 + 0 + 10) x 6 = 120 kWh_th."""
    tol = vp.Tolerance()
    assert vp.check_energy_conserved(HAND_SLOTS, 2400.0, 120.0, 6.0, tol) == []
    hits = vp.check_energy_conserved(HAND_SLOTS, 2400.0, 150.0, 6.0, tol)
    assert [v.constraint for v in hits] == [vp.ENERGY_CONSERVED + "_boiler_only"]


# ================================================================ properties: a generated consistent plan is valid; one break is found
def _build_consistent_plan(draw) -> tuple[DispatchPlan, vp.PlanInputs]:
    """A random plan that obeys SPEC sections 4 and 8 by construction (see the module docstring for the tank closing step)."""
    n = draw(st.integers(2, 8))
    slot_h = draw(st.sampled_from([0.25, 0.5, 1.0, 2.0]))
    cop = draw(st.floats(2.0, 6.0))
    pf = draw(st.floats(0.7, 1.0))
    dist_eff = draw(st.floats(0.6, 1.0))
    boiler_eff = dist_eff * draw(st.floats(0.5, 0.95))
    loss_day = draw(st.floats(0.0, 0.3))
    loss = vp.tank_loss_per_slot(loss_day, slot_h)
    nonneg = lambda hi: st.floats(0.0, hi)            # noqa: E731
    soc = [draw(nonneg(800.0))]
    to_tank, from_tank = [], []
    for t in range(n - 1):
        c = draw(nonneg(150.0))
        u = draw(st.floats(0.0, 1.0))
        available_kw_th = (soc[t] * (1.0 - loss) + c * slot_h) / slot_h
        d = u * available_kw_th
        to_tank.append(c)
        from_tank.append(d)
        soc.append(soc[t] * (1.0 - loss) + (c - d) * slot_h)
    closing_kwh_th = soc[n - 1] * (1.0 - loss) - soc[0]          # what the last slot must remove (or add) to return to soc[0]
    to_tank.append(max(0.0, -closing_kwh_th / slot_h))
    from_tank.append(max(0.0, closing_kwh_th / slot_h))
    price = [draw(nonneg(15.0)) for _ in range(n)]
    slots, eligible, only_series, nonrec_series = [], [], [], []
    for t in range(n):
        rec, proc, b_elig = draw(nonneg(400.0)), draw(nonneg(400.0)), draw(nonneg(400.0))
        only, nonrec, base_kva = draw(nonneg(300.0)), draw(nonneg(100.0)), draw(nonneg(200.0))
        elig = rec + proc + from_tank[t] + b_elig
        hp_th = proc + to_tank[t]
        hp_e = hp_th / cop
        boiler = b_elig + only + nonrec
        slots.append(DispatchSlot(
            slot=t, price_rs_per_kwh=price[t], demand_eligible_kw_th=elig, demand_boiler_only_kw_th=only, demand_non_recipe_kw_th=nonrec,
            recovered_kw_th=rec, hp_kw_e=hp_e, hp_kw_th=hp_th, hp_to_process_kw_th=proc, hp_to_tank_kw_th=to_tank[t],
            tank_to_process_kw_th=from_tank[t], tank_soc_kwh_th=soc[t], boiler_eligible_kw_th=b_elig, boiler_only_kw_th=only,
            boiler_kw_th=boiler, boiler_output_kw_th=boiler / dist_eff, plant_kva=base_kva + hp_e / pf))
        eligible.append(elig)
        only_series.append(only)
        nonrec_series.append(nonrec)
    inputs = vp.PlanInputs(
        slot_h=slot_h, eligible_kw_th=tuple(eligible), boiler_only_kw_th=tuple(only_series), non_recipe_kw_th=tuple(nonrec_series),
        price_rs_per_kwh=tuple(price), cop=cop, hp_kw_th_max=max(s.hp_kw_th for s in slots) + 1.0, tank_capacity_kwh_th=max(soc) + 1.0,
        tank_loss_per_day=loss_day, contract_kva=max(s.plant_kva for s in slots) + 1.0, pf=pf, boiler_eff=boiler_eff,
        distribution_eff=dist_eff, coal_rs_per_kg=draw(st.floats(5.0, 15.0)), coal_gcv_kcal_per_kg=draw(st.floats(3000.0, 6000.0)),
        fuel_ef_t_per_gj=0.09, grid_ef_t_per_mwh=0.7, max_preheat_temp_c=80.0, hp_max_delivery_temp_c=90.0)
    return _with_totals(slots, inputs), inputs


def _with_totals(slots, inputs: vp.PlanInputs) -> DispatchPlan:
    """Totals typed from the SPEC definitions (sums over slots), for generated plans."""
    h = inputs.slot_h
    boiler_heat = sum(s.boiler_kw_th for s in slots) * h
    fuel_gj = boiler_heat / inputs.boiler_eff / 277.78
    elec = sum(s.hp_kw_e for s in slots) * h
    fuel_cost = fuel_gj * inputs.coal_rs_per_kg / (inputs.coal_gcv_kcal_per_kg * 4.1868 / 1000.0) * 1000.0
    elec_cost = sum(s.price_rs_per_kwh * s.hp_kw_e for s in slots) * h
    loss = 1.0 - (1.0 - inputs.tank_loss_per_day) ** (h / 24.0)
    totals = DispatchTotals(
        cost_rs=fuel_cost + elec_cost, fuel_cost_rs=fuel_cost, electricity_cost_rs=elec_cost, fuel_gj=fuel_gj, hp_elec_kwh=elec,
        hp_heat_kwh_th=sum(s.hp_kw_th for s in slots) * h, boiler_heat_kwh_th=boiler_heat,
        recovered_kwh_th=sum(s.recovered_kw_th for s in slots) * h, tank_loss_kwh_th=sum(s.tank_soc_kwh_th for s in slots) * loss,
        co2_t=fuel_gj * inputs.fuel_ef_t_per_gj + elec / 1000.0 * inputs.grid_ef_t_per_mwh,
        peak_kva=max(s.plant_kva for s in slots), peak_boiler_output_kw_th=max(s.boiler_output_kw_th for s in slots),
        md_kva=max(s.plant_kva for s in slots), billed_kva=max(s.plant_kva for s in slots))
    return DispatchPlan(strategy="dispatch", status="optimal", message="", slots=tuple(slots), totals=totals)


consistent_plans = st.composite(_build_consistent_plan)
PROPERTY_SETTINGS = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])


@PROPERTY_SETTINGS
@given(consistent_plans())
def test_property_a_plan_built_to_the_spec_has_no_violations(built):
    plan, inputs = built
    assert vp.validate_plan(plan, inputs) == []


@PROPERTY_SETTINGS
@given(consistent_plans(), st.data())
def test_property_extra_boiler_heat_in_one_slot_breaks_that_slots_balance(built, data):
    plan, inputs = built
    t = data.draw(st.integers(0, len(plan.slots) - 1))
    extra_kw_th = data.draw(st.floats(0.05, 50.0))
    broken = _with_slot(plan, t, boiler_eligible_kw_th=plan.slots[t].boiler_eligible_kw_th + extra_kw_th)
    hits = _found(vp.validate_plan(broken, inputs), vp.HEAT_BALANCE_ELIGIBLE, slot=t)
    assert len(hits) == 1
    assert hits[0].actual - hits[0].expected == pytest.approx(extra_kw_th, abs=1e-6)


@PROPERTY_SETTINGS
@given(consistent_plans(), st.floats(0.01, 5.0))
def test_property_lowering_the_contract_flags_exactly_the_slots_above_it(built, cut_kva):
    plan, inputs = built
    contract = max(s.plant_kva for s in plan.slots) - cut_kva
    violations = vp.validate_plan(plan, dataclasses.replace(inputs, contract_kva=contract))
    over = {s.slot for s in plan.slots if s.plant_kva > contract + vp.Tolerance().band(s.plant_kva, contract)}
    assert {v.slot for v in violations} == over
    assert vp.constraint_names(violations) <= {vp.PLANT_KVA_CONTRACT}


@PROPERTY_SETTINGS
@given(consistent_plans(), st.floats(0.01, 5.0))
def test_property_lowering_hp_capacity_flags_exactly_the_slots_above_it(built, cut_kw_th):
    plan, inputs = built
    limit = max(s.hp_kw_th for s in plan.slots) - cut_kw_th
    violations = vp.validate_plan(plan, dataclasses.replace(inputs, hp_kw_th_max=limit))
    over = {s.slot for s in plan.slots if s.hp_kw_th > limit + vp.Tolerance().band(s.hp_kw_th, limit)}
    assert {v.slot for v in violations} == over
    assert vp.constraint_names(violations) <= {vp.HP_CAPACITY}


@PROPERTY_SETTINGS
@given(consistent_plans(), st.floats(0.0, 3.0))
def test_property_repricing_moves_rupees_only(built, price_scale):
    """Metamorphic (invariant 2): the same heat flows under any tariff are still a valid plan once the rupees are recomputed;
    only electricity_cost_rs and cost_rs move, never the kWh or the fuel."""
    plan, inputs = built
    new_price = tuple(p * price_scale for p in inputs.price_rs_per_kwh)
    slots = [dataclasses.replace(s, price_rs_per_kwh=p) for s, p in zip(plan.slots, new_price)]
    new_inputs = dataclasses.replace(inputs, price_rs_per_kwh=new_price)
    repriced = _with_totals(slots, new_inputs)
    assert vp.validate_plan(repriced, new_inputs) == []
    assert repriced.totals.fuel_gj == plan.totals.fuel_gj
    assert repriced.totals.hp_elec_kwh == plan.totals.hp_elec_kwh
    # and a stale rupee total under the new prices is caught
    stale = dataclasses.replace(repriced, totals=dataclasses.replace(repriced.totals, electricity_cost_rs=plan.totals.electricity_cost_rs))
    if abs(plan.totals.electricity_cost_rs - repriced.totals.electricity_cost_rs) > 0.1:
        assert vp.TOTAL_PREFIX + "electricity_cost_rs" in vp.constraint_names(vp.validate_plan(stale, new_inputs))


@PROPERTY_SETTINGS
@given(consistent_plans())
def test_property_a_tank_half_the_size_of_the_peak_state_is_flagged(built):
    plan, inputs = built
    peak = max(s.tank_soc_kwh_th for s in plan.slots)
    if peak < 1.0:
        return
    violations = vp.validate_plan(plan, dataclasses.replace(inputs, tank_capacity_kwh_th=peak / 2.0))
    assert vp.TANK_SOC_RANGE in vp.constraint_names(violations)


# ================================================================ every committed scenario
def _utf8_json(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _values(column: dict) -> tuple[float, ...]:
    return tuple(float(x) for x in column["values"])


def _plan_from_json(block: dict) -> DispatchPlan:
    """Rebuild a DispatchPlan from the API shape of a scenario file (columns per slot field, totals per day)."""
    if block["slots"] is None:
        return DispatchPlan(strategy=block["strategy"], status=block["status"], message=block["message"], slots=(), totals=None)
    columns = {name: _values(column) for name, column in block["slots"].items()}
    n = len(columns["hp_kw_e"])
    slot_fields = [f.name for f in dataclasses.fields(DispatchSlot) if f.name != "slot"]
    slots = tuple(DispatchSlot(slot=t, **{name: columns[name][t] for name in slot_fields}) for t in range(n))
    t = {name: float(v["value"]) for name, v in block["totals"].items()}
    totals = DispatchTotals(
        cost_rs=t["cost_rs_per_day"], fuel_cost_rs=t["fuel_cost_rs_per_day"], electricity_cost_rs=t["electricity_cost_rs_per_day"],
        fuel_gj=t["fuel_gj_per_day"], hp_elec_kwh=t["hp_elec_kwh_per_day"], hp_heat_kwh_th=t["hp_heat_gj_per_day"] * vp.KWH_PER_GJ,
        boiler_heat_kwh_th=t["boiler_heat_gj_per_day"] * vp.KWH_PER_GJ, recovered_kwh_th=t["recovered_gj_per_day"] * vp.KWH_PER_GJ,
        tank_loss_kwh_th=t["tank_loss_kwh_th_per_day"], co2_t=t["co2_t_per_day"], peak_kva=t["peak_kva"],
        peak_boiler_output_kw_th=t["peak_boiler_output_kw_th"], md_kva=t["md_kva"], billed_kva=t["billed_kva"],
        demand_charge_rs=t["demand_charge_rs_per_day"])
    return DispatchPlan(strategy=block["strategy"], status=block["status"], message=block["message"], slots=slots, totals=totals)


def _config_for(scenario: dict):
    """Plant, tariff and the scenario's contract override, straight from config/ (not from the scenario file's echo)."""
    plant = config.load_plant("plant_reference")
    tariff = config.load_tariff(plant.tariff_id)
    overrides = config.load_scenario_config()["scenarios"][scenario["scenario"]["id"]].get("overrides", {})
    contract_kva = float(overrides["contract_kva"]["value"]) if "contract_kva" in overrides else plant.contract_kva
    return plant, tariff, contract_kva


def _inputs_from_scenario(scenario: dict, base_kva: tuple[float, ...] = ()) -> vp.PlanInputs:
    """Validator inputs from config/ (plant, tariff, scenario overrides) plus the compiled demand series from the scenario file.
    Price per slot = (energy_rs_per_kvah x multiplier(window, season) + wheeling_rs_per_kvah) / pf  (SPEC section 1, D47); tank capacity = m3 x 1.163 x dT (section 4);
    non-recipe heat = non_recipe_heat_gj_per_day x 277.78 / slots_per_day as a per-slot power (D30). Recovered heat has no independent
    source in a scenario file, so it is not supplied here (the plan's own value is used in the balance)."""
    plant, tariff, contract_kva = _config_for(scenario)
    demand = scenario["demand"]
    slot_minutes = float(demand["slot_minutes"])
    slot_h = slot_minutes / 60.0
    eligible = _values(demand["eligible_kw_th"])
    n = len(eligible)
    multipliers = tariff.multipliers[scenario["tariff"]["season"]]
    price = []
    for t in range(n):
        minute = t * slot_minutes
        window = next(w for w in tariff.windows if w.start_min <= minute < w.end_min)
        price.append((tariff.energy_rs_per_kvah * multipliers[window.name] + tariff.wheeling_rs_per_kvah) / plant.pf)
    return vp.PlanInputs(
        slot_h=slot_h, eligible_kw_th=eligible, boiler_only_kw_th=_values(demand["boiler_only_kw_th"]),
        non_recipe_kw_th=(plant.non_recipe_heat_gj_per_day * vp.KWH_PER_GJ / n / slot_h,) * n, price_rs_per_kwh=tuple(price),
        cop=plant.hp_cop, hp_kw_th_max=plant.hp_kw_th_max, tank_capacity_kwh_th=plant.tank_m3 * SPEC_KWH_TH_PER_M3_K * plant.tank_delta_t_k,
        tank_loss_per_day=plant.tank_loss_per_day, contract_kva=contract_kva, pf=plant.pf,
        boiler_eff=plant.boiler_eff_after_fixes * plant.distribution_eff_after_fixes, distribution_eff=plant.distribution_eff_after_fixes,
        coal_rs_per_kg=plant.coal_rs_per_kg, coal_gcv_kcal_per_kg=plant.coal_gcv_kcal_per_kg, fuel_ef_t_per_gj=plant.fuel_ef_t_per_gj,
        grid_ef_t_per_mwh=plant.grid_ef_t_per_mwh, max_preheat_temp_c=plant.max_preheat_temp_c,
        hp_max_delivery_temp_c=plant.hp_max_delivery_temp_c, base_kva=base_kva,
        demand_rs_per_kva_day=tariff.demand_rs_per_kva_month / tariff.billing_days_per_month,
        billing_floor_kva=tariff.billing_floor_frac * contract_kva,
        md_slots=tuple(tariff.md_start_min <= t * slot_minutes < tariff.md_end_min for t in range(n)))


def _base_kva_of(scenario: dict) -> tuple[float, ...]:
    """The plant's own load per slot: the no-heat-pump baseline's plant_kva, where the heat pump draws nothing (SPEC section 8
    'existing_kva + p / PF' with p = 0). The no-heat-pump baseline itself is the source, so it is checked without base_kva."""
    return _values(scenario["dispatch"]["baselines"]["no_heat_pump"]["slots"]["plant_kva"])


SCENARIO_FILES = sorted(glob.glob(str(SCENARIO_DIR / "*.json")))
STRATEGIES = ("plan", "no_heat_pump", "run_on_demand")

# Decision of 24 Nov: a baseline that breaks the contract demand is a bug. In contract_too_small the plant's own load (about 52.6 kVA)
# is above the 10 kVA contract in all 96 slots, so the plan and both baselines come back infeasible, with no slots.
EXPECTED_INFEASIBLE = {("contract_too_small", strategy) for strategy in STRATEGIES}


def _scenario_params():
    return [pytest.param(path, strategy, id=f"{Path(path).stem}-{strategy}") for path in SCENARIO_FILES for strategy in STRATEGIES]


def _load(path: str, strategy: str):
    scenario = _utf8_json(path)
    if "dispatch" not in scenario:
        pytest.skip(f"{Path(path).name} has no dispatch plan (it is not a dispatch scenario)")
    block = scenario["dispatch"]["plan"] if strategy == "plan" else scenario["dispatch"]["baselines"][strategy]
    return scenario, block


def test_scenario_files_exist():
    assert len(SCENARIO_FILES) >= 4, f"expected the committed scenarios in {SCENARIO_DIR}"


@pytest.mark.parametrize("path,strategy", _scenario_params())
def test_scenario_plan_has_zero_violations(path, strategy):
    scenario, block = _load(path, strategy)
    plan = _plan_from_json(block)
    if (Path(path).stem, strategy) in EXPECTED_INFEASIBLE:
        # No plan, so no violations; but the scenario must really say so, not pass by having nothing to check.
        assert block["status"] == "infeasible" and block["slots"] is None and block["totals"] is None
        assert "Contract demand" in block["message"]
        assert plan.slots == () and vp.validate_plan(plan, _inputs_from_scenario(scenario)) == []
        return
    assert block["status"] != "infeasible" and block["slots"] is not None
    base_kva = () if strategy == "no_heat_pump" else _base_kva_of(scenario)
    violations = vp.validate_plan(plan, _inputs_from_scenario(scenario, base_kva))
    assert violations == [], "\n".join(f"slot {v.slot} {v.constraint}: expected {v.expected}, actual {v.actual}, tol {v.tolerance} {v.detail}"
                                       for v in violations[:10])


@pytest.mark.parametrize("path", SCENARIO_FILES, ids=lambda p: Path(p).stem)
def test_infeasible_scenario_plans_say_why_and_carry_no_slots(path):
    scenario = _utf8_json(path)
    if "dispatch" not in scenario:
        pytest.skip("no dispatch plan in this file")
    blocks = [scenario["dispatch"]["plan"], *scenario["dispatch"]["baselines"].values()]
    for block in blocks:
        if block["status"] == "infeasible":
            assert block["slots"] is None and block["totals"] is None
            assert block["message"].strip()
        else:
            assert block["slots"] is not None and block["totals"] is not None


def test_contract_too_small_no_heat_pump_baseline_is_infeasible_and_carries_no_slots():
    """The scenario file says the plant's own load breaks the contract: status infeasible, no slots, no totals, a message."""
    scenario, block = _load(str(SCENARIO_DIR / "contract_too_small.json"), "no_heat_pump")
    assert block["status"] == "infeasible" and block["slots"] is None and block["totals"] is None
    assert "Contract demand" in block["message"]
    assert vp.validate_plan(_plan_from_json(block), _inputs_from_scenario(scenario)) == []     # no plan, no violations


def _plant_over_contract_plan() -> tuple[DispatchPlan, vp.PlanInputs]:
    """A no-heat-pump plan on the 4-slot hand day whose own load (52.6 kVA in every slot) is above a 10 kVA contract. Built by hand,
    so it does not depend on any scenario file. Boiler serves all heat; slot_h = 6 h, boiler x distribution = 0.6, distribution 0.8.
    boiler_kw_th = (eligible - recovered) + boiler_only + non_recipe: 105, 95, 95, 105 ; output = that / 0.8."""
    only = (10.0, 0.0, 0.0, 10.0)
    slots = []
    for t, o in enumerate(only):
        boiler = (100.0 - 10.0) + o + 5.0
        slots.append(_slot(t, (5.0, 5.0, 10.0, 10.0)[t], 100.0, o, 5.0, 10.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 90.0, o, boiler, boiler / 0.8, 52.6))
    boiler_kwh_th = sum(s.boiler_kw_th for s in slots) * 6.0                        # 2400
    fuel_gj = boiler_kwh_th / 0.6 / 277.78                                          # SPEC section 2: GJ = 277.78 kWh
    coal_rs_per_gj = 10.0 / (5000.0 * 4.1868 / 1000.0) * 1000.0                    # 477.6918 rs per GJ of fuel
    totals = DispatchTotals(
        cost_rs=fuel_gj * coal_rs_per_gj, fuel_cost_rs=fuel_gj * coal_rs_per_gj, electricity_cost_rs=0.0, fuel_gj=fuel_gj, hp_elec_kwh=0.0,
        hp_heat_kwh_th=0.0, boiler_heat_kwh_th=boiler_kwh_th, recovered_kwh_th=240.0, tank_loss_kwh_th=0.0, co2_t=fuel_gj * 0.0906,
        peak_kva=52.6, peak_boiler_output_kw_th=105.0 / 0.8, md_kva=52.6, billed_kva=52.6)
    plan = DispatchPlan(strategy="no_heat_pump", status="optimal", message="", slots=tuple(slots), totals=totals)
    return plan, dataclasses.replace(HAND_INPUTS, contract_kva=10.0)


def test_a_plan_with_the_plant_over_the_contract_trips_the_contract_rule_only():
    """What the validator would say about a no-heat-pump plan that someone labelled optimal while the plant's own load is over the
    contract: exactly the contract rule, in every slot, and nothing else. With the contract at 52.6 it is valid."""
    plan, inputs = _plant_over_contract_plan()
    assert vp.validate_plan(plan, dataclasses.replace(inputs, contract_kva=52.6)) == []
    violations = vp.validate_plan(plan, inputs)
    assert vp.constraint_names(violations) == {vp.PLANT_KVA_CONTRACT}
    assert sorted(v.slot for v in violations) == [0, 1, 2, 3]
    assert all(v.expected == 10.0 and v.actual == pytest.approx(52.6) for v in violations)


@pytest.mark.parametrize("path", SCENARIO_FILES, ids=lambda p: Path(p).stem)
def test_scenario_tank_capacity_equals_spec_section_4(path):
    """capacity_kwh_th = volume_m3 x 1.163 x dT_usable_K, typed from SPEC section 4, against the capacity the plan was given."""
    scenario = _utf8_json(path)
    if "dispatch" not in scenario:
        pytest.skip("no dispatch plan in this file")
    p = {item["field"]: item["value"]["value"] for item in scenario["plant"]["inputs"]}
    expected = p["tank_m3"] * SPEC_KWH_TH_PER_M3_K * p["tank_delta_t_k"]
    assert scenario["dispatch"]["tank_capacity_kwh_th"]["value"] == pytest.approx(expected, rel=1e-9)


@pytest.mark.parametrize("path", SCENARIO_FILES, ids=lambda p: Path(p).stem)
def test_scenario_compiled_steps_split_at_the_preheat_limit(path):
    scenario = _utf8_json(path)
    if "batches" not in scenario or "dispatch" not in scenario:
        pytest.skip("no compiled batches in this file")
    limit = next(i["value"]["value"] for i in scenario["plant"]["inputs"] if i["field"] == "max_preheat_temp_c")
    steps = [
        vp.StepSplit(fill_temp_c=s["fill_temp_c"]["value"], target_temp_c=s["target_temp_c"]["value"], heating_kwh_th=s["heating_kwh_th"]["value"],
                     hold_loss_kwh_th=s["hold_loss_kwh_th"]["value"], eligible_kwh_th=s["eligible_kwh_th"]["value"],
                     boiler_only_kwh_th=s["boiler_only_kwh_th"]["value"], detail=f"{b['id']}/{s['name']}")
        for b in scenario["batches"] for s in b["steps"]]
    assert len(steps) > 0
    assert vp.check_step_preheat_split(steps, float(limit), vp.Tolerance()) == []


@pytest.mark.parametrize("path", SCENARIO_FILES, ids=lambda p: Path(p).stem)
def test_scenario_plan_demand_energy_equals_the_batches_total(path):
    """Invariant 3 as energy: what the plan must deliver is what the compiled batches need (heat wraps past midnight, none is dropped)."""
    scenario = _utf8_json(path)
    if "batches" not in scenario or "dispatch" not in scenario:
        pytest.skip("no compiled batches in this file")
    block = scenario["dispatch"]["plan"]
    if block["slots"] is None:
        pytest.skip("infeasible plan has no slots; the demand block is checked in the other scenarios")
    plan = _plan_from_json(block)
    slot_h = float(scenario["demand"]["slot_minutes"]) / 60.0
    eligible = sum(b["eligible_kwh_th"]["value"] for b in scenario["batches"])
    only = sum(b["boiler_only_kwh_th"]["value"] for b in scenario["batches"])
    assert vp.check_energy_conserved(plan.slots, eligible, only, slot_h, vp.Tolerance()) == []


@pytest.mark.parametrize("path", SCENARIO_FILES, ids=lambda p: Path(p).stem)
def test_scenario_plant_echo_matches_config(path):
    """The inputs the scenario file echoes (plant.inputs) equal config/plant_reference.yaml, except the contract override of a what-if."""
    scenario = _utf8_json(path)
    if "dispatch" not in scenario:
        pytest.skip("no dispatch plan in this file")
    plant, _, contract_kva = _config_for(scenario)
    checked = 0
    for item in scenario["plant"]["inputs"]:
        field = item["field"]
        if not hasattr(plant, field) or not isinstance(getattr(plant, field), float):
            continue
        want = contract_kva if field == "contract_kva" else getattr(plant, field)
        assert item["value"]["value"] == pytest.approx(want, rel=1e-9), field
        checked += 1
    assert checked >= 20


@pytest.mark.parametrize("path", SCENARIO_FILES, ids=lambda p: Path(p).stem)
def test_scenario_tariff_windows_match_spec_section_1(path):
    """price_rs_per_kwh(window) = (energy x multiplier + wheeling) / pf, from config/tariffs; the (8.44 + 0.81) / 0.95 = 9.7368
    normal price is typed by hand (SPEC section 1, D47)."""
    scenario = _utf8_json(path)
    if "dispatch" not in scenario:
        pytest.skip("no dispatch plan in this file")
    plant, tariff, _ = _config_for(scenario)
    assert (tariff.energy_rs_per_kvah + tariff.wheeling_rs_per_kvah) / plant.pf == pytest.approx(9.7368, abs=1e-4)
    for window in scenario["tariff"]["windows"]:
        multiplier = tariff.multipliers[scenario["tariff"]["season"]][window["name"]]
        want = (tariff.energy_rs_per_kvah * multiplier + tariff.wheeling_rs_per_kvah) / plant.pf
        assert window["price_rs_per_kwh"]["value"] == pytest.approx(want, rel=1e-8)


def test_planner_grid_is_not_a_dispatch_scenario():
    """Explicit rather than silent: planner_grid.json holds the planner's price grid, no plan, so there is nothing for the validator."""
    path = SCENARIO_DIR / "planner_grid.json"
    if not path.exists():
        pytest.skip("planner_grid.json not present")
    assert "dispatch" not in _utf8_json(str(path))


# ------------------------------------------------------------------ review of D47: the demand totals are really checked
# HAND_PLAN draws 87.5, 87.5, 60, 60 kVA. Counting slots 2 and 3 only: maximum demand 60; with a 50 kVA floor the billed demand is
# 60, and at 2 rs per kVA a day the charge is 120 rs on top of the 4767.13 of coal and electricity.
_DEMAND_INPUTS = dataclasses.replace(HAND_INPUTS, demand_rs_per_kva_day=2.0, billing_floor_kva=50.0,
                                     md_slots=(False, False, True, True))
_DEMAND_TOTALS = dataclasses.replace(HAND_TOTALS, md_kva=60.0, billed_kva=60.0, demand_charge_rs=120.0,
                                     cost_rs=HAND_TOTALS.cost_rs + 120.0)


def test_a_plan_billed_by_hand_is_valid_and_the_counted_slots_matter():
    plan = dataclasses.replace(HAND_PLAN, totals=_DEMAND_TOTALS)
    assert vp.validate_plan(plan, _DEMAND_INPUTS) == []
    every_slot = dataclasses.replace(_DEMAND_INPUTS, md_slots=())          # then the maximum is 87.5, not 60
    assert vp.TOTAL_PREFIX + "md_kva" in vp.constraint_names(vp.validate_plan(plan, every_slot))


@pytest.mark.parametrize("field", ["md_kva", "billed_kva", "demand_charge_rs"])
def test_a_wrong_demand_total_is_caught(field):
    totals = dataclasses.replace(_DEMAND_TOTALS, **{field: getattr(_DEMAND_TOTALS, field) * 1.01})
    violations = vp.validate_plan(dataclasses.replace(HAND_PLAN, totals=totals), _DEMAND_INPUTS)
    assert vp.constraint_names(violations) == {vp.TOTAL_PREFIX + field}
