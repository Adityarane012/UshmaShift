"""E5 dispatcher — SPEC §8, D19, D26, D28. Edge cases from docs/PLAN.md phase 2.

`inp` is the reference day. Edge cases change one field of it with dataclasses.replace,
or use `tiny()` — a 4-slot day small enough to solve by hand.
"""
import dataclasses
import time

import pytest

from ushma import dispatch, recipes, simulate, storage, tariff as tariff_mod
from ushma.types import DispatchInput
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
    assert t.cost_rs == pytest.approx(t.fuel_cost_rs + t.electricity_cost_rs)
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
    a, b = dispatch.baseline_no_heat_pump(inp), dispatch.baseline_run_on_demand(inp)
    assert solved.totals.cost_rs < b.totals.cost_rs < a.totals.cost_rs


def test_all_strategies_serve_the_same_heat(inp, solved):
    """Same demand in, same heat out. Only timing, source and rupees differ."""
    delivered = lambda p: sum(s.hp_to_process_kw_th + s.tank_to_process_kw_th + s.boiler_kw_th for s in p.slots)
    a, b = dispatch.baseline_no_heat_pump(inp), dispatch.baseline_run_on_demand(inp)
    assert delivered(solved) == pytest.approx(delivered(a), rel=1e-7) == pytest.approx(delivered(b), rel=1e-7)


def test_storage_costs_energy_it_never_saves_any(inp, solved):
    """Invariant 2: against run-on-demand the plan uses MORE electricity, not less. The gain is rupees."""
    b = dispatch.baseline_run_on_demand(inp)
    assert solved.totals.tank_loss_kwh_th > 0
    assert solved.totals.hp_elec_kwh > b.totals.hp_elec_kwh
    assert solved.totals.cost_rs < b.totals.cost_rs


def test_plan_shape_on_reference_prices(inp, solved, tariff):
    """D26: always in solar hours, never in the evening peak, night is marginal."""
    window = lambda s: tariff_mod.window_at(tariff, s.slot * 15)
    solar = [s for s in solved.slots if window(s) == "solar"]
    peak = [s for s in solved.slots if window(s) == "peak"]
    assert all(s.hp_kw_th == pytest.approx(inp.hp_kw_th_max) for s in solar)
    assert all(s.hp_kw_th == pytest.approx(0, abs=1e-6) for s in peak)
    assert sum(s.tank_to_process_kw_th for s in peak) > 0              # the tank carries the evening
    assert any("Heat pump at full capacity" in b for b in solved.binding)


def test_tank_shaves_the_boiler_peak(inp, solved):
    assert solved.totals.peak_boiler_output_kw_th < 0.5 * dispatch.baseline_no_heat_pump(inp).totals.peak_boiler_output_kw_th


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
    p = dispatch.solve(dataclasses.replace(inp, tank_capacity_kwh_th=0.0))
    assert_physical(dataclasses.replace(inp, tank_capacity_kwh_th=0.0), p)
    assert all(s.hp_to_tank_kw_th == 0 and s.tank_to_process_kw_th == 0 and s.tank_soc_kwh_th == 0 for s in p.slots)
    for s in p.slots:
        need = s.demand_eligible_kw_th - s.recovered_kw_th
        cheaper = s.price_rs_per_kwh / inp.cop < inp.boiler_rs_per_kwh_th
        # CBC reports about seven significant digits, hence the tolerance
        assert s.hp_kw_th == pytest.approx(min(need, inp.hp_kw_th_max) if cheaper else 0.0, abs=1e-3)
    assert p.totals.cost_rs <= dispatch.baseline_run_on_demand(inp).totals.cost_rs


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
    """The night margin is thin (D26). Just below the flip the heat pump keeps to solar hours."""
    night = lambda p: sum(s.hp_kw_th for s in p.slots[:36])
    low = dispatch.solve(_at_coal_price(plant, tariff, plan, ref_day, 8.0))
    high = dispatch.solve(_at_coal_price(plant, tariff, plan, ref_day, 9.0))
    assert night(low) == pytest.approx(0, abs=1e-4) and night(high) > 0
    assert sum(s.hp_kw_th for s in low.slots[36:68]) > 0                 # still runs 09–17


def test_at_the_flip_price_the_answer_is_stable(plant, tariff, plan, ref_day):
    flip = _at_coal_price(plant, tariff, plan, ref_day, 8.613)
    assert dispatch.solve(flip) == dispatch.solve(flip)


def test_contract_demand_below_the_plants_own_load_is_infeasible_in_plain_words(inp):
    tight = dataclasses.replace(inp, contract_kva=40.0)
    p = dispatch.solve(tight)
    assert p.status == "infeasible" and p.slots == () and p.totals is None
    assert "Contract demand" in p.message and "96 slots (00:00–24:00)" in p.message
    assert dispatch.baseline_run_on_demand(tight).status == "infeasible"
    a = dispatch.baseline_no_heat_pump(tight)                            # no heat pump: nothing to schedule
    assert a.status == "optimal" and any("above the 40 kVA contract" in w for w in a.warnings)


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
    idle = dataclasses.replace(inp, eligible_kwh_th=(0.0,) * 96, boiler_only_kwh_th=(0.0,) * 96,
                               recovered_kwh_th=(0.0,) * 96, non_recipe_kwh_th=(0.0,) * 96)
    for strategy in STRATEGIES:
        p = strategy(idle)
        assert p.status == "optimal" and p.totals.cost_rs == pytest.approx(0, abs=1e-6)
        assert p.warnings == () and p.message == ""


def test_seasonal_prices_reach_the_dispatcher(plant, tariff, plan, ref_day, inp):
    season = tariff_mod.season_for_month(tariff, 11)
    winter = dispatch.build_input(plant, tariff, ref_day, plan.recovered_gj_per_day, season=season)
    assert season == "oct_mar"
    assert winter.price_rs_per_kwh[40] == pytest.approx(8.44 / 0.95 * 0.75)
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
    """The 'full capacity' count is every slot the heat pump sits at its size, despite solver rounding.
    Reference day: 59 slots, most of 00:00–17:00."""
    at_size = sum(1 for s in solved.slots if s.hp_kw_th >= inp.hp_kw_th_max * (1 - 1e-6))
    assert at_size == 59
    assert f"Heat pump at full capacity (645 kW_th) in {at_size} slots" in solved.binding


def test_below_the_night_flip_the_heat_pump_does_exactly_the_planners_job(plant, tariff, plan, ref_day):
    """At ₹8/kg coal the heat pump runs only 09–17 at full size: 645 kW_th × 8 h = the planner's 18.6 GJ.
    The two models agree when they make the same assumption about running hours (D18)."""
    p = dispatch.solve(_at_coal_price(plant, tariff, plan, ref_day, 8.0))
    assert p.totals.hp_heat_kwh_th / KWH_PER_GJ == pytest.approx(plan.hp_heat_gj_per_day, rel=0.002)
