"""The Health screen's payload (UI_SPEC §4.5): the frozen detectors on a simulated month, tagged.

The month is the simulator's DEVELOPMENT run (config/eval.yaml dev_seed), never the evaluation seed (D40). Detectors
(boiler.py, health.py) are only called, never changed. Nothing is invented where SPEC gives no formula: no rupees or coal
per event, no indirect efficiency, no uncertainty band. Each day's fouling forecast sees the telemetry up to that day only.
"""
from __future__ import annotations

import math
from typing import Any

from ushma import boiler, health, simulate
from ushma.payloads import num
from ushma.types import BatchPlan, DetectorConfig, Plant, Valued
from ushma.units import MINUTES_PER_DAY, gcv_mj_per_kg

DAYS = 30
_SOURCE = "batch_plan_reference"           # the telemetry is simulated from this plan; its tag is `simulated`
_LABELS = {"excess_air": "Too much air in the furnace", "condensate_dump": "Condensate not returning",
           "hx_fouling": "Heat exchanger fouling", "batch_slip": "Batches starting late"}
_EFFICIENCY_REASON = ("Indirect boiler efficiency is not built: it waits on the worked example in the BEE guide book, "
                      "so no efficiency figure is shown.")


def _v(value: float, unit: str) -> dict[str, Any]:
    return {"value": num(value), "unit": unit, "provenance": "simulated", "source": _SOURCE}


def _maybe(value: float | None, unit: str) -> dict[str, Any] | None:
    return None if value is None else _v(value, unit)


def _tagged(v: Valued | None) -> dict[str, Any] | None:
    # a dimensionless ratio (ramp attainment) is published as a fraction, so it reads as a percentage like the others
    return None if v is None else _v(v.value, "fraction" if v.unit == "-" else v.unit)


def _daily_mean(series, day: int) -> float | None:
    chunk = [x for x in series[(day - 1) * MINUTES_PER_DAY: day * MINUTES_PER_DAY] if not math.isnan(x)]
    return sum(chunk) / len(chunk) if chunk else None


def health_payload(plant: Plant, plan: BatchPlan, seed: int, detector_config: DetectorConfig,
                   settings: dict[str, Valued]) -> dict[str, Any]:
    """Events, daily stack temperature and one fouling forecast per day of a DAYS-day simulated run.

    fuel_gj_per_day = mean(fuel kg/h over valid samples) × 24 × GCV (MJ/kg) / 1000, as eval/dev_score.py passes it.
    The fitted line of a forecast runs from its trend onset (at that day's mean stack temperature) to the day it was made,
    rising by the detector's own stack_rise_c_per_day.
    """
    run = simulate.simulate(plant, plan, None, seed, n_days=DAYS)
    telemetry = run.telemetry
    gcv = gcv_mj_per_kg(plant.coal_gcv_kcal_per_kg)
    rate = [x for x in telemetry["fuel_rate_kg_per_h"] if not math.isnan(x)]
    fuel_gj_per_day = sum(rate) / len(rate) * 24 * gcv / 1000
    daily = {day: _daily_mean(telemetry["stack_temp_c"], day) for day in range(1, DAYS + 1)}

    events = [{"kind": e.kind, "label": _LABELS[e.kind], "start_min": e.start_min, "end_min": e.end_min,
               "duration": _v(e.end_min - e.start_min, "min"), "baseline": _tagged(e.baseline),
               "observed": _tagged(e.observed)}
              for e in sorted(boiler.detect_waste_events(telemetry, detector_config=detector_config), key=lambda e: e.start_min)]

    forecasts = []
    for day in range(1, DAYS + 1):
        prefix = {k: s[: day * MINUTES_PER_DAY] for k, s in telemetry.items()}
        f = health.predict_cleaning(
            prefix, fuel_gj_per_day=fuel_gj_per_day, boiler_eff_frac=plant.boiler_eff_base, gcv_mj_per_kg=gcv,
            coal_rs_per_kg=plant.coal_rs_per_kg, cleaning_cost_rs=settings["cleaning_cost_rs"].value,
            stack_rise_c_per_efficiency_pp=detector_config.stack_rise_c_per_efficiency_pp, detector_config=detector_config)
        line = []
        onset, slope = f.trend_onset_day, f.stack_rise_c_per_day
        if onset is not None and slope is not None and slope > 0:
            base = daily[min(DAYS, int(onset) + 1)]
            if base is not None:
                line = [{"day": _v(d, "days"), "stack_temp": _v(base + slope * (d - onset), "°C")}
                        for d in (onset, float(day))]
        forecasts.append({
            "seq": day, "state": f.state, "history_days": _v(f.history_days, "days"),
            "cleaning_day": _maybe(f.cleaning_day, "days"), "last_cleaning_day": _maybe(f.last_cleaning_day, "days"),
            "rise_per_day": _maybe(f.stack_rise_c_per_day, "°C/day"), "rise_now": _maybe(f.stack_rise_now_c, "°C"),
            "extra_rs_per_day": _maybe(f.extra_coal_rs_per_day_now, "₹/day"),
            "cumulative_extra_rs": _maybe(f.cumulative_extra_coal_rs, "₹"), "line": line})

    cost = settings["cleaning_cost_rs"]
    return {
        "schema_version": 1,
        "days": _v(DAYS, "days"),
        "efficiency_available": False,
        "efficiency_reason": _EFFICIENCY_REASON,
        "min_history_days": {"value": num(detector_config.fouling_min_history_days), "unit": "days",
                             "provenance": "assumption", "source": "detectors.fouling.min_history_days"},
        "cleaning_cost": {"value": num(cost.value), "unit": "₹", "provenance": cost.provenance,
                          "source": "health.cleaning_cost_rs"},
        "events": events,
        "stack_daily": [{"seq": d, "stack_temp": _v(t, "°C")} for d, t in daily.items() if t is not None],
        "forecasts": forecasts,
    }
