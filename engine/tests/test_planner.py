import dataclasses

import pytest

from ushma import planner


def test_stages_only_reduce_fuel(plan):
    assert plan.recovered_gj_per_day + plan.hp_heat_gj_per_day <= plan.low_temp_gj_per_day
    assert plan.fuel_base_gj_per_day > plan.fuel_s1_gj_per_day > plan.fuel_s12_gj_per_day > plan.fuel_s3_gj_per_day


def test_window_order(plan):
    net = plan.s3_net_rs_per_year_by_window
    assert net["solar"] > net["normal"] > net["peak"]


def test_flat_tariff_has_one_window(plant, flat_tariff):
    flat_plant = dataclasses.replace(plant, hp_run_window="flat")
    assert list(planner.staged(flat_plant, flat_tariff).s3_net_rs_per_year_by_window) == ["flat"]


def test_cheap_coal_gives_not_yet(plant, tariff):
    """D6: at Rs 7/kg coal the heat pump loses money even in solar hours."""
    cheap = planner.staged(dataclasses.replace(plant, coal_rs_per_kg=7.0), tariff)
    dear = planner.staged(dataclasses.replace(plant, coal_rs_per_kg=12.0), tariff)
    assert cheap.breakeven_capex_rs_run_window < 0
    assert dear.breakeven_capex_rs_run_window > 0


def test_seasonal_rebate_changes_rupees_not_energy(plant, tariff, plan):
    """Invariant 2: a cheaper window moves rupees only; kWh, fuel and CO2 stay put."""
    winter = planner.staged(plant, tariff, season="oct_mar")
    assert winter.s3_net_rs_per_year_by_window["solar"] > plan.s3_net_rs_per_year_by_window["solar"]
    assert winter.hp_elec_kwh_per_day == plan.hp_elec_kwh_per_day
    assert winter.fuel_s3_gj_per_day == plan.fuel_s3_gj_per_day
    assert winter.co2_s3_grid_t_per_year == plan.co2_s3_grid_t_per_year


def test_breakeven_and_payback():
    assert planner.breakeven_capex_rs(1_000_000, 4) == 4_000_000
    assert planner.simple_payback_years(3_000_000, 1_000_000) == 3
    assert planner.simple_payback_years(3_000_000, 0) is None
    assert planner.simple_payback_years(3_000_000, -5) is None


def test_sec():
    assert planner.sec_mj_per_kg(120.0, 1200.0, 8.0) == pytest.approx(15.54)
