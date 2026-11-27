# STRUCTURE.md — folder structure and the rules behind it

Architecture is in `PROJECT.md §6` (pure engine → thin API → Next.js UI). This file is the layout inside
those layers. It is designed so a coding agent (or a tired teammate) can find the right file by name.

## Tree
```
ushmashift/
├─ CLAUDE.md                  # invariants + commands (short; loaded every agent session)
├─ PROJECT.md  DECISIONS.md  THIRD_PARTY.md  README.md
├─ pytest.ini  requirements.lock    # one test config; exact versions the tests passed on
├─ docs/                      # HANDOFF.md (read first)  PLAN.md  SPEC_MODELS.md  UI_SPEC.md  UI_BRIEF.md  REPOS.md  STRUCTURE.md
│  └─ handoff/                # ready-to-paste prompts for the Phase 6 sessions (D40); local reference PDFs here are gitignored
├─ config/                    # plant_reference.yaml  recipes.yaml  scenarios.yaml  batch_plan_reference.yaml (generated)  tariffs/*.yaml
│                             #   faults.yaml (simulator fault ranges, all assumptions; detectors never read it, D40)  eval.yaml (dev_seed only)
│                             #   detectors.yaml (frozen)  mv.yaml  eval_protocol.yaml  pinch.yaml  health.yaml
├─ eval/                      # run.py (30-day evaluation harness)  dev_score.py (development seed)  reports/ (final.md + .json)
├─ reference/golden.py        # frozen reference calculator; agents never edit it
├─ engine/
│  ├─ CLAUDE.md               # engine-only rules
│  ├─ pyproject.toml
│  ├─ ushma/
│  │  ├─ types.py             # Plant, Machine, Recipe, Batch, HeatSlot, DispatchSlot, Event, Valued
│  │  ├─ config.py            # the ONLY module that reads YAML
│  │  ├─ units.py             # physical constants and unit conversions (no plant data)
│  │  ├─ tariff.py            # SPEC §1
│  │  ├─ recipes.py           # E1 Recipe-to-Heat Compiler — SPEC §5
│  │  ├─ pinch.py             # E3 Auto-Pinch — SPEC §6
│  │  ├─ boiler.py            # E2 efficiency + waste events — SPEC §7
│  │  ├─ heatpump.py          # SPEC §3
│  │  ├─ storage.py           # SPEC §4
│  │  ├─ dispatch.py          # E5 MILP + the two baselines — SPEC §8
│  │  ├─ planner.py           # E4 stages, breakeven, verdict — SPEC §9
│  │  ├─ health.py            # E6 fouling trend
│  │  ├─ mv.py                # M&V baseline regression — SPEC §10
│  │  ├─ carbon.py            # Scope 1/2 per kg fabric
│  │  ├─ simulate.py          # SIM batch-plan generator + simulate(): boiler telemetry with injected faults (SPEC §7a; detectors never import it, D40)
│  │  ├─ evidence.py          # the committed final evaluation report → tagged Evidence payload (UI_SPEC §4.6)
│  │  ├─ health_screen.py     # frozen detectors on a development-seed month → tagged Health payload (UI_SPEC §4.5)
│  │  ├─ payloads.py          # engine results → tagged JSON; shared by scenario files and the API (D32)
│  │  └─ scenarios.py         # `python -m ushma.scenarios build` → data/scenarios/*.json
│  └─ tests/
│     ├─ test_golden.py       # one test per row of SPEC §9
│     ├─ test_reference_parity.py  # engine vs reference/golden.py to float precision
│     ├─ test_reference_day.py     # end to end on the committed plan: YAML → compiled day → report
│     ├─ test_scenarios.py         # the command line, end to end; generated files fresh and repeatable
│     ├─ test_payloads.py          # every number tagged, tags and sources right
│     ├─ test_types.py             # the provenance rule (D31)
│     ├─ test_detector_isolation.py # boiler.py / health.py never import the simulator or touch the evaluation seed (D40)
│     ├─ test_<module>.py     # mirrors ushma/ one-to-one
│     ├─ validate_plan.py     # independent dispatch-plan checker used by the tests (written without reading dispatch.py)
│     └─ oracle/              # cross-checks (brute-force dispatcher) — never imported by ushma/
├─ api/
│  ├─ main.py                 # app + router registration + CORS only
│  ├─ schemas.py              # pydantic models = the contract with web/ (extra="forbid")
│  ├─ context.py              # config loaded once, payloads cached; a dependency tests can override
│  ├─ limits.py               # request limits from config/scenarios.yaml → 422 with the reason
│  ├─ requirements.txt
│  ├─ routes/                 # one file per screen: status scenarios overview dispatch planner recipes health evidence
│  └─ tests/                  # contract, routes, provenance rules, replan, evidence — no conftest.py (name clash)
├─ web/
│  ├─ CLAUDE.md               # web-only rules
│  ├─ app/
│  │  ├─ (landing)/page.tsx   # animated hero (motion only; gsap and lenis are not used, D35)
│  │  └─ (app)/               # overview/  dispatch/  planner/  recipes/  health/  evidence/   (operator/ not built)
│  ├─ components/
│  │  ├─ charts/              # TariffRibbon.tsx  PlanCharts.tsx  layout.ts (shared 00–24 geometry)
│  │  ├─ <screen>/            # dispatch/ overview/ planner/ recipes/ health/ evidence/
│  │  └─ ui/                  # Valued.tsx (number + unit + provenance chip)  Sentence.tsx  AppShell.tsx
│  └─ lib/                    # api.ts (fetch + offline fallback)  types.ts  tokens.css  limits.ts  plan-view.ts  grid.ts  latest-only.ts  quote.ts
└─ data/scenarios/            # generated JSON, committed, so the demo runs with the API down
```

## Rules
1. **One concept per file; the filename is the search term.** No `utils.py`, `helpers.py`, `common/`, `core/`.
   A function used by two modules lives in the module that owns its concept.
2. **Flat.** `ushma/` stays a single folder. Split a module only when it passes ~300 lines *and* has two
   concepts in it.
3. **Tests mirror source 1:1.** Changing `storage.py` means running `test_storage.py` and `test_golden.py`.
4. **Dependencies point one way:** `web → api → engine → config`. `engine/` never imports `api/`;
   `api/routes/` contains no physics, only calls into `ushma` and shaping into `schemas.py`.
5. **Three contract files:** `ushma/types.py`, `api/schemas.py`, `web/lib/types.ts`. Change them deliberately,
   by hand, in one commit, all three together. Everything else is implementation behind them.
6. **Every engine function's docstring gives the equation, units, and its SPEC section**, e.g. `SPEC §4`.
7. **Every number crossing the API is a `Valued`** (`value, unit, provenance, source`); the UI renders it only
   through `components/ui/Valued.tsx`.
8. **Generated ≠ authored.** `data/scenarios/` is produced by `ushma.scenarios`; never hand-edit it.
9. **Nearest `CLAUDE.md` wins.** Root = invariants. `engine/CLAUDE.md` and `web/CLAUDE.md` = layer rules.

## Working pattern with a coding agent
- One task per session, one module: *"Implement `storage.py` to satisfy `tests/test_storage.py`. Read SPEC §4."*
- Test first: write (or review) the test before any implementation exists.
- `pinch.py` and `dispatch.py`: hand-written or reviewed line by line — the jury will question them.
- Commit on every green run; a bad agent edit then costs one `git restore`.
