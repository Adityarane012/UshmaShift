"""One test per row of docs/SPEC_MODELS.md §9, same order, tolerance from the table.

Expected values are typed from the spec, never computed here. If one fails, the
engine is wrong — do not edit the number (engine/CLAUDE.md).
"""
import pytest

from ushma import boiler, carbon, config, heatpump, pinch, planner, recipes, tariff as tariff_mod
from ushma.types import Stream
from ushma.units import CP_WATER_MJ_PER_T_K

LAKH = 1e5
CRORE = 1e7


@pytest.fixture(scope="module")
def tariff(plant):
    """SPEC section 9 is the energy-only reference (D47): the tariff without wheeling or demand charge."""
    return tariff_mod.energy_only(config.load_tariff(plant.tariff_id))


@pytest.fixture(scope="module")
def plan(plant, tariff):
    return planner.staged(plant, tariff)


def _hp_rs_per_gj(plant, tariff, window):
    price = tariff_mod.price_rs_per_kwh(tariff, window, plant.pf)
    return heatpump.hp_rs_per_gj_useful(plant.hp_cop, plant.tank_loss_per_day, price)


def test_coal_heat_today(plant):
    assert plant.eff_base == pytest.approx(0.5525)
    got = boiler.coal_rs_per_gj_useful(plant.coal_rs_per_kg, plant.coal_gcv_kcal_per_kg, plant.eff_base)
    assert got == pytest.approx(865, abs=1)


def test_coal_heat_after_fixes(plant):
    assert plant.eff_after_fixes == pytest.approx(0.648)
    got = boiler.coal_rs_per_gj_useful(plant.coal_rs_per_kg, plant.coal_gcv_kcal_per_kg, plant.eff_after_fixes)
    assert got == pytest.approx(737, abs=1)


@pytest.mark.parametrize("window, expected", [("solar", 581), ("normal", 726), ("peak", 872)])
def test_heat_pump_rs_per_gj(plant, tariff, window, expected):
    assert _hp_rs_per_gj(plant, tariff, window) == pytest.approx(expected, abs=1)


def test_co2_per_gj_useful(plant):
    coal = carbon.co2_fuel_t_per_gj_useful(plant.fuel_ef_t_per_gj, plant.eff_after_fixes)
    hp = heatpump.co2_hp_t_per_gj_useful(plant.hp_cop, plant.grid_ef_t_per_mwh)
    assert coal == pytest.approx(0.140, abs=0.001)
    assert hp == pytest.approx(0.054, abs=0.001)
    assert 1 - hp / coal == pytest.approx(0.617, abs=0.001)


def _golden_case():
    case = config.load_golden_sanity_case()
    kg, lr = case["fabric_kg"], case["liquor_ratio"]
    total = sum(recipes.bath_heat_water_only_gj(kg, lr, t_fill, t_target) for _, t_fill, t_target in case["baths"])
    return case, kg, lr, total


def test_recipe_bath_heat():
    case, kg, _, total = _golden_case()
    assert total == pytest.approx(54.4, abs=0.1)
    assert total == pytest.approx(case["expected_total_gj"], abs=0.1)
    assert total * 1000 / kg == pytest.approx(6.80, abs=0.1)


def test_pinch_time_average(plant):
    case, kg, lr, total = _golden_case()
    cp = recipes.liquor_t(kg, lr) * CP_WATER_MJ_PER_T_K
    hot = [Stream(t, case["effluent_target_temp_c"], cp) for t in case["drain_temps_c"]]
    cold = [Stream(t_fill, t_target, cp) for _, t_fill, t_target in case["baths"]]
    r = pinch.problem_table(hot, cold, plant.pinch_dt_min_k)
    assert r.q_hot_min_gj == pytest.approx(14.2, abs=0.1)
    assert r.max_recovery_gj == pytest.approx(40.2, abs=0.1)
    assert r.max_recovery_gj / total == pytest.approx(0.74, abs=0.005)
    assert r.pinch_shifted_c == pytest.approx(35)
    # Not in the SPEC row: this case has zero heat flow all the way from 55 °C down to 35 °C shifted,
    # and needs no cold utility (a threshold problem). The row quotes the cold end.
    assert r.pinch_shifted_top_c == pytest.approx(55)
    assert r.q_cold_min_gj == pytest.approx(0, abs=1e-9)
    assert r.cold_duty_gj == pytest.approx(total)


def test_fuel_input_baseline(plan):
    assert plan.fuel_base_gj_per_day == pytest.approx(120.0, abs=0.05)
    assert plan.coal_base_t_per_day == pytest.approx(6.37, abs=0.05)


def test_fuel_after_stages(plan):
    assert plan.fuel_s1_gj_per_day == pytest.approx(102.3, abs=0.1)
    assert plan.fuel_s12_gj_per_day == pytest.approx(92.1, abs=0.1)
    assert plan.fuel_s3_gj_per_day == pytest.approx(63.4, abs=0.1)


def test_fuel_cost_baseline(plan):
    assert plan.fuel_cost_base_rs_per_year / CRORE == pytest.approx(1.89, abs=0.01)


def test_savings_stage_1_and_2(plan):
    assert plan.saving_s1_rs_per_year / LAKH == pytest.approx(27.9, abs=0.1)
    assert plan.saving_s2_rs_per_year / LAKH == pytest.approx(16.1, abs=0.1)
    assert plan.saving_s12_rs_per_year / LAKH == pytest.approx(44.0, abs=0.1)


def test_stage_3_net(plan):
    net = plan.s3_net_rs_per_year_by_window
    assert net["solar"] / LAKH == pytest.approx(9.6, abs=0.1)
    assert net["normal"] / LAKH == pytest.approx(0.7, abs=0.1)
    assert net["peak"] / LAKH == pytest.approx(-8.2, abs=0.1)
    assert plan.s3_net_pv_rs_per_year / LAKH == pytest.approx(25.1, abs=0.1)


def test_breakeven_capex(plan):
    assert plan.payback_target_years == 4
    assert plan.breakeven_capex_rs_run_window / LAKH == pytest.approx(38.3, abs=0.2)
    assert plan.breakeven_capex_rs_pv / CRORE == pytest.approx(1.01, abs=0.02)


def test_sec_final_energy(plan):
    assert plan.sec_base_mj_per_kg == pytest.approx(15.54, abs=0.02)
    assert plan.sec_s12_mj_per_kg == pytest.approx(12.05, abs=0.02)
    assert plan.sec_s3_mj_per_kg == pytest.approx(9.15, abs=0.02)


def test_co2_per_year(plan):
    assert plan.co2_base_t_per_year == pytest.approx(3855, abs=2)
    assert plan.co2_s12_t_per_year == pytest.approx(3020, abs=2)
    assert plan.co2_s3_grid_t_per_year == pytest.approx(2502, abs=2)
    assert plan.co2_s3_pv_t_per_year == pytest.approx(2164, abs=2)


def test_co2_intensity(plan):
    assert plan.co2_base_kg_per_kg_fabric == pytest.approx(1.46, abs=0.01)
    assert plan.co2_s12_kg_per_kg_fabric == pytest.approx(1.14, abs=0.01)
    assert plan.co2_s3_grid_kg_per_kg_fabric == pytest.approx(0.95, abs=0.01)
    assert plan.co2_s3_pv_kg_per_kg_fabric == pytest.approx(0.82, abs=0.01)


def test_heat_pump_electricity_and_power(plan):
    assert plan.hp_run_h == 8
    assert plan.hp_elec_kwh_per_day == pytest.approx(1518, abs=2)
    assert plan.hp_kw_e == pytest.approx(190, abs=2)
    assert plan.hp_kw_th == pytest.approx(645, abs=2)


def test_tank_size(plan):
    assert plan.tank_m3 == pytest.approx(73.9, abs=0.2)
