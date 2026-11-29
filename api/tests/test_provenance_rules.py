"""Provenance rules over every API response (invariant 5, D31, D33, HANDOFF section 8).

1. A computed number whose source list names an `assumption` config key is never `measured` or `benchmark`.
2. A computed number is never `measured` or `benchmark` at all (web/lib/guard.ts rule, HANDOFF section 8).
3. `simulated` numbers carry a source; `benchmark` and `measured` numbers cite one; computed numbers list their keys,
   and every key must exist (a typo or a missing key would otherwise hide a wrong tag).
4. The tag follows D31 from the listed keys: measured only if all measured, benchmark only if all benchmark,
   simulated if any is simulated, estimated otherwise. (D31 is typed here from DECISIONS, not imported.)

The tag of every config key comes from the `ushma.config` loaders, i.e. from how config tags its inputs. Raw values
(a config value passed through unchanged, with its own tag and citation) are listed by location in RAW_PATHS; anything
else that carries a tag is computed.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from api_route_calls import api_client, api_responses, scenario_ids  # noqa: F401  (fixtures)
from ushma import config

PROVENANCES = ("measured", "simulated", "estimated", "benchmark", "assumption")
STRONG = ("measured", "benchmark")

# Where a Valued is a config value passed through unchanged (own tag, own citation), not a computed number.
RAW_PATHS: dict[str, str] = {
    "$.plant.inputs[*].value": "the assumption register: every plant input with its own tag and citation",
    "$.demand_charge": "the tariff's demand charge from config, read verbatim (Evidence caveat)",
    "$.tariff.wheeling_rs_per_kvah": "config/tariffs, read verbatim (D47)",
    "$.tariff.demand.rs_per_kva_month": "config/tariffs, read verbatim",
    "$.tariff.demand.billing_floor_frac": "config/tariffs billing rule, read verbatim (D47)",
    "$.tariff.demand.billing_days_per_month": "config/tariffs billing rule, read verbatim (D47)",
    "$.planner.demand.contract_demand_kva": "plant input (or a scenario what-if) read verbatim",
    "$.cleaning_cost": "config/health.yaml, read verbatim",
    "$.min_history_days": "config/detectors.yaml, read verbatim",
    "$.pinch.dt_min_k": "plant input read verbatim",
    "$.pinch.effluent_target_temp_c": "config/pinch.yaml, read verbatim",
    "$.pinch.placement.source_inlet_c": "config/pinch.yaml effluent target, read verbatim (D24 source)",
    "$.pinch.placement.sink_temp_c": "plant input read verbatim",
    "$.pinch.intensity.low_mj_per_kg": "published range from config/pinch.yaml",
    "$.pinch.intensity.high_mj_per_kg": "published range from config/pinch.yaml",
    "$.points[*].coal_rs_per_kg": "planner-grid axis value from config/scenarios.yaml",
    "$.points[*].payback_target_years": "planner-grid axis value from config/scenarios.yaml",
    "$.planner.payback_target_years": "the owner's target, an input (assumption)",
    "$.decision.quote_rs": "the user's quote, typed into the request",
    "$.batches[*].steps[*].fill_temp_c": "recipe value from config/recipes.yaml, read verbatim",
    "$.batches[*].steps[*].target_temp_c": "recipe value from config/recipes.yaml, read verbatim",
    "$.effluent[*].temp_c": "recipe drain temperature from config/recipes.yaml, read verbatim",
}
# Second exemption, by sibling rather than by path: a check `margin` whose sibling id is hp_temperature is the config
# limit itself (invariant 4), not a computed margin.

Resolver = Callable[[str], "str | None"]


# ---------------------------------------------------------------- the rules
def _normalise(path: str) -> str:
    import re
    return re.sub(r"\[\d+\]", "[*]", path)


def d31_tag(tags: list[str]) -> str:
    """D31, typed from DECISIONS.md: nothing is upgraded."""
    if all(t == "measured" for t in tags):
        return "measured"
    if all(t == "benchmark" for t in tags):
        return "benchmark"
    if any(t == "simulated" for t in tags):
        return "simulated"
    return "estimated"


def provenance_problems(payload: Any, resolve: Resolver, stats: dict[str, int] | None = None) -> list[str]:
    """'path: rule' for every rule a tagged number in `payload` breaks. `resolve(key)` is the tag of a config key,
    or None if the key does not exist. `stats` (optional) counts what was seen, so tests can prove they were not vacuous."""
    problems: list[str] = []
    seen = stats if stats is not None else {}

    def bump(name: str) -> None:
        seen[name] = seen.get(name, 0) + 1

    def check(x: dict, path: str, raw_sibling: bool) -> None:
        prov, source = x["provenance"], x["source"]
        raw = raw_sibling or _normalise(path) in RAW_PATHS
        bump("tagged")
        if prov not in PROVENANCES:
            problems.append(f"{path}: provenance {prov!r} is not one of the five tags")
            return
        bump(f"tag:{prov}")
        if prov in ("simulated", "estimated", "benchmark", "measured") and not source:
            problems.append(f"{path}: {prov} number has no source")
        if raw:
            bump("raw")
            return
        bump("computed")
        if not source:
            return                                              # already reported above for every tag except assumption
        keys = source.split(", ")
        tags = []
        for k in keys:
            t = resolve(k)
            if t is None:
                problems.append(f"{path}: source key {k!r} is not a config key")
            else:
                tags.append(t)
        if prov in STRONG:
            problems.append(f"{path}: computed number tagged {prov} (only config values may be measured or benchmark)")
        if "assumption" in tags:
            bump("computed_with_assumption_key")
            if prov in STRONG:
                problems.append(f"{path}: sources include an assumption key but the tag is {prov}")
        if any(k.startswith("scenarios.") for k in keys):
            bump("computed_with_scenario_override")
        if any(k.startswith("request.") for k in keys):
            bump("computed_with_request_key")
        if len(tags) == len(keys) and prov != d31_tag(tags):
            problems.append(f"{path}: tagged {prov} but D31 over its sources ({sorted(set(tags))}) gives {d31_tag(tags)}")

    def walk(x: Any, path: str, raw_sibling: bool = False) -> None:
        if isinstance(x, dict):
            if ("value" in x or "values" in x) and "provenance" in x:
                check(x, path, raw_sibling)
                return
            is_limit_check = x.get("id") == "hp_temperature"
            for k, v in x.items():
                walk(v, f"{path}.{k}", raw_sibling=is_limit_check and k == "margin")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")

    walk(payload, "$")
    return problems


def _collapse(by_route: dict[str, list[str]]) -> list[str]:
    seen: dict[str, tuple[int, str, str]] = {}
    for label, problems in by_route.items():
        for p in problems:
            path, _, rule = p.partition(": ")
            key = f"{_normalise(path)}: {rule}"
            n, route, first = seen.get(key, (0, label, path))
            seen[key] = (n + 1, route, first)
    return [f"{k}  [{n}x, e.g. {path} in {route}]" for k, (n, route, path) in sorted(seen.items())]


# ---------------------------------------------------------------- key -> tag, from the config loaders
@pytest.fixture(scope="module")
def resolve() -> Resolver:
    plant = config.load_plant()
    tariff = config.load_tariff(plant.tariff_id)
    batch_plan = config.load_batch_plan("batch_plan_reference")
    tags: dict[str, str] = {config.config_key(f): v.provenance for f, v in plant.inputs.items()
                            if f != "fuel_ef_t_per_gj"}
    tags[f"plant.emission_factors.{plant.fuel_type}_t_per_gj"] = plant.inputs["fuel_ef_t_per_gj"].provenance
    tags["plant.stage3_heat_pump.run_window"] = plant.hp_run_window_provenance
    tags["plant.machines"] = plant.machines_provenance
    tags["plant.electricity.base_load_shape"] = plant.base_load_shape_provenance
    tags[f"tariffs/{tariff.id}"] = tariff.provenance
    tags[f"tariffs/{tariff.id}.wheeling_rs_per_kvah"] = tariff.inputs["wheeling_rs_per_kvah"].provenance
    tags[f"tariffs/{tariff.id}.billing_demand"] = tariff.inputs["billing_floor_frac"].provenance
    tags[batch_plan.id] = batch_plan.provenance
    tags["recipes"] = config.recipes_provenance()
    # the committed final evaluation report (UI_SPEC §4.6): every figure in it comes from the simulator
    tags["eval/reports/final_evaluation_d47.json"] = "simulated"
    tags["health.cleaning_cost_rs"] = config.load_health_settings()["cleaning_cost_rs"].provenance
    tags["detectors.fouling.min_history_days"] = "assumption"
    tags["pinch.effluent_target_temp_c"] = config.load_pinch_settings()["effluent_target_temp_c"].provenance
    tags["plant.stage2_recovery.dt_min_k"] = plant.inputs["pinch_dt_min_k"].provenance
    scenario_tag = config.load_scenario_config()["provenance"]
    recipe_ids = set(config.load_recipes())

    def lookup(key: str) -> str | None:
        if key in tags:
            return tags[key]
        if key.startswith("request."):
            return "assumption"                                    # typed by the user (D31)
        if key.startswith("scenarios."):
            return scenario_tag
        if key.startswith("recipes."):
            return tags["recipes"] if key.split(".")[1] in recipe_ids else None
        return None
    return lookup


# ---------------------------------------------------------------- self-tests on hand-built payloads
def valued(prov: str, source: str | None, value: float = 1.0) -> dict:
    return {"value": value, "unit": "x", "provenance": prov, "source": source}


FAKE_TAGS = {"plant.a": "assumption", "plant.b": "benchmark", "plant.c": "benchmark", "plan": "simulated",
             "tariffs/t": "benchmark", "plant.e": "estimated"}


def fake_resolve(key: str) -> str | None:
    return FAKE_TAGS.get(key)


def test_self_test_a_clean_payload_passes():
    payload = {
        "plant": {"inputs": [{"field": "f", "key": "plant.b", "value": valued("benchmark", "CEA v22, GCV basis")},
                             {"field": "g", "key": "plant.a", "value": valued("assumption", None)}]},
        "x": valued("estimated", "plant.a, plant.b"),              # assumption + benchmark -> estimated
        "y": valued("simulated", "plan, plant.a"),
        "z": {"values": [1.0, 2.0], "unit": "kW", "provenance": "benchmark", "source": "plant.b, plant.c"},
        "checks": [{"id": "hp_temperature", "margin": valued("assumption", "hard limit, DECISIONS D5")}],
    }
    stats: dict[str, int] = {}
    problems = provenance_problems(payload, fake_resolve, stats)
    # z is computed from two benchmark keys: D31 allows benchmark, but the HANDOFF guard does not
    assert problems == ["$.z: computed number tagged benchmark (only config values may be measured or benchmark)"]
    assert stats["raw"] == 3 and stats["computed"] == 3


def test_self_test_an_assumption_key_with_a_benchmark_tag_fails():
    problems = provenance_problems({"n": valued("benchmark", "plant.a, plant.b")}, fake_resolve)
    assert "$.n: sources include an assumption key but the tag is benchmark" in problems


def test_self_test_a_computed_number_tagged_measured_fails():
    problems = provenance_problems({"n": valued("measured", "plant.e")}, fake_resolve)
    assert "$.n: computed number tagged measured (only config values may be measured or benchmark)" in problems
    problems = provenance_problems({"n": valued("benchmark", "plant.b")}, fake_resolve)
    assert any("computed number tagged benchmark" in p for p in problems)


def test_self_test_a_simulated_number_without_a_source_fails():
    for source in (None, ""):
        assert provenance_problems({"n": valued("simulated", source)}, fake_resolve) == [
            "$.n: simulated number has no source"]


def test_self_test_a_series_is_checked_like_a_valued():
    series = {"values": [1.0], "unit": "kW", "provenance": "simulated", "source": None}
    assert provenance_problems({"s": series}, fake_resolve) == ["$.s: simulated number has no source"]


def test_self_test_an_unknown_source_key_fails():
    problems = provenance_problems({"n": valued("estimated", "plant.e, plant.typo")}, fake_resolve)
    assert problems == ["$.n: source key 'plant.typo' is not a config key"]


def test_self_test_the_tag_must_follow_d31():
    assert provenance_problems({"n": valued("simulated", "plant.e")}, fake_resolve) == [
        "$.n: tagged simulated but D31 over its sources (['estimated']) gives estimated"]
    assert provenance_problems({"n": valued("estimated", "plan")}, fake_resolve) == [
        "$.n: tagged estimated but D31 over its sources (['simulated']) gives simulated"]


def test_self_test_unknown_tag_fails_and_raw_exemptions_are_narrow():
    assert provenance_problems({"n": valued("guess", "plant.e")}, fake_resolve) == [
        "$.n: provenance 'guess' is not one of the five tags"]
    # a measured value outside the listed raw locations is not exempt, even with a citation
    problems = provenance_problems({"other": {"inputs": [{"value": valued("measured", "lab report")}]}}, fake_resolve)
    assert any("computed number tagged measured" in p for p in problems)
    # only the hp_temperature check margin is exempt, not any other check's
    payload = {"checks": [{"id": "demand_met", "margin": valued("benchmark", "plant.b")}]}
    assert any("computed number tagged benchmark" in p for p in provenance_problems(payload, fake_resolve))


def test_d31_helper_matches_the_decision_text():
    assert d31_tag(["measured", "measured"]) == "measured"
    assert d31_tag(["benchmark", "benchmark"]) == "benchmark"
    assert d31_tag(["measured", "benchmark"]) == "estimated"          # nothing is upgraded
    assert d31_tag(["benchmark", "simulated", "assumption"]) == "simulated"
    assert d31_tag(["assumption", "assumption"]) == "estimated"


# ---------------------------------------------------------------- the key table itself
def test_resolver_knows_the_config_keys_and_the_assumptions(resolve):
    assert resolve("tariffs/msedcl_ht1") == "benchmark"                # the tariff is the benchmark input
    assert resolve("batch_plan_reference") == "simulated"
    assert resolve("recipes") == "assumption" and resolve("request.coal_rs_per_kg") == "assumption"
    assert resolve("plant.fuel.price_rs_per_kg") == "assumption"      # coal price: an assumption, 7-12 sensitivity
    assert resolve("scenarios.kva_tight.overrides.contract_kva") == "assumption"
    assert resolve("plant.no_such_key") is None and resolve("tariffs") is None and resolve("recipes.ghost.a.b") is None


# ---------------------------------------------------------------- the real API
def _run(api_responses, resolve):
    stats: dict[str, int] = {}
    by_route = {r.label: provenance_problems(r.json, resolve, stats) for r in api_responses}
    return {k: v for k, v in by_route.items() if v}, stats


def test_no_provenance_rule_is_broken_in_any_response(api_responses, resolve):
    failures, _ = _run(api_responses, resolve)
    assert not failures, "\n" + "\n".join(_collapse(failures))


def test_an_assumption_input_rules_out_measured_and_benchmark_in_every_response(api_responses, resolve):
    """Rule 1 alone, so a failure names this rule even if the other rules also fire."""
    failures, _ = _run(api_responses, resolve)
    bad = {k: [p for p in v if "assumption key" in p] for k, v in failures.items()}
    bad = {k: v for k, v in bad.items() if v}
    assert not bad, "\n" + "\n".join(_collapse(bad))


def test_no_computed_number_is_measured_or_benchmark_in_any_response(api_responses, resolve):
    failures, _ = _run(api_responses, resolve)
    bad = {k: [p for p in v if "computed number tagged" in p] for k, v in failures.items()}
    bad = {k: v for k, v in bad.items() if v}
    assert not bad, "\n" + "\n".join(_collapse(bad))


def test_every_simulated_number_in_every_response_has_a_source(api_responses, resolve):
    failures, _ = _run(api_responses, resolve)
    bad = {k: [p for p in v if "has no source" in p] for k, v in failures.items()}
    bad = {k: v for k, v in bad.items() if v}
    assert not bad, "\n" + "\n".join(_collapse(bad))


def test_the_rules_were_exercised_not_vacuous(api_responses, resolve):
    _, stats = _run(api_responses, resolve)
    assert stats["tagged"] > 3000 and stats["raw"] > 0 and stats["computed"] > 3000
    assert stats["computed_with_assumption_key"] > 0          # rule 1 had something to bite on
    assert stats.get("tag:simulated", 0) > 0 and stats.get("tag:estimated", 0) > 0
    assert stats.get("tag:assumption", 0) > 0 and stats.get("tag:benchmark", 0) > 0
    assert stats["computed_with_scenario_override"] > 0       # kva_tight / delay_3h responses were reached
    assert stats["computed_with_request_key"] > 0             # /plan responses were reached


def test_raw_locations_are_all_used_by_some_response(api_responses):
    """Keeps RAW_PATHS minimal: a raw location no response contains is a dead exemption."""
    def paths(x, path="$"):
        if isinstance(x, dict):
            if "provenance" in x and ("value" in x or "values" in x):
                yield _normalise(path)
                return
            for k, v in x.items():
                yield from paths(v, f"{path}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                yield from paths(v, f"{path}[{i}]")
    present = {p for r in api_responses for p in paths(r.json)}
    assert set(RAW_PATHS) - present == set()
