"""E5 Thermal-Battery Dispatcher: a daily LP, two baselines, and the plan diff (SPEC §8, D19, D26, D28).

Our own formulation, solved with PuLP's bundled CBC. No energy-system framework (D15).
REVIEW LINE BY LINE before the demo; the jury will ask about this file.

What it may do: choose when the heat pump runs and when the tank charges and discharges.
What it may never do: leave demand unmet, move a batch, or change a temperature (invariant 3).
Demand is an input; every slot's heat balance is an equality.

Cost (D47): coal + heat-pump electricity (energy under time-of-day, plus wheeling) + the demand charge on
billed kVA = max(maximum demand in the counted slots, a floor). The same rule costs all three strategies.

P0 scope (D19): a plain LP. No boiler on/off, no minimum load, no boiler capacity limit — slots
below minimum load or above the rating are reported as warnings (D28).
"""
from __future__ import annotations

import math
from typing import Sequence

import pulp

from ushma import boiler, storage, tariff as tariff_mod
from ushma.types import (CompiledDay, DispatchInput, DispatchPlan, DispatchSlot, DispatchTotals,
                         PlanDiff, Plant, Tariff)
from ushma.units import KWH_PER_GJ

TIME_LIMIT_S = 20.0
_TOL = 1e-6

# Tie-breakers, in rupees per kWh_th. Far too small to change a decision that has any real price
# difference; they only pick one plan among equal-cost ones, so output is stable and readable.
_EPS_TANK = 1e-5      # prefer serving the process directly over passing heat through the tank
_EPS_SMOOTH = 1e-5    # prefer a steady heat pump over one that hops between slots
_EPS_SOC = 1e-6       # ₹ per kWh_th held per slot: an idle tank reads empty (D45); CBC ignores anything much smaller


# ---------------------------------------------------------------- inputs
def recovered_profile(eligible_kwh_th: Sequence[float], recovered_kwh_th_per_day: float) -> tuple[float, ...]:
    """Stage 2 recovery per slot: the day's total spread in proportion to eligible demand (D18).

        recovered_t = eligible_t × min(1, recovered_day / Σ eligible)        [kWh_th]

    Never more than the slot's eligible demand; a surplus is not banked.
    """
    if recovered_kwh_th_per_day < 0:
        raise ValueError("recovered heat cannot be negative")
    total = sum(eligible_kwh_th)
    share = min(1.0, recovered_kwh_th_per_day / total) if total > 0 else 0.0
    return tuple(e * share for e in eligible_kwh_th)


def base_kva_profile(plant: Plant, n_slots: int) -> tuple[float, ...]:
    """The plant's own electrical demand per slot, before any heat pump   [kVA].

        kWh_day = plant_kwh_per_kg_fabric × kg_fabric ;  kW_hour = kWh_day × hourly share ;  kVA = kW / pf
    """
    kwh_day = plant.plant_kwh_per_kg_fabric * plant.fabric_t_per_day * 1000
    return tuple(kwh_day * plant.base_load_shape[int(t * 24 / n_slots)] / plant.pf for t in range(n_slots))


def build_input(plant: Plant, tariff: Tariff, day: CompiledDay, recovered_gj_per_day: float,
                season: str = tariff_mod.ANNUAL_AVERAGE) -> DispatchInput:
    """Assemble a DispatchInput from the plant, its tariff and a compiled day.

    The boiler is priced at its efficiency after Stage 1 fixes, as the planner's Stage 3 does:
        boiler_rs_per_kwh_th = coal_rs_per_gj_useful(η_boiler × η_distribution) / 277.78
    Heat outside the recipes (dryers, stenters) is added as a flat boiler-only load (D30):
        non_recipe_kwh_th per slot = non_recipe_heat_gj_per_day × 277.78 / n_slots
    The demand charge (D47): ₹ per billed kVA per day, the billing floor on this plant's contract demand, and the slots
    counted for maximum demand, all from the tariff.
    """
    n = len(day.slots)
    eligible = tuple(s.eligible_kwh_th for s in day.slots)
    return DispatchInput(
        eligible_kwh_th=eligible,
        boiler_only_kwh_th=tuple(s.boiler_only_kwh_th for s in day.slots),
        recovered_kwh_th=recovered_profile(eligible, recovered_gj_per_day * KWH_PER_GJ),
        price_rs_per_kwh=tariff_mod.slot_prices_rs_per_kwh(tariff, plant.pf, season, n),
        base_kva=base_kva_profile(plant, n),
        slot_h=24 / n,
        cop=plant.hp_cop,
        hp_kw_th_max=plant.hp_kw_th_max,
        tank_capacity_kwh_th=storage.capacity_kwh_th(plant.tank_m3, plant.tank_delta_t_k),
        tank_loss_per_slot=storage.loss_per_slot(plant.tank_loss_per_day, n),
        contract_kva=plant.contract_kva,
        pf=plant.pf,
        boiler_rs_per_kwh_th=boiler.coal_rs_per_gj_useful(
            plant.coal_rs_per_kg, plant.coal_gcv_kcal_per_kg, plant.eff_after_fixes) / KWH_PER_GJ,
        boiler_eff=plant.eff_after_fixes,
        distribution_eff=plant.distribution_eff_after_fixes,
        boiler_rated_kw_th=plant.boiler_rated_kw_th,
        boiler_min_turndown_frac=plant.boiler_min_turndown_frac,
        fuel_ef_t_per_gj=plant.fuel_ef_t_per_gj,
        grid_ef_t_per_mwh=plant.grid_ef_t_per_mwh,
        non_recipe_kwh_th=(plant.non_recipe_heat_gj_per_day * KWH_PER_GJ / n,) * n,
        demand_rs_per_kva_day=tariff_mod.demand_rs_per_kva_day(tariff),
        billing_floor_kva=tariff_mod.billing_floor_kva(tariff, plant.contract_kva),
        md_slots=tariff_mod.md_slots(tariff, n),
    )


def _non_recipe(inp: DispatchInput) -> tuple[float, ...]:
    """Non-recipe boiler heat per slot; an empty tuple means none."""
    return inp.non_recipe_kwh_th or (0.0,) * inp.n_slots


def _md_slots(inp: DispatchInput) -> list[int]:
    """The slot numbers counted for maximum demand; every slot when the input names none."""
    return [t for t in range(inp.n_slots) if not inp.md_slots or inp.md_slots[t]]


def _validate(inp: DispatchInput) -> None:
    """Refuse an input that cannot be a day, in plain words (ValueError), before any plan is built (SPEC §8, §1-4).

    Every series and scalar is finite; series lengths equal n_slots; demands, recovered heat and base load are ≥ 0;
        COP > 0,  slot_h > 0,  0 < pf ≤ 1,  0 < boiler_eff ≤ 1,  0 < distribution_eff ≤ 1,  0 ≤ tank_loss < 1
    (kVAh = kWh / pf, SPEC §1; heat delivered = fuel × η_boiler × η_distribution, SPEC §2).
    Units: kWh_th per slot, kVA, Rs/kWh, hours, fractions.
    """
    n = inp.n_slots
    if inp.non_recipe_kwh_th and len(inp.non_recipe_kwh_th) != n:
        raise ValueError(f"DispatchInput.non_recipe_kwh_th has {len(inp.non_recipe_kwh_th)} slots, expected {n}")
    if inp.non_recipe_kwh_th and min(inp.non_recipe_kwh_th) < 0:
        raise ValueError("DispatchInput.non_recipe_kwh_th has a negative value")
    for name in ("boiler_only_kwh_th", "recovered_kwh_th", "price_rs_per_kwh", "base_kva"):
        if len(getattr(inp, name)) != n:
            raise ValueError(f"DispatchInput.{name} has {len(getattr(inp, name))} slots, expected {n}")
    if n == 0:
        raise ValueError("DispatchInput has no slots")
    if inp.md_slots and len(inp.md_slots) != n:
        raise ValueError(f"DispatchInput.md_slots has {len(inp.md_slots)} slots, expected {n}")
    # A NaN or an infinity is not a quantity of heat, money or power; it would otherwise reach the solver.
    for name in ("eligible_kwh_th", "boiler_only_kwh_th", "recovered_kwh_th", "price_rs_per_kwh", "base_kva",
                 "non_recipe_kwh_th"):
        if not all(math.isfinite(v) for v in getattr(inp, name)):
            raise ValueError(f"DispatchInput.{name} has a value that is not a finite number")
    for name in ("slot_h", "cop", "hp_kw_th_max", "tank_capacity_kwh_th", "tank_loss_per_slot", "contract_kva", "pf",
                 "boiler_rs_per_kwh_th", "boiler_eff", "distribution_eff", "boiler_rated_kw_th",
                 "boiler_min_turndown_frac", "fuel_ef_t_per_gj", "grid_ef_t_per_mwh", "demand_rs_per_kva_day",
                 "billing_floor_kva"):
        if not math.isfinite(getattr(inp, name)):
            raise ValueError(f"DispatchInput.{name} is not a finite number")
    for name in ("eligible_kwh_th", "boiler_only_kwh_th", "recovered_kwh_th", "base_kva"):
        if min(getattr(inp, name)) < 0:
            raise ValueError(f"DispatchInput.{name} has a negative value")
    if any(r > e + _TOL for r, e in zip(inp.recovered_kwh_th, inp.eligible_kwh_th)):
        raise ValueError("recovered heat exceeds eligible demand in a slot")
    if inp.cop <= 0 or inp.slot_h <= 0 or not 0 < inp.pf <= 1 or not 0 < inp.boiler_eff <= 1 \
            or not 0 < inp.distribution_eff <= 1:
        raise ValueError("DispatchInput has a non-physical COP, slot length, power factor or efficiency")
    if min(inp.demand_rs_per_kva_day, inp.billing_floor_kva) < 0:
        raise ValueError("DispatchInput has a negative demand rate or billing floor")
    if min(inp.hp_kw_th_max, inp.tank_capacity_kwh_th) < 0 or not 0 <= inp.tank_loss_per_slot < 1:
        raise ValueError("DispatchInput has a negative capacity or an impossible tank loss")


# ---------------------------------------------------------------- shared helpers
def _net_eligible(inp: DispatchInput) -> list[float]:
    """Eligible demand left after Stage 2 recovery   [kWh_th per slot]."""
    return [max(e - r, 0.0) for e, r in zip(inp.eligible_kwh_th, inp.recovered_kwh_th)]


def _hp_limit_kwh_th(inp: DispatchInput) -> list[float]:
    """Most heat the heat pump may make in each slot: its own size, or what the contract demand leaves.

        kVA limit:  base_kva_t + (q_t / COP / Δt) / pf ≤ contract_kva   ⇒   q_t ≤ (contract − base_t) × pf × COP × Δt
    """
    by_size = inp.hp_kw_th_max * inp.slot_h
    return [min(by_size, (inp.contract_kva - base) * inp.pf * inp.cop * inp.slot_h) for base in inp.base_kva]


def _held_by_billed_demand(inp: DispatchInput, q: Sequence[float], billed_kva: float,
                           boiler_eligible_kwh_th: Sequence[float]) -> list[int]:
    """Counted slots where the heat pump runs below its size at the billed demand while heat it could serve is still on the
    boiler (SPEC §8): more output would raise the charge.

        base_kva_t + q_t / COP / Δt / pf = billed_kva ,  q_t < hp_kw_th_max × Δt          [kVA, kWh_th per slot]
    "Still on the boiler": in that slot, or in any slot when there is a tank to carry heat to it.
    Empty without a demand charge, or when the billed demand is the contract demand itself (the contract names it then)."""
    if inp.demand_rs_per_kva_day <= 0 or billed_kva >= inp.contract_kva * (1 - 1e-6):
        return []
    size_kwh = inp.hp_kw_th_max * inp.slot_h
    left = 1e-3                                                  # kWh_th: below this the boiler share is solver rounding
    anywhere = inp.tank_capacity_kwh_th > _TOL and sum(boiler_eligible_kwh_th) > left
    return [t for t in _md_slots(inp)
            if q[t] > _TOL and not _at_limit(q[t], size_kwh) and (anywhere or boiler_eligible_kwh_th[t] > left)
            and _at_limit(inp.base_kva[t] + q[t] / inp.cop / inp.slot_h / inp.pf, billed_kva)]


def _why_idle(inp: DispatchInput, net: Sequence[float], limit: Sequence[float]) -> str:
    """Why a plan with heat demand and a heat pump never runs it: no room under the contract, a demand charge that eats the
    saving, or electricity that is simply dearer than the boiler (SPEC §8). Only slots that could use the heat count."""
    if all(room <= _TOL for room in limit):
        return "The heat pump does not run: the contract demand leaves no room for it."
    tank = inp.tank_capacity_kwh_th > _TOL
    energy_would_pay = any(limit[t] > _TOL and (tank or net[t] > _TOL)
                           and inp.price_rs_per_kwh[t] / inp.cop < inp.boiler_rs_per_kwh_th for t in range(inp.n_slots))
    if energy_would_pay and inp.demand_rs_per_kva_day > 0:
        return "The heat pump does not run: what it would save on energy is less than the demand charge it would add."
    return "The heat pump does not run: at these prices boiler heat is cheaper in every slot."


def _clock(slot: int, slot_h: float) -> str:
    minutes = round(slot * slot_h * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _spans(slots: Sequence[int], slot_h: float) -> str:
    """[4,5,6,20] → '01:00–01:45, 05:00–05:15' for 15-minute slots."""
    out, run = [], []
    for s in sorted(slots):
        if run and s != run[-1] + 1:
            out.append(f"{_clock(run[0], slot_h)}–{_clock(run[-1] + 1, slot_h)}")
            run = []
        run.append(s)
    if run:
        out.append(f"{_clock(run[0], slot_h)}–{_clock(run[-1] + 1, slot_h)}")
    return ", ".join(out)


def _on_limit(kva: float, *limits: float) -> float:
    """A demand that the solver left a hair off the billing floor or the contract demand is put on it (CBC gives about seven
    digits), so 187.499994 is not printed as 187 beside a billed 188. Anything further off is left as it is.   [kVA]"""
    return next((limit for limit in limits if limit > 0 and abs(kva - limit) <= 1e-6 * limit), kva)


def _at_limit(value: float, limit: float) -> bool:
    """True when a solver value sits on its limit. CBC reports about seven significant digits,
    so the test is relative: 161.24999 kWh_th counts as at a 161.25 kWh_th limit."""
    return value >= limit * (1 - 1e-6) - _TOL


def _over_contract(inp: DispatchInput) -> list[int]:
    return [t for t, base in enumerate(inp.base_kva) if base > inp.contract_kva + _TOL]


def _infeasible(inp: DispatchInput, strategy: str, slots: list[int]) -> DispatchPlan:
    return DispatchPlan(
        strategy=strategy, status="infeasible", slots=(), totals=None,
        message=(f"Contract demand: the plant's own load is above the {inp.contract_kva:.0f} kVA contract in "
                 f"{len(slots)} slots ({_spans(slots, inp.slot_h)}), before any heat pump runs. "
                 f"Raise the contract demand or move electrical load out of those hours."))


def _assemble(inp: DispatchInput, strategy: str, status: str, message: str,
              q: Sequence[float], ch: Sequence[float], dis: Sequence[float], soc: Sequence[float]) -> DispatchPlan:
    """Turn slot decisions (kWh_th per slot) into a DispatchPlan with totals, warnings and binding limits."""
    n, h = inp.n_slots, inp.slot_h
    net = _net_eligible(inp)
    limit = _hp_limit_kwh_th(inp)
    # The solver's numbers carry rounding of about 1e-6. Rebuild each slot so the heat balance holds
    # exactly: never more heat into the process than it asked for, the boiler taking any remainder.
    q, ch, dis = list(q), list(ch), list(dis)
    other = _non_recipe(inp)
    slots: list[DispatchSlot] = []
    for t in range(n):
        ch[t] = min(ch[t], q[t])
        direct = min(q[t] - ch[t], net[t])
        q[t] = direct + ch[t]
        dis[t] = min(dis[t], net[t] - direct)
        boiler_eligible = max(net[t] - direct - dis[t], 0.0)
        boiler_useful = boiler_eligible + inp.boiler_only_kwh_th[t] + other[t]
        slots.append(DispatchSlot(
            slot=t, price_rs_per_kwh=inp.price_rs_per_kwh[t],
            demand_eligible_kw_th=inp.eligible_kwh_th[t] / h,
            demand_boiler_only_kw_th=inp.boiler_only_kwh_th[t] / h,
            demand_non_recipe_kw_th=other[t] / h,
            recovered_kw_th=inp.recovered_kwh_th[t] / h,
            hp_kw_e=q[t] / inp.cop / h, hp_kw_th=q[t] / h,
            hp_to_process_kw_th=direct / h, hp_to_tank_kw_th=ch[t] / h,
            tank_to_process_kw_th=dis[t] / h, tank_soc_kwh_th=soc[t],
            boiler_eligible_kw_th=boiler_eligible / h, boiler_only_kw_th=inp.boiler_only_kwh_th[t] / h,
            boiler_kw_th=boiler_useful / h, boiler_output_kw_th=boiler_useful / h / inp.distribution_eff,
            plant_kva=_on_limit(inp.base_kva[t] + q[t] / inp.cop / h / inp.pf, inp.billing_floor_kva, inp.contract_kva),
        ))

    hp_heat = sum(q)
    hp_elec = hp_heat / inp.cop
    boiler_heat = sum(s.boiler_kw_th for s in slots) * h
    fuel_gj = boiler_heat / inp.boiler_eff / KWH_PER_GJ
    fuel_cost = boiler_heat * inp.boiler_rs_per_kwh_th
    elec_cost = sum(q[t] / inp.cop * inp.price_rs_per_kwh[t] for t in range(n))
    counted = _md_slots(inp)
    md_kva = max((slots[t].plant_kva for t in counted), default=0.0)
    billed_kva = max(md_kva, inp.billing_floor_kva)
    demand_cost = inp.demand_rs_per_kva_day * billed_kva
    totals = DispatchTotals(
        cost_rs=fuel_cost + elec_cost + demand_cost, fuel_cost_rs=fuel_cost, electricity_cost_rs=elec_cost,
        md_kva=md_kva, billed_kva=billed_kva, demand_charge_rs=demand_cost,
        fuel_gj=fuel_gj, hp_elec_kwh=hp_elec, hp_heat_kwh_th=hp_heat, boiler_heat_kwh_th=boiler_heat,
        recovered_kwh_th=sum(inp.recovered_kwh_th), tank_loss_kwh_th=sum(soc) * inp.tank_loss_per_slot,
        co2_t=fuel_gj * inp.fuel_ef_t_per_gj + hp_elec * inp.grid_ef_t_per_mwh / 1000,
        peak_kva=max(s.plant_kva for s in slots),
        peak_boiler_output_kw_th=max(s.boiler_output_kw_th for s in slots),
    )

    warnings: list[str] = []
    above = [s.slot for s in slots if s.boiler_output_kw_th > inp.boiler_rated_kw_th + _TOL]
    if above:
        warnings.append(f"Demand above boiler rating in {len(above)} slots ({_spans(above, h)}): 15-minute average "
                        f"boiler output up to {totals.peak_boiler_output_kw_th:.0f} kW_th against "
                        f"{inp.boiler_rated_kw_th:.0f} kW_th rated. A real plant rides this out by ramping more slowly.")
    floor = inp.boiler_min_turndown_frac * inp.boiler_rated_kw_th
    low = [s.slot for s in slots if _TOL < s.boiler_output_kw_th < floor - _TOL]
    if low:
        warnings.append(f"Boiler below {inp.boiler_min_turndown_frac:.0%} load in {len(low)} slots. "
                        f"Part-load efficiency is not modelled yet, so fuel use there is understated.")
    over = _over_contract(inp)
    if over:
        warnings.append(f"The plant's own load is above the {inp.contract_kva:.0f} kVA contract in {len(over)} slots.")

    binding: list[str] = []
    size_kwh = inp.hp_kw_th_max * h
    at_size = [t for t in range(n) if size_kwh > _TOL and _at_limit(q[t], size_kwh)]
    at_kva = [t for t in range(n) if limit[t] < size_kwh - _TOL and limit[t] > _TOL and _at_limit(q[t], limit[t])]
    full = [t for t in range(n) if inp.tank_capacity_kwh_th > _TOL and _at_limit(soc[t], inp.tank_capacity_kwh_th)]
    if at_size:
        binding.append(f"Heat pump at full capacity ({inp.hp_kw_th_max:.0f} kW_th) in {len(at_size)} slots")
    if at_kva:
        binding.append(f"Contract demand ({inp.contract_kva:.0f} kVA) limits the heat pump in {len(at_kva)} slots")
    held = _held_by_billed_demand(inp, q, billed_kva, [s.boiler_eligible_kw_th * h for s in slots])
    if strategy == "dispatch" and held:
        binding.append(f"Billed demand ({billed_kva:.0f} kVA) limits the heat pump in {len(held)} slots")
    if full:
        binding.append(f"Tank full in {len(full)} slots")
    if strategy == "dispatch" and hp_heat <= _TOL and sum(net) > _TOL and size_kwh > _TOL:
        message = message or _why_idle(inp, net, limit)

    return DispatchPlan(strategy=strategy, status=status, message=message, slots=tuple(slots), totals=totals,
                        warnings=tuple(warnings), binding=tuple(binding))


# ---------------------------------------------------------------- baselines
def baseline_no_heat_pump(inp: DispatchInput) -> DispatchPlan:
    """Baseline (a): the boiler serves all heat left after Stage 2 recovery. No heat pump, no tank.

    Same contract rule as the other two strategies (SPEC §8, D44): if the plant's own base_kva exceeds
    contract_kva in any slot, the day breaks the contract before any heat pump runs, so the result is
    status "infeasible" (slots (), totals None, message naming the contract demand). At or under the
    contract it is "optimal".
    """
    _validate(inp)
    over = _over_contract(inp)
    if over:
        return _infeasible(inp, "no_heat_pump", over)
    zeros = [0.0] * inp.n_slots
    return _assemble(inp, "no_heat_pump", "optimal", "", zeros, zeros, zeros, zeros)


def baseline_run_on_demand(inp: DispatchInput) -> DispatchPlan:
    """Baseline (b): the heat pump follows eligible demand slot by slot, whatever the hour and price,
    up to its limit. No tank. The boiler covers the rest.

        q_t = min(eligible_t − recovered_t, heat-pump limit_t)
    """
    _validate(inp)
    over = _over_contract(inp)
    if over:
        return _infeasible(inp, "run_on_demand", over)
    zeros = [0.0] * inp.n_slots
    q = [min(need, lim) for need, lim in zip(_net_eligible(inp), _hp_limit_kwh_th(inp))]
    return _assemble(inp, "run_on_demand", "optimal", "", q, zeros, zeros, zeros)


# ---------------------------------------------------------------- the LP
def _solve_lp(inp: DispatchInput, time_limit_s: float):
    """Build and solve the LP. Returns (q, ch, dis, soc) in kWh_th per slot, or None if CBC has no optimum.

    Variables, per slot t (all ≥ 0, kWh_th):
        q_t    heat-pump heat            ≤ heat-pump limit_t (size and contract demand)
        ch_t   heat pump → tank          ≤ q_t
        dis_t  tank → process
        soc_t  tank content at slot start ≤ tank capacity
        b_t    boiler serving eligible demand
    Minimise   Σ_t [ price_t × q_t / COP  +  boiler_rs_per_kwh_th × b_t ]
               +  demand_rs_per_kva_day × billed                                  (+ tie-breakers)
    billed ≥ billing_floor_kva ;  billed ≥ base_kva_t + q_t / COP / Δt / pf for every counted slot   (D47)
    Tie-breakers (not part of the reported cost): _EPS_TANK × ch_t, _EPS_SMOOTH × |q_t − q_{t−1}|, _EPS_SOC × soc_t.
    The last one exists because a loss-free cyclic tank could otherwise sit at any constant level with nothing flowing.
    Subject to, every slot:
        (q_t − ch_t) + dis_t + b_t = eligible_t − recovered_t          heat balance, an equality
        soc_{t+1} = soc_t × (1 − loss) + ch_t − dis_t ;   soc_n = soc_0   the day is cyclic
    Boiler-only demand is served by the boiler in every plan; it is a constant, not a decision.
    """
    n = inp.n_slots
    net = _net_eligible(inp)
    limit = _hp_limit_kwh_th(inp)
    cap = inp.tank_capacity_kwh_th
    prob = pulp.LpProblem("ushma_dispatch", pulp.LpMinimize)

    q = [pulp.LpVariable(f"q_{t}", 0, max(limit[t], 0.0)) for t in range(n)]
    ch = [pulp.LpVariable(f"ch_{t}", 0, None if cap > 0 else 0) for t in range(n)]
    dis = [pulp.LpVariable(f"dis_{t}", 0, None if cap > 0 else 0) for t in range(n)]
    soc = [pulp.LpVariable(f"soc_{t}", 0, cap) for t in range(n)]
    b = [pulp.LpVariable(f"b_{t}", 0) for t in range(n)]
    step = [pulp.LpVariable(f"step_{t}", 0) for t in range(n)]      # |q_t − q_{t−1}|, for the tie-breaker only

    objective = pulp.lpSum(inp.price_rs_per_kwh[t] / inp.cop * q[t] + inp.boiler_rs_per_kwh_th * b[t]
                           + _EPS_TANK * ch[t] + _EPS_SMOOTH * step[t] + _EPS_SOC * soc[t] for t in range(n))
    billed = None
    if inp.demand_rs_per_kva_day > 0:
        billed = pulp.LpVariable("billed_kva", inp.billing_floor_kva)
        objective += inp.demand_rs_per_kva_day * billed
    prob += objective
    if billed is not None:
        kva_per_kwh_th = 1.0 / (inp.cop * inp.slot_h * inp.pf)
        for t in _md_slots(inp):
            prob += billed >= inp.base_kva[t] + kva_per_kwh_th * q[t], f"billed_demand_{t}"
    keep = 1 - inp.tank_loss_per_slot
    for t in range(n):
        prob += q[t] - ch[t] + dis[t] + b[t] == net[t], f"heat_balance_{t}"
        prob += ch[t] <= q[t], f"tank_charged_by_heat_pump_{t}"
        prob += soc[(t + 1) % n] == keep * soc[t] + ch[t] - dis[t], f"tank_balance_{t}"
        prob += step[t] >= q[t] - q[t - 1], f"step_up_{t}"
        prob += step[t] >= q[t - 1] - q[t], f"step_down_{t}"

    prob.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=time_limit_s))
    if pulp.LpStatus[prob.status] != "Optimal":
        return None
    clean = lambda vs: [max(v.value() or 0.0, 0.0) for v in vs]
    return clean(q), clean(ch), clean(dis), clean(soc)


def solve(inp: DispatchInput, time_limit_s: float = TIME_LIMIT_S) -> DispatchPlan:
    """The day's cheapest plan that serves every slot's demand (SPEC §8, P0 LP).

    Never raises for an unworkable day: returns status "infeasible" with the reason in plain words.
    If the solver returns no optimum in time, returns the run-on-demand plan with status "fallback".
    """
    _validate(inp)
    over = _over_contract(inp)
    if over:
        return _infeasible(inp, "dispatch", over)
    result = _solve_lp(inp, time_limit_s)
    if result is None:
        fallback = baseline_run_on_demand(inp)
        return DispatchPlan(strategy="dispatch", status="fallback", slots=fallback.slots, totals=fallback.totals,
                            warnings=fallback.warnings, binding=fallback.binding,
                            message=f"The solver gave no optimum within {time_limit_s:g} s; "
                                    f"showing the run-on-demand plan instead.")
    return _assemble(inp, "dispatch", "optimal", "", *result)


# ---------------------------------------------------------------- comparing two plans
def diff_plans(old: DispatchPlan, new: DispatchPlan, threshold_kw: float = 1.0) -> PlanDiff:
    """Slots whose heat-pump, tank or boiler power moved by more than threshold_kw, and the separate total
    changes (new − old): rupees, fuel, heat-pump electricity, and the demand charge inside the rupees."""
    if old.totals is None or new.totals is None:
        raise ValueError("cannot diff a plan that has no slots (infeasible)")
    if len(old.slots) != len(new.slots):
        raise ValueError("plans cover a different number of slots")
    fields = ("hp_kw_th", "hp_to_tank_kw_th", "tank_to_process_kw_th", "boiler_kw_th")
    changed = tuple(a.slot for a, b in zip(old.slots, new.slots)
                    if any(abs(getattr(a, f) - getattr(b, f)) > threshold_kw for f in fields))
    return PlanDiff(changed_slots=changed,
                    cost_rs=new.totals.cost_rs - old.totals.cost_rs,
                    fuel_gj=new.totals.fuel_gj - old.totals.fuel_gj,
                    hp_elec_kwh=new.totals.hp_elec_kwh - old.totals.hp_elec_kwh,
                    demand_charge_rs=new.totals.demand_charge_rs - old.totals.demand_charge_rs)
