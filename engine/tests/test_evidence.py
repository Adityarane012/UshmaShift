"""The Evidence payload (UI_SPEC §4.6): the committed evaluation report, tagged for the screen. Nothing is recomputed from
the simulator here; every figure must be the report's own number, tagged `simulated`, or the tariff's demand charge."""
import json
import re

import pytest

from ushma import config, evidence, payloads


@pytest.fixture(scope="module")
def report():
    return config.load_evaluation_report()


@pytest.fixture(scope="module")
def tariff():
    return config.load_tariff(config.load_plant().tariff_id)


@pytest.fixture(scope="module")
def payload(report, tariff):
    return evidence.evidence_payload(report, tariff)


def test_the_committed_report_is_the_final_one_and_not_a_dev_run(report):
    assert report["metadata"]["mode"] == "final" and report["metadata"]["seed_in_report"] is False


def test_every_number_in_the_payload_is_tagged(payload):
    assert payload["available"] is True
    assert payloads.untagged_numbers(payload) == []


def test_the_report_is_the_run_under_the_configured_tariff_and_contract(report, tariff):
    """The committed report must be the D47 run: wheeling and demand charge on, at the plant's own contract demand."""
    p = report["metadata"]["parameters"]
    assert p["wheeling_rs_per_kvah"] == tariff.wheeling_rs_per_kvah == 0.81
    assert p["demand_rs_per_kva_month"] == tariff.demand_rs_per_kva_month
    assert p["billing_floor_frac"] == tariff.billing_floor_frac
    assert p["contract_demand_kva"] == config.load_plant().contract_kva
    assert report["metadata"]["detector_files_match_frozen_tag"] is True


def test_comparison_figures_are_the_reports_own_numbers(payload, report):
    rows = {(c["id"], r["id"]): r for c in payload["comparisons"] for r in c["rows"]}
    for base, short in (("no_heat_pump", "vs_no_hp"), ("run_on_demand", "vs_run_on_demand")):
        for metric in ("cost_saved_rs", "demand_charge_saved_rs", "cost_saved_month_billed_rs", "fuel_saved_gj",
                       "hp_elec_added_kwh", "peak_kva_added"):
            got = rows[(base, metric)]
            want = report["metrics"][f"{short}.cost_saved_month_billed_rs_per_day" if metric == "cost_saved_month_billed_rs"
                                     else f"{short}.{metric}.daily_median"]
            for stat in ("median", "p10", "p90"):
                assert got[stat]["value"] == pytest.approx(want[stat], rel=1e-8, abs=1e-9)
                assert got[stat]["provenance"] == "simulated"
                assert got[stat]["source"] == evidence.SOURCE


def test_rupees_fuel_and_electricity_stay_separate_and_units_are_the_apps(payload):
    for c in payload["comparisons"]:
        units = {r["id"]: r["median"]["unit"] for r in c["rows"]}
        assert units == {"cost_saved_rs": "₹/day", "demand_charge_saved_rs": "₹/day", "cost_saved_month_billed_rs": "₹/day",
                         "fuel_saved_gj": "GJ/day", "hp_elec_added_kwh": "kWh/day", "peak_kva_added": "kVA"}


def test_day_counts_sum_over_all_runs(payload, report):
    m = report["metrics"]
    counts = payload["day_counts"]
    assert counts["losing_vs_run_on_demand"]["value"] == sum(m["vs_run_on_demand.days_dispatcher_costlier"]["per_run"])
    assert counts["infeasible"]["value"] == sum(m["days.infeasible_any_strategy"]["per_run"])
    assert counts["evaluated"]["value"] == sum(m["days.evaluated"]["per_run"])


def test_day_strip_is_run_one_day_by_day(payload, report):
    series = report["per_run_daily"][0]["vs_run_on_demand.cost_saved_rs"]
    days = payload["day_strip"]["days"]
    assert [d["seq"] for d in days] == list(range(1, len(series) + 1))
    assert [d["saved"]["value"] for d in days] == pytest.approx(series, rel=1e-8)


def test_detectors_keep_primary_and_secondary_apart_and_unflattering_numbers_as_they_are(payload, report):
    rows = {r["id"]: r for r in payload["detectors"]}
    pooled = report["pooled_over_runs"]
    for kind in ("excess_air", "condensate", "hx_fouling", "batch_slip"):
        assert rows[kind]["secondary"] is False
        assert rows[kind]["recall"]["value"] == pytest.approx(pooled[kind]["recall"], rel=1e-8)
        assert rows[kind]["hits"]["value"] == pooled[kind]["faults_hit"]
        assert rows[kind]["logged"]["value"] == pooled[kind]["faults_in_log"]
    for kind in ("steam_trap", "condensate_dump"):
        assert rows[kind]["secondary"] is True and rows[kind]["precision"] is None
        assert rows[kind]["recall"]["value"] == pytest.approx(pooled["secondary_condensate_by_kind"][kind]["recall"], rel=1e-8)


def test_the_demand_charge_caveat_is_there_with_the_tariffs_own_rate(payload, tariff):
    assert payload["demand_charge"]["value"] == tariff.demand_rs_per_kva_month
    assert payload["demand_charge"]["provenance"] == tariff.provenance
    ids = [c["id"] for c in payload["caveats"]]
    assert ids[0] == "not_blind"
    assert {"demand_charge", "simulated", "tuned", "reference_plan", "condensate", "mv_weak", "assumptions"} <= set(ids)
    text = {c["id"]: c["text"] for c in payload["caveats"]}["demand_charge"]
    # wheeling and the demand charge are in the rupees now; what is still left out, and what is assumed, are named
    assert "include wheeling" in text and "assumption" in text and "ratchet" in text and "net bill" in text
    assert "only for the heat pump" in text


def test_caveats_and_not_reported_lines_hold_no_numbers(payload):
    texts = [c["text"] for c in payload["caveats"]] + [n["item"] + " " + n["reason"] for n in payload["not_reported"]]
    assert texts and not [t for t in texts if re.search(r"[0-9]", t.replace("CO₂", "CO"))]


def test_the_reference_plan_caveat_follows_the_run_parameters(report, tariff):
    other = json.loads(json.dumps(report))
    other["metadata"]["parameters"]["detector_plan"] = "generated"
    assert "reference_plan" not in [c["id"] for c in evidence.evidence_payload(other, tariff)["caveats"]]


def test_a_dev_report_is_refused(report, tariff):
    dev = json.loads(json.dumps(report))
    dev["metadata"]["mode"] = "dev"
    with pytest.raises(ValueError):
        evidence.evidence_payload(dev, tariff)


def test_without_a_report_the_payload_says_so_and_claims_nothing(tariff):
    empty = evidence.evidence_payload(None, tariff)
    assert empty["available"] is False and empty["comparisons"] == [] and empty["detectors"] == []
    assert payloads.untagged_numbers(empty) == []


def test_a_missing_report_file_loads_as_none(tmp_path, monkeypatch):
    monkeypatch.setenv("USHMA_EVAL_REPORT", str(tmp_path / "nothing.json"))
    assert config.load_evaluation_report() is None
