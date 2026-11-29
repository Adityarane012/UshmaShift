"""Invariant 5 over the whole API: every number in every response is a Valued / ValuedSeries with one of the five
provenance tags, or sits on the short allow-list below. Written independently of `payloads.untagged_numbers`
and of `web/lib/guard.ts` (it does not call either), so a bug in one checker does not hide in the other.

Routes come from the app (see api_route_calls.py), not from a list in this file: a new route with no entry in the call
table fails `test_every_route_has_a_call`. A bare number fails with the route and the JSON path.
"""
from __future__ import annotations

import math
import re
from typing import Any

from api_route_calls import (api_client, api_responses, declared_routes, scenario_ids,  # noqa: F401  (fixtures)
                             tabled_routes)

PROVENANCES = frozenset({"measured", "simulated", "estimated", "benchmark", "assumption"})

# ---------------------------------------------------------------------------------------------------------------
# THE ALLOW-LIST. A bare number is allowed only where its normalised JSON path ([3] -> [*]) is an exact key here.
# No suffix rule and no wildcards beyond [*]: a new `*_min` field, or any new number, fails until someone adds a
# line with a reason. Every entry must be hit by at least one real response (test_allow_list_has_no_dead_entries).
# ---------------------------------------------------------------------------------------------------------------
ALLOW: dict[str, str] = {
    "$.schema_version": "payload version integer (D32)",
    "$.demand.slot_minutes": "grid step of the 96-slot day, a structural constant (D32)",
    "$.events[*].start_min": "minute marker of a detected event, a position (Health)",
    "$.events[*].end_min": "minute marker of a detected event, a position (Health)",
    "$.stack_daily[*].seq": "day ordinal of the simulated month, a position (Health)",
    "$.forecasts[*].seq": "as-of day ordinal, a position (Health)",
    "$.day_strip.days[*].seq": "day ordinal within the evaluated month, a position (Evidence day strip)",
    "$.effluent[*].slot": "slot index into the 96-slot day, a position (D32)",
    "$.disruption.diff.changed_slots[*]": "slot indices of the changed plan, positions not quantities (D32)",
    "$.batches[*].steps[*].seq": "step ordinal within a recipe (D32)",
    "$.overview.actions[*].rank": "ordinal of the action in the ranked list (D32)",
    "$.batches[*].start_min": "minute-of-day marker, a clock position (D32)",
    "$.batches[*].end_min": "minute-of-day marker, a clock position (D32)",
    "$.batches[*].steps[*].heat_start_min": "minute-of-day marker, a clock position (D32)",
    "$.tariff.windows[*].start_min": "minute-of-day marker of a tariff window edge (D32)",
    "$.tariff.windows[*].end_min": "minute-of-day marker of a tariff window edge (D32)",
    "$.tariff.demand.md_start_min": "minute-of-day marker: demand is counted from here (D47)",
    "$.tariff.demand.md_end_min": "minute-of-day marker: demand is counted until here (D47)",
}

_INDEX = re.compile(r"\[\d+\]")
_VALUED_KEYS = frozenset({"value", "unit", "provenance", "source"})
_SERIES_KEYS = frozenset({"values", "unit", "provenance", "source"})
_TAG_HINT = frozenset({"unit", "provenance", "source"})


def normalise(path: str) -> str:
    return _INDEX.sub("[*]", path)


def is_number(x: Any) -> bool:
    """int or float but not bool (bool is an int subclass in Python)."""
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check_payload(node: Any, allow: dict[str, str] = ALLOW) -> tuple[list[str], set[str], int]:
    """Walk one JSON value. Returns (problems, allow-list patterns that were used, tagged leaves seen).

    A problem is 'JSON path: reason'. A dict is a tagged number if it has `value` or `values` together with any of
    unit/provenance/source; it must then be exactly {value|values, unit, provenance, source} with a valid tag.
    Any other number (int or float, not bool) is bare and must be on the allow-list.
    """
    problems: list[str] = []
    used: set[str] = set()
    tagged = 0

    def walk(x: Any, path: str) -> None:
        nonlocal tagged
        if isinstance(x, dict):
            keys = set(x)
            if ("value" in keys or "values" in keys) and keys & _TAG_HINT:
                tagged += 1
                single = "value" in keys
                if keys != (_VALUED_KEYS if single else _SERIES_KEYS):
                    problems.append(f"{path}: tagged number has keys {sorted(keys)}, "
                                    f"want {sorted(_VALUED_KEYS if single else _SERIES_KEYS)}")
                    return
                if x["provenance"] not in PROVENANCES:
                    problems.append(f"{path}.provenance: {x['provenance']!r} is not one of {sorted(PROVENANCES)}")
                if not isinstance(x["unit"], str) or not x["unit"]:
                    problems.append(f"{path}.unit: must be a non-empty string, got {x['unit']!r}")
                if x["source"] is not None and not isinstance(x["source"], str):
                    problems.append(f"{path}.source: must be a string or null, got {x['source']!r}")
                numbers = [x["value"]] if single else x["values"]
                if not single and not isinstance(numbers, list):
                    problems.append(f"{path}.values: must be a list, got {type(numbers).__name__}")
                    return
                for i, n in enumerate(numbers):
                    if not is_number(n) or not math.isfinite(n):
                        where = f"{path}.value" if single else f"{path}.values[{i}]"
                        problems.append(f"{where}: must be a finite number, got {n!r}")
                return
            for k, v in x.items():
                walk(v, f"{path}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")
        elif is_number(x):
            pattern = normalise(path)
            if pattern in allow:
                used.add(pattern)
            else:
                problems.append(f"{path}: bare number {x!r} (not in a Valued, not on the allow-list)")

    walk(node, "$")
    return problems, used, tagged


def _collapse(route_problems: dict[str, list[str]]) -> list[str]:
    """One line per (path pattern, reason shape) with a count and the first route, so a message stays readable."""
    seen: dict[str, tuple[int, str, str]] = {}
    for label, problems in route_problems.items():
        for p in problems:
            path, _, reason = p.partition(": ")
            key = f"{normalise(path)}: {reason}"
            n, first_route, first_path = seen.get(key, (0, label, path))
            seen[key] = (n + 1, first_route, first_path)
    return [f"{k}  [{n}x, e.g. {path} in {route}]" for k, (n, route, path) in sorted(seen.items())]


# ---------------------------------------------------------------- the walker itself (self-tests)
GOOD = {"value": 1.5, "unit": "GJ/day", "provenance": "simulated", "source": "batch_plan_reference"}


def test_walker_passes_a_valid_valued_series_and_allowed_structural_numbers():
    series = {"values": [1.0, 2], "unit": "kW_th", "provenance": "estimated", "source": None}
    doc = {"schema_version": 1, "a": GOOD, "s": series, "m": {"x": [GOOD, GOOD]}, "flag": True, "name": "B01",
           "effluent": [{"slot": 3, "temp_c": GOOD}]}
    problems, used, tagged = check_payload(doc)
    assert problems == []
    assert used == {"$.schema_version", "$.effluent[*].slot"} and tagged == 5


def test_walker_fails_on_a_bare_number_and_names_the_path():
    problems, _, _ = check_payload({"totals": {"fuel_gj_per_day": 3.2, "ok": GOOD}, "rows": [GOOD, 7]})
    assert len(problems) == 2
    assert problems[0].startswith("$.totals.fuel_gj_per_day: bare number 3.2")
    assert problems[1].startswith("$.rows[1]: bare number 7")


def test_walker_fails_on_every_bad_provenance_tag():
    for bad in ("Measured", "forecast", "", None, 3, "estimate"):
        problems, _, _ = check_payload({"x": {**GOOD, "provenance": bad}})
        assert len(problems) == 1 and problems[0].startswith("$.x.provenance"), (bad, problems)
    series_bad = {"values": [1.0], "unit": "kW_th", "provenance": "guess", "source": "s"}
    assert check_payload({"s": series_bad})[0][0].startswith("$.s.provenance")


def test_walker_fails_on_a_malformed_tagged_number():
    cases = {
        "missing source key": {k: v for k, v in GOOD.items() if k != "source"},
        "missing unit": {k: v for k, v in GOOD.items() if k != "unit"},
        "extra key": {**GOOD, "note": "hi"},
        "string value": {**GOOD, "value": "1.5"},
        "bool value": {**GOOD, "value": True},
        "empty unit": {**GOOD, "unit": ""},
        "non-finite value": {**GOOD, "value": float("inf")},
        "value with no tag at all": {"value": 4.0},
    }
    for name, bad in cases.items():
        problems, _, _ = check_payload({"x": bad})
        assert problems, name
    series = {"values": [1.0, "2", 3.0], "unit": "kW_th", "provenance": "estimated", "source": "s"}
    assert check_payload({"s": series})[0] == ["$.s.values[1]: must be a finite number, got '2'"]


def test_walker_does_not_treat_a_look_alike_key_as_structural():
    """No suffix rule: a new *_min or *_slot field is a bare number until someone adds an allow-list line."""
    problems, _, _ = check_payload({"warmup_min": 5, "batch_slot": 2, "start_min": 4})
    assert [p.split(":")[0] for p in problems] == ["$.warmup_min", "$.batch_slot", "$.start_min"]


def test_walker_allow_list_matches_the_full_path_only():
    assert check_payload({"batches": [{"start_min": 30.5}]})[0] == []
    problems, _, _ = check_payload({"other": [{"start_min": 30.5}]})
    assert problems and problems[0].startswith("$.other[0].start_min")
    problems, _, _ = check_payload({"batches": [{"start_min": True, "end_min": [1]}]})
    assert [p.split(":")[0] for p in problems] == ["$.batches[0].end_min[0]"]       # list under an allowed key is not allowed


def test_allow_list_entries_are_exact_paths_with_a_reason():
    for pattern, reason in ALLOW.items():
        assert pattern.startswith("$.") and "*" not in pattern.replace("[*]", "") and reason.strip(), pattern


# ---------------------------------------------------------------- the real API
def test_every_route_has_a_call(declared_routes, tabled_routes):
    """A new route must be added to api_route_calls.call_table; it is never skipped silently."""
    assert declared_routes - tabled_routes == set(), "routes with no call in api_route_calls.call_table"
    assert tabled_routes - declared_routes == set(), "call_table names a route the app does not serve"
    assert {("GET", "/status"), ("POST", "/plan"), ("POST", "/dispatch/replan")} <= declared_routes


def test_every_call_answers_200(api_responses):
    bad = [f"{r.label} -> {r.status}" for r in api_responses if r.status != 200]
    assert bad == []


def test_every_route_is_covered_by_a_response(api_responses, declared_routes):
    assert {(r.method, r.template) for r in api_responses} == declared_routes


def test_every_scenario_is_requested_on_every_scenario_route(api_responses, scenario_ids):
    assert len(scenario_ids) >= 4
    for template in ("/scenarios/{scenario_id}", "/overview", "/dispatch", "/recipes", "/dispatch/replan"):
        calls = [r.label for r in api_responses if r.template == template]
        for sid in scenario_ids:
            assert any(sid in label for label in calls), f"{template} was never called for scenario {sid}"


def test_no_bare_numbers_or_bad_tags_in_any_response(api_responses):
    """Invariant 5. Every failure is 'route: JSON path: reason'; fix the schema or payload, do not widen ALLOW."""
    failures = {r.label: check_payload(r.json)[0] for r in api_responses}
    failures = {k: v for k, v in failures.items() if v}
    assert not failures, "\n" + "\n".join(_collapse(failures))


def test_allow_list_has_no_dead_entries(api_responses):
    """Keeps the allow-list as small as the real responses allow: an entry nothing uses must be deleted."""
    used: set[str] = set()
    for r in api_responses:
        used |= check_payload(r.json)[1]
    assert set(ALLOW) - used == set(), "allow-list entries that no response uses"


def test_the_walk_is_not_vacuous(api_responses):
    """If the walker silently saw nothing, every other test would pass. The reference scenario alone has hundreds."""
    tagged = {r.label: check_payload(r.json)[2] for r in api_responses}
    assert tagged["GET /scenarios/reference_day"] > 500
    assert sum(tagged.values()) > 3000
    for label in ("GET /dispatch", "GET /overview", "GET /recipes", "GET /planner/grid"):
        assert tagged[label] > 0, label
    assert any(n > 0 for label, n in tagged.items() if label.startswith("POST /plan"))
    assert any(n > 0 for label, n in tagged.items() if label.startswith("POST /dispatch/replan"))


def test_series_in_responses_have_one_value_per_quarter_hour_slot(api_responses):
    """Contract detail the walker relies on: a ValuedSeries is one quantity over the 96-slot day."""
    def series(x, path="$"):
        if isinstance(x, dict):
            if "values" in x and "unit" in x:
                yield path, x
            else:
                for k, v in x.items():
                    yield from series(v, f"{path}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                yield from series(v, f"{path}[{i}]")
    r = next(r for r in api_responses if r.label == "GET /scenarios/reference_day")
    found = list(series(r.json))
    assert found
    assert [p for p, s in found if len(s["values"]) != 96] == []


DURATION_PATHS = ("$.batches[*].steps[*].heat_min", "$.batches[*].steps[*].hold_min",
                  "$.batches[*].steps[*].drain_min", "$.disruption.delays[*].delay_min")


def test_the_four_duration_fields_are_simulated_valued_in_minutes(api_responses):
    """heat_min, hold_min, drain_min and delay_min carry a provenance tag (decision of 24 Nov); they are no longer
    on the allow-list, so a bare one would already fail test_no_bare_numbers_or_bad_tags_in_any_response."""
    assert not [p for p in ALLOW if p.endswith(("heat_min", "hold_min", "drain_min", "delay_min"))]
    seen: dict[str, int] = {}

    def walk(x: Any, path: str = "$") -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                sub = f"{path}.{k}"
                if normalise(sub) in DURATION_PATHS:
                    seen[normalise(sub)] = seen.get(normalise(sub), 0) + 1
                    assert set(v) == _VALUED_KEYS, sub
                    assert (v["unit"], v["provenance"]) == ("min", "simulated") and v["source"], sub
                walk(v, sub)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")
    for r in api_responses:
        walk(r.json)
    assert set(seen) == set(DURATION_PATHS), "every duration path must appear in some response"
