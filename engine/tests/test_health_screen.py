"""The Health payload (UI_SPEC §4.5): the frozen detectors run on a simulated month from the DEVELOPMENT seed, tagged.
This file checks the packaging, not the detectors (their tests are test_boiler.py and test_health.py)."""
import pytest

from ushma import boiler, config, health_screen, payloads, scenarios, simulate


@pytest.fixture(scope="module")
def payload():
    return scenarios.build_payloads()["health.json"]


@pytest.fixture(scope="module")
def run():
    plant = config.load_plant()
    return simulate.simulate(plant, config.load_batch_plan("batch_plan_reference"), None, config.load_dev_seed(),
                             n_days=health_screen.DAYS)


def test_every_number_is_tagged(payload):
    assert payloads.untagged_numbers(payload) == []


def test_events_are_the_frozen_detectors_own_in_time_order(payload, run):
    want = sorted(boiler.detect_waste_events(run.telemetry), key=lambda e: e.start_min)
    got = payload["events"]
    assert [(e["kind"], e["start_min"], e["end_min"]) for e in got] == [(e.kind, e.start_min, e.end_min) for e in want]
    for g, w in zip(got, want):
        assert (g["observed"] is None) == (w.observed is None)
        if w.observed is not None:
            assert g["observed"]["value"] == pytest.approx(w.observed.value, rel=1e-8)
        assert g["duration"]["value"] == pytest.approx(w.end_min - w.start_min)
        assert g["duration"]["provenance"] == "simulated"


def test_one_forecast_per_day_each_using_only_that_far(payload):
    days = [f["seq"] for f in payload["forecasts"]]
    assert days == list(range(1, health_screen.DAYS + 1))
    for f in payload["forecasts"]:
        assert f["history_days"]["value"] <= f["seq"] + 1e-9
        assert f["state"] in ("predicted", "no_date", "insufficient_data", "overdue")
        if f["state"] == "insufficient_data":
            assert f["cleaning_day"] is None and f["line"] == []


def test_a_date_is_only_given_with_a_trend(payload):
    for f in payload["forecasts"]:
        if f["cleaning_day"] is not None:
            assert f["state"] in ("predicted", "overdue") and f["line"] and f["rise_per_day"] is not None


def test_daily_stack_temperature_is_the_mean_of_each_day(payload, run):
    series = run.telemetry["stack_temp_c"]
    for point in payload["stack_daily"]:
        day = point["seq"]
        chunk = [v for v in series[(day - 1) * 1440: day * 1440] if v == v]
        assert point["stack_temp"]["value"] == pytest.approx(sum(chunk) / len(chunk), rel=1e-8)


def test_the_cleaning_cost_is_a_tagged_assumption_outside_the_frozen_config(payload):
    cost = config.load_health_settings()["cleaning_cost_rs"]
    assert cost.provenance == "assumption"
    assert payload["cleaning_cost"] == {"value": cost.value, "unit": "₹", "provenance": "assumption",
                                        "source": "health.cleaning_cost_rs"}


def test_what_is_not_built_is_said_not_filled_in(payload):
    assert payload["efficiency_available"] is False and payload["efficiency_reason"]
    assert not any("rs" in k.lower() or "coal" in k.lower() for e in payload["events"] for k in e)
