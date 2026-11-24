"""E3 Auto-Pinch: property and metamorphic tests (SPEC 6, D24, D44; PLAN 1 "Pinch: Q_h,min + hot duty = cold duty + Q_c,min").

Written from the SPEC, types.py and the pydoc signatures only; the module body was not read.

What test_pinch.py already has (so it is NOT repeated here): the first-law identity and non-negative utilities; adding a hot or
a cold stream; raising dT_min never lowers the utilities / never raises recovery (problem_table); reverse-order invariance of
Q_h,min and Q_c,min only; CP scaling by an integer k on the four GJ figures (problem_table) and on recovery and tank
(time_slice); composite-curve monotonicity; one slice holding everything equals the problem table and needs no tank; recovery
+ tank never exceeds the time-average recovery and tank bounds; idle slices; the differential test against a plain-Python
statement of D44.

What this file adds (new relations):
  * permutation of the streams, checked on all six PinchResult fields including both pinch temperatures, and inside a slice;
  * splitting one stream into two equal-CP halves (parallel) and into two temperature pieces of the same CP (serial);
  * CP scaling by a non-integer k, checked on every field, with the pinch temperatures exactly unchanged;
  * mirror symmetry (swap hot and cold, T -> 200 - T): hot and cold utilities swap, recovery is unchanged;
  * the problem table of a union of two stream sets is never worse than the two apart (Q_h,min and Q_c,min sub-additive,
    recovery super-additive), and merging two ADJACENT slices never lowers recovery_gj;
  * dT_min monotonicity of the time-slice recovery.

Generators are integer-valued, like the ones in test_pinch.py: the pinch is a discrete zero crossing of the cascade, so with
integer data every sum is exact and no float noise can move it by an interval.
"""
import dataclasses

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from ushma import pinch
from ushma.types import PinchResult, Stream

PINCH = settings(deadline=10_000, max_examples=200, derandomize=True, print_blob=True, database=None,
                 suppress_health_check=list(HealthCheck))
TOL = 1e-9
MIRROR_C = 200.0            # T -> 200 - T; streams reach 0..210 C, so a mirrored temperature can be slightly below 0 C (accepted)

GJ_FIELDS = ("q_hot_min_gj", "q_cold_min_gj", "cold_duty_gj", "max_recovery_gj")
TEMP_FIELDS = ("pinch_shifted_c", "pinch_shifted_top_c")


# ------------------------------------------------------------------------------------------------ generators
_temp = st.integers(0, 150).map(float)
_drop = st.integers(2, 60).map(float)                      # at least 2 K so a stream can be split in the middle
_cp = st.integers(1, 5000).map(lambda x: float(2 * x))     # even, so a half is still an integer
_dt = st.integers(1, 60).map(float)


@st.composite
def _hot(draw):
    t = draw(_temp)
    return Stream(t + draw(_drop), t, draw(_cp))


@st.composite
def _cold(draw):
    t = draw(_temp)
    return Stream(t, t + draw(_drop), draw(_cp))


_hots = st.lists(_hot(), max_size=4)
_colds = st.lists(_cold(), max_size=4)
_slice = st.tuples(_hots, _colds)
_slices = st.lists(_slice, min_size=1, max_size=4)


def _nonempty(hot, cold) -> bool:
    return bool(hot or cold)               # problem_table rejects an empty problem (SPEC gap noted in test_pinch.py)


def _same_result(a: PinchResult, b: PinchResult, *, what: str = "") -> None:
    """Every field of two results agrees (the GJ figures to 1e-9; the pinch temperatures to 1e-9 too, they are exact here)."""
    for f in dataclasses.fields(PinchResult):
        assert getattr(a, f.name) == pytest.approx(getattr(b, f.name), abs=TOL), f"{what} {f.name}"


def _slice_result(slices, dt):
    r = pinch.time_slice_pinch(slices, dt)
    return r.recovery_gj, r.required_tank_gj


def _scaled(streams, k):
    return [dataclasses.replace(s, cp_mj_per_k=k * s.cp_mj_per_k) for s in streams]


def _mirror(streams):
    """T -> 200 - T. A hot stream becomes a cold stream and the other way round (the caller swaps the lists)."""
    return [Stream(MIRROR_C - s.t_supply_c, MIRROR_C - s.t_target_c, s.cp_mj_per_k) for s in streams]


# ================================================================================ problem_table
@PINCH
@given(_hots, _colds, _dt, st.data())
def test_property_stream_order_changes_no_field(hot, cold, dt, data):
    """SPEC 6 step 2 sorts the shifted temperatures: any permutation of the hot list and of the cold list gives the same
    PinchResult in all six fields, both pinch temperatures included (test_pinch.py checks reversal on two fields)."""
    assume(_nonempty(hot, cold))
    hot2, cold2 = data.draw(st.permutations(hot)), data.draw(st.permutations(cold))
    _same_result(pinch.problem_table(hot, cold, dt), pinch.problem_table(hot2, cold2, dt), what="permuted")


@PINCH
@given(_hots, _colds, _dt, st.data())
def test_property_splitting_a_stream_into_two_equal_cp_halves_changes_nothing(hot, cold, dt, data):
    """SPEC 6 step 3 sums CP x dT over the streams spanning an interval, so one stream of CP c is the same as two streams of
    the same temperatures and CP c/2 each. Every field of the result is unchanged, wherever the halves sit in the list."""
    assume(_nonempty(hot, cold))
    side = data.draw(st.sampled_from([s for s, l in (("hot", hot), ("cold", cold)) if l]))
    streams = list(hot if side == "hot" else cold)
    i = data.draw(st.integers(0, len(streams) - 1))
    half = dataclasses.replace(streams[i], cp_mj_per_k=streams[i].cp_mj_per_k / 2)
    j = data.draw(st.integers(0, len(streams)))
    split = streams[:i] + [half] + streams[i + 1:]
    split.insert(j, half)
    new_hot, new_cold = (split, cold) if side == "hot" else (hot, split)
    _same_result(pinch.problem_table(hot, cold, dt), pinch.problem_table(new_hot, new_cold, dt), what=f"split {side}")


@PINCH
@given(_hots, _colds, _dt, st.data())
def test_property_splitting_a_stream_at_an_intermediate_temperature_changes_nothing(hot, cold, dt, data):
    """A stream a -> b with CP c is the same as a -> m plus m -> b, both with CP c (the duty and the heat flow across every
    temperature are the same). The extra break point m adds an interval with the same net, so every field is unchanged,
    including the pinch region (a new zero at m can only lie inside a flat zero stretch of the cascade)."""
    assume(_nonempty(hot, cold))
    side = data.draw(st.sampled_from([s for s, l in (("hot", hot), ("cold", cold)) if l]))
    streams = list(hot if side == "hot" else cold)
    i = data.draw(st.integers(0, len(streams) - 1))
    s = streams[i]
    lo, hi = sorted((s.t_supply_c, s.t_target_c))
    m = float(data.draw(st.integers(int(lo) + 1, int(hi) - 1)))
    parts = [Stream(s.t_supply_c, m, s.cp_mj_per_k), Stream(m, s.t_target_c, s.cp_mj_per_k)]
    split = streams[:i] + parts + streams[i + 1:]
    new_hot, new_cold = (split, cold) if side == "hot" else (hot, split)
    _same_result(pinch.problem_table(hot, cold, dt), pinch.problem_table(new_hot, new_cold, dt), what=f"serial {side}")


@PINCH
@given(_hots, _colds, _dt, st.sampled_from([0.25, 0.5, 2.0, 3.0, 4.0, 7.0, 10.0]))
def test_property_scaling_every_cp_by_k_scales_the_gj_figures_and_keeps_every_temperature(hot, cold, dt, k):
    """SPEC 6: duties are CP x dT, so every CP x k multiplies Q_h,min, Q_c,min, cold duty and max recovery by k; the
    cascade keeps its shape, so both pinch temperatures are exactly unchanged (non-integer k here; test_pinch.py uses 1-5)."""
    assume(_nonempty(hot, cold))
    a = pinch.problem_table(hot, cold, dt)
    b = pinch.problem_table(_scaled(hot, k), _scaled(cold, k), dt)
    for name in GJ_FIELDS:
        assert getattr(b, name) == pytest.approx(k * getattr(a, name), rel=1e-12, abs=TOL * k), name
    for name in TEMP_FIELDS:
        assert getattr(b, name) == getattr(a, name), name


@PINCH
@given(_hots, _colds, _dt)
def test_property_mirror_image_swaps_the_two_utilities_and_keeps_recovery(hot, cold, dt):
    """Symmetry of SPEC 6 steps 1-5: replace every temperature T by 200 - T and exchange the roles (a hot stream becomes a cold
    one). The hot shift -dT/2 and the cold shift +dT/2 map into each other, the cascade is read from the other end, so Q_h,min
    and Q_c,min swap, cold duty becomes hot duty, and max recovery (= duty - the utility on its own side) is unchanged.
    The pinch temperatures are NOT compared: whether the end points of the cascade count as the pinch is a convention."""
    assume(_nonempty(hot, cold))
    a = pinch.problem_table(hot, cold, dt)
    m = pinch.problem_table(_mirror(cold), _mirror(hot), dt)
    hot_duty_gj = sum(s.cp_mj_per_k * abs(s.t_supply_c - s.t_target_c) for s in hot) / 1000
    assert m.q_hot_min_gj == pytest.approx(a.q_cold_min_gj, abs=TOL)
    assert m.q_cold_min_gj == pytest.approx(a.q_hot_min_gj, abs=TOL)
    assert m.cold_duty_gj == pytest.approx(hot_duty_gj, abs=TOL)
    assert m.max_recovery_gj == pytest.approx(a.max_recovery_gj, abs=TOL)


@PINCH
@given(_slice, _slice, _dt)
def test_property_pooling_two_stream_sets_never_needs_more_utility_than_keeping_them_apart(first, second, dt):
    """SPEC 6 step 4: Q_h,min is the largest deficit of the cumulative heat flow over all temperatures; the flow at a given
    temperature is a sum over the streams, so the maximum of a sum is at most the sum of the maxima:
    Q_h,min(A union B) <= Q_h,min(A) + Q_h,min(B), and the same for Q_c,min. Cold duty adds exactly, so
    max_recovery(A union B) >= max_recovery(A) + max_recovery(B): pooling can only help."""
    (ha, ca), (hb, cb) = first, second
    assume(_nonempty(ha, ca) and _nonempty(hb, cb))
    a, b = pinch.problem_table(ha, ca, dt), pinch.problem_table(hb, cb, dt)
    u = pinch.problem_table(ha + hb, ca + cb, dt)
    assert u.q_hot_min_gj <= a.q_hot_min_gj + b.q_hot_min_gj + TOL
    assert u.q_cold_min_gj <= a.q_cold_min_gj + b.q_cold_min_gj + TOL
    assert u.cold_duty_gj == pytest.approx(a.cold_duty_gj + b.cold_duty_gj, abs=TOL)
    assert u.max_recovery_gj >= a.max_recovery_gj + b.max_recovery_gj - TOL


# ================================================================================ time_slice_pinch
@PINCH
@given(_slices, _dt, st.data())
def test_property_time_slice_stream_order_inside_a_slice_changes_nothing(slices, dt, data):
    """SPEC 6 / D44: the figures per slice come from the problem table, which does not depend on stream order. Permuting the
    hot and cold lists of every slice (slice order stays) leaves recovery_gj and required_tank_gj unchanged."""
    assume(any(h or c for h, c in slices))
    shuffled = [(data.draw(st.permutations(h)), data.draw(st.permutations(c))) for h, c in slices]
    a, b = _slice_result(slices, dt), _slice_result(shuffled, dt)
    assert b == pytest.approx(a, abs=TOL)


@PINCH
@given(_slices, _dt, st.data())
def test_property_time_slice_splitting_a_stream_into_equal_halves_changes_nothing(slices, dt, data):
    """Parallel split inside one slice (CP c -> two streams of CP c/2): the slice's cascade is the same, so every slice
    figure, the all-streams cap and the FIFO result are unchanged."""
    cand = [(k, side) for k, (h, c) in enumerate(slices) for side, l in (("hot", h), ("cold", c)) if l]
    assume(cand)
    k, side = data.draw(st.sampled_from(cand))
    h, c = slices[k]
    streams = list(h if side == "hot" else c)
    i = data.draw(st.integers(0, len(streams) - 1))
    half = dataclasses.replace(streams[i], cp_mj_per_k=streams[i].cp_mj_per_k / 2)
    split = streams[:i] + [half, half] + streams[i + 1:]
    changed = list(slices)
    changed[k] = (split, c) if side == "hot" else (h, split)
    a, b = _slice_result(slices, dt), _slice_result(changed, dt)
    assert b == pytest.approx(a, abs=TOL)


@PINCH
@given(_slices, _dt, st.sampled_from([0.25, 0.5, 2.0, 3.0, 7.0]))
def test_property_time_slice_scaling_every_cp_by_a_non_integer_k_scales_recovery_and_tank(slices, dt, k):
    """Every duty, every slice figure and the cap are linear in CP, and FIFO with a cap is positively homogeneous, so
    recovery_gj and required_tank_gj both scale by k (test_pinch.py covers integer k 1-5)."""
    assume(any(h or c for h, c in slices))
    a = _slice_result(slices, dt)
    b = _slice_result([(_scaled(h, k), _scaled(c, k)) for h, c in slices], dt)
    assert b == pytest.approx((k * a[0], k * a[1]), rel=1e-12, abs=TOL * k)


@PINCH
@given(_slices, _dt, _dt)
def test_property_time_slice_recovery_never_rises_with_dt_min(slices, dt_a, dt_b):
    """recovery_gj is the sum over slices of max_recovery, and each of those never rises with dT_min (SPEC 6, same relation as
    for problem_table). The required tank is NOT asserted: the cap and the stocks move in different directions."""
    assume(any(h or c for h, c in slices))
    lo, hi = sorted((dt_a, dt_b))
    assert _slice_result(slices, hi)[0] <= _slice_result(slices, lo)[0] + TOL


@PINCH
@given(_slices, _dt, st.data())
def test_property_merging_two_adjacent_slices_never_lowers_recovery(slices, dt, data):
    """SPEC 6 / D44: recovery_gj is the sum of the slices' own max recovery. Merging slices i and i+1 into one slice pools
    their streams, and max recovery is super-additive under pooling (see the problem-table test above), so recovery_gj of the
    merged day is at least the original. It also stays within the time-average recovery of all streams (the sliced bound)."""
    assume(len(slices) >= 2 and any(h or c for h, c in slices))
    i = data.draw(st.integers(0, len(slices) - 2))
    merged = slices[:i] + [(slices[i][0] + slices[i + 1][0], slices[i][1] + slices[i + 1][1])] + slices[i + 2:]
    before, after = _slice_result(slices, dt), _slice_result(merged, dt)
    assert after[0] >= before[0] - TOL
    all_hot, all_cold = [s for h, _ in slices for s in h], [s for _, c in slices for s in c]
    assert after[0] <= pinch.problem_table(all_hot, all_cold, dt).max_recovery_gj + TOL


@PINCH
@given(_slices, _dt)
def test_property_time_slice_recovery_is_the_same_for_the_mirror_image(slices, dt):
    """Mirror symmetry of the per-slice problem table (hot <-> cold, T -> 200 - T) leaves each slice's max recovery, hence
    recovery_gj, unchanged. The tank is not compared: FIFO ordering is not mirror-symmetric."""
    assume(any(h or c for h, c in slices))
    mirrored = [(_mirror(c), _mirror(h)) for h, c in slices]
    assert _slice_result(mirrored, dt)[0] == pytest.approx(_slice_result(slices, dt)[0], abs=TOL)
