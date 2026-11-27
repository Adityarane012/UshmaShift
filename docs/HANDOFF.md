# HANDOFF.md — read this first in any new session

Rewritten **28 Nov 2026** (end of the testing, evaluation and screens session). Keep it current: whoever finishes a unit
updates "Where we are" and "Next" before the last commit. If this file and the code disagree, the code wins; fix this file.

## 1. The project in five lines
- **UshmaShift**: decision software for coal-fired textile dye houses. Compiles dyeing recipes into a heat forecast, sizes
  effluent recovery, decides whether/when to electrify heat (heat pump + tank) under Maharashtra's time-of-day tariff, monitors
  the boiler, verifies savings. Tagline "Heat has a clock."
- Prototype for the Schneider Electric Yuva Yodha Energy Tech Hackathon 2026, Challenge 04.
- **Deadline: 7 Dec 2026, 23:59** (aim to submit by noon). **Submission = a working prototype + a demo video** (D38).
- One person (the user) covers every role (D23). Exams: 2, 3 Dec. Full build days: 4, 5, 6 Dec.
- Rules for agents: `CLAUDE.md` (nine invariants), `web/CLAUDE.md`, `engine/CLAUDE.md`. Not repeated here.

## 2. Where we are (28 Nov)
`main` holds everything. Remote `origin` = `github.com/Adityarane012/UshmaShift`. Check `git status -sb` for unpushed commits.
**The agent's pushes are blocked by the permission system: the user runs `git push` with `!`.**
Tags: `detectors-frozen-v2` (`99072e3`, live), `detectors-frozen` (`756f32b`, stale), `m2-p0-complete`.

| Area | State |
|---|---|
| Engine | E1 compiler, E5 dispatcher (LP + two baselines), E4 planner, E3 pinch (problem table, placed composites, time slices, placement), boiler detectors, fouling forecast, M&V, carbon, simulator with fault injection. Indirect boiler efficiency **not built** (Q17) |
| Screens | Landing, Overview, Dispatcher, Planner, Recipe & Pinch, Health, Evidence. Live or offline. **The three newest need a human look** |
| Not built | Carbon sheet (P2), operator mobile view (P2), demo mode (`?demo=1`), write-up, deck update, video |
| Final evaluation | **Run once, 28 Nov** (`eval/reports/final.md`). Simulated, not blind. Seed in `%USERPROFILE%\.ushmashift\eval_seed.txt`, outside the repo |
| Tests | Last full run (28 Nov): pytest 2212 passed, 35 skipped; Vitest 87; Playwright 226 passed, 16 skipped; 0 failed |
| Review status | dispatch, recipes, carbon, pinch core, mv, detectors: reviewed (D41 roles). **Not reviewed:** `evidence.py`, `health_screen.py`, `pinch.placed_composites`, the pinch payload section, the three new screens (one session wrote tests and code) |

**Frozen, never edit without the user's explicit instruction:** `reference/golden.py`, SPEC §9 golden values, and (since the
evaluation) `engine/ushma/boiler.py`, `engine/ushma/health.py`, `config/detectors.yaml`: changing any of the three voids the evaluation.

## 3. Next (in this order)
1. **Rupee figures are not safe to quote yet** (D46). Two charges on the official order are missing from the model:
   - **Wheeling, 0.81 ₹/kVAh** (MERC order p.100, HT: total 9.25, not 8.44).
   - **Demand charge**, 650 ₹/kVA/month, and the rule for billed demand is **not in the order we have** (p.87 para 25 defers to
     the MYT order, Case 217 of 2024). Get that order or a real HT bill.
   Decide whether to model them. A tariff change alters dispatch results, the scenarios and the evaluation's rupee figures
   (not the detectors); it may also touch SPEC values that are frozen, so ask first.
2. **Wording:** "we bank one-sixth" (D12, demo script) against the engine's 21 % on the reference day (Q21).
3. **Demo mode, write-up, video** (Phases 8–9). Then carbon sheet and operator view if time allows.
4. Optional: a reviewer pass over the unreviewed files above; confirm the new assumptions (40 °C effluent target in
   `config/pinch.yaml`, ₹20,000 cleaning cost in `config/health.yaml`).

## 4. Commands (user is on Windows; the agent Bash tool is Git Bash)
```powershell
.\.venv\Scripts\Activate.ps1
pytest -q                                   # about 5 minutes
python -m ushma.scenarios build             # regenerate data/scenarios/*.json, then commit them (a freshness test enforces this)
uvicorn api.main:app --port 8000
cd web ; npm run dev                        # http://localhost:3000
cd web ; npm test ; npm run e2e             # Vitest, then Playwright (about 6 minutes; starts API + web itself)
python eval/run.py --selfcheck              # the evaluation harness; do NOT rerun the final evaluation casually
```
Free ports 3000 and 8000 before `npm run e2e`. Use the venv Python (`.venv\Scripts\python.exe`); the system Python fails on a
starlette warning filter in `pytest.ini`.

## 5. Fault injection vs detection (D23, D40, D42)
One developer wrote both sides, in separate agent contexts with a reading ban, a freeze tag and the seed kept outside the repo.
The write-up **must say it is not blind**. `engine/tests/test_detector_isolation.py` keeps detector code away from the simulator and
the seed. There is no `evalseed.py`: the seed was created at the evaluation step with Python `secrets`.

## 6. Working agreements with the user
- Commit as you go; **never push** unless asked; **say so** when merging to `main`. Branch per unit, tests first, fast-forward only
  when green, never squash or rebase (the freeze tag and the test/source commit separation depend on it).
  `git -c user.name="Aditya Rane" commit`. Imperative subject ≤ 72 chars, body = why and how verified.
- **Stop and ask** before: a new dependency, changing a contract field's meaning, changing physics or SPEC equations, deleting
  files, pushing, editing `reference/golden.py`. Additive contract fields for a screen are fine when listed in the report.
- **Check primary sources.** Secondary summaries said the peak premium was +25%; the MERC order says +20% (D39). Never type coal
  analysis values or tariff numbers from memory (the BEE worked example must come from the book).
- Reports: short, evidence-led (counts, paths, commit hashes), with skipped items and open questions.

## 7. Open items
| Item | State |
|---|---|
| Q19 | Billing-demand definition (hours, floors): not in Case 75 of 2025. Needs Case 217 of 2024 or MSEDCL's schedule, or a bill |
| Q20 | Wheeling 0.81 ₹/kVAh not modelled; does ToD apply to it? |
| Q21 | "One-sixth" (D12, demo) vs 21 % computed |
| Q18 | MERC Table 8 prints the peak as "+20%#" with no footnote; check Case 217 of 2024 |
| Q17 | BEE Guide Book 2 Ch. 2 PDF in `docs/` (gitignored) before indirect efficiency can be built |
| Q15, Q3 | LT/HT choice at exactly 200 kVA; maximum-demand interval |
| Q4–Q7 | Coal quote, a real bill, teammates' exam dates, Gujarat ToD |
| Small, open | Evaluation details to disclose are listed in `eval/reports/final.md`; PLAN's "tank capacity 0 / flat tariff" rows have preconditions noted in `test_properties_dispatch.py`; M&V has a few LOW test gaps (D45) |
| Licences | `THIRD_PARTY.md` rows marked "check" need a human to confirm each licence |
| `verified` flag | Tariff `verified: false` is shown on screen; flipping it waits on Q18–Q20 |

## 8. Gotchas learned the hard way
- **Run `npm test`, not bare `vitest`**: the pretest step syncs `data/scenarios` into `web/public/scenarios`.
- After any engine change that alters output: `python -m ushma.scenarios build`, review the diff, commit the JSON.
- Provenance guards: `engine/tests/test_payloads.py`, `api/tests/test_provenance_rules.py`, `api/tests/test_contract.py`,
  `web/lib/guard.ts`. A new config source or pass-through value must be registered in the first two.
- Never put numbers in components; arithmetic belongs in the engine.
- Repo files use CRLF; git's "LF will be replaced by CRLF" warnings are harmless.
- In Git Bash write multi-line edits as script files in the scratchpad; long heredocs break. A bare `cat > file` waits on stdin
  forever. Print with `PYTHONIOENCODING=utf-8` when reading PDFs.
- PDFs: `pdftotext -layout` is installed. The MERC order is `docs/MSEDCL-Order_75-of-2025_25032026.pdf` (gitignored; re-download
  from merc.gov.in if missing). Useful pages: 76–79 (ToD), 87–88 (what remains in force from the MYT order), 100–103 (HT tariff).

## 9. Map of the docs
`PROJECT.md` scope and demo script · `docs/PLAN.md` phases, tests, cut order · `docs/SPEC_MODELS.md` formulas + golden values ·
`DECISIONS.md` why (D1–D46, open Q-list) · `docs/UI_SPEC.md` every screen (§9 = where the build differs) · `docs/TESTING.md`
test layers and roles · `docs/STRUCTURE.md` layout · `docs/REPOS.md` + `THIRD_PARTY.md` outside code · `docs/handoff/` old
session prompts (history).
