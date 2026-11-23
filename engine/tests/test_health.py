"""Health tests: gradual boiler fouling trend -> predicted cleaning day (SPEC §7 "Fouling (E6)", §7a).

Written from SPEC §7 / §7a only (D40, detector sitting): hand-built telemetry, no simulator, no fault configuration.
ushma.health did not exist when this file was written: every test fails with "missing" until it does.
"""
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


def test_load_and_o2_steps_with_flat_stack_temperature_are_not_fouling():
    # PLAN 6e: the residual, not raw drift, is what counts. Load doubles at day 3, O2 rises 4 -> 6 % at day 5,
    # the stack stays at 180 degC (SPEC §7a: no load or O2 dependence of stack temperature in this version).
    tel = make_fouling_telemetry(
        10,
        load_fn=lambda i: LOAD_KW_TH if i < 3 * DAY_MIN else 2 * LOAD_KW_TH,
        o2_fn=lambda i: 4.0 if i < 5 * DAY_MIN else 6.0,
    )
    result = _predict(tel)
    assert result.state == NO_DATE
    assert result.cleaning_day is None


def test_load_changes_do_not_shift_the_date_of_a_real_rise():
    tel = make_fouling_telemetry(10, segments=[(0.0, 2.0)],
                                 load_fn=lambda i: LOAD_KW_TH if (i // 720) % 2 == 0 else 0.5 * LOAD_KW_TH)
    result = _predict(tel)
    assert result.state == PREDICTED
    assert result.cleaning_day == pytest.approx(crossing_day_since_clean(2.0), abs=DAY_TOL)


def test_date_in_the_past_is_overdue():
    # 30 days at 2 degC/day: payback was reached on day ~19, eleven days ago
    result = _predict(make_fouling_telemetry(30, segments=[(0.0, 2.0)]))
    assert result.state == OVERDUE
    if result.cleaning_day is not None:
        assert result.cleaning_day < 30.0


# ---------------------------------------------------------------------------- history length (UI_SPEC §4.5, PLAN 6e)
def test_eight_days_is_enough_history():
    assert _predict(make_fouling_telemetry(8, segments=[(0.0, 2.0)])).state == PREDICTED


@pytest.mark.parametrize("n_days", [1, 3, 6, 6.5])
def test_fewer_than_seven_days_is_insufficient_data(n_days):
    result = _predict(make_fouling_telemetry(n_days, segments=[(0.0, 2.0)]))
    assert result.state == INSUFFICIENT
    assert result.cleaning_day is None


def test_a_cleaning_less_than_seven_days_ago_leaves_only_a_short_history_for_the_new_trend_or_still_a_date():
    # The spec says a cleaning resets the baseline but not whether 7 days are counted from the cleaning.
    # Only the unambiguous part is asserted: the answer is one of the documented states, never a wrong number
    # taken from the pre-cleaning slope.
    result = _predict(make_fouling_telemetry(13, segments=[(0.0, 2.0), (10.0, 2.0)]))
    assert result.state in {PREDICTED, INSUFFICIENT}
    if result.state == PREDICTED:
        assert result.cleaning_day == pytest.approx(10.0 + crossing_day_since_clean(2.0), abs=DAY_TOL)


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
@pytest.mark.skip(reason="SPEC GAP: whether 'seven days' counts samples (7 x 1440) or last-minus-first time; the exact 7-day boundary cannot be typed")
def test_exactly_seven_days_boundary():
    raise AssertionError


@pytest.mark.skip(reason="SPEC GAP: cleaning_cost_rs is not in config yet (PLAN lists it as a 6e input) and no uncertainty-band rule is given")
def test_running_extra_cost_and_uncertainty_band():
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
