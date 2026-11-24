"""Health tests: gradual boiler fouling trend -> predicted cleaning day (SPEC §7 "Fouling (E6)", §7a).

Written from SPEC §7 / §7a only (D40, detector sitting): hand-built telemetry, no simulator, no fault configuration.
ushma.health did not exist when this file was written: every test fails with "missing" until it does.
"""
import dataclasses
import importlib
import math
from typing import NamedTuple

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from ushma.types import TELEMETRY_COLUMNS

# =====================================================================================================
# ADAPTER BLOCK. Everything this file assumes about the module's public API lives here.
# SPEC §7 gives the fouling RULE but no function name, no result type and no state names, so these are
# ASSUMPTIONS of the test author, to be reconciled by the main session (adapt this block or the module).
#
#   health.predict_cleaning(telemetry, *, fuel_gj_per_day, boiler_eff_frac, gcv_mj_per_kg, coal_rs_per_kg,
#                           cleaning_cost_rs, stack_rise_c_per_efficiency_pp) -> R
#     R.state in {"predicted", "no_date", "insufficient_data", "overdue"}
#     R.cleaning_day: float | None   days since time_min == 0 (day 0 = 00:00 of the first run day); None unless
#                                    state is "predicted" (for "overdue" it may be the past day or None)
#     ValueError on invalid telemetry or parameters.
#   The result is read through _predict() only.
# =====================================================================================================
try:
    _health = importlib.import_module("ushma.health")
except ModuleNotFoundError as _exc:   # until health.py exists
    if _exc.name != "ushma.health":
        raise
    _health = None

PREDICTED, NO_DATE, INSUFFICIENT, OVERDUE = "predicted", "no_date", "insufficient_data", "overdue"


class Forecast(NamedTuple):
    state: str
    cleaning_day: float | None


# ---- parameters: test inputs, NOT config. Chosen so the hand arithmetic below is easy.
STACK_RISE_C_PER_EFF_PP = 22.0       # SPEC §7: "~1% efficiency per ~22 degC stack-temperature rise"
FUEL_GJ_PER_DAY = 108.0              # = 1000 kW_th / 0.8 x 86400 s / 1e6 = 108 GJ/day   (consistent with the telemetry)
BOILER_EFF_FRAC = 0.8
GCV_MJ_PER_KG = 18.0
COAL_RS_PER_KG = 8.0
CLEANING_COST_RS = 10_000.0
PARAMS = dict(fuel_gj_per_day=FUEL_GJ_PER_DAY, boiler_eff_frac=BOILER_EFF_FRAC, gcv_mj_per_kg=GCV_MJ_PER_KG,
              coal_rs_per_kg=COAL_RS_PER_KG, cleaning_cost_rs=CLEANING_COST_RS,
              stack_rise_c_per_efficiency_pp=STACK_RISE_C_PER_EFF_PP)


def _predict(telemetry, **overrides) -> Forecast:
    if _health is None:
        pytest.fail("missing: module ushma.health (not implemented yet)")
    fn = getattr(_health, "predict_cleaning", None)
    if fn is None:
        pytest.fail("missing: ushma.health.predict_cleaning (not implemented yet)")
    result = fn(telemetry, **{**PARAMS, **overrides})
    for attr in ("state", "cleaning_day"):
        if not hasattr(result, attr):
            pytest.fail(f"CONTRACT GAP: forecast has no .{attr}")
    return Forecast(result.state, result.cleaning_day)


def _forecast(telemetry, **overrides):
    """The whole CleaningForecast (types.CleaningForecast), not just the two fields _predict keeps."""
    if _health is None or not hasattr(_health, "predict_cleaning"):
        pytest.fail("missing: ushma.health.predict_cleaning (not implemented yet)")
    return _health.predict_cleaning(telemetry, **{**PARAMS, **overrides})


def _k_rs_per_day_per_c(**overrides):
    fn = getattr(_health, "extra_coal_rs_per_day_per_c", None) if _health is not None else None
    if fn is None:
        pytest.fail("missing: ushma.health.extra_coal_rs_per_day_per_c (not implemented yet)")
    kw = dict(fuel_gj_per_day=FUEL_GJ_PER_DAY, boiler_eff_frac=BOILER_EFF_FRAC, gcv_mj_per_kg=GCV_MJ_PER_KG,
              coal_rs_per_kg=COAL_RS_PER_KG, stack_rise_c_per_efficiency_pp=STACK_RISE_C_PER_EFF_PP)
    return fn(**{**kw, **overrides})


@pytest.fixture(scope="session")
def health_present():
    """Fails once, before hypothesis starts shrinking, when the module or function is missing."""
    _predict(make_fouling_telemetry(8, segments=[(0.0, 2.0)]))


# ---------------------------------------------------------------------------- the spec rule, typed from SPEC §7
# extra_coal_kg_per_day = fuel_gj_per_day x d_eta/eta x 1000 / gcv_mj_per_kg ;  d_eta = rise / 22 / 100
# Per degC of stack rise: 108 x (1/22/100) / 0.8 x 1000 / 18 = 3.4091 kg/day, x 8 Rs/kg = 27.27 Rs/day per degC.
def extra_rs_per_day_per_c() -> float:
    d_eta_per_c = 1.0 / STACK_RISE_C_PER_EFF_PP / 100.0
    return FUEL_GJ_PER_DAY * (d_eta_per_c / BOILER_EFF_FRAC) * 1000.0 / GCV_MJ_PER_KG * COAL_RS_PER_KG


def crossing_day_since_clean(rise_c_per_day: float) -> float:
    """Rise = r t, extra Rs/day = k r t, cumulative = k r t^2 / 2 = cost  ->  t = sqrt(2 cost / (k r)).
    r = 2 degC/day: t = sqrt(2 x 10000 / (27.27 x 2)) = sqrt(366.67) = 19.15 days.
    (A daily-sum reading, k r n(n+1)/2 = cost, gives 18.66; DAY_TOL covers both.)"""
    return math.sqrt(2.0 * CLEANING_COST_RS / (extra_rs_per_day_per_c() * rise_c_per_day))


DAY_TOL = 1.5     # days; test input covering the integral-versus-daily-sum reading of the same rule
# The tests marked TIGHT below use the closed form t* = t0 + sqrt(2 cost / (k b)) with the integral reading (the
# reading the SPEC §7 text gives: "cumulative extra_coal_rs >= cleaning_cost_rs" of a linear trend). The data are
# noiseless and the onsets sit on the 6 h candidate grid, so the only slack is one hourly bin (1/24 day = 0.042 d)
# in where the data "end" and where a bin sits: 0.1 d is a stated ceiling, not a convenience. The older tests above
# keep DAY_TOL = 1.5 and could be tightened to this in a later pass (not done here: they are not listed as weak).
TIGHT_DAY_TOL = 0.1

DAY_MIN = 1440
STACK_T0_C = 180.0
LOAD_KW_TH = 1000.0     # fuel_rate = 1000 / 0.8 x 3.6 / 18 = 250 kg/h at zero rise


def make_fouling_telemetry(n_days, *, segments=((0.0, 0.0),), t0_min=0, load_fn=None, o2_fn=None, stack_fn=None,
                           n_min=None):
    """n_days of telemetry. segments: (start_day, rise_c_per_day) pairs; the stack rise restarts from zero at each
    segment start (a cleaning) and then climbs linearly at that rate. Fuel rate follows SPEC §7a: it rises with the
    efficiency loss (rise / 22 / 100) at unchanged load. Load and O2 are constant unless load_fn / o2_fn(i) given."""
    n = n_min if n_min is not None else int(round(n_days * DAY_MIN))
    segs = sorted(segments)
    load, stack, o2, fuel = [], [], [], []
    for i in range(n):
        day = i / DAY_MIN
        start_day, rate = [s for s in segs if s[0] <= day][-1]
        rise_c = rate * (day - start_day)
        if stack_fn is not None:
            stack_c = stack_fn(i)
            rise_c = stack_c - STACK_T0_C
        else:
            stack_c = STACK_T0_C + rise_c
        load_kw = load_fn(i) if load_fn else LOAD_KW_TH
        eta = BOILER_EFF_FRAC - max(rise_c, 0.0) / STACK_RISE_C_PER_EFF_PP / 100.0
        stack.append(stack_c)
        load.append(load_kw)
        o2.append(o2_fn(i) if o2_fn else 4.0)
        fuel.append(load_kw / eta * 3.6 / GCV_MJ_PER_KG)
    cols = {
        "time_min": tuple(float(t0_min + i) for i in range(n)),
        "boiler_load_kw_th": tuple(load),
        "stack_temp_c": tuple(stack),
        "o2_pct": tuple(o2),
        "ambient_temp_c": (30.0,) * n,
        "condensate_return_pct": (60.0,) * n,
        "fuel_rate_kg_per_h": tuple(fuel),
        "ramp_attainment_frac": (1.0,) * n,
    }
    return {name: cols[name] for name, _ in TELEMETRY_COLUMNS}


def with_nan(telemetry, column, first, end):
    col = list(telemetry[column])
    for i in range(first, min(end, len(col))):
        col[i] = float("nan")
    return {**telemetry, column: tuple(col)}


# =====================================================================================================
# SPEC §7 fouling rule, one rule per test
# =====================================================================================================
def test_linear_stack_rise_gives_the_hand_computed_cleaning_day():
    # 10 days at 2 degC/day: rise 20 degC at the end; extra cost accrues 54.5 Rs/day^2 -> pays at day 19.15
    result = _predict(make_fouling_telemetry(10, segments=[(0.0, 2.0)]))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(crossing_day_since_clean(2.0), abs=DAY_TOL)


def test_predicted_day_is_after_the_last_sample_when_state_is_predicted():
    result = _predict(make_fouling_telemetry(10, segments=[(0.0, 2.0)]))
    assert result.state == PREDICTED
    assert result.cleaning_day > 10.0 - 1.0 / DAY_MIN


def test_a_steeper_rise_pays_back_sooner():
    slow = _predict(make_fouling_telemetry(8, segments=[(0.0, 1.0)]))
    fast = _predict(make_fouling_telemetry(8, segments=[(0.0, 2.0)]))
    assert slow.state == fast.state == PREDICTED
    assert fast.cleaning_day < slow.cleaning_day
    assert slow.cleaning_day == pytest.approx(crossing_day_since_clean(1.0), abs=DAY_TOL)   # sqrt(733.3) = 27.08


def test_higher_cleaning_cost_pays_back_later():
    tel = make_fouling_telemetry(10, segments=[(0.0, 2.0)])
    cheap = _predict(tel, cleaning_cost_rs=10_000.0)
    dear = _predict(tel, cleaning_cost_rs=20_000.0)
    assert cheap.state == dear.state == PREDICTED
    # cumulative ~ t^2 so doubling the cost moves t by sqrt(2): 19.15 -> 27.08
    assert dear.cleaning_day == pytest.approx(math.sqrt(2.0 * 20_000.0 / (extra_rs_per_day_per_c() * 2.0)), abs=DAY_TOL)
    assert dear.cleaning_day > cheap.cleaning_day


def test_dearer_coal_pays_back_sooner():
    tel = make_fouling_telemetry(10, segments=[(0.0, 2.0)])
    base = _predict(tel, coal_rs_per_kg=8.0)
    dear = _predict(tel, coal_rs_per_kg=16.0)
    assert base.state == dear.state == PREDICTED
    assert dear.cleaning_day < base.cleaning_day


def test_the_22_degc_per_point_rule_is_a_parameter_not_a_constant():
    # if 33 degC (instead of 22) costs 1 point, the same rise costs 1.5 times less: k falls, the day moves later
    tel = make_fouling_telemetry(10, segments=[(0.0, 2.0)])
    base = _predict(tel, stack_rise_c_per_efficiency_pp=22.0)
    mild = _predict(tel, stack_rise_c_per_efficiency_pp=33.0)
    assert base.state == mild.state == PREDICTED
    assert mild.cleaning_day > base.cleaning_day


def test_a_cleaning_step_resets_the_trend_and_the_running_cost():
    # 10 days climbing 2 degC/day, cleaned (stack drops 20 degC in one step, SPEC §7a), then 8 more days at 2 degC/day.
    # Reset: cumulative cost restarts at day 10, so payback is 19.15 days after it = day 29.15.
    # Without the reset the 2,727 Rs already spent (27.27 x 2 x 10^2 / 2) would pull it earlier: 27.27 t^2 = 7273 -> day ~26.3.
    result = _predict(make_fouling_telemetry(18, segments=[(0.0, 2.0), (10.0, 2.0)]))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(10.0 + crossing_day_since_clean(2.0), abs=DAY_TOL)


def test_a_cleaning_step_with_a_new_slope_follows_the_new_slope():
    # after the cleaning the rise is 1 degC/day (not 2): payback 27.08 days after day 10
    result = _predict(make_fouling_telemetry(18, segments=[(0.0, 2.0), (10.0, 1.0)]))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(10.0 + crossing_day_since_clean(1.0), abs=DAY_TOL)


def test_flat_stack_temperature_has_no_date():
    result = _predict(make_fouling_telemetry(10))
    assert result.state == NO_DATE
    assert result.cleaning_day is None


def test_falling_stack_temperature_has_no_date():
    result = _predict(make_fouling_telemetry(10, segments=[(0.0, -2.0)]))
    assert result.state == NO_DATE
    assert result.cleaning_day is None


def test_load_changes_do_not_shift_the_date_of_a_real_rise():
    tel = make_fouling_telemetry(10, segments=[(0.0, 2.0)],
                                 load_fn=lambda i: LOAD_KW_TH if (i // 720) % 2 == 0 else 0.5 * LOAD_KW_TH)
    result = _predict(tel)
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(crossing_day_since_clean(2.0), abs=DAY_TOL)


def test_date_in_the_past_is_overdue_and_carries_that_past_date():
    # 30 days at 2 degC/day from day 0: t* = sqrt(2 x 10000 / (27.27 x 2)) = 19.15 days, eleven days before the data end.
    # types.CleaningForecast: cleaning_day is None unless predicted OR overdue, so an overdue forecast has its date.
    result = _forecast(make_fouling_telemetry(30, segments=[(0.0, 2.0)]))
    assert result.state == OVERDUE
    assert result.cleaning_day is not None
    assert result.cleaning_day == pytest.approx(crossing_day_since_clean(2.0), abs=TIGHT_DAY_TOL)
    assert result.cleaning_day < 30.0
    # the running extra cost has passed the cleaning cost: k b T^2 / 2 = 27.27 x 2 x 900 / 2 = 24,545 Rs >= 10,000 Rs
    assert result.cumulative_extra_coal_rs >= CLEANING_COST_RS


# ---------------------------------------------------------------------------- history length (UI_SPEC §4.5, PLAN 6e)
def test_eight_days_is_enough_history():
    assert _predict(make_fouling_telemetry(8, segments=[(0.0, 2.0)])).state == PREDICTED


@pytest.mark.parametrize("n_days", [1, 3, 6, 6.5])
def test_fewer_than_seven_days_is_insufficient_data(n_days):
    result = _predict(make_fouling_telemetry(n_days, segments=[(0.0, 2.0)]))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


def test_a_cleaning_less_than_seven_days_ago_leaves_too_little_data_for_a_new_trend():
    # D42 (24 Nov): after a cleaning a NEW trend needs 7 days (config fouling.min_segment_days = 7, was 2). The whole run
    # is 13 days, so the 7-day history rule is met, but only 3 days follow the cleaning at day 10: no date, and in
    # particular no date taken from the pre-cleaning slope. (Replaces a test that accepted "predicted" or "insufficient".)
    result = _predict(make_fouling_telemetry(13, segments=[(0.0, 2.0), (10.0, 2.0)]))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


# ---------------------------------------------------------------------------- NaN (SPEC §7a: skip, never invent)
def test_a_missing_day_of_stack_readings_does_not_move_the_date():
    tel = with_nan(make_fouling_telemetry(10, segments=[(0.0, 2.0)]), "stack_temp_c", 3 * DAY_MIN, 4 * DAY_MIN)
    result = _predict(tel)
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(crossing_day_since_clean(2.0), abs=DAY_TOL)


def test_scattered_missing_samples_do_not_move_the_date():
    tel = make_fouling_telemetry(10, segments=[(0.0, 2.0)])
    for first in range(0, 10 * DAY_MIN, 997):
        tel = with_nan(tel, "stack_temp_c", first, first + 5)
    result = _predict(tel)
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(crossing_day_since_clean(2.0), abs=DAY_TOL)


def test_all_nan_stack_channel_never_gives_a_date():
    tel = with_nan(make_fouling_telemetry(10, segments=[(0.0, 2.0)]), "stack_temp_c", 0, 10 * DAY_MIN)
    result = _predict(tel)
    assert result.state in {NO_DATE, INSUFFICIENT}
    assert result.cleaning_day is None


# ---------------------------------------------------------------------------- empty / invalid input
def test_empty_telemetry_is_insufficient_data_or_a_value_error():
    tel = {name: () for name, _ in TELEMETRY_COLUMNS}
    try:
        result = _predict(tel)
    except ValueError:
        return
    assert result.state == INSUFFICIENT and result.cleaning_day is None


def test_mismatched_column_lengths_raise_value_error():
    tel = dict(make_fouling_telemetry(8, segments=[(0.0, 2.0)]))
    tel["o2_pct"] = tel["o2_pct"][:-1]
    with pytest.raises(ValueError):
        _predict(tel)


def test_unknown_column_raises_value_error():
    tel = dict(make_fouling_telemetry(8, segments=[(0.0, 2.0)]))
    tel["feedwater_temp_c"] = (90.0,) * len(tel["time_min"])
    with pytest.raises(ValueError):
        _predict(tel)


def test_negative_minutes_raise_value_error():
    with pytest.raises(ValueError):
        _predict(make_fouling_telemetry(8, segments=[(0.0, 2.0)], t0_min=-60))


def test_time_going_backwards_raises_value_error():
    tel = dict(make_fouling_telemetry(8, segments=[(0.0, 2.0)]))
    t = list(tel["time_min"])
    t[100], t[101] = t[101], t[100]
    tel["time_min"] = tuple(t)
    with pytest.raises(ValueError):
        _predict(tel)


@pytest.mark.parametrize("override", [
    {"cleaning_cost_rs": -1.0},
    {"coal_rs_per_kg": -8.0},
    {"gcv_mj_per_kg": 0.0},
    {"gcv_mj_per_kg": -18.0},
    {"boiler_eff_frac": 0.0},
    {"boiler_eff_frac": 1.2},
    {"fuel_gj_per_day": -1.0},
    {"stack_rise_c_per_efficiency_pp": 0.0},
    {"cleaning_cost_rs": float("nan")},
    {"boiler_eff_frac": -0.8},
    {"stack_rise_c_per_efficiency_pp": -22.0},
    {"gcv_mj_per_kg": float("nan")},
    {"boiler_eff_frac": float("nan")},
    {"stack_rise_c_per_efficiency_pp": float("nan")},
])
def test_invalid_parameters_raise_value_error(override):
    with pytest.raises(ValueError):
        _predict(make_fouling_telemetry(8, segments=[(0.0, 2.0)]), **override)


# ---------------------------------------------------------------------------- purity
def test_predict_does_not_mutate_its_input():
    tel = make_fouling_telemetry(8, segments=[(0.0, 2.0)])
    before = {k: tuple(v) for k, v in tel.items()}
    order = list(tel)
    _predict(tel)
    assert {k: tuple(v) for k, v in tel.items()} == before
    assert list(tel) == order


def test_same_input_gives_the_same_forecast():
    tel = make_fouling_telemetry(8, segments=[(0.0, 2.0)])
    assert _predict(tel) == _predict(tel)


# =====================================================================================================
# Spec gaps made visible
# =====================================================================================================
@pytest.mark.skip(reason="SPEC GAP: no uncertainty-band rule for the fitted line (UI_SPEC §4.5 draws a band, SPEC §7 gives no formula); the running extra cost is tested in test_forecast_fields_*")
def test_uncertainty_band():
    raise AssertionError


# =====================================================================================================
# Properties
# =====================================================================================================
_FAST = settings(deadline=10_000, max_examples=50, suppress_health_check=[HealthCheck.too_slow])


@_FAST
@given(rate_a=st.floats(1.0, 5.0), rate_b=st.floats(1.0, 5.0))
def test_property_a_steeper_rise_never_gives_a_later_date(health_present, rate_a, rate_b):
    lo, hi = sorted((rate_a, rate_b))
    slow = _predict(make_fouling_telemetry(8, segments=[(0.0, lo)]))
    fast = _predict(make_fouling_telemetry(8, segments=[(0.0, hi)]))
    assert slow.state == fast.state == PREDICTED     # 5 degC/day pays at sqrt(2x10000/(27.27x5)) = 12.1 days, past the 8 of data
    assert fast.cleaning_day <= slow.cleaning_day + 1e-6


@_FAST
@given(rate=st.floats(1.0, 5.0), shift_days=st.integers(0, 40))
def test_property_adding_whole_days_to_time_min_moves_the_date_by_the_same_days(health_present, rate, shift_days):
    base = _predict(make_fouling_telemetry(8, segments=[(0.0, rate)]))
    moved = _predict(make_fouling_telemetry(8, segments=[(0.0, rate)], t0_min=shift_days * DAY_MIN))
    assert base.state == moved.state == PREDICTED
    assert moved.cleaning_day == pytest.approx(base.cleaning_day + shift_days, abs=1e-6)


@_FAST
@given(rate=st.floats(-3.0, 0.0))
def test_property_a_flat_or_falling_trend_never_gets_a_date(health_present, rate):
    result = _predict(make_fouling_telemetry(8, segments=[(0.0, rate)]))
    assert result.state == NO_DATE and result.cleaning_day is None


@_FAST
@given(rate=st.floats(1.0, 5.0), n_days=st.floats(7.5, 8.0))
def test_property_predicted_date_is_never_before_the_data_it_was_projected_from(health_present, rate, n_days):
    result = _predict(make_fouling_telemetry(n_days, segments=[(0.0, rate)]))
    assert result.state == PREDICTED
    assert result.cleaning_day >= n_days - 1.0 / DAY_MIN - 1e-6


# =====================================================================================================
# ONE integration test: the public simulate() with the development seed, coarse sanity only (D40).
# Never reads the run's ground truth; never asserts recall or precision.
# =====================================================================================================
def test_integration_dev_seed_simulated_run_gets_a_well_formed_forecast(plant, ref_plan):
    from ushma import config, simulate   # the only place a detector test touches the simulator

    seed = config.load_dev_seed()
    run = simulate.simulate(plant, ref_plan, None, seed, n_days=10)
    first = _predict(run.telemetry)
    second = _predict(run.telemetry)
    assert first == second
    assert first.state in {PREDICTED, NO_DATE, INSUFFICIENT, OVERDUE}
    if first.cleaning_day is not None:
        assert math.isfinite(first.cleaning_day)


# =====================================================================================================
# extra_coal_rs_per_day_per_c: closed-form golden values, typed from SPEC §7 (not computed by the code under test)
#   extra_coal_kg_per_day = fuel_gj_per_day x d_eta/eta x 1000 / gcv_mj_per_kg ;  d_eta per degC = 1 / pp / 100
#   x coal_rs_per_kg  -> Rs per day per degC of stack rise
# =====================================================================================================
def test_extra_coal_rs_per_day_per_c_golden_case_one():
    # 108 GJ/day, eta 0.8, GCV 18 MJ/kg, Rs 8/kg, 22 degC per point:
    #   d_eta = 1/22/100 = 4.5455e-4 per degC ; d_eta/eta = 5.6818e-4
    #   kg/day = 108 x 5.6818e-4 x 1000 / 18 = 3.40909 ; x 8 Rs/kg = 27.2727 Rs/day per degC (= 300/11 exactly)
    assert _k_rs_per_day_per_c() == pytest.approx(300.0 / 11.0, rel=1e-9)


def test_extra_coal_rs_per_day_per_c_golden_case_two():
    # 50 GJ/day, eta 0.75, GCV 20 MJ/kg, Rs 10/kg, 30 degC per point:
    #   d_eta = 1/30/100 = 3.3333e-4 ; d_eta/eta = 4.4444e-4
    #   kg/day = 50 x 4.4444e-4 x 1000 / 20 = 1.11111 ; x 10 Rs/kg = 11.1111 Rs/day per degC (= 100/9 exactly)
    k = _k_rs_per_day_per_c(fuel_gj_per_day=50.0, boiler_eff_frac=0.75, gcv_mj_per_kg=20.0, coal_rs_per_kg=10.0,
                            stack_rise_c_per_efficiency_pp=30.0)
    assert k == pytest.approx(100.0 / 9.0, rel=1e-9)


def test_extra_coal_rs_per_day_per_c_scales_with_each_input():
    # metamorphic, from the formula: linear in fuel and in coal price, inverse in pp, GCV and efficiency
    k = _k_rs_per_day_per_c()
    assert _k_rs_per_day_per_c(fuel_gj_per_day=2 * FUEL_GJ_PER_DAY) == pytest.approx(2 * k)
    assert _k_rs_per_day_per_c(coal_rs_per_kg=2 * COAL_RS_PER_KG) == pytest.approx(2 * k)
    assert _k_rs_per_day_per_c(stack_rise_c_per_efficiency_pp=2 * STACK_RISE_C_PER_EFF_PP) == pytest.approx(k / 2)
    assert _k_rs_per_day_per_c(gcv_mj_per_kg=2 * GCV_MJ_PER_KG) == pytest.approx(k / 2)
    assert _k_rs_per_day_per_c(boiler_eff_frac=BOILER_EFF_FRAC / 2) == pytest.approx(2 * k)


# ASSUMED CONTRACT (task item 3, not in the SPEC): a non-physical divisor or price is a ValueError, never a
# ZeroDivisionError and never a silently negative cost.
@pytest.mark.parametrize("override", [
    {"boiler_eff_frac": 0.0}, {"boiler_eff_frac": -0.8}, {"boiler_eff_frac": 1.2}, {"boiler_eff_frac": float("nan")},
    {"stack_rise_c_per_efficiency_pp": 0.0}, {"stack_rise_c_per_efficiency_pp": -22.0},
    {"stack_rise_c_per_efficiency_pp": float("nan")},
    {"gcv_mj_per_kg": 0.0}, {"gcv_mj_per_kg": -18.0}, {"gcv_mj_per_kg": float("nan")},
    {"coal_rs_per_kg": -8.0}, {"coal_rs_per_kg": 0.0}, {"coal_rs_per_kg": float("nan")},
    {"fuel_gj_per_day": -1.0},
])
def test_extra_coal_rs_per_day_per_c_rejects_nonphysical_input_with_value_error(override):
    with pytest.raises(ValueError):
        _k_rs_per_day_per_c(**override)


@pytest.mark.parametrize("override", [
    {"boiler_eff_frac": 0.0}, {"stack_rise_c_per_efficiency_pp": 0.0}, {"gcv_mj_per_kg": 0.0},
    {"boiler_eff_frac": -0.8}, {"stack_rise_c_per_efficiency_pp": -22.0}, {"gcv_mj_per_kg": -18.0},
])
def test_predict_cleaning_zero_or_negative_divisor_is_a_value_error(override):
    # the reviewer saw ZeroDivisionError / a silently negative cost here; the contract is ValueError
    with pytest.raises(ValueError):
        _predict(make_fouling_telemetry(10, segments=[(0.0, 2.0)]), **override)


def test_predict_cleaning_zero_coal_price_is_a_value_error_or_no_date():
    # CONFLICT (see report): the task's assumed contract says ValueError; predict_cleaning's docstring says
    # "no_date when ... coal costs nothing". Not pinned: either is fine, a date or a ZeroDivisionError is not.
    try:
        result = _predict(make_fouling_telemetry(10, segments=[(0.0, 2.0)]), coal_rs_per_kg=0.0)
    except ValueError:
        return
    assert result.state == NO_DATE and result.cleaning_day is None


# =====================================================================================================
# Fouling that starts mid-run (the hinge). Flat for N days, then a straight rise at constant load and O2.
# Noiseless data, onset on the 6 h candidate grid (config fouling.onset_step_min = 360): TIGHT_DAY_TOL.
#   k = 27.2727 Rs/day per degC, b = 2 degC/day, cost = 10,000 Rs:  t* = t0 + sqrt(2 x 10000 / (27.2727 x 2))
#     = t0 + sqrt(366.667) = t0 + 19.1485 days.
# A fit of one line over the whole run (flat part included) lowers b and pushes t* many days later; a fit that
# counts the flat days as part of the rise puts the onset at day 0. Both fail these.
# =====================================================================================================
def hinge_telemetry(onset_day, n_days=10, rate=2.0, **kw):
    return make_fouling_telemetry(n_days, segments=[(0.0, 0.0), (onset_day, rate)], **kw)


@pytest.mark.parametrize("onset_day", [3.0, 4.0, 4.25, 4.5, 6.0])
def test_fouling_that_starts_mid_run_is_dated_from_its_onset(onset_day):
    # onset_day 3.0 and 6.0 start exactly at midnight (a day-start edge); 4.25 and 4.5 sit on later grid points
    result = _forecast(hinge_telemetry(onset_day))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(onset_day + 19.1485, abs=TIGHT_DAY_TOL)   # 19.1485 = sqrt(366.667)
    assert result.trend_onset_day == pytest.approx(onset_day, abs=0.05)


def test_fouling_onset_between_two_grid_points_is_dated_within_a_quarter_day():
    # onset 4.1 d = 4 d 2.4 h: 2.4 h from the 4.0 grid point and 3.6 h from 4.25. The grid cannot hit it, so the
    # error is bounded by half a step (0.125 d) plus the slope change: 0.25 d, stated, not tuned (report: observed).
    result = _forecast(hinge_telemetry(4.1))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(4.1 + 19.1485, abs=0.25)


def test_a_gentler_slope_mid_run_hinge_closed_form():
    # b = 1 degC/day from day 4: t* = 4 + sqrt(2 x 10000 / (27.2727 x 1)) = 4 + sqrt(733.33) = 4 + 27.0801
    result = _forecast(hinge_telemetry(4.0, rate=1.0))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(4.0 + 27.0801, abs=TIGHT_DAY_TOL)


def test_rise_from_day_zero_matches_the_closed_form_tightly():
    result = _forecast(make_fouling_telemetry(10, segments=[(0.0, 2.0)]))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(19.1485, abs=TIGHT_DAY_TOL)


def test_forecast_fields_for_a_rise_that_starts_on_day_four():
    # 10 days of data, flat to day 4, then 2 degC/day: 6 days of rise, k = 27.2727, cost 10,000 Rs.
    #   rise now        = 2 x 6                       = 12.0 degC       (end-of-data convention spans one 1/24 d bin:
    #                                                                    2 x 1/24 = 0.083 degC -> abs 0.1)
    #   extra Rs/day    = 27.2727 x 12                = 327.27 Rs/day   (abs 3.0 = 27.27 x 0.1)
    #   cumulative Rs   = 27.2727 x 2 x 6^2 / 2       = 981.82 Rs       ((5.958/6)^2 - 1 = -1.4 % at worst -> rel 1.5 %)
    result = _forecast(hinge_telemetry(4.0))
    assert result.state == PREDICTED
    assert result.history_days == pytest.approx(10.0, abs=1.0 / 24.0)
    assert result.last_cleaning_day is None                  # no cleaning step in the data
    assert result.trend_onset_day == pytest.approx(4.0, abs=0.05)
    assert result.stack_rise_c_per_day == pytest.approx(2.0, abs=0.02)
    assert result.stack_rise_now_c == pytest.approx(12.0, abs=0.1)
    assert result.extra_coal_rs_per_day_now == pytest.approx(327.27, abs=3.0)
    assert result.cumulative_extra_coal_rs == pytest.approx(981.82, rel=0.015)
    assert result.provenance == "simulated"


def test_forecast_fields_after_a_cleaning_step():
    # 2 degC/day for 10 days, the stack drops 20 degC in one step at day 10 (cleaning), then 2 degC/day for 8 more days.
    #   last_cleaning_day = 10.0 ; the new trend starts at the cleaning: onset 10.0 ; rise now = 2 x 8 = 16.0 degC ;
    #   cumulative since the cleaning = 27.2727 x 2 x 8^2 / 2 = 1745.45 Rs (not the 4,000+ Rs of the whole run).
    result = _forecast(make_fouling_telemetry(18, segments=[(0.0, 2.0), (10.0, 2.0)]))
    assert result.state == PREDICTED
    assert result.last_cleaning_day == pytest.approx(10.0, abs=0.05)
    assert result.trend_onset_day == pytest.approx(10.0, abs=0.05)
    assert result.stack_rise_c_per_day == pytest.approx(2.0, abs=0.02)
    assert result.stack_rise_now_c == pytest.approx(16.0, abs=0.1)
    assert result.cumulative_extra_coal_rs == pytest.approx(1745.45, rel=0.015)
    assert result.cleaning_day == pytest.approx(10.0 + 19.1485, abs=TIGHT_DAY_TOL)


def test_flat_stack_forecast_has_no_date_and_no_cleaning():
    result = _forecast(make_fouling_telemetry(10))
    assert result.state == NO_DATE and result.cleaning_day is None
    assert result.last_cleaning_day is None
    assert result.history_days == pytest.approx(10.0, abs=1.0 / 24.0)


# ---------------------------------------------------------------------------- the 7-day history rule
# UI_SPEC §4.5: "Need 7 days to project a date." SPEC §7a: sample m is the state over minute [m, m+1), so 7 x 1440
# samples are exactly 7.0 days of data and 6.99 days are 10065 samples. A last-minus-first reading (10079 min) would
# call 7 days of data short: that would be missing behaviour, not a wrong test. Exactly 10079 samples is not pinned.
def test_exactly_seven_days_of_history_is_enough():
    result = _forecast(make_fouling_telemetry(7, segments=[(0.0, 2.0)]))
    assert result.state == PREDICTED
    assert result.history_days == pytest.approx(7.0, abs=1.0 / 24.0)


def test_six_point_nine_nine_days_of_history_is_not_enough():
    result = _forecast(make_fouling_telemetry(0, segments=[(0.0, 2.0)], n_min=int(6.99 * DAY_MIN)))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


# =====================================================================================================
# D42: days of data needed AFTER a cleaning before a new trend is fitted = config fouling.min_segment_days = 7 (was 2).
# predict_cleaning docstring: insufficient_data when the valid stack readings span less than min_history_days, or less
# than min_segment_days since the last cleaning, or there are none. So the unit is the SPAN of the valid readings (not a
# count of days that have a valid reading). A sample is the state over [m, m+1) (SPEC §7a, same convention as the history
# tests above), so 7 x 1440 samples after the cleaning are exactly 7.0 days; 6.99 days are 10065 samples.
# A cleaning is a step down of at least cleaning_drop_c = 5 degC in one sample (SPEC §7a): 2 degC/day for 6 days drops
# 12 degC at day 6. The whole run is always 7 days or longer here, so only the post-cleaning rule can bind.
# Closed form after the cleaning (as above): t* = day_of_cleaning + sqrt(2 x 10000 / (27.2727 x 2)) = 6 + 19.1485.
# =====================================================================================================
CLEANING_DAY = 6.0


def _cfg(**changes):
    """The real detector config with some fields replaced (the knob is config, not code)."""
    from ushma import config
    return dataclasses.replace(config.load_detector_config(), **changes)


def _after_cleaning(post_days, *, rate_after=2.0, n_min=None):
    """6 days at 2 degC/day, a cleaning (step down) at day 6, then post_days at rate_after degC/day."""
    if n_min is None:
        n_min = int(round((CLEANING_DAY + post_days) * DAY_MIN))
    return make_fouling_telemetry(0, segments=[(0.0, 2.0), (CLEANING_DAY, rate_after)], n_min=n_min)


# default config (red until config/detectors.yaml says 7) and an explicit 7 (green as soon as the knob is read)
SEVEN_DAY_CONFIGS = [pytest.param(None, id="default-config"), pytest.param(7.0, id="explicit-7-days")]


def _cfg_kw(explicit_days):
    return {} if explicit_days is None else {"detector_config": _cfg(fouling_min_segment_days=explicit_days)}


@pytest.mark.parametrize("which", SEVEN_DAY_CONFIGS)
@pytest.mark.parametrize("post_days", [1.0, 2.0, 3.0, 5.0, 6.0, 6.5])
def test_fewer_than_seven_days_after_a_cleaning_is_insufficient_data(which, post_days):
    # includes 2.0 and 3.0, which the old 2-day rule dated
    result = _forecast(_after_cleaning(post_days), **_cfg_kw(which))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


@pytest.mark.parametrize("which", SEVEN_DAY_CONFIGS)
def test_six_point_nine_nine_days_after_a_cleaning_is_insufficient_data(which):
    tel = _after_cleaning(0, n_min=int(CLEANING_DAY * DAY_MIN) + int(6.99 * DAY_MIN))
    result = _forecast(tel, **_cfg_kw(which))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


@pytest.mark.parametrize("which", SEVEN_DAY_CONFIGS)
def test_insufficient_data_after_a_cleaning_invents_no_extra_coal_figure_and_no_trend(which):
    # types.CleaningForecast: the trend fields are None when no trend was fitted. The pre-cleaning rise (12 degC at
    # 2 degC/day) must not leak into any of them. last_cleaning_day is not asserted (the contract does not say whether
    # it counts as a trend field).
    result = _forecast(_after_cleaning(3.0), **_cfg_kw(which))
    assert result.state == INSUFFICIENT
    assert result.cumulative_extra_coal_rs is None
    assert result.extra_coal_rs_per_day_now is None
    assert result.stack_rise_c_per_day is None
    assert result.trend_onset_day is None
    assert result.stack_rise_now_c is None


@pytest.mark.parametrize("which", SEVEN_DAY_CONFIGS)
def test_exactly_seven_days_after_a_cleaning_a_clear_ramp_is_predicted(which):
    result = _forecast(_after_cleaning(7.0), **_cfg_kw(which))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(CLEANING_DAY + 19.1485, abs=TIGHT_DAY_TOL)
    assert result.last_cleaning_day == pytest.approx(CLEANING_DAY, abs=0.05)
    assert result.trend_onset_day == pytest.approx(CLEANING_DAY, abs=0.05)
    assert result.stack_rise_c_per_day == pytest.approx(2.0, abs=0.02)
    # 7 days at 2 degC/day: cumulative = 27.2727 x 2 x 7^2 / 2 = 1336.36 Rs (same bin allowance as the other field tests)
    assert result.cumulative_extra_coal_rs == pytest.approx(1336.36, rel=0.015)


@pytest.mark.parametrize("which", SEVEN_DAY_CONFIGS)
def test_exactly_seven_days_after_a_cleaning_a_flat_trend_has_no_date(which):
    # the cleaning drops 12 degC at day 6, then the stack stays flat at the post-cleaning level for 7 days
    result = _forecast(_after_cleaning(7.0, rate_after=0.0), **_cfg_kw(which))
    assert result.state == NO_DATE
    assert result.cleaning_day is None


@pytest.mark.parametrize("which", SEVEN_DAY_CONFIGS)
def test_a_flat_trend_with_fewer_than_seven_days_after_a_cleaning_is_insufficient_not_no_date(which):
    result = _forecast(_after_cleaning(5.0, rate_after=0.0), **_cfg_kw(which))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


@pytest.mark.parametrize("which", SEVEN_DAY_CONFIGS)
def test_more_than_seven_days_after_a_cleaning_is_still_predicted(which):
    result = _forecast(_after_cleaning(10.0), **_cfg_kw(which))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(CLEANING_DAY + 19.1485, abs=TIGHT_DAY_TOL)


@pytest.mark.parametrize("which", SEVEN_DAY_CONFIGS)
def test_the_post_cleaning_span_counts_valid_readings_so_a_missing_tail_shortens_it(which):
    # 7 days after the cleaning, but the last half day of stack readings is NaN: the valid readings span 6.5 days after
    # the cleaning. (Spans, per the docstring. A missing stretch in the MIDDLE of the segment is not pinned: the docstring
    # says "span"; a count of valid days would read it differently.)
    first_nan = int((CLEANING_DAY + 6.5) * DAY_MIN)
    tel = with_nan(_after_cleaning(7.0), "stack_temp_c", first_nan, int((CLEANING_DAY + 7.0) * DAY_MIN))
    result = _forecast(tel, **_cfg_kw(which))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


@pytest.mark.parametrize("which", SEVEN_DAY_CONFIGS)
def test_only_the_last_cleaning_sets_the_segment_length(which):
    # 3 degC/day for 3 days (cleaned: drops 9 degC at day 3), 2 degC/day for 3 days (cleaned: drops 6 degC at day 6), then
    # 7 days. The middle segment (3 days, shorter than 7) must not matter; the last one (7 days) does.
    tel = make_fouling_telemetry(13, segments=[(0.0, 3.0), (3.0, 2.0), (6.0, 2.0)])
    result = _forecast(tel, **_cfg_kw(which))
    assert result.state == PREDICTED
    assert result.last_cleaning_day == pytest.approx(6.0, abs=0.05)
    assert result.cleaning_day == pytest.approx(6.0 + 19.1485, abs=TIGHT_DAY_TOL)


def test_a_second_cleaning_restarts_the_seven_day_requirement():
    # cleaned at day 3 (drop 9 degC) and again at day 9 (drop 12 degC): 12 days follow the first cleaning but only 3 days
    # follow the second, so there is no new trend yet.
    tel = make_fouling_telemetry(12, segments=[(0.0, 3.0), (3.0, 2.0), (9.0, 2.0)])
    result = _forecast(tel, detector_config=_cfg(fouling_min_segment_days=7.0))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


# ---- the 7-day history rule for a run with NO cleaning is unchanged (D42 only moved min_segment_days)
def test_no_cleaning_the_seven_day_history_rule_is_unchanged_under_the_default_config():
    from ushma import config
    assert config.load_detector_config().fouling_min_history_days == pytest.approx(7.0)
    assert _forecast(make_fouling_telemetry(7, segments=[(0.0, 2.0)])).state == PREDICTED
    short = _forecast(make_fouling_telemetry(0, segments=[(0.0, 2.0)], n_min=int(6.99 * DAY_MIN)))
    assert short.state == INSUFFICIENT and short.cleaning_day is None


@pytest.mark.parametrize("segment_days", [2.0, 7.0])
def test_the_history_rule_binds_whatever_min_segment_days_is(segment_days):
    # a run with no cleaning and 6.5 days of data stays insufficient even when the segment rule is loosened to 2
    result = _forecast(make_fouling_telemetry(6.5, segments=[(0.0, 2.0)]),
                       detector_config=_cfg(fouling_min_segment_days=segment_days))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


def test_a_short_whole_run_with_a_cleaning_is_insufficient_by_history_even_when_the_segment_rule_is_met():
    # cleaning at day 3 (drop 6 degC), 3.5 more days: 6.5 days of history in total < 7, segment 3.5 d >= 2
    tel = make_fouling_telemetry(6.5, segments=[(0.0, 2.0), (3.0, 2.0)])
    result = _forecast(tel, detector_config=_cfg(fouling_min_segment_days=2.0))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


# ---- the knob is config, not code: dataclasses.replace(min_segment_days=2) restores the old 2-day behaviour
@pytest.mark.parametrize("post_days", [2.0, 3.0, 5.0])
def test_with_min_segment_days_replaced_by_two_a_short_trend_is_fitted_as_before(post_days):
    result = _forecast(_after_cleaning(post_days), detector_config=_cfg(fouling_min_segment_days=2.0))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(CLEANING_DAY + 19.1485, abs=DAY_TOL)


@pytest.mark.parametrize("post_days", [1.0, 1.5])
def test_with_min_segment_days_replaced_by_two_under_two_days_are_still_too_few(post_days):
    result = _forecast(_after_cleaning(post_days), detector_config=_cfg(fouling_min_segment_days=2.0))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


@pytest.mark.parametrize("segment_days", [3.0, 7.0, 10.0])
def test_min_segment_days_is_read_from_the_config_object_not_hard_coded(segment_days):
    # 8 days after the cleaning: enough when the knob is 3 or 7, not enough when it is 10 (metamorphic: only the knob moves)
    result = _forecast(_after_cleaning(8.0), detector_config=_cfg(fouling_min_segment_days=segment_days))
    assert result.state == (PREDICTED if segment_days <= 8.0 else INSUFFICIENT)


@pytest.mark.parametrize("post_days", [1.0, 4.0, 6.0, 6.5])
def test_the_state_flips_exactly_at_the_knob_never_earlier(post_days):
    # post-cleaning data shorter than the knob is insufficient_data, otherwise a trend is fitted, for any knob in 2..7 days
    for knob in (2.0, 3.0, 5.0, 7.0):
        result = _forecast(_after_cleaning(post_days), detector_config=_cfg(fouling_min_segment_days=knob))
        assert (result.state == INSUFFICIENT) == (post_days < knob), (post_days, knob, result.state)


def test_default_config_and_an_explicit_seven_give_the_same_forecast():
    # red until config/detectors.yaml says 7 (the default path then equals the explicit-7 path)
    tel = _after_cleaning(5.0)
    assert _forecast(tel) == _forecast(tel, detector_config=_cfg(fouling_min_segment_days=7.0))


# ---------------------------------------------------------------------------- residual, not raw drift
# SPEC LIMIT: SPEC §7a says stack temperature does NOT depend on load or O2 in this version, so "residual" and
# "stack above its post-cleaning level" are the same thing here and a plain stack fit is a correct detector. What
# these tests CAN catch is an implementation that reads the load or O2 channels or the fuel rate into the trend:
# fuel_rate_kg_per_h follows the load (raw fuel drifts with load), and a regression of stack on load / O2 absorbs a
# real rise whose onset coincides with a load or O2 step.
def _load_steps(i):
    return LOAD_KW_TH if i < 3 * DAY_MIN else 2 * LOAD_KW_TH


def _o2_steps(i):
    return 4.0 if i < 5 * DAY_MIN else 6.0


def _load_trend(i):
    return LOAD_KW_TH * (1.0 + 0.1 * i / DAY_MIN)       # +10 % of the start load per day: x2 by day 10


def _o2_trend(i):
    return 4.0 + 0.4 * i / DAY_MIN                      # 4 % -> 8 % over 10 days


@pytest.mark.parametrize("load_fn, o2_fn", [
    (_load_steps, _o2_steps),                 # load doubles at day 3, O2 +2 points at day 5, stack flat at 180 degC
    (_load_trend, _o2_trend),                 # load and O2 both creep upward all run, stack flat
    (_load_trend, None),
    (None, _o2_trend),
], ids=["steps", "trends", "load-trend-only", "o2-trend-only"])
def test_load_and_o2_changes_with_a_flat_stack_are_not_fouling(load_fn, o2_fn):
    result = _forecast(make_fouling_telemetry(10, load_fn=load_fn, o2_fn=o2_fn))
    assert result.state == NO_DATE
    assert result.cleaning_day is None


@pytest.mark.parametrize("load_fn, o2_fn", [
    (lambda i: LOAD_KW_TH if i < 4 * DAY_MIN else 1.5 * LOAD_KW_TH,
     lambda i: 4.0 if i < 4 * DAY_MIN else 5.5),                       # steps at exactly the onset day
    (_load_trend, _o2_trend),                                          # trends through the whole run
], ids=["steps-at-onset", "trends"])
def test_a_real_rise_with_load_and_o2_changing_at_the_same_time_keeps_its_closed_form_date(load_fn, o2_fn):
    # flat to day 4, then 2 degC/day; k does not depend on the load channel (fuel_gj_per_day is a parameter), so
    # t* = 4 + 19.1485 whatever the load and O2 do.
    result = _forecast(hinge_telemetry(4.0, load_fn=load_fn, o2_fn=o2_fn))
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(4.0 + 19.1485, abs=TIGHT_DAY_TOL)
    assert result.stack_rise_c_per_day == pytest.approx(2.0, abs=0.02)


# =====================================================================================================
# Fault-free integration: simulate() with an EMPTY fault sequence (None would draw random faults, SPEC §7a).
# A flat stack temperature has no date; the exact 7-day run may be "insufficient" under a last-minus-first reading.
# =====================================================================================================
@pytest.mark.parametrize("n_days", [7, 14])
def test_integration_fault_free_simulated_run_has_no_cleaning_date(plant, ref_plan, n_days):
    from ushma import config, simulate
    run = simulate.simulate(plant, ref_plan, (), config.load_dev_seed(), n_days=n_days)
    first = _predict(run.telemetry)
    assert first.state in {NO_DATE, INSUFFICIENT}
    assert first.cleaning_day is None
    assert _predict(run.telemetry) == first               # deterministic
    if n_days == 14:
        assert first.state == NO_DATE                     # two weeks is unambiguously enough history
