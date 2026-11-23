# Phase 6, Session B — paste the block below into a NEW Claude Code session (detector sitting)

**Covers:** 6d E2 efficiency + waste events · 6e E6 fouling + Health screen · 6f M&V baseline regression · local tag `detectors-frozen`.
**Prerequisites (check before starting):**
1. Session A is merged to `main` (`git log` shows 6a, 6b, 6c; `docs/SPEC_MODELS.md` has §7a; `config/eval.yaml` and
   `engine/tests/test_detector_isolation.py` exist).
2. **The BEE Guide Book 2, Chapter 2 PDF is in `docs/`** and added to `.gitignore`. Without it 6d must stop (Q17).
3. This is a **fresh** session. Never run it in the same session as Session A (DECISIONS D40).
**After it finishes:** update `docs/HANDOFF.md` §2–§3, then Phase 7 (evaluation) is next; the evaluation seed is generated there, once.

```
You are a senior engine + full-stack engineer on UshmaShift (repo root: current directory). This is SESSION B of two for Phase 6: the DETECTOR sitting. The simulator and fault injector were written in a separate session. Independence is a project rule (invariant 8, D23, D40).

## Reading restrictions (MUST obey; they define the experiment)
You MAY read: docs/HANDOFF.md, CLAUDE.md, web/CLAUDE.md, docs/SPEC_MODELS.md §7, §7a and §10, docs/PLAN.md §1 and Phase 6 rows 6d–6f, docs/UI_SPEC.md §4.5, DECISIONS.md, config/eval.yaml, engine/ushma/types.py, and ONLY the signature and docstring of simulate() in engine/ushma/simulate.py.
You MUST NOT open, print, grep, diff or `git show`: the body of simulate.py, any fault-injection code, config/faults.yaml, the simulator's tests, or anything containing an evaluation seed. You MUST NOT import simulate from boiler.py or health.py. engine/tests/test_detector_isolation.py enforces this and MUST stay green.
Detectors are developed and tuned ONLY on `dev_seed` from config/eval.yaml. Unit tests use hand-built telemetry arrays; any run on dev_seed is for scoring only, and every score you report is labelled "dev seed, not the evaluation".
Do NOT generate an evaluation seed. That happens in Phase 7, after the freeze tag.

## Precondition
Unit 6d needs the coal worked example from BEE Guide Book 2, Chapter 2, transcribed FROM THE BOOK. If no such file exists under docs/ (it will be gitignored), STOP and ask me for it. NEVER type coal-analysis values from memory.

## Context (carry forward)
- State: main clean; Session A merged 6a–6c. Green: pytest, Vitest, Playwright online + offline. reference/golden.py and SPEC §9 are frozen. Next.js 16.4.6.
- boiler.py already has coal-cost functions (SPEC §2). E2 goes there; E6 goes in a new health.py; M&V in a new mv.py (SPEC §10). SPEC §7: indirect method, ~1% efficiency per ~22 °C stack rise (cite the BEE page when used).
- Invariants (CLAUDE.md) stay absolute. Every number from the engine, tagged `simulated` for telemetry-derived values; units in names; config not code. Boiler health is a proposal, never a setpoint write.
- Pattern: branch per unit, tests FIRST, merge only when green, fast-forward and SAY SO, imperative commit messages with a body, `git -c user.name="Aditya Rane"`. NEVER push.

## Units, in order. Merge each one alone before starting the next.
### 6d — E2 indirect efficiency + waste events (branch unit-6d-e2)
Implement per SPEC §7. Tests FIRST. Edge cases, each a test: the BEE worked example reproduced within ±0.5 pp; O₂ = 21% and O₂ > 21% → rejected with a reason, never ∞; O₂ = 0; stack temperature below ambient; boiler off (no flow) → no efficiency reported; NaN gaps skipped and NEVER interpolated across more than 5 minutes; event de-bounce so one fault is one event. Events carry kind, start, ₹/day, kg coal/day and an evidence line; ₹/day uses the coal price from config (not the tariff).

### 6e — E6 fouling trend + Health screen (branch unit-6e-e6)
health.py per SPEC §7: linear trend of the RESIDUAL (stack temperature after removing load and O₂ effects, never the raw reading); predicted "cleaning pays" date when cumulative extra coal cost ≥ cleaning cost (config value, `provenance: assumption`, `TODO verify`). Edge cases, each a test: flat trend → no date; falling trend → no date; < 7 days → "not enough history"; cleaning event resets the baseline; a load or O₂ change is not mistaken for fouling; predicted date in the past → "overdue".
Then the Health screen per UI_SPEC §4.5 at web/app/(app)/health/ plus an API route and scenario JSON (rebuild with `python -m ushma.scenarios build`): efficiency strip with loss breakdown, events list sorted by ₹/day, fouling trend with uncertainty band and the "cleaning pays from {date}" marker, and the "Need 7 days to project a date." state. Every figure `Valued`, provenance `simulated` (SIM chip). Contract additions (types.py + api/schemas.py + web/lib/types.ts, together) are allowed; list them. Add the nav item and point the Overview "boiler fixes" action here; update the Overview tests that assert "screen coming later" for it. Same bar as Phase 5: Vitest, Playwright online + offline, axe, 360/768/1920 px, reduced motion, keyboard-only focus rings, no raw hex.
After 6e merges and test_detector_isolation.py is green, create the LOCAL git tag `detectors-frozen` on that commit and tell me its hash. Do not push it.

### 6f — M&V baseline regression (branch unit-6f-mv)
Engine only (the chart is Phase 7). mv.py per SPEC §10. Tests FIRST. Edge cases, each a test: < 14 baseline days → refuses with a reason; CV(RMSE) > 20% → reports "baseline too noisy to claim savings" and no savings figure; kg and compiled heat collinear → falls back to one regressor with a note; negative savings reported as negative; the interval is always returned with the point value.

## Constraints
- Change only what the units list. NEVER edit reference/golden.py or any golden value. NEVER add a dependency (numpy, pandas, scikit-learn are already allowed in engine/).
- STOP and ask before: adding a dependency, changing an existing contract field's meaning, changing SPEC equations, deleting any file, pushing, or opening anything on the forbidden list above.
- If a unit cannot be finished green, leave its branch UNMERGED, say so, and stop.

## Done when (evidence from real command output, per unit)
pytest -q green including test_detector_isolation.py and test_golden.py untouched; for 6e also `cd web && npm test` and `npm run e2e` green; `git diff --stat HEAD -- reference` empty; each unit merged by fast-forward. After each unit print one line: ✅ unit, tests passed, commit hash.
Before the last commit update docs/HANDOFF.md (§2 where we are, §3 next) and docs/PLAN.md (mark 6d–6f done or dropped).
Final report: per-unit summary, test counts, contract additions, dev-seed precision/recall and lead time (labelled "dev seed, not the evaluation"), the detectors-frozen hash, Health screen screenshots (1280×720, online and offline) with full paths, bundle-size change, skipped items, open questions, and confirmation that no forbidden file was opened.
```

This prompt is for an agentic tool with real system access. Review the scope locks, forbidden actions, and stop conditions before pasting. Confirm file paths, directories, and permissions match the actual project.
