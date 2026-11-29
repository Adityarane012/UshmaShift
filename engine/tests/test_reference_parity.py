"""The engine must agree with reference/golden.py to float precision, not just to SPEC tolerances.

Catches a drift that hides inside a ±0.1 tolerance. Imports the frozen reference read-only.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

from ushma import config, planner, tariff as tariff_mod

_PATH = Path(__file__).resolve().parents[2] / "reference" / "golden.py"
_spec = importlib.util.spec_from_file_location("golden_reference", _PATH)
golden = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = golden      # dataclasses needs the module registered
_spec.loader.exec_module(golden)


@pytest.fixture(scope="module")
def tariff(plant):
    """SPEC section 9 is the energy-only reference (D47): the tariff without wheeling or demand charge."""
    return tariff_mod.energy_only(config.load_tariff(plant.tariff_id))


@pytest.fixture(scope="module")
def plan(plant, tariff):
    return planner.staged(plant, tariff)


def test_staged_matches_reference(plan):
    r = golden.staged()
    pairs = [
        (plan.useful_gj_per_day, r["useful_gj"]),
        (plan.low_temp_gj_per_day, r["low_gj"]),
        (plan.recovered_gj_per_day, r["recovered_gj"]),
        (plan.hp_heat_gj_per_day, r["hp_heat_gj"]),
        (plan.fuel_base_gj_per_day, r["fuel_gj"]["F0"]),
        (plan.fuel_s1_gj_per_day, r["fuel_gj"]["F1"]),
        (plan.fuel_s12_gj_per_day, r["fuel_gj"]["F2"]),
        (plan.fuel_s3_gj_per_day, r["fuel_gj"]["F3"]),
        (plan.coal_base_t_per_day, r["coal_t_per_day"]),
        (plan.fuel_cost_base_rs_per_year, r["fuel_cost_rs_yr"]),
        (plan.saving_s1_rs_per_year, r["save_rs_yr"]["s1"]),
        (plan.saving_s2_rs_per_year, r["save_rs_yr"]["s2"]),
        (plan.saving_s12_rs_per_year, r["save_rs_yr"]["s12"]),
        (plan.s3_net_rs_per_year_by_window["solar"], r["save_rs_yr"]["s3_solar"]),
        (plan.s3_net_rs_per_year_by_window["normal"], r["save_rs_yr"]["s3_normal"]),
        (plan.s3_net_rs_per_year_by_window["peak"], r["save_rs_yr"]["s3_peak"]),
        (plan.s3_net_pv_rs_per_year, r["save_rs_yr"]["s3_pv"]),
        (plan.breakeven_capex_rs_run_window, r["breakeven_capex_rs_4yr"]["solar"]),
        (plan.breakeven_capex_rs_pv, r["breakeven_capex_rs_4yr"]["pv"]),
        (plan.sec_base_mj_per_kg, r["sec_mj_per_kg"]["base"]),
        (plan.sec_s12_mj_per_kg, r["sec_mj_per_kg"]["s12"]),
        (plan.sec_s3_mj_per_kg, r["sec_mj_per_kg"]["s3"]),
        (plan.co2_base_t_per_year, r["co2_t_yr"]["base"]),
        (plan.co2_s12_t_per_year, r["co2_t_yr"]["s12"]),
        (plan.co2_s3_grid_t_per_year, r["co2_t_yr"]["s3_grid"]),
        (plan.co2_s3_pv_t_per_year, r["co2_t_yr"]["s3_pv"]),
        (plan.co2_base_kg_per_kg_fabric, r["co2_kg_per_kg"]["base"]),
        (plan.co2_s3_pv_kg_per_kg_fabric, r["co2_kg_per_kg"]["s3_pv"]),
        (plan.hp_elec_kwh_per_day, r["hp_kwh_day"]),
        (plan.hp_kw_e, r["hp_kw_e"]),
        (plan.hp_kw_th, r["hp_kw_th"]),
        (plan.tank_m3, r["tank_m3"]),
    ]
    for i, (ours, theirs) in enumerate(pairs):
        assert ours == pytest.approx(theirs, rel=1e-9), f"pair {i}"
