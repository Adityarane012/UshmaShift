"""Scenario snapshots: regenerating data/scenarios/ gives the committed files, to a numeric tolerance, with a readable
report of the JSON paths that changed. test_scenarios.py already checks equality of the parsed JSON; this test is
tolerance-based (so solver noise below 1e-6 relative is not a failure) and says *where* a change is.

If this fails after an intended engine change: python -m ushma.scenarios build, review the diff, commit the JSON.
Regeneration goes into a temp folder; the committed folder is hashed before and after to prove it is untouched.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from ushma import scenarios

COMMITTED = Path(__file__).resolve().parents[2] / "data" / "scenarios"

REL_TOL = 1e-6
# Absolute floor, used only when an expected value is at or near zero (where a relative test is meaningless). Payload
# numbers are stored to 9 significant digits (payloads.num), and test_scenarios.py already proves the build is
# deterministic, so the floor only has to absorb storage-level noise around zero. 1e-9 is that scale; it is far below
# any quantity the product reports (kW, kWh, GJ, rupees), so a real 0 -> 0.1 GJ change is still reported (self-tested).
ABS_FLOOR = 1e-9
MAX_LINES = 40


# ---------------------------------------------------------------- the diff
def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _kind(x: Any) -> str:
    if x is None:
        return "null"
    if isinstance(x, bool):
        return "bool"
    if _is_number(x):
        return "number"
    return {dict: "object", list: "array", str: "string"}.get(type(x), type(x).__name__)


def diff_json(committed: Any, regenerated: Any, path: str = "$", *, rel_tol: float = REL_TOL,
              abs_tol: float = ABS_FLOOR) -> Iterator[tuple[str, Any, Any]]:
    """Yield (path, committed value, regenerated value) for every difference.

    Numbers differ only outside math.isclose(rel_tol, abs_tol). Bools are compared exactly (True is not 1). A type
    change is reported once, without recursing. A missing key shows '<missing>'; a list of another length reports
    its length and then compares the common prefix.
    """
    missing = "<missing>"
    if _kind(committed) != _kind(regenerated):
        yield path, committed, regenerated
    elif isinstance(committed, dict):
        for k in sorted(set(committed) | set(regenerated)):
            if k not in regenerated:
                yield f"{path}.{k}", committed[k], missing
            elif k not in committed:
                yield f"{path}.{k}", missing, regenerated[k]
            else:
                yield from diff_json(committed[k], regenerated[k], f"{path}.{k}", rel_tol=rel_tol, abs_tol=abs_tol)
    elif isinstance(committed, list):
        if len(committed) != len(regenerated):
            yield f"{path}.length", len(committed), len(regenerated)
        for i, (a, b) in enumerate(zip(committed, regenerated)):
            yield from diff_json(a, b, f"{path}[{i}]", rel_tol=rel_tol, abs_tol=abs_tol)
    elif _is_number(committed):
        if not math.isclose(committed, regenerated, rel_tol=rel_tol, abs_tol=abs_tol):
            yield path, committed, regenerated
    elif committed != regenerated:
        yield path, committed, regenerated


def format_diff(name: str, diffs: list[tuple[str, Any, Any]], limit: int = MAX_LINES) -> str:
    """Readable report: one line per changed path, capped, never the whole file."""
    def short(v: Any) -> str:
        if isinstance(v, str):
            s = v if v == "<missing>" else repr(v)
        else:
            s = json.dumps(v, ensure_ascii=False)
        return s if len(s) <= 60 else s[:57] + "..."
    lines = [f"{name}: {len(diffs)} changed path(s)"]
    lines += [f"  {p}: committed {short(a)} -> regenerated {short(b)}" for p, a, b in diffs[:limit]]
    if len(diffs) > limit:
        lines.append(f"  ... and {len(diffs) - limit} more")
    return "\n".join(lines)


def count_numbers(x: Any) -> int:
    if isinstance(x, dict):
        return sum(count_numbers(v) for v in x.values())
    if isinstance(x, list):
        return sum(count_numbers(v) for v in x)
    return 1 if _is_number(x) else 0


# ---------------------------------------------------------------- self-tests of the diff and the printer
def test_diff_ignores_change_within_tolerance_and_reports_outside_it():
    a = {"x": 1000.0, "y": 1000.0, "z": 0.0, "n": 5}
    b = {"x": 1000.0 * (1 + 5e-7), "y": 1000.0 * (1 + 2e-6), "z": 5e-10, "n": 5.0}
    assert list(diff_json(a, b)) == [("$.y", 1000.0, 1000.0 * (1 + 2e-6))]


def test_diff_floor_is_small_enough_to_see_real_quantities_appear():
    assert list(diff_json({"gj": 0.0}, {"gj": 0.1})) == [("$.gj", 0.0, 0.1)]
    assert list(diff_json({"gj": 0.0}, {"gj": 2e-9})) == [("$.gj", 0.0, 2e-9)]


def test_diff_reports_added_removed_keys_length_and_type_changes():
    a = {"keep": 1, "gone": 2, "rows": [1, 2, 3], "t": {"v": 1}, "s": "a"}
    b = {"keep": 1, "new": 9, "rows": [1, 2], "t": None, "s": "b"}
    got = {p: (x, y) for p, x, y in diff_json(a, b)}
    assert got == {"$.gone": (2, "<missing>"), "$.new": ("<missing>", 9), "$.rows.length": (3, 2),
                   "$.t": ({"v": 1}, None), "$.s": ("a", "b")}


def test_diff_compares_bools_exactly_and_recurses_into_lists():
    assert list(diff_json({"b": True}, {"b": 1})) == [("$.b", True, 1)]
    assert list(diff_json({"b": 1}, {"b": True})) == [("$.b", 1, True)]
    assert list(diff_json({"b": True}, {"b": False})) == [("$.b", True, False)]
    assert list(diff_json({"b": True}, {"b": True})) == []
    deep = {"a": [{"v": 1.0}, {"v": 2.0}]}
    assert list(diff_json(deep, {"a": [{"v": 1.0}, {"v": 3.0}]})) == [("$.a[1].v", 2.0, 3.0)]
    assert list(diff_json(deep, deep)) == []


def test_printer_names_paths_and_values_and_caps_the_output():
    diffs = list(diff_json({"a": {"b": [1.0, 2.0]}, "c": "old"}, {"a": {"b": [1.0, 9.0]}, "c": "new"}))
    text = format_diff("demo.json", diffs)
    assert text.splitlines()[0] == "demo.json: 2 changed path(s)"
    assert "  $.a.b[1]: committed 2.0 -> regenerated 9.0" in text
    assert "  $.c: committed 'old' -> regenerated 'new'" in text
    big = [(f"$.v[{i}]", i, i + 1) for i in range(100)]
    capped = format_diff("big.json", big).splitlines()
    assert len(capped) == 1 + MAX_LINES + 1 and capped[-1] == "  ... and 60 more"
    long = format_diff("l.json", [("$.s", "x" * 500, "y")])
    assert len(long) < 200 and "..." in long                       # a long value never dumps the file
    assert "<missing>" in format_diff("m.json", [("$.k", 1, "<missing>")])


# ---------------------------------------------------------------- the snapshot
def _tree_hash(folder: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            h.update(path.relative_to(folder).as_posix().encode())
            h.update(path.read_bytes())
    return h.hexdigest()


@pytest.fixture(scope="module")
def regenerated(tmp_path_factory) -> dict[str, Any]:
    """Regenerate into a temp folder with the public builder. Returns {file name: parsed JSON}."""
    before = _tree_hash(COMMITTED)
    target = tmp_path_factory.mktemp("regenerated_scenarios")
    written = scenarios.build(target)
    assert _tree_hash(COMMITTED) == before, "regenerating touched the committed data/scenarios folder"
    assert target.resolve() != COMMITTED.resolve()
    assert set(written) == {p.name for p in target.iterdir()}
    return {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(target.glob("*.json"))}


@pytest.fixture(scope="module")
def committed() -> dict[str, Any]:
    return {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(COMMITTED.glob("*.json"))}


def test_regeneration_leaves_the_committed_folder_untouched(regenerated):
    """The fixture asserts it; this names the guarantee. Also runs the fixture when only this test is selected."""
    assert regenerated


def test_the_committed_and_regenerated_file_sets_are_the_same(committed, regenerated):
    assert set(committed) - set(regenerated) == set(), "committed files the builder no longer produces (delete them)"
    assert set(regenerated) - set(committed) == set(), "files the builder produces that are not committed (run build)"
    assert committed, "no committed scenario files found"


def test_committed_snapshots_equal_regenerated_within_tolerance(committed, regenerated):
    reports = []
    for name in sorted(set(committed) & set(regenerated)):
        diffs = list(diff_json(committed[name], regenerated[name]))
        if diffs:
            reports.append(format_diff(name, diffs))
    assert not reports, ("scenario snapshots are stale; run `python -m ushma.scenarios build`, review, commit\n"
                         + "\n".join(reports))


def test_the_comparison_is_not_vacuous(committed, regenerated):
    """Hundreds of numbers are compared in each file; a diff that saw nothing would always pass."""
    for name in ("reference_day.json", "delay_3h.json", "kva_tight.json", "contract_too_small.json"):
        assert count_numbers(committed[name]) > 1000, name
        assert count_numbers(regenerated[name]) == count_numbers(committed[name]), name
    assert count_numbers(committed["planner_grid.json"]) > 500
