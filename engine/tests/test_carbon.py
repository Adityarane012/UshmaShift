"""Tests for ushma.carbon, written from SPEC_MODELS.md §2 and §9, DECISIONS D4/D7 and CLAUDE.md invariants 2, 6, 7.

Expected values are typed from the SPEC (arithmetic in the comments), never produced by calling the module.
Names carry units: _gj, _kwh, _t_per_gj, _t_per_mwh.
"""
import inspect
import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ushma import carbon
from ushma import tariff as tariff_mod
from ushma.types import PROVENANCES, derive_provenance

# SPEC §2 / D7 emission factors and SPEC header conversions. These mirror config/plant_reference.yaml;
# test_factors_in_config_match_spec checks that the config really carries them.
FUEL_EF_T_PER_GJ = 0.0906        # SPEC §2, D7: CEA Indian coal, GCV basis
GRID_EF_T_PER_MWH = 0.675        # D7: CEA v22 FY 2025-26
KWH_PER_GJ = 277.78              # SPEC header: GJ = 277.78 kWh
KWH_PER_MWH = 1000.0

_NON_FINITE = [float("nan"), float("inf"), float("-inf")]


def _raises_or_propagates(fn, *args):
    """A bad input must raise (ValueError, or ZeroDivisionError for a zero divisor), or the result must be visibly
    non-finite. Never a finite wrong number."""
    try:
        out = fn(*args)
    except (ValueError, ZeroDivisionError):
        return True
    return not math.isfinite(out)


finite = dict(allow_nan=False, allow_infinity=False)
_amount = st.floats(min_value=0.0, max_value=1e9, **finite)         # GJ/day or kWh/day
_factor = st.floats(min_value=0.0, max_value=10.0, **finite)        # t per GJ or t per MWh
_eff = st.floats(min_value=0.05, max_value=1.0, **finite)
PROP = settings(deadline=10_000, max_examples=50)


# =============================================================== existing tests (kept)
def test_fuel_co2_per_useful_gj():
    assert carbon.co2_fuel_t_per_gj_useful(0.0906, 0.648) == pytest.approx(0.0906 / 0.648)
    with pytest.raises(ValueError):
        carbon.co2_fuel_t_per_gj_useful(0.0906, 1.2)


def test_scope_1_plus_2():
    assert carbon.co2_t_per_day(100, 0.0906, 1000, 0.675) == pytest.approx(9.06 + 0.675)
    assert carbon.co2_t_per_day(0, 0.0906, 1000, 0.675) == pytest.approx(0.675)


def test_intensity():
    assert carbon.co2_kg_per_kg_fabric(11.682, 8.0) == pytest.approx(1.46025)


# =============================================================== SPEC §2: co2_coal_t_per_gj_useful
def test_coal_co2_per_gj_useful_equation():
    # SPEC §2 line 26: 0.0906 / (η_boiler x η_distribution). Reference after fixes: 0.72 x 0.90 = 0.648.
    # 0.0906 / 0.648 = 0.139815
    assert carbon.co2_fuel_t_per_gj_useful(0.0906, 0.648) == pytest.approx(0.139815, abs=1e-6)


def test_coal_co2_today_efficiency():
    # SPEC §2 line 26 at today's η = 0.65 x 0.85 = 0.5525 (SPEC §9 row 1): 0.0906 / 0.5525 = 0.163982
    assert carbon.co2_fuel_t_per_gj_useful(0.0906, 0.5525) == pytest.approx(0.163982, abs=1e-6)


def test_golden_coal_co2_after_fixes():
    # SPEC §9 "CO2 coal (after fixes)": 0.140 t per GJ useful, tolerance ±0.001
    assert carbon.co2_fuel_t_per_gj_useful(0.0906, 0.648) == pytest.approx(0.140, abs=0.001)


def test_coal_co2_unit_efficiency_returns_emission_factor():
    # SPEC §2 line 26: η = 1 -> useful heat equals fuel heat -> 0.0906 / 1 = 0.0906
    assert carbon.co2_fuel_t_per_gj_useful(0.0906, 1.0) == pytest.approx(0.0906)


def test_coal_co2_zero_emission_factor():
    # SPEC §2 line 26: 0 / 0.648 = 0
    assert carbon.co2_fuel_t_per_gj_useful(0.0, 0.648) == 0.0


def test_coal_co2_imported_coal_factor_is_just_another_input():
    # D7: imported coal 0.0852 t/GJ (config). 0.0852 / 0.648 = 0.131481
    assert carbon.co2_fuel_t_per_gj_useful(0.0852, 0.648) == pytest.approx(0.131481, abs=1e-6)


def test_coal_co2_better_efficiency_means_less_co2_per_useful_gj():
    # SPEC §2 line 26: the efficiency is in the denominator. 0.5525 -> 0.648 lowers CO2 per useful GJ.
    assert carbon.co2_fuel_t_per_gj_useful(0.0906, 0.648) < carbon.co2_fuel_t_per_gj_useful(0.0906, 0.5525)


@pytest.mark.parametrize("eff", [0.0, -0.5, 1.2, float("nan"), float("inf")])
def test_coal_co2_invalid_efficiency_never_a_finite_number(eff):
    # SPEC §2 line 26: η is a fraction in (0, 1]. 0 divides by zero; >1 and <0 are physically impossible.
    assert _raises_or_propagates(carbon.co2_fuel_t_per_gj_useful, 0.0906, eff)


@pytest.mark.parametrize("bad", [-0.0906, float("nan"), float("inf"), float("-inf")])
def test_coal_co2_invalid_emission_factor_never_a_finite_number(bad):
    # SPEC §2 / D7: an emission factor is a non-negative finite number
    assert _raises_or_propagates(carbon.co2_fuel_t_per_gj_useful, bad, 0.648)


# =============================================================== SPEC §2 + D7: co2_t_per_day (Scope 1 + Scope 2)
def test_fuel_gj_to_tco2():
    # SPEC §2 / D7: 100 GJ x 0.0906 t/GJ = 9.06 tCO2; no electricity
    assert carbon.co2_t_per_day(100.0, 0.0906, 0.0, 0.675) == pytest.approx(9.06)


def test_electricity_kwh_to_tco2_with_grid_factor():
    # D7: 1000 kWh = 1 MWh x 0.675 t/MWh = 0.675 tCO2; no fuel
    assert carbon.co2_t_per_day(0.0, 0.0906, 1000.0, 0.675) == pytest.approx(0.675)


def test_scope_1_plus_scope_2_sum():
    # reference baseline day: 120 GJ x 0.0906 = 10.872; 1200 kWh x 0.675 / 1000 = 0.810; sum = 11.682 tCO2/day
    assert carbon.co2_t_per_day(120.0, 0.0906, 1200.0, 0.675) == pytest.approx(11.682)


def test_grid_kwh_is_divided_by_1000_not_multiplied():
    # unit check: 1 kWh x 0.675 t/MWh = 0.675 / 1000 = 0.000675 t
    assert carbon.co2_t_per_day(0.0, 0.0906, 1.0, 0.675) == pytest.approx(0.000675)


def test_mwh_and_kwh_conversion_1_mwh_is_1000_kwh():
    # unit check: 2.5 MWh = 2500 kWh; 2.5 x 0.675 = 1.6875 t. Pass 2500 kWh and a factor in t/MWh.
    assert carbon.co2_t_per_day(0.0, 0.0906, 2.5 * KWH_PER_MWH, 0.675) == pytest.approx(2.5 * 0.675)


def test_fuel_and_grid_terms_do_not_leak_into_each_other():
    # SPEC §2: the fuel factor never multiplies kWh and the grid factor never multiplies GJ
    assert carbon.co2_t_per_day(10.0, 0.5, 0.0, 99.0) == pytest.approx(5.0)      # 10 x 0.5
    assert carbon.co2_t_per_day(0.0, 99.0, 2000.0, 0.5) == pytest.approx(1.0)    # 2000 x 0.5 / 1000


def test_zero_fuel_and_zero_electricity_gives_zero():
    # SPEC §2 equation with both terms zero
    assert carbon.co2_t_per_day(0.0, 0.0906, 0.0, 0.675) == 0.0


def test_zero_fuel_leaves_scope_2_only():
    # 0 x 0.0906 + 1200 x 0.675 / 1000 = 0.81
    assert carbon.co2_t_per_day(0.0, 0.0906, 1200.0, 0.675) == pytest.approx(0.81)


def test_zero_electricity_leaves_scope_1_only():
    # 120 x 0.0906 + 0 = 10.872
    assert carbon.co2_t_per_day(120.0, 0.0906, 0.0, 0.675) == pytest.approx(10.872)


def test_zero_emission_factors_give_zero_co2():
    # SPEC §2 equation with both factors zero (e.g. matched solar for the grid term, a zero-carbon fuel for fuel)
    assert carbon.co2_t_per_day(120.0, 0.0, 1200.0, 0.0) == 0.0


def test_zero_grid_factor_leaves_fuel_term_only():
    # 63.4 x 0.0906 = 5.74404 (Stage 3 fuel, SPEC §9) + 0
    assert carbon.co2_t_per_day(63.4, 0.0906, 5000.0, 0.0) == pytest.approx(5.74404)


def test_very_large_values_stay_finite_and_exact_in_scale():
    # 1e12 GJ x 0.0906 = 9.06e10; 1e12 kWh x 0.675 / 1000 = 6.75e8; sum = 9.1275e10
    assert carbon.co2_t_per_day(1e12, 0.0906, 1e12, 0.675) == pytest.approx(9.1275e10)


def test_very_small_values_do_not_underflow_to_a_wrong_zero():
    # 1e-9 GJ x 0.0906 = 9.06e-11
    assert carbon.co2_t_per_day(1e-9, 0.0906, 0.0, 0.675) == pytest.approx(9.06e-11)


@pytest.mark.parametrize("args", [
    (-1.0, 0.0906, 1000.0, 0.675),      # negative fuel
    (100.0, 0.0906, -1000.0, 0.675),    # negative electricity
    (100.0, -0.0906, 1000.0, 0.675),    # negative fuel factor
    (100.0, 0.0906, 1000.0, -0.675),    # negative grid factor
])
def test_negative_inputs_never_a_silent_number(args):
    # SPEC §2: daily fuel, daily electricity and factors are non-negative; a negative one must raise, not produce a number
    assert _raises_or_propagates(carbon.co2_t_per_day, *args)


@pytest.mark.parametrize("slot", [0, 1, 2, 3])
@pytest.mark.parametrize("bad", _NON_FINITE)
def test_nan_and_inf_inputs_never_a_finite_number(slot, bad):
    # SPEC §2: inputs must be finite; NaN/inf may raise or propagate, but never come back as a finite figure
    args = [100.0, 0.0906, 1000.0, 0.675]
    args[slot] = bad
    assert _raises_or_propagates(carbon.co2_t_per_day, *args)


# =============================================================== SPEC §2 / §9: units GJ vs kWh_th
def test_golden_heat_pump_co2_per_gj_useful():
    # SPEC §9 "heat pump": 0.054 t per GJ useful (±0.001). 1 GJ useful = 277.78 kWh_th; COP 3.5 (config hp_cop)
    # -> 277.78 / 3.5 = 79.3657 kWh_e; x 0.675 / 1000 = 0.053572 t
    assert carbon.co2_t_per_day(0.0, 0.0906, KWH_PER_GJ / 3.5, 0.675) == pytest.approx(0.054, abs=0.001)


def test_golden_heat_pump_vs_coal_reduction_61_7_percent():
    # SPEC §9: (-61.7 %) heat pump vs coal after fixes. 1 - 0.053572 / 0.139815 = 0.6168
    coal = carbon.co2_fuel_t_per_gj_useful(0.0906, 0.648)
    hp = carbon.co2_t_per_day(0.0, 0.0906, KWH_PER_GJ / 3.5, 0.675)
    assert (hp - coal) / coal == pytest.approx(-0.617, abs=0.002)


def test_gj_to_kwh_th_conversion_is_not_applied_to_fuel_term():
    # SPEC header: the fuel term is per GJ, so 277.78 GJ is not "1 GJ"; 277.78 x 0.0906 = 25.1667 t
    assert carbon.co2_t_per_day(KWH_PER_GJ, 0.0906, 0.0, 0.675) == pytest.approx(25.1667, abs=1e-3)


# =============================================================== SPEC §9: golden annual and intensity rows
# Daily values below come from SPEC §9 fuel rows and the config plant electricity (0.15 kWh/kg x 8 t = 1200 kWh/day),
# heat pump electricity 1,518 kWh/day, 330 operating days (config).
def test_golden_co2_per_year_base(plant):
    # SPEC §9 "CO2 per yr: base" 3,855 t (±2): (120 x 0.0906 + 1200 x 0.675/1000) x 330 = 11.682 x 330 = 3855.06
    daily = carbon.co2_t_per_day(120.0, plant.fuel_ef_t_per_gj, 1200.0, plant.grid_ef_t_per_mwh)
    assert daily * plant.operating_days_per_year == pytest.approx(3855, abs=2)


def test_golden_co2_per_year_stages_1_2(plant):
    # SPEC §9 "S1-2" 3,020 t (±2): (92.1 x 0.0906 + 0.81) x 330 = 9.15426 x 330 = 3020.9
    daily = carbon.co2_t_per_day(92.1, plant.fuel_ef_t_per_gj, 1200.0, plant.grid_ef_t_per_mwh)
    assert daily * plant.operating_days_per_year == pytest.approx(3020, abs=2)


def test_golden_co2_per_year_stage_3_grid(plant):
    # SPEC §9 "S3 grid" 2,502 t (±2): (63.4 x 0.0906 + (1200 + 1518) x 0.675/1000) x 330
    # = (5.74404 + 1.83465) x 330 = 7.57869 x 330 = 2500.97
    daily = carbon.co2_t_per_day(63.4, plant.fuel_ef_t_per_gj, 1200.0 + 1518.0, plant.grid_ef_t_per_mwh)
    assert daily * plant.operating_days_per_year == pytest.approx(2502, abs=2)


def test_golden_co2_per_year_stage_3_pv(plant):
    # SPEC §9 "S3 PV" 2,164 t (±2): heat-pump kWh come from PV (zero grid factor for them), plant 1200 kWh stay on grid
    # (5.74404 + 0.81) x 330 = 6.55404 x 330 = 2162.83
    daily = carbon.co2_t_per_day(63.4, plant.fuel_ef_t_per_gj, 1200.0, plant.grid_ef_t_per_mwh)
    assert daily * plant.operating_days_per_year == pytest.approx(2164, abs=2)


@pytest.mark.parametrize("fuel_gj, extra_kwh, want_kg_per_kg", [
    (120.0, 0.0, 1.46),       # SPEC §9 base: 11.682 / 8 = 1.46025
    (92.1, 0.0, 1.14),        # SPEC §9 S1-2: 9.15426 / 8 = 1.1443
    (63.4, 1518.0, 0.95),     # SPEC §9 S3 grid: 7.57869 / 8 = 0.9473
])
def test_golden_co2_intensity_kg_per_kg_fabric(plant, fuel_gj, extra_kwh, want_kg_per_kg):
    # SPEC §9 "CO2 intensity" ±0.01; t/t = kg/kg
    daily = carbon.co2_t_per_day(fuel_gj, plant.fuel_ef_t_per_gj, 1200.0 + extra_kwh, plant.grid_ef_t_per_mwh)
    assert carbon.co2_kg_per_kg_fabric(daily, plant.fabric_t_per_day) == pytest.approx(want_kg_per_kg, abs=0.01)


def test_golden_co2_intensity_stage_3_pv(plant):
    # SPEC §9 "(0.82 PV)": 6.55404 / 8 = 0.8193
    daily = carbon.co2_t_per_day(63.4, plant.fuel_ef_t_per_gj, 1200.0, plant.grid_ef_t_per_mwh)
    assert carbon.co2_kg_per_kg_fabric(daily, plant.fabric_t_per_day) == pytest.approx(0.82, abs=0.01)


# =============================================================== co2_kg_per_kg_fabric
def test_intensity_equation_t_over_t_is_kg_over_kg():
    # docstring: co2_t_per_day / fabric_t_per_day. 8 tCO2 over 8 t fabric = 1 kgCO2/kg; 12 / 8 = 1.5
    assert carbon.co2_kg_per_kg_fabric(8.0, 8.0) == pytest.approx(1.0)
    assert carbon.co2_kg_per_kg_fabric(12.0, 8.0) == pytest.approx(1.5)


def test_intensity_zero_co2_is_zero():
    # 0 / 8 = 0
    assert carbon.co2_kg_per_kg_fabric(0.0, 8.0) == 0.0


def test_intensity_doubling_fabric_halves_intensity():
    # 11.682 / 16 = 0.730125, half of 1.46025
    assert carbon.co2_kg_per_kg_fabric(11.682, 16.0) == pytest.approx(0.730125)


@pytest.mark.parametrize("fabric_t_per_day", [0.0, -8.0, float("nan")])
def test_intensity_invalid_fabric_never_a_finite_number(fabric_t_per_day):
    # a plant with no throughput has no intensity; division by zero must not return a finite figure
    assert _raises_or_propagates(carbon.co2_kg_per_kg_fabric, 11.682, fabric_t_per_day)


@pytest.mark.parametrize("co2", [-1.0, float("nan"), float("inf")])
def test_intensity_invalid_co2_never_a_finite_number(co2):
    # a daily CO2 total is non-negative and finite
    assert _raises_or_propagates(carbon.co2_kg_per_kg_fabric, co2, 8.0)


# =============================================================== separate fields, never one "energy saved" number
def test_net_change_is_fuel_avoided_minus_electricity_added_kept_separate():
    # SPEC §9 / D4: baseline 120 GJ, Stage 3 plan 63.4 GJ plus 1518 kWh heat-pump electricity.
    # fuel avoided = (120 - 63.4) x 0.0906 = 56.6 x 0.0906 = 5.12796 tCO2
    # electricity added = 1518 x 0.675 / 1000 = 1.02465 tCO2
    # net = 5.12796 - 1.02465 = 4.10331 tCO2
    fuel_avoided_t = carbon.co2_t_per_day(120.0, 0.0906, 0.0, 0.675) - carbon.co2_t_per_day(63.4, 0.0906, 0.0, 0.675)
    elec_added_t = carbon.co2_t_per_day(0.0, 0.0906, 1518.0, 0.675)
    assert fuel_avoided_t == pytest.approx(5.12796, abs=1e-5)
    assert elec_added_t == pytest.approx(1.02465, abs=1e-5)
    net_t = (carbon.co2_t_per_day(120.0, 0.0906, 1200.0, 0.675)
             - carbon.co2_t_per_day(63.4, 0.0906, 1200.0 + 1518.0, 0.675))
    assert net_t == pytest.approx(fuel_avoided_t - elec_added_t)
    assert net_t == pytest.approx(4.10331, abs=1e-5)


def test_electricity_added_alone_is_a_positive_co2_cost():
    # adding 1518 kWh with no fuel change raises CO2 by 1.02465 t; it is never a saving
    assert (carbon.co2_t_per_day(63.4, 0.0906, 1518.0, 0.675)
            - carbon.co2_t_per_day(63.4, 0.0906, 0.0, 0.675)) == pytest.approx(1.02465, abs=1e-5)


def test_module_exposes_no_single_energy_saved_number():
    # D4 / invariant 2: fuel, electricity and CO2 are separate; the module offers no combined "energy"/"saved" figure
    public = [n for n, f in inspect.getmembers(carbon, inspect.isfunction) if not n.startswith("_") and f.__module__ == carbon.__name__]
    assert public, "no public functions found"
    for name in public:
        assert not any(word in name for word in ("saved", "saving", "energy", "net")), name


# =============================================================== invariant 2: time-shifting saves rupees, not kWh or CO2
def test_module_has_no_time_of_day_input_or_shift_function():
    # invariant 2 / D4: location-based CO2 uses an annual grid factor; no function may take time or report a shift number
    for name, fn in inspect.getmembers(carbon, inspect.isfunction):
        if name.startswith("_") or fn.__module__ != carbon.__name__:
            continue
        assert not any(w in name for w in ("shift", "time", "slot", "window", "hour", "tou")), name
        for param in inspect.signature(fn).parameters:
            assert not any(w in param for w in ("hour", "window", "slot", "time", "minute", "tariff", "season")), (name, param)


def test_same_electricity_at_another_time_of_day_changes_rupees_not_kwh_or_co2(tariff, plant):
    # invariant 2: 1000 kWh at solar vs at peak. Rupees move (peak / solar = (8.44 x 1.2 + 0.81) / (8.44 x 0.8 + 0.81), SPEC §1);
    # kWh and location-based CO2 (1000 x 0.675 / 1000 = 0.675 t) do not.
    kwh = 1000.0
    solar_rs = kwh * tariff_mod.price_rs_per_kwh(tariff, "solar", plant.pf)
    peak_rs = kwh * tariff_mod.price_rs_per_kwh(tariff, "peak", plant.pf)
    assert peak_rs / solar_rs == pytest.approx((8.44 * 1.2 + 0.81) / (8.44 * 0.8 + 0.81))
    co2_solar_t = carbon.co2_t_per_day(0.0, plant.fuel_ef_t_per_gj, kwh, plant.grid_ef_t_per_mwh)
    co2_peak_t = carbon.co2_t_per_day(0.0, plant.fuel_ef_t_per_gj, kwh, plant.grid_ef_t_per_mwh)
    assert co2_solar_t == co2_peak_t == pytest.approx(0.675)


def test_splitting_the_same_daily_kwh_across_windows_gives_the_same_co2():
    # invariant 2: 1200 kWh as 1200 in one window, or 300 + 500 + 400 across three windows -> same daily CO2 (0.81 t)
    whole = carbon.co2_t_per_day(0.0, 0.0906, 1200.0, 0.675)
    parts = sum(carbon.co2_t_per_day(0.0, 0.0906, k, 0.675) for k in (300.0, 500.0, 400.0))
    assert parts == pytest.approx(whole)
    assert whole == pytest.approx(0.81)


def test_load_shifting_scenario_net_co2_shift_is_zero():
    # invariant 2: the same heat made from the same 1518 kWh, moved from peak to solar hours; the daily kWh total is
    # the only electricity input the module takes, so before-shift and after-shift CO2 are identical: difference 0.
    before_t = carbon.co2_t_per_day(63.4, 0.0906, 1200.0 + 1518.0, 0.675)
    after_t = carbon.co2_t_per_day(63.4, 0.0906, 900.0 + 300.0 + 1518.0, 0.675)
    assert before_t - after_t == 0.0


# =============================================================== invariant 7 / provenance: factors come from config
def test_factors_in_config_match_spec(plant):
    # invariant 7, D7: 0.675 t/MWh and 0.0906 t/GJ are read from config/plant_reference.yaml, not coded
    assert plant.grid_ef_t_per_mwh == GRID_EF_T_PER_MWH
    assert plant.fuel_ef_t_per_gj == FUEL_EF_T_PER_GJ


def test_emission_factors_carry_provenance_and_source(plant):
    # invariant 5, D7: CEA factors are published figures -> benchmark, with a source naming CEA
    for key in ("grid_ef_t_per_mwh", "fuel_ef_t_per_gj"):
        tagged = plant.inputs[key]
        assert tagged.provenance in PROVENANCES
        assert tagged.provenance == "benchmark"
        assert tagged.source and "CEA" in tagged.source


def test_efficiency_inputs_are_assumptions_so_coal_co2_per_useful_gj_is_not_a_benchmark(plant):
    # SPEC §2 line 26: the result mixes the benchmark factor with assumption-tagged efficiencies.
    tags = [plant.inputs["fuel_ef_t_per_gj"].provenance,
            plant.inputs["boiler_eff_after_fixes"].provenance,
            plant.inputs["distribution_eff_after_fixes"].provenance]
    assert "assumption" in tags
    assert derive_provenance(tags) not in ("benchmark", "measured")
    assert derive_provenance(tags) == "estimated"


def test_assumption_tagged_factor_never_yields_benchmark_or_measured_output():
    # invariant 5: an assumption factor (e.g. a user-entered grid factor) in the mix can never be upgraded
    for other in PROVENANCES:
        assert derive_provenance(["assumption", other]) not in ("benchmark", "measured")
    assert derive_provenance(["assumption"]) not in ("benchmark", "measured")


def test_co2_from_benchmark_factors_and_simulated_quantities_is_simulated(plant):
    # SPEC §9 closing note: golden CO2 rows are simulated/estimated, never "results". Benchmark factor x simulated fuel.
    tags = [plant.inputs["fuel_ef_t_per_gj"].provenance, "simulated"]
    assert derive_provenance(tags) == "simulated"


def test_carbon_functions_return_plain_floats_with_no_provenance():
    # the module computes numbers only; the tag is decided by derive_provenance at the caller (types.py), never here
    for out in (carbon.co2_t_per_day(1.0, 0.0906, 1.0, 0.675),
                carbon.co2_fuel_t_per_gj_useful(0.0906, 0.648),
                carbon.co2_kg_per_kg_fabric(1.0, 8.0)):
        assert isinstance(out, float)


def test_no_emission_factor_default_in_signatures():
    # invariant 7: factors are never baked in as defaults; callers pass them from config
    for name in ("co2_t_per_day", "co2_fuel_t_per_gj_useful"):
        params = inspect.signature(getattr(carbon, name)).parameters
        assert all(p.default is inspect.Parameter.empty for p in params.values()), name


def test_parameter_names_carry_units():
    # invariant 6: units live in names
    assert list(inspect.signature(carbon.co2_t_per_day).parameters) == [
        "fuel_gj_per_day", "fuel_ef_t_per_gj", "grid_kwh_per_day", "grid_ef_t_per_mwh"]
    assert list(inspect.signature(carbon.co2_fuel_t_per_gj_useful).parameters) == ["fuel_ef_t_per_gj", "eff"]


# =============================================================== hypothesis properties
@PROP
@given(fuel=_amount, k=st.floats(min_value=0.0, max_value=100.0, **finite), kwh=_amount, fef=_factor, gef=_factor)
def test_property_co2_is_linear_in_fuel_and_electricity(fuel, k, kwh, fef, gef):
    # SPEC §2 equation is linear: scaling both loads by k scales CO2 by k
    base = carbon.co2_t_per_day(fuel, fef, kwh, gef)
    scaled = carbon.co2_t_per_day(k * fuel, fef, k * kwh, gef)
    assert scaled == pytest.approx(k * base, rel=1e-9, abs=1e-9)


@PROP
@given(f1=_amount, f2=_amount, e1=_amount, e2=_amount, fef=_factor, gef=_factor)
def test_property_co2_is_additive_over_loads(f1, f2, e1, e2, fef, gef):
    # additivity: CO2(a + b) = CO2(a) + CO2(b), for the same factors
    whole = carbon.co2_t_per_day(f1 + f2, fef, e1 + e2, gef)
    parts = carbon.co2_t_per_day(f1, fef, e1, gef) + carbon.co2_t_per_day(f2, fef, e2, gef)
    assert whole == pytest.approx(parts, rel=1e-9, abs=1e-9)


@PROP
@given(fuel=_amount, kwh=_amount, fef=_factor, gef=_factor)
def test_property_scope_terms_separate(fuel, kwh, fef, gef):
    # SPEC §2: total = fuel term + grid term, each computable alone
    total = carbon.co2_t_per_day(fuel, fef, kwh, gef)
    assert total == pytest.approx(carbon.co2_t_per_day(fuel, fef, 0.0, gef) + carbon.co2_t_per_day(0.0, fef, kwh, gef),
                                  rel=1e-9, abs=1e-9)


@PROP
@given(fuel=_amount, kwh=_amount, fef=_factor, gef=_factor, df=_factor, dg=_factor)
def test_property_monotone_in_emission_factors(fuel, kwh, fef, gef, df, dg):
    # a larger emission factor never gives less CO2 (loads are non-negative)
    base = carbon.co2_t_per_day(fuel, fef, kwh, gef)
    assert carbon.co2_t_per_day(fuel, fef + df, kwh, gef) >= base - 1e-9 * max(1.0, base)
    assert carbon.co2_t_per_day(fuel, fef, kwh, gef + dg) >= base - 1e-9 * max(1.0, base)


@PROP
@given(fuel=_amount, kwh=_amount, extra=_amount, fef=_factor, gef=_factor)
def test_property_monotone_in_loads(fuel, kwh, extra, fef, gef):
    # more fuel or more electricity never gives less CO2
    base = carbon.co2_t_per_day(fuel, fef, kwh, gef)
    assert carbon.co2_t_per_day(fuel + extra, fef, kwh, gef) >= base - 1e-9 * max(1.0, base)
    assert carbon.co2_t_per_day(fuel, fef, kwh + extra, gef) >= base - 1e-9 * max(1.0, base)


@PROP
@given(a=_amount, b=_amount, fef=_factor, gef=_factor)
def test_property_swapping_the_order_of_two_electricity_loads_changes_nothing(a, b, fef, gef):
    # invariant 2: which load comes first (or in which window) does not matter; only the daily kWh total does
    one = carbon.co2_t_per_day(0.0, fef, a + b, gef)
    two = carbon.co2_t_per_day(0.0, fef, b + a, gef)
    assert one == two
    assert carbon.co2_t_per_day(0.0, fef, a, gef) + carbon.co2_t_per_day(0.0, fef, b, gef) == pytest.approx(
        carbon.co2_t_per_day(0.0, fef, b, gef) + carbon.co2_t_per_day(0.0, fef, a, gef))


@PROP
@given(a=_amount, b=_amount, fef=_factor, gef=_factor)
def test_property_swapping_two_fuel_loads_changes_nothing(a, b, fef, gef):
    # symmetry of the fuel term
    assert carbon.co2_t_per_day(a + b, fef, 0.0, gef) == carbon.co2_t_per_day(b + a, fef, 0.0, gef)


@PROP
@given(kwh=_amount, gef=_factor)
def test_property_kwh_mwh_conversion(kwh, gef):
    # 1 MWh = 1000 kWh: kwh kWh at gef t/MWh equals (kwh/1000) MWh x gef
    assert carbon.co2_t_per_day(0.0, 0.0, kwh, gef) == pytest.approx(kwh / KWH_PER_MWH * gef, rel=1e-9, abs=1e-12)


@PROP
@given(ef=_factor, eff_lo=_eff, eff_hi=_eff)
def test_property_coal_co2_per_useful_gj_monotone_in_efficiency(ef, eff_lo, eff_hi):
    # SPEC §2 line 26: higher efficiency never raises CO2 per useful GJ
    lo, hi = sorted((eff_lo, eff_hi))
    assert carbon.co2_fuel_t_per_gj_useful(ef, hi) <= carbon.co2_fuel_t_per_gj_useful(ef, lo) + 1e-12


@PROP
@given(ef=_factor, k=st.floats(min_value=0.0, max_value=100.0, **finite), eff=_eff)
def test_property_coal_co2_per_useful_gj_linear_in_factor(ef, k, eff):
    # SPEC §2 line 26 is linear in the emission factor
    assert carbon.co2_fuel_t_per_gj_useful(k * ef, eff) == pytest.approx(k * carbon.co2_fuel_t_per_gj_useful(ef, eff),
                                                                         rel=1e-9, abs=1e-12)


@PROP
@given(fuel=_amount, kwh=_amount, fef=_factor, gef=_factor, fabric=st.floats(min_value=0.1, max_value=1e4, **finite))
def test_property_intensity_is_total_over_fabric(fuel, kwh, fef, gef, fabric):
    # docstring: kg/kg = t/t. intensity x fabric returns the daily total.
    total = carbon.co2_t_per_day(fuel, fef, kwh, gef)
    assert carbon.co2_kg_per_kg_fabric(total, fabric) * fabric == pytest.approx(total, rel=1e-9, abs=1e-12)


@PROP
@given(fuel=_amount, kwh=_amount, fef=_factor, gef=_factor)
def test_property_co2_is_never_negative_for_non_negative_inputs(fuel, kwh, fef, gef):
    # SPEC §2: with non-negative loads and factors, emissions are non-negative
    assert carbon.co2_t_per_day(fuel, fef, kwh, gef) >= 0.0
