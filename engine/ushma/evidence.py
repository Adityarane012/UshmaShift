"""The Evidence screen's payload (UI_SPEC §4.6): the committed final evaluation report, tagged.

Nothing is simulated or recomputed here beyond adding up per-run day counts; every figure is the report's own, tagged
`simulated` with the report as its source. The one exception is the tariff's demand charge, read from config and shown next
to the caveat about how the evaluation's rupees bill demand (D47). Rupees, coal fuel and electricity stay separate fields
(invariant 2). Caveat sentences carry no numbers, so no untagged figure can reach the screen through prose.
"""
from __future__ import annotations

from typing import Any, Mapping

from ushma.payloads import num
from ushma.types import Tariff

SOURCE = "eval/reports/final_evaluation_d47.json"
_PROVENANCE = "simulated"

_COMPARISONS = (("no_heat_pump", "vs_no_hp", "Against no heat pump"),
                ("run_on_demand", "vs_run_on_demand", "Against run on demand"))
# report metric -> (row label, the app's unit)
_METRICS = (("cost_saved_rs", "Rupees saved", "₹/day"),
            ("demand_charge_saved_rs", "of which demand charge", "₹/day"),
            ("cost_saved_month_billed_rs", "Rupees saved if billed on the month's highest day", "₹/day"),
            ("fuel_saved_gj", "Coal fuel saved", "GJ/day"),
            ("hp_elec_added_kwh", "Heat-pump electricity added", "kWh/day"),
            ("peak_kva_added", "Peak demand added", "kVA"))
_DETECTORS = (("excess_air", "Excess air"), ("condensate", "Condensate (steam trap or dump)"),
              ("hx_fouling", "Heat-exchanger fouling"), ("batch_slip", "Batch slip"))
_SECONDARY = (("steam_trap", "Steam trap only"), ("condensate_dump", "Condensate dump only"))

_NOT_REPORTED = (
    ("CO₂", "No CO₂ saving is claimed from moving load in time."),
    ("Measurement and verification bias", "Not implemented."),
    ("Boiler efficiency error", "Indirect boiler efficiency is not built yet."),
    ("Daily heat forecast error", "The evaluation uses the compiled heat as the demand itself."),
)


def _v(value: float, unit: str) -> dict[str, Any]:
    return {"value": num(value), "unit": unit, "provenance": _PROVENANCE, "source": SOURCE}


def _band(metric: Mapping[str, Any], unit: str) -> dict[str, Any]:
    return {stat: _v(metric[stat], unit) for stat in ("median", "p10", "p90")}


def _metric_name(short: str, key: str) -> str:
    """The report's name for a row: the median day of each run, except the month-billed figure, which is one per run."""
    if key == "cost_saved_month_billed_rs":
        return f"{short}.cost_saved_month_billed_rs_per_day"
    return f"{short}.{key}.daily_median"


def _total(metrics: Mapping[str, Any], key: str, unit: str) -> dict[str, Any]:
    return _v(sum(metrics[key]["per_run"]), unit)


def _caveats(parameters: Mapping[str, Any]) -> list[dict[str, str]]:
    out = [
        ("not_blind", "Not blind: one developer wrote both the fault injector and the detectors."),
        ("simulated", "Everything here is simulated. There is no plant data."),
        ("demand_charge", "Rupees include wheeling and the demand charge. How billed demand is set is an assumption from a "
                          "utility circular that has not been checked, and its eleven-month ratchet is not modelled. Duties, "
                          "taxes, capital and maintenance are left out, so these are not net bill savings. Both sides are billed "
                          "under the same contract demand: if the plant holds it only for the heat pump, the saving against no "
                          "heat pump is overstated."),
        ("tuned", "Detector thresholds were tuned on the development seed, and one was changed after scoring it."),
    ]
    if parameters.get("detector_plan") == "reference":
        out.append(("reference_plan", "The detector test repeats the batch plan the detectors were tuned on, which is the "
                                      "easier test."))
    out += [("condensate", "A failed steam trap and a condensate dump cannot be told apart."),
            ("mv_weak", "Fabric weight did not vary between days, so production normalisation was not tested."),
            ("assumptions", "Meter noise, batch slips and the cleaning cost are assumptions.")]
    return [{"id": i, "text": t} for i, t in out]


def evidence_payload(report: Mapping[str, Any] | None, tariff: Tariff) -> dict[str, Any]:
    """The tagged Evidence payload from a final evaluation report (eval/run.py JSON); `available: false` and empty
    sections when there is no report. ValueError for a development run: it is not evidence."""
    demand = None
    if tariff.demand_rs_per_kva_month is not None:
        demand = {"value": num(tariff.demand_rs_per_kva_month), "unit": "₹/kVA/month", "provenance": tariff.provenance,
                  "source": f"tariffs/{tariff.id}"}
    if report is None:
        return {"schema_version": 1, "available": False, "run": None, "comparisons": [], "day_counts": None,
                "day_strip": None, "detectors": [], "false_alarms_per_30_days": None, "fouling": None, "mv": None,
                "demand_charge": demand, "caveats": [], "not_reported": []}
    meta = report["metadata"]
    if meta.get("mode") != "final":
        raise ValueError("this is a development run, not the final evaluation: it is not evidence")
    m, pooled = report["metrics"], report["pooled_over_runs"]

    comparisons = [{"id": cid, "label": label,
                    "rows": [{"id": key, "label": row, **_band(m[_metric_name(short, key)], unit)}
                             for key, row, unit in _METRICS]}
                   for cid, short, label in _COMPARISONS]

    detectors = []
    for kind, label in _DETECTORS:
        p = pooled[kind]
        detectors.append({"id": kind, "label": label, "secondary": False, "precision": _v(p["precision"], "fraction"),
                          "recall": _v(p["recall"], "fraction"), "hits": _v(p["faults_hit"], "faults"),
                          "logged": _v(p["faults_in_log"], "faults")})
    for kind, label in _SECONDARY:
        p = pooled["secondary_condensate_by_kind"][kind]
        detectors.append({"id": kind, "label": label, "secondary": True, "precision": None,
                          "recall": _v(p["recall"], "fraction"),
                          "hits": _v(p["faults_hit_as_condensate_family"], "faults"),
                          "logged": _v(p["faults_in_log"], "faults")})

    mv = pooled["mv"]
    series = report["per_run_daily"][0]["vs_run_on_demand.cost_saved_rs"]
    return {
        "schema_version": 1,
        "available": True,
        "run": {"date": meta["date"], "head_commit": meta["git_head_commit"][:7],
                "freeze_commit": meta["detectors_frozen_commit"][:7], "freeze_tag": meta["frozen_tag"],
                "runs": _v(meta["runs"], "runs"), "days_per_run": _v(meta["days"], "days")},
        "comparisons": comparisons,
        "day_counts": {
            "evaluated": _total(m, "days.evaluated", "days"),
            "infeasible": _total(m, "days.infeasible_any_strategy", "days"),
            "losing_vs_no_heat_pump": _total(m, "vs_no_hp.days_dispatcher_costlier", "days"),
            "losing_vs_run_on_demand": _total(m, "vs_run_on_demand.days_dispatcher_costlier", "days"),
        },
        "day_strip": {"title": "First run, rupees saved against run on demand, day by day",
                      "days": [{"seq": i, "saved": _v(x, "₹/day")} for i, x in enumerate(series, start=1)]},
        "detectors": detectors,
        "false_alarms_per_30_days": _band(m["detector.false_alarms_per_30_days"], "per 30 days"),
        "fouling": {"flagged": _v(pooled["boiler_fouling"]["flagged_before_cleaning"], "faults"),
                    "logged": _v(pooled["boiler_fouling"]["faults_in_log"], "faults"),
                    "lead_days": _band(m["fouling.lead_time_days_median"], "days"),
                    "cleaning_day_error_days": _band(m["fouling.cleaning_day_error_days_median"], "days")},
        "mv": {"cv_rmse_pct": _band(m["mv.cv_rmse_pct"], "%"),
               "cv_limit_pct": _v(meta["parameters"]["mv_cv_rmse_limit_pct"], "%"),
               "estimated_fuel_saved_gj": _band(m["mv.estimated_fuel_saved_gj"], "GJ"),
               "true_fuel_saved_gj": _band(m["mv.true_fuel_saved_gj"], "GJ"),
               "error_pct_of_true": _band(m["mv.error_pct_of_true"], "%"),
               "reporting_days": _v(m["mv.n_reporting_days"]["median"], "days"),
               "fits_refused": _v(mv["runs_fit_refused"], "runs"),
               "interval_holds_truth": _total(m, "mv.true_inside_interval", "runs"),
               "runs_with_interval": _v(mv["runs_with_interval"], "runs"),
               "autocorrelation_warnings": _v(mv["runs_interval_may_be_narrow_warning"], "runs")},
        "demand_charge": demand,
        "caveats": _caveats(meta["parameters"]),
        "not_reported": [{"item": i, "reason": r} for i, r in _NOT_REPORTED],
    }
