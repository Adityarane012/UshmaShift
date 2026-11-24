"""The engine's sentences that hold numbers also come as parts (invariant 5, D44), and the parts say what the sentence says.

dispatch.py owns the wording of `message`, `warnings` and `binding`; payloads.sentence_parts rebuilds each one from the plan's
fields, so the UI can print every number through Valued without parsing a string. This file is the drift alarm: if the wording
or a rule in dispatch.py changes and the parts no longer spell the same sentence, a sentence silently loses its parts, and
these tests fail.
"""
import json
import re
from pathlib import Path

import pytest

from ushma import dispatch, payloads
from ushma.types import Valued

SCENARIOS = Path(__file__).resolve().parents[2] / "data" / "scenarios"
NAMES = ("reference_day", "delay_3h", "kva_tight", "contract_too_small")
CLOCK = re.compile(r"^\d{2}:\d{2}$")
VALUED_KEYS = {"value", "unit", "provenance", "source"}
PROVENANCES = {"measured", "simulated", "estimated", "benchmark", "assumption"}


def has_number(sentence: str) -> bool:
    return any(c.isdigit() for c in sentence)


def assert_well_formed(parts):
    assert parts, "empty parts"
    for p in parts:
        assert set(p) == {"text", "clock", "quantity"}
        assert [p["text"] is not None, p["clock"] is not None, p["quantity"] is not None].count(True) == 1, p
        if p["clock"] is not None:
            assert CLOCK.match(p["clock"]), p
        if p["quantity"] is not None:
            assert set(p["quantity"]) == VALUED_KEYS and p["quantity"]["provenance"] in PROVENANCES, p
        if p["text"] is not None:
            assert not has_number(p["text"]), f"a number left in plain text: {p['text']!r}"


def plan_sentences(plan: dict):
    """(label, sentence, parts) for the plan's message and each check's message."""
    yield "message", plan["message"], plan["message_parts"]
    for c in plan["checks"]:
        yield f"check {c['id']}", c["message"], plan["check_parts"].get(c["id"])


def every_plan(payload: dict):
    d = payload["dispatch"]
    yield "plan", d["plan"]
    for name, b in d["baselines"].items():
        yield f"baseline {name}", b


def check_plan(label: str, plan: dict):
    assert set(plan["check_parts"]) <= {c["id"] for c in plan["checks"]}
    for what, sentence, parts in plan_sentences(plan):
        if not has_number(sentence):
            assert parts is None, f"{label} {what}: parts for a sentence with no number"
            continue
        assert parts is not None, f"{label} {what}: no parts for {sentence!r}"
        assert_well_formed(parts)
        assert payloads.parts_text(parts) == sentence, f"{label} {what}"


@pytest.mark.parametrize("name", NAMES)
def test_every_numbered_sentence_in_the_committed_scenarios_has_matching_parts(name):
    payload = json.loads((SCENARIOS / f"{name}.json").read_text(encoding="utf-8"))
    seen = 0
    for label, plan in every_plan(payload):
        check_plan(label, plan)
        seen += sum(has_number(s) for _, s, _ in plan_sentences(plan))
    if name in ("reference_day", "contract_too_small"):
        assert seen > 0                       # the walk is looking at real sentences


def test_the_infeasible_sentence_is_rebuilt_from_the_plan_and_each_clock_time_stands_alone():
    payload = json.loads((SCENARIOS / "contract_too_small.json").read_text(encoding="utf-8"))
    plan = payload["dispatch"]["plan"]
    assert plan["status"] == "infeasible" and plan["message_parts"]
    quantities = [p["quantity"] for p in plan["message_parts"] if p["quantity"]]
    assert [q["unit"] for q in quantities] == ["kVA", "slots"]
    assert quantities[0]["value"] == 10 and quantities[0]["provenance"] == "estimated"     # the what-if's contract; D31: derived from an assumption
    assert quantities[1]["value"] == 96
    assert [p["clock"] for p in plan["message_parts"] if p["clock"]] == ["00:00", "24:00"]
    assert plan["check_parts"]["feasible"] == plan["message_parts"]


@pytest.fixture(scope="module")
def solve(plant, tariff, recipe_book, ref_plan):
    """(tagger, plans, DispatchInput) for the reference day with some plant inputs overridden."""
    def run(**overrides):
        ov = {f: (Valued(v, plant.inputs[f].unit, "assumption", "test"), f"test.{f}") for f, v in overrides.items()}
        p = payloads.apply_overrides(plant, ov)
        t = payloads.Tagger(p, tariff, recipes_provenance="assumption", batch_plan=ref_plan, overrides=ov)
        _, inp, plans = payloads.solve_day(p, tariff, recipe_book, ref_plan.batches, "annual_average")
        return t, plans, inp
    return run


def sentence_with(plans, t, inp, start):
    for plan in plans:
        section = payloads.plan_section(t, plan, inp=inp)
        for what, sentence, parts in plan_sentences(section):
            if sentence.startswith(start):
                return sentence, parts
    raise AssertionError(f"no sentence starting {start!r}")


@pytest.mark.parametrize("override, start", [
    ({"boiler_rated_kw_th": 100.0}, "Demand above boiler rating in"),
    ({"boiler_rated_kw_th": 5000.0}, "Boiler below"),
    ({"contract_kva": 200.0}, "Contract demand ("),
])
def test_the_other_warnings_and_limits_are_rebuilt_too(solve, override, start):
    t, plans, inp = solve(**override)
    sentence, parts = sentence_with(plans, t, inp, start)
    assert parts is not None, sentence
    assert_well_formed(parts)
    assert payloads.parts_text(parts) == sentence


def test_a_solver_fallback_message_has_parts(solve, monkeypatch):
    monkeypatch.setattr(dispatch, "_solve_lp", lambda inp, time_limit_s: None)
    t, plans, inp = solve()
    assert plans[0].status == "fallback"
    section = payloads.plan_section(t, plans[0], inp=inp)
    assert has_number(section["message"]) and section["message_parts"] is not None
    assert payloads.parts_text(section["message_parts"]) == section["message"]
    assert section["check_parts"]["fallback"] == section["message_parts"]


def test_a_sentence_the_engine_changed_loses_its_parts_instead_of_showing_wrong_ones(solve):
    t, plans, inp = solve()
    plan = plans[0]
    assert payloads.plan_section(t, plan, inp=inp)["check_parts"]            # the engine's own wording keeps its parts
    reworded = type(plan)(**{**plan.__dict__, "binding": ("Heat pump at about 645 kW_th in 59 slots",)})
    section = payloads.plan_section(t, reworded, inp=inp)
    assert "binding_1" not in section["check_parts"]
