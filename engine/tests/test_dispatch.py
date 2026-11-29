"""E5 dispatcher — SPEC §8, D19, D26, D28. Edge cases from docs/PLAN.md phase 2.

`inp` is the reference day. Edge cases change one field of it with dataclasses.replace,
or use `tiny()` — a 4-slot day small enough to solve by hand.
"""
import dataclasses
import re
import time

import pytest
from hypothesis import HealthCheck, assume, example, given, settings
from hypothesis import strategies as st

import validate_plan as vp
from ushma import dispatch, recipes, simulate, storage, tariff as tariff_mod
from ushma.types import DispatchInput, DispatchPlan, DispatchSlot, DispatchTotals, PlanDiff
from ushma.units import KWH_PER_GJ

STRATEGIES = (dispatch.solve, dispatch.baseline_no_heat_pump, dispatch.baseline_run_on_demand)


@pytest.fixture(scope="module")
def inp(plant, tariff, plan, ref_day):
    return dispatch.build_input(plant, tariff, ref_day, plan.recovered_gj_per_day)


@pytest.fixture(scope="module")
def solved(inp):
    return dispatch.solve(inp)


def tiny(**overrides) -> DispatchInput:
    """4 slots of 6 h. Electricity ₹1, ₹1, ₹1, ₹9 per kWh; COP 2; boiler ₹2 per kWh_th.
    So heat-pump heat costs ₹0.5 in slots 0–2 and ₹4.5 in slot 3, against ₹2 from the boiler."""
    base = dict(
        eligible_kwh_th=(600.0, 600.0, 600.0, 600.0), boiler_only_kwh_th=(0.0, 0.0, 0.0, 0.0),
        recovered_kwh_th=(0.0, 0.0, 0.0, 0.0), price_rs_per_kwh=(1.0, 1.0, 1.0, 9.0), base_kva=(10.0,) * 4,
        slot_h=6.0, cop=2.0, hp_kw_th_max=150.0, tank_capacity_kwh_th=1000.0, tank_loss_per_slot=0.0,
        contract_kva=1000.0, pf=1.0, boiler_rs_per_kwh_th=2.0, boiler_eff=0.5, distribution_eff=1.0,
        boiler_rated_kw_th=10_000.0, boiler_min_turndown_frac=0.0, fuel_ef_t_per_gj=0.1, grid_ef_t_per_mwh=1.0)
    return DispatchInput(**{**base, **overrides})


def assert_physical(inp, p):
    """Invariant 3 and the tank's bookkeeping, for any plan."""
    h, n = inp.slot_h, inp.n_slots
    keep = 1 - inp.tank_loss_per_slot
    for s in p.slots:
        # every slot's eligible demand is met exactly: nothing unmet, nothing moved in time
        assert s.hp_to_process_kw_th + s.tank_to_process_kw_th + s.boiler_eligible_kw_th == pytest.approx(
            s.demand_eligible_kw_th - s.recovered_kw_th, abs=1e-5)
        assert s.boiler_only_kw_th == pytest.approx(inp.boiler_only_kwh_th[s.slot] / h)
        assert s.hp_kw_th == pytest.approx(s.hp_to_process_kw_th + s.hp_to_tank_kw_th, abs=1e-6)
        assert min(s.hp_to_process_kw_th, s.hp_to_tank_kw_th, s.tank_to_process_kw_th, s.boiler_eligible_kw_th) >= -1e-6
        assert s.hp_kw_th <= inp.hp_kw_th_max + 1e-6
        assert s.plant_kva <= inp.contract_kva + 1e-6
        assert -1e-6 <= s.tank_soc_kwh_th <= inp.tank_capacity_kwh_th + 1e-6
        nxt = p.slots[(s.slot + 1) % n]
        assert nxt.tank_soc_kwh_th == pytest.approx(
            keep * s.tank_soc_kwh_th + (s.hp_to_tank_kw_th - s.tank_to_process_kw_th) * h, abs=1e-4)
    t = p.totals
    assert t.cost_rs == pytest.approx(t.fuel_cost_rs + t.electricity_cost_rs + t.demand_charge_rs)
    # heat made = heat used + tank loss. Storage never creates or saves energy (invariant 2).
    served = (sum(inp.eligible_kwh_th) - sum(inp.recovered_kwh_th) + sum(inp.boiler_only_kwh_th)
              + sum(inp.non_recipe_kwh_th))
    assert t.hp_heat_kwh_th + t.boiler_heat_kwh_th == pytest.approx(served + t.tank_loss_kwh_th, abs=1e-3)


# ------------------------------------------------------------------ the reference day
def test_reference_plan_is_physical(inp, solved):
    assert solved.status == "optimal" and len(solved.slots) == 96
    assert_physical(inp, solved)


def test_baselines_are_physical(inp):
    assert_physical(inp, dispatch.baseline_no_heat_pump(inp))
    assert_physical(inp, dispatch.baseline_run_on_demand(inp))


def test_beats_both_baselines_on_rupees(inp, solved):
    """With wheeling and the demand charge (D47), running whenever there is demand costs more than having no heat pump."""
    a, b = dispatch.baseline_no_heat_pump(inp), dispatch.baseline_run_on_demand(inp)
    assert solved.totals.cost_rs < a.totals.cost_rs < b.totals.cost_rs



def test_all_strategies_serve_the_same_heat(inp, solved):
    """Same demand in, same heat out. Only timing, source and rupees differ."""
    delivered = lambda p: sum(s.hp_to_process_kw_th + s.tank_to_process_kw_th + s.boiler_kw_th for s in p.slots)
    a, b = dispatch.baseline_no_heat_pump(inp), dispatch.baseline_run_on_demand(inp)
    assert delivered(solved) == pytest.approx(delivered(a), rel=1e-7) == pytest.approx(delivered(b), rel=1e-7)


def test_storage_costs_energy_it_never_saves_any(inp, solved):
    """The tank adds standing loss: the plan makes more heat than it delivers, never less (invariant 2)."""
    assert solved.totals.tank_loss_kwh_th > 0
    served = (sum(inp.eligible_kwh_th) - sum(inp.recovered_kwh_th) + sum(inp.boiler_only_kwh_th) + sum(inp.non_recipe_kwh_th))
    assert solved.totals.hp_heat_kwh_th + solved.totals.boiler_heat_kwh_th == pytest.approx(
        served + solved.totals.tank_loss_kwh_th, abs=1e-3)
    assert solved.totals.cost_rs < dispatch.baseline_run_on_demand(inp).totals.cost_rs



def test_plan_shape_on_reference_prices(inp, solved, tariff):
    """D47: at ₹9 coal the heat pump runs through solar hours at the size that fits under the billing floor, never in the
    evening peak, and no longer at night (the normal-hours price plus wheeling is above the coal price)."""
    window = lambda s: tariff_mod.window_at(tariff, s.slot * 15)
    solar = [s for s in solved.slots if window(s) == "solar"]
    others = [s for s in solved.slots if window(s) != "solar"]
    fits_kw_th = (inp.billing_floor_kva - inp.base_kva[0]) * inp.pf * inp.cop
    assert fits_kw_th < inp.hp_kw_th_max
    assert all(s.hp_kw_th == pytest.approx(fits_kw_th, rel=1e-5) for s in solar)
    assert all(s.hp_kw_th == pytest.approx(0, abs=1e-6) for s in others)
    assert sum(s.tank_to_process_kw_th for s in solved.slots if window(s) == "peak") > 0     # the tank still carries evening heat
    assert "Billed demand (188 kVA) limits the heat pump in 32 slots" in solved.binding



def test_the_plan_lowers_the_boiler_peak(inp, solved):
    """The demand charge caps the heat pump, so the boiler's peak falls, but far less than with an uncapped heat pump."""
    assert solved.totals.peak_boiler_output_kw_th < dispatch.baseline_no_heat_pump(inp).totals.peak_boiler_output_kw_th
    assert solved.totals.peak_boiler_output_kw_th < dispatch.solve(dataclasses.replace(
        inp, hp_kw_th_max=0.0)).totals.peak_boiler_output_kw_th



def test_no_slot_charges_and_discharges_at_once(solved):
    assert max(min(s.hp_to_tank_kw_th, s.tank_to_process_kw_th) for s in solved.slots) < 1e-4


def test_low_load_warning_is_reported_not_enforced(solved):
    assert any("Boiler below 30% load" in w for w in solved.warnings)
    assert solved.status == "optimal"


def test_solve_is_fast_and_repeatable(inp, solved):
    start = time.perf_counter()
    again = dispatch.solve(inp)
    assert time.perf_counter() - start < 2.0                            # demo step 4: re-plan in seconds
    assert again == solved


def test_totals_use_the_right_factors(inp, solved):
    t = solved.totals
    assert t.fuel_gj == pytest.approx(t.boiler_heat_kwh_th / inp.boiler_eff / KWH_PER_GJ)
    assert t.hp_elec_kwh == pytest.approx(t.hp_heat_kwh_th / inp.cop)
    assert t.co2_t == pytest.approx(t.fuel_gj * inp.fuel_ef_t_per_gj + t.hp_elec_kwh * inp.grid_ef_t_per_mwh / 1000)
    assert t.peak_kva == pytest.approx(max(s.plant_kva for s in solved.slots))


# ------------------------------------------------------------------ a day small enough to solve by hand
def test_tiny_day_by_hand():
    """Heat pump makes 900 kWh_th per slot at most; demand is 600. In slots 0–2 it serves demand directly
    and stores the surplus for slot 3, where its heat would cost ₹4.5 against the boiler's ₹2.
    Slot 3 needs 600 from the tank: charge 200 in each cheap slot. Cost = 2400 kWh_th × ₹0.5 = ₹1200."""
    p = dispatch.solve(tiny())
    assert p.totals.cost_rs == pytest.approx(1200, abs=0.1)
    assert p.totals.boiler_heat_kwh_th == pytest.approx(0, abs=1e-6)
    assert p.slots[3].hp_kw_th == pytest.approx(0, abs=1e-6)
    assert p.slots[3].tank_to_process_kw_th == pytest.approx(100)        # 600 kWh over 6 h
    assert dispatch.baseline_no_heat_pump(tiny()).totals.cost_rs == pytest.approx(4800)
    assert dispatch.baseline_run_on_demand(tiny()).totals.cost_rs == pytest.approx(900 + 2700)


def test_tiny_day_tank_too_small_falls_back_to_the_boiler_in_the_dear_slot():
    p = dispatch.solve(tiny(tank_capacity_kwh_th=250.0))
    assert p.slots[3].tank_to_process_kw_th == pytest.approx(250 / 6)
    assert p.slots[3].boiler_eligible_kw_th == pytest.approx(350 / 6)    # boiler at ₹2 beats heat pump at ₹4.5
    assert any("Tank full" in b for b in p.binding)


def test_tiny_day_tank_loss_is_paid_for():
    """10% loss per slot: the plan charges as late as it can and still buys more heat than it delivers."""
    p = dispatch.solve(tiny(tank_loss_per_slot=0.10))
    assert_physical(tiny(tank_loss_per_slot=0.10), p)
    assert p.totals.hp_heat_kwh_th > 2400
    assert p.totals.tank_loss_kwh_th == pytest.approx(p.totals.hp_heat_kwh_th - 2400, abs=1e-4)


# ------------------------------------------------------------------ edge cases, one field at a time
def test_flat_tariff_with_ample_heat_pump_has_no_time_shift_value(plant, flat_tariff, plan, ref_day):
    """The tariff creates the value of shifting. With one price all day and a heat pump big enough for
    every slot, the best plan is simply run-on-demand and the tank stays empty."""
    flat = dispatch.build_input(plant, flat_tariff, ref_day, plan.recovered_gj_per_day)
    ample = dataclasses.replace(flat, hp_kw_th_max=1e5, contract_kva=1e6)
    p, b = dispatch.solve(ample), dispatch.baseline_run_on_demand(ample)
    assert p.totals.cost_rs == pytest.approx(b.totals.cost_rs, rel=1e-6)
    assert sum(s.hp_to_tank_kw_th for s in p.slots) == pytest.approx(0, abs=1e-3)


def test_flat_tariff_with_small_heat_pump_still_gains_by_filling_the_tank_off_peak_demand(plant, flat_tariff, plan, ref_day):
    """With the real 645 kW_th unit, the tank lets a small heat pump cover demand spikes. That gain is
    capacity, not tariff, and is reported the same way: rupees and fuel, never kWh saved."""
    flat = dispatch.build_input(plant, flat_tariff, ref_day, plan.recovered_gj_per_day)
    p, b = dispatch.solve(flat), dispatch.baseline_run_on_demand(flat)
    assert p.totals.cost_rs < b.totals.cost_rs
    assert p.totals.fuel_gj < b.totals.fuel_gj and p.totals.hp_elec_kwh > b.totals.hp_elec_kwh


def test_no_tank_means_run_only_where_cheaper(inp):
    """Price against price, so the demand charge is switched off here; its own cases are below."""
    bare = dataclasses.replace(inp, tank_capacity_kwh_th=0.0, demand_rs_per_kva_day=0.0)
    p = dispatch.solve(bare)
    assert_physical(bare, p)
    assert all(s.hp_to_tank_kw_th == 0 and s.tank_to_process_kw_th == 0 and s.tank_soc_kwh_th == 0 for s in p.slots)
    for s in p.slots:
        need = s.demand_eligible_kw_th - s.recovered_kw_th
        cheaper = s.price_rs_per_kwh / inp.cop < inp.boiler_rs_per_kwh_th
        # CBC reports about seven significant digits, hence the tolerance
        assert s.hp_kw_th == pytest.approx(min(need, inp.hp_kw_th_max) if cheaper else 0.0, abs=1e-3)
    assert p.totals.cost_rs <= dispatch.baseline_run_on_demand(bare).totals.cost_rs



def test_no_heat_pump_capacity_equals_baseline_a(inp):
    none = dataclasses.replace(inp, hp_kw_th_max=0.0)
    p, a = dispatch.solve(none), dispatch.baseline_no_heat_pump(none)
    assert p.totals.cost_rs == pytest.approx(a.totals.cost_rs)
    assert p.totals.hp_elec_kwh == 0 and p.binding == ()


def _at_coal_price(plant, tariff, plan, ref_day, rs_per_kg):
    return dispatch.build_input(dataclasses.replace(plant, coal_rs_per_kg=rs_per_kg), tariff, ref_day,
                                plan.recovered_gj_per_day)


def test_cheap_coal_keeps_the_heat_pump_off(plant, tariff, plan, ref_day):
    """₹5/kg coal: boiler heat beats the heat pump in every window. 'Not yet', at dispatch level."""
    p = dispatch.solve(_at_coal_price(plant, tariff, plan, ref_day, 5.0))
    assert p.status == "optimal" and p.totals.hp_elec_kwh == pytest.approx(0, abs=1e-6)
    assert "does not run" in p.message
    assert p.totals.cost_rs == pytest.approx(
        dispatch.baseline_no_heat_pump(_at_coal_price(plant, tariff, plan, ref_day, 5.0)).totals.cost_rs)


def test_dear_coal_runs_the_heat_pump_even_in_the_evening(plant, tariff, plan, ref_day, solved):
    p = dispatch.solve(_at_coal_price(plant, tariff, plan, ref_day, 12.0))
    assert p.totals.hp_heat_kwh_th > solved.totals.hp_heat_kwh_th
    assert sum(s.hp_kw_th for s in p.slots[68:]) > 0                     # 17:00 onwards


def test_night_running_flips_with_the_coal_price(plant, tariff, plan, ref_day):
    """With wheeling, normal-hours heat costs 9.7368 / 3.5 = ₹2.782 per kWh_th, which coal matches near ₹9.43/kg (D47).
    Below that the heat pump keeps to solar hours."""
    night = lambda p: sum(s.hp_kw_th for s in p.slots[:36])
    low = dispatch.solve(_at_coal_price(plant, tariff, plan, ref_day, 9.0))
    high = dispatch.solve(_at_coal_price(plant, tariff, plan, ref_day, 10.0))
    assert night(low) == pytest.approx(0, abs=1e-4) and night(high) > 0
    assert sum(s.hp_kw_th for s in low.slots[36:68]) > 0                 # still runs 09–17



def test_at_the_flip_price_the_answer_is_stable(plant, tariff, plan, ref_day):
    flip = _at_coal_price(plant, tariff, plan, ref_day, 9.435)
    assert dispatch.solve(flip) == dispatch.solve(flip)



def test_contract_demand_below_the_plants_own_load_is_infeasible_in_plain_words(inp):
    tight = dataclasses.replace(inp, contract_kva=40.0)
    p = dispatch.solve(tight)
    assert p.status == "infeasible" and p.slots == () and p.totals is None
    assert "Contract demand" in p.message and "96 slots (00:00–24:00)" in p.message
    assert dispatch.baseline_run_on_demand(tight).status == "infeasible"
    # Decision of 24 Nov: a baseline that breaks the contract demand is a bug, so (a) is infeasible too, in the same words.
    a = dispatch.baseline_no_heat_pump(tight)
    assert a.status == "infeasible" and a.slots == () and a.totals is None
    assert "Contract demand" in a.message and "96 slots (00:00–24:00)" in a.message


def test_contract_demand_just_above_base_load_throttles_the_heat_pump(inp):
    snug = dataclasses.replace(inp, contract_kva=max(inp.base_kva) + 50.0)
    p = dispatch.solve(snug)
    assert_physical(snug, p)
    assert p.status == "optimal"
    assert max(s.hp_kw_e for s in p.slots) == pytest.approx(50.0 * inp.pf, rel=1e-6)
    assert any("Contract demand (103 kVA) limits the heat pump" in b for b in p.binding)
    assert not any("full capacity" in b for b in p.binding)


def test_demand_above_boiler_rating_is_a_warning_not_a_failure():
    """D28: compared as 15-minute boiler output (demand ÷ distribution efficiency) against the rating."""
    hot = tiny(boiler_only_kwh_th=(0.0, 6000.0, 0.0, 0.0), boiler_rated_kw_th=900.0, distribution_eff=0.9,
               boiler_min_turndown_frac=0.3)
    p = dispatch.solve(hot)
    assert p.status == "optimal"
    assert p.slots[1].boiler_output_kw_th == pytest.approx(1000 / 0.9)
    assert any(w.startswith("Demand above boiler rating in 1 slots (06:00–12:00)") for w in p.warnings)
    below = tiny(boiler_only_kwh_th=(0.0, 4800.0, 0.0, 0.0), boiler_rated_kw_th=900.0, distribution_eff=0.9)
    assert not any("above boiler rating" in w for w in dispatch.solve(below).warnings)   # 889 kW < 900


def test_zero_demand_day(inp):
    """No heat wanted: nothing runs and nothing burns. The plant still pays its demand charge (D47)."""
    idle = dataclasses.replace(inp, eligible_kwh_th=(0.0,) * 96, boiler_only_kwh_th=(0.0,) * 96,
                               recovered_kwh_th=(0.0,) * 96, non_recipe_kwh_th=(0.0,) * 96)
    for strategy in STRATEGIES:
        p = strategy(idle)
        assert p.status == "optimal" and p.totals.fuel_gj == 0 and p.totals.hp_elec_kwh == pytest.approx(0, abs=1e-6)
        assert p.totals.cost_rs == pytest.approx(p.totals.demand_charge_rs)
        assert p.totals.demand_charge_rs == pytest.approx(inp.demand_rs_per_kva_day * inp.billing_floor_kva)
        assert p.warnings == () and p.message == ""



def test_seasonal_prices_reach_the_dispatcher(plant, tariff, plan, ref_day, inp):
    season = tariff_mod.season_for_month(tariff, 11)
    winter = dispatch.build_input(plant, tariff, ref_day, plan.recovered_gj_per_day, season=season)
    assert season == "oct_mar"
    assert winter.price_rs_per_kwh[40] == pytest.approx((8.44 * 0.75 + 0.81) / 0.95)
    assert dispatch.solve(winter).totals.cost_rs < dispatch.solve(inp).totals.cost_rs


def test_solver_without_an_answer_falls_back_instead_of_crashing(inp, monkeypatch):
    monkeypatch.setattr(dispatch, "_solve_lp", lambda *_: None)
    p = dispatch.solve(inp, time_limit_s=0.001)
    assert p.status == "fallback" and "0.001 s" in p.message
    assert p.totals == dispatch.baseline_run_on_demand(inp).totals
    assert_physical(inp, p)


def test_a_tiny_time_limit_never_raises(inp):
    assert dispatch.solve(inp, time_limit_s=0.001).status in {"optimal", "fallback"}


def test_tie_breakers_do_not_move_the_cost(inp, solved, monkeypatch):
    monkeypatch.setattr(dispatch, "_EPS_TANK", 0.0)
    monkeypatch.setattr(dispatch, "_EPS_SMOOTH", 0.0)
    assert dispatch.solve(inp).totals.cost_rs == pytest.approx(solved.totals.cost_rs, rel=1e-4)


# ------------------------------------------------------------------ heat outside the recipes (D30)
def test_non_recipe_heat_is_a_flat_boiler_load(plant, inp, solved):
    per_slot = plant.non_recipe_heat_gj_per_day * KWH_PER_GJ / 96
    assert inp.non_recipe_kwh_th == (pytest.approx(per_slot),) * 96
    assert all(s.demand_non_recipe_kw_th == pytest.approx(per_slot * 4) for s in solved.slots)
    assert all(s.boiler_kw_th >= s.demand_non_recipe_kw_th - 1e-6 for s in solved.slots)


def test_non_recipe_heat_changes_no_decision(inp, solved):
    """A flat boiler-only load adds the same rupees to every strategy and moves no heat-pump slot."""
    bare = dataclasses.replace(inp, non_recipe_kwh_th=())
    without = dispatch.solve(bare)
    assert [s.hp_to_tank_kw_th for s in without.slots] == pytest.approx([s.hp_to_tank_kw_th for s in solved.slots], abs=1e-3)
    assert [s.hp_kw_th for s in without.slots] == pytest.approx([s.hp_kw_th for s in solved.slots], abs=1e-3)
    extra = sum(inp.non_recipe_kwh_th) * inp.boiler_rs_per_kwh_th
    for strategy in STRATEGIES:
        assert strategy(inp).totals.cost_rs - strategy(bare).totals.cost_rs == pytest.approx(extra, rel=1e-6)


def test_no_heat_pump_fuel_matches_the_planner_by_construction(inp, plan):
    """D30: bath heat + non-recipe heat − recovery, at after-fixes efficiency = the planner's Stage 1–2 fuel.
    This agreement is built in by how non_recipe_heat was fixed; it is not independent evidence."""
    assert dispatch.baseline_no_heat_pump(inp).totals.fuel_gj == pytest.approx(plan.fuel_s12_gj_per_day, abs=0.1)


def test_bath_heat_never_exceeds_the_planners_useful_heat(plant, plan, recipe_book):
    for seed in range(200):
        day = recipes.compile_day(simulate.generate_batch_plan(plant, recipe_book, seed).batches, plant, recipe_book)
        assert day.total_kwh_th / KWH_PER_GJ <= plan.useful_gj_per_day


def test_negative_non_recipe_heat_is_refused(inp):
    with pytest.raises(ValueError, match="non_recipe_kwh_th has a negative"):
        dispatch.solve(dataclasses.replace(inp, non_recipe_kwh_th=(-1.0,) + (0.0,) * 95))
    with pytest.raises(ValueError, match="non_recipe_kwh_th has 3 slots"):
        dispatch.solve(dataclasses.replace(inp, non_recipe_kwh_th=(1.0, 1.0, 1.0)))


# ------------------------------------------------------------------ inputs
def test_recovered_profile():
    assert dispatch.recovered_profile([100, 300, 0], 100) == pytest.approx((25, 75, 0))
    assert dispatch.recovered_profile([100, 300, 0], 1000) == (100, 300, 0)      # clipped, surplus not banked
    assert dispatch.recovered_profile([0, 0], 50) == (0, 0)
    with pytest.raises(ValueError):
        dispatch.recovered_profile([1], -1)


def test_recovery_is_the_planners_fixed_amount(inp, plan):
    """D18: 6.63 GJ/day spread over eligible demand, not 20% of E1's larger eligible total."""
    assert sum(inp.recovered_kwh_th) / KWH_PER_GJ == pytest.approx(plan.recovered_gj_per_day)
    ratios = {round(r / e, 9) for r, e in zip(inp.recovered_kwh_th, inp.eligible_kwh_th) if e > 0}
    assert len(ratios) == 1


def test_base_load_profile(plant, inp):
    assert sum(k * plant.pf * inp.slot_h for k in inp.base_kva) == pytest.approx(
        plant.plant_kwh_per_kg_fabric * plant.fabric_t_per_day * 1000)


def test_input_is_built_from_config(plant, inp):
    assert inp.tank_capacity_kwh_th == pytest.approx(storage.capacity_kwh_th(plant.tank_m3, plant.tank_delta_t_k))
    assert inp.boiler_rs_per_kwh_th * KWH_PER_GJ == pytest.approx(737, abs=1)     # SPEC §9 coal after fixes
    assert inp.boiler_rated_kw_th == 2500 and inp.n_slots == 96 and inp.slot_h == 0.25


@pytest.mark.parametrize("change, message", [
    (dict(price_rs_per_kwh=(1.0,) * 95), "price_rs_per_kwh has 95 slots"),
    (dict(boiler_only_kwh_th=(-1.0,) + (0.0,) * 95), "negative"),
    (dict(recovered_kwh_th=(1e9,) + (0.0,) * 95), "recovered heat exceeds"),
    (dict(cop=0.0), "non-physical"),
    (dict(tank_loss_per_slot=1.0), "impossible tank loss"),
    (dict(hp_kw_th_max=-1.0), "negative capacity"),
])
def test_bad_input_is_refused(inp, change, message):
    bad = dataclasses.replace(inp, **change)
    for strategy in STRATEGIES:
        with pytest.raises(ValueError, match=message):
            strategy(bad)


# ------------------------------------------------------------------ re-plan after a disruption (demo step 4)
def _replan(plant, tariff, plan, recipe_book, batches):
    day = recipes.compile_day(batches, plant, recipe_book)
    return day, dispatch.solve(dispatch.build_input(plant, tariff, day, plan.recovered_gj_per_day))


def test_delaying_three_batches_replans_without_touching_throughput(plant, tariff, plan, recipe_book, ref_plan, ref_day, solved):
    late = simulate.delay_batches(ref_plan.batches, ["B01", "B02", "B03"], 180)
    start = time.perf_counter()
    day, new = _replan(plant, tariff, plan, recipe_book, late)
    assert time.perf_counter() - start < 3.0
    assert day.kg_fabric == ref_day.kg_fabric                                   # invariant 3
    assert day.total_kwh_th == pytest.approx(ref_day.total_kwh_th)
    assert day.eligible_kwh_th == pytest.approx(ref_day.eligible_kwh_th)
    assert new.status == "optimal"
    diff = dispatch.diff_plans(solved, new)
    assert len(diff.changed_slots) > 0 and set(diff.changed_slots) <= set(range(96))
    assert diff.cost_rs == pytest.approx(new.totals.cost_rs - solved.totals.cost_rs)
    assert diff.fuel_gj == pytest.approx(new.totals.fuel_gj - solved.totals.fuel_gj)
    assert diff.hp_elec_kwh == pytest.approx(new.totals.hp_elec_kwh - solved.totals.hp_elec_kwh)


def test_delay_past_midnight_still_plans(plant, tariff, plan, recipe_book, ref_plan):
    last = max(ref_plan.batches, key=lambda b: b.planned_start_min)
    late = simulate.delay_batches(ref_plan.batches, [last.id], 180)
    day, new = _replan(plant, tariff, plan, recipe_book, late)
    assert any(b.wraps_midnight for b in day.batches)
    assert new.status == "optimal"


def test_delay_onto_an_occupied_machine_is_refused_by_name(plant, recipe_book, ref_plan):
    late = simulate.delay_batches(ref_plan.batches, ["B01"], 420)                # H2 runs B06 from 07:45
    with pytest.raises(ValueError, match="overlap on machine 'H2'"):
        recipes.compile_day(late, plant, recipe_book)


def test_delay_helper_guards(ref_plan):
    with pytest.raises(ValueError, match="unknown batch ids"):
        simulate.delay_batches(ref_plan.batches, ["B99"], 60)
    with pytest.raises(ValueError, match="never starts a batch early"):
        simulate.delay_batches(ref_plan.batches, ["B01"], -15)
    same = simulate.delay_batches(ref_plan.batches, [], 60)
    assert same == ref_plan.batches
    moved = simulate.delay_batches(ref_plan.batches, ["B02"], 60)
    assert [b.kg_fabric for b in moved] == [b.kg_fabric for b in ref_plan.batches]
    assert sum(a != b for a, b in zip(moved, ref_plan.batches)) == 1


def test_diff_of_a_plan_with_itself_is_empty(solved):
    d = dispatch.diff_plans(solved, solved)
    assert d.changed_slots == () and (d.cost_rs, d.fuel_gj, d.hp_elec_kwh) == (0, 0, 0)


def test_diff_refuses_an_infeasible_plan(inp, solved):
    with pytest.raises(ValueError, match="infeasible"):
        dispatch.diff_plans(solved, dispatch.solve(dataclasses.replace(inp, contract_kva=1.0)))


# ------------------------------------------------------------------ many days
def test_property_every_seeded_day_solves_and_wins(plant, tariff, plan, recipe_book):
    """20 seeded days: optimal, physical, and never dearer than either baseline."""
    for seed in range(20):
        day = recipes.compile_day(simulate.generate_batch_plan(plant, recipe_book, seed).batches, plant, recipe_book)
        day_inp = dispatch.build_input(plant, tariff, day, plan.recovered_gj_per_day)
        p = dispatch.solve(day_inp)
        assert p.status == "optimal"
        assert_physical(day_inp, p)
        assert p.totals.cost_rs <= dispatch.baseline_run_on_demand(day_inp).totals.cost_rs + 1e-3
        assert p.totals.cost_rs <= dispatch.baseline_no_heat_pump(day_inp).totals.cost_rs + 1e-3


def test_binding_counts_match_the_slots(inp, solved):
    """The count is every demand-window slot the heat pump sits at the billed demand, despite solver rounding:
    reference day, the 32 solar slots."""
    at_billed = sum(1 for s in solved.slots if s.hp_kw_th > 1e-6 and s.plant_kva >= solved.totals.billed_kva * (1 - 1e-6))
    assert at_billed == 32
    assert f"Billed demand ({solved.totals.billed_kva:.0f} kVA) limits the heat pump in {at_billed} slots" in solved.binding


def test_full_capacity_count_matches_the_slots_without_a_demand_charge(inp):
    p = dispatch.solve(dataclasses.replace(inp, demand_rs_per_kva_day=0.0, billing_floor_kva=0.0))
    at_size = sum(1 for s in p.slots if s.hp_kw_th >= inp.hp_kw_th_max * (1 - 1e-6))
    assert at_size > 0 and f"Heat pump at full capacity (645 kW_th) in {at_size} slots" in p.binding



def test_without_a_demand_charge_the_heat_pump_does_exactly_the_planners_job(inp, plan):
    """At ₹9 coal and no demand charge the heat pump runs only 09–17 at full size: 645 kW_th × 8 h = the planner's 18.6 GJ.
    The two models agree when they make the same assumption about running hours (D18)."""
    p = dispatch.solve(dataclasses.replace(inp, demand_rs_per_kva_day=0.0, billing_floor_kva=0.0))
    assert p.totals.hp_heat_kwh_th / KWH_PER_GJ == pytest.approx(plan.hp_heat_gj_per_day, rel=0.002)


def test_with_the_demand_charge_the_heat_pump_stops_at_the_size_that_fits(inp, solved):
    """Floor 187.5 kVA less the plant's own 52.6 leaves 134.9 kVA: 134.9 x 0.95 x 3.5 = 448 kW_th for the 8 solar hours."""
    fits_kw_th = (inp.billing_floor_kva - inp.base_kva[0]) * inp.pf * inp.cop
    assert fits_kw_th == pytest.approx(448.4, abs=0.1)
    assert solved.totals.hp_heat_kwh_th == pytest.approx(fits_kw_th * 8, rel=1e-5)



# =====================================================================================================================
# Spec-derived additions (written from SPEC §8 and §1-4 only, without reading dispatch.py).
# Every expected value below is typed from the spec or worked by hand in the comment next to it. Spec line numbers refer
# to docs/SPEC_MODELS.md at the time of writing: L137 objective, L138 heat balance, L139 boiler-only, L140 tank,
# L141 capacity and contract limit, L142-144 warnings, L146 baselines, L147-148 non-recipe heat, L150 totals,
# L175-176 baselines and "beat both", L177 infeasible.
#
# `tiny()` again: 4 slots of 6 h; elec price 1, 1, 1, 9; COP 2; boiler 2 per kWh_th; hp limit 150 kW_th = 900 kWh_th per slot;
# base load 10 kVA, pf 1, contract 1000 kVA; no tank loss. Heat-pump heat costs 0.5 (slots 0-2) and 4.5 (slot 3).
# =====================================================================================================================
SPEC_KWH_PER_GJ = 277.78            # SPEC header: GJ = 277.78 kWh
PLAN_RS = dict(abs=0.05)            # CBC gives ~7 digits (D29) and the tie-breakers may move a plan by a few paise
BASELINE_RS = dict(abs=1e-6, rel=1e-9)   # baselines are closed-form, no solver


def _validate(inp: DispatchInput, plan: DispatchPlan) -> None:
    """Run the independent validator's per-rule checks (not its totals check: PlanInputs wants coal price and GCV, which
    a DispatchInput does not carry) and fail with the violated constraint names."""
    n = inp.n_slots
    h = inp.slot_h
    loss_per_day = 1.0 - (1.0 - inp.tank_loss_per_slot) ** (24.0 / h)      # SPEC §4 inverted
    pi = vp.PlanInputs(
        slot_h=h, eligible_kw_th=[x / h for x in inp.eligible_kwh_th], boiler_only_kw_th=[x / h for x in inp.boiler_only_kwh_th],
        non_recipe_kw_th=[x / h for x in (inp.non_recipe_kwh_th or (0.0,) * n)], price_rs_per_kwh=inp.price_rs_per_kwh,
        cop=inp.cop, hp_kw_th_max=inp.hp_kw_th_max, tank_capacity_kwh_th=inp.tank_capacity_kwh_th, tank_loss_per_day=loss_per_day,
        contract_kva=inp.contract_kva, pf=inp.pf, boiler_eff=inp.boiler_eff, distribution_eff=inp.distribution_eff,
        coal_rs_per_kg=1.0, coal_gcv_kcal_per_kg=1.0,                      # unused by the checks called here
        fuel_ef_t_per_gj=inp.fuel_ef_t_per_gj, grid_ef_t_per_mwh=inp.grid_ef_t_per_mwh,
        max_preheat_temp_c=80.0, hp_max_delivery_temp_c=90.0,              # D26 / SPEC §3; only the config check reads them
        recovered_kw_th=[x / h for x in inp.recovered_kwh_th], base_kva=inp.base_kva)
    tol = vp.Tolerance()
    found = vp.check_status_shape(plan)
    if plan.slots:
        s = plan.slots
        found += (vp.check_slot_layout(s, pi) + vp.check_demand_unchanged(s, pi, tol) + vp.check_heat_balance(s, pi, tol)
                  + vp.check_heat_pump(s, pi, tol) + vp.check_tank(s, pi, tol) + vp.check_contract(s, pi, tol)
                  + vp.check_non_negative(s, tol) + vp.check_strategy(plan, pi, tol))
    assert found == [], f"{plan.strategy}: {sorted(vp.constraint_names(found))}"


def _all_three(inp):
    return dispatch.solve(inp), dispatch.baseline_no_heat_pump(inp), dispatch.baseline_run_on_demand(inp)


# ------------------------------------------------------------------ the three strategies, by hand (L146, L175-176)
def test_three_strategies_on_tiny_are_labelled_and_costed_by_hand():
    # L175-176: (a) no heat pump, (b) heat pump runs whenever demand exists, no tank, (c) the optimised plan.
    # a = 2400 kWh_th x 2 = 4800.  b = 3 x (600 x 0.5) + 600 x 4.5 = 900 + 2700 = 3600.  plan = 2400 x 0.5 = 1200.
    p, a, b = _all_three(tiny())
    assert (p.strategy, a.strategy, b.strategy) == ("dispatch", "no_heat_pump", "run_on_demand")
    assert p.status == a.status == b.status == "optimal"
    assert a.totals.cost_rs == pytest.approx(4800, **BASELINE_RS)
    assert b.totals.cost_rs == pytest.approx(3600, **BASELINE_RS)
    assert p.totals.cost_rs == pytest.approx(1200, **PLAN_RS)
    for plan_ in (p, a, b):
        _validate(tiny(), plan_)


def test_baseline_a_uses_no_heat_pump_and_no_tank():
    # L146 / L175: (a) boiler only. Plant kVA is just the base load.
    a = dispatch.baseline_no_heat_pump(tiny())
    assert all(s.hp_kw_th == 0 and s.hp_kw_e == 0 and s.tank_soc_kwh_th == 0 for s in a.slots)
    assert [s.plant_kva for s in a.slots] == [10.0] * 4
    assert a.totals.hp_elec_kwh == 0 and a.totals.peak_kva == pytest.approx(10.0)
    assert a.totals.boiler_heat_kwh_th == pytest.approx(2400.0)


def test_baseline_b_follows_demand_and_has_no_tank():
    # L146: q_t = min(eligible_t - recovered_t, limit_t). Demand 600 < 900 cap, so q = 600 kWh_th = 100 kW_th in every slot,
    # electric 100 / COP 2 = 50 kW_e, plant kVA = 10 + 50 / 1 = 60.
    b = dispatch.baseline_run_on_demand(tiny())
    assert [s.hp_kw_th for s in b.slots] == [pytest.approx(100.0)] * 4
    assert [s.hp_kw_e for s in b.slots] == [pytest.approx(50.0)] * 4
    assert [s.plant_kva for s in b.slots] == [pytest.approx(60.0)] * 4
    assert b.totals.peak_kva == pytest.approx(60.0)
    assert all(s.tank_soc_kwh_th == 0 and s.hp_to_tank_kw_th == 0 and s.tank_to_process_kw_th == 0 for s in b.slots)
    assert b.totals.boiler_heat_kwh_th == pytest.approx(0.0, abs=1e-9)


def test_baseline_b_costs_more_than_baseline_a_when_electricity_is_dearer_than_coal():
    # L146 defines (b) without any price test: it runs the heat pump whatever the hour. With every slot at price 9 the heat
    # pump heat costs 4.5 per kWh_th against the boiler's 2. a = 2400 x 2 = 4800 ; b = 2400 x 4.5 = 10800.
    # L176 asks the PLAN to beat both, not (b) to beat (a): the plan falls back to the boiler and costs 4800.
    dear = tiny(price_rs_per_kwh=(9.0,) * 4)
    a, b = dispatch.baseline_no_heat_pump(dear), dispatch.baseline_run_on_demand(dear)
    assert a.totals.cost_rs == pytest.approx(4800, **BASELINE_RS)
    assert b.totals.cost_rs == pytest.approx(10800, **BASELINE_RS)
    assert dispatch.solve(dear).totals.cost_rs == pytest.approx(4800, **PLAN_RS)


def test_baseline_b_is_limited_by_heat_pump_capacity():
    # L146 (limit_t) with L141: demand 1200 kWh_th per slot, heat pump 150 kW_th x 6 h = 900. q = 900, boiler 300.
    # slots 0-2: 900 x 0.5 + 300 x 2 = 1050 ; slot 3: 900 x 4.5 + 600 = 4650 ; b = 3150 + 4650 = 7800.  a = 4800 x 2 = 9600.
    # plan: hp full in slots 0-2 (cannot also charge a tank), slot 3 all boiler: 3 x 1050 + 1200 x 2 = 5550.
    big = tiny(eligible_kwh_th=(1200.0,) * 4)
    p, a, b = _all_three(big)
    assert b.totals.cost_rs == pytest.approx(7800, **BASELINE_RS)
    assert a.totals.cost_rs == pytest.approx(9600, **BASELINE_RS)
    assert p.totals.cost_rs == pytest.approx(5550, **PLAN_RS)
    assert [s.hp_kw_th for s in b.slots] == [pytest.approx(150.0)] * 4


def test_baseline_b_is_limited_by_contract_demand():
    # L146 with L141: contract 60 kVA, base 10, pf 1, COP 2 -> limit 50 x 1 x 2 = 100 kW_th = 600 kWh_th per slot, so q = 600.
    # Demand is 600, so the cap just reaches it: b = 900 + 2700 = 3600. At contract 55: limit 90 kW_th = 540 kWh_th:
    # slots 0-2 540 x 0.5 + 60 x 2 = 390 ; slot 3 540 x 4.5 + 120 = 2550 ; b = 1170 + 2550 = 3720.
    assert dispatch.baseline_run_on_demand(tiny(contract_kva=60.0)).totals.cost_rs == pytest.approx(3600, **BASELINE_RS)
    tight = dispatch.baseline_run_on_demand(tiny(contract_kva=55.0))
    assert tight.totals.cost_rs == pytest.approx(3720, **BASELINE_RS)
    assert tight.totals.peak_kva == pytest.approx(55.0)                  # exactly at the contract, not over
    _validate(tiny(contract_kva=55.0), tight)


def test_plan_beats_both_baselines_on_tiny():
    # L176: "E5 must beat both on rupees".
    p, a, b = _all_three(tiny())
    assert p.totals.cost_rs < b.totals.cost_rs < a.totals.cost_rs


# ------------------------------------------------------------------ objective and optimality on hand-solvable days (L137)
def test_tiny_day_electricity_and_fuel_are_reported_separately():
    # L150 / invariant 2: plan = 2400 kWh_th by heat pump, COP 2 -> 1200 kWh_e at 1 = Rs 1200, no fuel.
    # CO2 = 1200 kWh = 1.2 MWh x 1.0 t/MWh = 1.2 t. Baseline (a): 2400 kWh_th / 0.5 = 4800 kWh fuel = 4800 / 277.78 GJ;
    # CO2 = that x 0.1 t/GJ.
    p, a, _ = _all_three(tiny())
    assert p.totals.hp_elec_kwh == pytest.approx(1200.0, abs=0.05)
    assert p.totals.electricity_cost_rs == pytest.approx(1200.0, **PLAN_RS)
    assert p.totals.fuel_gj == pytest.approx(0.0, abs=1e-6) and p.totals.fuel_cost_rs == pytest.approx(0.0, abs=1e-6)
    assert p.totals.co2_t == pytest.approx(1.2, abs=1e-4)
    assert a.totals.hp_elec_kwh == 0 and a.totals.electricity_cost_rs == 0
    assert a.totals.fuel_gj == pytest.approx(4800 / SPEC_KWH_PER_GJ, rel=1e-9)
    assert a.totals.fuel_cost_rs == pytest.approx(4800.0, **BASELINE_RS)
    assert a.totals.co2_t == pytest.approx(4800 / SPEC_KWH_PER_GJ * 0.1, rel=1e-9)


def test_same_electricity_kwh_different_rupees_time_shifting_saves_rupees_not_kwh():
    # Invariant 2 (and PLAN §Phase 2 invariant tests). Loss-free tank: plan and (b) both draw 2400 / 2 = 1200 kWh_e and no
    # fuel. Only the rupees differ: 1200 against 3600. Not one kWh is "saved".
    p, _, b = _all_three(tiny())
    assert p.totals.hp_elec_kwh == pytest.approx(1200.0, abs=0.05)
    assert b.totals.hp_elec_kwh == pytest.approx(1200.0, abs=0.05)
    assert p.totals.fuel_gj == pytest.approx(b.totals.fuel_gj, abs=1e-6)
    assert b.totals.cost_rs - p.totals.cost_rs == pytest.approx(2400.0, abs=0.1)


def test_a_lossy_tank_uses_more_electricity_than_baseline_b_never_less():
    # Invariant 2 with loss. Figures from test_tiny_day_with_tank_loss_by_hand: plan buys 666.667 kWh_th for 600 delivered,
    # so 333.33 kWh_e against (b)'s 300; the gain is rupees (333.33 against 2700).
    day = tiny(eligible_kwh_th=(0.0, 0.0, 0.0, 600.0), tank_loss_per_slot=0.10)
    p, b = dispatch.solve(day), dispatch.baseline_run_on_demand(day)
    assert p.totals.hp_elec_kwh > b.totals.hp_elec_kwh
    assert p.totals.cost_rs < b.totals.cost_rs


def test_tiny_day_with_tank_loss_by_hand():
    # L140: soc[t+1] = soc[t](1 - loss) + charge - discharge; loss 0.10 per slot. Only slot 3 has demand (600 kWh_th).
    # Charge c in slot 2 (the latest cheap slot; earlier charging loses more): soc_3 = c, soc_4 = 0.9 c - 600 = soc_0 = 0
    # -> c = 666.667 kWh_th. Cost = 666.667 x 0.5 = 333.333. Tank loss = 0.10 x soc_3 = 66.667. Boiler heat 0.
    day = tiny(eligible_kwh_th=(0.0, 0.0, 0.0, 600.0), tank_loss_per_slot=0.10)
    p = dispatch.solve(day)
    assert p.totals.cost_rs == pytest.approx(1000 / 3, abs=0.1)
    assert p.totals.hp_heat_kwh_th == pytest.approx(2000 / 3, abs=0.05)
    assert p.totals.tank_loss_kwh_th == pytest.approx(200 / 3, abs=0.05)
    assert p.totals.boiler_heat_kwh_th == pytest.approx(0.0, abs=1e-6)
    assert p.slots[3].tank_soc_kwh_th == pytest.approx(2000 / 3, abs=0.05)
    assert p.slots[3].tank_to_process_kw_th == pytest.approx(100.0, abs=1e-3)       # 600 kWh over 6 h
    _validate(day, p)


def test_cyclic_day_lets_the_end_of_the_day_charge_the_start_of_the_next():
    # L140 "soc_96 = soc_0": demand only in slot 0 (price 9 -> 4.5 per kWh_th), cheap heat in slots 1-3 (0.5).
    # With the day closed into a loop the tank is already 600 kWh_th full at the start of slot 0 and is refilled in slots 1-3.
    # plan = 600 x 0.5 = 300 ; (a) 600 x 2 = 1200 ; (b) 600 x 4.5 = 2700. Forcing soc_0 = 0 would give 1200, not 300.
    day = tiny(eligible_kwh_th=(600.0, 0.0, 0.0, 0.0), price_rs_per_kwh=(9.0, 1.0, 1.0, 1.0))
    p, a, b = _all_three(day)
    assert p.totals.cost_rs == pytest.approx(300.0, **PLAN_RS)
    assert a.totals.cost_rs == pytest.approx(1200.0, **BASELINE_RS)
    assert b.totals.cost_rs == pytest.approx(2700.0, **BASELINE_RS)
    assert p.slots[0].tank_soc_kwh_th == pytest.approx(600.0, abs=1e-3)
    assert p.slots[0].tank_to_process_kw_th == pytest.approx(100.0, abs=1e-3)
    assert p.slots[0].hp_kw_th == pytest.approx(0.0, abs=1e-6)
    _validate(day, p)


# ------------------------------------------------------------------ boundaries: tank (L140)
@pytest.mark.parametrize("capacity_kwh_th", [0.0, 300.0, 599.0, 600.0, 700.0, 1000.0])
def test_tank_capacity_boundary_cost_curve(capacity_kwh_th):
    # L140: soc <= capacity. Slot 3 needs 600 kWh_th; each kWh_th the tank can carry saves boiler 2 - heat pump 0.5 = 1.5.
    # cost = 2100 - 1.5 x min(capacity, 600): cap 0 -> 2100 ; 300 -> 1650 ; 599 -> 1201.5 ; 600 and above -> 1200.
    day = tiny(tank_capacity_kwh_th=capacity_kwh_th)
    p = dispatch.solve(day)
    assert p.status == "optimal"
    assert p.totals.cost_rs == pytest.approx(2100 - 1.5 * min(capacity_kwh_th, 600.0), **PLAN_RS)
    assert max(s.tank_soc_kwh_th for s in p.slots) <= capacity_kwh_th + 1e-6
    _validate(day, p)


def test_full_tank_exactly_at_capacity_carries_the_whole_dear_slot():
    # L140 boundary: capacity 600 = the whole slot-3 demand. Tank reaches exactly 600, slot 3 boiler 0, discharge 100 kW_th.
    p = dispatch.solve(tiny(tank_capacity_kwh_th=600.0))
    assert max(s.tank_soc_kwh_th for s in p.slots) == pytest.approx(600.0, abs=1e-3)
    assert p.slots[3].tank_to_process_kw_th == pytest.approx(100.0, abs=1e-3)
    assert p.slots[3].boiler_kw_th == pytest.approx(0.0, abs=1e-6)


def test_empty_tank_capacity_zero_never_divides_by_zero_and_stores_nothing():
    # L140 with capacity 0: slots 0-2 direct heat pump 600 x 0.5 x 3 = 900 ; slot 3 boiler 600 x 2 = 1200 (4.5 is dearer).
    for strategy in STRATEGIES:
        p = strategy(tiny(tank_capacity_kwh_th=0.0))
        assert all(s.tank_soc_kwh_th == 0 and s.hp_to_tank_kw_th == 0 and s.tank_to_process_kw_th == 0 for s in p.slots)
    assert dispatch.solve(tiny(tank_capacity_kwh_th=0.0)).totals.cost_rs == pytest.approx(2100.0, **PLAN_RS)


# ------------------------------------------------------------------ boundaries: heat pump capacity (L141)
def test_heat_pump_exactly_at_capacity_is_binding_not_infeasible():
    # L141 q_t <= hp_kw_th_max x dt: demand 900 kWh_th per slot = 150 kW_th x 6 h exactly.
    # plan: slots 0-2 hp 900 x 0.5 = 450 each, no spare capacity to charge a tank, slot 3 boiler 900 x 2 = 1800 -> 3150.
    # (b): 3 x 450 + 900 x 4.5 = 5400.  (a): 3600 x 2 = 7200.
    day = tiny(eligible_kwh_th=(900.0,) * 4)
    p, a, b = _all_three(day)
    assert p.status == "optimal"
    assert p.totals.cost_rs == pytest.approx(3150.0, **PLAN_RS)
    assert b.totals.cost_rs == pytest.approx(5400.0, **BASELINE_RS)
    assert a.totals.cost_rs == pytest.approx(7200.0, **BASELINE_RS)
    assert [s.hp_kw_th for s in p.slots[:3]] == [pytest.approx(150.0, rel=1e-6)] * 3
    assert any("full capacity" in text for text in p.binding)
    _validate(day, p)


def test_demand_one_kwh_over_heat_pump_capacity_spills_to_the_boiler():
    # L141 / L138: 901 kWh_th per slot, heat pump 900. slots 0-2: 900 x 0.5 + 1 x 2 = 452 ; slot 3 boiler 901 x 2 = 1802.
    # total 3 x 452 + 1802 = 3158. Demand is still met every slot (invariant 3).
    day = tiny(eligible_kwh_th=(901.0,) * 4)
    p = dispatch.solve(day)
    assert p.totals.cost_rs == pytest.approx(3158.0, **PLAN_RS)
    assert [s.boiler_eligible_kw_th for s in p.slots[:3]] == [pytest.approx(1 / 6, abs=1e-4)] * 3
    _validate(day, p)


def test_heat_pump_capacity_zero_gives_baseline_a_on_tiny():
    # PLAN edge case "Heat pump capacity 0 -> plan equals baseline (a) exactly"; no division by zero, nothing binding.
    day = tiny(hp_kw_th_max=0.0)
    p, a = dispatch.solve(day), dispatch.baseline_no_heat_pump(day)
    assert p.totals.cost_rs == pytest.approx(4800.0, **BASELINE_RS)
    assert a.totals.cost_rs == pytest.approx(4800.0, **BASELINE_RS)
    assert p.totals.hp_elec_kwh == 0 and p.binding == ()


# ------------------------------------------------------------------ boundaries: contract demand (L141)
def test_contract_exactly_reaches_the_heat_pump_limit():
    # L141: q <= (contract - base) x pf x COP x dt = (60 - 10) x 1 x 2 x 6 = 600 kWh_th = the slot demand. Feasible,
    # plant kVA = 10 + 100 kW_th / 2 / 1 = 60 = contract exactly. plan 2100, (b) 3600, (a) 4800.
    day = tiny(contract_kva=60.0)
    p, a, b = _all_three(day)
    assert p.status == "optimal"
    assert p.totals.cost_rs == pytest.approx(2100.0, **PLAN_RS)
    assert b.totals.cost_rs == pytest.approx(3600.0, **BASELINE_RS)
    assert a.totals.cost_rs == pytest.approx(4800.0, **BASELINE_RS)
    assert p.totals.peak_kva == pytest.approx(60.0, rel=1e-5)
    assert p.slots[3].hp_kw_th == pytest.approx(0.0, abs=1e-6)
    _validate(day, p)


def test_contract_equal_to_base_load_leaves_no_headroom_for_the_heat_pump():
    # L141 with contract = base = 10 kVA: limit = 0 x pf x COP = 0. Feasible (base does not exceed the contract); the
    # heat pump cannot run, so plan and (b) cost what (a) costs: 4800. Peak kVA stays 10.
    day = tiny(contract_kva=10.0)
    p, a, b = _all_three(day)
    assert p.status == b.status == "optimal"
    assert p.totals.hp_heat_kwh_th == pytest.approx(0.0, abs=1e-6)
    assert p.totals.cost_rs == pytest.approx(4800.0, **PLAN_RS)
    assert b.totals.cost_rs == pytest.approx(4800.0, **BASELINE_RS)
    assert p.totals.peak_kva == pytest.approx(10.0, abs=1e-6)


def test_contract_limit_uses_power_factor():
    # L141: the factor pf is in the limit. pf 0.8, contract 72.5 kVA: (72.5 - 10) x 0.8 x 2 = 100 kW_th = 600 kWh_th, so the
    # plan is the same as at contract 60 with pf 1: cost 2100, hp 50 kW_e, kVA = 10 + 50 / 0.8 = 72.5.
    # Contract 72.0: 62 x 0.8 x 2 = 99.2 kW_th = 595.2 kWh_th per slot, boiler 4.8 per slot.
    # slots 0-2: 595.2 x 0.5 + 4.8 x 2 = 297.6 + 9.6 = 307.2 ; slot 3: 1200 ; total 3 x 307.2 + 1200 = 2121.6.
    at_limit = dispatch.solve(tiny(pf=0.8, contract_kva=72.5))
    assert at_limit.totals.cost_rs == pytest.approx(2100.0, **PLAN_RS)
    assert at_limit.totals.peak_kva == pytest.approx(72.5, rel=1e-5)
    just_under = tiny(pf=0.8, contract_kva=72.0)
    p = dispatch.solve(just_under)
    assert p.totals.cost_rs == pytest.approx(2121.6, **PLAN_RS)
    assert max(s.hp_kw_th for s in p.slots) == pytest.approx(99.2, rel=1e-5)
    assert any("Contract demand" in text for text in p.binding)
    _validate(just_under, p)


def test_contract_exceeded_in_one_slot_only_is_infeasible_and_says_how_many_slots():
    # L177 / engine/CLAUDE.md: base 70 kVA in one slot against a 60 kVA contract. No crash; a plain-words message that
    # names the family (contract demand) and the number of slots; no slots, no totals.
    day = tiny(base_kva=(10.0, 10.0, 70.0, 10.0), contract_kva=60.0)
    p = dispatch.solve(day)
    assert p.status == "infeasible" and p.slots == () and p.totals is None
    assert "Contract demand" in p.message and re.search(r"\b1 slots?\b", p.message)
    assert not re.search(r"Traceback|Error|nan|None", p.message)
    assert dispatch.baseline_run_on_demand(day).status == "infeasible"
    _validate(day, p)


# ------------------------------------------------------------------ baseline (a) and the contract demand (decision of 24 Nov)
# A baseline that breaks the contract demand is a bug. When the plant's own base_kva is above contract_kva in any slot,
# baseline (a) returns what (b) and the LP return: status "infeasible", no slots, no totals, a message naming the contract
# demand. When base never exceeds the contract, (a) is unchanged. Strategy names are the three of types.DispatchPlan.
def test_baseline_a_over_the_contract_in_one_slot_is_infeasible_in_plain_words():
    day = tiny(base_kva=(10.0, 10.0, 70.0, 10.0), contract_kva=60.0)
    a = dispatch.baseline_no_heat_pump(day)
    assert a.strategy == "no_heat_pump"
    assert a.status == "infeasible" and a.slots == () and a.totals is None
    assert "Contract demand" in a.message and re.search(r"\b1 slots?\b", a.message)
    assert not re.search(r"Traceback|Error|nan|None", a.message)
    _validate(day, a)


def test_baseline_a_over_the_contract_in_every_slot_names_all_the_slots():
    day = tiny(contract_kva=5.0)                                          # base 10 kVA in all 4 slots
    a = dispatch.baseline_no_heat_pump(day)
    assert a.status == "infeasible" and a.slots == () and a.totals is None
    assert "Contract demand" in a.message and re.search(r"\b4 slots\b", a.message)


def test_baseline_a_over_the_contract_on_the_reference_day_is_infeasible(inp):
    tight = dataclasses.replace(inp, contract_kva=10.0)                   # the contract_too_small scenario: base is about 52.6 kVA
    a = dispatch.baseline_no_heat_pump(tight)
    assert a.status == "infeasible" and a.slots == () and a.totals is None
    assert "Contract demand" in a.message and "96 slots (00:00–24:00)" in a.message


def test_baseline_a_over_the_contract_in_one_slot_of_the_reference_day_only(inp):
    base = list(inp.base_kva)
    base[40] = inp.contract_kva + 5.0
    a = dispatch.baseline_no_heat_pump(dataclasses.replace(inp, base_kva=tuple(base)))
    assert a.status == "infeasible" and a.slots == () and a.totals is None
    assert "Contract demand" in a.message and re.search(r"\b1 slots?\b", a.message)


def test_baseline_a_exactly_at_the_contract_is_optimal():
    # base = contract = 10 kVA: the plant's load reaches the contract and does not exceed it. Feasible, as (b) and the LP are
    # (see test_contract_equal_to_base_load_leaves_no_headroom_for_the_heat_pump). (a) costs 2400 kWh_th x 2 = 4800.
    a = dispatch.baseline_no_heat_pump(tiny(contract_kva=10.0))
    assert a.status == "optimal" and a.slots and a.totals is not None
    assert a.totals.cost_rs == pytest.approx(4800, **BASELINE_RS)
    assert a.totals.peak_kva == pytest.approx(10.0, abs=1e-9)


def test_baseline_a_within_float_rounding_of_the_contract_is_optimal():
    # 0.1 + 0.2 is 0.30000000000000004 in floating point. A load that equals the contract to rounding is not over it.
    day = tiny(base_kva=(0.1 + 0.2,) * 4, contract_kva=0.3)
    assert dispatch.baseline_no_heat_pump(day).status == "optimal"
    assert dispatch.baseline_run_on_demand(day).status == "optimal"       # the same reading as the baseline that already existed


def test_baseline_a_clearly_over_the_contract_by_a_small_amount_is_infeasible():
    # 1 kVA over a 10 kVA contract is over, however small a share it is.
    a = dispatch.baseline_no_heat_pump(tiny(base_kva=(10.0, 11.0, 10.0, 10.0), contract_kva=10.0))
    assert a.status == "infeasible" and a.slots == () and a.totals is None


def test_baseline_a_under_the_contract_is_unchanged():
    # Same numbers as before the decision: a = 4800 (SPEC §8 baseline (a): the boiler serves all heat), no heat pump, kVA = base.
    a = dispatch.baseline_no_heat_pump(tiny())
    assert a.status == "optimal" and a.totals.cost_rs == pytest.approx(4800, **BASELINE_RS)
    assert a.totals.hp_heat_kwh_th == 0 and a.totals.hp_elec_kwh == 0 and a.totals.electricity_cost_rs == 0
    assert a.totals.fuel_cost_rs == pytest.approx(4800, **BASELINE_RS)
    assert all(s.hp_kw_th == 0 and s.hp_kw_e == 0 and s.plant_kva == pytest.approx(10.0) for s in a.slots)
    _validate(tiny(), a)


def test_baseline_a_numbers_do_not_depend_on_how_far_under_the_contract_the_plant_is():
    # Metamorphic: a contract that is not exceeded changes nothing about (a). At 10 kVA (equal) and 1000 kVA the plans are equal.
    at_limit = dispatch.baseline_no_heat_pump(tiny(contract_kva=10.0))
    roomy = dispatch.baseline_no_heat_pump(tiny(contract_kva=1000.0))
    assert at_limit.slots == roomy.slots and at_limit.totals == roomy.totals and at_limit.status == roomy.status == "optimal"


def test_baseline_a_reference_day_under_the_contract_keeps_its_spec_cost(inp):
    # Coal for the day is unchanged at 43,994 rs; the demand charge on the 187.5 kVA floor is added: 187.5 x 650 / (365/12) = 4,007.
    a = dispatch.baseline_no_heat_pump(inp)
    assert a.status == "optimal" and a.totals.fuel_cost_rs == pytest.approx(43994, abs=1)
    assert a.totals.demand_charge_rs == pytest.approx(4007, abs=1)
    assert a.totals.cost_rs == pytest.approx(43994 + 4007, abs=2)



@pytest.mark.parametrize("change", [
    dict(contract_kva=5.0),
    dict(base_kva=(10.0, 10.0, 70.0, 10.0), contract_kva=60.0),
    dict(base_kva=(70.0, 10.0, 10.0, 10.0), contract_kva=60.0),            # first slot
    dict(base_kva=(10.0, 10.0, 10.0, 70.0), contract_kva=60.0),            # last slot
], ids=["every_slot", "middle_slot", "first_slot", "last_slot"])
def test_all_three_strategies_agree_the_day_is_infeasible_when_base_exceeds_the_contract(change):
    day = tiny(**change)
    for strategy in STRATEGIES:
        p = strategy(day)
        assert p.status == "infeasible", strategy.__name__
        assert p.slots == () and p.totals is None, strategy.__name__
        assert "Contract demand" in p.message, strategy.__name__


def test_all_three_strategies_agree_on_the_reference_day_with_dataclasses_replace(inp):
    for contract_kva in (10.0, 40.0):                                      # both below the 52.6 kVA own load
        tight = dataclasses.replace(inp, contract_kva=contract_kva)
        assert {s(tight).status for s in STRATEGIES} == {"infeasible"}
        assert {s(tight).slots for s in STRATEGIES} == {()}


@pytest.mark.parametrize("contract_kva", [10.0, 10.5, 60.0, 1000.0])
def test_all_three_strategies_are_optimal_together_when_base_does_not_exceed_the_contract(contract_kva):
    assert {s(tiny(contract_kva=contract_kva)).status for s in STRATEGIES} == {"optimal"}


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(base=st.lists(st.floats(min_value=0.0, max_value=100.0), min_size=4, max_size=4),
       contract=st.floats(min_value=0.0, max_value=100.0))
def test_property_a_is_infeasible_exactly_when_b_is_and_exactly_when_base_exceeds_the_contract(base, contract):
    # The contract rule is about the plant's own load only, so (a), (b) and the LP give one answer. Values within 1e-6 of
    # the contract are skipped: that is the tolerance question, tested above on its own.
    assume(all(abs(b - contract) > 1e-6 for b in base))
    day = tiny(base_kva=tuple(base), contract_kva=contract)
    over = any(b > contract for b in base)
    a, b_plan, lp = dispatch.baseline_no_heat_pump(day), dispatch.baseline_run_on_demand(day), dispatch.solve(day)
    assert (a.status == "infeasible") == over
    assert a.status == b_plan.status == lp.status
    if not over:
        assert a.status == "optimal" and a.totals.cost_rs == pytest.approx(4800, **BASELINE_RS)


# ------------------------------------------------------------------ rules about which heat the heat pump may serve (L139, invariant 4)
def test_boiler_only_heat_stays_on_the_boiler_whatever_electricity_costs():
    # L139: boiler-only_t is served by the boiler, a constant. Eligible 0, boiler-only 600 per slot, electricity nearly free:
    # no heat pump heat at all, every strategy costs 2400 x 2 = 4800, boiler-only power 100 kW_th per slot.
    day = tiny(eligible_kwh_th=(0.0,) * 4, boiler_only_kwh_th=(600.0,) * 4, price_rs_per_kwh=(0.01,) * 4)
    for strategy in STRATEGIES:
        p = strategy(day)
        assert p.totals.hp_heat_kwh_th == pytest.approx(0.0, abs=1e-6)
        assert p.totals.cost_rs == pytest.approx(4800.0, abs=0.05)
        assert [s.boiler_only_kw_th for s in p.slots] == [pytest.approx(100.0)] * 4
        _validate(day, p)


def test_boiler_only_heat_adds_the_same_rupees_in_every_strategy_and_moves_no_decision():
    # L139: with cheap electricity (0.01 -> 0.005 per kWh_th) eligible heat costs 2400 x 0.005 = 12 in plan and (b);
    # boiler-only adds 2400 x 2 = 4800 to each; (a) pays 2 for everything = 9600.
    day = tiny(boiler_only_kwh_th=(600.0,) * 4, price_rs_per_kwh=(0.01,) * 4)
    p, a, b = _all_three(day)
    assert p.totals.cost_rs == pytest.approx(4812.0, **PLAN_RS)
    assert b.totals.cost_rs == pytest.approx(4812.0, **BASELINE_RS)
    assert a.totals.cost_rs == pytest.approx(9600.0, **BASELINE_RS)


def test_heat_pump_never_serves_more_than_the_eligible_heat_left_after_recovery():
    # L138: q - ch + dis <= eligible - recovered. Over a day hp heat to process + tank heat to process <= 4 x (600 - 100).
    day = tiny(recovered_kwh_th=(100.0,) * 4, boiler_only_kwh_th=(50.0,) * 4)
    p = dispatch.solve(day)
    served_by_hp_and_tank = sum(s.hp_to_process_kw_th + s.tank_to_process_kw_th for s in p.slots) * day.slot_h
    assert served_by_hp_and_tank <= 4 * (600.0 - 100.0) + 1e-3
    _validate(day, p)


# ------------------------------------------------------------------ recovered heat (D18, L138)
def test_recovery_reduces_the_demand_the_plan_has_to_serve():
    # L138: eligible - recovered. recovered 100 per slot: remaining 500 per slot, 2000 in total.
    # plan = 2000 x 0.5 = 1000 (slots 0-2 charge the tank: 500 + 166.7 each <= 900). (a) = 2000 x 2 = 4000.
    # (b) = 3 x (500 x 0.5) + 500 x 4.5 = 750 + 2250 = 3000.
    day = tiny(recovered_kwh_th=(100.0,) * 4)
    p, a, b = _all_three(day)
    assert p.totals.cost_rs == pytest.approx(1000.0, **PLAN_RS)
    assert a.totals.cost_rs == pytest.approx(4000.0, **BASELINE_RS)
    assert b.totals.cost_rs == pytest.approx(3000.0, **BASELINE_RS)
    assert p.totals.recovered_kwh_th == pytest.approx(400.0)
    _validate(day, p)


def test_recovery_equal_to_eligible_in_one_slot_needs_nothing_in_that_slot():
    # Edge: recovered == eligible in slot 0. The slot needs no heat pump, tank or boiler. Remaining 1800 kWh_th:
    # plan 1800 x 0.5 = 900 ; (a) 3600 ; (b) slots 1-2 600 x 0.5 x 2 = 600 + slot 3 2700 = 3300.
    day = tiny(recovered_kwh_th=(600.0, 0.0, 0.0, 0.0))
    p, a, b = _all_three(day)
    assert p.slots[0].boiler_kw_th == pytest.approx(0.0, abs=1e-6)
    assert p.slots[0].tank_to_process_kw_th == pytest.approx(0.0, abs=1e-6)
    assert p.slots[0].hp_to_process_kw_th == pytest.approx(0.0, abs=1e-6)
    assert p.totals.cost_rs == pytest.approx(900.0, **PLAN_RS)
    assert a.totals.cost_rs == pytest.approx(3600.0, **BASELINE_RS)
    assert b.totals.cost_rs == pytest.approx(3300.0, **BASELINE_RS)
    _validate(day, p)


def test_all_heat_recovered_costs_nothing_in_every_strategy():
    # Edge: recovered == eligible in every slot: zero everything.
    day = tiny(recovered_kwh_th=(600.0,) * 4)
    for strategy in STRATEGIES:
        p = strategy(day)
        assert p.status == "optimal" and p.totals.cost_rs == pytest.approx(0.0, abs=1e-6)
        assert p.totals.hp_heat_kwh_th == pytest.approx(0.0, abs=1e-6)
        assert p.totals.boiler_heat_kwh_th == pytest.approx(0.0, abs=1e-6)


# ------------------------------------------------------------------ flat tariff and the flip price (L137)
def test_flat_cheap_tariff_on_tiny_has_no_time_shift_value():
    # PLAN edge case "flat tariff": every price 1 -> heat pump heat 0.5 everywhere, demand 600 < 900 capacity.
    # plan = (b) = 2400 x 0.5 = 1200 ; the tank stays empty (no reason to hold heat).
    day = tiny(price_rs_per_kwh=(1.0,) * 4)
    p, b = dispatch.solve(day), dispatch.baseline_run_on_demand(day)
    assert p.totals.cost_rs == pytest.approx(1200.0, **PLAN_RS)
    assert b.totals.cost_rs == pytest.approx(1200.0, **BASELINE_RS)
    assert sum(s.hp_to_tank_kw_th for s in p.slots) == pytest.approx(0.0, abs=1e-3)
    assert p.binding == ()


def test_flat_dear_tariff_on_tiny_keeps_the_heat_pump_off():
    # Price 5 -> 2.5 per kWh_th against boiler 2: the plan is (a), 4800, and says the heat pump does not run (D26 wording).
    day = tiny(price_rs_per_kwh=(5.0,) * 4)
    p = dispatch.solve(day)
    assert p.totals.hp_heat_kwh_th == pytest.approx(0.0, abs=1e-6)
    assert p.totals.cost_rs == pytest.approx(4800.0, **PLAN_RS)
    assert "does not run" in p.message


def test_flat_tariff_at_exactly_the_boiler_price_costs_the_same_whoever_runs():
    # Boundary: price 4 -> 4 / 2 = 2.0 per kWh_th = the boiler. A tie: the cost is 4800 whichever heat source the plan picks.
    p = dispatch.solve(tiny(price_rs_per_kwh=(4.0,) * 4))
    assert p.status == "optimal" and p.totals.cost_rs == pytest.approx(4800.0, **PLAN_RS)


# ------------------------------------------------------------------ units and scale (L136, §4)
def test_halving_the_slot_length_keeps_energy_and_changes_only_power():
    # Units: kW = kWh / slot_h, kWh = kW x slot_h. 6 h slots with 150 kW_th limit and 3 h slots with 300 kW_th limit are the same
    # energy problem (900 kWh_th per slot, 600 demand): same cost 1200, but slot-3 tank discharge is 600/3 = 200 kW_th not 100.
    six, three = tiny(), tiny(slot_h=3.0, hp_kw_th_max=300.0)
    p6, p3 = dispatch.solve(six), dispatch.solve(three)
    assert p6.totals.cost_rs == pytest.approx(1200.0, abs=0.1)
    assert p3.totals.cost_rs == pytest.approx(1200.0, abs=0.1)
    assert p6.slots[3].tank_to_process_kw_th == pytest.approx(100.0, abs=1e-3)
    assert p3.slots[3].tank_to_process_kw_th == pytest.approx(200.0, abs=1e-3)
    assert p3.slots[0].demand_eligible_kw_th == pytest.approx(200.0)       # 600 kWh over 3 h
    _validate(three, p3)


def test_output_field_names_carry_units_and_totals_are_not_one_energy_number():
    # Invariant 6 and 2: no bare 'energy', 'cost' or 'power'; the diff keeps its deltas separate; the demand charge is the part of the rupees it shows (D47).
    allowed = re.compile(r"(_kwh_th|_kw_th|_kw_e|_kwh|_kva|_rs|_rs_per_kwh|_gj|_t|_h|_c|_per_slot|_frac|_eff|_rs_per_kwh_th|_t_per_gj|_t_per_mwh|_rs_per_kva_day)(_max)?$")
    dimensionless = {"slot", "strategy", "status", "message", "slots", "totals", "warnings", "binding", "cop", "pf", "changed_slots", "md_slots"}
    for cls in (DispatchInput, DispatchSlot, DispatchTotals, PlanDiff):
        for f in dataclasses.fields(cls):
            assert f.name in dimensionless or allowed.search(f.name), f"{cls.__name__}.{f.name} has no unit suffix"
            assert f.name not in {"energy", "cost", "power", "energy_saved", "kwh_saved"}
    assert [f.name for f in dataclasses.fields(PlanDiff)] == ["changed_slots", "cost_rs", "fuel_gj", "hp_elec_kwh", "demand_charge_rs"]


# ------------------------------------------------------------------ warnings, not constraints (L142-144, D28)
def _boiler_only_day(values):
    """No eligible heat, so the boiler output in a slot is boiler_only_kwh_th / slot_h / distribution_eff.
    slot_h 0.25 and distribution_eff 0.5: output kW = kWh x 8 (exact in binary arithmetic, so boundaries are exact).
    Rating 1000 kW_th, turndown fraction 0.25 -> 250 kW_th."""
    return tiny(eligible_kwh_th=(0.0,) * 4, boiler_only_kwh_th=values, slot_h=0.25, distribution_eff=0.5,
                boiler_rated_kw_th=1000.0, boiler_min_turndown_frac=0.25)


def test_boiler_output_exactly_at_rating_or_at_turndown_limit_gives_no_warning():
    # L142-144 strict inequalities: "above rated" and "0 < output < min_turndown_frac x rated".
    # 125 kWh_th / 0.25 h / 0.5 = 1000 kW = the rating (not above). 31.25 -> 250 kW = 0.25 x 1000 (not below). 0 -> not "0 <".
    p = dispatch.solve(_boiler_only_day((125.0, 31.25, 0.0, 125.0)))
    assert p.status == "optimal" and p.warnings == ()
    assert p.slots[0].boiler_output_kw_th == pytest.approx(1000.0) and p.slots[1].boiler_output_kw_th == pytest.approx(250.0)


def test_boiler_output_just_beyond_the_limits_warns_with_a_count_and_never_changes_the_plan():
    # 126 -> 1008 kW > 1000 (1 slot above). 30 -> 240 kW < 250 (1 slot below). Warnings only: the cost is boiler_only x 2.
    day = _boiler_only_day((126.0, 30.0, 0.0, 125.0))
    p = dispatch.solve(day)
    assert p.status == "optimal" and p.totals is not None
    assert any(w.startswith("Demand above boiler rating in 1 slots") for w in p.warnings)
    assert any(w.startswith("Boiler below") and "in 1 slots" in w for w in p.warnings)
    assert p.totals.cost_rs == pytest.approx((126 + 30 + 0 + 125) * 2.0, abs=0.05)         # 281 kWh_th x 2 = 562
    assert dispatch.baseline_no_heat_pump(day).totals.cost_rs == pytest.approx(562.0)


def test_warning_counts_every_affected_slot():
    # Two slots above 1000 kW (126 and 200 kWh_th) and two below 250 kW (30 and 1): counts 2 and 2.
    p = dispatch.solve(_boiler_only_day((126.0, 30.0, 200.0, 1.0)))
    assert any(w.startswith("Demand above boiler rating in 2 slots") for w in p.warnings)
    assert any(w.startswith("Boiler below") and "in 2 slots" in w for w in p.warnings)


def test_boiler_output_divides_by_distribution_efficiency():
    # L142: output = useful / eta_distribution. 125 kWh_th in 0.25 h = 500 kW_th useful; / 0.5 = 1000 kW at the boiler.
    p = dispatch.solve(_boiler_only_day((125.0, 0.0, 0.0, 0.0)))
    assert p.slots[0].boiler_kw_th == pytest.approx(500.0) and p.slots[0].boiler_output_kw_th == pytest.approx(1000.0)
    assert p.totals.peak_boiler_output_kw_th == pytest.approx(1000.0)


def test_no_turndown_warning_when_the_fraction_is_zero():
    # "0 < output < 0 x rated" is never true.
    p = dispatch.solve(tiny(eligible_kwh_th=(0.0,) * 4, boiler_only_kwh_th=(1.0,) * 4, boiler_min_turndown_frac=0.0))
    assert not any("below" in w.lower() for w in p.warnings)


# ------------------------------------------------------------------ binding constraints are reported in plain words
def test_binding_names_the_tank_limit_and_the_heat_pump_limit():
    # Tank smaller than the dear slot's demand -> "Tank full" (existing wording); 901 demand against 900 -> "full capacity".
    assert any("Tank full" in b for b in dispatch.solve(tiny(tank_capacity_kwh_th=300.0)).binding)
    assert any("full capacity" in b for b in dispatch.solve(tiny(eligible_kwh_th=(901.0,) * 4)).binding)


def test_nothing_binding_when_everything_is_ample():
    # L175 "binding constraints": a day with room everywhere reports none (flat price, big heat pump, big tank, big contract).
    p = dispatch.solve(tiny(price_rs_per_kwh=(1.0,) * 4, hp_kw_th_max=1e5, tank_capacity_kwh_th=1e6))
    assert p.binding == ()


# ------------------------------------------------------------------ invalid input: refused in words or reported infeasible, never an optimal plan
def _refused_or_infeasible(strategy, bad):
    """engine/CLAUDE.md: on infeasibility return the constraint family in plain words; on an input that cannot be a day at all a
    ValueError is the existing convention. What must never happen is an optimal plan with numbers for nonsense input."""
    try:
        p = strategy(bad)
    except ValueError as err:
        assert str(err).strip()
        return
    assert p.status == "infeasible" and p.message.strip() and p.slots == () and p.totals is None


@pytest.mark.parametrize("change", [
    dict(slot_h=0.0), dict(slot_h=-1.0), dict(distribution_eff=0.0), dict(distribution_eff=-0.5), dict(boiler_eff=0.0),
    dict(boiler_eff=-0.5), dict(tank_capacity_kwh_th=-1.0),
    dict(eligible_kwh_th=(float("nan"), 600.0, 600.0, 600.0)), dict(price_rs_per_kwh=(float("nan"), 1.0, 1.0, 9.0)),
    dict(eligible_kwh_th=(float("inf"), 600.0, 600.0, 600.0)), dict(eligible_kwh_th=(-1.0, 600.0, 600.0, 600.0)),
    dict(eligible_kwh_th=(), boiler_only_kwh_th=(), recovered_kwh_th=(), price_rs_per_kwh=(), base_kva=()),
    dict(base_kva=(10.0, 10.0, 10.0)), dict(eligible_kwh_th=(600.0,) * 3), dict(recovered_kwh_th=(0.0,) * 3),
    dict(boiler_only_kwh_th=(0.0,) * 5),
], ids=lambda c: next(iter(c)) + "=" + str(next(iter(c.values())))[:20])
def test_nonsense_input_is_never_planned_as_if_it_were_fine(change):
    # Units and shape guards: a zero or negative slot length, an efficiency of zero, a NaN or an inf, a series of the wrong length.
    for strategy in STRATEGIES:
        _refused_or_infeasible(strategy, tiny(**change))


@pytest.mark.parametrize("change", [dict(pf=0.0), dict(pf=-0.8), dict(pf=1.5), dict(contract_kva=-1.0),
                                    dict(base_kva=(-5.0, 10.0, 10.0, 10.0))], ids=lambda c: next(iter(c)) + "=" + str(next(iter(c.values()))))
def test_nonsense_electrical_input_is_never_planned_as_if_it_were_fine(change):
    # pf must be in (0, 1]: kVAh = kWh / pf (SPEC §1). Contract negative and negative base load are not physical.
    # Baseline (a) is left out: it does not use pf, and a bad pf alone is not what makes it infeasible. Its contract rule is
    # tested in the "baseline (a) and the contract demand" section below.
    for strategy in (dispatch.solve, dispatch.baseline_run_on_demand):
        _refused_or_infeasible(strategy, tiny(**change))


def test_negative_tank_loss_is_refused_and_zero_loss_is_accepted():
    # L140: loss_per_slot in [0, 1). Zero is a lossless tank; a negative loss would create heat from nothing (invariant 2).
    assert dispatch.solve(tiny(tank_loss_per_slot=0.0)).status == "optimal"
    _refused_or_infeasible(dispatch.solve, tiny(tank_loss_per_slot=-0.01))


# ------------------------------------------------------------------ never an unmet or moved demand (invariant 3), whatever the prices
def test_prices_never_move_or_drop_demand_slot_by_slot():
    # Invariant 3 / L138: for 3 very different price vectors the plan restates the same demand and delivers it in the same slot.
    for prices in ((1.0, 1.0, 1.0, 9.0), (9.0, 1.0, 1.0, 1.0), (0.01, 50.0, 0.01, 50.0)):
        day = tiny(price_rs_per_kwh=prices, boiler_only_kwh_th=(10.0, 20.0, 30.0, 40.0), recovered_kwh_th=(5.0, 0.0, 5.0, 0.0))
        for p in _all_three(day):
            for s in p.slots:
                need = s.demand_eligible_kw_th - s.recovered_kw_th + s.demand_boiler_only_kw_th
                got = s.hp_to_process_kw_th + s.tank_to_process_kw_th + s.boiler_kw_th
                assert got == pytest.approx(need, abs=1e-4)
                assert s.demand_eligible_kw_th == pytest.approx(day.eligible_kwh_th[s.slot] / day.slot_h)
            _validate(day, p)


# ------------------------------------------------------------------ build_input: tariff (§1), boiler price (§2), tank (§4), config
def test_build_input_prices_follow_the_spec_windows(plant, tariff, plan, ref_day):
    # SPEC §1: price = energy_rs_per_kvah / pf x multiplier; normal 00:00-09:00 x1.00, solar 09:00-17:00 x0.80, peak 17:00-24:00 x1.20
    # (annual average). Slot s starts at minute 15 s: slot 35 (08:45) normal, 36 (09:00) solar, 67 (16:45) solar, 68 (17:00) peak.
    day_inp = dispatch.build_input(plant, tariff, ref_day, plan.recovered_gj_per_day)
    for s in range(96):
        minute = 15 * s
        multiplier = 1.00 if minute < 540 else 0.80 if minute < 1020 else 1.20
        want = (tariff.energy_rs_per_kvah * multiplier + tariff.wheeling_rs_per_kvah) / plant.pf      # wheeling flat (D47)
        assert day_inp.price_rs_per_kwh[s] == pytest.approx(want, rel=1e-9), s


def test_build_input_flat_tariff_gives_one_price(plant, flat_tariff, plan, ref_day):
    # SPEC §1 with a single window at multiplier 1: every slot energy_rs_per_kvah / pf. The test tariff states no wheeling.
    day_inp = dispatch.build_input(plant, flat_tariff, ref_day, plan.recovered_gj_per_day)
    assert set(round(x, 9) for x in day_inp.price_rs_per_kwh) == {round(flat_tariff.energy_rs_per_kvah / plant.pf, 9)}


def test_build_input_boiler_price_follows_spec_section_2(plant, tariff, plan, ref_day):
    # SPEC §2: coal_rs_per_gj_fuel = coal_rs_per_kg / (gcv x 4.1868 / 1000) x 1000 ; useful = fuel / (eta_boiler x eta_dist), after
    # fixes (L137 "boiler at the after-fixes efficiency"); per kWh_th: / 277.78.
    day_inp = dispatch.build_input(plant, tariff, ref_day, plan.recovered_gj_per_day)
    fuel_rs_per_gj = plant.coal_rs_per_kg / (plant.coal_gcv_kcal_per_kg * 4.1868 / 1000) * 1000
    expected = fuel_rs_per_gj / (plant.boiler_eff_after_fixes * plant.distribution_eff_after_fixes) / SPEC_KWH_PER_GJ
    assert day_inp.boiler_rs_per_kwh_th == pytest.approx(expected, rel=1e-9)
    assert day_inp.boiler_eff == pytest.approx(plant.boiler_eff_after_fixes * plant.distribution_eff_after_fixes)
    assert day_inp.distribution_eff == pytest.approx(plant.distribution_eff_after_fixes)


def test_build_input_tank_loss_per_slot_follows_spec_section_4(plant, tariff, plan, ref_day):
    # SPEC §4: loss_per_slot = 1 - (1 - loss_per_day)^(1/96); capacity = volume x 1.163 x dT.
    day_inp = dispatch.build_input(plant, tariff, ref_day, plan.recovered_gj_per_day)
    assert day_inp.tank_loss_per_slot == pytest.approx(1 - (1 - plant.tank_loss_per_day) ** (1 / 96), rel=1e-9)
    assert day_inp.tank_capacity_kwh_th == pytest.approx(plant.tank_m3 * 1.163 * plant.tank_delta_t_k, rel=1e-9)
    assert (1 - day_inp.tank_loss_per_slot) ** 96 == pytest.approx(1 - plant.tank_loss_per_day, rel=1e-9)   # 96 slots lose loss_per_day


def test_build_input_copies_plant_limits_from_config(plant, tariff, plan, ref_day):
    # L141: limits are the plant's: heat pump kW_th, contract kVA, pf, COP (SPEC §3 fixed-COP fallback), 15-minute slots.
    day_inp = dispatch.build_input(plant, tariff, ref_day, plan.recovered_gj_per_day)
    assert (day_inp.hp_kw_th_max, day_inp.contract_kva, day_inp.pf, day_inp.cop) == (
        plant.hp_kw_th_max, plant.contract_kva, plant.pf, plant.hp_cop)
    assert day_inp.slot_h == 0.25 and day_inp.n_slots == 96
    assert (day_inp.fuel_ef_t_per_gj, day_inp.grid_ef_t_per_mwh) == (plant.fuel_ef_t_per_gj, plant.grid_ef_t_per_mwh)
    assert (day_inp.boiler_rated_kw_th, day_inp.boiler_min_turndown_frac) == (plant.boiler_rated_kw_th, plant.boiler_min_turndown_frac)


def test_build_input_passes_the_compiled_demand_through_unchanged(ref_day, inp):
    # Invariant 3: the dispatcher input is E1's demand, not an adjusted copy.
    assert inp.eligible_kwh_th == tuple(s.eligible_kwh_th for s in ref_day.slots)
    assert inp.boiler_only_kwh_th == tuple(s.boiler_only_kwh_th for s in ref_day.slots)


def test_non_recipe_heat_is_the_spec_per_slot_share(plant, tariff, ref_day):
    # L147-148 (D30): non_recipe_kwh_th = non_recipe_heat_gj_per_day x 277.78 / 96 per slot; zero heat -> zero.
    day_inp = dispatch.build_input(plant, tariff, ref_day, 0.0)
    assert day_inp.non_recipe_kwh_th == (pytest.approx(plant.non_recipe_heat_gj_per_day * SPEC_KWH_PER_GJ / 96),) * 96
    none = dispatch.build_input(dataclasses.replace(plant, non_recipe_heat_gj_per_day=0.0), tariff, ref_day, 0.0)
    assert all(x == 0 for x in none.non_recipe_kwh_th)


def test_non_recipe_heat_is_boiler_only_and_adds_the_same_rupees_to_every_strategy():
    # L147-148: 10 kWh_th per slot x 4 slots x boiler 2 per kWh_th = 80 added to plan, (a) and (b) alike; shown as 10 / 6 kW_th.
    base, extra = tiny(), tiny(non_recipe_kwh_th=(10.0,) * 4)
    for strategy in STRATEGIES:
        assert strategy(extra).totals.cost_rs - strategy(base).totals.cost_rs == pytest.approx(80.0, abs=0.05)
    assert [s.demand_non_recipe_kw_th for s in dispatch.solve(extra).slots] == [pytest.approx(10 / 6)] * 4


def test_base_kva_profile_follows_its_docstring_formula(plant):
    # kWh_day = plant_kwh_per_kg_fabric x kg_fabric ; kW in hour h = kWh_day x share_h ; kVA = kW / pf. 4 slots per hour at 96 slots.
    shape = (0.10,) + (0.90 / 23,) * 23
    custom = dataclasses.replace(plant, base_load_shape=shape)
    kwh_day = plant.plant_kwh_per_kg_fabric * plant.fabric_t_per_day * 1000
    profile = dispatch.base_kva_profile(custom, 96)
    assert len(profile) == 96
    for s in range(96):
        assert profile[s] == pytest.approx(kwh_day * shape[s // 4] / plant.pf, rel=1e-9), s


# ------------------------------------------------------------------ recovered_profile (D18)
def test_recovered_profile_boundary_exactly_the_whole_demand():
    # min(1, recovered_day / sum eligible) = 1 when equal: recovery equals eligible in every slot. Zero recovery -> zeros.
    assert dispatch.recovered_profile([100, 300, 0], 400) == pytest.approx((100, 300, 0))
    assert dispatch.recovered_profile([100, 300, 0], 0) == (0, 0, 0)


@settings(max_examples=60, deadline=None, suppress_health_check=list(HealthCheck))
@given(eligible=st.lists(st.floats(0, 1000, allow_nan=False), min_size=1, max_size=12), day=st.floats(0, 8000, allow_nan=False))
def test_recovered_profile_properties(eligible, day):
    # D18: proportional share, never above the slot's eligible demand, total = min(day, sum eligible), surplus not banked.
    out = dispatch.recovered_profile(eligible, day)
    total = sum(eligible)
    assert len(out) == len(eligible)
    assert all(0 <= r <= e + 1e-9 for r, e in zip(out, eligible))
    assert sum(out) == pytest.approx(min(day, total), abs=1e-6, rel=1e-9)
    if 0 < day < total:
        assert all(r == pytest.approx(e * day / total, rel=1e-9, abs=1e-9) for r, e in zip(out, eligible))


# ------------------------------------------------------------------ diff_plans (demo step 4)
@pytest.mark.parametrize("field", ["hp_kw_th", "tank_to_process_kw_th", "boiler_kw_th"])
def test_diff_lists_only_slots_that_moved_by_more_than_the_threshold(field):
    # docstring: "moved by more than threshold_kw": exactly 1.0 kW is not listed, 1.5 is, a 0.5 threshold lists the 1.0.
    base = dispatch.solve(tiny())
    put = lambda plan_, value: dataclasses.replace(plan_, slots=tuple(
        dataclasses.replace(s, **{field: value}) if s.slot == 1 else s for s in plan_.slots))
    old = put(base, 100.0)
    assert dispatch.diff_plans(old, put(base, 101.0)).changed_slots == ()
    assert dispatch.diff_plans(old, put(base, 101.5)).changed_slots == (1,)
    assert dispatch.diff_plans(old, put(base, 101.0), threshold_kw=0.5).changed_slots == (1,)
    assert dispatch.diff_plans(old, old).changed_slots == ()


def test_diff_between_baseline_b_and_plan_moves_rupees_only():
    # Invariant 2: plan (1200) against (b) (3600) on tiny: cost -2400, fuel 0 - 0 = 0, electricity 1200 - 1200 = 0 kWh.
    p, b = dispatch.solve(tiny()), dispatch.baseline_run_on_demand(tiny())
    d = dispatch.diff_plans(b, p)
    assert d.cost_rs == pytest.approx(-2400.0, abs=0.1)
    assert d.fuel_gj == pytest.approx(0.0, abs=1e-6)
    assert d.hp_elec_kwh == pytest.approx(0.0, abs=0.05)
    assert len(d.changed_slots) > 0


# ------------------------------------------------------------------ determinism and the no-crash promise (L177)
def test_tiny_day_is_deterministic():
    assert dispatch.solve(tiny()) == dispatch.solve(tiny())


def test_infeasible_plan_has_the_documented_shape_when_the_contract_is_below_the_base_load():
    # types.DispatchPlan: infeasible -> no slots, no totals, a message. Contract below the base load in every slot.
    # Baseline (a) is included since the decision of 24 Nov: a baseline that breaks the contract demand is a bug.
    day = tiny(contract_kva=5.0)
    for strategy in STRATEGIES:
        p = strategy(day)
        assert p.status == "infeasible" and p.slots == () and p.totals is None and p.message.strip()
        _validate(day, p)


# ================================================================ property tests on random tiny days (hypothesis)
@st.composite
def tiny_days(draw):
    """A random 4-slot day. Whole-number demands and one-decimal prices keep the cases readable when one fails."""
    n = 4
    ints = lambda lo, hi: st.lists(st.integers(lo, hi), min_size=n, max_size=n)
    eligible = [float(x) for x in draw(ints(0, 1000))]
    fractions = draw(st.lists(st.integers(0, 10), min_size=n, max_size=n))
    return dict(
        eligible_kwh_th=tuple(eligible),
        boiler_only_kwh_th=tuple(float(x) for x in draw(ints(0, 500))),
        recovered_kwh_th=tuple(e * f / 10 for e, f in zip(eligible, fractions)),
        price_rs_per_kwh=tuple(x / 10 for x in draw(ints(1, 200))),
        cop=draw(st.integers(4, 10)) / 2,
        hp_kw_th_max=float(draw(st.integers(0, 300))),
        tank_capacity_kwh_th=float(draw(st.integers(0, 2000))),
        tank_loss_per_slot=draw(st.integers(0, 20)) / 100,
        boiler_rs_per_kwh_th=draw(st.integers(5, 80)) / 10,
    )


PROPERTY = settings(max_examples=40, deadline=None, suppress_health_check=list(HealthCheck))
PROPERTY_SLOW = settings(max_examples=20, deadline=None, suppress_health_check=list(HealthCheck))


def _within(a, b):
    """a <= b up to the solver and tie-break slack (D29: 0.01% of cost; plus a few paise)."""
    return a <= b + 0.5 + 2e-4 * abs(b)


@PROPERTY
@example(dict(  # found by hypothesis: LP noise of -3.2e-6 kWh_th in the end-of-day tank state on a 121 kWh_th tank
    eligible_kwh_th=(0.0, 0.0, 0.0, 166.0), boiler_only_kwh_th=(0.0, 0.0, 0.0, 0.0), recovered_kwh_th=(0.0, 0.0, 0.0, 0.0),
    price_rs_per_kwh=(0.1, 0.1, 0.1, 0.1), cop=2.0, hp_kw_th_max=8.0, tank_capacity_kwh_th=121.0, tank_loss_per_slot=0.02,
    boiler_rs_per_kwh_th=0.5))
@given(tiny_days())
def test_property_plan_is_valid_conserves_heat_and_never_loses_to_a_baseline(fields):
    # L137, L138, L175-176. served = sum(eligible - recovered + boiler_only). Heat made = heat delivered + tank loss.
    day = tiny(**fields)
    p, a, b = _all_three(day)
    served = sum(day.eligible_kwh_th) - sum(day.recovered_kwh_th) + sum(day.boiler_only_kwh_th)
    for plan_ in (p, a, b):
        assert plan_.status == "optimal"
        _validate(day, plan_)
        assert plan_.totals.hp_heat_kwh_th + plan_.totals.boiler_heat_kwh_th == pytest.approx(
            served + plan_.totals.tank_loss_kwh_th, abs=1e-2, rel=1e-6)
        assert plan_.totals.tank_loss_kwh_th >= -1e-9
    assert a.totals.tank_loss_kwh_th == 0 and b.totals.tank_loss_kwh_th == 0
    assert _within(p.totals.cost_rs, a.totals.cost_rs) and _within(p.totals.cost_rs, b.totals.cost_rs)
    # lower bound from L137: every net eligible kWh_th costs at least min(boiler, cheapest price / COP); boiler-only costs the boiler
    cheapest = min(day.boiler_rs_per_kwh_th, min(day.price_rs_per_kwh) / day.cop)
    floor = (sum(day.eligible_kwh_th) - sum(day.recovered_kwh_th)) * cheapest + sum(day.boiler_only_kwh_th) * day.boiler_rs_per_kwh_th
    assert p.totals.cost_rs >= floor - 0.5 - 1e-6 * abs(floor)


@PROPERTY
@given(tiny_days(), st.lists(st.integers(1, 200), min_size=4, max_size=4))
def test_property_the_tariff_moves_rupees_and_timing_never_the_heat_delivered(fields, other_prices):
    # Invariant 2 (metamorphic, PLAN §1: "same demand in => same fuel + heat-pump heat out, whatever the tariff"), in the unit-safe
    # form: delivered heat per slot is the same under any tariff, and heat made - tank loss is the same. With a loss-free tank
    # the heat made itself (boiler heat + heat-pump heat, both kWh_th) is identical. Fuel GJ and heat-pump kWh_e are not added.
    day_a = tiny(**fields)
    day_b = dataclasses.replace(day_a, price_rs_per_kwh=tuple(x / 10 for x in other_prices))
    day_a0, day_b0 = (dataclasses.replace(d, tank_loss_per_slot=0.0) for d in (day_a, day_b))
    for d1, d2, lossless in ((day_a, day_b, False), (day_a0, day_b0, True)):
        p1, p2 = dispatch.solve(d1), dispatch.solve(d2)
        for s1, s2 in zip(p1.slots, p2.slots):
            delivered1 = s1.hp_to_process_kw_th + s1.tank_to_process_kw_th + s1.boiler_kw_th
            delivered2 = s2.hp_to_process_kw_th + s2.tank_to_process_kw_th + s2.boiler_kw_th
            assert delivered1 == pytest.approx(delivered2, abs=1e-3)
        made1 = p1.totals.hp_heat_kwh_th + p1.totals.boiler_heat_kwh_th
        made2 = p2.totals.hp_heat_kwh_th + p2.totals.boiler_heat_kwh_th
        assert made1 - p1.totals.tank_loss_kwh_th == pytest.approx(made2 - p2.totals.tank_loss_kwh_th, abs=1e-2, rel=1e-6)
        if lossless:
            assert made1 == pytest.approx(made2, abs=1e-2, rel=1e-6)


@PROPERTY_SLOW
@given(tiny_days(), st.integers(1, 5))
def test_property_dearer_inputs_never_lower_the_cost_and_bigger_equipment_never_raises_it(fields, step):
    # Monotonicity of a minimisation LP. Dearer: electricity price, boiler price, tank loss. Bigger: tank, heat pump, contract.
    # Contract 40 kVA over a 10 kVA base leaves 30 kVA x pf 1 x COP, so the contract limit sometimes binds.
    day = tiny(**fields, contract_kva=40.0)
    base = dispatch.solve(day).totals.cost_rs
    dearer = [
        dataclasses.replace(day, price_rs_per_kwh=tuple(x + step for x in day.price_rs_per_kwh)),
        dataclasses.replace(day, boiler_rs_per_kwh_th=day.boiler_rs_per_kwh_th + step),
        dataclasses.replace(day, tank_loss_per_slot=min(0.5, day.tank_loss_per_slot + step / 20)),
    ]
    bigger = [
        dataclasses.replace(day, tank_capacity_kwh_th=day.tank_capacity_kwh_th + 100 * step),
        dataclasses.replace(day, hp_kw_th_max=day.hp_kw_th_max + 10 * step),
        dataclasses.replace(day, contract_kva=day.contract_kva + 10 * step),
    ]
    for d in dearer:
        assert _within(base, dispatch.solve(d).totals.cost_rs)
    for d in bigger:
        assert _within(dispatch.solve(d).totals.cost_rs, base)


@PROPERTY
@given(tiny_days(), st.integers(11, 60))
def test_property_a_contract_cap_never_lets_plant_kva_exceed_the_contract(fields, headroom_kva):
    # L141: existing + p / pf <= contract, whatever the demand. Base 10 kVA; contract = 10 + headroom; pf 0.8.
    day = tiny(**fields, contract_kva=10.0 + headroom_kva, pf=0.8)
    for plan_ in (dispatch.solve(day), dispatch.baseline_run_on_demand(day)):
        assert plan_.status == "optimal"
        assert all(s.plant_kva <= day.contract_kva * (1 + 1e-6) + 1e-9 for s in plan_.slots)
        _validate(day, plan_)


# ---------------------------------------------------------------- an idle tank reads empty (user decision 26 Nov, D45)
@pytest.mark.parametrize("loss", [0.0, 0.01], ids=["loss-free", "lossy"])
def test_no_heat_pump_leaves_the_tank_empty_in_every_slot(loss):
    """With nothing flowing a loss-free cyclic tank could sit at any constant level; the plan must report 0, as baseline (a)."""
    day = tiny(hp_kw_th_max=0.0, tank_loss_per_slot=loss)
    p, a = dispatch.solve(day), dispatch.baseline_no_heat_pump(day)
    assert p.status == "optimal"
    for sp, sa in zip(p.slots, a.slots):
        assert sp.tank_soc_kwh_th == pytest.approx(0.0, abs=1e-6) and sa.tank_soc_kwh_th == 0.0
        assert sp.hp_to_tank_kw_th == pytest.approx(0.0, abs=1e-6)
        assert sp.tank_to_process_kw_th == pytest.approx(0.0, abs=1e-6)


def test_the_idle_tank_counterexample_from_the_property_tests_reads_empty():
    """The exact day hypothesis found: the solver used to report 100 kWh_th in every slot with no heat pump."""
    day = tiny(eligible_kwh_th=(0.0, 0.0, 0.0, 1.0, 279.0), boiler_only_kwh_th=(0.0,) * 5,
               recovered_kwh_th=(0.0, 0.0, 0.0, 0.0, 69.75), price_rs_per_kwh=(1.0,) * 5, base_kva=(0.0,) * 5, slot_h=1.0,
               hp_kw_th_max=0.0, tank_capacity_kwh_th=100.0, contract_kva=0.0)
    p = dispatch.solve(day)
    assert p.status == "optimal"
    assert [s.tank_soc_kwh_th for s in p.slots] == pytest.approx([0.0] * 5, abs=1e-6)


def test_a_tank_that_is_never_worth_using_reads_empty():
    """Electricity dearer than coal in every slot: the heat pump stays off and the tank holds nothing."""
    p = dispatch.solve(tiny(price_rs_per_kwh=(9.0,) * 4))
    assert p.totals.hp_heat_kwh_th == pytest.approx(0.0, abs=1e-6)
    assert max(s.tank_soc_kwh_th for s in p.slots) == pytest.approx(0.0, abs=1e-6)


def test_a_used_tank_is_run_down_to_empty_not_left_holding_a_constant(inp, solved):
    """The cyclic day has no reason to carry heat it never draws: the lowest level over the day is 0."""
    for plan_ in (dispatch.solve(tiny()), solved):
        assert max(s.tank_soc_kwh_th for s in plan_.slots) > 1.0
        assert min(s.tank_soc_kwh_th for s in plan_.slots) == pytest.approx(0.0, abs=1e-3)


# =====================================================================================================================
# Demand charge (SPEC §1 and §8, D47).  billed_kva = max(MD over the counted slots, floor);  charged per day at a rate per kVA.
# tiny(): 4 slots of 6 h, base 10 kVA, pf 1, COP 2, so q kWh_th in a slot adds q / 2 / 6 = q / 12 kVA. Demand 600 kWh_th a slot,
# which is +50 kVA. Electricity 1, 1, 1, 9 per kWh, boiler 2 per kWh_th: one kWh_th from the heat pump saves 1.5 in slots 0-2
# and loses 2.5 in slot 3. Raising MD by 1 kVA buys 12 kWh_th in each counted slot that runs.
# =====================================================================================================================
def _demand_day(**overrides) -> DispatchInput:
    return tiny(**{"tank_capacity_kwh_th": 0.0, "demand_rs_per_kva_day": 100.0, **overrides})


def test_night_heat_pump_use_adds_no_demand_cost():
    """Slot 0 is outside the demand window. At 100 per kVA a day, raising MD saves at most 2 slots x 12 x 1.5 = 36, so the heat
    pump runs at night only. Cost = night electricity 300 + three boiler slots 3600 + demand on the plant's own 10 kVA 1000."""
    inp = _demand_day(md_slots=(False, True, True, True))
    p, none = dispatch.solve(inp), dispatch.baseline_no_heat_pump(inp)
    assert p.slots[0].hp_kw_th == pytest.approx(100)                      # 600 kWh_th over 6 h
    assert [s.hp_kw_th for s in p.slots[1:]] == pytest.approx([0, 0, 0], abs=1e-6)
    assert p.slots[0].plant_kva == pytest.approx(60)                      # the night peak is real, it is just not billed
    assert p.totals.md_kva == pytest.approx(10) and p.totals.billed_kva == pytest.approx(10)
    assert p.totals.demand_charge_rs == pytest.approx(none.totals.demand_charge_rs) == pytest.approx(1000)
    assert p.totals.cost_rs == pytest.approx(300 + 3600 + 1000)
    assert p.totals.peak_kva == pytest.approx(60)


def test_heat_pump_use_under_the_floor_adds_no_demand_cost():
    """Floor 60 kVA: slots 0-2 can take all 600 kWh_th (60 kVA) for nothing extra. The no-heat-pump day pays the same floor."""
    inp = _demand_day(billing_floor_kva=60.0)
    p, none = dispatch.solve(inp), dispatch.baseline_no_heat_pump(inp)
    assert [s.hp_kw_th for s in p.slots] == pytest.approx([100, 100, 100, 0], abs=1e-6)
    assert p.totals.billed_kva == pytest.approx(60) and none.totals.billed_kva == pytest.approx(60)
    assert none.totals.md_kva == pytest.approx(10)
    assert p.totals.demand_charge_rs == pytest.approx(none.totals.demand_charge_rs) == pytest.approx(6000)
    assert p.totals.cost_rs == pytest.approx(900 + 1200 + 6000)


@pytest.mark.parametrize("rate, billed", [(50.0, 60.0), (60.0, 35.0), (100.0, 35.0)])
def test_above_the_floor_the_demand_charge_is_paid_at_the_rate(rate, billed):
    """Floor 35 kVA: 300 kWh_th a slot is free. One kVA more saves 3 slots x 12 x 1.5 = 54, so a rate of 50 buys all of it
    (60 kVA) and a rate of 60 or 100 stops at the floor."""
    p = dispatch.solve(_demand_day(billing_floor_kva=35.0, demand_rs_per_kva_day=rate))
    assert p.totals.billed_kva == pytest.approx(billed)
    assert p.totals.demand_charge_rs == pytest.approx(rate * billed)
    assert [s.hp_kw_th for s in p.slots[:3]] == pytest.approx([(billed - 10) * 2] * 3, abs=1e-5)


def test_baselines_are_billed_by_the_same_rule():
    """Run on demand follows demand in all four slots: 60 kVA. No heat pump: its own 10 kVA, billed at the 35 kVA floor."""
    inp = _demand_day(billing_floor_kva=35.0)
    none, on_demand = dispatch.baseline_no_heat_pump(inp), dispatch.baseline_run_on_demand(inp)
    assert (none.totals.md_kva, none.totals.billed_kva) == pytest.approx((10, 35))
    assert none.totals.cost_rs == pytest.approx(4800 + 3500)
    assert (on_demand.totals.md_kva, on_demand.totals.billed_kva) == pytest.approx((60, 60))
    assert on_demand.totals.cost_rs == pytest.approx((900 + 2700) + 6000)
    assert dispatch.solve(inp).totals.cost_rs <= min(none.totals.cost_rs, on_demand.totals.cost_rs) + 1e-3


def test_the_night_slot_does_not_count_for_the_baselines_either():
    inp = _demand_day(md_slots=(False, True, True, True), eligible_kwh_th=(900.0, 600.0, 600.0, 600.0))
    p = dispatch.baseline_run_on_demand(inp)
    assert p.totals.peak_kva == pytest.approx(85) and p.totals.md_kva == pytest.approx(60)


def test_billed_demand_is_the_larger_of_the_recorded_peak_and_the_floor():
    for floor in (0.0, 20.0, 75.0):
        inp = _demand_day(billing_floor_kva=floor, demand_rs_per_kva_day=2.0, md_slots=(False, True, True, True))
        for p in _all_three(inp):
            md = max(s.plant_kva for s in p.slots[1:])
            assert p.totals.md_kva == pytest.approx(md)
            assert p.totals.billed_kva == pytest.approx(max(md, floor))
            assert p.totals.demand_charge_rs == pytest.approx(2.0 * max(md, floor))
            assert p.totals.cost_rs == pytest.approx(
                p.totals.fuel_cost_rs + p.totals.electricity_cost_rs + p.totals.demand_charge_rs)


def test_maximum_demand_never_exceeds_the_contract_demand():
    """Contract 40 kVA leaves 30 for the heat pump in every slot, night included."""
    inp = _demand_day(contract_kva=40.0, billing_floor_kva=30.0, demand_rs_per_kva_day=0.5, md_slots=(False, True, True, True),
                      tank_capacity_kwh_th=1000.0)
    for p in _all_three(inp):
        assert max(s.plant_kva for s in p.slots) <= 40 + 1e-6
        assert p.totals.md_kva <= 40 + 1e-6


def test_no_demand_charge_leaves_the_plan_as_it_was():
    assert dispatch.solve(tiny()).totals.demand_charge_rs == 0
    assert dispatch.solve(tiny()).totals.cost_rs == pytest.approx(1200, abs=0.1)


def test_an_idle_heat_pump_blames_the_demand_charge_when_energy_alone_would_pay():
    p = dispatch.solve(_demand_day(demand_rs_per_kva_day=10_000.0))
    assert p.totals.hp_elec_kwh == pytest.approx(0, abs=1e-6)
    assert "does not run" in p.message and "demand charge" in p.message


def test_the_billed_demand_is_named_when_it_holds_the_heat_pump_down():
    p = dispatch.solve(_demand_day(billing_floor_kva=35.0))
    assert "Billed demand (35 kVA) limits the heat pump in 3 slots" in p.binding


def test_diff_keeps_the_demand_charge_separate():
    old = dispatch.solve(_demand_day(billing_floor_kva=35.0))
    new = dispatch.solve(_demand_day(billing_floor_kva=60.0))
    d = dispatch.diff_plans(old, new)
    assert d.demand_charge_rs == pytest.approx(100.0 * (60 - 35))
    assert d.cost_rs == pytest.approx(new.totals.cost_rs - old.totals.cost_rs)


@pytest.mark.parametrize("change, message", [
    (dict(demand_rs_per_kva_day=-1.0), "negative"), (dict(billing_floor_kva=-1.0), "negative"),
    (dict(demand_rs_per_kva_day=float("nan")), "finite"), (dict(md_slots=(True, True)), "md_slots"),
])
def test_bad_demand_inputs_are_refused(change, message):
    with pytest.raises(ValueError, match=message):
        dispatch.solve(tiny(**change))


def test_build_input_takes_the_demand_rule_from_config(plant, tariff, plan, ref_day):
    """650 per kVA a month over 365/12 days; 06:00-22:00 is slots 24-87; floor 75 % of the contract demand (D47)."""
    day_inp = dispatch.build_input(plant, tariff, ref_day, plan.recovered_gj_per_day)
    assert day_inp.demand_rs_per_kva_day == pytest.approx(650 / (365 / 12), rel=1e-6)
    assert day_inp.md_slots == tuple(24 <= s < 88 for s in range(96))
    assert day_inp.billing_floor_kva == pytest.approx(0.75 * plant.contract_kva)
    bare = dispatch.build_input(plant, tariff_mod.energy_only(tariff), ref_day, plan.recovered_gj_per_day)
    assert bare.demand_rs_per_kva_day == 0


def test_reference_day_stays_under_the_floor_where_the_heat_pump_would_not_pay_for_more(inp, solved):
    """Reference day: each extra kVA in the demand window costs 21.4 a day and saves less, so the plan stops at the floor."""
    assert solved.totals.md_kva == pytest.approx(inp.billing_floor_kva, rel=1e-6)
    none = dispatch.baseline_no_heat_pump(inp)
    assert solved.totals.demand_charge_rs == pytest.approx(none.totals.demand_charge_rs)
    assert dispatch.baseline_run_on_demand(inp).totals.demand_charge_rs > none.totals.demand_charge_rs
    _validate(inp, solved)


# ------------------------------------------------------------------ review of D47: the sentences give the right reason
def _billed(plan):
    return [b for b in plan.binding if b.startswith("Billed demand")]


def test_the_billed_demand_is_not_named_when_it_limits_nothing():
    """Rate 50: the plan buys all 60 kVA and serves every counted slot in full, so no slot could use more."""
    p = dispatch.solve(_demand_day(billing_floor_kva=35.0, demand_rs_per_kva_day=50.0))
    assert [s.boiler_eligible_kw_th for s in p.slots[:3]] == pytest.approx([0, 0, 0], abs=1e-6)
    assert _billed(p) == []


@pytest.mark.parametrize("inp", [tiny(contract_kva=10.0), _demand_day(contract_kva=10.0)])
def test_an_idle_heat_pump_with_no_room_under_the_contract_says_so(inp):
    p = dispatch.solve(inp)
    assert p.totals.hp_elec_kwh == pytest.approx(0, abs=1e-6)
    assert "does not run" in p.message and "contract demand leaves no room" in p.message


def test_a_cheap_slot_with_no_demand_does_not_blame_the_demand_charge():
    """Slot 0 is cheap but wants no heat; every slot that wants heat costs more than the boiler. No tank to carry it over."""
    p = dispatch.solve(_demand_day(eligible_kwh_th=(0.0, 600.0, 600.0, 600.0), price_rs_per_kwh=(1.0, 9.0, 9.0, 9.0),
                                   demand_rs_per_kva_day=1.0))
    assert p.totals.hp_elec_kwh == pytest.approx(0, abs=1e-6)
    assert "boiler heat is cheaper" in p.message and "demand charge" not in p.message


def test_diff_of_a_billed_plan_with_itself_moves_no_demand_charge():
    p = dispatch.solve(_demand_day(billing_floor_kva=35.0))
    assert dispatch.diff_plans(p, p).demand_charge_rs == 0


def test_demand_figures_carry_no_solver_noise(solved, inp):
    """The solver returns 187.499994 for a 187.5 kVA floor; printed whole, that reads 187 beside a billed 188."""
    assert solved.totals.md_kva == solved.totals.peak_kva == solved.totals.billed_kva == inp.billing_floor_kva == 187.5
    assert max(s.plant_kva for s in solved.slots) == 187.5
