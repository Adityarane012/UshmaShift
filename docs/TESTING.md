# TESTING.md — layers, roles, the commit rule, and when a module is done

One developer writes the tests, the code and the detectors (D23). Tests are only worth something if they state what the module must do
*independently of how it does it*. We get that separation from **isolated agent contexts plus commit guards** (D41). It is **not independent
authorship**, and the write-up says so.

## 1. Test layers

| Layer | What it proves | Where | Status |
|---|---|---|---|
| Golden | Every SPEC §9 row, typed from the spec, never computed in the test | `engine/tests/test_golden.py` | ✔ exists |
| Plan validator | An independent checker of a dispatch plan: demand met every slot, throughput and recipes untouched, heat pump ≤ 90 °C, contract demand respected (invariants 2–4, SPEC §8), run over every `data/scenarios/*.json` | `engine/tests/validate_plan.py` + `test_validate_plan.py` | ✔ built (24 Nov), written without reading `dispatch.py`; runs on every plan in `data/scenarios/`. One strict `xfail` records an open decision (baseline (a) vs contract kVA in `contract_too_small`). The `checks` in `payloads.checks_section` are product output computed by the engine itself, so they are not independent |
| Property | Conservation laws hold on many generated inputs (`docs/PLAN.md` §1) | `engine/tests/` | ◐ seeded-`random` tests exist (for example `test_recipes.py`); `hypothesis` is installed (D41) with no tests yet |
| Metamorphic | A known change in input has a known effect (same demand under any tariff gives the same fuel plus heat-pump heat; a flat tariff has no time-shift value) | `engine/tests/test_dispatch.py` | ◐ two exist; more are for the spec-tester |
| Oracle | An independent implementation agrees | `reference/golden.py` parity in `engine/tests/test_reference_parity.py`; OpenPinch under `engine/tests/oracle/` is optional (D15) | ◐ parity ✔; OpenPinch not installed |
| API contract | Every number crossing the API is a `Valued` with a provenance tag; shapes match `api/schemas.py` | `api/tests/`, `engine/tests/test_payloads.py`, `web/lib/guard.ts` | ✔ exists |
| Scenario snapshot | Regenerating `data/scenarios/` is byte-identical to what is committed | `engine/tests/test_scenarios.py` | ✔ exists |
| End to end | The demo script click-through, API down, reduced motion, 360 px, keyboard only, axe | `web/tests/e2e/` (Playwright), `web/tests/unit/` (Vitest) | ✔ exists |
| Mutation | A deliberately broken line makes a test fail | manual only: break one line in a module, confirm a test fails, restore | ✘ **no tool installed.** A tool such as `mutmut` is a new dependency and needs approval and a `THIRD_PARTY.md` row |
| Repo guards | The role-separation rules in §3 hold | `engine/tests/test_repo_guards.py` | ✔ exists (D41) |
| Detector isolation | Detector code never touches the simulator or the evaluation seed (D40) | `engine/tests/test_detector_isolation.py` | ✘ written in Phase 6 session A |

## 2. Agent roles (`.claude/agents/`)

| Role | May read | May write | Never | Limit |
|---|---|---|---|---|
| `spec-tester` | SPEC, PLAN, `types.py`, signatures and docstrings of the module (via `python -m pydoc`), existing tests, config inputs | `engine/tests/`, `eval/` | read a module body; edit `engine/ushma/`, `reference/`, golden values; commit | stops when the SPEC lacks a rule |
| `implementer` | the module, its tests, SPEC, `types.py`, config | the one named file in `engine/ushma/` | edit `engine/tests/`, `reference/golden.py`, golden values; commit | **2 attempts**, then stops and summarises; reports a wrong-looking test instead of changing it |
| `reviewer` | everything in the repo | nothing (tools: Read, Grep, Glob) | edit anything; run code | reports HIGH / MEDIUM / LOW with `file:line` and a SPEC-rule coverage table |
| `evaluator` | commands' outputs, reports | `eval/reports/` only | read or edit detector or injector source; print the evaluation seed; commit | stops if the command or the freeze tag is missing |

**What is enforced and what is not.** The reviewer cannot edit because it has no edit tools. Every other limit (paths, "do not read the body",
"do not edit tests") is an instruction in the agent's file, not a technical lock; the agent could break it. The technical checks are the commit
guards in §3 and `test_detector_isolation.py`. The guards see only the last commit and the working tree, so a deliberate, committed edit of
`reference/golden.py` is not caught by them; the reviewer and the rules above are the second line.

## 3. Commit rule (D41)
- **Tests and implementation are committed separately.** No commit touches both `engine/ushma/` and `engine/tests/`.
- Order for a module: spec-tester writes tests → **commit the tests** (they may fail: the module is not written yet; this stays on the branch) →
  implementer makes them pass → **commit the implementation** → reviewer → fixes in their own commits → merge to `main` only when green.
- Agents never commit. The main session commits and keeps the rule.
- `test_repo_guards.py` fails if: the last commit touches both directories; `reference/golden.py` differs from the committed version; or a number
  in `engine/tests/test_golden.py` was changed or removed by the last commit (a new row only adds numbers, so it passes).
- The guard reads the **last commit**, so run `pytest` again right after committing. A mixed commit is fixed by splitting it before anything else
  is committed on top. There is no bypass.

## 4. Definition of done for a module
1. Tests green: `pytest -q`, including `test_golden.py` and `test_repo_guards.py`.
2. The plan validator passes on every scenario (`engine/tests/test_validate_plan.py`).
3. The reviewer reports **no HIGH findings**.
4. **Every rule in the module's SPEC section has a test**: the reviewer's coverage table has no `NONE` for a rule that affects a result.
The unit definition of done in `docs/PLAN.md` §1 (config tagged, docstring with equation, SPEC and DECISIONS updated) still applies.

## 5. Detector modules
`boiler.py` and `health.py` follow the D40 protocol on top of everything here: SPEC §7 and §7a only, no simulator internals, dev seed only, evaluation
seed generated after the `detectors-frozen-v2` tag. The reviewer's report for them must not describe how faults are injected.

## 6. Commands
```powershell
pytest -q                                    # engine + API, includes the guards
pytest engine/tests/test_repo_guards.py -q   # just the guards
python -m pydoc ushma.<module>               # signature and docstrings without bodies (what the spec-tester reads)
cd web ; npm test ; npm run e2e              # UI layers
```
