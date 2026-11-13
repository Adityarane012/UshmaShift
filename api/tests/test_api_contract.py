"""The contract: committed files, live responses and web/lib/types.ts all agree, and every number is tagged."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from api import schemas
from api.main import app
from ushma import payloads

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "scenarios"
TYPES_TS = ROOT / "web" / "lib" / "types.ts"
SCENARIOS = ("reference_day", "delay_3h", "kva_tight", "contract_too_small")


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def committed(name: str) -> dict:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- committed files
@pytest.mark.parametrize("name", SCENARIOS)
def test_committed_scenario_matches_the_schema(name):
    schemas.ScenarioPayload.model_validate(committed(name))


def test_committed_grid_matches_the_schema():
    schemas.PlannerGrid.model_validate(committed("planner_grid"))


@pytest.mark.parametrize("name", SCENARIOS)
def test_live_scenario_equals_the_committed_file(client, name):
    """The offline demo and the live API are the same data (PLAN phase 3)."""
    r = client.get(f"/scenarios/{name}")
    assert r.status_code == 200
    assert r.json() == committed(name)


def test_live_grid_equals_the_committed_file(client):
    assert client.get("/planner/grid").json() == committed("planner_grid")


# ---------------------------------------------------------------- every number tagged (invariant 5)
GETS = ["/status", "/scenarios", "/overview", "/dispatch", "/recipes", "/planner/grid",
        "/dispatch?scenario=kva_tight", "/overview?scenario=delay_3h"] + [f"/scenarios/{s}" for s in SCENARIOS]
POSTS = [
    ("/dispatch/replan", {"delays": [{"batch_id": "B01", "delay_min": 180}]}),
    ("/dispatch/replan", {"scenario": "kva_tight", "delays": [{"batch_id": "B14", "delay_min": 180}]}),
    ("/plan", {"coal_rs_per_kg": 9, "run_window": "solar", "payback_target_years": 4, "quote_rs": 3_000_000}),
    ("/plan", {"coal_rs_per_kg": 7, "run_window": "peak", "payback_target_years": 2, "quote_rs": 100, "month": 6}),
    ("/plan", {"coal_rs_per_kg": 12, "run_window": "pv", "payback_target_years": 6}),
]


@pytest.mark.parametrize("path", GETS)
def test_get_responses_have_no_untagged_numbers(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert payloads.untagged_numbers(r.json()) == []


@pytest.mark.parametrize("path, body", POSTS)
def test_post_responses_have_no_untagged_numbers(client, path, body):
    r = client.post(path, json=body)
    assert r.status_code == 200, r.text
    assert payloads.untagged_numbers(r.json()) == []


@pytest.mark.parametrize("name", list(SCENARIOS) + ["planner_grid"])
def test_committed_files_have_no_untagged_numbers(name):
    assert payloads.untagged_numbers(committed(name)) == []


def test_request_values_are_tagged_as_the_users_assumptions(client):
    d = client.post("/plan", json=POSTS[2][1]).json()
    assert d["decision"]["quote_rs"]["provenance"] == "assumption"
    assert d["planner"]["payback_target_years"]["provenance"] == "assumption"
    assert "request.coal_rs_per_kg" in d["decision"]["net_rs_per_year"]["source"]


# ---------------------------------------------------------------- web/lib/types.ts in step with api/schemas.py
def _ts_interfaces() -> dict[str, dict[str, bool]]:
    """interface name -> {field: optional?} parsed from web/lib/types.ts."""
    text = TYPES_TS.read_text(encoding="utf-8")
    out = {}
    for name, body in re.findall(r"export interface (\w+) \{\n(.*?)\n\}", text, flags=re.S):
        fields = {}
        for line in body.splitlines():
            m = re.match(r"\s*(\w+)(\?)?:", line)
            if m:
                fields[m.group(1)] = bool(m.group(2))
        out[name] = fields
    return out


def _models() -> dict[str, type[BaseModel]]:
    return {name: obj for name, obj in vars(schemas).items()
            if isinstance(obj, type) and issubclass(obj, schemas.Model) and obj is not schemas.Model}


def test_types_ts_mirrors_every_schema_model():
    ts, models = _ts_interfaces(), _models()
    assert set(ts) == set(models), f"only in TS: {set(ts) - set(models)}; only in pydantic: {set(models) - set(ts)}"
    for name, model in models.items():
        py = {f: not info.is_required() for f, info in model.model_fields.items()}
        assert ts[name] == py, f"{name}: types.ts {ts[name]} vs schemas.py {py}"


def test_types_ts_provenance_union_matches():
    text = TYPES_TS.read_text(encoding="utf-8")
    union = re.search(r"export type Provenance = (.*?);", text).group(1)
    assert set(re.findall(r'"(\w+)"', union)) == {"measured", "simulated", "estimated", "benchmark", "assumption"}
