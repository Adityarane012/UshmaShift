"""POST /dispatch/replan REPLACES the scenario's own delays with the request's (user decision, 24 Nov).

Before the decision a request delay stacked on the scenario's own (delay_3h already moves B01-B03 by 180 min), so
`B01 +180` on delay_3h meant B01 +360 and answered 422. Now the request delay is the whole disruption: a re-plan on
`delay_3h` with delay D is the same plan as a re-plan on `reference_day` with delay D, and an explicit empty list
means no delay at all.
"""
import pytest
from fastapi.testclient import TestClient

from api.main import app

SAME_PLAN_KEYS = ("batches", "demand", "dispatch", "disruption")      # everything except the echoed scenario_id


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def replan(client, scenario, *delays):
    return client.post("/dispatch/replan", json={"scenario": scenario,
                                                 "delays": [{"batch_id": b, "delay_min": m} for b, m in delays]})


@pytest.mark.parametrize("delays", [
    (("B01", 180),),                    # stacked on delay_3h this is B01 +360 min: used to be 422 (overlap on H2)
    (("B01", 120),),
    (("B14", 180),),                    # stacked, B14 was accepted but the plan still carried the B01-B03 delays
    (("B01", 60), ("B03", 90)),
])
def test_replan_on_delay_3h_equals_replan_on_the_base_scenario(client, delays):
    on_delayed = replan(client, "delay_3h", *delays)
    on_base = replan(client, "reference_day", *delays)
    assert on_base.status_code == 200, on_base.text
    assert on_delayed.status_code == 200, on_delayed.text
    a, b = on_delayed.json(), on_base.json()
    assert a["scenario_id"] == "delay_3h" and b["scenario_id"] == "reference_day"
    for key in SAME_PLAN_KEYS:
        assert a[key] == b[key], key


def test_the_disruption_lists_only_the_request_delays(client):
    body = replan(client, "delay_3h", ("B14", 180)).json()
    assert [(g["batch_ids"], g["delay_min"]["value"]) for g in body["disruption"]["delays"]] == [(["B14"], 180)]
    starts = {b["id"]: b["start_min"] for b in body["batches"]}
    ref = {b["id"]: b["start_min"] for b in client.get("/recipes?scenario=reference_day").json()["batches"]}
    for batch_id in ("B01", "B02", "B03"):                       # delay_3h's own delay is gone
        assert starts[batch_id] == ref[batch_id], batch_id


def test_an_explicit_empty_delay_list_replaces_too(client):
    """DECISION: `delays: []` on delay_3h means no delay at all (not 'keep the scenario's own', not 422)."""
    r = client.post("/dispatch/replan", json={"scenario": "delay_3h", "delays": []})
    assert r.status_code == 200, r.text
    body = r.json()
    base = client.post("/dispatch/replan", json={"scenario": "reference_day", "delays": []}).json()
    assert body["disruption"] is None and base["disruption"] is None
    for key in ("batches", "demand", "dispatch"):
        assert body[key] == base[key], key
    ref = client.get("/dispatch?scenario=reference_day").json()["dispatch"]
    assert body["dispatch"] == ref                               # the undisturbed reference plan, byte for byte


def test_a_missing_delays_field_is_still_422(client):
    """Only an EXPLICIT empty list replaces; leaving the field out stays a malformed request."""
    assert client.post("/dispatch/replan", json={"scenario": "delay_3h"}).status_code == 422


def test_the_request_limits_and_checks_still_apply_on_a_delayed_scenario(client):
    r = replan(client, "delay_3h", ("B01", 375))
    assert r.status_code == 422 and "delay_min must be between 15 and 360" in str(r.json()["detail"])
    r = replan(client, "delay_3h", ("B99", 60))
    assert r.status_code == 422 and "unknown batch ids" in str(r.json()["detail"])
    r = replan(client, "delay_3h", ("B01", 60), ("B01", 60))
    assert r.status_code == 422 and "only once" in str(r.json()["detail"])
