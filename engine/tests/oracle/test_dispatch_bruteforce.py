"""Oracle for the E5 dispatcher: a hand-written brute force on 4-slot toy days, independent of the LP.

Written from SPEC section 8 (objective, heat balance, tank recursion, heat-pump limit, cyclic tank) with sections 1-4, and from
`ushma/types.py` (DispatchInput / DispatchPlan) only. The dispatcher's body was not read. Nothing here calls the LP to
produce an expected value; `dispatch.solve` is only the thing under test.

The brute force
---------------
Per slot t (slot_h hours, energies in kWh_th unless named otherwise):
    need_t   = eligible_t - recovered_t                                       (SPEC L138)
    limit_t  = min(hp_kw_th_max x slot_h, (contract_kva - base_kva_t) x pf x COP x slot_h)       (SPEC L141)
    q_t      = heat-pump heat, taken from a coarse grid {0, 25, 50, 75, 100 %} x limit_t
    soc_t    = tank state at the start of slot t, taken from a grid 0 .. capacity; soc_n = soc_0   (SPEC L140, cyclic)
    soc_{t+1} = soc_t (1 - loss) + ch_t - dis_t ;   0 <= soc <= capacity ;   ch_t <= q_t
    eligible - recovered = (q_t - ch_t) + dis_t + b_t        (heat pump to process + tank discharge + boiler)
Given q_t and the two neighbouring tank states, delta = soc_{t+1} - soc_t (1 - loss) = ch - dis, so the boiler share is forced:
    b_t = need_t - q_t + delta      and the slot is feasible iff  b_t >= 0  and  delta <= q_t  (choose ch = max(0, delta)).
Cost (SPEC L137): sum_t [ price_t / COP x q_t + boiler_rs_per_kwh_th x b_t ]  +  boiler_rs_per_kwh_th x (boiler-only + non-recipe).
The minimum over the grid is found by dynamic programming over (slot, tank level); it is exactly the minimum of the full
enumeration of grid plans (`test_dynamic_programme_equals_literal_enumeration` checks that on small grids).
Boiler-only and non-recipe heat (SPEC L139, L147-148) are served by the boiler in every plan: a constant, added to both sides.

Lower bound (valid for any feasible plan, so for the LP too): over the day the plan makes heat q_t (<= limit_t, price_t / COP per
kWh_th) and b_t (boiler); a closed cyclic tank only adds loss, so  sum q + sum b >= sum need.  The cheapest way to cover sum need under
those limits, ignoring timing, is a greedy fill from the cheapest slot while it is cheaper than the boiler.

Not tested here (see the report): the LP's own status when `hp_kw_th_max = 0` and contract < base load (SPEC literal reading
q <= negative number is infeasible; the engine may differ).
"""
from __future__ import annotations

import dataclasses
import functools
import itertools
import math
import random

import pytest

import validate_plan as vp
from ushma import dispatch
from ushma.types import DispatchInput, DispatchPlan

SEED = 20261124
N_CASES = 20
SLOTS = 4
SLOT_H = 6.0
Q_FRACTIONS_COARSE = (0.0, 0.25, 0.5, 0.75, 1.0)
SOC_STEPS_COARSE = 4
Q_FRACTIONS_FINE = tuple(k / 8 for k in range(9))
SOC_STEPS_FINE = 16
TOLERANCE_REL = 0.01          # "LP cost <= brute force + 1 %"; never loosened
EPS = 1e-9


# ====================================================================================================================
# the brute force
# ====================================================================================================================
def hp_limits_kwh_th(inp: DispatchInput) -> list[float]:
    """limit_t = min(hp_kw_th_max x slot_h, (contract_kva - base_kva_t) x pf x COP x slot_h)   [kWh_th per slot]; SPEC L141."""
    return [min(inp.hp_kw_th_max * inp.slot_h, (inp.contract_kva - base) * inp.pf * inp.cop * inp.slot_h)
            for base in inp.base_kva]


def need_kwh_th(inp: DispatchInput) -> list[float]:
    return [max(0.0, e - r) for e, r in zip(inp.eligible_kwh_th, inp.recovered_kwh_th)]


def boiler_constant_rs(inp: DispatchInput) -> float:
    """Boiler-only and non-recipe heat are served by the boiler in every plan (SPEC L139, L147-148)."""
    heat_kwh_th = sum(inp.boiler_only_kwh_th) + sum(inp.non_recipe_kwh_th)
    return inp.boiler_rs_per_kwh_th * heat_kwh_th


def soc_levels_kwh_th(inp: DispatchInput, steps: int) -> list[float]:
    cap = inp.tank_capacity_kwh_th
    return [cap * k / steps for k in range(steps + 1)] if cap > 0 else [0.0]


def _slot_cost_rs(inp, t, need, q_kwh_th, soc_now, soc_next):
    """Cost of one slot for a candidate, or None if the candidate breaks a constraint."""
    delta = soc_next - soc_now * (1.0 - inp.tank_loss_per_slot)        # ch - dis
    boiler = need[t] - q_kwh_th + delta                                 # forced by the heat balance
    if delta > q_kwh_th + EPS or boiler < -EPS:                         # ch <= q ; boiler >= 0
        return None
    return inp.price_rs_per_kwh[t] / inp.cop * q_kwh_th + inp.boiler_rs_per_kwh_th * max(boiler, 0.0)


def brute_force_cost_rs(inp: DispatchInput, q_fractions=Q_FRACTIONS_COARSE, soc_steps: int = SOC_STEPS_COARSE,
                        limits: list[float] | None = None) -> float | None:
    """Cheapest feasible plan on the grid, in rupees per day; None if no plan is feasible (a slot's heat-pump limit is negative).
    `limits` overrides the per-slot heat-pump limits (used to hold demand under a billed level)."""
    limits = hp_limits_kwh_th(inp) if limits is None else limits
    if any(limit < 0 for limit in limits):
        return None
    need = need_kwh_th(inp)
    levels = soc_levels_kwh_th(inp, soc_steps)
    best = math.inf
    for soc_start in levels:
        states = {soc_start: 0.0}
        for t in range(inp.n_slots):
            nxt: dict[float, float] = {}
            for soc_now, spent in states.items():
                for fraction in q_fractions:
                    q = fraction * limits[t]
                    for soc_next in levels:
                        c = _slot_cost_rs(inp, t, need, q, soc_now, soc_next)
                        if c is not None and spent + c < nxt.get(soc_next, math.inf):
                            nxt[soc_next] = spent + c
            states = nxt
        if soc_start in states:                                          # cyclic: soc_n = soc_0
            best = min(best, states[soc_start])
    return best + boiler_constant_rs(inp) if best < math.inf else None


def enumerate_cost_rs(inp: DispatchInput, q_fractions, soc_steps: int) -> float | None:
    """The same minimum by literal enumeration of every (q_0..q_{n-1}, soc_0..soc_{n-1}) grid plan. Slow; used on tiny grids."""
    limits = hp_limits_kwh_th(inp)
    if any(limit < 0 for limit in limits):
        return None
    need = need_kwh_th(inp)
    levels = soc_levels_kwh_th(inp, soc_steps)
    n = inp.n_slots
    best = math.inf
    for fractions in itertools.product(q_fractions, repeat=n):
        for socs in itertools.product(levels, repeat=n):
            total = 0.0
            for t in range(n):
                c = _slot_cost_rs(inp, t, need, fractions[t] * limits[t], socs[t], socs[(t + 1) % n])
                if c is None:
                    break
                total += c
            else:
                best = min(best, total)
    return best + boiler_constant_rs(inp) if best < math.inf else None


def lower_bound_rs(inp: DispatchInput) -> float:
    """Valid for every feasible plan: cover sum(need) from the cheapest heat-pump slots while cheaper than the boiler, rest boiler."""
    remaining = sum(need_kwh_th(inp))
    units = sorted((price / inp.cop, limit) for price, limit in zip(inp.price_rs_per_kwh, hp_limits_kwh_th(inp)) if limit > 0)
    cost = 0.0
    for rs_per_kwh_th, limit in units:
        if rs_per_kwh_th >= inp.boiler_rs_per_kwh_th:
            break
        take = min(limit, remaining)
        cost += rs_per_kwh_th * take
        remaining -= take
    return cost + inp.boiler_rs_per_kwh_th * remaining + boiler_constant_rs(inp)


# ====================================================================================================================
# the toy cases
# ====================================================================================================================
def toy(**overrides) -> DispatchInput:
    """The 4-slot day used by test_dispatch.tiny(): 6 h slots, electricity 1, 1, 1, 9 per kWh, COP 2, boiler 2 per kWh_th."""
    base = dict(
        eligible_kwh_th=(600.0,) * 4, boiler_only_kwh_th=(0.0,) * 4, recovered_kwh_th=(0.0,) * 4,
        price_rs_per_kwh=(1.0, 1.0, 1.0, 9.0), base_kva=(10.0,) * 4, slot_h=SLOT_H, cop=2.0, hp_kw_th_max=150.0,
        tank_capacity_kwh_th=1000.0, tank_loss_per_slot=0.0, contract_kva=1000.0, pf=1.0, boiler_rs_per_kwh_th=2.0,
        boiler_eff=0.5, distribution_eff=1.0, boiler_rated_kw_th=10_000.0, boiler_min_turndown_frac=0.0,
        fuel_ef_t_per_gj=0.1, grid_ef_t_per_mwh=1.0)
    return DispatchInput(**{**base, **overrides})


def make_case(rng: random.Random, i: int) -> DispatchInput:
    """Case i from the shared generator. The index decides the structure, the generator decides the numbers."""
    r2 = lambda x: round(x, 2)
    cop = r2(rng.uniform(2.0, 4.0))
    boiler_rs = r2(rng.uniform(1.0, 4.0))
    kind = ("flat", "peak", "random", "peak")[i % 4]
    if kind == "flat":
        prices = (r2(rng.uniform(1.0, 8.0)),) * SLOTS
    elif kind == "peak":
        low = rng.uniform(1.0, 3.0)
        at = rng.randrange(SLOTS)
        prices = tuple(r2(low * rng.uniform(4.0, 8.0)) if t == at else r2(low) for t in range(SLOTS))
    else:
        prices = tuple(r2(rng.uniform(0.5, 9.0)) for _ in range(SLOTS))
    eligible = tuple(r2(rng.uniform(0.0, 1200.0)) for _ in range(SLOTS))
    recovered = tuple(r2(e * rng.uniform(0.0, 0.3)) for e in eligible)
    boiler_only = tuple(r2(rng.uniform(0.0, 300.0)) if rng.random() < 0.5 else 0.0 for _ in range(SLOTS))
    non_recipe = tuple(r2(rng.uniform(0.0, 100.0)) for _ in range(SLOTS)) if i % 2 else ()
    hp_kw_th_max = 0.0 if i % 9 == 4 else r2(rng.uniform(50.0, 250.0))
    tank = 0.0 if i % 7 == 3 else r2(rng.uniform(100.0, 1500.0))
    loss = 0.0 if i % 3 == 0 else r2(rng.uniform(0.01, 0.15))
    base_kva = tuple(r2(rng.uniform(5.0, 30.0)) for _ in range(SLOTS))
    pf = rng.choice((1.0, 0.95, 0.9))
    contract = r2(max(base_kva) + rng.uniform(5.0, 40.0)) if i % 6 == 2 else 1000.0
    return toy(
        eligible_kwh_th=eligible, recovered_kwh_th=recovered, boiler_only_kwh_th=boiler_only, non_recipe_kwh_th=non_recipe,
        price_rs_per_kwh=prices, base_kva=base_kva, cop=cop, boiler_rs_per_kwh_th=boiler_rs, hp_kw_th_max=hp_kw_th_max,
        tank_capacity_kwh_th=tank, tank_loss_per_slot=loss, contract_kva=contract, pf=pf)


def _all_cases() -> tuple[DispatchInput, ...]:
    rng = random.Random(SEED)
    return tuple(make_case(rng, i) for i in range(N_CASES))


CASES = _all_cases()


@dataclasses.dataclass(frozen=True)
class Result:
    inp: DispatchInput
    plan: DispatchPlan
    lp_cost_rs: float
    coarse_rs: float | None
    fine_rs: float | None
    bound_rs: float


@functools.lru_cache(maxsize=None)
def result(i: int) -> Result:
    inp = CASES[i]
    plan = dispatch.solve(inp)
    cost = plan.totals.cost_rs if plan.totals is not None else math.nan
    return Result(inp, plan, cost, brute_force_cost_rs(inp), brute_force_cost_rs(inp, Q_FRACTIONS_FINE, SOC_STEPS_FINE),
                  lower_bound_rs(inp))


def describe(i: int) -> str:
    """Everything needed to reproduce case i, for failure messages."""
    r = result(i)
    return (f"case {i} (seed {SEED}): LP status={r.plan.status!r} cost={r.lp_cost_rs!r} brute_force_coarse={r.coarse_rs!r} "
            f"brute_force_fine={r.fine_rs!r} lower_bound={r.bound_rs!r}\n  inputs={r.inp!r}")


CASE_IDS = [f"case{i:02d}" for i in range(N_CASES)]
indices = pytest.mark.parametrize("i", range(N_CASES), ids=CASE_IDS)


# ====================================================================================================================
# the validator (same call as test_dispatch._validate: per-rule checks, not the totals check)
# ====================================================================================================================
def validate(inp: DispatchInput, plan: DispatchPlan) -> list:
    n, h = inp.n_slots, inp.slot_h
    loss_per_day = 1.0 - (1.0 - inp.tank_loss_per_slot) ** (24.0 / h)       # SPEC section 4 inverted
    pi = vp.PlanInputs(
        slot_h=h, eligible_kw_th=[x / h for x in inp.eligible_kwh_th], boiler_only_kw_th=[x / h for x in inp.boiler_only_kwh_th],
        non_recipe_kw_th=[x / h for x in (inp.non_recipe_kwh_th or (0.0,) * n)], price_rs_per_kwh=inp.price_rs_per_kwh,
        cop=inp.cop, hp_kw_th_max=inp.hp_kw_th_max, tank_capacity_kwh_th=inp.tank_capacity_kwh_th, tank_loss_per_day=loss_per_day,
        contract_kva=inp.contract_kva, pf=inp.pf, boiler_eff=inp.boiler_eff, distribution_eff=inp.distribution_eff,
        coal_rs_per_kg=1.0, coal_gcv_kcal_per_kg=1.0, fuel_ef_t_per_gj=inp.fuel_ef_t_per_gj, grid_ef_t_per_mwh=inp.grid_ef_t_per_mwh,
        max_preheat_temp_c=80.0, hp_max_delivery_temp_c=90.0,
        recovered_kw_th=[x / h for x in inp.recovered_kwh_th], base_kva=inp.base_kva)
    tol = vp.Tolerance()
    found = vp.check_status_shape(plan)
    if plan.slots:
        s = plan.slots
        found += (vp.check_slot_layout(s, pi) + vp.check_demand_unchanged(s, pi, tol) + vp.check_heat_balance(s, pi, tol)
                  + vp.check_heat_pump(s, pi, tol) + vp.check_tank(s, pi, tol) + vp.check_contract(s, pi, tol)
                  + vp.check_non_negative(s, tol) + vp.check_strategy(plan, pi, tol))
    return found


def cost_from_slots_rs(inp: DispatchInput, plan: DispatchPlan) -> float:
    """sum_t [ price_t x hp_kw_e_t x slot_h + boiler_rs_per_kwh_th x boiler_kw_th_t x slot_h ], from the plan's own slots (SPEC L137)."""
    h = inp.slot_h
    return sum(s.price_rs_per_kwh * s.hp_kw_e * h + inp.boiler_rs_per_kwh_th * s.boiler_kw_th * h for s in plan.slots)


# ====================================================================================================================
# self-checks of the oracle (hand values typed from the SPEC, no LP involved)
# ====================================================================================================================
def test_oracle_by_hand_charge_the_dear_slot_from_the_cheap_one():
    """hp limit 100 kW_th = 600 kWh_th per slot, tank 600, demand 600 in slot 3 only (heat pump heat there costs 4.5, boiler 2).
    Charge 600 kWh_th in a cheap slot (0.5 per kWh_th) = 300. All on the boiler would be 1200. Both are on the grid."""
    day = toy(eligible_kwh_th=(0.0, 0.0, 0.0, 600.0), hp_kw_th_max=100.0, tank_capacity_kwh_th=600.0)
    assert brute_force_cost_rs(day) == pytest.approx(300.0, abs=1e-9)
    assert brute_force_cost_rs(day, Q_FRACTIONS_FINE, SOC_STEPS_FINE) == pytest.approx(300.0, abs=1e-9)
    assert lower_bound_rs(day) == pytest.approx(300.0, abs=1e-9)


def test_oracle_by_hand_no_tank():
    """Tank 0, hp limit 600 kWh_th = demand: slots 0-2 on the heat pump at 0.5 (3 x 300), slot 3 on the boiler at 2 (1200)."""
    day = toy(hp_kw_th_max=100.0, tank_capacity_kwh_th=0.0)
    assert brute_force_cost_rs(day) == pytest.approx(900.0 + 1200.0, abs=1e-9)


def test_oracle_by_hand_no_heat_pump():
    """hp 0: every kWh_th on the boiler: 2400 x 2 = 4800. Flat dear electricity (9, so 4.5 per kWh_th) gives the same."""
    assert brute_force_cost_rs(toy(hp_kw_th_max=0.0)) == pytest.approx(4800.0, abs=1e-9)
    assert brute_force_cost_rs(toy(price_rs_per_kwh=(9.0,) * 4)) == pytest.approx(4800.0, abs=1e-9)


def test_oracle_by_hand_cyclic_tank_carries_the_end_of_day_into_the_start():
    """Demand only in slot 0 (price 9, 4.5 per kWh_th); heat pump 100 kW_th = 600 kWh_th, tank 600. Cyclic soc_4 = soc_0:
    the tank starts the day full and is refilled in a cheap slot: 600 x 0.5 = 300, not the boiler's 1200."""
    day = toy(eligible_kwh_th=(600.0, 0.0, 0.0, 0.0), price_rs_per_kwh=(9.0, 1.0, 1.0, 1.0), hp_kw_th_max=100.0,
              tank_capacity_kwh_th=600.0)
    assert brute_force_cost_rs(day) == pytest.approx(300.0, abs=1e-9)


def test_oracle_by_hand_loss_costs_extra_heat():
    """Loss 10 % per slot, demand 600 in slot 3 only. Charge c in slot 2: soc_3 = c, soc_4 = 0.9 c - 600 = 0 so c = 666.667 kWh_th
    (continuous optimum 333.33; SPEC L140). On a grid that cannot hold 666.667 the oracle must cost at least that, never less."""
    day = toy(eligible_kwh_th=(0.0, 0.0, 0.0, 600.0), tank_loss_per_slot=0.10)
    assert brute_force_cost_rs(day) >= 1000.0 / 3 - 1e-9
    assert lower_bound_rs(day) == pytest.approx(300.0, abs=1e-9)                # ignores loss: a valid but looser bound


@pytest.mark.parametrize("i", [0, 3, 7])
def test_dynamic_programme_equals_literal_enumeration(i):
    """The DP is the exact minimum over the grid. Compare with full enumeration on a 3-level tank and 3 heat-pump levels."""
    inp = CASES[i]
    fractions, steps = (0.0, 0.5, 1.0), 2
    dp, full = brute_force_cost_rs(inp, fractions, steps), enumerate_cost_rs(inp, fractions, steps)
    assert dp == pytest.approx(full, rel=1e-12, abs=1e-9), describe(i)


def test_case_generator_covers_the_requested_variety():
    """Fixed seed, 20 cases: a flat tariff, a strong peak, tank 0, heat pump 0, a binding contract, loss and no loss."""
    flat = [i for i, c in enumerate(CASES) if len(set(c.price_rs_per_kwh)) == 1]
    peaked = [i for i, c in enumerate(CASES) if max(c.price_rs_per_kwh) >= 3.5 * min(c.price_rs_per_kwh)]
    contract_binding = [i for i, c in enumerate(CASES)
                        if any(lim < c.hp_kw_th_max * c.slot_h - 1e-9 for lim in hp_limits_kwh_th(c))]
    assert len(CASES) == 20 and len(flat) >= 3 and len(peaked) >= 5 and len(contract_binding) >= 2
    assert any(c.tank_capacity_kwh_th == 0 for c in CASES) and any(c.hp_kw_th_max == 0 for c in CASES)
    assert any(c.tank_loss_per_slot == 0 for c in CASES) and any(c.tank_loss_per_slot > 0 for c in CASES)
    assert any(c.non_recipe_kwh_th for c in CASES) and any(not c.non_recipe_kwh_th for c in CASES)
    assert CASES == _all_cases()                                                # reproducible


# ====================================================================================================================
# the LP against the brute force
# ====================================================================================================================
@indices
def test_every_toy_case_is_feasible_for_the_brute_force_and_the_lp(i):
    """The brute force never finds a feasible plan the LP reports infeasible (all 20 cases keep contract >= base load)."""
    r = result(i)
    assert r.coarse_rs is not None and r.fine_rs is not None, describe(i)
    assert r.plan.status == "optimal", describe(i)


@indices
def test_lp_cost_is_within_one_percent_of_the_coarse_brute_force_or_better(i):
    """The grid plans are inside the LP's feasible set, so the LP (continuous) can only be as cheap or cheaper."""
    r = result(i)
    assert r.lp_cost_rs <= r.coarse_rs * (1 + TOLERANCE_REL) + 1e-6, describe(i)


@indices
def test_lp_cost_is_within_one_percent_of_the_fine_brute_force_or_better(i):
    r = result(i)
    assert r.lp_cost_rs <= r.fine_rs * (1 + TOLERANCE_REL) + 1e-6, describe(i)


@indices
def test_lp_is_never_worse_than_a_feasible_grid_plan_to_solver_precision(i):
    """Stricter form of the two tests above (the 1 % is allowance, not expectation): relative 1e-4."""
    r = result(i)
    assert r.lp_cost_rs <= min(r.coarse_rs, r.fine_rs) * (1 + 1e-4) + 1e-6, describe(i)


@indices
def test_lp_cost_is_not_absurdly_below_the_valid_lower_bound(i):
    """No plan, LP or otherwise, can beat: cover sum(need) from the cheapest heat-pump slots (within their limits) while that is
    cheaper than the boiler, the rest on the boiler. A tank loss only adds to it. Anything below is invented energy."""
    r = result(i)
    assert r.lp_cost_rs >= r.bound_rs - 1e-6 - 1e-6 * r.bound_rs, describe(i)
    assert r.fine_rs >= r.bound_rs - 1e-6, "oracle bug: " + describe(i)


@indices
def test_oracle_fine_grid_is_never_dearer_than_the_coarse_grid(i):
    """Self-check of the oracle: the coarse grid is a subset of the fine grid (0/25/.. % of the limit; 4 of 16 tank steps)."""
    r = result(i)
    assert r.fine_rs <= r.coarse_rs + 1e-9, describe(i)


@indices
def test_lp_plan_passes_the_independent_validator(i):
    r = result(i)
    found = validate(r.inp, r.plan)
    assert found == [], f"{sorted(vp.constraint_names(found))}\n" + describe(i)


@indices
def test_lp_total_cost_matches_its_own_slots(i):
    """totals.cost_rs is rupees from the slots: electricity price x hp electricity + boiler rate x boiler heat (SPEC L137)."""
    r = result(i)
    assert r.lp_cost_rs == pytest.approx(cost_from_slots_rs(r.inp, r.plan), rel=1e-6, abs=1e-6), describe(i)


@indices
def test_lp_serves_all_the_heat_it_was_given(i):
    """Invariant 3 at day level: heat delivered = eligible - recovered + boiler-only + non-recipe, plus nothing dropped."""
    r = result(i)
    h = r.inp.slot_h
    delivered = sum(s.hp_to_process_kw_th + s.tank_to_process_kw_th + s.boiler_kw_th for s in r.plan.slots) * h
    wanted = sum(need_kwh_th(r.inp)) + sum(r.inp.boiler_only_kwh_th) + sum(r.inp.non_recipe_kwh_th)
    assert delivered == pytest.approx(wanted, rel=1e-6, abs=1e-4), describe(i)


def test_gap_summary_for_the_report(capsys):
    """Prints the spread of (LP - brute force) / brute force over the 20 cases. Informational; the bound is asserted per case."""
    rows = []
    for i in range(N_CASES):
        r = result(i)
        gap = lambda bf: (r.lp_cost_rs - bf) / bf if bf else 0.0
        rows.append((i, r.lp_cost_rs, r.coarse_rs, r.fine_rs, r.bound_rs, gap(r.coarse_rs), gap(r.fine_rs)))
    with capsys.disabled():
        print("\ncase   LP_rs   coarse_rs   fine_rs   bound_rs   gap_coarse   gap_fine")
        for row in rows:
            print("%4d %9.2f %10.2f %9.2f %9.2f %11.4f %10.4f" % row)
        print("gap vs coarse: min %.4f max %.4f ; vs fine: min %.4f max %.4f" % (
            min(r[5] for r in rows), max(r[5] for r in rows), min(r[6] for r in rows), max(r[6] for r in rows)))
    assert max(r[5] for r in rows) <= TOLERANCE_REL


# ====================================================================================================================
# infeasible days: the brute force and the LP must agree that nothing works
# ====================================================================================================================
@pytest.mark.parametrize("name, day", [
    ("one slot's base load above the contract", toy(base_kva=(10.0, 10.0, 30.0, 10.0), contract_kva=25.0)),
    ("every slot's base load above the contract", toy(contract_kva=5.0)),
    ("base load above the contract, no tank", toy(contract_kva=5.0, tank_capacity_kwh_th=0.0)),
])
def test_when_the_contract_is_below_the_base_load_neither_finds_a_plan(name, day):
    """SPEC L141: q_t <= (contract - base_t) x pf x COP x dt, negative here, and q_t >= 0: no feasible plan exists. Plain-words reason."""
    assert brute_force_cost_rs(day) is None, name
    plan = dispatch.solve(day)
    assert plan.status == "infeasible", name
    assert plan.slots == () and plan.totals is None and plan.message.strip(), name
    assert vp.check_status_shape(plan) == [], name
    # Decision of 24 Nov: baseline (a) breaks the contract demand too, so it is infeasible as well.
    a = dispatch.baseline_no_heat_pump(day)
    assert a.status == "infeasible" and a.slots == () and a.totals is None and a.message.strip(), name


def test_contract_exactly_at_the_base_load_leaves_zero_heat_pump_and_is_feasible():
    """(contract - base) = 0 gives q <= 0: feasible, the boiler carries everything (4800 on the toy day)."""
    day = toy(contract_kva=10.0)
    assert hp_limits_kwh_th(day) == [0.0] * 4
    assert brute_force_cost_rs(day) == pytest.approx(4800.0, abs=1e-9)
    plan = dispatch.solve(day)
    assert plan.status == "optimal" and plan.totals.cost_rs == pytest.approx(4800.0, abs=0.05)
    assert max(s.hp_kw_th for s in plan.slots) == pytest.approx(0.0, abs=1e-6)
    assert validate(day, plan) == []


def test_one_slot_just_inside_the_contract_is_feasible():
    """Base 10 in slots 0-2 and 24.9 in slot 3, contract 25: slot 3 limit = 0.1 x 2 x 6 = 1.2 kWh_th, not negative."""
    day = toy(base_kva=(10.0, 10.0, 10.0, 24.9), contract_kva=25.0)
    assert brute_force_cost_rs(day) is not None
    plan = dispatch.solve(day)
    assert plan.status == "optimal"
    assert plan.slots[3].hp_kw_th <= 0.2 + 1e-6                                 # 1.2 kWh_th over 6 h
    assert validate(day, plan) == []


# ====================================================================================================================
# with the demand charge (SPEC section 1 and 8, D47)
# cost = energy + rate x billed ;  billed = max(floor, maximum plant kVA over the counted slots)
# Enumerate the billed level B: with B fixed, every counted slot's heat pump is limited to (B - base) x pf x COP x slot_h and the
# rest is the same dynamic programme. B runs over the floor, the plant's own peak and every level the grid can reach.
# ====================================================================================================================
def _demand_variant(i: int) -> DispatchInput:
    rng = random.Random(SEED + 1000 + i)
    inp = CASES[i]
    counted = tuple(rng.random() < 0.7 for _ in range(SLOTS))
    if not any(counted):
        counted = (True,) + counted[1:]
    floor = round(max(0.0, max(inp.base_kva) + rng.uniform(-5.0, 20.0)), 2)
    return dataclasses.replace(inp, demand_rs_per_kva_day=round(rng.uniform(0.05, 20.0), 2),
                               billing_floor_kva=floor, md_slots=counted)


def _md_floor_kva(inp: DispatchInput) -> float:
    return max([inp.billing_floor_kva] + [b for b, on in zip(inp.base_kva, inp.md_slots) if on])


def demand_brute_force_cost_rs(inp: DispatchInput) -> float | None:
    limits = hp_limits_kwh_th(inp)
    if any(limit < 0 for limit in limits):
        return None
    kva_per_kwh_th = 1.0 / (inp.cop * inp.slot_h * inp.pf)
    lowest = _md_floor_kva(inp)
    levels = {lowest} | {max(lowest, inp.base_kva[t] + f * limits[t] * kva_per_kwh_th)
                         for t in range(inp.n_slots) if inp.md_slots[t] for f in Q_FRACTIONS_FINE}
    best = math.inf
    for billed in levels:
        capped = [min(limits[t], (billed - inp.base_kva[t]) / kva_per_kwh_th) if inp.md_slots[t] else limits[t]
                  for t in range(inp.n_slots)]
        energy = brute_force_cost_rs(inp, Q_FRACTIONS_COARSE, SOC_STEPS_COARSE, limits=capped)
        if energy is not None:
            best = min(best, energy + inp.demand_rs_per_kva_day * billed)
    return best if best < math.inf else None


@indices
def test_lp_with_a_demand_charge_is_not_beaten_by_brute_force(i):
    inp = _demand_variant(i)
    plan = dispatch.solve(inp)
    brute = demand_brute_force_cost_rs(inp)
    if brute is None:
        pytest.skip("no feasible grid plan for this case")
    cost = plan.totals.cost_rs
    bound = lower_bound_rs(inp) + inp.demand_rs_per_kva_day * _md_floor_kva(inp)
    assert cost <= brute * (1 + TOLERANCE_REL) + 0.5, (i, cost, brute, inp)
    assert cost >= bound - 0.5, (i, cost, bound, inp)
    counted = max(s.plant_kva for s, on in zip(plan.slots, inp.md_slots) if on)
    assert plan.totals.billed_kva == pytest.approx(max(counted, inp.billing_floor_kva))
    assert cost == pytest.approx(plan.totals.fuel_cost_rs + plan.totals.electricity_cost_rs
                                 + inp.demand_rs_per_kva_day * plan.totals.billed_kva)
