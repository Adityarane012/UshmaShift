# UshmaShift — heat has a clock

Decision software for coal-fired textile dye houses: forecast tomorrow's heat from the dyeing recipes,
size effluent heat recovery, decide whether and when to electrify heat under a time-of-day tariff, and
verify the savings. Prototype for the Schneider Electric Yuva Yodha Energy Tech Hackathon 2026, Challenge 04.

Every number is simulated or estimated from stated assumptions. Nothing here is a measured result.

## Run it (Windows, PowerShell)
```powershell
uv venv --python 3.11 .venv ; .\.venv\Scripts\Activate.ps1
uv pip install -r requirements.lock -e ".\engine[dev]"
python .\reference\golden.py      # the reference numbers
pytest -q                         # engine and API tests
uvicorn api.main:app --port 8000  # API; open http://localhost:8000/docs
```

## What exists today
| Part | State |
|---|---|
| `config/` | reference plant, recipes, MSEDCL HT-I tariff (base rates and ToD checked against the MERC order, D39), flat test tariff |
| `engine/ushma/` | config, tariff, boiler heat cost, heat pump, storage, carbon, planner (E4 staged plan), pinch problem table, water-only recipe heat |
| E1 recipe-to-heat compiler | batch plan → 96 slots of eligible and boiler-only heat, chart bands, effluent drains |
| Reference day | `config/batch_plan_reference.yaml`, seeded; `python -m ushma.scenarios report` prints it |
| `engine/tests/` | every SPEC §9 row, parity with `reference/golden.py`, E1 edge cases, end-to-end reference day |
| E5 dispatcher | daily LP with two baselines and re-plan after a delay; `python -m ushma.scenarios dispatch` |
| Scenario files | `data/scenarios/*.json`, every number tagged; `python -m ushma.scenarios build` regenerates them |
| `api/` | FastAPI: overview, dispatch, re-plan, planner, recipes; same data as the scenario files |
| `web/lib/types.ts` | TypeScript mirror of the API contract, checked by a test |
| `web/` | scroll-scrubbed landing day, then the Dispatcher (Next.js); works with the API down; needs npm 11.21.1+; `cd web; npm install; npm run dev` |
| Overview and Planner screens | what the heat costs and what to do first; go / go-if / not-yet with the coal price that would flip it; live or offline |
| Recipe & Pinch, Health screens; boiler simulator | not built yet |

## Where to read
**`docs/HANDOFF.md` current state and next steps (start here)** · `docs/PLAN.md` phases, tests and cut order · `docs/UI_SPEC.md` every screen · `PROJECT.md` scope · `docs/SPEC_MODELS.md` formulas and golden values · `DECISIONS.md` why ·
`docs/STRUCTURE.md` layout · `CLAUDE.md` rules for coding agents · `THIRD_PARTY.md` outside code.
