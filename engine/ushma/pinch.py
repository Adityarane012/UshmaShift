"""E3 Auto-Pinch: problem table algorithm, Linnhoff (SPEC §6).

Our own implementation — no pinch framework is imported (D15).
Composite curves, the time-slice cascade with required tank, and the heat-pump placement check are below.
"""
from __future__ import annotations

import math
from typing import Sequence

from ushma.types import HeatPumpPlacement, PinchResult, PlacedComposites, Stream, TimeSlicePinchResult

_EPS = 1e-9   # numerical tolerance for float comparisons (GJ and °C), not a physical constant


def _check_stream_lists(hot: object, cold: object) -> None:
    """Both stream collections must be a list or tuple, checked before anything is iterated.

    A generator would be consumed by the first pass and then read as empty (a silent wrong number);
    None, a set or any other type is also refused. Raises ValueError. SPEC §6.
    """
    for kind, streams in (("hot", hot), ("cold", cold)):
        if not isinstance(streams, (list, tuple)):
            raise ValueError(f"{kind} streams must be a list or tuple of Stream, got {type(streams).__name__}")


def _check_streams(hot: Sequence[Stream], cold: Sequence[Stream]) -> None:
    """Reject streams that would give a silent wrong number (engine rule: never NaN, never a flipped sign).

    Both collections must be a list or tuple (not a generator, None or a set). Every item must be a Stream, every field must be finite, cp_mj_per_k ≥ 0, a hot stream must cool and a
    cold stream must heat. CP = 0 is allowed (zero duty, no effect). Raises ValueError. Units: °C, MJ/K. SPEC §6.
    """
    _check_stream_lists(hot, cold)
    for kind, streams in (("hot", hot), ("cold", cold)):
        for s in streams:
            if not isinstance(s, Stream):
                raise ValueError(f"{kind} stream list must contain only Stream objects, got {s!r}")
            if not all(math.isfinite(v) for v in (s.t_supply_c, s.t_target_c, s.cp_mj_per_k)):
                raise ValueError(f"{kind} stream has a non-finite value: {s}")
            if s.cp_mj_per_k < 0:
                raise ValueError(f"{kind} stream cp_mj_per_k must be ≥ 0: {s}")
    for s in hot:
        if s.t_supply_c <= s.t_target_c:
            raise ValueError(f"hot stream must cool down: {s}")
    for s in cold:
        if s.t_supply_c >= s.t_target_c:
            raise ValueError(f"cold stream must heat up: {s}")


def problem_table(hot: Sequence[Stream], cold: Sequence[Stream], dt_min_k: float) -> PinchResult:
    """Minimum utilities and pinch temperature for a set of streams (SPEC §6).

        1. shift hot by −ΔT_min/2, cold by +ΔT_min/2
        2. sort all shifted temperatures descending → intervals
        3. per interval: net = Σ CP_hot × ΔT − Σ CP_cold × ΔT     (streams spanning the interval)
        4. cascade from 0; Q_h,min = −min(cascade); add it back; the zero point is the pinch
        5. Q_c,min = last cascade value; max recovery = Σ cold duty − Q_h,min

    CP in MJ/K (per day, for daily totals); results in GJ (per day).

    pinch_shifted_c is the coldest shifted temperature with zero heat flow and
    pinch_shifted_top_c the hottest; they are equal for an ordinary single pinch.

    `hot` and `cold` must each be a list or tuple of Stream; a generator, None, a set or any other
    collection raises ValueError before anything is consumed.
    """
    _check_stream_lists(hot, cold)
    if not hot and not cold:
        raise ValueError("problem_table needs at least one stream")
    if not math.isfinite(dt_min_k) or dt_min_k < 0:
        raise ValueError(f"dt_min_k must be finite and ≥ 0, got {dt_min_k}")
    _check_streams(hot, cold)

    half = dt_min_k / 2
    # (sign, top °C, bottom °C, CP) in shifted temperatures; hot releases heat (+), cold absorbs (−)
    shifted = [(+1, s.t_supply_c - half, s.t_target_c - half, s.cp_mj_per_k) for s in hot] + \
              [(-1, s.t_target_c + half, s.t_supply_c + half, s.cp_mj_per_k) for s in cold]
    temps = sorted({t for _, top, bot, _ in shifted for t in (top, bot)}, reverse=True)

    cascade_gj = [0.0]
    for hi, lo in zip(temps, temps[1:]):
        net_mj = sum(sign * cp * (hi - lo) for sign, top, bot, cp in shifted if top >= hi and bot <= lo)
        cascade_gj.append(cascade_gj[-1] + net_mj / 1000)

    q_hot_min = -min(cascade_gj)
    feasible = [c + q_hot_min for c in cascade_gj]
    cold_duty = sum(s.cp_mj_per_k * (s.t_target_c - s.t_supply_c) for s in cold) / 1000

    # The cascade can sit at zero over a temperature range (a pinch region), and float noise would
    # then pick an arbitrary end. Collect every zero point and report both ends, coldest first.
    tol = 1e-9 * max(1.0, max(abs(c) for c in cascade_gj))
    zero_temps = [t for t, c in zip(temps, feasible) if c <= tol]
    return PinchResult(
        q_hot_min_gj=q_hot_min,
        q_cold_min_gj=feasible[-1] if feasible[-1] > tol else 0.0,
        pinch_shifted_c=min(zero_temps),
        pinch_shifted_top_c=max(zero_temps),
        cold_duty_gj=cold_duty,
        max_recovery_gj=cold_duty - q_hot_min,
    )


def _composite(streams: Sequence[Stream]) -> tuple[tuple[float, float], ...]:
    """One composite curve as (cumulative enthalpy GJ, temperature °C) points, coldest first.

        breakpoints = every stream end temperature, sorted ascending
        H[0] = 0;  H[i+1] = H[i] + (Σ CP of streams spanning the interval) × (T[i+1] − T[i]) / 1000

    CP in MJ/K, H in GJ (per day for daily CP), temperatures actual (unshifted). The last H equals the
    total stream duty. SPEC §6 (composite curves for the UI).
    """
    if not streams:
        return ()
    temps = sorted({t for s in streams for t in (s.t_supply_c, s.t_target_c)})
    points = [(0.0, temps[0])]
    for lo, hi in zip(temps, temps[1:]):
        cp_sum = sum(s.cp_mj_per_k for s in streams if min(s.t_supply_c, s.t_target_c) <= lo
                     and max(s.t_supply_c, s.t_target_c) >= hi)
        points.append((points[-1][0] + cp_sum * (hi - lo) / 1000, hi))
    return tuple(points)


def composite_curves(
    hot: Sequence[Stream], cold: Sequence[Stream]
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    """Hot and cold composite curves, T vs cumulative enthalpy (SPEC §6, last bullet).

        H(T) = Σ over intervals of (Σ CP_streams × ΔT) / 1000        [GJ, from CP in MJ/K and ΔT in K]

    Returns (hot_curve, cold_curve); each is a tuple of (enthalpy_gj, temp_c) points, ascending in both,
    at actual (unshifted) temperatures, with enthalpy relative to the curve's own coldest point. An empty
    side gives an empty curve. The horizontal offset between the curves is not set here (for the UI).
    `hot` and `cold` must each be a list or tuple of Stream (ValueError otherwise, e.g. a generator or None).
    """
    _check_streams(hot, cold)
    return _composite(hot), _composite(cold)


def _segment_temp_c(curve: Sequence[tuple[float, float]], inside_gj: float, at_gj: float) -> float:
    """Temperature at enthalpy at_gj on the straight segment of `curve` that contains inside_gj (one-sided value at a jump)."""
    for (h0, t0), (h1, t1) in zip(curve, curve[1:]):
        if h0 < inside_gj < h1:
            return t0 + (t1 - t0) * (at_gj - h0) / (h1 - h0)
    return curve[0][1] if inside_gj <= curve[0][0] else curve[-1][1]


def placed_composites(hot: Sequence[Stream], cold: Sequence[Stream], dt_min_k: float) -> PlacedComposites:
    """Composite curves on one enthalpy axis, for plotting (SPEC §6; Linnhoff placement).

        offset = Q_c,min (problem table)          hot curve from H = 0, cold curve shifted by +offset
        overlap = [offset, hot duty]              its width is the maximum recovery
        closest approach = min over the overlap of T_hot(H) − T_cold(H)      (never below dt_min_k)

    GJ and °C, actual temperatures. Both curves are piecewise linear, so the minimum is at a breakpoint of either; each
    interval's ends are read from its own segments, which handles the vertical jumps where no stream covers a temperature.
    No overlap and no closest approach when nothing can be recovered. Same input rules as problem_table (ValueError).
    """
    table = problem_table(hot, cold, dt_min_k)
    hot_curve, cold_curve = composite_curves(hot, cold)
    offset = table.q_cold_min_gj
    placed = tuple((h + offset, t) for h, t in cold_curve)
    start = end = closest = None
    if hot_curve and placed and table.max_recovery_gj > _EPS:
        start, end = offset, min(hot_curve[-1][0], placed[-1][0])
        if end - start > _EPS:
            cuts = sorted({start, end} | {h for h, _ in hot_curve + placed if start < h < end})
            for h0, h1 in zip(cuts, cuts[1:]):
                if h1 - h0 <= _EPS:
                    continue
                middle = (h0 + h1) / 2
                for h in (h0, h1):
                    t_hot = _segment_temp_c(hot_curve, middle, h)
                    t_cold = _segment_temp_c(placed, middle, h)
                    if closest is None or t_hot - t_cold < closest[1] - closest[2]:
                        closest = (h, t_hot, t_cold)
    if closest is None:
        start = end = None
    return PlacedComposites(hot=hot_curve, cold=placed, cold_offset_gj=offset, overlap_start_gj=start, overlap_end_gj=end,
                            closest_gj=closest[0] if closest else None, closest_hot_c=closest[1] if closest else None,
                            closest_cold_c=closest[2] if closest else None)


def time_slice_pinch(
    slices: Sequence[tuple[Sequence[Stream], Sequence[Stream]]], dt_min_k: float
) -> TimeSlicePinchResult:
    """Time-slice pinch: heat recovered inside slices, and the tank needed to move heat across slices (SPEC §6, P1).

    `slices` is a sequence of (hot_streams, cold_streams) pairs in time order; CP in MJ/K, results in GJ_th.

        recovery_gj      = Σ_i max_recovery_i                      (problem table per slice, direct exchange only)
        released_i       = Q_c,min,i   (hot heat left over in slice i, available to store)
        needed_i         = Q_h,min,i   (cold demand left unmet in slice i)
        cross_gj         = max_recovery(all streams as one slice) − recovery_gj      (upper bound on heat moved)
        stored heat      = FIFO: slice j draws min(needed_j, stock from slices < j); draws are capped so that
                           Σ draws ≤ cross_gj, trimming the latest slices first
        required_tank_gj = max over slice boundaries b of the stored heat that is drawn later than b
                           (peak cumulative stored heat, counting only heat that is used; heat never drawn is not stored)

    No wrap-around: stored heat is only drawn by later slices. One slice holding everything gives 0.
    A slice with no streams is an idle period (contributes 0); if every slice is idle the result is 0 and 0.
    Raises ValueError for no slices, a slice that is not a (hot, cold) pair, malformed streams or a bad dt_min_k.
    Within a pair, hot and cold must each be a list or tuple of Stream; a generator, None or a set is a ValueError.

    The matching of released heat to later demand is FIFO (oldest stored heat is drawn first), so
    required_tank_gj is a conservative upper bound on the tank needed (D44), not an optimum. It is an estimate:
    the API must tag it `estimated`.

    ASSUMPTION (simplification): the temperature quality of stored heat is not checked; stored heat is treated as
    usable by any later cold demand, bounded by the time-average recovery cap above. required_tank_gj is stored
    heat in GJ_th (not m3).
    """
    if not slices:
        raise ValueError("time_slice_pinch needs at least one slice")
    if not math.isfinite(dt_min_k) or dt_min_k < 0:
        raise ValueError(f"dt_min_k must be finite and ≥ 0, got {dt_min_k}")
    all_hot: list[Stream] = []
    all_cold: list[Stream] = []
    released_gj: list[float] = []
    needed_gj: list[float] = []
    recovery_gj = 0.0
    for pair in slices:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise ValueError("each slice must be a (hot_streams, cold_streams) pair")
        hot, cold = pair
        _check_streams(hot, cold)
        all_hot.extend(hot)
        all_cold.extend(cold)
        if not hot and not cold:
            released_gj.append(0.0)
            needed_gj.append(0.0)
            continue
        r = problem_table(hot, cold, dt_min_k)
        recovery_gj += r.max_recovery_gj
        released_gj.append(max(0.0, r.q_cold_min_gj))
        needed_gj.append(max(0.0, r.q_hot_min_gj))
    if not all_hot and not all_cold:
        return TimeSlicePinchResult(recovery_gj=0.0, required_tank_gj=0.0)    # every slice idle

    cross_gj = max(0.0, problem_table(all_hot, all_cold, dt_min_k).max_recovery_gj - recovery_gj)

    n = len(released_gj)
    parcels: list[list[float]] = []          # [origin slice, remaining GJ], oldest first
    boundary_gj = [0.0] * (n + 1)            # difference array of stored heat that is drawn later
    budget_gj = cross_gj
    for j in range(n):
        want_gj = min(needed_gj[j], budget_gj)
        for parcel in parcels:
            if want_gj <= _EPS:
                break
            take_gj = min(parcel[1], want_gj)
            parcel[1] -= take_gj
            want_gj -= take_gj
            budget_gj -= take_gj
            origin = int(parcel[0])           # this heat sits in the tank over boundaries origin .. j-1
            boundary_gj[origin] += take_gj
            boundary_gj[j] -= take_gj
        if released_gj[j] > 0.0:
            parcels.append([float(j), released_gj[j]])

    peak_gj = running_gj = 0.0
    for delta in boundary_gj[:-1]:
        running_gj += delta
        peak_gj = max(peak_gj, running_gj)
    return TimeSlicePinchResult(recovery_gj=recovery_gj, required_tank_gj=peak_gj if peak_gj > _EPS else 0.0)


def heat_pump_placement(
    result: PinchResult, *, source_inlet_c: float, sink_temp_c: float, effluent_target_c: float, dt_min_k: float
) -> HeatPumpPlacement:
    """Heat-pump placement check (SPEC §6, D24).

        source_outside_pinch_streams = source_inlet_c ≤ effluent_target_c
        sink_above_pinch             = sink_temp_c + dt_min_k / 2 ≥ pinch_shifted_top_c

    The source is effluent cooled below its discharge target (outside the pinch streams); the sink is a cold
    stream, so it is shifted by +dt_min_k/2 like every cold stream. Temperatures in °C, dt_min_k in K.
    Equality passes on both tests. Raises ValueError for non-finite inputs or dt_min_k < 0.

    This function only checks the heat pump's position against the pinch. The caller must enforce the heat
    pump's 90 °C delivery limit (invariant 4: the heat pump only serves water at ≤ 90 °C); it is not checked here.
    """
    if not all(math.isfinite(v) for v in (source_inlet_c, sink_temp_c, effluent_target_c, dt_min_k,
                                          result.pinch_shifted_top_c)):
        raise ValueError("heat_pump_placement inputs must be finite")
    if dt_min_k < 0:
        raise ValueError(f"dt_min_k must be ≥ 0, got {dt_min_k}")
    return HeatPumpPlacement(
        source_outside_pinch_streams=source_inlet_c <= effluent_target_c + _EPS,
        sink_above_pinch=sink_temp_c + dt_min_k / 2 >= result.pinch_shifted_top_c - _EPS,
    )
