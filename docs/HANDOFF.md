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

## 2a. Test-pipeline session (24-28 Nov) — branch `test-role-separation`, fast-forwarded into `main` on 28 Nov
Run from `docs/TESTING.md` and D41: spec-tester writes tests from SPEC without reading the module, implementer fixes the module, reviewer
reads. Commits alternate tests / source. `main` was at `a148137` before the merge. Remote `origin` is
`github.com/Adityarane012/UshmaShift`; check `git branch -r` for what has been pushed. **Tag `detectors-frozen-v2` -> `99072e3`**
replaces the stale `detectors-frozen` (`756f32b`). D42 and D43 are **Accepted with the user's changes** (24 Nov); D44 records the
decisions taken on the testing findings.
| Module | State |
|---|---|
| dispatch §8, recipes §5, carbon §2 | **DONE.** Baseline (a) now reports `infeasible` over the contract like (b) and the plan (D44). Plan validator `engine/tests/validate_plan.py`, brute-force oracle `engine/tests/oracle/`, property and metamorphic tests `test_properties_dispatch.py` exist |
| pinch §6 | **DONE** (third review: no HIGH). `time_slice_pinch`, `heat_pump_placement`, `TimeSlicePinchResult`, `HeatPumpPlacement`; tank = peak cumulative stored heat, FIFO (conservative upper bound, must be tagged `estimated` at the API). Composite curves have no Q_c,min offset yet (needed by the Recipe & Pinch screen). Isothermal streams raise: filter them before calling |
| detectors `boiler.py` + `health.py` | **Frozen at `detectors-frozen-v2`** with `config/detectors.yaml` (`min_segment_days` 7). Dev-seed numbers (development only, not results): excess air 1.00/1.00; condensate family precision 1.00 recall 0.67 (a steam trap with a weak return drop is missed); hx fouling 1.00/1.00; batch slip 1.00/1.00; 0 false alarms; fouling lead time 11.7 days |
| mv `mv.py` | D43 implemented: collinearity fallback above |r| 0.98, at least 7 valid reporting days else `insufficient_data`, counterfactual `estimated` when inputs are measured or benchmark (`simulated` inputs stay `simulated`), lag-1 residual autocorrelation with warning above 0.3, rounding noise ignored (D45). Re-review DONE. Not implemented: bias, electricity, rupees (SPEC gap) |
| simulator + faults | Drawn fault duration capped at 40 % of the run (`config/faults.yaml`, batch_slip exempt). `simulate()` returns a mapping-of-tuples run (no pandas, user decision) |
| API / web | Replan replaces the scenario's delay; `heat_min`, `hold_min`, `drain_min`, `delay_min` are `Valued` (`simulated`); sentence numbers carry provenance (`message_parts`, `check_parts`); only the diff-strip slot tally is exempt, by name. Tariff ribbon prices are tagged `estimated` (price / pf, pf is an assumption; D31), confirmed by the user |
| `eval/run.py` | Family-level condensate scoring (primary, per-kind secondary), checks `detectors-frozen-v2`, meter noise 1 % from `config/eval_protocol.yaml`. **The real evaluation seed has not been generated.** The seed is created at the evaluation step with `secrets` into `%USERPROFILE%\.ushmashift\eval_seed.txt`; there is no `evalseed.py` module (STRUCTURE.md and D40 still mention one: stale) |
Tests (28 Nov, all run by the main session on the final tree): pytest 2175 passed, 17 skipped, 0 failed; Vitest 79 passed;
Playwright 178 passed, 16 skipped, 0 failed (online + offline).
**Final evaluation run once on 28 Nov** (`eval/reports/final.md`, seed outside the repo, not blind). Rupees exclude demand
charges while the plan adds 194 kVA against no heat pump: unresolved, check how MSEDCL bills demand before quoting that figure.
**Evidence, Recipe & Pinch and Health screens built** (28 Nov; `pinch.placed_composites`, `evidence.py`, `health_screen.py`,
`config/pinch.yaml`, `config/health.yaml`). All three need a human look. Not built: Carbon sheet (P2), operator view (P2),
demo mode, write-up, video. Open: the demand-charge question below; indirect efficiency (Q17).
Last full run (28 Nov, health branch): pytest 2212 passed, 35 skipped; Vitest 87; Playwright 226 passed, 16 skipped. Any change to
`boiler.py`, `health.py` or `config/detectors.yaml` voids the evaluation.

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
- **The evaluation seed does not exist until the detectors are frozen** (local git tag `detectors-frozen-v2`; the first tag
  `detectors-frozen` is stale, see D42). Then `ushma.evaluate` generates it once with Python's `secrets`, writes `%USERPROFILE%\.ushmashift\eval_seed.txt`
  (outside the repo), never prints or commits it, and records the freeze commit hash in the evaluation report.
  `eval/run.py` refuses a non-dev run without the tag or if `boiler.py`, `health.py` or `config/detectors.yaml` differ from it.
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
