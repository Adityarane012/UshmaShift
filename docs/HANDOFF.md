# HANDOFF.md — read this first in any new session

Written **24 Nov 2026** (end of the Phase 5 / tariff-check session). Keep it current: whoever finishes a unit
updates "Where we are" and "Next" before the last commit. If this file and the code disagree, the code wins;
fix this file.

## 1. The project in five lines
- **UshmaShift**: decision software for coal-fired textile dye houses. Compiles dyeing recipes into a heat
  forecast, sizes effluent recovery, decides whether/when to electrify heat (heat pump + tank) under
  Maharashtra's time-of-day tariff, monitors the boiler, verifies savings. Tagline "Heat has a clock."
- Prototype for the Schneider Electric Yuva Yodha Energy Tech Hackathon 2026, Challenge 04.
- **Deadline: 7 Dec 2026, 23:59** (aim to submit by noon). **Submission = a working prototype + a demo video** (D38).
- One person (the user) covers every role (D23). Exams: **25, 27 Nov, 2, 3 Dec**. Full build days: 4, 5, 6 Dec.
- Rules for agents: `CLAUDE.md` (nine invariants), `web/CLAUDE.md`, `engine/CLAUDE.md`. They are not repeated here.

## 2. Where we are (24 Nov 2026)
`main` is clean. Check `git log --oneline | head` for the tip; the last feature commit is the Next.js upgrade
(`44e8915`), followed by tariff-verification commits and docs. Local tag `m2-p0-complete` (never pushed).
**Nothing has been pushed** from this machine; push only when the user asks.

| Area | State |
|---|---|
| Phases 0–5 | Done and merged. **M1 and M2 reached**: every never-cut item exists and is tested |
| Tests | 352 pytest · 79 Vitest · `npm run e2e` 113 passed / 11 skipped (9 live-only runs skip in the offline project, 2 screenshot tests need `SHOT_DIR`) · axe clean |
| Web | Next.js 16.4.6 (`npm audit` clean), React 19.1, TS 6, Tailwind 4, Recharts, Motion. Screens: landing, Overview, Dispatcher, Planner. Live or offline |
| Engine | E1 compiler, E5 dispatcher (LP), E4 planner + verdict + flip price, tariff, heat pump, storage, carbon. `pinch.py` has only the problem table |
| Tariff | `config/tariffs/msedcl_ht1.yaml` **confirmed against the MERC order** (D39): energy 8.44, demand 650, solar −15%/−25%, peak +20%, night 0. Still `provenance: benchmark`, `verified: false` on purpose |
| Not built | Recipe & Pinch screen, Health screen, boiler simulator + fault injection, E2, E6, M&V, evaluation, Evidence screen, carbon sheet, operator mobile view |

**Frozen, never edit without the user's explicit instruction:** `reference/golden.py`, SPEC §9 golden values.

## 2a. Test-pipeline session (24 Nov, later) — branch `test-role-separation`, NOT merged, nothing pushed
Run from `docs/TESTING.md` and D41: spec-tester writes tests from SPEC without reading the module, implementer fixes the module, reviewer
reads. Commits alternate tests / source. `main` is still at `a148137`. Local tag `detectors-frozen` -> `756f32b` (never pushed).
| Module | State |
|---|---|
| dispatch §8, recipes §5, carbon §2 | **DONE** (reviewer: no HIGH). Plan validator `engine/tests/validate_plan.py` + brute-force oracle `engine/tests/oracle/` exist |
| detectors `boiler.py` + `health.py` | **Frozen** under D40. Reviewer DONE after one fix round. Dev-seed scores are development numbers only. D42 (interpretations) is **Proposed** |
| mv `mv.py` | Implemented, tests green, CV(RMSE) divisor fixed to n_heldout (D43 **Proposed**). Re-review after the fix not yet run. Bias, electricity, rupees not implemented (SPEC gap) |
| pinch §6 | **7 tests red.** `time_slice_pinch` and `heat_pump_placement` need two frozen result types in `types.py` (`TimeSlicePinchResult`, `HeatPumpPlacement`) and a definition of `required_tank_gj` (sum-of-slices vs peak cumulative stored heat). **Waits on the user.** Blocks property/metamorphic tests (Prompt 3) and the OpenPinch oracle |
| simulator + faults | `simulate()` returns a mapping-of-tuples run (no pandas, not installed: user decision pending), faults from `config/faults.yaml`, §7a is the detector contract |
| API contract / provenance / snapshot tests | Green. 4 duration fields (`*_min`) are exempt but are real quantities; `/dispatch/replan` stacks on a scenario's own delay (422 on `delay_3h`) |
| e2e additions | 5 specs; **5 tests red = real UI findings** (tariff ribbon chip=false; constraint and infeasible-day sentences with unchipped numbers; diff-strip slot tally). Chip them or allow-list on purpose |
| `eval/run.py` | Written and dev-smoke tested; **the real evaluation seed has not been generated.** Do not run it before D42 and D43 are confirmed and the tree is clean |
Tests: engine+api ~1696 passed, 7 failed (pinch), 17 skipped, 1 strict xfail (baseline (a) vs contract kVA in `contract_too_small`: human decision).
Open decisions are listed in the end-of-session report; the Medium findings per review are in the commit bodies and DECISIONS D42/D43.
Merging this branch to `main` needs the user's say-so (say so when you do).

## 3. Next (in this order)
1. **Phase 6 — exam-window units**, run as **two separate Claude Code sessions** (D40):
   - **Session A**: 6a E3 pinch curves, 6b Recipe & Pinch screen, 6c simulator + fault injection + isolation scaffolding.
     Prompt: `docs/handoff/phase6-session-a.md`.
   - **Session B** (a NEW session, after A is merged): 6d E2, 6e E6 + Health screen, 6f M&V, then the local tag
     `detectors-frozen`. Prompt: `docs/handoff/phase6-session-b.md`.
   - One unit per sitting, each merged alone and green. Units that don't fit are dropped by the cut order, not carried over.
2. **Phase 7 (4 Dec)** — `ushma.evaluate` (30 seeded days, three strategies, paired), carbon sheet, Evidence screen. This is
   where the evaluation seed is generated, once, after `detectors-frozen` (see §5).
3. **Phase 8 (5 Dec)** — demo script timed three times, accessibility, performance, the failure drills in `docs/PLAN.md`.
4. **Phase 9 (6–7 Dec)** — freeze tag `v1.0-submission`, record the video from the tag, write-up, submit.
Details, edge cases and the cut order: `docs/PLAN.md`.

## 4. Commands (user is on Windows; the agent Bash tool is Git Bash)
```powershell
.\.venv\Scripts\Activate.ps1
pytest -q                                   # 352 tests
python -m ushma.scenarios build             # regenerate data/scenarios/*.json, then commit them (a freshness test enforces this)
uvicorn api.main:app --port 8000
cd web ; npm test ; npm run e2e             # Vitest (pretest syncs scenario files), then Playwright; e2e starts API + web itself
```
Free ports 3000 and 8000 before `npm run e2e` (stray servers: `taskkill //PID <pid> //F` from Git Bash).

## 5. Phase 6 protocol — fault injection vs detection (D23, D40). MUST be followed
The user chose this protocol on 24 Nov. It exists because one developer writes both sides.
- **6c (injector) and 6d–6e (detectors) never run in the same session.** Different prompts, different sessions.
- The **detector session may read only**: `CLAUDE.md`, `web/CLAUDE.md`, SPEC §7, §7a and §10, `docs/PLAN.md` Phase 6 rows 6d–6f,
  `docs/UI_SPEC.md` §4.5, `DECISIONS.md`, `config/eval.yaml`, `types.py`, and the **signature and docstring** of `simulate()`.
  It MUST NOT open the body of `simulate.py`, any fault-injection code, `config/faults.yaml`, or the simulator's tests
  (not with cat, grep, git diff or git show either).
- `engine/tests/test_detector_isolation.py` (written in Session A) fails if `boiler.py` or `health.py` imports `simulate` or the
  injector, mentions `eval_seed` or `.ushmashift`, or reads an environment variable whose name contains `SEED`.
- Detectors are developed and tuned **only on `dev_seed`** from the committed `config/eval.yaml`. Scores from it are labelled "dev seed, not the evaluation".
- SPEC §7a (created by Session A) is the detector contract: telemetry channels, units, sample interval, NaN convention, fault
  kinds and their symptoms. No injection times, magnitudes or seeds.
- **The evaluation seed does not exist until the detectors are frozen** (local git tag `detectors-frozen`, made at the end of
  Session B). Then `ushma.evaluate` generates it once with Python's `secrets`, writes `%USERPROFILE%\.ushmashift\eval_seed.txt`
  (outside the repo), never prints or commits it, and records the freeze commit hash in the evaluation report.
  `evalseed.py` refuses to generate it without the tag.
- The write-up MUST state this as a limitation (one developer wrote both sides), not claim blind evaluation.

## 6. Working agreements with the user
- Commit as you go; **never push** unless asked; **say so** when merging to `main`. Branch per unit, tests first, fast-forward merge only when green.
  `git -c user.name="Aditya Rane" commit`. Imperative subject ≤ 72 chars, body = why and how verified.
- **Stop and ask** before: a new dependency, changing a contract field's meaning, changing physics or SPEC equations, deleting files,
  pushing, editing `reference/golden.py`. Contract additions needed for a screen are fine when listed in the report.
- **Check primary sources.** Secondary tariff summaries said the peak premium was +25%; the MERC order says +20% (D39). Never type
  coal analysis values or tariff numbers from memory (BEE worked example must come from the book).
- Reports: short, evidence-led (test counts, paths, commit hashes), with skipped items and open questions. Cut things by the cut order.
- The user usually works with `/model sonnet`, `/advisor opus`, `/effort high`, and writes prompts with `/prompt-master`.

## 7. Open items
| Item | State |
|---|---|
| Q15 | LT up to 160 kW / 200 kVA (Supply Code Reg 3.2). Open: may a plant at exactly 200 kVA choose HT? |
| Q3 | Maximum-demand interval (15 or 30 min) is not in the MERC order. Matters only if the demand charge is ever modelled |
| Q17 | BEE Guide Book 2 Ch. 2 PDF is needed for 6d (coal worked example, ±0.5 pp). The user must put it in `docs/` (gitignore it like the MERC PDF) |
| Q18 | MERC Table 8 prints the peak as "+20%#" with no footnote text; if industry carries a different peak % it is in Case 217 of 2024. Effect if +25%: peak ~4% dearer |
| Q4, Q5, Q6, Q7 | Coal quote, a real bill, teammates' exam dates, Gujarat ToD. Not blocking |
| Licences | `THIRD_PARTY.md` rows marked "check" need a human to confirm each licence |
| `verified` flag | Tariff `verified: false` is exposed by API and scenario files; flipping it is a separate decision after Q18 |

## 8. Gotchas learned the hard way
- **Run `npm test`, not bare `vitest`**: the pretest step syncs `data/scenarios` into `web/public/scenarios`.
- After any engine change that alters output: `python -m ushma.scenarios build`, review the diff, commit the JSON.
- Provenance guards live in `engine/tests/test_payloads.py` and `web/lib/guard.ts`: a computed number can never be `measured`/`benchmark`.
- Never put numbers in components; arithmetic belongs in the engine (a Phase 5 review caught offline sizing differing from live: the
  heat pump is resized per run window, so offline sizing only exists for the plant's own window and own solar).
- Repo files use CRLF; git prints "LF will be replaced by CRLF" warnings, harmless. Keep CRLF when appending to existing files.
- In Git Bash use script files (written to the scratchpad) run with `python -I`; heredocs inside long chained commands break easily.
  Print with `PYTHONIOENCODING=utf-8` when reading PDFs.
- PDFs: `pdftotext -layout` is installed (`/mingw64/bin`); `pdftoppm` is not. The MERC order is at `docs/MSEDCL-Order_75-of-2025_25032026.pdf`
  (gitignored, re-download from merc.gov.in if missing). Its useful pages: 76–77 (ToD Table 8), 100–103 (HT tariff by year).
- Claude in Chrome: it cannot read PDF text, mahadiscom.in reading is denied by the extension, and injecting third-party scripts
  into pages is blocked. Use local `pdftotext` instead.
- Phase 5 UI lessons (D36): the verdict card changes once across the flip; sliders send one request at a time (latest wins);
  offline snaps to the precomputed grid and says so.
- Next.js 16.4.3 had advisories; fixed by 16.4.6 (D37). If `next build` prints an upgrade reminder again, run `npm audit` first.

## 9. Map of the docs
`PROJECT.md` scope and demo script · `docs/PLAN.md` phases, tests, cut order · `docs/SPEC_MODELS.md` formulas + golden values ·
`DECISIONS.md` why (D1–D40, open questions Q-list) · `docs/UI_SPEC.md` every screen · `docs/UI_BRIEF.md` design tokens ·
`docs/STRUCTURE.md` layout · `docs/REPOS.md` + `THIRD_PARTY.md` outside code · `docs/handoff/` ready-to-paste session prompts.
