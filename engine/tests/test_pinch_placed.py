"""Composite curves placed on one enthalpy axis (SPEC §6, for the Recipe & Pinch screen; the UI computes nothing).

Convention (Linnhoff): the hot composite starts at H = 0 at its coldest point; the cold composite is shifted right by the
minimum cold utility Q_c,min. Then the horizontal overlap is the maximum heat recovery, the hot curve's left overhang is
Q_c,min, the cold curve's right overhang is Q_h,min, and the vertical gap in the overlap is never below dt_min.
"""
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from ushma import config, pinch
from ushma.types import PlacedComposites, Stream

K = 1000.0
HOT = [Stream(150, 60, 2 * K), Stream(90, 60, 8 * K)]              # the textbook four-stream case of test_pinch.py
COLD = [Stream(20, 125, 2.5 * K), Stream(25, 100, 3 * K)]


def _temp_at(curve, h):
    """Temperature(s) of a piecewise-linear (enthalpy, temp) curve at enthalpy h: (lowest, highest) when it jumps."""
    temps = [t for x, t in curve if abs(x - h) <= 1e-9]
    for (x0, t0), (x1, t1) in zip(curve, curve[1:]):
        if x0 - 1e-9 < h < x1 + 1e-9 and x1 - x0 > 1e-9:
            temps.append(t0 + (t1 - t0) * min(1.0, max(0.0, (h - x0) / (x1 - x0))))
    return min(temps), max(temps)


def _min_gap(r):
    a, b = r.overlap_start_gj, r.overlap_end_gj
    points = sorted({a, b} | {x for x, _ in r.hot + r.cold if a < x < b})
    worst = float("inf")
    for h0, h1 in zip(points, points[1:]):
        for h in (h0 + (h1 - h0) * 1e-6, (h0 + h1) / 2, h1 - (h1 - h0) * 1e-6):
            worst = min(worst, _temp_at(r.hot, h)[0] - _temp_at(r.cold, h)[1])
    return worst


def _check(hot, cold, dt):
    r = pinch.placed_composites(hot, cold, dt)
    table = pinch.problem_table(hot, cold, dt)
    hot_curve, cold_curve = pinch.composite_curves(hot, cold)
    assert isinstance(r, PlacedComposites)
    assert r.cold_offset_gj == pytest.approx(table.q_cold_min_gj, abs=1e-9)
    assert r.hot == hot_curve                                                    # the hot curve is not moved
    assert [t for _, t in r.cold] == [t for _, t in cold_curve]
    assert [x for x, _ in r.cold] == pytest.approx([x + r.cold_offset_gj for x, _ in cold_curve], abs=1e-9)
    return r, table


def test_textbook_case_overlap_overhangs_and_closest_approach():
    r, table = _check(HOT, COLD, 10)
    hot_end, cold_end = r.hot[-1][0], r.cold[-1][0]
    assert r.overlap_end_gj - r.overlap_start_gj == pytest.approx(table.max_recovery_gj) == pytest.approx(450)
    assert r.overlap_start_gj == pytest.approx(table.q_cold_min_gj) == pytest.approx(60)
    assert cold_end - hot_end == pytest.approx(table.q_hot_min_gj) == pytest.approx(20)
    assert r.closest_hot_c - r.closest_cold_c == pytest.approx(10)
    assert r.overlap_start_gj - 1e-9 <= r.closest_gj <= r.overlap_end_gj + 1e-9
    assert _min_gap(r) == pytest.approx(10, abs=1e-3)


def test_golden_case_needs_no_offset():
    case = config.load_golden_sanity_case()
    cp = case["fabric_kg"] * case["liquor_ratio"] / 1000 * 4.186
    hot = [Stream(t, case["effluent_target_temp_c"], cp) for t in case["drain_temps_c"]]
    cold = [Stream(a, b, cp) for _, a, b in case["baths"]]
    r, table = _check(hot, cold, config.load_plant().pinch_dt_min_k)
    assert r.cold_offset_gj == 0.0 and r.overlap_start_gj == pytest.approx(0.0, abs=1e-9)
    assert r.overlap_end_gj == pytest.approx(table.max_recovery_gj) == pytest.approx(40.2, abs=0.1)
    assert r.closest_hot_c - r.closest_cold_c >= config.load_plant().pinch_dt_min_k - 1e-6


@pytest.mark.parametrize("hot, cold", [(HOT, []), ([], COLD), ([Stream(50, 40, K)], [Stream(80, 90, K)])],
                         ids=["hot only", "cold only", "no temperature overlap"])
def test_no_recovery_means_no_overlap_and_no_closest_approach(hot, cold):
    r, table = _check(hot, cold, 10)
    assert table.max_recovery_gj == pytest.approx(0.0)
    assert r.overlap_start_gj is None and r.overlap_end_gj is None
    assert r.closest_gj is None and r.closest_hot_c is None and r.closest_cold_c is None


@pytest.mark.parametrize("bad", [None, (x for x in HOT)])
def test_bad_stream_collections_are_rejected(bad):
    with pytest.raises(ValueError):
        pinch.placed_composites(bad, COLD, 10)


_temps = st.integers(min_value=10, max_value=140)
_cp = st.integers(min_value=1, max_value=20).map(lambda c: c * 100.0)
_hots = st.lists(st.tuples(_temps, st.integers(5, 60), _cp).map(lambda x: Stream(x[0] + x[1], x[0], x[2])), min_size=1, max_size=4)
_colds = st.lists(st.tuples(_temps, st.integers(5, 60), _cp).map(lambda x: Stream(x[0], x[0] + x[1], x[2])), min_size=1, max_size=4)


@settings(max_examples=200, deadline=10_000, derandomize=True)
@given(_hots, _colds, st.integers(min_value=0, max_value=30))
def test_property_overlap_is_the_recovery_and_the_curves_never_get_closer_than_dt_min(hot, cold, dt):
    r, table = _check(hot, cold, dt)
    assume(table.max_recovery_gj > 1e-6)
    assert r.overlap_end_gj - r.overlap_start_gj == pytest.approx(table.max_recovery_gj, abs=1e-6)
    assert r.overlap_start_gj == pytest.approx(table.q_cold_min_gj, abs=1e-6)
    assert r.cold[-1][0] - r.hot[-1][0] == pytest.approx(table.q_hot_min_gj, abs=1e-6)
    assert r.closest_hot_c - r.closest_cold_c >= dt - 1e-6
    assert r.closest_hot_c - r.closest_cold_c == pytest.approx(_min_gap(r), abs=1e-2)
