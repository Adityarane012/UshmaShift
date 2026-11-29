"""E5 dispatcher: property and metamorphic tests (SPEC 8, D19, D26, D28-D30, D44; PLAN 1 "conservation laws", PLAN phase 2 edge cases).

Written from the SPEC, types.py and the pydoc signatures only; the module body was not read.

What this file adds to test_dispatch.py (which already has a 4-slot, 6-hour-slot, pf 1, flat-base `tiny_days` generator):
  * a wider generator: 2-8 slots, slot length 0.25 / 1 / 6 h, power factor 0.7-1, a base load that varies by slot, contracts
    from "no headroom at all" to "never binds", tank loss from 0, non-recipe heat, boiler rating and turndown;
  * the conservation laws written out directly (no helper from the module and not only through the plan validator);
  * relations that were not yet tested: tank-size chain, contract chain, COP, coal price, price scaling, demand scaling,
    cyclic rotation, additive boiler-only heat, flat tariff, closed form with no tank.
Values are rounded to 2 decimals so that a counterexample stays readable. Every expected number is typed from the SPEC or is a
closed form of the SPEC stated in the test; none is read from the code under test.

Tolerances, and why:
  * CBC reports about seven significant digits (D29) and the module rebuilds each slot so the heat balance holds; flows are
    compared with 1e-6 x (1 + largest kW in the day). The existing reference-day test uses 1e-4 for "no charge and discharge at
    once"; here the relative bound is used for every flow.
  * Costs between two solves are compared with the D29 tie-breaker slack (the module adds 1e-5 rs per kWh_th terms that may move
    a plan by less than 0.01%; PLAN says 1e-6, D29 says 1e-5: either is far inside the slack): a <= b + 0.5 + 2e-4 |b|.
"""
import dataclasses
import itertools
import math

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from test_dispatch import _validate            # the independent validator, applied to every generated plan
from ushma import dispatch
from ushma.types import DispatchInput, DispatchPlan, DispatchSlot, DispatchTotals, PlanDiff

# ----------------------------------------------------------------------------------------------- settings
# One shared object (no register_profile: that would change the profile of every other test module).
# deadline 10 s per example; derandomize + print_blob so a failure reproduces; database=None so nothing is written outside
# engine/tests. 50 examples because every example solves several LPs.
DISPATCH = settings(deadline=10_000, max_examples=50, derandomize=True, print_blob=True, database=None,
                    suppress_health_check=list(HealthCheck))
# A few tests use no solver (closed-form baselines, status rule on infeasible days): they may run more examples.
CLOSED_FORM = settings(deadline=10_000, max_examples=200, derandomize=True, print_blob=True, database=None,
                       suppress_health_check=list(HealthCheck))

KWH_PER_GJ_SPEC = 277.78          # SPEC header: GJ = 277.78 kWh
STRATEGY_NAMES = {"dispatch": dispatch.solve, "no_heat_pump": dispatch.baseline_no_heat_pump,
                  "run_on_demand": dispatch.baseline_run_on_demand}
REL = 1e-6                         # flow tolerance, relative to the day's largest kW


# ----------------------------------------------------------------------------------------------- generator
def _f(lo: float, hi: float):
    """Bounded float, no NaN/inf/subnormal, rounded to 2 decimals."""
    return st.floats(lo, hi, allow_nan=False, allow_infinity=False, allow_subnormal=False).map(lambda x: round(x, 2))


_TEMPLATE = DispatchInput(
    eligible_kwh_th=(0.0,), boiler_only_kwh_th=(0.0,), recovered_kwh_th=(0.0,), price_rs_per_kwh=(1.0,), base_kva=(0.0,),
    slot_h=1.0, cop=3.0, hp_kw_th_max=100.0, tank_capacity_kwh_th=100.0, tank_loss_per_slot=0.0, contract_kva=1000.0, pf=1.0,
    boiler_rs_per_kwh_th=2.0, boiler_eff=0.6, distribution_eff=0.9, boiler_rated_kw_th=1e9, boiler_min_turndown_frac=0.0,
    fuel_ef_t_per_gj=0.09, grid_ef_t_per_mwh=0.7, non_recipe_kwh_th=())


@st.composite
def days(draw, *, lossless: bool = False, max_slots: int = 8):
    """A valid day (plant load never above the contract): every plan must be 'optimal'."""
    n = draw(st.integers(2, max_slots))
    h = draw(st.sampled_from([0.25, 1.0, 6.0]))
    lst = lambda lo, hi: tuple(draw(st.lists(_f(lo, hi), min_size=n, max_size=n)))
    eligible_kw, boiler_only_kw = lst(0, 500), lst(0, 200)
    share = lst(0, 1)                                         # recovered share of the eligible heat (never above it)
    base = lst(0, 100)
    headroom = draw(st.one_of(st.just(0.0), _f(0.5, 40), _f(40, 600), _f(40, 600)))        # 0: no room at all; 40-600: rarely binds
    non_recipe_kw = draw(st.one_of(st.just(None), _f(0, 100)))
    prices = lst(0.5, 8)
    if draw(st.booleans()):                                   # a time-of-day shape: cheap first, dear last (the tank's reason to exist)
        dear_from = draw(st.integers(1, n - 1))
        low, high = draw(_f(0.5, 2)), draw(_f(5, 8))
        prices = tuple(low if i < dear_from else high for i in range(n))
    return dataclasses.replace(
        _TEMPLATE,
        eligible_kwh_th=tuple(round(k * h, 6) for k in eligible_kw),
        boiler_only_kwh_th=tuple(round(k * h, 6) for k in boiler_only_kw),
        recovered_kwh_th=tuple(round(k * h * s, 6) for k, s in zip(eligible_kw, share)),
        non_recipe_kwh_th=() if non_recipe_kw is None else (round(non_recipe_kw * h, 6),) * n,
        price_rs_per_kwh=prices, base_kva=base, slot_h=h,
        cop=draw(_f(2, 5)), pf=draw(_f(0.7, 1.0)),
        hp_kw_th_max=draw(st.one_of(st.just(0.0), _f(50, 600), _f(50, 600), _f(50, 600))),
        tank_capacity_kwh_th=draw(st.one_of(st.just(0.0), _f(100, 3000), _f(100, 3000), _f(100, 3000))),
        tank_loss_per_slot=0.0 if lossless else draw(st.one_of(st.just(0.0), _f(0, 0.1))),
        contract_kva=max(base) + headroom,
        boiler_rs_per_kwh_th=draw(_f(1.5, 8)), boiler_eff=draw(_f(0.3, 0.9)), distribution_eff=draw(_f(0.7, 1.0)),
        boiler_rated_kw_th=draw(st.sampled_from([1e9, 800.0])), boiler_min_turndown_frac=draw(_f(0, 0.3)),
        fuel_ef_t_per_gj=draw(_f(0.05, 0.15)), grid_ef_t_per_mwh=draw(_f(0.5, 1.0)))


# ----------------------------------------------------------------------------------------------- helpers
def _kw_scale(day: DispatchInput) -> float:
    h = day.slot_h
    heat = [max(day.eligible_kwh_th), max(day.boiler_only_kwh_th), max(day.non_recipe_kwh_th or (0.0,))]
    return 1.0 + max(max(heat) / h, day.hp_kw_th_max)


def _net_need_kwh(day):
    return [e - r for e, r in zip(day.eligible_kwh_th, day.recovered_kwh_th)]


def _served_kwh(day) -> float:
    """What the day must deliver, typed from SPEC 8: eligible - recovered, plus boiler-only, plus non-recipe heat."""
    return sum(_net_need_kwh(day)) + sum(day.boiler_only_kwh_th) + sum(day.non_recipe_kwh_th)


def _limit_kw_th(day, t: int) -> float:
    """SPEC 8: q_t <= min(hp size, (contract - base_t) x pf x COP), here per hour (kW_th)."""
    return min(day.hp_kw_th_max, max(0.0, (day.contract_kva - day.base_kva[t]) * day.pf * day.cop))


def _leq(a: float, b: float) -> bool:
    """a <= b up to solver and tie-break slack (D29)."""
    return a <= b + 0.5 + 2e-4 * abs(b)


def _same_cost(a: float, b: float) -> bool:
    return _leq(a, b) and _leq(b, a)


def _solve_ok(day: DispatchInput) -> DispatchPlan:
    p = dispatch.solve(day)
    assert p.status == "optimal", p.message
    return p


def _check_flows(day: DispatchInput, p: DispatchPlan) -> None:
    """The conservation laws, written out slot by slot (PLAN 1; SPEC 8 heat balance, tank, limits)."""
    h, n = day.slot_h, day.n_slots
    tol = REL * _kw_scale(day)
    assert p.status == "optimal" and len(p.slots) == n and p.totals is not None
    keep = 1.0 - day.tank_loss_per_slot
    for t, s in enumerate(p.slots):
        assert s.slot == t
        q, ch, dis, b_el = s.hp_kw_th, s.hp_to_tank_kw_th, s.tank_to_process_kw_th, s.boiler_eligible_kw_th
        # demand is the input, untouched: nothing moved, nothing unmet (invariant 3)
        assert s.demand_eligible_kw_th == pytest.approx(day.eligible_kwh_th[t] / h, abs=tol)
        assert s.recovered_kw_th == pytest.approx(day.recovered_kwh_th[t] / h, abs=tol)
        assert s.demand_boiler_only_kw_th == pytest.approx(day.boiler_only_kwh_th[t] / h, abs=tol)
        assert s.boiler_only_kw_th == pytest.approx(day.boiler_only_kwh_th[t] / h, abs=tol)
        if day.non_recipe_kwh_th:
            assert s.demand_non_recipe_kw_th == pytest.approx(day.non_recipe_kwh_th[t] / h, abs=tol)
        else:
            assert s.demand_non_recipe_kw_th == pytest.approx(0.0, abs=tol)
        assert s.price_rs_per_kwh == day.price_rs_per_kwh[t]
        # per slot: eligible - recovered = (q - ch) + dis + boiler_eligible, every flow >= 0
        assert s.demand_eligible_kw_th - s.recovered_kw_th == pytest.approx((q - ch) + dis + b_el, abs=tol)
        for flow in (q, ch, dis, b_el, s.hp_to_process_kw_th, s.hp_kw_e, s.boiler_kw_th):
            assert flow >= -tol
        assert q == pytest.approx(s.hp_to_process_kw_th + ch, abs=tol)
        assert s.hp_to_process_kw_th == pytest.approx(q - ch, abs=tol)
        # the slot's whole demand: hp + tank + boiler (docstring of DispatchSlot.demand_total_kw_th)
        assert s.demand_total_kw_th == pytest.approx(s.hp_to_process_kw_th + dis + s.boiler_kw_th, abs=tol)
        assert s.boiler_kw_th == pytest.approx(b_el + s.boiler_only_kw_th + s.demand_non_recipe_kw_th, abs=tol)
        assert s.boiler_output_kw_th == pytest.approx(s.boiler_kw_th / day.distribution_eff, abs=tol)
        # heat-pump limits: q <= min(size, contract headroom x pf x COP); electric power = q / COP; kVA = base + p / pf
        assert q <= _limit_kw_th(day, t) + tol
        assert s.hp_kw_e == pytest.approx(q / day.cop, abs=tol)
        assert s.plant_kva == pytest.approx(day.base_kva[t] + s.hp_kw_e / day.pf, abs=tol)
        assert s.plant_kva <= day.contract_kva + tol                       # whenever the plan is optimal
        # no simultaneous charge and discharge (PLAN edge case; relative bound, see module docstring)
        assert min(ch, dis) <= tol
        # tank: 0 <= soc <= capacity, soc[t+1] = soc[t] (1 - loss) + (ch - dis) dt, cyclic soc_0 = soc_96
        assert -tol * h <= s.tank_soc_kwh_th <= day.tank_capacity_kwh_th + tol * h
        nxt = p.slots[(t + 1) % n].tank_soc_kwh_th
        assert nxt == pytest.approx(keep * s.tank_soc_kwh_th + (ch - dis) * h, abs=2 * tol * h)


def _check_totals(day: DispatchInput, p: DispatchPlan) -> None:
    """Totals equal slot sums, with the SPEC factors (SPEC 2, 3, 8; invariant 2: three separate figures)."""
    h = day.slot_h
    tol = REL * _kw_scale(day) * h * day.n_slots
    t = p.totals
    hp_heat = sum(s.hp_kw_th for s in p.slots) * h
    boiler_heat = sum(s.boiler_kw_th for s in p.slots) * h
    elec = sum(s.hp_kw_e for s in p.slots) * h
    assert t.hp_heat_kwh_th == pytest.approx(hp_heat, abs=tol)
    assert t.boiler_heat_kwh_th == pytest.approx(boiler_heat, abs=tol)
    assert t.hp_elec_kwh == pytest.approx(elec, abs=tol)
    assert t.hp_elec_kwh == pytest.approx(t.hp_heat_kwh_th / day.cop, abs=tol)
    assert t.recovered_kwh_th == pytest.approx(sum(s.recovered_kw_th for s in p.slots) * h, abs=tol)
    # rupees: electricity = sum price x kWh_e ; fuel = coal rs per useful kWh_th x boiler kWh_th ; total = the two
    assert t.electricity_cost_rs == pytest.approx(sum(s.price_rs_per_kwh * s.hp_kw_e for s in p.slots) * h, abs=tol * 15)
    assert t.fuel_cost_rs == pytest.approx(day.boiler_rs_per_kwh_th * boiler_heat, abs=tol * 8)
    assert t.cost_rs == pytest.approx(t.fuel_cost_rs + t.electricity_cost_rs + t.demand_charge_rs, abs=tol * 23)
    # fuel GJ = useful boiler kWh_th / (boiler x distribution eff) / 277.78 (SPEC 2); CO2 at the two factors (types.py)
    assert t.fuel_gj == pytest.approx(boiler_heat / day.boiler_eff / KWH_PER_GJ_SPEC, abs=tol)
    assert t.co2_t == pytest.approx(t.fuel_gj * day.fuel_ef_t_per_gj + t.hp_elec_kwh * day.grid_ef_t_per_mwh / 1000, abs=tol)
    assert t.peak_kva == pytest.approx(max(s.plant_kva for s in p.slots), abs=REL * _kw_scale(day))
    assert t.peak_boiler_output_kw_th == pytest.approx(max(s.boiler_output_kw_th for s in p.slots), abs=REL * _kw_scale(day))
    # tank loss: loss x soc each slot (SPEC 4), and heat made = heat delivered + loss
    loss = sum(day.tank_loss_per_slot * s.tank_soc_kwh_th for s in p.slots)
    assert t.tank_loss_kwh_th == pytest.approx(loss, abs=tol)
    assert t.tank_loss_kwh_th >= -tol
    assert t.hp_heat_kwh_th + t.boiler_heat_kwh_th == pytest.approx(_served_kwh(day) + t.tank_loss_kwh_th, abs=tol)
    # invariant 3: delivered + recovered = total demand (nothing unmet; delivered excludes the heat lost in the tank)
    delivered = sum(s.hp_to_process_kw_th + s.tank_to_process_kw_th + s.boiler_kw_th for s in p.slots) * h
    assert delivered + t.recovered_kwh_th == pytest.approx(
        sum(day.eligible_kwh_th) + sum(day.boiler_only_kwh_th) + sum(day.non_recipe_kwh_th), abs=tol)


# ================================================================================ conservation properties
@DISPATCH
@given(days())
def test_property_every_strategy_conserves_heat_and_respects_every_limit(day):
    """Conservation law (PLAN 1, SPEC 8): for the plan and both baselines, on every valid day, each slot balances, tank is
    cyclic and within 0 and capacity, q is within min(size, contract limit), kVA within the contract, no simultaneous
    charge and discharge, totals equal slot sums, and the independent validator agrees."""
    plans = {name: fn(day) for name, fn in STRATEGY_NAMES.items()}
    for name, p in plans.items():
        assert p.strategy == name
        _check_flows(day, p)
        _check_totals(day, p)
        _validate(day, p)
    a, b = plans["no_heat_pump"], plans["run_on_demand"]
    assert a.totals.tank_loss_kwh_th == 0 and b.totals.tank_loss_kwh_th == 0
    assert all(s.tank_soc_kwh_th == 0 and s.hp_to_tank_kw_th == 0 for s in a.slots + b.slots)


@DISPATCH
@given(days())
def test_property_plan_never_costs_more_than_baseline_a_or_b(day):
    """Metamorphic relation 8: the plan never loses (SPEC 8 'E5 must beat both'; here: never worse, within the D29 slack)."""
    p, a, b = _solve_ok(day), dispatch.baseline_no_heat_pump(day), dispatch.baseline_run_on_demand(day)
    assert _leq(p.totals.cost_rs, a.totals.cost_rs), (p.totals.cost_rs, a.totals.cost_rs)
    assert _leq(p.totals.cost_rs, b.totals.cost_rs), (p.totals.cost_rs, b.totals.cost_rs)


@CLOSED_FORM
@given(days())
def test_property_baselines_have_a_closed_form(day):
    """SPEC 8 baselines, no solver involved. (a): boiler serves everything left after recovery, cost = coal rs x heat.
    (b): q_t = min(eligible_t - recovered_t, heat-pump limit_t) with the limit of SPEC 8; the boiler covers the rest."""
    h = day.slot_h
    beta = day.boiler_rs_per_kwh_th
    a, b = dispatch.baseline_no_heat_pump(day), dispatch.baseline_run_on_demand(day)
    assert a.status == b.status == "optimal"
    assert a.totals.cost_rs == pytest.approx(beta * _served_kwh(day), rel=1e-9, abs=1e-6)
    assert a.totals.hp_heat_kwh_th == 0 and a.totals.hp_elec_kwh == 0 and a.totals.electricity_cost_rs == 0
    q_kwh = [min(need, _limit_kw_th(day, t) * h) for t, need in enumerate(_net_need_kwh(day))]
    for s, q in zip(b.slots, q_kwh):
        assert s.hp_kw_th * h == pytest.approx(q, rel=1e-9, abs=1e-6)
    expect = sum(q * p / day.cop for q, p in zip(q_kwh, day.price_rs_per_kwh)) + beta * (_served_kwh(day) - sum(q_kwh))
    assert b.totals.cost_rs == pytest.approx(expect, rel=1e-9, abs=1e-6)


# ================================================================================ D44: infeasible exactly when base > contract
@st.composite
def _contract_days(draw):
    n = draw(st.integers(1, 8))
    base = draw(st.lists(_f(0, 100), min_size=n, max_size=n))
    contract = draw(_f(0, 100))
    day = dataclasses.replace(
        _TEMPLATE, eligible_kwh_th=(50.0,) * n, boiler_only_kwh_th=(10.0,) * n, recovered_kwh_th=(5.0,) * n,
        price_rs_per_kwh=(2.0,) * n, base_kva=tuple(base), contract_kva=contract, pf=draw(_f(0.7, 1.0)),
        slot_h=draw(st.sampled_from([0.25, 1.0, 6.0])))
    return day


@DISPATCH
@given(_contract_days())
def test_property_status_is_infeasible_exactly_when_the_plants_own_load_exceeds_the_contract(day):
    """D44, all three strategies: infeasible (no slots, no totals, a message naming the contract demand) if and only if
    some slot's base_kva exceeds contract_kva; otherwise optimal. Within 1e-6 of the contract is a tolerance question that
    the existing boundary tests answer, so it is skipped here. Wider than the existing 4-slot, pf-1 property."""
    assume(all(abs(b - day.contract_kva) > 1e-6 for b in day.base_kva))
    over = any(b > day.contract_kva for b in day.base_kva)
    for name, fn in STRATEGY_NAMES.items():
        p = fn(day)
        assert (p.status == "infeasible") == over, name
        if over:
            assert p.slots == () and p.totals is None and "Contract demand" in p.message, name
        else:
            assert p.status == "optimal" and p.totals is not None and len(p.slots) == day.n_slots, name


# ================================================================================ metamorphic relations
@DISPATCH
@given(days(), st.lists(_f(0.5, 15), min_size=8, max_size=8))
def test_metamorphic_1_any_tariff_delivers_the_same_heat(day, other):
    """Relation 1 (invariant 2, PLAN 1): the same demand under any tariff delivers the same heat in every slot. Heat made
    (hp heat + boiler heat) equals served heat plus the tank loss, so with a loss-free tank it is identical under both tariffs;
    with a lossy tank only 'made minus loss' is. Only rupees and timing move."""
    other_day = dataclasses.replace(day, price_rs_per_kwh=tuple(other[:day.n_slots]))
    p1, p2 = _solve_ok(day), _solve_ok(other_day)
    tol = REL * _kw_scale(day)
    for s1, s2 in zip(p1.slots, p2.slots):
        d1 = s1.hp_to_process_kw_th + s1.tank_to_process_kw_th + s1.boiler_kw_th
        d2 = s2.hp_to_process_kw_th + s2.tank_to_process_kw_th + s2.boiler_kw_th
        assert d1 == pytest.approx(d2, abs=tol)
    made = lambda p: p.totals.hp_heat_kwh_th + p.totals.boiler_heat_kwh_th
    big = tol * day.slot_h * day.n_slots
    assert made(p1) - p1.totals.tank_loss_kwh_th == pytest.approx(made(p2) - p2.totals.tank_loss_kwh_th, abs=big)
    if day.tank_loss_per_slot == 0.0:
        assert made(p1) == pytest.approx(made(p2), abs=big)


@st.composite
def _flat_cheap_days(draw):
    """Flat price, heat-pump heat clearly cheaper than coal (price / COP <= 0.8 x boiler), heat pump and contract ample."""
    day = draw(days(max_slots=6))
    ratio = draw(_f(0.2, 0.8))
    price = round(ratio * day.boiler_rs_per_kwh_th * day.cop, 4)
    assume(price > 0)
    need_kw = max(n / day.slot_h for n in _net_need_kwh(day))
    return dataclasses.replace(day, price_rs_per_kwh=(price,) * day.n_slots, hp_kw_th_max=need_kw + 1.0,
                               contract_kva=max(day.base_kva) + 1e6)


@DISPATCH
@given(_flat_cheap_days())
def test_metamorphic_2_flat_tariff_with_an_ample_heat_pump_has_no_time_shift_value(day):
    """Relation 2 (PLAN edge case 'Flat tariff'): with one price all day, price / COP clearly below the coal price, and a heat
    pump and contract that cover every slot's net eligible demand, the plan is baseline (b) to 0.1 % and the time-shift value
    (b minus plan) is about 0. The tariff, not the tank, creates the value. (With a SMALL heat pump the tank still gains, by
    capacity: test_dispatch has that case, so the row of the PLAN table is true only with the three preconditions above.)
    With a lossy tank the plan also never charges it (charging only adds loss)."""
    p, b = _solve_ok(day), dispatch.baseline_run_on_demand(day)
    cost_p, cost_b = p.totals.cost_rs, b.totals.cost_rs
    assert cost_p <= cost_b + 0.5 + 1e-3 * abs(cost_b)
    assert cost_b - cost_p <= 0.5 + 1e-3 * abs(cost_b)          # time-shift value ~ 0
    if day.tank_loss_per_slot >= 0.01:
        assert sum(s.hp_to_tank_kw_th for s in p.slots) * day.slot_h <= 1e-3 * (1 + sum(day.eligible_kwh_th))


@st.composite
def _flat_dear_days(draw):
    """Flat price with price / COP at least 1.2 x the coal price: the heat pump is never worth running."""
    day = draw(days(max_slots=6))
    ratio = draw(_f(1.2, 3.0))
    return dataclasses.replace(day, price_rs_per_kwh=(round(ratio * day.boiler_rs_per_kwh_th * day.cop, 4),) * day.n_slots)


@DISPATCH
@given(_flat_dear_days())
def test_metamorphic_2b_flat_tariff_dearer_than_coal_keeps_the_heat_pump_off(day):
    """Mirror of relation 2: heat-pump heat dearer than coal heat in every slot, so the plan is baseline (a)
    (PLAN: 'Coal at 5 rs/kg: heat pump never runs'). Storage only adds loss."""
    p, a = _solve_ok(day), dispatch.baseline_no_heat_pump(day)
    assert p.totals.hp_heat_kwh_th <= 1e-4 * (1 + _served_kwh(day))
    assert _same_cost(p.totals.cost_rs, a.totals.cost_rs)


@DISPATCH
@given(days(), st.sampled_from([0.0, 1.0, 7.0, 40.0, 500.0, 2000.0]))
def test_metamorphic_3a_tank_cost_is_non_increasing_in_tank_size(day, extra_kwh_th):
    """Relation 3: a bigger tank never costs more (any plan for the small tank is a plan for the big one). Chain
    0 <= capacity <= capacity + extra <= capacity + 2 extra + 100 kWh_th; the zero-capacity plan is never better than any."""
    sizes = [0.0, day.tank_capacity_kwh_th, day.tank_capacity_kwh_th + extra_kwh_th,
             day.tank_capacity_kwh_th + 2 * extra_kwh_th + 100.0]
    costs = [_solve_ok(dataclasses.replace(day, tank_capacity_kwh_th=c)).totals.cost_rs for c in sorted(set(sizes))]
    for smaller, bigger in zip(costs, costs[1:]):
        assert _leq(bigger, smaller), costs


@DISPATCH
@given(days())
def test_metamorphic_3b_no_heat_pump_is_baseline_a_exactly(day):
    """Relation 3 (PLAN 'Heat pump capacity 0 -> plan equals baseline (a) exactly'), as a property: hp size 0 means the heat pump
    never runs, no tank flow, and every slot's boiler heat and the cost equal baseline (a)."""
    none = dataclasses.replace(day, hp_kw_th_max=0.0)
    p, a = _solve_ok(none), dispatch.baseline_no_heat_pump(none)
    assert p.totals.cost_rs == pytest.approx(a.totals.cost_rs, rel=1e-9, abs=1e-6)
    assert p.totals.hp_elec_kwh == 0 and p.totals.hp_heat_kwh_th == 0
    tol = REL * _kw_scale(none)
    for sp, sa in zip(p.slots, a.slots):
        assert sp.hp_kw_th == pytest.approx(0.0, abs=tol)
        assert sp.boiler_kw_th == pytest.approx(sa.boiler_kw_th, abs=tol)
        # no tank flows, and (D45) the tank reads empty, as in baseline (a): the PLAN row holds at slot level
        assert sp.hp_to_tank_kw_th == pytest.approx(0.0, abs=tol) and sp.tank_to_process_kw_th == pytest.approx(0.0, abs=tol)
        assert sp.tank_soc_kwh_th == pytest.approx(sa.tank_soc_kwh_th, abs=tol)


@DISPATCH
@given(days())
def test_metamorphic_3c_without_a_tank_each_slot_is_decided_alone(day):
    """Relation 3 / SPEC 8: with tank capacity 0 the day separates into slots. In each slot the heat pump serves
    min(net need, limit) when price / COP is below the coal price and nothing otherwise, so the cost is the closed form
    sum_t [x_t price_t / COP + (need_t - x_t) coal] + (boiler-only + non-recipe) x coal."""
    d0 = dataclasses.replace(day, tank_capacity_kwh_th=0.0)
    h, beta = d0.slot_h, d0.boiler_rs_per_kwh_th
    expect = (sum(d0.boiler_only_kwh_th) + sum(d0.non_recipe_kwh_th)) * beta
    for t, need in enumerate(_net_need_kwh(d0)):
        x = min(need, _limit_kw_th(d0, t) * h) if d0.price_rs_per_kwh[t] / d0.cop < beta else 0.0
        expect += x * d0.price_rs_per_kwh[t] / d0.cop + (need - x) * beta
    assert _same_cost(_solve_ok(d0).totals.cost_rs, expect)


@DISPATCH
@given(days(), st.sampled_from([0.0, 5.0, 20.0, 100.0, 1000.0]))
def test_metamorphic_4_relaxing_the_contract_never_raises_the_cost(day, extra_kva):
    """Relation 4: a larger contract keeps every old plan feasible, so cost is non-increasing along the chain
    contract <= contract + extra <= contract + 2 extra + 10. (Starts at the base-load peak, so the tightest case has no headroom.)"""
    chain = [max(day.base_kva), day.contract_kva, day.contract_kva + extra_kva, day.contract_kva + 2 * extra_kva + 10.0]
    costs = [_solve_ok(dataclasses.replace(day, contract_kva=c)).totals.cost_rs for c in sorted(set(chain))]
    for tighter, looser in zip(costs, costs[1:]):
        assert _leq(looser, tighter), costs


@DISPATCH
@given(days(), st.sampled_from([0.5, 1.0, 2.0, 5.0]))
def test_metamorphic_5_dearer_coal_never_raises_boiler_heat(day, step_rs_per_kwh_th):
    """Relation 5. Cost = f(x) + coal x (boiler heat g(x)) with f and the constraint set independent of the coal price, so for
    optimal plans at two coal prices coal2 > coal1: g2 <= g1 (add the two optimality inequalities). Hence the heat-pump heat
    that reaches the process (= served - boiler heat) never falls. The raw heat-pump heat made (which includes the tank charge)
    is only guaranteed not to fall when the tank is loss-free, so that stronger form is asserted only then.
    Step >= 0.5 rs per kWh_th keeps the solver's near-optimality slack small against it."""
    lo = _solve_ok(day)
    hi = _solve_ok(dataclasses.replace(day, boiler_rs_per_kwh_th=day.boiler_rs_per_kwh_th + step_rs_per_kwh_th))
    slack = 1e-5 * (1 + lo.totals.cost_rs) / step_rs_per_kwh_th + REL * _kw_scale(day) * day.slot_h * day.n_slots
    assert hi.totals.boiler_heat_kwh_th <= lo.totals.boiler_heat_kwh_th + slack
    if day.tank_loss_per_slot == 0.0:
        assert hi.totals.hp_heat_kwh_th >= lo.totals.hp_heat_kwh_th - slack


@DISPATCH
@given(days(lossless=True), st.sampled_from([0.5, 2.0, 4.0]))
def test_metamorphic_6_scaling_every_price_scales_rupees_and_leaves_the_plan(day, k):
    """Relation 6: multiply the electricity prices AND the coal price by k > 0 (scaling only one changes the decision). The
    objective scales by k, so the minimiser is the same: electricity cost, fuel cost and total scale by k, and heat-pump heat,
    boiler heat and fuel GJ are unchanged. The module's tie-breakers (D29: 1e-5 rs per kWh_th) are absolute, so after scaling
    their weight relative to the prices is 1/k: hence k in powers of two (exact floats), a loss-free tank, and `assume` that no
    slot is within 0.01 rs per kWh_th of a heat-pump-versus-coal tie (a tie lets either source serve the heat)."""
    beta = day.boiler_rs_per_kwh_th
    assume(all(abs(p / day.cop - beta) >= 0.01 for p in day.price_rs_per_kwh))
    assume(all(abs((p - q) / day.cop) >= 0.01 or p == q
               for p, q in itertools.combinations(day.price_rs_per_kwh, 2)))
    scaled = dataclasses.replace(day, price_rs_per_kwh=tuple(k * p for p in day.price_rs_per_kwh),
                                 boiler_rs_per_kwh_th=k * beta)
    p1, p2 = _solve_ok(day), _solve_ok(scaled)
    t1, t2 = p1.totals, p2.totals
    assert t2.cost_rs == pytest.approx(k * t1.cost_rs, rel=3e-4, abs=0.5 * k)
    assert t2.electricity_cost_rs == pytest.approx(k * t1.electricity_cost_rs, rel=1e-3, abs=0.5 * k)
    assert t2.fuel_cost_rs == pytest.approx(k * t1.fuel_cost_rs, rel=1e-3, abs=0.5 * k)
    scale = 1e-3
    for name in ("hp_heat_kwh_th", "boiler_heat_kwh_th", "fuel_gj", "hp_elec_kwh"):
        assert getattr(t2, name) == pytest.approx(getattr(t1, name), rel=scale, abs=0.05 * day.slot_h)


@DISPATCH
@given(days(), st.sampled_from([0.25, 1.0, 3.0]))
def test_metamorphic_7_a_better_cop_never_raises_the_cost(day, step):
    """Relation 7: raising COP leaves every old plan feasible (the contract limit q <= headroom x pf x COP only widens) and
    lowers the electricity per kWh_th, so the plan cost never rises. Nothing is asserted about heat-pump heat versus COP."""
    better = dataclasses.replace(day, cop=day.cop + step)
    assert _leq(_solve_ok(better).totals.cost_rs, _solve_ok(day).totals.cost_rs)


@st.composite
def _scaled_days(draw):
    """A day and a factor k, with a loss-free-or-not tank. All quantities that carry a size scale with k."""
    day = draw(days())
    k = draw(st.sampled_from([0.25, 0.5, 2.0, 3.0, 8.0]))
    return day, k


def _scale_day(day: DispatchInput, k: float) -> DispatchInput:
    """Demand x k with every limit scaled with it: eligible, boiler-only, recovered, non-recipe, heat-pump size, tank size,
    base load, contract and boiler rating. Prices, COP, pf, efficiencies, loss fraction stay."""
    mul = lambda xs: tuple(k * x for x in xs)
    return dataclasses.replace(
        day, eligible_kwh_th=mul(day.eligible_kwh_th), boiler_only_kwh_th=mul(day.boiler_only_kwh_th),
        recovered_kwh_th=mul(day.recovered_kwh_th), non_recipe_kwh_th=mul(day.non_recipe_kwh_th),
        hp_kw_th_max=k * day.hp_kw_th_max, tank_capacity_kwh_th=k * day.tank_capacity_kwh_th,
        base_kva=mul(day.base_kva), contract_kva=k * day.contract_kva, boiler_rated_kw_th=k * day.boiler_rated_kw_th)


@DISPATCH
@given(_scaled_days())
def test_metamorphic_9_scaling_demand_and_every_limit_scales_the_cost(args):
    """Relation 9 (exact): the LP is homogeneous of degree 1 in (demand, sizes). Scale demand, heat-pump size, tank size, base
    load and contract by k and keep prices, COP, pf and the loss fraction: cost scales by k, the status is unchanged. The
    tie-breakers are per kWh_th, so they scale with k too. Other totals are asserted in the next test, away from ties."""
    day, k = args
    p1, p2 = _solve_ok(day), _solve_ok(_scale_day(day, k))
    assert p2.totals.cost_rs == pytest.approx(k * p1.totals.cost_rs, rel=3e-4, abs=0.5 * k)
    for name in ("no_heat_pump", "run_on_demand"):                 # closed-form baselines: exact; the LP is compared above, with slack
        fn = STRATEGY_NAMES[name]
        assert fn(_scale_day(day, k)).totals.cost_rs == pytest.approx(k * fn(day).totals.cost_rs, rel=1e-9, abs=1e-6)


@DISPATCH
@given(days(lossless=True), st.sampled_from([0.5, 2.0, 4.0]))
def test_metamorphic_9b_scaling_demand_and_every_limit_scales_every_total(day, k):
    """Relation 9, every total: away from degenerate ties (no slot within 0.01 rs per kWh_th of a heat-pump-versus-coal tie),
    heat, kWh, GJ, t CO2 and the boiler-output peak scale by k, and so does peak kVA (base load and contract scale with it)."""
    beta = day.boiler_rs_per_kwh_th
    assume(all(abs(p / day.cop - beta) >= 0.01 for p in day.price_rs_per_kwh))
    assume(all(abs((p - q) / day.cop) >= 0.01 or p == q for p, q in itertools.combinations(day.price_rs_per_kwh, 2)))
    t1, t2 = _solve_ok(day).totals, _solve_ok(_scale_day(day, k)).totals
    for f in dataclasses.fields(DispatchTotals):
        a, b = getattr(t1, f.name), getattr(t2, f.name)
        assert b == pytest.approx(k * a, rel=1e-3, abs=0.05 * k * day.slot_h * (1 + day.n_slots)), f.name


def _rotate(xs, r):
    return tuple(xs[r:]) + tuple(xs[:r])


@DISPATCH
@given(days(), st.integers(1, 7))
def test_metamorphic_cyclic_day_rotation_does_not_change_the_cost(day, r):
    """SPEC 8 'soc_96 = soc_0' and PLAN 'Batch wrapped past midnight: solved as part of the cyclic day': starting the day r
    slots later (every per-slot input rotated together) is the same problem, so the cost is the same."""
    r %= day.n_slots
    rolled = dataclasses.replace(
        day, eligible_kwh_th=_rotate(day.eligible_kwh_th, r), boiler_only_kwh_th=_rotate(day.boiler_only_kwh_th, r),
        recovered_kwh_th=_rotate(day.recovered_kwh_th, r), price_rs_per_kwh=_rotate(day.price_rs_per_kwh, r),
        base_kva=_rotate(day.base_kva, r),
        non_recipe_kwh_th=_rotate(day.non_recipe_kwh_th, r) if day.non_recipe_kwh_th else ())
    assert _same_cost(_solve_ok(rolled).totals.cost_rs, _solve_ok(day).totals.cost_rs)
    assert dispatch.baseline_run_on_demand(rolled).totals.cost_rs == pytest.approx(
        dispatch.baseline_run_on_demand(day).totals.cost_rs, rel=1e-9, abs=1e-6)


@DISPATCH
@given(days(), st.lists(_f(0, 300), min_size=8, max_size=8))
def test_metamorphic_extra_boiler_only_heat_adds_exactly_its_coal_cost(day, extra_kwh_th):
    """SPEC 8 / D30: heat only the boiler can serve is a constant the boiler always serves. Adding delta kWh_th of it adds
    exactly coal rs x delta to the plan and to both baselines and moves no heat-pump decision."""
    extra = tuple(extra_kwh_th[:day.n_slots])
    more = dataclasses.replace(day, boiler_only_kwh_th=tuple(a + b for a, b in zip(day.boiler_only_kwh_th, extra)))
    added = sum(extra) * day.boiler_rs_per_kwh_th
    p0, p1 = _solve_ok(day), _solve_ok(more)
    assert _same_cost(p1.totals.cost_rs, p0.totals.cost_rs + added)
    assert dispatch.baseline_no_heat_pump(more).totals.cost_rs == pytest.approx(
        dispatch.baseline_no_heat_pump(day).totals.cost_rs + added, rel=1e-9, abs=1e-6)
    assert dispatch.baseline_run_on_demand(more).totals.cost_rs == pytest.approx(
        dispatch.baseline_run_on_demand(day).totals.cost_rs + added, rel=1e-9, abs=1e-6)


@st.composite
def _cheap_coal_days(draw):
    day = draw(days())
    ratio = draw(_f(0.2, 0.8))
    return dataclasses.replace(day, boiler_rs_per_kwh_th=round(ratio * min(day.price_rs_per_kwh) / day.cop, 4))


@DISPATCH
@given(_cheap_coal_days())
def test_metamorphic_coal_cheaper_than_every_heat_pump_kwh_keeps_the_heat_pump_off(day):
    """PLAN 'Coal at 5 rs/kg: heat pump never runs', as a property: coal at most 0.8 x (cheapest price / COP) in the day, so
    every kWh_th from the heat pump costs more than from the boiler in every slot; storing it only adds loss. Plan = baseline (a)."""
    assume(day.boiler_rs_per_kwh_th > 0)
    p = _solve_ok(day)
    assert p.totals.hp_heat_kwh_th <= 1e-4 * (1 + _served_kwh(day))
    assert _same_cost(p.totals.cost_rs, dispatch.baseline_no_heat_pump(day).totals.cost_rs)


@st.composite
def _dear_coal_ample_days(draw):
    day = draw(days(max_slots=6))
    ratio = draw(_f(1.25, 3.0))
    need_kw = max(n / day.slot_h for n in _net_need_kwh(day))
    return dataclasses.replace(day, boiler_rs_per_kwh_th=round(ratio * max(day.price_rs_per_kwh) / day.cop, 4),
                               hp_kw_th_max=need_kw + 1.0, contract_kva=max(day.base_kva) + 1e6)


@DISPATCH
@given(_dear_coal_ample_days())
def test_metamorphic_dear_coal_with_an_ample_heat_pump_leaves_the_boiler_nothing_to_do_on_eligible_heat(day):
    """PLAN 'Coal at 12 rs/kg: heat pump at capacity whenever eligible demand exists', for a heat pump that can cover every
    slot: coal at least 1.25 x the dearest price / COP means any boiler kWh on eligible demand can be replaced by direct heat
    pump heat in the same slot at lower cost, so boiler_eligible is 0 in every slot; the boiler serves only boiler-only heat
    and non-recipe heat. (No tank-size statement is made.)"""
    p = _solve_ok(day)
    tol = REL * _kw_scale(day)
    assert all(s.boiler_eligible_kw_th <= tol for s in p.slots)
    assert p.totals.boiler_heat_kwh_th == pytest.approx(
        sum(day.boiler_only_kwh_th) + sum(day.non_recipe_kwh_th), abs=tol * day.slot_h * day.n_slots)


@DISPATCH
@given(days())
def test_metamorphic_10_diff_keeps_rupees_fuel_and_electricity_apart(day):
    """Relation 10 (invariant 2), behaviour: diff_plans(old, new) returns three separate deltas equal to the differences of
    the matching totals (new minus old), and never one 'energy saved' figure."""
    old, new = dispatch.baseline_run_on_demand(day), _solve_ok(day)
    d = dispatch.diff_plans(old, new)
    assert isinstance(d, PlanDiff)
    assert d.cost_rs == pytest.approx(new.totals.cost_rs - old.totals.cost_rs, rel=1e-9, abs=1e-6)
    assert d.fuel_gj == pytest.approx(new.totals.fuel_gj - old.totals.fuel_gj, rel=1e-9, abs=1e-9)
    assert d.hp_elec_kwh == pytest.approx(new.totals.hp_elec_kwh - old.totals.hp_elec_kwh, rel=1e-9, abs=1e-9)
    assert all(0 <= t < day.n_slots for t in d.changed_slots)


# ================================================================================ relation 10: field names (no generator)
FORBIDDEN_SINGLE_FIGURE = ("saving", "saved", "energy", "total", "net", "combined", "primary", "mwh", "kwh_eq")


def test_metamorphic_10_totals_and_diff_carry_fuel_electricity_and_rupees_as_separate_fields():
    """Invariant 2: the report has fuel GJ, electricity kWh and rupees as separate fields with their own units, and no field
    named like one energy-saved figure (saving / saved / energy / total / net / combined)."""
    for cls in (DispatchTotals, PlanDiff):
        names = [f.name for f in dataclasses.fields(cls)]
        for n in names:
            assert not any(w in n for w in FORBIDDEN_SINGLE_FIGURE), f"{cls.__name__}.{n} reads like one summed figure"
        assert "cost_rs" in names and "fuel_gj" in names and "hp_elec_kwh" in names
    t = [f.name for f in dataclasses.fields(DispatchTotals)]
    assert [n for n in t if n.endswith("_gj")] == ["fuel_gj"]                      # one fuel figure, in GJ
    assert {n for n in t if n.endswith("_rs")} == {"cost_rs", "fuel_cost_rs", "electricity_cost_rs", "demand_charge_rs"}
    assert [n for n in t if n.endswith("_kwh")] == ["hp_elec_kwh"]                 # the only electric energy field
    for cls in (DispatchSlot,):
        assert not any(w in f.name for f in dataclasses.fields(cls) for w in ("saving", "saved", "energy"))


def test_helpers_pass_on_one_hand_worked_day():
    """Guard on the checkers themselves: _check_flows and _check_totals accept the SPEC 8 hand-worked 4-slot day (cost 1200)
    and see a tank in use, so they are not trivially true. (Coverage of the generator, measured once by hand over 150 days:
    heat pump used in 87, tank charged in 43, heat pump limited by the contract in 32, tank full in 15.)"""
    n = 4
    day = dataclasses.replace(
        _TEMPLATE, eligible_kwh_th=(600.0,) * n, boiler_only_kwh_th=(0.0,) * n, recovered_kwh_th=(0.0,) * n,
        price_rs_per_kwh=(1.0, 1.0, 1.0, 9.0), base_kva=(10.0,) * n, slot_h=6.0, cop=2.0, hp_kw_th_max=150.0,
        tank_capacity_kwh_th=1000.0, boiler_rs_per_kwh_th=2.0, contract_kva=1000.0)
    p = _solve_ok(day)
    _check_flows(day, p)
    _check_totals(day, p)
    assert p.totals.cost_rs == pytest.approx(1200.0, abs=0.1)                  # SPEC 8 by hand, as test_tiny_day_by_hand
    assert sum(s.hp_to_tank_kw_th for s in p.slots) > 0


# ================================================================================ the demand charge (SPEC 1 and 8, D47)
@settings(deadline=20_000, max_examples=40, derandomize=True, print_blob=True, database=None,
          suppress_health_check=list(HealthCheck))
@given(day=days(), rate=_f(0.01, 30), floor_over_base=_f(0, 300), first_counted=st.integers(0, 1))
def test_property_demand_charge_billing_and_optimality(day, rate, floor_over_base, first_counted):
    """Any day with a demand charge: billed = max(counted maximum, floor), the charge is rate x billed, no slot passes the
    contract, and the plan is never dearer than either baseline costed by the same rule."""
    counted = tuple((t >= first_counted) for t in range(day.n_slots))
    inp = dataclasses.replace(day, demand_rs_per_kva_day=rate, billing_floor_kva=max(day.base_kva) + floor_over_base,
                              md_slots=counted)
    plans = [dispatch.solve(inp), dispatch.baseline_no_heat_pump(inp), dispatch.baseline_run_on_demand(inp)]
    for p in plans:
        t = p.totals
        counted_max = max(s.plant_kva for s, on in zip(p.slots, counted) if on)
        assert t.md_kva == pytest.approx(counted_max)
        assert t.billed_kva == pytest.approx(max(counted_max, inp.billing_floor_kva))
        assert t.demand_charge_rs == pytest.approx(rate * t.billed_kva)
        assert max(s.plant_kva for s in p.slots) <= inp.contract_kva * (1 + 1e-6)
    slack = 1e-3 + 1e-6 * plans[1].totals.cost_rs
    assert plans[0].totals.cost_rs <= min(plans[1].totals.cost_rs, plans[2].totals.cost_rs) + slack


@settings(deadline=20_000, max_examples=25, derandomize=True, print_blob=True, database=None,
          suppress_health_check=list(HealthCheck))
@given(day=days(), rate=_f(0.01, 10), more=_f(0.1, 20))
def test_property_a_dearer_demand_charge_never_raises_the_maximum_demand(day, rate, more):
    low = dispatch.solve(dataclasses.replace(day, demand_rs_per_kva_day=rate))
    high = dispatch.solve(dataclasses.replace(day, demand_rs_per_kva_day=rate + more))
    scale = 1e-3 + 1e-5 * max(1.0, low.totals.md_kva)
    assert high.totals.md_kva <= low.totals.md_kva + scale
    assert high.totals.cost_rs >= low.totals.cost_rs - 1e-3 - 1e-6 * low.totals.cost_rs
