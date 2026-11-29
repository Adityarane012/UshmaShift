"""E4 Fuel-Switch Planner: staged plan, breakeven capex, payback (SPEC §9; model in reference/golden.py).

Top-down model (D18): it uses the plant's assumed low-temperature share, not the
bottom-up demand from E1. The dispatcher (E5) works from E1 instead, so the two
will not match exactly; the 30-day evaluation replaces these estimates.

Prices include wheeling, and the verdict subtracts the demand charge the heat pump adds (D47, SPEC §8a).
With `tariff.energy_only` the staged figures are the SPEC §9 golden reference.
"""
from __future__ import annotations

import math

from ushma import boiler, carbon, dispatch, heatpump, storage, tariff as tariff_mod
from ushma.types import (DemandHeadroom, Plant, Stage3Breakdown, Stage3Decision, Stage3Footprint, StagedPlan, Tariff,
                         Verdict)
from ushma.units import KWH_PER_GJ, MJ_PER_KWH, SLOTS_PER_DAY, gcv_mj_per_kg


def sec_mj_per_kg(fuel_gj_per_day: float, elec_kwh_per_day: float, fabric_t_per_day: float) -> float:
    """SEC (final energy) = (fuel_gj × 1000 + elec_kwh × 3.6) / kg_fabric   [MJ/kg fabric]  (SPEC §9)."""
    return (fuel_gj_per_day * 1000 + elec_kwh_per_day * MJ_PER_KWH) / (fabric_t_per_day * 1000)


def breakeven_capex_rs(net_saving_rs_per_year: float, payback_target_years: float) -> float:
    """breakeven_capex_rs = net_saving_rs_per_year × payback_target_years   [₹]  (D6).

    The most the owner can pay and still meet the payback target. ≤ 0 means "not yet".
    """
    return net_saving_rs_per_year * payback_target_years


def simple_payback_years(quote_rs: float, net_saving_rs_per_year: float) -> float | None:
    """simple_payback_years = quote_rs / net_saving_rs_per_year   [years]  (D20).

    None when the net saving is zero or negative: the investment never pays back.
    """
    if net_saving_rs_per_year <= 0:
        return None
    return quote_rs / net_saving_rs_per_year


def staged(plant: Plant, tariff: Tariff, season: str = tariff_mod.ANNUAL_AVERAGE) -> StagedPlan:
    """Stages 1–3 for one plant under one tariff (SPEC §9).

    Its Stage 3 rupees are energy only (wheeling included when the tariff has it) and carry no demand charge: the Planner's
    verdict and published net come from `stage3_decision` (SPEC §8a).

        E    = F0 × η0                        useful heat, GJ/day    (F0 = fabric_t × fuel_mj_per_kg)
        low  = low_temp_share × E
        rec  = recovery_share × low            Stage 2
        hp   = hp_share × (low − rec)          Stage 3
        F1 = E/η1    F2 = (E − rec)/η1    F3 = (E − rec − hp)/η1          fuel, GJ/day
        hp_kwh_e  = hp × 277.78 / COP × (1 + tank_loss)
        net_s3(w) = (F2 − F3) × coal_rs_per_gj_fuel − hp_kwh_e × price_rs_per_kwh(w)     ₹/day
        tank_m3   = hp_kwh_th × (24 − run_h)/24 / (1.163 × ΔT)

    η0, η1 are boiler × distribution efficiency before and after Stage 1 fixes.
    Stage 3 rupees are computed per tariff window as if all heat-pump electricity
    were bought in that window, plus one case on PV at pv_rs_per_kwh.
    """
    p = plant
    days = p.operating_days_per_year
    eta0, eta1 = p.eff_base, p.eff_after_fixes

    fuel_base = p.fabric_t_per_day * p.fuel_mj_per_kg_fabric          # t × MJ/kg = GJ/day
    useful = fuel_base * eta0
    low = p.low_temp_share * useful
    recovered = p.recovery_share_of_low_temp * low
    hp_heat = p.hp_share_of_remaining_low * (low - recovered)
    fuel_s1 = useful / eta1
    fuel_s12 = (useful - recovered) / eta1
    fuel_s3 = (useful - recovered - hp_heat) / eta1

    hp_elec_kwh = hp_heat * heatpump.hp_elec_kwh_per_gj_useful(p.hp_cop, p.tank_loss_per_day)
    base_elec_kwh = p.plant_kwh_per_kg_fabric * p.fabric_t_per_day * 1000
    rs_per_gj_fuel = boiler.coal_rs_per_gj_fuel(p.coal_rs_per_kg, p.coal_gcv_kcal_per_kg)

    fuel_saved_s3_rs_per_day = (fuel_s12 - fuel_s3) * rs_per_gj_fuel
    net_by_window = {
        w: (fuel_saved_s3_rs_per_day
            - hp_elec_kwh * tariff_mod.price_rs_per_kwh(tariff, w, p.pf, season)) * days
        for w in dict.fromkeys(win.name for win in tariff.windows)
    }
    net_pv = (fuel_saved_s3_rs_per_day - hp_elec_kwh * p.pv_rs_per_kwh) * days

    def co2(fuel_gj: float, grid_kwh: float) -> float:
        return carbon.co2_t_per_day(fuel_gj, p.fuel_ef_t_per_gj, grid_kwh, p.grid_ef_t_per_mwh)

    co2_base = co2(fuel_base, base_elec_kwh)
    co2_s12 = co2(fuel_s12, base_elec_kwh)
    co2_s3_grid = co2(fuel_s3, base_elec_kwh + hp_elec_kwh)
    co2_s3_pv = co2(fuel_s3, base_elec_kwh)

    run_h = tariff_mod.window_hours(tariff, p.hp_run_window)
    hp_heat_kwh_th = hp_heat * KWH_PER_GJ

    return StagedPlan(
        useful_gj_per_day=useful, low_temp_gj_per_day=low,
        recovered_gj_per_day=recovered, hp_heat_gj_per_day=hp_heat,
        fuel_base_gj_per_day=fuel_base, fuel_s1_gj_per_day=fuel_s1,
        fuel_s12_gj_per_day=fuel_s12, fuel_s3_gj_per_day=fuel_s3,
        coal_base_t_per_day=boiler.coal_t_per_day(fuel_base, p.coal_gcv_kcal_per_kg),
        fuel_cost_base_rs_per_year=fuel_base * rs_per_gj_fuel * days,
        saving_s1_rs_per_year=(fuel_base - fuel_s1) * rs_per_gj_fuel * days,
        saving_s2_rs_per_year=(fuel_s1 - fuel_s12) * rs_per_gj_fuel * days,
        saving_s12_rs_per_year=(fuel_base - fuel_s12) * rs_per_gj_fuel * days,
        s3_net_rs_per_year_by_window=net_by_window,
        s3_net_pv_rs_per_year=net_pv,
        payback_target_years=p.payback_target_years,
        breakeven_capex_rs_run_window=breakeven_capex_rs(net_by_window[p.hp_run_window], p.payback_target_years),
        breakeven_capex_rs_pv=breakeven_capex_rs(net_pv, p.payback_target_years),
        sec_base_mj_per_kg=sec_mj_per_kg(fuel_base, base_elec_kwh, p.fabric_t_per_day),
        sec_s12_mj_per_kg=sec_mj_per_kg(fuel_s12, base_elec_kwh, p.fabric_t_per_day),
        sec_s3_mj_per_kg=sec_mj_per_kg(fuel_s3, base_elec_kwh + hp_elec_kwh, p.fabric_t_per_day),
        co2_base_t_per_year=co2_base * days, co2_s12_t_per_year=co2_s12 * days,
        co2_s3_grid_t_per_year=co2_s3_grid * days, co2_s3_pv_t_per_year=co2_s3_pv * days,
        co2_base_kg_per_kg_fabric=carbon.co2_kg_per_kg_fabric(co2_base, p.fabric_t_per_day),
        co2_s12_kg_per_kg_fabric=carbon.co2_kg_per_kg_fabric(co2_s12, p.fabric_t_per_day),
        co2_s3_grid_kg_per_kg_fabric=carbon.co2_kg_per_kg_fabric(co2_s3_grid, p.fabric_t_per_day),
        co2_s3_pv_kg_per_kg_fabric=carbon.co2_kg_per_kg_fabric(co2_s3_pv, p.fabric_t_per_day),
        hp_elec_kwh_per_day=hp_elec_kwh, hp_run_h=run_h,
        hp_kw_e=hp_elec_kwh / run_h, hp_kw_th=hp_heat_kwh_th / run_h,
        tank_m3=storage.tank_m3_for(hp_heat_kwh_th, run_h, p.tank_delta_t_k),
    )


# ---------------------------------------------------------------- Phase 5: verdict, flip price, window costs (D36)
MONTHS_PER_YEAR = 12

PV_WINDOW = "pv"
"""Run-window name for heat-pump electricity from the plant's own solar (priced at pv_rs_per_kwh)."""


def window_price_rs_per_kwh(plant: Plant, tariff: Tariff, window: str,
                            season: str = tariff_mod.ANNUAL_AVERAGE) -> float:
    """Electricity price the heat pump pays when it runs in `window`   [₹/kWh]  (SPEC §1).

    'pv' is the plant's own solar at pv_rs_per_kwh; any other name is a tariff window.
    """
    if window == PV_WINDOW:
        return plant.pv_rs_per_kwh
    return tariff_mod.price_rs_per_kwh(tariff, window, plant.pf, season)


def window_names(tariff: Tariff) -> list[str]:
    """Tariff window names in day order, then 'pv'."""
    return list(dict.fromkeys(w.name for w in tariff.windows)) + [PV_WINDOW]


def run_window_rs_per_gj(plant: Plant, tariff: Tariff, window: str,
                         season: str = tariff_mod.ANNUAL_AVERAGE) -> float:
    """Heat-pump cost of one GJ of useful heat if run in `window`   [₹/GJ useful]  (SPEC §3).

        277.78 / COP × (1 + tank_loss) × price_rs_per_kwh(window)
    """
    return heatpump.hp_rs_per_gj_useful(plant.hp_cop, plant.tank_loss_per_day,
                                        window_price_rs_per_kwh(plant, tariff, window, season))


def stage3_breakdown(plant: Plant, tariff: Tariff, window: str,
                     season: str = tariff_mod.ANNUAL_AVERAGE) -> Stage3Breakdown:
    """Stage 3 split into fuel saved, electricity added and net, for one run window (SPEC §9).

        fuel_saved_gj_per_day = F2 − F3
        fuel_saved_rs_per_year = fuel_saved_gj_per_day × coal_rs_per_gj_fuel × operating_days
        electricity_cost_rs_per_year = hp_elec_kwh_per_day × price_rs_per_kwh(window) × operating_days
    """
    plan = staged(plant, tariff, season)
    days = plant.operating_days_per_year
    saved_gj = plan.fuel_s12_gj_per_day - plan.fuel_s3_gj_per_day
    saved_rs = saved_gj * boiler.coal_rs_per_gj_fuel(plant.coal_rs_per_kg, plant.coal_gcv_kcal_per_kg) * days
    elec_rs = plan.hp_elec_kwh_per_day * window_price_rs_per_kwh(plant, tariff, window, season) * days
    return Stage3Breakdown(window=window, fuel_saved_gj_per_day=saved_gj, fuel_saved_rs_per_year=saved_rs,
                           electricity_added_kwh_per_day=plan.hp_elec_kwh_per_day,
                           electricity_cost_rs_per_year=elec_rs, net_rs_per_year=saved_rs - elec_rs)


def demand_headroom(plant: Plant, tariff: Tariff) -> DemandHeadroom:
    """Free demand headroom and the heat-pump sizes it and the contract demand allow   [kVA, kW_th]  (SPEC §8a, D47).

        base_md   = the plant's own maximum demand over the counted slots
        base_peak = the plant's own highest load in any slot          (the contract binds all day)
        floor     = billing_floor_frac × contract_demand
        headroom  = max(floor − base_md, 0)
        fit_kw_th = headroom × pf × COP          cap_kw_th = max(contract_demand − base_peak, 0) × pf × COP

        headroom_charge_rs_per_year = 12 × demand rate × headroom
    The headroom is free only if the contract demand exists with or without the heat pump; the last figure is what it
    costs if the plant takes the contract for the heat pump (D47).
    Without a demand charge there is no floor, so headroom, fit and charge are 0.
    """
    profile = dispatch.base_kva_profile(plant, SLOTS_PER_DAY)
    counted = tariff_mod.md_slots(tariff, SLOTS_PER_DAY)
    base_md = max((kva for kva, on in zip(profile, counted) if on), default=0.0)
    floor = tariff_mod.billing_floor_kva(tariff, plant.contract_kva)
    headroom = max(floor - base_md, 0.0)
    kw_th_per_kva = plant.pf * plant.hp_cop
    charge = MONTHS_PER_YEAR * (tariff.demand_rs_per_kva_month or 0.0) * headroom
    return DemandHeadroom(contract_kva=plant.contract_kva, floor_kva=floor, base_md_kva=base_md, headroom_kva=headroom,
                          headroom_charge_rs_per_year=charge,
                          fit_kw_th=headroom * kw_th_per_kva,
                          cap_kw_th=max(plant.contract_kva - max(profile), 0.0) * kw_th_per_kva)


def _counts_for_demand(tariff: Tariff, window: str) -> bool:
    """Whether a heat pump run in `window` can set the maximum demand: the window overlaps the counted hours.
    The plant's own solar is behind the meter (assumption, D47), so it never does."""
    if window == PV_WINDOW or tariff_mod.demand_rs_per_kva_day(tariff) <= 0:
        return False
    return any(w.name == window and w.start_min < tariff.md_end_min and w.end_min > tariff.md_start_min
               for w in tariff.windows)


def planned_hp_kw_th(plant: Plant, tariff: Tariff, window: str, season: str = tariff_mod.ANNUAL_AVERAGE) -> float:
    """The planner's heat-pump size for a run window: Stage 3 heat over that window's hours   [kW_th]  (SPEC §9).
    Own solar runs in the plant's configured window."""
    run = plant.hp_run_window if window == PV_WINDOW else window
    return staged(plant, tariff, season).hp_heat_gj_per_day * KWH_PER_GJ / tariff_mod.window_hours(tariff, run)


def _added_demand_rs_per_year(plant: Plant, tariff: Tariff, window: str, hp_kw_th: float) -> float:
    """12 × rate × [max(base_md + hp_kva, floor) − max(base_md, floor)]   [₹/yr]  (SPEC §8a).

    The heat pump is assumed to coincide with the plant's own peak.
    """
    if not _counts_for_demand(tariff, window):
        return 0.0
    h = demand_headroom(plant, tariff)
    with_hp = h.base_md_kva + hp_kw_th / plant.hp_cop / plant.pf
    added = max(with_hp, h.floor_kva) - max(h.base_md_kva, h.floor_kva)
    return MONTHS_PER_YEAR * tariff.demand_rs_per_kva_month * added


def stage3_at_size(plant: Plant, tariff: Tariff, window: str, hp_kw_th: float,
                   season: str = tariff_mod.ANNUAL_AVERAGE) -> Stage3Breakdown:
    """Stage 3 with a heat pump of `hp_kw_th`, run in `window`, with the demand charge it adds (SPEC §8a).

    Fuel saved and electricity are the §9 figures scaled by hp_kw_th over the planner's own size for that window.
    """
    full = stage3_breakdown(plant, tariff, window, season)
    size = planned_hp_kw_th(plant, tariff, window, season)
    share = hp_kw_th / size if size > 0 else 0.0
    saved_rs = full.fuel_saved_rs_per_year * share
    elec_rs = full.electricity_cost_rs_per_year * share
    demand_rs = _added_demand_rs_per_year(plant, tariff, window, hp_kw_th)
    return Stage3Breakdown(
        window=window, fuel_saved_gj_per_day=full.fuel_saved_gj_per_day * share, fuel_saved_rs_per_year=saved_rs,
        electricity_added_kwh_per_day=full.electricity_added_kwh_per_day * share, electricity_cost_rs_per_year=elec_rs,
        net_rs_per_year=saved_rs - elec_rs - demand_rs, hp_kw_th=hp_kw_th, demand_charge_rs_per_year=demand_rs)


def stage3_decision(plant: Plant, tariff: Tariff, window: str,
                    season: str = tariff_mod.ANNUAL_AVERAGE) -> Stage3Decision:
    """The heat-pump size the verdict is taken on (SPEC §8a, D47).

        top         = min(planner size, cap_kw_th)                      every window, own solar included
        recommended = fit_kw_th when 0 < fit_kw_th < top and net(fit_kw_th) ≥ net(top), else top
    A window with no demand charge (own solar, or no time in the counted hours) recommends top. When electricity itself
    loses, the part that adds no demand charge is the smaller loss, so the net passes through zero at the flip price.
    size_limit says why the recommended size is below the planner's own.
    """
    size = planned_hp_kw_th(plant, tariff, window, season)
    capped = _counts_for_demand(tariff, window)
    h = demand_headroom(plant, tariff)
    top = min(size, h.cap_kw_th)
    planned = stage3_at_size(plant, tariff, window, top, season)
    over_contract = "contract_demand" if top < size * (1 - 1e-9) else None
    if capped and 0 < h.fit_kw_th < top * (1 - 1e-9):
        fits = stage3_at_size(plant, tariff, window, h.fit_kw_th, season)
        if fits.net_rs_per_year >= planned.net_rs_per_year:
            return Stage3Decision(window=window, planned=planned, recommended=fits, size_limit="demand_charge")
    return Stage3Decision(window=window, planned=planned, recommended=planned, size_limit=over_contract)


def stage3_footprint(plant: Plant, plan: StagedPlan, share: float) -> Stage3Footprint:
    """Fuel, electricity, SEC and CO2 with `share` of Stage 3's heat pump built (SPEC §8a): linear between Stages 1–2 and 3.

        fuel_gj = F2 − share × (F2 − F3) ;  hp_kwh_e = share × Stage 3's ;  SEC and CO2 as in SPEC §9   [GJ/day, MJ/kg, t]
    """
    fuel = plan.fuel_s12_gj_per_day - share * (plan.fuel_s12_gj_per_day - plan.fuel_s3_gj_per_day)
    hp_kwh = share * plan.hp_elec_kwh_per_day
    base_kwh = plant.plant_kwh_per_kg_fabric * plant.fabric_t_per_day * 1000
    co2 = carbon.co2_t_per_day(fuel, plant.fuel_ef_t_per_gj, base_kwh + hp_kwh, plant.grid_ef_t_per_mwh)
    return Stage3Footprint(
        fuel_gj_per_day=fuel, hp_elec_kwh_per_day=hp_kwh,
        sec_mj_per_kg=sec_mj_per_kg(fuel, base_kwh + hp_kwh, plant.fabric_t_per_day),
        co2_t_per_year=co2 * plant.operating_days_per_year,
        co2_kg_per_kg_fabric=carbon.co2_kg_per_kg_fabric(co2, plant.fabric_t_per_day))


def _coal_at_zero_net(plant: Plant, saved_gj_per_day: float, cost_rs_per_year: float) -> float:
    """coal_rs_per_kg at which the coal saved is worth cost_rs_per_year:
    coal = cost × gcv_mj_per_kg / (saved_gj_per_day × operating_days × 1000)."""
    return cost_rs_per_year * gcv_mj_per_kg(plant.coal_gcv_kcal_per_kg) / (
        saved_gj_per_day * plant.operating_days_per_year * 1000)


def flip_coal_rs_per_kg(plant: Plant, tariff: Tariff, window: str,
                        season: str = tariff_mod.ANNUAL_AVERAGE) -> float | None:
    """Coal price above which a heat pump run in `window` saves money   [₹/kg]  (D36, D47).

    Net is linear in the coal price, so it is solved directly. A size that adds no demand charge is the first to pay:
    where one exists the flip is the energy price alone (wheeling included),

        coal* = hp_elec_kwh × price × gcv_mj_per_kg / (fuel_saved_gj × 1000)

    and where none does, the planned size's demand charge is added to its electricity cost.
    Independent of the plant's own coal price and of the payback target. None when Stage 3 saves no fuel.
    """
    d = stage3_decision(plant, tariff, window, season)
    part = d.planned
    if part.fuel_saved_gj_per_day <= 0:
        return None
    free = _counts_for_demand(tariff, window) and demand_headroom(plant, tariff).fit_kw_th > 0
    demand = 0.0 if free else part.demand_charge_rs_per_year
    return _coal_at_zero_net(plant, part.fuel_saved_gj_per_day, part.electricity_cost_rs_per_year + demand)


def full_size_coal_rs_per_kg(plant: Plant, tariff: Tariff, window: str,
                             season: str = tariff_mod.ANNUAL_AVERAGE) -> float | None:
    """Coal price above which the planned size beats the size that fits under the billing floor   [₹/kg]  (SPEC §8a).

        coal at which   net(top) − net(fit) = 0
    None when there is no such pair: no demand charge on this window, or the whole size already fits.
    """
    if not _counts_for_demand(tariff, window):
        return None
    h = demand_headroom(plant, tariff)
    size = planned_hp_kw_th(plant, tariff, window, season)
    top = min(size, h.cap_kw_th)
    if not 0 < h.fit_kw_th < top * (1 - 1e-9):
        return None
    big = stage3_at_size(plant, tariff, window, top, season)
    fits = stage3_at_size(plant, tariff, window, h.fit_kw_th, season)
    extra_gj = big.fuel_saved_gj_per_day - fits.fuel_saved_gj_per_day
    if extra_gj <= 0:
        return None
    extra_cost = (big.electricity_cost_rs_per_year - fits.electricity_cost_rs_per_year
                  + big.demand_charge_rs_per_year - fits.demand_charge_rs_per_year)
    return _coal_at_zero_net(plant, extra_gj, extra_cost)


def verdict(net_rs_per_year: float, payback_target_years: float, quote_rs: float | None = None) -> Verdict:
    """Go / go if / not yet for one run window (D6, D20, D36).

    net ≤ 0                         not_yet       (a quote changes nothing; payback never)
    net > 0, no quote               go_if_at_most (breakeven_capex_rs = net × payback_target_years)
    net > 0, payback ≤ target       go            (a quote equal to the breakeven gives payback = target)
    net > 0, payback > target       go_if_at_most with gap_rs = quote − breakeven_capex_rs
    payback = quote / net, relative tolerance 1e-9 on the comparison with the target.
    """
    if not math.isfinite(net_rs_per_year) or not math.isfinite(payback_target_years) or payback_target_years <= 0:
        raise ValueError("net saving and payback target must be finite, and the target positive")
    if quote_rs is not None and (not math.isfinite(quote_rs) or quote_rs <= 0):
        raise ValueError(f"quote must be a positive number of rupees, got {quote_rs}")
    breakeven = breakeven_capex_rs(net_rs_per_year, payback_target_years)
    if net_rs_per_year <= 0:
        reason = "window_dearer_than_coal" if net_rs_per_year < 0 else "no_saving"
        return Verdict("not_yet", breakeven, None, None, (reason,))
    if quote_rs is None:
        return Verdict("go_if_at_most", breakeven, None, None, ())
    years = quote_rs / net_rs_per_year
    if years <= payback_target_years * (1 + 1e-9):
        return Verdict("go", breakeven, years, None, ())
    return Verdict("go_if_at_most", breakeven, years, quote_rs - breakeven, ())
