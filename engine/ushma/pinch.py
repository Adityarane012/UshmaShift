"""E3 Auto-Pinch: problem table algorithm, Linnhoff (SPEC §6).

Our own implementation — no pinch framework is imported (D15).
REVIEW LINE BY LINE before the demo; the jury will ask about this file.
Time-slice cascade and tank sizing are P1 and not here yet; composite curves are below.
"""
from __future__ import annotations

import math
from typing import Sequence

from ushma.types import PinchResult, Stream


def _check_streams(hot: Sequence[Stream], cold: Sequence[Stream]) -> None:
    """Reject streams that would give a silent wrong number (engine rule: never NaN, never a flipped sign).

    Every field must be finite, cp_mj_per_k ≥ 0, a hot stream must cool and a cold stream must heat.
    CP = 0 is allowed (zero duty, no effect). Raises ValueError. Units: °C, MJ/K. SPEC §6.
    """
    for kind, streams in (("hot", hot), ("cold", cold)):
        for s in streams:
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
    """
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
    """
    _check_streams(hot, cold)
    return _composite(hot), _composite(cold)
