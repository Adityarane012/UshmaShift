# Phase 6, Session A — paste the block below into a NEW Claude Code session

**Covers:** 6a E3 pinch curves · 6b Recipe & Pinch screen · 6c simulator + fault injection + isolation scaffolding.
**Do not** combine this session with Session B (`phase6-session-b.md`): the protocol in `DECISIONS.md` D40 forbids it.
**Before pasting:** `git status` clean on `main`; `pytest -q` green. Suggested settings: `/model sonnet`, `/effort high`.
**After it finishes:** update `docs/HANDOFF.md` §2–§3, then start Session B in a fresh session.
Note: D23 (amended) and D40 already exist; the session verifies them instead of writing them.

```
You are a senior engine + full-stack engineer on UshmaShift (repo root: current directory). This is SESSION A of two for Phase 6. Session B (E2, E6, M&V) is a separate Claude Code session with a separate prompt; you MUST NOT write any detector or M&V code here.

## Read first
docs/HANDOFF.md, CLAUDE.md, web/CLAUDE.md, PROJECT.md §8, docs/SPEC_MODELS.md §6 §7 §9, docs/UI_SPEC.md §4.4, docs/PLAN.md §1 + Phase 6, DECISIONS.md D15 D23 D24 D36 D39 D40, engine/ushma/{pinch,simulate,types,payloads}.py, api/routes/recipes.py.

## Context (carry forward)
- State: branch main, clean. 352 pytest, 79 Vitest, 113 Playwright passed / 11 skipped (online + offline) green. Next.js 16.4.6, npm audit clean. reference/golden.py and SPEC §9 golden values are frozen.
- Built: pinch.py has only problem_table(); simulate.py has only generate_batch_plan/delay_batches; NO boiler telemetry or faults exist; config/ has no eval.yaml.
- Tariff is confirmed against the MERC order (D39): peak ×1.20, solar ×0.85/0.75. Do not touch tariff config.
- Invariants (CLAUDE.md) stay absolute: engine computes every number; every displayed number is a Valued with a provenance tag; units in names; config not code; recipes/throughput are hard constraints; nothing writes setpoints.
- Phase 5 pattern: a branch per unit, tests first, merge to main only when green, fast-forward and SAY SO, commit messages imperative with a body (why + how verified), `git -c user.name="Aditya Rane"`. NEVER push.

## Units, in order. Merge each one alone before starting the next.
### 6a — E3 composite curves + time-slice cascade + required tank (branch unit-6a-e3)
Extend engine/ushma/pinch.py per SPEC §6: composite curves (hot, cold, overlap region, recoverable GJ), time-slice cascade, required tank, placement check (SPEC §6 wording, D24). Tests FIRST. Edge cases, every one a test: single stream; hot only; cold only; ΔT_min 0; ΔT_min larger than every driving force (recovery 0); two streams with identical temperatures; curves monotone and ending at total duty; a 24 h slice reproduces the time-average result; a 1 h slice recovers ≤ the time-average; placement check. Property test on 200 seeded random stream sets: Q_h,min + hot duty = cold duty + Q_c,min. The golden case (SPEC §9: pinch region 35–55 °C) must still pass.
If SPEC §6 does not define the tank-sizing or cascade equation, STOP and ask me. Do not invent physics. OpenPinch is allowed only as a test oracle and only if already installed; do not install it.

### 6b — Recipe & Pinch screen (branch unit-6b-recipe-pinch)
Build UI_SPEC §4.4 at web/app/(app)/recipes/ (follow STRUCTURE.md if it names another path): batch Gantt, compiled-heat stacked area, range-sanity bar, composite curves, "we bank one-sixth" card, placement check. Add the nav item; point the Overview "effluent recovery" action link here and update the Overview tests that assert "screen coming later" for it.
Contract additions needed for this screen (types.py + api/schemas.py + web/lib/types.ts, together) are allowed, including the "one-sixth" ratio computed in the ENGINE. List each addition in the report. Work live and offline (scenario JSON, rebuilt with `python -m ushma.scenarios build`). Edge cases, each a test: Gantt with one batch, with 20 batches, with a midnight wrap; empty plan; composite curves with no overlap region. Same bar as Phase 5: Vitest, Playwright online + offline, axe (no serious/critical), 360/768/1920 px, reduced motion, keyboard-only focus rings, no raw hex, no numbers typed in components.

### 6c — SIM boiler telemetry + fault injection (branch unit-6c-sim-faults). THE INJECTOR SITTING: no detector code exists or is opened.
1. simulate.py: add a public `simulate(...)` returning a run object with telemetry and a separate `truth` (injected faults). Put the telemetry dataclass in types.py (so detector code never needs to import simulate.py). The signature and docstring must be complete enough that another developer can use it without reading the body.
2. Faults: gradual fouling (stack temperature drifts up at constant load and O₂), excess-air episodes (O₂ high), sensor dropout (NaN run), stuck sensor, spike, and a cleaning event. Fault magnitudes go in config/faults.yaml, each `provenance: assumption` + `TODO verify`.
3. Write docs/SPEC_MODELS.md §7a = the detector contract: telemetry channels with units in the names, sample interval, NaN convention, the list of fault kinds and the physical symptom of each. It MUST NOT contain injection times, magnitudes or seeds.
4. Create config/eval.yaml (committed) with `dev_seed` only. NO evaluation seed exists in the repo, in code, in tests or in logs.
5. Edge cases, each a test: same seed → byte-identical run; different seeds differ; fault at t=0; fault at the last minute; overlapping faults; NaN run; stuck sensor; spike. Property test: with no faults injected, telemetry equals the physical model at every sample.
6. engine/tests/test_detector_isolation.py (written now so it guards Session B). It FAILS if engine/ushma/boiler.py or engine/ushma/health.py (skip a file that does not exist yet, never skip boiler.py) imports simulate or any injector module, references `eval_seed` or `.ushmashift`, or reads any environment variable whose name contains "SEED". Include a self-test proving it catches each violation using a temporary file.
7. engine/ushma/evalseed.py + tests: generate_eval_seed_once() refuses unless git tag `detectors-frozen` exists, refuses if the file already exists, uses Python's `secrets`, writes to %USERPROFILE%\.ushmashift\eval_seed.txt (outside the repo), NEVER prints or logs the value, and returns only the path. read_eval_seed() reads it. Tests use a temporary home directory. Nothing in simulate.py or any detector may import evalseed.py. Do NOT generate a real seed in this session.
8. DECISIONS.md D23 and D40 already record the protocol (one developer wrote both sides, the mitigations, the freeze tag, the file-based seed). VERIFY they match what you built; correct them if not. Update docs/STRUCTURE.md for the new files (simulate(), evalseed.py, test_detector_isolation.py, config/faults.yaml, config/eval.yaml). Add a new D-entry only for a decision you made that D40 does not cover.

## Constraints
- Change only what the units above list. NEVER edit reference/golden.py or any golden value. NEVER add a dependency.
- STOP and ask before: adding a dependency, changing the meaning of an existing contract field, changing physics or SPEC equations, deleting any file, pushing, or running anything outside this repo.
- If a unit cannot be finished green, leave its branch UNMERGED, say so, and stop. Never leave a half-done unit on main.

## Done when (evidence from real command output, per unit)
pytest -q green (test_golden untouched); for 6b also `cd web && npm test` and `npm run e2e` green; `git diff --stat HEAD -- reference` empty; scenario files regenerated and committed; each unit merged to main alone by fast-forward. After each unit print one line: ✅ unit, tests passed, commit hash.
Before the last commit update docs/HANDOFF.md (§2 where we are, §3 next) and docs/PLAN.md (mark 6a–6c done or dropped).
Final report: per-unit summary, test counts, contract additions, the §7a contract summary, bundle-size change, screenshots of the Recipe & Pinch screen (1280×720, online and offline) with full paths, skipped items, open questions.
```

This prompt is for an agentic tool with real system access. Review the scope locks, forbidden actions, and stop conditions before pasting. Confirm file paths, directories, and permissions match the actual project.
