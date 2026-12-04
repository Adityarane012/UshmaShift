# HANDOFF.md — read this first in any new session

Updated **4 Dec 2026, afternoon** (demo mode built; finish plan in §3). Keep it current: whoever finishes a unit
updates "Where we are" and "Next" before the last commit. If this file and the code disagree, the code wins; fix this file.

## 1. The project in five lines
- **UshmaShift**: decision software for coal-fired textile dye houses. Compiles dyeing recipes into a heat forecast, sizes
  effluent recovery, decides whether/when to electrify heat (heat pump + tank) under Maharashtra's time-of-day tariff, monitors
  the boiler, verifies savings. Tagline "Heat has a clock."
- Prototype for the Schneider Electric Yuva Yodha Energy Tech Hackathon 2026, Challenge 04.
- **Deadline: 7 Dec 2026, 23:59, NOT CONFIRMED** (public pages disagree, see §3; aim to submit by noon). **Submission = a working prototype + a demo video** (D38).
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
| Not built | Carbon sheet (P2), operator mobile view (P2), write-up text, deck (only if the submission page asks), video |
| Evaluation | Re-run 29 Nov with the same seed: `eval/reports/final.md` (28 Nov section superseded). Simulated, not blind. Seed in `%USERPROFILE%\.ushmashift\eval_seed.txt` |
| Headline | Median ₹1,355 a day against no heat pump, 0 of 600 days worse. Heat pump: "yes up to 448 kW_th; beyond that, not yet", ≤ ₹14.7 lakh |
| Tests | Last full run (4 Dec 15:45): pytest 2347 passed, 35 skipped; Vitest 99; Playwright 262 passed, 16 skipped; 0 failed. On 29 Nov one Playwright run lost the web server partway (connection refused); cause unknown, not seen since |
| Review status | D47 dispatcher and planner changes reviewed read-only on 29 Nov, findings fixed except those in section 7. D47 tests and code were written by one session (not role-separated). Still unreviewed: `evidence.py`, `health_screen.py`, `numbers.py`, the pinch payload section, the screens, demo mode |

**Frozen, never edit without the user's explicit instruction:** `reference/golden.py`, SPEC §9 golden values (now the
**energy-only reference**), `engine/ushma/boiler.py`, `engine/ushma/health.py`, `config/detectors.yaml`.

## 3. Finish plan (written Fri 4 Dec, 14:30)
Two things to cover: **what is submitted** (D38: working prototype + demo video) and **what is scored** (master brief §2, six
deliverables: write-up; architecture with ERP integration; design artefacts; prototype; quantified SEC/emissions improvement
with throughput preserved; deployment and business model with install cost, payback, scale-up). One write-up (PDF) covers
five; the repo and video cover the prototype. The video is recorded from a frozen tag, so **all code is final before it**.

### Waiting on the user (answers change the plan)
| # | Question | Default if unanswered |
|---|---|---|
| A | What does the submission page require (deadline and time zone, video length and format, write-up format and field limits, live URL, resubmit allowed, all team members accepted)? Never confirmed (D38); the master brief's older timeline disagrees with 7 Dec | none: check on 4 Dec |
| B | How do judges get the code? The GitHub repo is **private**: make public, add collaborators, or zip. If public, decide whether the master brief (discusses other teams, §4.1) and the process docs belong in it. The agent does not change visibility | zip of the tagged tree |
| C | Carbon sheet in or out (about half a day) | in only if the write-up draft is done by Sat 13:00 |

### What the public pages say (read 4 Dec, about 16:00; nothing decided from it)
| Page | Says |
|---|---|
| [Homepage](https://www.yuvayodhatech.com/) | "Prototype & Judging Oct 21 - Dec 7"; top teams 16 Dec; finale Jan 2027. No separate submission deadline |
| [YouNoodle showcase](https://apply.younoodle.com/showcase/competition/yuva_yodha_tech_hackathon_2026) | Prototype phase 11 Oct - 22 Nov; judging 23 - 29 Nov; top teams 6 Dec |
| Both | No video, format or write-up requirement for the prototype round |
| [FAQ](https://www.yuvayodhatech.com/faq) | Un-submit, edit and resubmit allowed until the deadline; no late entries (wording is from the idea round) |
| [Terms](https://www.yuvayodhatech.com/terms), also YouNoodle | Do not submit "code containing unauthorized AI-generated content or plagiarized material". "Unauthorized" is not defined. **This repository was written largely with AI coding agents** |

Only the signed-in YouNoodle dashboard or the organisers (YuvaYodhaTechHackathon@se.com) can settle the date and the AI rule.
**7 Dec may be the end of judging rather than the submission deadline.**

### Schedule
| When | Task | Who | Done when |
|---|---|---|---|
| Fri 14:30-15:00 | Answer A and B | user | written into DECISIONS |
| ~~Fri 15:00-19:00~~ **done Fri 15:20** | **Demo mode `?demo=1`** (UI_SPEC §5, script PROJECT §9), branch, tests first | agent | keys 1-8 and Space run the script, API up and down; 6:00 timer; nothing renders without the flag; Vitest + Playwright green |
| ~~Fri 19:00-20:30~~ **done Fri 15:45** | Derived figures into `NUMBERS.md` (SEC and CO₂ % change, fuel and dispatch saving per year, kit cost ₹2-5 L as an assumption from config); README quick start for a judge | agent | freshness test green |
| Fri, any time | Browser checklist (29 Nov report). **Not while the agent runs `npm run e2e`**: it would reuse your servers | user | mismatches reported |
| Fri evening | Try for one real HT or LT bill, or a coal quote (Q4, Q5) | user | optional |
| Sat 09:00-13:00 | **Write-up draft** (outline below) | agent drafts, user edits | every figure from NUMBERS; limits stated |
| Sat 13:00-15:00 | Design artefacts: architecture, sensor deployment schematic, data model from `types.py`, screenshots of every screen | agent | in `docs/submission/` |
| Sat, 1 h | Confirm every `THIRD_PARTY.md` licence (D15, human only) | user | no "check" rows |
| Sat 15:00-18:00 | Carbon sheet if C is "in"; else buffer | agent | tests green |
| Sat 18:00-21:00 | Rehearse 3 times with the timer; failure drills (PLAN Phase 8: kill API, Wi-Fi off from boot, zoom 125/150 %, 1280×720, cold start); **record a rough backup video** | user, agent fixes | a usable video exists |
| Sun 09:00-11:00 | Fixes from rehearsal. **Code stops at 11:00** | agent | |
| Sun 11:00-12:00 | Clean-clone drill on Windows from the README (npm 11.21.1+, D35); pytest, Vitest, Playwright; tag `v1.0-submission`; push branch and tag | agent, user pushes | all green from a fresh clone |
| Sun 12:00-16:00 | Record the final video from the tag | user | |
| Sun 16:00-20:00 | Final write-up PDF, upload video, check every link signed out, submit a first complete version if edits are allowed | user, agent | submitted |
| Mon by 12:00 | Last check, submit, keep the confirmation email | user | |

### Checkpoints (cut, do not slip)
- Fri 20:30: demo mode not green → drop it; record by clicking through a printed script.
- Sat 13:00: write-up draft not done → carbon sheet out.
- Sun 11:00: code stop. A later code change means re-tag and re-record.
- Sun 17:00: no good final video → polish and use Saturday's backup.
- If the video limit is short: keep demo steps 2, 3, 7, 8; drop 4, 5, 6.
- **Out, stated as designed and not built:** live monitoring (E0), indirect boiler efficiency, operator mobile view, LLM notes,
  ML calibration, Gujarat tariff, heat-pump COP and pump/fan health, Modbus ingestion (D9), carbon sheet unless built.
- No model, tariff or evaluation changes. Do not rerun the evaluation.

### Write-up outline
Expanded in `docs/submission/writeup-outline.md`, which also lists the open questions (adds D: whether to quote a Stage 1-2 equipment cost).

Problem and users → mechanism and assumptions → architecture and ERP/CSV batch-plan path → design artefacts → prototype and
how to run it → quantified improvement (SEC, CO₂, 30-day evaluation, throughput proof) → deployment and business model →
limits. Lead the money story with Stages 1-2 (coal saved, estimated; their capex is not modelled), then the clock and the
dispatcher, then the heat-pump verdict **with its condition**: the 250 kVA contract must exist without the heat pump. Limits to
state: simulated; not blind (D23); billing rule an assumption, ratchet and LT tariff not modelled; D29 fallback.
**Do not paste from the master brief** (§17, §18, §20 are stale: ₹581/₹872, one-sixth, tank overnight, boiler above 95 °C,
one-year payback, SEC −22 to −41 %, real-time monitoring, ML; no ML or LLM is in the engine).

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
