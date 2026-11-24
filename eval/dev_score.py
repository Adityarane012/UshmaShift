"""Development-seed scoring of the detectors (D40). Run: python eval/dev_score.py [n_days]

This is the ONE place that reads the simulator's ground-truth log. It calls the public simulate() with
faults=None and the dev_seed of config/eval.yaml, runs the detectors on the telemetry only, and compares them with
the log by window overlap. Every line says "dev seed, not the evaluation": these numbers tune nothing by themselves
and say nothing about blind performance. Prints counts and rates only, never a fault's parameters.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))

from ushma import boiler, config, health, simulate        # noqa: E402
from ushma.units import MINUTES_PER_DAY, gcv_mj_per_kg    # noqa: E402

TAG = "dev seed, not the evaluation"
HX_TAIL_MIN = MINUTES_PER_DAY            # batches that start in the window ramp later, so the symptom may trail the window
CLEANING_COST_RS = 20_000.0              # assumption, TODO verify: PLAN lists the cleaning cost as an open input (6e)

FAMILY = {"excess_air": "excess_air", "condensate_dump": "condensate", "steam_trap": "condensate",
          "hx_fouling": "hx_fouling", "batch_slip": "batch_slip", "boiler_fouling": "boiler_fouling"}


def say(text: str) -> None:
    print(f"[{TAG}] {text}")


def truth_interval(fault) -> tuple[float, float] | None:
    """Window of the log entry in which its symptom can show; None when the window holds no day start (slip)."""
    kind = FAMILY[simulate.fault_kind(fault)]
    if kind == "hx_fouling":
        return fault.start_min, fault.end_min + HX_TAIL_MIN
    if kind == "batch_slip":
        days = [d for d in range(math.ceil(fault.start_min / MINUTES_PER_DAY), math.ceil(fault.end_min / MINUTES_PER_DAY))]
        return (days[0] * MINUTES_PER_DAY, (days[-1] + 1) * MINUTES_PER_DAY) if days else None
    return fault.start_min, fault.end_min


def overlaps(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def score_family(det: list[tuple[float, float]], log: list[tuple[float, float]]) -> tuple[int, int]:
    """(true-positive detected events, logged faults hit) for one family, by window overlap. One definition for dev and final."""
    tp = sum(1 for e in det if any(overlaps(e, t) for t in log))
    hit = sum(1 for t in log if any(overlaps(e, t) for e in det))
    return tp, hit


# D42: the detectors emit ONE kind for steam trap and condensate dump, so the PRIMARY condensate score is at family level
# (either injected kind is one truth entry of the family "condensate"; any detected condensate event overlapping it counts).
# The per-kind recalls below are SECONDARY: "detected as the condensate family", never "told apart".
SECONDARY_CONDENSATE_KINDS = ("steam_trap", "condensate_dump")


def score_condensate_by_kind(det: list[tuple[float, float]],
                             log: list[tuple[str, tuple[float, float]]]) -> dict[str, tuple[int, int]]:
    """SECONDARY per-kind recall of the condensate family: {raw kind: (faults in log, faults hit by any condensate event)}.
    `log` holds (raw fault kind, window) of the condensate-family entries; `det` the windows of ALL condensate events."""
    out = {}
    for kind in SECONDARY_CONDENSATE_KINDS:
        windows = [w for k, w in log if k == kind]
        out[kind] = (len(windows), score_family(det, windows)[1])
    return out


def fuel_gj_per_day(telemetry, gcv_mj: float) -> float:
    rate = [v for v in telemetry["fuel_rate_kg_per_h"] if not math.isnan(v)]
    return sum(rate) / len(rate) * 24 * gcv_mj / 1000


def main(n_days: int) -> None:
    plant = config.load_plant("plant_reference")
    plan = config.load_batch_plan("batch_plan_reference")
    seed = config.load_dev_seed()
    run = simulate.simulate(plant, plan, None, seed, n_days=n_days)
    say(f"run of {n_days} days, plan {plan.id}")

    events = boiler.detect_waste_events(run.telemetry)
    truth = [(FAMILY[simulate.fault_kind(f)], truth_interval(f), f) for f in run.truth]
    say(f"faults in the log: " + ", ".join(f"{k}={sum(1 for t in truth if t[0] == k)}"
                                          for k in sorted({t[0] for t in truth})))

    false_alarms = 0
    for kind in ("excess_air", "condensate", "hx_fouling", "batch_slip"):
        det = [e for e in events if FAMILY[e.kind] == kind]
        log = [t for t in truth if t[0] == kind and t[1] is not None]
        det_w = [(e.start_min, e.end_min) for e in det]
        tp_events, hit_faults = score_family(det_w, [t[1] for t in log])
        false_alarms += len(det) - tp_events
        precision = tp_events / len(det) if det else float("nan")
        recall = hit_faults / len(log) if log else float("nan")
        label = f"{kind} (family: steam trap + dump, PRIMARY)" if kind == "condensate" else kind
        say(f"{label:<11} detected={len(det):>3} faults={len(log):>3} precision={precision:.2f} recall={recall:.2f}")
        if kind == "condensate":
            by_kind = score_condensate_by_kind(det_w, [(simulate.fault_kind(t[2]), t[1]) for t in log])
            for k, (n_log, n_hit) in by_kind.items():
                rec = n_hit / n_log if n_log else float("nan")
                say(f"  SECONDARY {k} recall, detected as the condensate family (not told apart): "
                    f"faults={n_log:>3} hit={n_hit:>3} recall={rec:.2f}")
    say(f"false alarms per day (events matching no log entry) = {false_alarms / n_days:.3f}")

    gcv_mj = gcv_mj_per_kg(plant.coal_gcv_kcal_per_kg)
    gj_day = fuel_gj_per_day(run.telemetry, gcv_mj)
    fouling = [t for t in truth if t[0] == "boiler_fouling"]
    leads, never = [], 0
    for _, interval, fault in fouling:
        cleaning_day = fault.end_min / MINUTES_PER_DAY
        first_flag = None
        for day in range(1, n_days + 1):
            prefix = {k: v[: day * MINUTES_PER_DAY] for k, v in run.telemetry.items()}
            f = health.predict_cleaning(
                prefix, fuel_gj_per_day=gj_day, boiler_eff_frac=plant.boiler_eff_base, gcv_mj_per_kg=gcv_mj,
                coal_rs_per_kg=plant.coal_rs_per_kg, cleaning_cost_rs=CLEANING_COST_RS,
                stack_rise_c_per_efficiency_pp=config.load_detector_config().stack_rise_c_per_efficiency_pp)
            if day <= cleaning_day and f.state in ("predicted", "overdue"):
                first_flag = day
                break
        if first_flag is None:
            never += 1
        else:
            leads.append(cleaning_day - first_flag)
    say(f"boiler_fouling faults={len(fouling)} flagged before their cleaning={len(leads)} never flagged={never}")
    if leads:
        say(f"fouling lead time, days from first predicted/overdue flag to the real cleaning: "
            f"min={min(leads):.1f} median={sorted(leads)[len(leads) // 2]:.1f} max={max(leads):.1f}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 30)
