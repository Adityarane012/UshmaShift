# CLAUDE.md — instructions for coding agents working on UshmaShift

You are helping a 3-person student team build the **prototype** of UshmaShift for the
Schneider Electric *Yuva Yodha Energy Tech Hackathon 2026*, Challenge 04 (Smart Manufacturing).
Prototype & judging window: **21 Oct – 7 Dec 2026**. Read these before writing code:

0. `docs/HANDOFF.md` — where the project stands, what is next, the Phase 6 session protocol. Read it first.
1. `PROJECT.md` — what we are building, scope tiers, repo layout, build plan.
2. `docs/SPEC_MODELS.md` — every formula, unit and **golden test value**. Code must reproduce them.
3. `DECISIONS.md` — why things are the way they are. Do not silently reverse a decision; propose a new D-entry.
4. `docs/UI_BRIEF.md` — only when touching `web/`.

## What the product is (one paragraph)
Textile dye houses burn coal to make mostly hot water and pour hot effluent down the drain.
UshmaShift (1) compiles tomorrow's dyeing recipes into a heat forecast, (2) runs automated batch
pinch analysis to size effluent heat recovery, (3) decides whether/how big/when to electrify heat
with a heat pump + hot-water tank under Maharashtra's time-of-day tariff, (4) monitors the boiler
and predicts faults, and (5) verifies savings against a production-normalised baseline.
Tagline: **"Heat has a clock."**

## Non-negotiable invariants
These are correctness rules, not style preferences. A PR that breaks one is wrong even if tests pass.

1. **Physics, pinch and the MILP compute every number. The LLM only explains.** No number shown in
   the UI may originate from an LLM. LLM output is checked against the structured fields it was given.
2. **Time-shifting saves rupees, not kWh.** Never report kWh or location-based CO₂ savings from moving
   load in time. Fuel saved, electricity added and ₹ are always separate fields.
3. **Dyeing recipes and daily throughput are hard constraints.** No optimiser output may delay a
   batch, lower a bath temperature, or reduce kg processed.
4. **The heat pump only serves water at ≤ 90 °C** (preheat for hotter baths is allowed). Anything hotter
   and all steam stays on the boiler.
5. **Every displayed number carries a provenance tag**: `measured | simulated | estimated | benchmark | assumption`.
   The API returns it; the UI renders it. Untagged numbers fail review.
6. **Units live in names.** `fuel_gj_per_day`, `price_rs_per_kwh`, `temp_c`, `power_kw_e`, `power_kw_th`.
   Never a bare `energy` or `cost`. Thermal vs electric kW are different quantities — suffix `_th` / `_e`.
7. **Tariffs, fuel prices and emission factors are config, never code.** Load from `config/`.
8. **Fault injection and fault detection are written by different people.** The simulator's injection
   seed for evaluation runs is not read by detector code (see `PROJECT.md §8`). Protocol and reading ban: `DECISIONS.md` D40.
9. **Human approval.** Recommendations are proposals with Accept / Modify / Reject. Nothing writes
   setpoints to equipment in the prototype.

## Repo layout
Full tree and rules: `docs/STRUCTURE.md`. Summary:
```
engine/ushma/      pure-Python domain library, one concept per file (recipes.py, pinch.py, dispatch.py, …)
engine/tests/      test_<module>.py mirrors ushma/ 1:1; test_golden.py mirrors SPEC §9
api/               FastAPI: main.py, schemas.py (contract), routes/ one file per screen — no physics here
web/               Next.js App Router: app/(landing), app/(app)/<screen>, components/charts, components/ui, lib
config/            YAML: plant, tariffs, recipes, emission factors
data/scenarios/    generated JSON — the demo must run from these with the API down
reference/         golden.py — frozen reference calculator; never edit
```
- Dependencies point one way: `web → api → engine → config`.
- Contract files — change deliberately, together: `ushma/types.py`, `api/schemas.py`, `web/lib/types.ts`.
- No `utils.py` / `helpers.py` / `core/`. The nearest `CLAUDE.md` (`engine/`, `web/`) adds layer rules.

## Commands (team uses Windows — PowerShell)
```powershell
# one-time
uv venv --python 3.11 .venv ; .\.venv\Scripts\Activate.ps1     # uv fetches 3.11 if missing (D22)
uv pip install -r requirements.lock -e ".\engine[dev]"       # exact tested versions (D33)
cd web ; npm install ; cd ..                                   # needs npm 11.21.1+: npm install -g npm@11.21.1 (D35)

# daily
python .\reference\golden.py                       # print the golden numbers
pytest -q                                           # engine + API tests (pytest.ini); green before any push
uvicorn api.main:app --reload --port 8000          # API at http://localhost:8000/docs
cd web ; npm run dev                                # UI at http://localhost:3000 (syncs data/scenarios first)
cd web ; npm test ; npm run e2e                     # Vitest, then Playwright (starts API + web itself)
python -m ushma.scenarios report                    # print the compiled reference day
python -m ushma.scenarios batch-plan --seed N       # regenerate config/batch_plan_reference.yaml
python -m ushma.scenarios dispatch --delay B01,B02 --by 180   # plan vs baselines, optional disruption
python -m ushma.scenarios build                     # regenerate data/scenarios/*.json, then commit them
```

## Coding conventions
- Python 3.11, type hints everywhere, `dataclasses(frozen=True)` for inputs, pure functions for physics.
- Dependencies allowed in `engine/`: numpy, pandas, pydantic, pyyaml, pulp, scikit-learn. Ask before adding more. Dev-only, tests: pytest, hypothesis (D41).
- MILP: PuLP with its bundled CBC solver (no extra install on Windows). Time limit 20 s, return best found.
- Every physics function gets a docstring with the equation and units, and a golden test.
- Frontend: server components by default; charts with Recharts; design tokens from `docs/UI_BRIEF.md`.
- Animation: `motion` everywhere, including the landing hero (D35). `gsap`/`lenis` are not used; if ever added, only
  inside `web/app/(landing)/` (D14).
  Respect `prefers-reduced-motion`. No 3D libraries.
- Outside code: check `docs/REPOS.md` first. Never import a pinch or energy-system framework into `engine/`
  — E3 and E5 are ours; OpenPinch may appear only under `engine/tests/` as an oracle (D15).
  New dependency → licence confirmed by a human and a line in `THIRD_PARTY.md`.
- Commit messages: imperative, scoped — `engine(pinch): add time-slice cascade`.

## When you are unsure
Ask. Do not invent plant data, tariff values, emission factors, costs or citations. If a value is not
in `config/` or `docs/SPEC_MODELS.md`, add it to `config/` with `provenance: assumption` and a `TODO verify`
comment, and mention it in your summary.
