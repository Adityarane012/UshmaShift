# HANDOFF.md — read this first in any new session

Updated **4 Dec 2026, afternoon** (video-only submission; one branch; plan in §3). Keep it current: whoever finishes a unit
updates "Where we are" and "Next" before the last commit. If this file and the code disagree, the code wins; fix this file.

## 1. The project in five lines
- **UshmaShift**: decision software for coal-fired textile dye houses. Compiles dyeing recipes into a heat forecast, sizes
  effluent recovery, decides whether/when to electrify heat (heat pump + tank) under Maharashtra's time-of-day tariff, monitors
  the boiler, verifies savings. Tagline "Heat has a clock."
- Prototype for the Schneider Electric Yuva Yodha Energy Tech Hackathon 2026, Challenge 04.
- **Deadline: 7 Dec 2026**, confirmed by the user on 4 Dec (aim to submit by noon). **Submission = the demo video, plus the questions the form asks** (D38 and its update).
- One person (the user) covers every role (D23). Exams: 2, 3 Dec. Full build days: 4, 5, 6 Dec.
- Rules for agents: `CLAUDE.md` (nine invariants), `web/CLAUDE.md`, `engine/CLAUDE.md`. Not repeated here.

## 2. Where we are (29 Nov)
`main` holds everything. Remote `origin` = `github.com/Adityarane012/UshmaShift`. Check `git status -sb` for unpushed commits.
**The agent's pushes have been blocked by the permission system before: if so, the user runs `git push` with `!`.**
Tags: `detectors-frozen-v2` (`99072e3`, live), `detectors-frozen` (`756f32b`, stale), `m2-p0-complete`.

**D47 is in:** wheeling (0.81 ₹/kVAh, flat) and the demand charge (₹650/kVA/month on max(06:00-22:00 demand, 75 % of
contract)), contract demand 250 kVA. **Quote figures only from `docs/NUMBERS.md`** (`python -m ushma.scenarios numbers`).

| Area | State |
|---|---|
| Engine | E1, E5 (LP with demand charge, two baselines), E4 (headroom, size limit), E3, detectors, fouling forecast, M&V, carbon, simulator. Indirect boiler efficiency **not built** (Q17) |
| Screens | Landing, Overview, Dispatcher, Planner, Recipe & Pinch, Health, Evidence. Live or offline. **Need a human look** (browser checklist in the 29 Nov report) |
| Demo mode | Built 4 Dec: `?demo=1` (try `/recipes?demo=1`), keys 1-8 and Space, 6:00 clock; `web/lib/demo.ts`, `web/components/demo/` |
| Submission material | `docs/NUMBERS.md` section 10 (changes, yearly savings, kit cost); README quick start (not yet tried from a fresh clone); `docs/submission/writeup-outline.md` |
| Not built | Carbon sheet (P2), operator mobile view (P2), video |
| Evaluation | Re-run 29 Nov with the same seed: `eval/reports/final.md` (28 Nov section superseded). Simulated, not blind. Seed in `%USERPROFILE%\.ushmashift\eval_seed.txt` |
| Headline | Median ₹1,355 a day against no heat pump, 0 of 600 days worse. Heat pump: "yes up to 448 kW_th; beyond that, not yet", ≤ ₹14.7 lakh |
| Tests | Last full runs (4 Dec): pytest 2348 passed, 35 skipped; Vitest 99; Playwright 280 passed, 16 skipped (20:31); 0 failed. On 29 Nov one Playwright run lost the web server partway (connection refused); cause unknown, not seen since |
| Review status | D47 dispatcher and planner changes reviewed read-only on 29 Nov, findings fixed except those in section 7. D47 tests and code were written by one session (not role-separated). Still unreviewed: `evidence.py`, `health_screen.py`, `numbers.py`, the pinch payload section, the screens, demo mode |

**Frozen, never edit without the user's explicit instruction:** `reference/golden.py`, SPEC §9 golden values (now the
**energy-only reference**), `engine/ushma/boiler.py`, `engine/ushma/health.py`, `config/detectors.yaml`.

## 3. Finish plan (rewritten Fri 4 Dec, evening, from the user's answers)
Settled by the user on 4 Dec: the deadline is 7 Dec; what is left to do is **film the demo video** and answer the form's
questions; the terms' clause on AI-generated content does not apply to this entry; the repository keeps one branch, `main`.

| Task | Who | Done when |
|---|---|---|
| ~~Site ready to film: 1920×1080 and 1536×864; `docs/submission/recording.md`~~ **done 4 Dec** | agent | runbook written, suites green |
| Filming tag `v1.0.1-submission` (source-tooltip fix; `v1.0-submission` is superseded, not moved); push `main` and the tag | agent tags, user pushes | GitHub has the tag |
| Rehearse, then record the video from the tag. **Any code change after filming means filming again** | user | video file |
| Send the form's questions; answers come from `docs/NUMBERS.md` with each figure's condition, following `docs/submission/writeup-outline.md` | user asks, agent drafts | form filled |
| Submit by Mon 7 Dec noon; keep the confirmation | user | submitted |

Dropped as not required for this submission: the write-up PDF, separate design artefacts, the carbon sheet and the
fresh-clone drill. If the form asks for a repository link or a zip, the drill comes back (the GitHub repo is private).

- If the video limit is short: keep demo steps 2, 3, 7, 8; drop 4, 5, 6.
- **Out, stated as designed and not built:** live monitoring (E0), indirect boiler efficiency, operator mobile view, carbon sheet,
  LLM notes, ML calibration, Gujarat tariff, heat-pump COP and pump/fan health, Modbus ingestion (D9).
- No model, tariff or evaluation changes. Do not rerun the evaluation.
- Never paste from the master brief (§17, §18, §20 are stale: ₹581/₹872, one-sixth, tank overnight, one-year payback,
  SEC −22 to −41 %, real-time monitoring, ML; no ML or LLM is in the engine).

## 4. Commands (user is on Windows; the agent Bash tool is Git Bash)
```powershell
.\.venv\Scripts\Activate.ps1
pytest -q                                   # about 5 minutes
python -m ushma.scenarios build             # regenerate data/scenarios/*.json, then commit them (a freshness test enforces this)
python -m ushma.scenarios numbers           # regenerate docs/NUMBERS.md (also enforced by a test)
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
- Commit as you go; **never push** unless asked. **One branch, `main`** (user, 4 Dec): commit straight to it, say so in
  reports, create no branches. Tests first, never squash or rebase (the freeze tag and the test/source commit separation
  depend on it).
  `git -c user.name="Aditya Rane" commit`. Imperative subject ≤ 72 chars, body = why and how verified.
- **Stop and ask** before: a new dependency, changing a contract field's meaning, changing physics or SPEC equations, deleting
  files, pushing, editing `reference/golden.py`. Additive contract fields for a screen are fine when listed in the report.
- **Check primary sources.** Secondary summaries said the peak premium was +25%; the MERC order says +20% (D39). Never type coal
  analysis values or tariff numbers from memory (the BEE worked example must come from the book).
- Reports: short, evidence-led (counts, paths, commit hashes), with skipped items and open questions.

## 7. Open items
| Item | State |
|---|---|
| Q19 | Billing-demand rule is an assumption (D47). Confirm against Case 217 of 2024 or a bill; ratchet not modelled |
| Q15 | LT ≤ 160 kW / 200 kVA (Supply Code 2021, Reg. 3.2). May a plant at or under 200 kVA choose HT? Later amendments not checked |
| Q3 | Maximum-demand interval, 15 or 30 minutes (15 used) |
| Q18 | MERC Table 8 prints the peak as "+20%#" with no footnote; check Case 217 of 2024 |
| Q17 | BEE Guide Book 2 Ch. 2 PDF in `docs/` (gitignored) before indirect efficiency can be built |
| Q4-Q7 | Coal quote, a real bill, teammates' exam dates, Gujarat ToD |
| Small, open | Evaluation details to disclose are in `eval/reports/final.md`; M&V has a few LOW test gaps (D45); kva_tight (200 kVA) is at the LT limit, priced at HT as a what-if |
| From the D47 review, **user decision** | If CBC finds no optimum the plan falls back to run-on-demand (D29), which under D47 costs more than having no heat pump. Changing it needs a new D-entry; the solve takes well under a second today |
| From the D47 review, small | No tank size or electric rating is published for the recommended (smaller) heat pump: the sizing card is the full design, and the 14.7 lakh is for 448 kW_th with its share of tank. The 30-day evaluation was run before the review fixes: they changed sentences and loss-making planner windows, not dispatch costs |
| Licences | `THIRD_PARTY.md` rows marked "check" need a human to confirm each licence |
| `verified` flag | Tariff `verified: false` is shown on screen; flipping it waits on Q18-Q19 |

## 8. Gotchas learned the hard way
- **Run `npm test`, not bare `vitest`**: the pretest step syncs `data/scenarios` into `web/public/scenarios`.
- After any engine change that alters output: `python -m ushma.scenarios build` and `... numbers`, review the diff, commit.
- pytest's default temp folder gave `PermissionError` once: pass `--basetemp=<writable folder> -p no:cacheprovider`.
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
`DECISIONS.md` why (D1–D47, open Q-list) · `docs/NUMBERS.md` quotable figures · `docs/UI_SPEC.md` every screen (§9 = where the build differs) · `docs/TESTING.md`
test layers and roles · `docs/STRUCTURE.md` layout · `docs/REPOS.md` + `THIRD_PARTY.md` outside code · `docs/handoff/` old
session prompts (history).
