"""E4 Fuel-Switch Planner: staged plan, breakeven capex, payback (SPEC §9; model in reference/golden.py).

Top-down model (D18): it uses the plant's assumed low-temperature share, not the
bottom-up demand from E1. The dispatcher (E5) works from E1 instead, so the two
will not match exactly; the 30-day evaluation replaces these estimates.
"""
from __future__ import annotations

import math

from ushma import boiler, carbon, heatpump, storage, tariff as tariff_mod
from ushma.types import Plant, Stage3Breakdown, StagedPlan, Tariff, Verdict
from ushma.units import KWH_PER_GJ, MJ_PER_KWH, gcv_mj_per_kg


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


def flip_coal_rs_per_kg(plant: Plant, tariff: Tariff, window: str,
                        season: str = tariff_mod.ANNUAL_AVERAGE) -> float | None:
    """Coal price at which running the heat pump in `window` saves exactly nothing   [₹/kg]  (D36).

    Stage 3 net is linear in the coal price, so it can be solved directly:

        fuel_saved_gj × (coal / gcv_mj_per_kg) × 1000  =  hp_elec_kwh × price_rs_per_kwh(window)
        coal* = hp_elec_kwh × price × gcv_mj_per_kg / (fuel_saved_gj × 1000)

    Above coal* the heat pump saves money in that window, below it it does not. Independent of the plant's
    own coal price and of the payback target. None when Stage 3 saves no fuel (nothing to flip).
    """
    plan = staged(plant, tariff, season)
    saved_gj = plan.fuel_s12_gj_per_day - plan.fuel_s3_gj_per_day
    if saved_gj <= 0:
        return None
    price = window_price_rs_per_kwh(plant, tariff, window, season)
    return plan.hp_elec_kwh_per_day * price * gcv_mj_per_kg(plant.coal_gcv_kcal_per_kg) / (saved_gj * 1000)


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
