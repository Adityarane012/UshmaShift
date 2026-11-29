# UshmaShift — heat has a clock

Decision software for coal-fired textile dye houses: forecast tomorrow's heat from the dyeing recipes,
size effluent heat recovery, decide whether and when to electrify heat under a time-of-day tariff, and
verify the savings. Prototype for the Schneider Electric Yuva Yodha Energy Tech Hackathon 2026, Challenge 04.

Every number is simulated or estimated from stated assumptions. Nothing here is a measured result.

## Run it (Windows, PowerShell)
```powershell
uv venv --python 3.11 .venv ; .\.venv\Scripts\Activate.ps1
uv pip install -r requirements.lock -e ".\engine[dev]"
python .\reference\golden.py      # the energy-only reference numbers (no wheeling or demand charge, D47)
python -m ushma.scenarios numbers  # regenerates docs/NUMBERS.md
pytest -q                         # engine and API tests
uvicorn api.main:app --port 8000  # API; open http://localhost:8000/docs
```

## What exists today
| Part | State |
|---|---|
| `config/` | reference plant, recipes, MSEDCL HT-I tariff (energy rate, time-of-day, wheeling and demand rate checked against the MERC order, D39, D47; how billed demand is set is an assumption), detector, M&V, evaluation, pinch and health settings |
| `engine/ushma/` | recipe-to-heat compiler, pinch analysis, dispatcher (LP, two baselines, re-plan), planner, boiler waste detectors, fouling forecast, M&V, carbon, simulator with injected faults. Indirect boiler efficiency is not built |
| `api/` and `data/scenarios/` | FastAPI and the same data as generated JSON, so the demo runs with the API down; every number carries a provenance tag |
| `web/` | landing, Overview, Dispatcher, Planner, Recipe & Pinch, Health, Evidence (Next.js; `cd web; npm install; npm run dev`; needs npm 11.21.1+) |
| `eval/` | the 30-day evaluation harness and its report (simulated, not blind): `eval/reports/final.md`; quotable figures in `docs/NUMBERS.md` |
| Not built | carbon sheet, operator mobile view, demo mode |

## Where to read
**`docs/HANDOFF.md` current state and next steps (start here)** · `docs/PLAN.md` phases, tests and cut order · `docs/UI_SPEC.md` every screen · `PROJECT.md` scope · `docs/SPEC_MODELS.md` formulas and golden values · `DECISIONS.md` why ·
`docs/STRUCTURE.md` layout · `CLAUDE.md` rules for coding agents · `THIRD_PARTY.md` outside code.
