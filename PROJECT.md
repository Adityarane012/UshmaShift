# UshmaShift — PROJECT.md

> Schneider Electric **Yuva Yodha Energy Tech Hackathon 2026** · Challenge 04: Smart Manufacturing
> Team of 3 · Status: **prototype build** (started 11 Nov 2026) · Submission window closes **7 Dec 2026**
> Why every choice was made: `DECISIONS.md` (D1, D2, …). Every formula and test number: `docs/SPEC_MODELS.md`.

---

## 1. One-line pitch
**Heat has a clock.** UshmaShift moves factory heat across temperature (recovery, heat pumps) and
across time (storage, solar-hour tariffs) — and decides both, every day — for India's textile dye houses.

## 2. Problem (sourced — keep these exact framings)
| Fact | Value | Source |
|---|---|---|
| Thermal share of energy, profiled dyeing cluster | ~84% | SAMEEEKSHA, Jetpur cluster profile |
| Coal share of fuel in Indian textile wet processing | ~81% | Vasudha Foundation 2025 (via Global Efficiency Intelligence) |
| Small textile boiler efficiency reported | 39–70% | SAMEEEKSHA Tirupur manual; Mongabay India 2024 |
| Thermal intensity, dyeing & finishing | 10–23 MJ/kg | Vasudha Foundation 2025 |
| Fuel saved by simple fixes, 60+ dye-house audits | up to ~20% | Good Business Lab via IDR 2025 |
| Real audit, Tiruppur dye house (2022) | ₹63 L/yr savings for ₹20.5 L; coal ₹11/kg | IIT Madras IEAC (kisem.org) |
| MSEDCL HT time-of-day | solar 09–17 rebate · peak 17–24 premium · no night rebate · kVAh billing | MERC order, Case 75 of 2025, 25 Mar 2026 (checked, D39) |

Owners see monthly bills; most energy tools meter electricity only. The biggest cost and emissions
source — coal heat — is invisible, while buyers push suppliers off coal.

## 3. Users
| User | Decision | Screen |
|---|---|---|
| Owner / MD | Fix boiler? Recover effluent heat? Heat pump — size and max price? | **Owner Overview**, **Planner** |
| Boiler operator | Excess air, condensate, traps, cleaning | **Operator mobile view** |
| Production supervisor | When flexible baths run | **Dispatcher** (read-only plan + accept) |
| Brand / buyer | Supplier clean-heat progress | **Carbon sheet** |

## 4. What the prototype must prove (judging criteria → evidence)
| Criterion | Weight | Prototype evidence |
|---|---:|---|
| Problem & idea | 20% | Live clock-flip chart; recipe-to-heat forecast nobody else has |
| Architecture & design | 20% | Engine/API/UI separation; Modbus→MQTT path documented; data model; screens |
| **Impact & measurability** | **25%** | Staged results reproduced by code; dispatcher vs 2 baselines over 30 simulated days; M&V regression |
| Feasibility & affordability | 20% | Breakeven-capex card; kit BOM; "not yet" verdict when coal is cheap |
| Sustainability | 15% | Scope 1+2 per kg fabric; water/condensate; solar-hour grid alignment |

## 5. Engines and scope tiers

**Scope rule: nothing moves up a tier without something moving down.**

| ID | Engine | What it does | Tier |
|---|---|---|---|
| — | `config` + `golden` | Load YAML; reproduce every deck number | **P0** |
| SIM | Process-house simulator | One plant, 10 machines, 24 h at 1-min; boiler, effluent, tariff, faults | **P0** |
| E1 | Recipe-to-Heat Compiler | Batch plan → 15-min heat demand by band + hot-effluent supply | **P0** |
| E5 | Thermal-Battery Dispatcher | Daily MILP: heat pump + tank + boiler under ToD + kVA cap | **P0** |
| E4 | Fuel-Switch Planner | Stages 1–3, breakeven capex, coal-price sensitivity, "not yet" | **P0** |
| E3 | Auto-Pinch | Problem table + composite curves; time-slice + tank sizing | **P1** |
| E2 | Heat X-Ray / Waste Detective | Indirect boiler efficiency; excess-air, low-load, condensate events | **P1** |
| E6 | Equipment Health | Boiler fouling trend → predicted cleaning date (₹/day) | **P1** |
| M&V | Verification | Baseline regression, CV(RMSE), savings with interval | **P1** |
| LAND | Animated landing hero | Scroll-scrubbed 24 h day: tariff ring, tank, ₹/GJ counter (D14) — **1-day time box** | **P1** |
| E0 | Live view | Replay simulated telemetry as "live" (1-min) | **P2** |
| CO₂ | Carbon sheet | kgCO₂/kg fabric, Scope 1/2, factor versions | **P2** |
| LLM | Explanations | Plain-language shift note from structured output | **P2 / stretch** |
| — | Gujarat tariff swap | Only after the tariff is verified from a GERC order | **Stretch** |
| — | Real Modbus/MQTT ingestion | Designed, documented, not built | **Cut** (D9) |

## 6. Architecture

```
┌─────────────────────────────── web/ (Next.js) ───────────────────────────────┐
│ Owner Overview · Dispatcher · Recipe & Pinch · Planner · Health · Operator    │
└──────────────▲───────────────────────────────────────────────▲───────────────┘
               │ JSON (+ provenance)                           │ static fallback
┌──────────────┴──────── api/ (FastAPI, thin) ──────┐   data/scenarios/*.json
│ /scenario /forecast /pinch /dispatch /plan /health │   (precomputed, demo-safe)
└──────────────▲────────────────────────────────────┘
┌──────────────┴──────────────── engine/ushma/ ─────────────────────────────────┐
│ config · tariff · recipes(E1) · pinch(E3) · boiler(E2) · heatpump · storage   │
│ dispatch(E5, PuLP/CBC) · planner(E4) · health(E6) · mv · carbon · simulate    │
└──────────────▲────────────────────────────────────────────────────────────────┘
          config/*.yaml   (plant, tariffs, recipes, factors)

Production path (documented, not built — D9):
 Stack O₂/T · feedwater flow · RTDs · Modbus meter → 4G gateway (Modbus RTU/TCP, 4–20 mA)
 → MQTT → ingest → TimescaleDB → same engine.   ERP/CSV batch plan → E1.
```

**Why this shape:** the engine is a pure library, so every number is unit-tested and the API/UI cannot
invent one. Precomputed scenario JSON means the demo survives a dead laptop server or Wi-Fi.

### MQTT topics (production design — keep in the write-up)
```
plant/{id}/meter/{mid}/power        kW_e, kVA, PF, kWh, kVAh
plant/{id}/boiler/flue              T_stack_c, o2_pct, T_amb_c
plant/{id}/boiler/water             feedwater_m3_h, condensate_return_pct
plant/{id}/thermal/{sensor}/temp    tank, effluent, fresh water, trap ΔT
plant/{id}/batch/{machine}/event    start, step, drain
```

## 7. Data model (engine dataclasses / API schemas)
```
Plant(id, cluster, tariff_id, contract_kva, fuel, coal_rs_per_kg, coal_gcv_kcal_per_kg, machines[])
Machine(id, type, capacity_kg, liquor_ratio, mass_kg, max_ramp_c_per_min)
Recipe(id, fibre, steps[])   RecipeStep(seq, name, fill_temp_c, target_temp_c, ramp_c_per_min, hold_min, drain_temp_c)
Batch(id, machine_id, recipe_id, kg_fabric, planned_start, flexible: bool)
HeatSlot(slot, band, demand_kwh_th)          EffluentSlot(slot, temp_c, volume_m3)
DispatchSlot(slot, price_rs_per_kwh, hp_kw_e, hp_kw_th, tank_soc_kwh_th, boiler_kw_th, plant_kva)
Event(ts, kind, severity, rs_per_day, kg_coal_per_day, evidence)
Valued(value, unit, provenance, source?)     ← every number the API returns is wrapped in this
```

## 8. Evaluation (fixed before detection code — `principles`: ground truth before heuristics)
| Component | Metric | Ground truth | Owner rule |
|---|---|---|---|
| E1 | Daily heat MAPE per band | simulator | — |
| E3 | Matches hand problem-table on textbook case + golden case | SPEC §9 | — |
| E2 | Boiler-efficiency abs error (pp); event precision/recall | injected faults, hidden seed | injector ≠ detector author |
| E5 | ₹, GJ, tCO₂, peak kVA vs (a) no heat pump, (b) "run whenever demand"; 30 days with batch slips; median + P10–P90 | same days, same disruptions | — |
| E6 | Detection lead time; false alarms/month; cleaning-date error | injected gradual fouling | injector ≠ detector author |
| M&V | CV(RMSE), bias on held-out days | simulated counterfactual | — |

## 9. Demo script (6 min) — build toward this from day 1
Every figure is in `docs/NUMBERS.md` (engine-generated, D47). All are simulated or estimated for an assumed plant.

1. **Hook:** Recipe Compiler band chart. "This is tomorrow's dyeing plan turned into heat. 81 % of the bath heat is heat
   below 80 °C: a heat pump can supply it, as preheat where a bath goes hotter." [simulated] If asked: that is bath heat
   only; the Planner works from the whole plant's fuel and assumes only half is low-temperature.
2. **Clock flip:** "The plant burns 6.4 t of coal a day." Heat-pump heat ₹651/GJ in solar hours, ₹941 in the evening
   peak, against coal at ₹737, wheeling included. Normal hours, ₹796, lose to coal. Same view: final energy
   15.5 → 12.1 → 10.0 MJ/kg of fabric with the recommended heat pump [estimated].
3. **Dispatcher:** the heat pump runs in solar hours only, held at 448 kW_th, the size that adds no demand charge; never in
   the evening peak. The tank covers the start of the evening, the boiler the rest. Against no heat pump the day is ₹1,335
   cheaper; running "whenever needed" would be dearer than having no heat pump at all.
4. **Disruption:** start 3 batches 3 h later → re-plan in seconds; 48 slots change, no batch is lost.
5. **Auto-Pinch:** composite curves; "32 GJ/day recoverable on this day; we bank about one-fifth."
6. **Health:** fouling trend → "as of day 19, cleaning pays from day 32" [simulated; docs/NUMBERS.md section 9; the
   cleaning cost is a placeholder]. If asked: the very first forecast, on day 8, was far off (day 68).
7. **Planner:** the screen walks the coal price by itself. ₹7: "not yet". ₹12: the whole 645 kW_th design pays. It comes
   to rest on this plant's ₹9: "Yes up to 448 kW_th; beyond that, not yet," at a price of up to ₹14.7 lakh. **Say the
   condition aloud:** this room under the demand charge is free only if the plant already holds the contract demand; if
   it takes it for the heat pump, the answer changes.
8. **Close:** 30-day evaluation, 20 runs: median ₹1,355 a day against no heat pump (after boiler fixes and effluent
   recovery), costlier on 0 of 600 simulated days; "every number tagged."

## 10. Build plan — **exam-aware** (Nov 11 → Dec 7)
Aditya's end-sem exams: **19, 23, 25, 27 Nov; 2, 3 Dec**. Teammates: add yours to this table.
Real capacity ≈ **7 full days + exam-gap evenings + 4 final days.** Plan to that, not to 26 calendar days.

| Window | Goal | Exit criterion |
|---|---|---|
| **Nov 11–12** | Repo, config YAMLs, `golden` tests green, scenario JSON schema agreed | `pytest` reproduces every SPEC §9 number |
| **Nov 13–15** | SIM v1 + E1 compiler + E4 planner; web shell with Owner Overview on static JSON | One simulated day renders end-to-end |
| **Nov 16–18** | **E5 MILP dispatcher** + Dispatcher screen; baselines (a)(b) | Dispatcher beats both baselines on 1 day |
| Nov 19–Dec 3 (exams) | Small, isolated tasks only: E3 pinch, E2 boiler efficiency, E6 fouling, UI polish | Each merged with tests; nothing half-done on main |
| **Dec 4–5** | 30-day evaluation run, M&V, carbon sheet, operator mobile view | Evaluation table generated by one command |
| **Dec 6** | Freeze. Record demo video. Update deck numbers from the evaluation | Submission package complete |
| **Dec 7** | Buffer only. Submit by noon | Confirmation email received |

**Landing hero slot:** Nov 13 only, after the web shell renders static JSON. Overrun → static final frame.
**Cut order if behind:** landing animation (keep static frame) → LLM notes → operator mobile view → E0 live replay → M&V interval → E6 → E2.
**Outside code:** see `docs/REPOS.md` (DEP / ORACLE / READ) and D15.
**Never cut:** golden tests, E1, E5 + baselines, E4 breakeven, Dispatcher screen, provenance tags.

## 11. Roles (rename A/B/C)
| Role | Owns | Also |
|---|---|---|
| **A — Models & optimisation** | E4, E5, E3, M&V | Writes detectors for B's injected faults |
| **B — Simulator, data & evaluation** | SIM, fault injection (hidden seed), E1 calibration, E2/E6 data, eval harness | Never reads detector code before eval |
| **C — Product & pitch** | `web/`, API contracts, scenario JSON, deck, video | Owns the demo script and its rehearsal |

## 12. Risks
| Risk | Mitigation |
|---|---|
| Exams eat the middle 2 weeks | Front-load P0; merge only small finished units during exams |
| MILP too slow / infeasible | 96 slots, LP relaxation first, binaries only for boiler on/off; 20 s limit; infeasibility report lists the binding constraint |
| Tariff % or coal price challenged | Config + sensitivity slider; footnote sources; "verify" flags in DECISIONS |
| Heat-pump economics look too rosy | Breakeven capex, not payback; show the "not yet" case live |
| Synthetic data looks toy-like | Physics-based SIM, sourced ranges, disruptions, 30-day distributions |
| Demo machine/Wi-Fi fails | UI reads `data/scenarios/*.json` when API is down; recorded video backup |
| Unknown prototype submission format | **Check YouNoodle this week** — repo link? video length? deck? Record answer in DECISIONS |
