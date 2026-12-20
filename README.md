# UshmaShift — heat has a clock

Decision software for coal-fired textile dye houses: forecast tomorrow's heat from the dyeing recipes,
size effluent heat recovery, decide whether and when to electrify heat under a time-of-day tariff, and
verify the savings. Prototype for the Schneider Electric Yuva Yodha Energy Tech Hackathon 2026, Challenge 04.

Every number is simulated or estimated from stated assumptions. Nothing here is a measured result.

## Quick start for a reviewer (Windows, PowerShell)
Needs [uv](https://docs.astral.sh/uv/), Node 22.9 or later and npm 11.21.1 or later (`npm install -g npm@11.21.1`).

**Screens only, no Python.** The app reads the engine's saved results in `data/scenarios/` and says "offline scenario".
```powershell
cd web ; npm install ; npm run build ; npm run start
```
Open http://localhost:3000. For the six-minute guided walk open http://localhost:3000/recipes?demo=1, then press keys
`1` to `8` (or `Space` for the next step). At step 4 press `Enter` to run the re-plan.

**With the live engine**, so that re-plans and sliders are solved on request. In a second PowerShell window, from the
repository folder:
```powershell
uv venv --python 3.11 .venv ; .\.venv\Scripts\Activate.ps1
uv pip install -r requirements.lock -e ".\engine[dev]"
uvicorn api.main:app --port 8000      # API documentation: http://localhost:8000/docs
```
Reload the app; the badge in the top bar reads "live engine".

## Check the numbers
```powershell
python .\reference\golden.py          # the energy-only reference figures (no wheeling or demand charge, D47)
python -m ushma.scenarios numbers      # regenerates docs/NUMBERS.md: each figure with its tag and source
pytest -q                              # engine and API tests, about 8 minutes
cd web ; npm test ; npx playwright install chromium ; npm run e2e     # browser tests; stop your own servers first
```

## What exists today
| Part | State |
|---|---|
| `config/` | reference plant, recipes, MSEDCL HT-I tariff (energy rate, time-of-day, wheeling and demand rate checked against the MERC order, D39, D47; how billed demand is set is an assumption), detector, M&V, evaluation, pinch and health settings |
| `engine/ushma/` | recipe-to-heat compiler, pinch analysis, dispatcher (LP, two baselines, re-plan), planner, boiler waste detectors, fouling forecast, M&V, carbon, simulator with injected faults. Indirect boiler efficiency is not built |
| `api/` and `data/scenarios/` | FastAPI and the same data as generated JSON, so the demo runs with the API down; every number carries a provenance tag |
| `web/` | landing, Overview, Dispatcher, Planner, Recipe & Pinch, Health, Evidence (Next.js; `cd web; npm install; npm run dev`; needs npm 11.21.1+) |
| `eval/` | the 30-day evaluation harness and its report (simulated, not blind): `eval/reports/final.md`; quotable figures in `docs/NUMBERS.md` |
| Not built | live sensor ingestion, indirect boiler efficiency, carbon sheet, operator mobile view. No part uses a language model or machine-learned calibration |

## Where to read
`PROJECT.md` scope · `docs/SPEC_MODELS.md` formulas and golden values · `docs/NUMBERS.md` every figure with its source ·
`docs/UI_SPEC.md` every screen · `DECISIONS.md` why · `docs/STRUCTURE.md` layout · `THIRD_PARTY.md` outside code.

Diagrams: [solution architecture](docs/submission/diagrams/ushmashift-architecture.png) ·
[daily flow](docs/submission/diagrams/ushmashift-flow.png).
