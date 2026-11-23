"""Boiler tests: E2 fuel-cost physics (SPEC §2) and the waste-event detector (SPEC §7, §7a).

The detector tests are written from SPEC §7 / §7a only (D40, detector sitting): hand-built telemetry,
no simulator, no fault configuration. See the adapter block below for every name this file assumes.
"""
import math
from types import MappingProxyType
from typing import NamedTuple

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from ushma import boiler
from ushma.types import SAMPLE_INTERVAL_MIN, TELEMETRY_COLUMNS

# =====================================================================================================
# ADAPTER BLOCK. Everything this file assumes about the detector's public API lives here.
# SPEC §7/§7a name no detector function, no return type and no threshold, so each of these is an
# ASSUMPTION of the test author, to be reconciled by the main session (adapt this block or the module).
#
#   boiler.excess_air_pct(o2_pct: float) -> float                                  SPEC §7, first formula
#   boiler.detect_waste_events(telemetry: Mapping[str, Sequence[float]]) -> Sequence[X]
#        where each X has  .kind: str,  .start_min: float,  .end_min: float  (time_min units, [start, end))
#        ValueError on invalid telemetry. No threshold arguments: the detector uses its own.
#   kinds: "excess_air" | "condensate_dump" or "steam_trap" (SPEC §7a: indistinguishable) |
#          "hx_fouling" | "batch_slip"
#   NOTE: types.Event has only `ts: str`, no window. Windows are untestable against Event alone: CONTRACT GAP.
# =====================================================================================================
K_O2 = frozenset({"excess_air"})
K_COND = frozenset({"condensate_dump", "steam_trap"})   # SPEC §7a: "open and closed look alike"
K_HX = frozenset({"hx_fouling"})
K_SLIP = frozenset({"batch_slip"})


class Found(NamedTuple):
    kind: str
    start_min: float
    end_min: float


def _require(name: str):
    fn = getattr(boiler, name, None)
    if fn is None:
        pytest.fail(f"missing: ushma.boiler.{name} (not implemented yet)")
    return fn


def _detect(telemetry) -> list[Found]:
    events = _require("detect_waste_events")(telemetry)
    out = []
    for ev in events:
        for attr in ("kind", "start_min", "end_min"):
            if not hasattr(ev, attr):
                pytest.fail(f"CONTRACT GAP: detected event has no .{attr} (types.Event carries only a ts string)")
        out.append(Found(ev.kind, ev.start_min, ev.end_min))
    return sorted(out, key=lambda f: (f.start_min, f.end_min, f.kind))


def _excess_air_pct(o2_pct: float) -> float:
    return _require("excess_air_pct")(o2_pct)


@pytest.fixture(scope="session")
def detector_present():
    """Fails once, before hypothesis starts shrinking, when the detector functions are missing."""
    _require("detect_waste_events")
    _require("excess_air_pct")


# ---------------------------------------------------------------------------- test inputs (NOT spec values)
# The clean baselines are simulator config the detector sitting may not read, so these are the test's own
# round numbers. The symptom size 9.8 % O2 for 3 h comes from the UI_SPEC §4.5 evidence-line example.
BASE = {
    "boiler_load_kw_th": 750.0,
    "stack_temp_c": 180.0,
    "o2_pct": 4.0,
    "ambient_temp_c": 30.0,
    "condensate_return_pct": 60.0,
    # fuel_rate = load / eta x 3.6 / GCV = 750 / 0.75 x 3.6 / 18.0 = 200 kg/h  (SPEC §7a, eta 0.75, GCV 18 MJ/kg)
    "fuel_rate_kg_per_h": 200.0,
    "ramp_attainment_frac": 1.0,
}
DAY_MIN = 1440
TOL_MIN = 30          # how far a detected edge may sit from the true edge; test input, not spec
EVENT_MIN = 180       # a 3 h symptom (UI_SPEC example), far above any plausible minimum duration
KG_PER_H_PER_KW_TH = 3.6 / 0.75 / 18.0   # fuel_rate per kW_th of load, same formula as above


def make_telemetry(n_min, *, t0_min=0, episodes=(), load_fn=None):
    """Telemetry of n_min samples. episodes: (column, first_sample, end_sample, value or f(i)) overwrite BASE."""
    cols = {name: [value] * n_min for name, value in BASE.items()}
    if load_fn is not None:
        cols["boiler_load_kw_th"] = [load_fn(i) for i in range(n_min)]
        cols["fuel_rate_kg_per_h"] = [x * KG_PER_H_PER_KW_TH for x in cols["boiler_load_kw_th"]]
    for column, first, end, value in episodes:
        for i in range(max(0, first), min(n_min, end)):
            cols[column][i] = value(i) if callable(value) else value
    tel = {"time_min": tuple(float(t0_min + i) for i in range(n_min))}
    tel.update({k: tuple(v) for k, v in cols.items()})
    return {name: tel[name] for name, _ in TELEMETRY_COLUMNS}


def of_kinds(events, kinds):
    return [e for e in events if e.kind in kinds]


def expect_one(events, kinds, start_min, end_min, tol=TOL_MIN):
    hits = of_kinds(events, kinds)
    assert len(hits) == 1, f"expected one {sorted(kinds)} event, got {events}"
    assert abs(hits[0].start_min - start_min) <= tol, (hits[0], start_min)
    assert abs(hits[0].end_min - end_min) <= tol, (hits[0], end_min)
    return hits[0]


def flagged_minutes(events, kinds):
    spans = sorted((e.start_min, e.end_min) for e in events if e.kind in kinds)
    total, cur_s, cur_e = 0.0, None, None
    for s, e in spans:
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += cur_e - cur_s
    return total


# =====================================================================================================
# E2 fuel-cost physics (existing tests, unchanged)
# =====================================================================================================
def test_coal_cost_per_gj_fuel():
    # Rs 9/kg at 4500 kcal/kg = 18.8406 MJ/kg
    assert boiler.coal_rs_per_gj_fuel(9.0, 4500) == pytest.approx(9.0 / 18.8406 * 1000)


def test_useful_cost_rises_as_efficiency_falls():
    assert boiler.coal_rs_per_gj_useful(9.0, 4500, 0.5) == pytest.approx(2 * boiler.coal_rs_per_gj_fuel(9.0, 4500))
    with pytest.raises(ValueError):
        boiler.coal_rs_per_gj_useful(9.0, 4500, 0)


def test_coal_tonnes():
    assert boiler.coal_t_per_day(18.8406, 4500) == pytest.approx(1.0)


# =====================================================================================================
# SPEC §7: excess_air_pct = O2_pct / (21 - O2_pct) x 100
# =====================================================================================================
@pytest.mark.parametrize("o2_pct, expected_excess_air_pct", [
    (3.0, 3.0 / 18.0 * 100),     # 16.667
    (4.0, 4.0 / 17.0 * 100),     # 23.529
    (7.0, 7.0 / 14.0 * 100),     # 50.0
    (0.0, 0.0),                  # no oxygen in the flue gas: zero excess air
])
def test_excess_air_pct_formula(o2_pct, expected_excess_air_pct):
    assert _excess_air_pct(o2_pct) == pytest.approx(expected_excess_air_pct)


def test_excess_air_pct_just_below_21_is_finite_and_large():
    # 20.9 / 0.1 x 100 = 20900
    value = _excess_air_pct(20.9)
    assert math.isfinite(value)
    assert value == pytest.approx(20900.0)


@pytest.mark.parametrize("o2_pct", [21.0, 21.5, 30.0, -0.1, float("nan"), float("inf")])
def test_excess_air_pct_rejects_o2_at_or_above_21_and_nonphysical(o2_pct):
    # PLAN 6d: O2 = 21 % and above is rejected, not turned into infinity
    with pytest.raises(ValueError):
        _excess_air_pct(o2_pct)


@settings(deadline=10_000, max_examples=50)
@given(a=st.floats(min_value=0.0, max_value=20.5), b=st.floats(min_value=0.0, max_value=20.5))
def test_excess_air_pct_increases_with_o2(detector_present, a, b):
    lo, hi = sorted((a, b))
    assert _excess_air_pct(lo) <= _excess_air_pct(hi) + 1e-9


# =====================================================================================================
# SPEC §7a symptoms, one rule per test. Each single-channel fault changes ONLY its channel ("no other
# channel changes"), so the whole event list must hold that one kind.
# =====================================================================================================
def test_fault_free_telemetry_has_no_events():
    assert _detect(make_telemetry(3 * DAY_MIN)) == []


def test_excess_air_o2_rise_is_flagged_once_with_its_window():
    # O2 4.0 -> 9.8 % for 180 min (UI_SPEC §4.5 example), nothing else changes
    tel = make_telemetry(2 * DAY_MIN, episodes=[("o2_pct", 600, 780, 9.8)])
    events = _detect(tel)
    expect_one(events, K_O2, 600, 780)
    assert {e.kind for e in events} <= K_O2          # §7a: no other channel changes, so no other kind


def test_excess_air_o2_fall_is_not_excess_air():
    # §7a direction: o2_pct UP is the symptom. A fall to 2.0 % is not excess air.
    tel = make_telemetry(2 * DAY_MIN, episodes=[("o2_pct", 600, 780, 2.0)])
    assert of_kinds(_detect(tel), K_O2) == []


def test_condensate_return_drop_is_flagged_as_dump_or_trap():
    # 60 % -> 30 % for 180 min. §7a: dump and trap (open or closed) look alike, so either kind is right.
    tel = make_telemetry(2 * DAY_MIN, episodes=[("condensate_return_pct", 600, 780, 30.0)])
    events = _detect(tel)
    expect_one(events, K_COND, 600, 780)
    assert {e.kind for e in events} <= K_COND


def test_condensate_return_rise_is_not_a_loss():
    tel = make_telemetry(2 * DAY_MIN, episodes=[("condensate_return_pct", 600, 780, 80.0)])
    assert of_kinds(_detect(tel), K_COND) == []


def test_condensate_return_clamped_at_zero_is_still_flagged():
    # §7a: condensate_return_pct does not go below 0, so a big drop shows as a floor of 0.0
    tel = make_telemetry(2 * DAY_MIN, episodes=[("condensate_return_pct", 600, 780, 0.0)])
    expect_one(_detect(tel), K_COND, 600, 780)


def test_hx_fouling_ramp_attainment_below_one_is_flagged():
    # §7a: ramp_attainment_frac < 1 while the machine heats; load is lower during those ramps
    tel = make_telemetry(2 * DAY_MIN, episodes=[
        ("ramp_attainment_frac", 420, 540, 0.5),
        ("boiler_load_kw_th", 420, 540, 450.0),
        ("fuel_rate_kg_per_h", 420, 540, 450.0 * KG_PER_H_PER_KW_TH),
    ])
    expect_one(_detect(tel), K_HX, 420, 540)


def test_hx_fouling_not_flagged_while_attainment_is_one_even_if_load_drops():
    # a load dip alone is not the heat-exchanger symptom: attainment stays 1
    tel = make_telemetry(2 * DAY_MIN, episodes=[
        ("boiler_load_kw_th", 420, 540, 450.0),
        ("fuel_rate_kg_per_h", 420, 540, 450.0 * KG_PER_H_PER_KW_TH),
    ])
    assert of_kinds(_detect(tel), K_HX) == []


def test_excess_air_does_not_raise_condensate_or_hx_events():
    tel = make_telemetry(2 * DAY_MIN, episodes=[("o2_pct", 600, 780, 9.8)])
    assert of_kinds(_detect(tel), K_COND | K_HX) == []


def test_condensate_drop_does_not_raise_excess_air_or_hx_events():
    tel = make_telemetry(2 * DAY_MIN, episodes=[("condensate_return_pct", 600, 780, 30.0)])
    assert of_kinds(_detect(tel), K_O2 | K_HX) == []


def test_overlapping_faults_on_different_channels_give_one_event_each():
    # §7a: fault effects add where faults overlap, on separate channels they stay separate events
    tel = make_telemetry(2 * DAY_MIN, episodes=[
        ("o2_pct", 600, 780, 9.8),
        ("condensate_return_pct", 700, 900, 30.0),
    ])
    events = _detect(tel)
    expect_one(events, K_O2, 600, 780)
    expect_one(events, K_COND, 700, 900)


def test_varying_symptom_size_inside_one_window_is_one_event():
    # PLAN 6d: de-bounce, one fault is one event. O2 wanders between 8.0 and 11.0 but is high throughout.
    tel = make_telemetry(2 * DAY_MIN, episodes=[("o2_pct", 600, 780, lambda i: 8.0 + (i % 4))])
    expect_one(_detect(tel), K_O2, 600, 780)


def test_same_symptom_on_two_days_is_two_events():
    # the same excess-air fault on day 0 (10:00-13:00) and again on day 1 at a different time of day (20:00-23:00):
    # two separate faults, two events. Different clock times on purpose: §7a says the plan repeats daily, so a
    # detector may compare a minute with the same minute on other days.
    tel = make_telemetry(5 * DAY_MIN, episodes=[("o2_pct", 600, 780, 9.8), ("o2_pct", 1200 + DAY_MIN, 1380 + DAY_MIN, 9.8)])
    hits = of_kinds(_detect(tel), K_O2)
    assert len(hits) == 2
    assert abs(hits[0].start_min - 600) <= TOL_MIN and abs(hits[1].start_min - (1200 + DAY_MIN)) <= TOL_MIN


# ---------------------------------------------------------------------------- boundaries
def test_symptom_at_the_first_sample_is_flagged_from_the_start():
    tel = make_telemetry(3 * DAY_MIN, episodes=[("o2_pct", 0, EVENT_MIN, 9.8)])
    hit = expect_one(_detect(tel), K_O2, 0, EVENT_MIN)
    assert hit.start_min >= 0


def test_symptom_at_the_last_sample_is_flagged_to_the_end():
    n = 3 * DAY_MIN
    tel = make_telemetry(n, episodes=[("o2_pct", n - EVENT_MIN, n, 9.8)])
    hit = expect_one(_detect(tel), K_O2, n - EVENT_MIN, n)
    assert hit.end_min <= n + SAMPLE_INTERVAL_MIN


def test_constant_telemetry_does_not_crash_or_flag():
    # every channel exactly constant (zero variance everywhere): no division by zero, no events
    assert _detect(make_telemetry(DAY_MIN)) == []


def test_single_sample_telemetry_gives_no_events_or_a_value_error():
    tel = make_telemetry(1)
    try:
        assert _detect(tel) == []
    except ValueError:
        pass


def test_empty_telemetry_gives_no_events_or_a_value_error():
    tel = {name: () for name, _ in TELEMETRY_COLUMNS}
    try:
        assert _detect(tel) == []
    except ValueError:
        pass


# ---------------------------------------------------------------------------- NaN: skipped, never invented (§7a)
def test_one_missing_sample_inside_a_symptom_keeps_one_event():
    tel = make_telemetry(2 * DAY_MIN, episodes=[("o2_pct", 600, 780, 9.8), ("o2_pct", 700, 701, float("nan"))])
    expect_one(_detect(tel), K_O2, 600, 780)


def test_long_nan_gap_inside_a_symptom_is_not_filled_in():
    # 30 min of NaN in the middle of the O2 symptom. §7a: a consumer does not invent values across a gap.
    nan = float("nan")
    tel = make_telemetry(2 * DAY_MIN, episodes=[("o2_pct", 600, 780, 9.8), ("o2_pct", 650, 680, nan)])
    hits = of_kinds(_detect(tel), K_O2)
    assert hits, "the data on both sides of the gap still shows the symptom"
    assert any(h.start_min < 650 and h.end_min > 600 for h in hits)    # something covers the part before the gap
    assert any(h.end_min > 680 and h.start_min < 780 for h in hits)    # and the part after it
    assert not any(h.start_min >= 650 and h.end_min <= 680 for h in hits)   # nothing lives only inside the gap


@pytest.mark.parametrize("column", ["o2_pct", "condensate_return_pct", "ramp_attainment_frac",
                                    "boiler_load_kw_th", "stack_temp_c", "fuel_rate_kg_per_h"])
def test_nan_run_in_a_healthy_channel_is_never_flagged(column):
    # a sensor offline is not a fault symptom: NaN must not count as 0 or as a high value
    tel = make_telemetry(2 * DAY_MIN, episodes=[(column, 1000, 1200, float("nan"))])
    assert _detect(tel) == []


@pytest.mark.parametrize("column", ["o2_pct", "condensate_return_pct", "ramp_attainment_frac"])
def test_all_nan_channel_gives_no_events_and_no_crash(column):
    tel = make_telemetry(2 * DAY_MIN, episodes=[(column, 0, 2 * DAY_MIN, float("nan"))])
    assert _detect(tel) == []


def test_all_nan_o2_does_not_hide_a_condensate_fault_in_another_channel():
    tel = make_telemetry(2 * DAY_MIN, episodes=[
        ("o2_pct", 0, 2 * DAY_MIN, float("nan")),
        ("condensate_return_pct", 600, 780, 30.0),
    ])
    events = _detect(tel)
    expect_one(events, K_COND, 600, 780)
    assert of_kinds(events, K_O2) == []


def test_every_channel_all_nan_gives_no_events():
    nan = float("nan")
    tel = make_telemetry(DAY_MIN, episodes=[(c, 0, DAY_MIN, nan) for c in BASE])
    assert _detect(tel) == []


# ---------------------------------------------------------------------------- invalid input
def test_mismatched_column_lengths_raise_value_error():
    tel = make_telemetry(DAY_MIN)
    tel["o2_pct"] = tel["o2_pct"][:-1]
    with pytest.raises(ValueError):
        _detect(tel)


def test_unknown_column_raises_value_error():
    tel = dict(make_telemetry(DAY_MIN))
    tel["flue_gas_pressure_pa"] = (101_325.0,) * DAY_MIN
    with pytest.raises(ValueError):
        _detect(tel)


def test_negative_minutes_raise_value_error():
    # SPEC §7a: time_min counts from 00:00 of day 0, so it is never negative
    tel = dict(make_telemetry(DAY_MIN, t0_min=-10))
    with pytest.raises(ValueError):
        _detect(tel)


def test_time_going_backwards_raises_value_error():
    tel = dict(make_telemetry(DAY_MIN))
    t = list(tel["time_min"])
    t[500], t[501] = t[501], t[500]
    tel["time_min"] = tuple(t)
    with pytest.raises(ValueError):
        _detect(tel)


def test_nan_in_time_min_raises_value_error():
    # §7a: time_min is never NaN
    tel = dict(make_telemetry(DAY_MIN))
    t = list(tel["time_min"])
    t[10] = float("nan")
    tel["time_min"] = tuple(t)
    with pytest.raises(ValueError):
        _detect(tel)


# ---------------------------------------------------------------------------- purity
def test_detector_does_not_mutate_its_input():
    tel = make_telemetry(2 * DAY_MIN, episodes=[("o2_pct", 600, 780, 9.8)])
    before = {k: tuple(v) for k, v in tel.items()}
    keys_before = list(tel)
    _detect(tel)
    assert {k: tuple(v) for k, v in tel.items()} == before
    assert list(tel) == keys_before


def test_detector_accepts_a_read_only_mapping():
    tel = MappingProxyType(make_telemetry(2 * DAY_MIN, episodes=[("o2_pct", 600, 780, 9.8)]))
    expect_one(_detect(tel), K_O2, 600, 780)


def test_same_input_gives_the_same_events():
    tel = make_telemetry(2 * DAY_MIN, episodes=[("o2_pct", 600, 780, 9.8), ("condensate_return_pct", 900, 1100, 30.0)])
    assert _detect(tel) == _detect(tel)


# ---------------------------------------------------------------------------- batch slip (LOW CONFIDENCE)
# §7a gives the symptom ("the boiler_load_kw_th profile shifts later on the affected days, the same plan repeats
# every day") but no detection rule, no day count and no threshold. These two tests only say: a day whose load
# profile equals the other days is not a slip, and a day whose profile is shifted later is.
def _pattern_load(shifted_days=(), shift_min=180):
    # 150 kW_th always, plus a 1200 kW_th heating block of 120 min that normally starts 06:00 (minute 360)
    def load(i):
        day, minute = divmod(i, DAY_MIN)
        start = 360 + (shift_min if day in shifted_days else 0)
        return 1350.0 if start <= minute < start + 120 else 150.0
    return load


def test_identical_daily_profiles_have_no_batch_slip():
    tel = make_telemetry(6 * DAY_MIN, load_fn=_pattern_load())
    assert of_kinds(_detect(tel), K_SLIP) == []


def test_a_profile_shifted_later_on_two_days_is_a_batch_slip_on_those_days_only():
    tel = make_telemetry(6 * DAY_MIN, load_fn=_pattern_load(shifted_days=(3, 4)))
    hits = of_kinds(_detect(tel), K_SLIP)
    assert hits, "the shifted days differ from the other four by a 3 h delay"
    for h in hits:
        assert h.start_min >= 3 * DAY_MIN - TOL_MIN and h.end_min <= 5 * DAY_MIN + TOL_MIN, h


# =====================================================================================================
# Spec gaps made visible: these cannot be written without inventing numbers (see the report).
# =====================================================================================================
@pytest.mark.skip(reason="SPEC GAP: §7/§7a give no detection threshold (O2 rise, return drop, attainment), so 'exactly at threshold' cannot be typed")
def test_symptom_exactly_at_threshold_boundary():
    raise AssertionError


@pytest.mark.skip(reason="SPEC GAP: no minimum event duration or de-bounce window in §7/§7a/PLAN, so 'shorter than minimum' cannot be typed")
def test_window_shorter_than_minimum_duration_is_not_an_event():
    raise AssertionError


@pytest.mark.skip(reason="SPEC GAP: no formula for rs/day or kg coal/day of excess air, condensate or hx events")
def test_event_cost_rs_and_coal_kg_per_day():
    raise AssertionError


@pytest.mark.skip(reason="SPEC GAP: BEE Guide Book 2 Ch. 2 worked example not in docs/ and may not be typed from memory (Q17)")
def test_bee_worked_example_efficiency_within_half_a_point():
    raise AssertionError


@pytest.mark.skip(reason="SPEC GAP: indirect-efficiency function signature and coal analysis input not specified (§7 'follow the book')")
def test_efficiency_edge_cases_stack_below_ambient_and_boiler_off():
    raise AssertionError


# =====================================================================================================
# Properties
# =====================================================================================================
_SYMPTOM = {
    "o2": (K_O2, "o2_pct", 9.8),
    "condensate": (K_COND, "condensate_return_pct", 30.0),
    "ramp": (K_HX, "ramp_attainment_frac", 0.5),
}
_N3 = 3 * DAY_MIN
_FAST = settings(deadline=10_000, max_examples=50, suppress_health_check=[HealthCheck.too_slow])


@_FAST
@given(channel=st.sampled_from(sorted(_SYMPTOM)), start=st.integers(200, 900), length=st.integers(120, 600),
       offset_min=st.integers(0, 5000))
def test_property_events_move_with_time_min_by_exactly_the_offset(detector_present, channel, start, length, offset_min):
    kinds, column, value = _SYMPTOM[channel]
    episodes = [(column, start, start + length, value)]
    base = _detect(make_telemetry(_N3, episodes=episodes))
    moved = _detect(make_telemetry(_N3, t0_min=offset_min, episodes=episodes))
    assert [(e.kind, e.start_min + offset_min, e.end_min + offset_min) for e in base] == \
           [(e.kind, e.start_min, e.end_min) for e in moved]


@_FAST
@given(channel=st.sampled_from(sorted(_SYMPTOM)), start=st.integers(0, 3000), length=st.integers(60, 600),
       offset_min=st.integers(0, 5000))
def test_property_flagged_windows_lie_inside_the_data(detector_present, channel, start, length, offset_min):
    kinds, column, value = _SYMPTOM[channel]
    tel = make_telemetry(_N3, t0_min=offset_min, episodes=[(column, start, start + length, value)])
    first, last = tel["time_min"][0], tel["time_min"][-1]
    for e in _detect(tel):
        assert first <= e.start_min < e.end_min <= last + SAMPLE_INTERVAL_MIN, (e, first, last)


@_FAST
@given(channel=st.sampled_from(sorted(_SYMPTOM)), start=st.integers(200, 900),
       short=st.integers(120, 400), extra=st.integers(0, 300))
def test_property_longer_window_of_the_same_symptom_never_lowers_flagged_minutes(detector_present, channel, start, short, extra):
    kinds, column, value = _SYMPTOM[channel]
    short_events = _detect(make_telemetry(_N3, episodes=[(column, start, start + short, value)]))
    long_events = _detect(make_telemetry(_N3, episodes=[(column, start, start + short + extra, value)]))
    assert flagged_minutes(long_events, kinds) >= flagged_minutes(short_events, kinds) - 1e-9


@_FAST
@given(shift_days=st.integers(0, 40))
def test_property_batch_slip_events_move_with_a_whole_day_time_shift(detector_present, shift_days):
    load = _pattern_load(shifted_days=(3, 4))
    base = _detect(make_telemetry(6 * DAY_MIN, load_fn=load))
    moved = _detect(make_telemetry(6 * DAY_MIN, t0_min=shift_days * DAY_MIN, load_fn=load))
    offset = shift_days * DAY_MIN
    assert [(e.kind, e.start_min + offset, e.end_min + offset) for e in base] == \
           [(e.kind, e.start_min, e.end_min) for e in moved]


# =====================================================================================================
# ONE integration test: the public simulate() with the development seed, coarse sanity only (D40).
# Never reads the run's ground truth; never asserts recall or precision.
# =====================================================================================================
def test_integration_dev_seed_simulated_run_is_detected_deterministically(plant, ref_plan):
    from ushma import config, simulate   # the only place a detector test touches the simulator

    seed = config.load_dev_seed()
    n_days = 3
    run = simulate.simulate(plant, ref_plan, None, seed, n_days=n_days)
    first = _detect(run.telemetry)
    second = _detect(run.telemetry)
    assert first == second
    for e in first:
        assert isinstance(e.kind, str) and e.kind
        assert 0 <= e.start_min < e.end_min <= n_days * DAY_MIN + SAMPLE_INTERVAL_MIN
