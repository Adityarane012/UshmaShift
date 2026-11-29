"""Route behaviour and edge cases: bad requests are 422 with a reason, nothing crashes, nothing writes."""
import dataclasses
import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import context
from api.main import app
from ushma import config

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def detail(r) -> str:
    return str(r.json()["detail"])


# ---------------------------------------------------------------- basics
def test_status(client):
    assert client.get("/status").json() == {"status": "ok", "schema_version": 1}


def test_openapi_lists_every_route(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    assert paths == {"/status", "/scenarios", "/scenarios/{scenario_id}", "/planner/grid", "/overview",
                     "/dispatch", "/dispatch/replan", "/plan", "/recipes", "/evidence", "/health"}
    assert client.get("/docs").status_code == 200


def test_scenario_list(client):
    ids = [s["id"] for s in client.get("/scenarios").json()["scenarios"]]
    assert ids == ["reference_day", "delay_3h", "kva_tight", "contract_too_small"]


@pytest.mark.parametrize("path", ["/scenarios/nope", "/overview?scenario=nope", "/dispatch?scenario=nope",
                                  "/recipes?scenario=nope"])
def test_unknown_scenario_is_404(client, path):
    r = client.get(path)
    assert r.status_code == 404 and "nope" in detail(r)


def test_kva_tight_shows_the_contract_demand_binding(client):
    plan = client.get("/dispatch?scenario=kva_tight").json()["dispatch"]["plan"]
    assert any("Billed demand (150 kVA) limits the heat pump" in b for b in plan["binding"])      # 0.75 x 200
    assert plan["totals"]["peak_kva"]["value"] <= 200 + 1e-6


# ---------------------------------------------------------------- re-plan
def replan(client, *delays, **extra):
    return client.post("/dispatch/replan", json={"delays": [{"batch_id": b, "delay_min": m} for b, m in delays], **extra})


def test_replan_matches_demo_step_4(client):
    r = replan(client, ("B01", 180), ("B02", 180), ("B03", 180))
    assert r.status_code == 200
    body = r.json()
    assert body["dispatch"]["plan"]["status"] == "optimal"
    assert body["demand"]["totals"]["kg_fabric"]["value"] == 8000                 # invariant 3: throughput kept
    assert len(body["disruption"]["diff"]["changed_slots"]) == 48
    assert body["disruption"]["diff"]["cost_rs_per_day"]["value"] == pytest.approx(-11.4, abs=0.5)


@pytest.mark.parametrize("delays, message", [
    ((("B99", 60),), "unknown batch ids"),
    ((("B01", 240),), "overlap on machine 'H2'"),       # 04:00–07:52 runs into B06 at 07:45
    ((("B01", 0),), "delay_min must be between 15 and 360"),
    ((("B01", 375),), "delay_min must be between 15 and 360"),
    ((("B01", 20),), "multiple of 15"),
    ((("B01", 60), ("B01", 60)), "only once"),
])
def test_bad_replan_is_422_with_the_reason(client, delays, message):
    r = replan(client, *delays)
    assert r.status_code == 422 and message in detail(r)


def test_replan_request_shape_is_enforced(client):
    assert client.post("/dispatch/replan", json={}).status_code == 422                # delays is required ([] is allowed)
    assert client.post("/dispatch/replan", json={"delays": [{"batch_id": "B01"}]}).status_code == 422
    assert replan(client, ("B01", 60), surprise=1).status_code == 422                # extra="forbid"
    r = replan(client, ("B01", 60), scenario="ghost")
    assert r.status_code == 422 and "unknown scenario" in detail(r)


def test_delay_past_midnight_is_accepted_with_a_warning(client):
    """D27: a delay that pushes a batch past 24:00 wraps into the same cyclic day and plans."""
    r = replan(client, ("B14", 180))                               # 19:15 + 3 h → finishes after midnight
    assert r.status_code == 200
    body = r.json()
    assert any(b["id"] == "B14" and b["wraps_midnight"] for b in body["batches"])
    assert any("B14 runs past 24:00" in w for w in body["demand"]["warnings"])
    assert body["dispatch"]["plan"]["status"] == "optimal"


# ---------------------------------------------------------------- infeasible plans are answers, not errors
@pytest.fixture
def tiny_contract_client():
    plant = dataclasses.replace(config.load_plant(), contract_kva=10.0)
    ctx = context.load_context(plant)
    app.dependency_overrides[context.get_context] = lambda: ctx
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_infeasible_plan_is_200_with_the_reason(tiny_contract_client):
    r = tiny_contract_client.get("/dispatch")
    assert r.status_code == 200
    d = r.json()["dispatch"]
    assert d["plan"]["status"] == "infeasible" and "Contract demand" in d["plan"]["message"]
    assert d["plan"]["totals"] is None and d["plan"]["slots"] is None
    assert d["comparison"] == {"vs_no_heat_pump": None, "vs_run_on_demand": None}
    for name in ("no_heat_pump", "run_on_demand"):                          # D44: a baseline over the contract is infeasible too
        base = d["baselines"][name]
        assert base["status"] == "infeasible" and "Contract demand" in base["message"]
        assert base["totals"] is None and base["slots"] is None


def test_infeasible_replan_is_200_too(tiny_contract_client):
    r = replan(tiny_contract_client, ("B01", 60))
    assert r.status_code == 200
    assert r.json()["dispatch"]["plan"]["status"] == "infeasible" and r.json()["disruption"]["diff"] is None
    assert tiny_contract_client.get("/overview").status_code == 200


# ---------------------------------------------------------------- planner
def plan(client, **body):
    base = {"coal_rs_per_kg": 9, "run_window": "solar", "payback_target_years": 4}
    return client.post("/plan", json={**base, **body})


@pytest.mark.parametrize("body, message", [
    ({"coal_rs_per_kg": 0}, "coal_rs_per_kg must be between"),
    ({"coal_rs_per_kg": 12.5}, "coal_rs_per_kg must be between"),
    ({"payback_target_years": 1}, "payback_target_years must be between"),
    ({"quote_rs": 0}, "quote_rs must be between"),
    ({"quote_rs": -5}, "quote_rs must be between"),
    ({"month": 13}, "month must be 1-12"),
    ({"run_window": "midnight"}, "run_window must be one of"),
])
def test_bad_plan_request_is_422_with_the_reason(client, body, message):
    r = plan(client, **body)
    assert r.status_code == 422 and message in detail(r)


def test_plan_request_shape_is_enforced(client):
    assert client.post("/plan", json={"coal_rs_per_kg": 9}).status_code == 422
    assert plan(client, coal_rs_per_kg="cheap").status_code == 422
    assert plan(client, colour="red").status_code == 422


def test_plan_breakeven_includes_wheeling_and_demand_beside_the_golden_reference(client):
    body = plan(client).json()
    d = body["decision"]
    assert d["breakeven_capex_rs"]["value"] / 1e5 == pytest.approx(14.75, abs=0.05)    # for the 448 kW_th that pays (D47)
    assert d["size_limit"] == "demand_charge" and d["hp_kw_th"]["value"] == pytest.approx(448.4, abs=0.1)
    reference = body["planner"]["energy_only_reference"]["breakeven_capex_rs"]["solar"]["value"]
    assert reference / 1e5 == pytest.approx(38.3, abs=0.2)                             # SPEC §9, energy only
    assert d["quote_rs"] is None and d["payback_years"] is None


def test_payback_with_a_quote(client):
    d = plan(client, quote_rs=3_000_000).json()["decision"]
    assert d["payback_years"]["value"] == pytest.approx(3_000_000 / d["net_rs_per_year"]["value"])
    assert d["payback_note"] is None


def test_payback_is_null_when_the_net_saving_is_not_positive(client):
    for body in ({"run_window": "peak"}, {"coal_rs_per_kg": 7}):
        d = plan(client, quote_rs=3_000_000, **body).json()["decision"]
        assert d["net_rs_per_year"]["value"] <= 0
        assert d["payback_years"] is None and "Never pays back" in d["payback_note"]


def test_seasonal_month_changes_rupees(client):
    winter = plan(client, month=11).json()
    assert winter["planner"]["season"] == "oct_mar"
    assert winter["decision"]["net_rs_per_year"]["value"] > plan(client).json()["decision"]["net_rs_per_year"]["value"]


# ---------------------------------------------------------------- CORS and side effects
def test_cors_allows_only_the_local_web_app(client):
    pre = lambda origin: client.options("/plan", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                                          "Access-Control-Request-Headers": "content-type"})
    ok = pre("http://localhost:3000")
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert pre("http://127.0.0.1:3000").headers["access-control-allow-origin"] == "http://127.0.0.1:3000"
    for origin in ("https://evil.example", "http://localhost:3001", "null"):
        assert "access-control-allow-origin" not in pre(origin).headers
        assert "access-control-allow-origin" not in client.get("/status", headers={"Origin": origin}).headers


def test_cors_refuses_other_methods(client):
    r = client.options("/plan", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "DELETE"})
    assert r.status_code == 400


def _tree_hash() -> str:
    h = hashlib.sha256()
    for folder in ("config", "data"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file():
                h.update(str(path.relative_to(ROOT)).encode())
                h.update(path.read_bytes())
    return h.hexdigest()


def test_no_endpoint_writes_to_disk(client):
    """Invariant 9 and D22: the API reads config and computes; it never writes a file."""
    before = _tree_hash()
    for path in ("/status", "/scenarios", "/overview", "/dispatch", "/recipes", "/planner/grid",
                 "/scenarios/reference_day", "/scenarios/delay_3h", "/scenarios/kva_tight"):
        assert client.get(path).status_code == 200
    assert replan(client, ("B01", 180)).status_code == 200
    assert replan(client, ("B01", 240)).status_code == 422
    assert plan(client, quote_rs=3_000_000).status_code == 200
    assert _tree_hash() == before


# ---------------------------------------------------------------- transport and environment (D33)
def test_large_responses_are_gzipped(client):
    r = client.get("/scenarios/reference_day", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
    assert int(r.headers["content-length"]) < 60_000                 # ~21 KB on the wire, not ~350 KB
    assert r.json()["scenario"]["id"] == "reference_day"              # the client decodes it transparently
    small = client.get("/status", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in small.headers                    # below minimum_size: sent plain


def test_installed_versions_match_the_lock():
    """requirements.lock pins what the tests passed on, so an upgrade cannot change behaviour mid-build."""
    from importlib.metadata import version
    pins = {}
    for line in (ROOT / "requirements.lock").read_text(encoding="utf-8").splitlines():
        if "==" in line and not line.startswith("#"):
            name, ver = line.strip().split("==")
            pins[name.lower()] = ver
    for package in ("fastapi", "starlette", "httpx", "pydantic", "uvicorn", "pulp", "pyyaml", "pytest"):
        assert package in pins, f"{package} is not pinned in requirements.lock"
        assert version(package) == pins[package], \
            f"{package} {version(package)} installed, lock says {pins[package]}: run uv pip install -r requirements.lock"


# ---------------------------------------------------------------- Phase 5: the planner verdict over the API (D36)
def test_plan_verdict_at_default_and_extreme_coal(client):
    d = plan(client).json()["decision"]
    assert d["verdict"]["state"] == "go_if_at_most" and d["flip_direction"] == "below"
    assert plan(client, coal_rs_per_kg=7).json()["decision"]["verdict"]["state"] == "not_yet"
    d12 = plan(client, coal_rs_per_kg=12).json()["decision"]
    assert d12["verdict"]["state"] == "go_if_at_most"
    assert d12["breakeven_capex_rs"]["value"] > d["breakeven_capex_rs"]["value"]


def test_plan_peak_with_a_quote_never_pays_back(client):
    d = plan(client, run_window="peak", quote_rs=3_000_000).json()["decision"]
    assert d["verdict"]["state"] == "not_yet" and d["verdict"]["reasons"] == ["window_dearer_than_coal"]
    assert d["payback_years"] is None and d["net_rs_per_year"]["value"] < 0
    assert d["flip_direction"] == "above"


def test_plan_quote_inside_and_above_breakeven(client):
    inside = plan(client, quote_rs=1_000_000).json()["decision"]
    assert inside["verdict"]["state"] == "go" and inside["payback_years"]["value"] < 4
    above = plan(client, quote_rs=9_000_000).json()["decision"]
    assert above["verdict"]["state"] == "go_if_at_most" and above["verdict"]["gap_rs"]["value"] > 0


def test_plan_parts_stay_separate(client):
    """Invariant 2 over the API: fuel saved, electricity added and demand charge are their own fields; net is what is left."""
    d = plan(client).json()["decision"]
    assert d["fuel_saved_gj_per_day"]["unit"] == "GJ/day" and d["electricity_added_kwh_per_day"]["unit"] == "kWh/day"
    assert (d["fuel_saved_rs_per_year"]["value"] - d["electricity_cost_rs_per_year"]["value"]
            - d["demand_charge_rs_per_year"]["value"]) == pytest.approx(d["net_rs_per_year"]["value"], abs=1)


def test_plan_pv_window_is_offered(client):
    d = plan(client, run_window="pv").json()
    assert d["decision"]["net_rs_per_year"]["value"] > 0 and "pv" in d["planner"]["window_cost_rs_per_gj"]
