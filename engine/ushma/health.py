"""Boiler health (E6): fouling trend in stack temperature -> predicted cleaning day (SPEC §7 "Fouling (E6)", §7a).

SPEC §7:  ~1 % efficiency per ~22 °C stack-temperature rise  [BEE guidance]
          extra_coal_kg_per_day = fuel_gj_per_day × Δη/η × 1000 / gcv_mj_per_kg
          cleaning pays when cumulative extra_coal_rs ≥ cleaning_cost_rs → predicted date from linear trend of residual

Readings of SPEC §7 that it does not spell out (report to the maintainer; none is a number, all are config or structure):
  * residual   = stack temperature above the level it had right after the last cleaning. SPEC §7a says stack temperature
                 does not depend on load or O2 in this version, so no load or O2 term is fitted.
  * linear     = flat until an onset day, then a straight line (least squares over candidate onset days). The rise is
                 measured from the onset, so a fouling that starts mid-run is not flattened by the quiet days before it.
  * cleaning   = a step down in stack temperature between consecutive samples (SPEC §7a: "both return to normal in one
                 step"); the trend and the running cost restart there.
Only plain Python is used. Thresholds are in config/detectors.yaml.
"""
from __future__ import annotations

import math
from typing import Mapping, Sequence

from ushma.boiler import read_telemetry
from ushma.config import load_detector_config
from ushma.types import SAMPLE_INTERVAL_MIN, CleaningForecast, DetectorConfig
from ushma.units import MINUTES_PER_DAY


def extra_coal_rs_per_day_per_c(*, fuel_gj_per_day: float, boiler_eff_frac: float, gcv_mj_per_kg: float,
                                coal_rs_per_kg: float, stack_rise_c_per_efficiency_pp: float) -> float:
    """Extra coal cost of one °C of stack-temperature rise, per day   [₹ per day per °C]  (SPEC §7).

    Δη per °C = 1 / stack_rise_c_per_efficiency_pp / 100                       [fraction per °C]
    extra_coal_kg_per_day per °C = fuel_gj_per_day × (Δη/η) × 1000 / gcv_mj_per_kg
    extra_coal_rs_per_day per °C = extra_coal_kg_per_day × coal_rs_per_kg

    Raises ValueError for a value that is not a finite number, a negative fuel, a boiler efficiency outside (0, 1], or a
    zero or negative coal price, GCV or °C-per-point (never ZeroDivisionError or a silently negative cost).
    """
    _check_parameters(fuel_gj_per_day=fuel_gj_per_day, boiler_eff_frac=boiler_eff_frac, gcv_mj_per_kg=gcv_mj_per_kg,
                      coal_rs_per_kg=coal_rs_per_kg, cleaning_cost_rs=0.0,
                      stack_rise_c_per_efficiency_pp=stack_rise_c_per_efficiency_pp)
    if coal_rs_per_kg <= 0:
        raise ValueError(f"coal_rs_per_kg must be positive to price extra coal, got {coal_rs_per_kg}")
    d_eta_per_c = 1.0 / stack_rise_c_per_efficiency_pp / 100.0
    return fuel_gj_per_day * (d_eta_per_c / boiler_eff_frac) * 1000.0 / gcv_mj_per_kg * coal_rs_per_kg


def _check_parameters(*, fuel_gj_per_day: float, boiler_eff_frac: float, gcv_mj_per_kg: float, coal_rs_per_kg: float,
                      cleaning_cost_rs: float, stack_rise_c_per_efficiency_pp: float) -> None:
    for name, value in (("fuel_gj_per_day", fuel_gj_per_day), ("boiler_eff_frac", boiler_eff_frac),
                        ("gcv_mj_per_kg", gcv_mj_per_kg), ("coal_rs_per_kg", coal_rs_per_kg),
                        ("cleaning_cost_rs", cleaning_cost_rs),
                        ("stack_rise_c_per_efficiency_pp", stack_rise_c_per_efficiency_pp)):
        if not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number, got {value}")
    if fuel_gj_per_day < 0 or coal_rs_per_kg < 0 or cleaning_cost_rs < 0:
        raise ValueError("fuel_gj_per_day, coal_rs_per_kg and cleaning_cost_rs must not be negative")
    if not 0 < boiler_eff_frac <= 1:
        raise ValueError(f"boiler_eff_frac must be in (0, 1], got {boiler_eff_frac}")
    if gcv_mj_per_kg <= 0 or stack_rise_c_per_efficiency_pp <= 0:
        raise ValueError("gcv_mj_per_kg and stack_rise_c_per_efficiency_pp must be positive")


def _bins(times: Sequence[float], stack: Sequence[float], first: int, bin_min: float) -> list[tuple[float, float]]:
    """Mean time (days) and mean stack temperature (°C) of the valid samples from index `first`, per bin_min bin."""
    sums: dict[int, list[float]] = {}
    for i in range(first, len(times)):
        if math.isnan(stack[i]):
            continue
        acc = sums.setdefault(int(times[i] // bin_min), [0.0, 0.0, 0.0])
        acc[0] += times[i]
        acc[1] += stack[i]
        acc[2] += 1.0
    return [(a[0] / a[2] / MINUTES_PER_DAY, a[1] / a[2]) for _, a in sorted(sums.items())]


def _hinge_fit(points: Sequence[tuple[float, float]], onset_days: Sequence[float]) -> tuple[float, float] | None:
    """Best flat-then-linear fit  y = a + b × max(0, x − onset)   [°C, x in days].

    For each candidate onset the line is least squares in h = max(0, x − onset); the onset with the smallest squared
    error wins, the earliest on a tie. Returns (onset_day, b_c_per_day), or None when no onset leaves a spread in h.
    """
    n = len(points)
    best: tuple[float, float, float] | None = None
    for onset in onset_days:
        h = [max(0.0, x - onset) for x, _ in points]
        mean_h = sum(h) / n
        mean_y = sum(y for _, y in points) / n
        sxx = sum((v - mean_h) ** 2 for v in h)
        if sxx <= 1e-12:
            continue
        sxy = sum((v - mean_h) * (y - mean_y) for v, (_, y) in zip(h, points))
        syy = sum((y - mean_y) ** 2 for _, y in points)
        sse = syy - sxy * sxy / sxx
        if best is None or sse < best[0] - 1e-9 * (1.0 + syy):
            best = (sse, onset, sxy / sxx)
    return None if best is None else (best[1], best[2])


def predict_cleaning(telemetry: Mapping[str, Sequence[float]], *, fuel_gj_per_day: float, boiler_eff_frac: float,
                     gcv_mj_per_kg: float, coal_rs_per_kg: float, cleaning_cost_rs: float,
                     stack_rise_c_per_efficiency_pp: float, detector_config: DetectorConfig | None = None
                     ) -> CleaningForecast:
    """Day on which cleaning the boiler pays for itself (SPEC §7 "Fouling (E6)").

    rise(t)   = b × (t − t_onset)  for t ≥ t_onset, stack-temperature rise over the post-cleaning level   [°C, t in days]
    k         = fuel_gj_per_day × (1/pp/100)/η_boiler × 1000 / gcv_mj_per_kg × coal_rs_per_kg            [₹ per day per °C]
    extra_coal_rs per day (t) = k × rise(t);  cumulative = k × b × (t − t_onset)² / 2
    cleaning pays at  t* = t_onset + sqrt(2 × cleaning_cost_rs / (k × b))                                 [day]
    pp = stack_rise_c_per_efficiency_pp (SPEC §7: ~22 °C per efficiency point). Days count from time_min == 0.

    state: insufficient_data when the valid stack readings span less than min_history_days, or less than min_segment_days
    since the last cleaning, or there are none; no_date when the fitted rise is flat or falling (or coal costs nothing);
    overdue when t* is not after the end of the data; otherwise predicted. NaN stack samples are skipped, never filled.
    Raises ValueError for invalid telemetry or parameters.
    """
    _check_parameters(fuel_gj_per_day=fuel_gj_per_day, boiler_eff_frac=boiler_eff_frac, gcv_mj_per_kg=gcv_mj_per_kg,
                      coal_rs_per_kg=coal_rs_per_kg, cleaning_cost_rs=cleaning_cost_rs,
                      stack_rise_c_per_efficiency_pp=stack_rise_c_per_efficiency_pp)
    cfg = detector_config if detector_config is not None else load_detector_config()
    times, cols = read_telemetry(telemetry)
    stack = cols["stack_temp_c"]
    valid = [i for i, v in enumerate(stack) if not math.isnan(v)]

    def forecast(state: str, history_days: float, **fields: float | None) -> CleaningForecast:
        values = dict(cleaning_day=None, last_cleaning_day=None, trend_onset_day=None, stack_rise_c_per_day=None,
                      stack_rise_now_c=None, extra_coal_rs_per_day_now=None, cumulative_extra_coal_rs=None)
        values.update(fields)
        return CleaningForecast(state=state, history_days=history_days, **values)  # type: ignore[arg-type]

    if not valid:
        return forecast("insufficient_data", 0.0)
    now_day = (times[valid[-1]] + SAMPLE_INTERVAL_MIN) / MINUTES_PER_DAY
    history_days = (times[valid[-1]] + SAMPLE_INTERVAL_MIN - times[valid[0]]) / MINUTES_PER_DAY
    if history_days < cfg.fouling_min_history_days:
        return forecast("insufficient_data", history_days)

    # the last cleaning: a step down between consecutive valid samples
    first = valid[0]
    last_cleaning_day: float | None = None
    for prev, cur in zip(valid, valid[1:]):
        if stack[prev] - stack[cur] >= cfg.fouling_cleaning_drop_c:
            first = cur
            last_cleaning_day = times[cur] / MINUTES_PER_DAY
    segment_start_day = times[first] / MINUTES_PER_DAY
    if now_day - segment_start_day < cfg.fouling_min_segment_days:
        return forecast("insufficient_data", history_days, last_cleaning_day=last_cleaning_day)

    points = _bins(times, stack, first, cfg.fouling_bin_min)
    step_days = cfg.fouling_onset_step_min / MINUTES_PER_DAY
    n_onsets = int((now_day - cfg.fouling_min_ramp_days - segment_start_day) / step_days + 1e-9) + 1
    fit = _hinge_fit(points, [segment_start_day + k * step_days for k in range(max(n_onsets, 0))])
    if fit is None:
        return forecast("insufficient_data", history_days, last_cleaning_day=last_cleaning_day)
    onset_day, slope_c_per_day = fit

    k_rs_per_day_per_c = 0.0 if coal_rs_per_kg == 0 else extra_coal_rs_per_day_per_c(    # free coal: no cost, no date
        fuel_gj_per_day=fuel_gj_per_day, boiler_eff_frac=boiler_eff_frac, gcv_mj_per_kg=gcv_mj_per_kg,
        coal_rs_per_kg=coal_rs_per_kg, stack_rise_c_per_efficiency_pp=stack_rise_c_per_efficiency_pp)
    trend = dict(last_cleaning_day=last_cleaning_day, trend_onset_day=onset_day, stack_rise_c_per_day=slope_c_per_day)
    if slope_c_per_day < cfg.fouling_min_trend_c_per_day or k_rs_per_day_per_c <= 0:
        return forecast("no_date", history_days, **trend)

    rise_now_c = slope_c_per_day * max(0.0, now_day - onset_day)
    trend.update(stack_rise_now_c=rise_now_c, extra_coal_rs_per_day_now=k_rs_per_day_per_c * rise_now_c,
                 cumulative_extra_coal_rs=k_rs_per_day_per_c * slope_c_per_day * max(0.0, now_day - onset_day) ** 2 / 2.0)
    pays_day = onset_day + math.sqrt(2.0 * cleaning_cost_rs / (k_rs_per_day_per_c * slope_c_per_day))
    return forecast("predicted" if pays_day > now_day else "overdue", history_days, cleaning_day=pays_day, **trend)
