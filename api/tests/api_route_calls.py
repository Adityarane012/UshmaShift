"""Shared by test_contract.py and test_provenance_rules.py (they import its fixtures): one call table for every route.
Not a conftest.py on purpose: engine/tests/test_recipes.py does `from conftest import ...`, and a second conftest on
sys.path would shadow the engine one.

Routes are enumerated from the app itself (`app.openapi()["paths"]`; in this FastAPI version `app.routes` holds
wrapped included routers without a `.path`, so openapi is the flat, public view of the same routes). It misses a route
declared with include_in_schema=False; none exists. Each (METHOD, path template) needs an entry in `call_table`:
a new route without one fails `test_every_route_has_a_call` instead of being silently skipped.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.main import app

HTTP_METHODS = ("get", "post", "put", "patch", "delete")


@dataclass(frozen=True)
class Response:
    label: str                 # "GET /dispatch?scenario=kva_tight": what the failure message prints
    method: str
    template: str             # the route as declared, e.g. /scenarios/{scenario_id}
    status: int
    json: Any


def app_routes() -> set[tuple[str, str]]:
    """(METHOD, path template) for every route the app serves, from the app's own OpenAPI document."""
    return {(m.upper(), path) for path, item in app.openapi()["paths"].items() for m in item if m in HTTP_METHODS}


def call_table(scenario_ids: list[str]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Concrete requests per route. The first call of each route is the reference scenario / defaults."""
    delay = [{"batch_id": "B01", "delay_min": 180}]
    late = [{"batch_id": "B14", "delay_min": 180}]    # B01 is already delayed in delay_3h, so B14 suits every scenario
    delays3 = [{"batch_id": b, "delay_min": 180} for b in ("B01", "B02", "B03")]
    table: dict[tuple[str, str], list[dict[str, Any]]] = {
        ("GET", "/status"): [{"url": "/status"}],
        ("GET", "/scenarios"): [{"url": "/scenarios"}],
        ("GET", "/scenarios/{scenario_id}"): [{"url": f"/scenarios/{s}"} for s in scenario_ids],
        ("GET", "/planner/grid"): [{"url": "/planner/grid"}],
        ("GET", "/evidence"): [{"url": "/evidence"}],
        ("GET", "/health"): [{"url": "/health"}],
        ("GET", "/overview"): [{"url": "/overview"}] + [{"url": f"/overview?scenario={s}"} for s in scenario_ids],
        ("GET", "/dispatch"): [{"url": "/dispatch"}] + [{"url": f"/dispatch?scenario={s}"} for s in scenario_ids],
        ("GET", "/recipes"): [{"url": "/recipes"}] + [{"url": f"/recipes?scenario={s}"} for s in scenario_ids],
        ("POST", "/dispatch/replan"): (
            [{"url": "/dispatch/replan", "json": {"delays": delay}},
             {"url": "/dispatch/replan", "json": {"delays": delays3}}]
            + [{"url": "/dispatch/replan", "json": {"scenario": s, "delays": late}} for s in scenario_ids]),
        ("POST", "/plan"): [
            {"url": "/plan", "json": {"coal_rs_per_kg": 9, "run_window": "solar", "payback_target_years": 4,
                                      "quote_rs": 3_000_000}},
            {"url": "/plan", "json": {"coal_rs_per_kg": 9, "run_window": "solar", "payback_target_years": 4}},
            {"url": "/plan", "json": {"coal_rs_per_kg": 9, "run_window": "solar", "payback_target_years": 4,
                                      "quote_rs": 9_000_000}},
            {"url": "/plan", "json": {"coal_rs_per_kg": 7, "run_window": "peak", "payback_target_years": 2,
                                      "quote_rs": 100, "month": 6}},
            {"url": "/plan", "json": {"coal_rs_per_kg": 12, "run_window": "pv", "payback_target_years": 6,
                                      "month": 11}},
            {"url": "/plan", "json": {"coal_rs_per_kg": 10, "run_window": "normal", "payback_target_years": 3,
                                      "quote_rs": 2_000_000}},
        ],
    }
    return table


@pytest.fixture(scope="session")
def api_client():
    return TestClient(app)


@pytest.fixture(scope="session")
def scenario_ids(api_client) -> list[str]:
    r = api_client.get("/scenarios")
    assert r.status_code == 200
    ids = [s["id"] for s in r.json()["scenarios"]]
    assert "reference_day" in ids
    return ids


@pytest.fixture(scope="session")
def declared_routes() -> set[tuple[str, str]]:
    return app_routes()


@pytest.fixture(scope="session")
def tabled_routes(scenario_ids) -> set[tuple[str, str]]:
    return set(call_table(scenario_ids))


@pytest.fixture(scope="session")
def api_responses(api_client, scenario_ids) -> list[Response]:
    """Every call in the table, made once. Status is recorded, not asserted, so tests report it with the route."""
    out = []
    for (method, template), calls in call_table(scenario_ids).items():
        for call in calls:
            if method == "GET":
                r = api_client.get(call["url"])
            else:
                r = api_client.post(call["url"], json=call["json"])
            label = f"{method} {call['url']}" + (f" {call['json']}" if "json" in call else "")
            out.append(Response(label, method, template, r.status_code, r.json()))
    return out
