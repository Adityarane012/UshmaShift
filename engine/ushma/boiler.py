"""Boiler heat: what a GJ from coal costs (SPEC §2), and the waste-event detector (SPEC §7, §7a).

Detector part (E2): reads boiler-house telemetry (types.TELEMETRY_COLUMNS) and returns the windows in which a waste
symptom shows. It knows nothing about how the telemetry was produced; it uses only the §7a contract and the
thresholds of config/detectors.yaml. Indirect efficiency from a coal analysis (BEE worked example) is not here yet.
"""
from __future__ import annotations

import math
from typing import Callable, Mapping, Sequence

from ushma.config import load_detector_config
from ushma.types import SAMPLE_INTERVAL_MIN, TELEMETRY_COLUMNS, DetectedEvent, DetectorConfig, Valued
from ushma.units import MINUTES_PER_DAY, gcv_mj_per_kg

KIND_EXCESS_AIR = "excess_air"
KIND_CONDENSATE = "condensate_dump"     # SPEC §7a: dump and steam trap (open or closed) look alike; this kind stands for both
KIND_HX = "hx_fouling"
KIND_SLIP = "batch_slip"

AIR_O2_PCT = 21.0   # O2 share of ambient air, % by volume: the "21" of the SPEC §7 excess-air formula


def coal_rs_per_gj_fuel(coal_rs_per_kg: float, gcv_kcal_per_kg: float) -> float:
    """coal_rs_per_gj_fuel = coal_rs_per_kg / gcv_mj_per_kg × 1000   [₹/GJ fuel]  (SPEC §2)."""
    return coal_rs_per_kg / gcv_mj_per_kg(gcv_kcal_per_kg) * 1000


def coal_rs_per_gj_useful(coal_rs_per_kg: float, gcv_kcal_per_kg: float, eff: float) -> float:
    """coal_rs_per_gj_useful = coal_rs_per_gj_fuel / (η_boiler × η_distribution)   [₹/GJ useful]  (SPEC §2).

    eff is the combined boiler × distribution efficiency, as a fraction.
    """
    if not 0 < eff <= 1:
        raise ValueError(f"eff must be in (0, 1], got {eff}")
    return coal_rs_per_gj_fuel(coal_rs_per_kg, gcv_kcal_per_kg) / eff


def coal_t_per_day(fuel_gj_per_day: float, gcv_kcal_per_kg: float) -> float:
    """coal_t_per_day = fuel_gj_per_day / gcv_mj_per_kg   [t/day]  (GJ ÷ MJ/kg = t)."""
    return fuel_gj_per_day / gcv_mj_per_kg(gcv_kcal_per_kg)


# ---------------------------------------------------------------- waste events (SPEC §7, §7a)
def excess_air_pct(o2_pct: float) -> float:
    """excess_air_pct = O2_pct / (21 − O2_pct) × 100   [%]  (SPEC §7, BEE Guide Book 2 Ch. 2).

    o2_pct is O2 in dry flue gas, %. O2 at or above 21 %, below 0, or not a number is rejected, never turned into
    infinity (PLAN 6d).
    """
    if not math.isfinite(o2_pct) or o2_pct < 0 or o2_pct >= AIR_O2_PCT:
        raise ValueError(f"o2_pct must be in [0, {AIR_O2_PCT}), got {o2_pct}")
    return o2_pct / (AIR_O2_PCT - o2_pct) * 100


def read_telemetry(telemetry: Mapping[str, Sequence[float]]) -> tuple[list[float], dict[str, list[float]]]:
    """Validate telemetry against SPEC §7a and return (time_min, columns) as fresh lists; the input is not changed.

    Raises ValueError for a missing or unknown column, columns of different length, a time_min that is NaN, negative or
    not strictly increasing, or an infinite sample. NaN in any other column is a missing sample and is kept (§7a).
    """
    names = [name for name, _ in TELEMETRY_COLUMNS]
    unknown = set(telemetry) - set(names)
    missing = set(names) - set(telemetry)
    if unknown or missing:
        raise ValueError(f"telemetry columns must be exactly {names}; unknown {sorted(unknown)}, missing {sorted(missing)}")
    cols = {name: [float(x) for x in telemetry[name]] for name in names}
    n = len(cols["time_min"])
    for name, values in cols.items():
        if len(values) != n:
            raise ValueError(f"column {name!r} has {len(values)} samples, time_min has {n}")
        if any(math.isinf(x) for x in values):
            raise ValueError(f"column {name!r} holds an infinite sample")
    times = cols["time_min"]
    for i, t in enumerate(times):
        if math.isnan(t):
            raise ValueError("time_min must never be NaN (SPEC §7a)")
        if t < 0:
            raise ValueError(f"time_min must not be negative, got {t}")
        if i and t <= times[i - 1]:
            raise ValueError(f"time_min must strictly increase; sample {i} is {t} after {times[i - 1]}")
    return times, cols


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else 0.5 * (ordered[mid - 1] + ordered[mid])


def _windows(times: Sequence[float], flagged: Sequence[int], min_duration_min: float, debounce_gap_min: float
             ) -> list[list[int]]:
    """Group flagged sample indices into events (lists of member indices).

    Two flagged samples belong to one event when the time between them, not counting the flagged samples
    themselves, is at most debounce_gap_min; a missing sample is never filled in, it only counts as time.
    A group shorter than min_duration_min (last − first + SAMPLE_INTERVAL_MIN) is dropped.
    """
    groups: list[list[int]] = []
    for i in flagged:
        if groups and times[i] - (times[groups[-1][-1]] + SAMPLE_INTERVAL_MIN) <= debounce_gap_min:
            groups[-1].append(i)
        else:
            groups.append([i])
    return [g for g in groups if times[g[-1]] + SAMPLE_INTERVAL_MIN - times[g[0]] >= min_duration_min]


def _symptom_events(times: Sequence[float], values: Sequence[float], kind: str, channel: str, unit: str,
                    baseline_of: Callable[[Sequence[float]], float], is_symptom: Callable[[float, float], bool],
                    min_duration_min: float, debounce_gap_min: float, describe: Callable[[float, float, float], str]
                    ) -> list[DetectedEvent]:
    """Events of one channel: samples where is_symptom(value, baseline) holds, grouped by _windows. NaN is never a symptom."""
    valid = [v for v in values if not math.isnan(v)]
    if not valid:
        return []
    baseline = baseline_of(valid)
    flagged = [i for i, v in enumerate(values) if not math.isnan(v) and is_symptom(v, baseline)]
    events = []
    for members in _windows(times, flagged, min_duration_min, debounce_gap_min):
        start, end = times[members[0]], times[members[-1]] + SAMPLE_INTERVAL_MIN
        observed = _median([values[i] for i in members])
        events.append(DetectedEvent(
            kind=kind, start_min=start, end_min=end, channel=channel,
            baseline=Valued(baseline, unit, "simulated"), observed=Valued(observed, unit, "simulated"),
            evidence=describe(observed, baseline, end - start)))
    return events


# Numerical tolerances only (not physical thresholds): a vector shorter than this share of the day's heat has no direction,
# and an attainment this close to 1 is 1 (float safety).
_NO_DIRECTION_REL = 1e-9
_ATTAINMENT_TOLERANCE_FRAC = 1e-9


def _batch_slip_events(times: Sequence[float], load: Sequence[float], ramp: Sequence[float],
                       hx_events: Sequence[DetectedEvent], cfg: DetectorConfig) -> list[DetectedEvent]:
    """Days whose boiler-load profile sits later than the usual daily profile (SPEC §7a: the same plan repeats every day).

    reference[m] = median over complete days of boiler_load_kw_th at minute-of-day m   [kW_th]
    displaced    = Σ_m |load_d[m] − reference[m]| / Σ_m reference[m]                     [-]
    direction(x) = atan2(Σ_m x[m]·sin(2π m/1440), Σ_m x[m]·cos(2π m/1440))               [rad], the circular centroid
    lag_min      = wrap(direction(load_d) − direction(reference)) × 1440 / 2π             [min, wrapped to (−720, 720]]
    The clock is a circle, so heat that a slip pushes past midnight lands early on the next day and still counts as
    later, not earlier (a linear centroid would move the wrong way). A day whose heat has no direction (all of it spread
    evenly, e.g. the day it moved away from entirely) is not judged; the day it lands on is. A day is a slip day when
    displaced and lag_min reach their thresholds (config), no heat-exchanger event touches it, and its
    ramp_attainment_frac is 1 all day: SPEC §7a makes batch_slip the fault where no other channel changes, so a day with
    any attainment shortfall, even one under the hx threshold, is not called a slip. Only days with every minute present
    and not NaN are judged; nothing is filled in. Consecutive slip days are one event.
    """
    days: dict[int, list[float | None]] = {}
    for t, x in zip(times, load):
        day, minute = divmod(int(t), MINUTES_PER_DAY)
        slots = days.setdefault(day, [None] * MINUTES_PER_DAY)
        slots[minute] = None if math.isnan(x) else x
    slowed_days = {int(t) // MINUTES_PER_DAY for t, a in zip(times, ramp) if a < 1.0 - _ATTAINMENT_TOLERANCE_FRAC}
    complete = {d: slots for d, slots in days.items() if all(v is not None for v in slots)}
    if len(complete) < cfg.batch_slip_min_reference_days:
        return []
    reference = [_median([complete[d][m] for d in complete]) for m in range(MINUTES_PER_DAY)]
    ref_total = sum(reference)
    if ref_total <= 0:
        return []
    cos_m = [math.cos(2 * math.pi * m / MINUTES_PER_DAY) for m in range(MINUTES_PER_DAY)]
    sin_m = [math.sin(2 * math.pi * m / MINUTES_PER_DAY) for m in range(MINUTES_PER_DAY)]

    def direction(x: Sequence[float], total: float) -> float | None:
        c = sum(v * k for v, k in zip(x, cos_m))
        s_ = sum(v * k for v, k in zip(x, sin_m))
        return None if math.hypot(c, s_) <= _NO_DIRECTION_REL * total else math.atan2(s_, c)

    ref_direction = direction(reference, ref_total)
    if ref_direction is None:
        return []
    guard_min = cfg.batch_slip_hx_guard_days * MINUTES_PER_DAY
    lags: dict[int, float] = {}
    for d, slots in sorted(complete.items()):
        day_start, day_end = d * MINUTES_PER_DAY, (d + 1) * MINUTES_PER_DAY
        if d in slowed_days or any(e.start_min < day_end and e.end_min > day_start - guard_min for e in hx_events):
            continue
        total = sum(slots)
        if total <= 0:
            continue
        day_direction = direction(slots, total)
        if day_direction is None:
            continue
        turn = (day_direction - ref_direction + math.pi) % (2 * math.pi) - math.pi     # [-pi, pi)
        lag_min = (math.pi if turn == -math.pi else turn) * MINUTES_PER_DAY / (2 * math.pi)
        displaced = sum(abs(x - r) for x, r in zip(slots, reference)) / ref_total
        if displaced >= cfg.batch_slip_min_displaced_energy_frac and lag_min >= cfg.batch_slip_min_centroid_lag_min:
            lags[d] = lag_min
    events: list[DetectedEvent] = []
    run: list[int] = []
    for d in [*sorted(lags), None]:
        if run and (d is None or d != run[-1] + 1):
            mean_lag = sum(lags[x] for x in run) / len(run)
            events.append(DetectedEvent(
                kind=KIND_SLIP, start_min=float(run[0] * MINUTES_PER_DAY), end_min=float((run[-1] + 1) * MINUTES_PER_DAY),
                channel="boiler_load_kw_th", baseline=None, observed=Valued(mean_lag, "min", "simulated"),
                evidence=f"daily load profile {mean_lag:.0f} min later than usual on {len(run)} day(s)"))
            run = []
        if d is not None:
            run.append(d)
    return events


def detect_waste_events(telemetry: Mapping[str, Sequence[float]], detector_config: DetectorConfig | None = None
                        ) -> tuple[DetectedEvent, ...]:
    """Waste events in boiler-house telemetry, sorted by start (SPEC §7a symptoms, PLAN 6d).

    A sample is a symptom when, against the channel's typical value (its median over the run; the channel is constant
    without a fault, §7a):
      excess_air       o2_pct − typical ≥ o2_rise_pct                              [percentage points of O2]
      condensate_dump  typical − condensate_return_pct ≥ return_drop_pct           [percentage points; covers steam traps]
      hx_fouling       ramp_attainment_frac < 1 − ramp_attainment_shortfall_frac    [-]
      batch_slip       day-level profile test, see _batch_slip_events
    Symptom samples are grouped into events; gaps up to the de-bounce time stay one event and events shorter than the
    minimum duration are dropped (all thresholds in config/detectors.yaml). A NaN sample is never a symptom and is not
    filled in. The window is [first symptom time, last symptom time + SAMPLE_INTERVAL_MIN) in time_min. Telemetry is
    `simulated`; so are the events. Costs in ₹ and kg coal are not computed (no formula in SPEC §7).

    Raises ValueError for invalid telemetry (see read_telemetry). Empty telemetry gives no events. Limit: the typical
    value is a median, so a symptom lasting over half the run is taken as normal.
    """
    cfg = detector_config if detector_config is not None else load_detector_config()
    times, cols = read_telemetry(telemetry)
    if not times:
        return ()
    events: list[DetectedEvent] = []
    events += _symptom_events(
        times, cols["o2_pct"], KIND_EXCESS_AIR, "o2_pct", "%", _median,
        lambda v, base: v - base >= cfg.excess_air_o2_rise_pct,
        cfg.excess_air_min_duration_min, cfg.excess_air_debounce_gap_min,
        lambda obs, base, dur: f"O2 {obs:.1f} % vs {base:.1f} % usual for {dur:.0f} min")
    events += _symptom_events(
        times, cols["condensate_return_pct"], KIND_CONDENSATE, "condensate_return_pct", "%", _median,
        lambda v, base: base - v >= cfg.condensate_return_drop_pct,
        cfg.condensate_min_duration_min, cfg.condensate_debounce_gap_min,
        lambda obs, base, dur: f"condensate return {obs:.0f} % vs {base:.0f} % usual for {dur:.0f} min")
    hx = _symptom_events(
        times, cols["ramp_attainment_frac"], KIND_HX, "ramp_attainment_frac", "-", lambda valid: 1.0,
        lambda v, base: v < base - cfg.hx_ramp_attainment_shortfall_frac,
        cfg.hx_min_duration_min, cfg.hx_debounce_gap_min,
        lambda obs, base, dur: f"heating ramp at {obs * 100:.0f} % of compiled for {dur:.0f} min")
    events += hx
    events += _batch_slip_events(times, cols["boiler_load_kw_th"], cols["ramp_attainment_frac"], hx, cfg)
    return tuple(sorted(events, key=lambda e: (e.start_min, e.end_min, e.kind)))
