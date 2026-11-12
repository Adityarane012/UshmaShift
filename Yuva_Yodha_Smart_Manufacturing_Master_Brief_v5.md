# UshmaShift — Master Brief v5
## Yuva Yodha Energy Tech Hackathon 2026 · Schneider Electric · Challenge 4: Smart Manufacturing

> **Status:** Final pre-submission master. Consolidates v1 → v5. Prepared 4 Oct 2026.
>
> **HARD DEADLINE:** Official FAQ: **4 Oct 2026, 11:59 PM IST**, no late entries. Submit by **10:00 PM**; the portal allows un-submit → edit → resubmit before the deadline.
>
> **Honest framing:** no document guarantees a win. This one is built to score at the top of every judging criterion, to be the only submission of its kind in the challenge, and to survive expert questioning.
>
> **How to use:** §1–3 = context and decision history. §4–7 = idea and problem. §8–12 = product, math, architecture, evaluation. §13 = quantified impact. §20 = **paste-ready submission**. §21 = assumption registry. §22 = tonight's checklist. Appendix A = all foundry research (fallback).

---

# 0. The idea in 60 seconds

**UshmaShift moves factory heat across temperature and across time — and decides both, every day.**

Textile dyeing houses burn coal in small boilers to make mostly *hot water*, then pour 60–95 °C effluent down the drain. UshmaShift:

1. **Compiles tomorrow's dyeing recipes into a heat forecast** — litres × degrees, bath by bath, by temperature band — before a single batch runs. *(Recipe-to-Heat Compiler)*
2. **Runs an automated batch pinch analysis** — the heat-integration method normally reserved for refineries and done by consultants — to find how much effluent heat can preheat fresh water, and where a heat pump belongs. *(Auto-Pinch)*
3. **Decides whether, how big and when to electrify heat:** in Maharashtra, heat-pump heat is cheaper than coal heat only during the 9 AM–5 PM solar-hour tariff; a hot-water tank turns that 8-hour window into 24-hour heat. It computes the **breakeven capex** and says "not yet" when the numbers don't work. *(Electrification Planner + Thermal-Battery Dispatcher)*
4. **Monitors live and predicts faults** — live MJ per kg fabric per batch, boiler efficiency, fouling, steam-trap failure, heat-pump COP drift — each priced in kg of coal per day. *(Live View + Equipment Health)*
5. **Proves it** with a production-normalised M&V baseline and a per-kg-fabric carbon sheet for global brands.

**The line judges will remember:** *"Same heat pump, same heat — ₹581 per GJ at noon, ₹872 at 8 PM. Coal is ₹737. Heat has a clock."*

---

# 1. Decision history (why we are here)

| Version | What it was | What we learned |
|---|---|---|
| v1 | Broad "Smart Manufacturing" brief: monitoring, waste detection, optimiser, LLM explanations, foundry focus | Good principles (label every number, deterministic math, LLM only explains, human in the loop) |
| v2 | V1 + decision ledger; 11 components | Scope sprawl; undefined numbers ("Confidence 94%", Health Score weights) |
| v3 | Foundry (Kolhapur) melt-shop scheduler, corrected physics | **Time-shifting saves ₹, not kWh**; location-based CO₂ unchanged by time shifts; MSEDCL now gives a **solar-hour rebate (9–17)** and **peak premium (17–24)**, night rebate removed; **CBAM barely applies to induction foundries**; added IPMVP M&V and generator/detector separation |
| — | Competitor scan | Two public Challenge-4 repos (**EcoCast AI**, **UrjaLens**) already cover foundry holding loss, ToD heat scheduling, waste detectors, M&V, WhatsApp, carbon passports. **Foundry lane is saturated. Region change does not fix it.** |
| v4 | Pivot: textile process-heat decarbonisation in Maharashtra | Fills the challenge's **fuel switching** gap; textile mills are named in the challenge; "clock flip" insight |
| v4.1 | Compliance pass against official Challenge 4 text | Added real-time monitoring (E0) and predictive maintenance (E6) explicitly; all five starter ideas covered |
| **v5** | **This file** | Adds two niche, technically deep engines nobody in an MSME product has combined: **Recipe-to-Heat Compiler** and **Automated Batch Pinch**, unified with the thermal-battery dispatcher under one thesis: *move heat across temperature and time* |

### Lessons that are now non-negotiable (carried from all versions)

1. Never claim kWh or location-based CO₂ savings from time-shifting.
2. Every number tagged **[measured] [simulated] [estimated] [benchmark: source] [assumption]**.
3. Deterministic physics and optimisation compute; ML learns patterns; the LLM only explains.
4. Human approval for every recommendation.
5. Evaluation protocol fixed before detection code; fault injector ≠ detector author.
6. No CBAM overclaims; no hourly grid-emission claims; biomass CO₂ reported as biogenic.
7. Fuel saved, electricity added, and rupees reported separately.
8. Never name other teams in the submission.

---

# 2. Hackathon facts (verified from the official site and FAQ)

| Item | Detail |
|---|---|
| Organiser / platform | Schneider Electric India / YouNoodle |
| Challenge | **04 — Smart Manufacturing: Industrial Energy & Process Efficiency** — "Decarbonising the factory floor without compromising competitiveness" |
| Team | 3 (limit 1–4) |
| Timeline | Ideas Aug 15–**Oct 4, 11:59 PM IST** · Prototype & judging Oct 11–Nov 22 · Top teams Dec 6 · Finale Jan 2027 |
| Prizes | ₹20 L / ₹15 L / ₹10 L · SE Ventures exposure |
| Career | **Top 10 teams get Pre-Placement Interview opportunities at Schneider Electric** |

### Judging (first evaluation)

| Criterion | Weight | How v5 targets it |
|---|---:|---|
| Problem Understanding & Idea Quality | 20% | Thermal side of MSMEs is invisible to electricity-only tools; recipe-level understanding of dyeing; Indian tariff reality |
| Architecture & Design | 20% | EcoStruxure-style 3 layers; recipe → pinch → plan → dispatch → verify pipeline; defined data model |
| **Impact & Measurability** | **25%** | Staged results vs defined baseline; SEC in MJ/kg fabric; IPMVP M&V; recipe-derived sanity check; sensitivity |
| Feasibility & Affordability | 20% | ₹2–5 L kit (estimate); low-capex stages first; **breakeven capex** instead of guessed payback |
| Sustainability | 15% | Energy, **water** (condensate, effluent heat), **emissions** (Scope 1 coal), air quality, grid solar integration |

### Required final deliverables (all six)

1. Write-up: mechanism, assumptions, fit with Indian SMEs → §4–9
2. Architecture: sensors, edge/cloud, data flows, **equipment/ERP integration** → §10
3. Design artefacts: dashboards/wireframes, data models, deployment schematics → §10, §15
4. Prototype or simulation (no hardware expected) → §12, §18
5. **Quantified SEC/emissions-intensity improvement vs defined baseline, quality and throughput preserved** → §13
6. Deployment & business model: segment, installation cost, **payback**, scale-up → §16

---

# 3. Challenge 4 compliance matrix (line by line)

| Official Challenge 4 text | UshmaShift | Where |
|---|---|---|
| Sectors: foundries, **textile mills**, ceramics, chemicals, food processing, brick kilns | Textile wet processing (named) | §5–6 |
| "Affordable **real-time energy monitoring**" | **E0 Live Plant View**: 1-min boiler efficiency, coal/steam rate, MJ/kg fabric per batch, kW/kVA | §8 |
| "**Predictive maintenance**", "**equipment health**" | **E6 Equipment Health**: boiler fouling, steam traps, dyeing-machine HX fouling, heat-pump COP drift, pump/fan health — priced in coal/day | §8 |
| "**Process optimisation**", "how **production scheduling** affects consumption" | **E1 Recipe Compiler** + **E5 Dispatcher** schedule heat against the batch plan; flexible baths shift into solar hours | §8–9 |
| "**Reduce specific energy consumption** … without reducing throughput or product quality" | Headline MJ/kg fabric; recipe temperatures/times and daily tonnage are hard constraints | §13 |
| "Actionable … **process parameters**" | Bath temperatures, ramp rates, liquor ratio, stack O₂, condensate return, effluent temperature | §8 |
| "Reduce **direct and indirect emissions**" | Scope 1 coal + Scope 2 grid (location & market) per kg fabric | §9.7 |
| "**Fuel switching** and **renewable-energy integration**" | **E4 Planner** + **E5 Dispatcher**: heat pump + storage timed to solar hours; rooftop PV | §8 |
| "**Economically viable** … limited capital and technical resources" | Staged; Stage 1–2 ≈ 1-yr payback; heat pump only above breakeven; operator-approved advice | §13 |
| "Global buyers … **carbon transparency**" | Carbon sheet per kg fabric; brand clean-heat programmes as channel | §8, §16 |
| "SMEs outside **PAT/BEE** norms" | Digital audit benchmarks vs BEE/SAMEEEKSHA cluster ranges and DPR measures | §8 E2 |
| Starter ideas: monitoring · predictive maintenance · scheduling · digital audit vs BEE · GHG accounting | **All five** + fuel switching + heat integration | §8 |

---

# 4. Why this idea is unique (and surprising)

### 4.1 What every other Challenge-4 submission we can see does

Electricity monitoring, load shifting, waste alerts, carbon reports — mostly for **foundries**, mostly **electric-only**. That maps to starter ideas #1, #3, #4, #5. None addresses fuel switching, because induction foundries are already electric.

### 4.2 What nobody combines (and why organisers will be surprised)

| Element | Who normally does it | What we do |
|---|---|---|
| **Pinch analysis / heat integration** | Process engineers and consultants, for refineries, chemical plants, large mills; expert desktop tools (e.g., PinCH from Lucerne University supports batch processes — **verify current status**) | **Automated, from recipes and sensors, for a 10-machine MSME dye house** |
| **Recipe-level heat forecasting** | Nobody in MSME energy tools — they meter, they don't forecast heat from production plans | **Compile each dye recipe (bath volume × ΔT × machine mass) into a time-and-temperature heat demand** |
| **Heat-pump + thermal-storage dispatch against ToD tariffs** | Research and international pilots (e.g., Global Efficiency Intelligence on demand response for textile heating in SE Asia; brand-funded heat-pump pilots in Vietnam and Pakistan) | **Productised for Indian MSMEs under the current MSEDCL solar-hour tariff** |
| **Breakeven-capex decision ("not yet")** | Rare — vendors sell equipment | **Tells the owner the maximum price at which electrification pays** |

**Unifying thesis (the "surprise"):** a hot-water tank is simultaneously a **heat-recovery buffer** (batch pinch: hot drains and cold fills don't happen at the same time) and a **tariff battery** (solar-hour heat used at night). One physical asset, two optimisations — across temperature and across time. We solve them together.

---

# 5. Problem (sourced)

| Fact | Value | Source |
|---|---|---|
| Thermal share in textile dyeing/printing cluster energy | ~84% thermal, ~16% electricity | SAMEEEKSHA, Jetpur cluster profile |
| Dyeing & finishing intensity | Electricity 0.04–0.15 kWh/kg; **thermal 10–23 MJ/kg** | Vasudha Foundation, *Electrifying the Textile Industry* (Jul 2025) |
| Boiler efficiency measured in dyeing units | ~39–60% | SAMEEEKSHA, Tirupur cluster manual |
| Small vs common boilers | 65–70% vs 80–85% | Mongabay India (Feb 2024), Surat |
| Hot water for cotton dyeing | 80–96 °C | SAMEEEKSHA, Pali solar water heater DPR |
| Audit savings potential | Up to ~20% fuel via simple measures (60+ dyeing MSMEs, Kolkata & Tiruppur) | Good Business Lab via IDR (2025) |
| | >20% electricity, ~30% fuel, payback <1 yr (power-process units) | SAMEEEKSHA, Pali DPR |
| Measurement status | Most firms rely on monthly bills; little machine/process-level measurement | Good Business Lab via IDR |
| Heat pumps | Suitable for low-temperature heat in dyeing, bleaching, washing; COP ~3.7 assumed <100 °C | Energy Innovation, *Electrifying Industrial Heat in India* |
| Buyer pressure | Brands pressing Surat units to stop using coal; brand-funded textile heat-pump pilots | Mongabay India; Apparel Impact Institute |
| Workers | Boilers often indoors, poorly ventilated, trapping heat and smoke | Good Business Lab via IDR |

### The invisible half of the factory

Electricity is easy to meter, so most MSME energy products only see the electric bill. In a dye house the electric bill is the small one. The big cost is a coal pile, a small boiler running at 55% end-to-end, uninsulated steam lines, condensate dumped to drain, and **60–95 °C effluent poured away while fresh water is heated from 30 °C**. None of that appears on a smart meter.

### Why Maharashtra, why now

- MSEDCL HT ToD (MERC MYT order, Case 217 of 2024; review Case 75 of 2025; post-remand order 25 Mar 2026): **solar hours 09:00–17:00 rebate (~15% Apr–Sep / ~25% Oct–Mar in FY26–27)**, **peak 17:00–24:00 premium (~+20–25%)**, **no night rebate**; HT billed in **kVAh** (verify exact values — §21).
- This structure makes **daytime electric heat cheaper than coal heat** and **evening electric heat dearer**. The value of thermal storage is created by the tariff itself.
- National framework: Electricity (Rights of Consumers) Amendment Rules 2023, Rule 8A (solar rebate + peak premium for C&I); CEEW reports ToD in 23 states + 5 UTs → **the engine generalises by swapping the tariff file**.

---

# 6. State and cluster selection

**Criteria:** wet-processing density · **coal** fuel (biomass makes CO₂ biogenic) · **solar-hour rebate depth** (core mechanism) · access from Mumbai · brand pressure.

| State — clusters | Wet processing | Coal-fired | Solar-hour depth | Access | Brand pressure | Rank |
|---|---|---|---|---|---|---|
| **Maharashtra — Tarapur–Boisar MIDC, Bhiwandi, Ichalkaranji (~100 processing units), Solapur** | M–H | **H ✓** (MPCB consent records: coal boilers at Tarapur textile units) | **H ✓** | **H** (Tarapur ~100 km) | M | **1** |
| Gujarat — Surat (~550 processing units), Ahmedabad, Jetpur | **H ✓** | **H ✓** (coal/lignite) | M ~ | M | H ✓ | **2 (scale market)** |
| Tamil Nadu — Tiruppur, Perundurai | H ✓ | L–M (firewood) | M ~ | L | **H** | 3 |
| Rajasthan — Pali, Balotra | M ✓ | M ~ | M ~ | L | M | 4 |
| West Bengal — Kolkata | M ✓ | M ~ | M ~ | L | M | 5 |
| Punjab — Ludhiana | M ✓ | M (wood, husk, pet coke) | M ~ | L | M | 6 |

✓ verified in sources · ~ belief, re-verify.

**Decision:** Pilot design = **Tarapur–Boisar** (then Ichalkaranji). Scale-up = **Surat** (largest coal-fired cluster; independent electrification studies by Vasudha and Global Efficiency Intelligence to benchmark against).

---

# 7. Users and decisions

| User | Decision | UshmaShift gives |
|---|---|---|
| **Owner** | Fix boiler? Recover effluent heat? Heat pump — size, price ceiling? Rooftop PV? | Staged roadmap, ₹, CO₂, **breakeven capex** |
| **Boiler / utility operator** | Excess air, blowdown, condensate, traps, cleaning | Live alerts and predicted maintenance dates, priced in coal/day |
| **Dyeing / production supervisor** | Which flexible baths (washing, soaping, pre-treatment) run when | Next-day heat plan aligned with solar hours, recipes unchanged |
| **Brand / buyer** | Supplier clean-heat progress | kgCO₂ per kg fabric, method stated |

---

# 8. Product: UshmaShift engines

### Core loop

```text
MONITOR → COMPILE RECIPES → MAP HEAT → FIX WASTE & PREDICT FAULTS
       → RECOVER HEAT (PINCH) → DECIDE ELECTRIFICATION → DISPATCH DAILY → VERIFY → REPORT
```

### E0 — Live Plant View *(real-time monitoring)*
- 1-minute boiler efficiency, coal/steam rate, feedwater & condensate return, tank temperatures, kW/kVA vs contract demand.
- **Live MJ per kg fabric per batch and per shift**, benchmarked against cluster ranges.
- Operator alerts with ₹/hour cost of the deviation.

### E1 — Recipe-to-Heat Compiler *(niche #1)*
- Input: tomorrow's batch plan (machine, recipe, kg fabric, liquor ratio, start time) from ERP/CSV or a mobile form.
- Each recipe step → heat demand: `Q = m_water·c_p·ΔT + m_machine·c_machine·ΔT + losses(t)`, scheduled at the step's ramp rate.
- Output: a **15-minute heat-demand forecast by temperature band** (<60 °C, 60–95 °C, >95 °C/steam-only) and a **hot-effluent supply forecast** (drain temperature × volume × time).
- Calibrated per machine against measured steam/fuel (Bayesian or least-squares correction of loss terms).
- Sanity check on the reference plant: compiled bath heat ≈ **6.8 MJ/kg useful → ~12.4 MJ/kg fuel at 55%**, inside the published 10–23 MJ/kg range [simulated].

### E2 — Heat X-Ray & Thermal Waste Detective *(digital audit vs BEE ranges)*
- Boiler efficiency by **indirect method** from stack temperature, O₂, ambient.
- Events: excess air, high stack loss, condensate dumped, blowdown excess, low-load night firing, steam-line losses.
- Measured vs compiled demand gap = distribution and machine losses (where the leaks are).
- Each event in ₹/day and kg coal/day; plant benchmarked against BEE/SAMEEEKSHA DPR measures.

### E3 — Auto-Pinch *(niche #2: automated batch heat integration)*
- Streams come straight from E1: **hot** = effluent drains (supply temp → ETP-acceptable temp); **cold** = fresh-water fills (inlet → bath temp).
- Computes **minimum hot utility, maximum heat recovery, pinch temperature** (problem-table algorithm), with a **time-slice view** because batch drains and fills don't coincide — so it sizes the **storage tank** that makes recovery possible across time.
- Applies the pinch rule for heat pumps: **source below the pinch, sink above it** — places the heat pump correctly (post-recovery effluent as source, 60–95 °C baths as sink).
- Reference plant [simulated, time-average model]: theoretical recovery ≈ **40 GJ/day (≈74% of bath heat)**. We bank only **6.6 GJ/day** in Stage 2 — about **one-sixth of the theoretical** — to stay credible.

### E4 — Electrification Planner *(fuel switching decision)*
- Sizes heat pump, tank (shared with E3), optional rooftop PV; compares electric boiler and a **common-boiler** option (Surat-style shared steam).
- Outputs ₹/yr, GJ/yr, tCO₂/yr, added kW_e and kVA, and **breakeven capex** for the owner's payback target.
- **Says "not yet"** when electrification doesn't pay, and shows what would change that (coal price, PV, buyer co-funding, tariff).

### E5 — Thermal-Battery Dispatcher *(time-aware operation)*
- Daily MILP over 15-min slots: heat-pump power, tank charge/discharge, boiler firing, optional flexible-bath timing.
- Meets every recipe's heat at its time and temperature; respects tank limits/losses, heat-pump capacity and COP vs lift, **contract demand**, boiler turndown.
- Re-plans when batches slip.

### E6 — Equipment Health *(predictive maintenance)*

| Asset | Signal | Predicts | Model |
|---|---|---|---|
| Boiler | Stack temperature rising at same load and O₂ | Soot/scale fouling → **date cleaning pays back** | Efficiency-drift regression + cost threshold |
| Steam traps | ΔT across trap, condensate return drop | Failed-open / failed-closed | Rules + anomaly score |
| Dyeing-machine heat exchangers | Ramp rate slower than compiled expectation (E1) | Fouling → longer batches, more steam | Per-machine ramp model |
| Heat pump | Actual vs physics-expected COP | Refrigerant leak, HX fouling | COP residual |
| Pumps / fans | Power vs flow | Bearing/impeller/damper faults | Trend + anomaly |

### Supporting
- **M&V (IPMVP-style):** `GJ_fuel/day = a + b·kg_fabric + c·compiled_heat_demand + ε` (E1 makes the baseline physically grounded); savings with uncertainty bands.
- **Carbon sheet:** Scope 1 + Scope 2 (location & market) per kg fabric; factor versions stated.
- **Explanations (LLM):** plain-language notes (English; Marathi/Hindi stretch); numbers only from structured engine outputs, checked before display.

### Scope

| Status | Items |
|---|---|
| **MVP** | Process-house simulator · E0 · **E1** · E2 · **E3 (time-average + simple time-slice)** · E4 · **E5 MILP** · E6 (boiler fouling, traps, HX fouling) · M&V · owner + operator views |
| **Should** | Carbon sheet · rooftop PV in dispatch · Gujarat tariff swap · flexible-bath shifting · common-boiler what-if |
| **Stretch** | WhatsApp notes · Marathi/Hindi · real sensor ingestion (Modbus/4–20 mA) · heat-pump COP degradation demo |
| **Roadmap** | Cluster-level heat sharing between neighbouring units · stenter (thermic fluid) electrification · water-reuse optimisation · peer benchmarking · financing package |
| **Dropped from earlier versions** | NILM (no core job here) · arbitrary Health Score · CBAM pitch · autonomous control |

---

# 9. Math (every number defined)

### 9.1 Recipe heat
`Q_step = (m_liquor·c_p,w + m_machine·c_p,steel + m_fabric·c_p,fabric)·ΔT + Q_loss(duration, T)`; liquor mass = kg fabric × liquor ratio (e.g., 1:6–1:10 for jet/soft-flow; **assumption, per machine**).

### 9.2 Pinch (problem-table algorithm)
Shift hot streams down and cold streams up by ΔT_min/2 (ΔT_min = 10 K for liquid–liquid plate HX with fouling allowance — assumption); cascade interval heat surpluses; most negative cascade = minimum hot utility; zero point = pinch. Time-slice model for batch; storage enables recovery between slices.

### 9.3 Heat pump
`COP = η·T_sink/(T_sink − T_source)` (K), η ≈ 0.45–0.55; MVP uses **COP 3.5** for ≤90 °C delivery with effluent as the heat source (standard industrial heat pumps reach ~90 °C; steam heat pumps ~120 °C per Apparel Impact Institute, Jul 2026) (below the 3.7 used by Energy Innovation for <100 °C).

### 9.4 Storage
`Q = m·c_p·ΔT` → 1 m³ over 40 K ≈ **46.5 kWh_th**; standing loss 3%/day (assumption).

### 9.5 Boiler efficiency (indirect)
`η = 100 − (dry flue gas + moisture + unburnt + radiation losses)`; dry flue gas loss from (T_stack − T_amb) and excess air from O₂.

### 9.6 Dispatcher (MILP sketch)

```text
min  Σ_t [ price_t·p_t/PF + coal_price·b_t/η_boiler ]·Δt  (+ optional CO₂ price)
s.t. heat_band_t = COP_t·p_t + discharge_t + recovered_t + b_t      (each band, each slot)
     s_{t+1} = (1−loss)·s_t + charge_t − discharge_t ;  0 ≤ s_t ≤ S_max
     0 ≤ p_t ≤ P_hp ;  b_t ≥ b_min·on_t
     kVA_existing_t + p_t/PF ≤ contract_demand
     >95 °C / steam demand served by boiler only
     every bath: heat at recipe time and temperature (quality, throughput)
```

### 9.7 Carbon
- Scope 1: coal **90.6 tCO₂/TJ** (CEA's Indian-coal factor, GCV basis incl. oxidation; imported coal 85.2) — verify fuel type per plant.
- Scope 2: **0.675 tCO₂/MWh** (CEA CO₂ Baseline Database v22, Aug 2026, FY 2025-26 weighted average). Market-based subtracts matched RE.
- Biomass: biogenic CO₂ reported separately (GHG Protocol).

### 9.8 Confidence and ranking
Ranges from model prediction intervals; no bare percentages. Actions ranked by **net ₹/yr**; capex, payback, kW added, CO₂ in separate columns — never summed.

---

# 10. Architecture

### 10.1 Three layers (Schneider EcoStruxure framing)

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ APPS, ANALYTICS & SERVICES                                               │
│  E0 Live View · E1 Recipe Compiler · E2 Heat X-Ray & Waste Detective ·   │
│  E3 Auto-Pinch · E4 Electrification Planner · E5 Thermal-Battery         │
│  Dispatcher (MILP) · E6 Equipment Health · M&V · Carbon Sheet · LLM notes│
│  Owner web app · Operator mobile view · (stretch) WhatsApp               │
├──────────────────────────────────────────────────────────────────────────┤
│ EDGE CONTROL                                                             │
│  Gateway: Modbus RTU/TCP + 4–20 mA/RTD · store-and-forward · MQTT        │
│  Boiler efficiency computed at edge                                      │
│  Stage 3: advisory setpoints to heat-pump/tank controller (closed loop   │
│  only after operator sign-off)                                           │
├──────────────────────────────────────────────────────────────────────────┤
│ CONNECTED PRODUCTS                                                       │
│  Energy meter (main incomer; heat-pump feeder in Stage 3)                │
│  Stack temperature + O₂ · feedwater/steam flow · RTDs (tank, effluent,   │
│  fresh water, trap ΔT) · fuel log · dyeing-machine batch logs            │
│  Stage 3: heat pump, VFD pumps, tank level/temperature                   │
└──────────────────────────────────────────────────────────────────────────┘
   ERP / production plan (CSV) → tomorrow's batches → E1
```

### 10.2 Data flow

```text
Sensors ─Modbus/4-20mA→ Gateway ─MQTT→ Ingest → TimescaleDB
Batch plan (ERP/CSV/form) → E1 Recipe Compiler → heat & effluent forecasts
Tariff YAML · coal price · grid EF → config store
        │
        ├→ E0 live KPIs · E2 waste events · E6 health trends
        ├→ E3 Auto-Pinch → recovery targets, tank size, HP placement
        ├→ E4 Planner → staged roadmap, breakeven capex
        └→ E5 Dispatcher (next day, re-plan on slip)
                 │
          Operator / owner approve → actuals → M&V → recalibrate E1
```

### 10.3 MQTT topics

```text
plant/{id}/meter/{mid}/power            # kW, kVA, PF, kWh, kVAh
plant/{id}/boiler/flue                  # T_stack, O2, T_amb
plant/{id}/boiler/water                 # feedwater, condensate return
plant/{id}/thermal/{sensor}/temp        # tank, effluent, fresh water, trap ΔT
plant/{id}/batch/{machine}/event        # start, step, drain
plant/{id}/tariff                       # active window, multiplier
```

### 10.4 Core data model (simplified)

```text
Plant(id, cluster, tariff_id, contract_kVA, fuel_type, coal_price)
Machine(id, plant_id, type, capacity_kg, liquor_ratio, mass_kg)
Recipe(id, name, fibre)  RecipeStep(recipe_id, seq, target_T, ramp_C_per_min, hold_min, drain_T)
Batch(id, machine_id, recipe_id, kg_fabric, planned_start, actual_start)
HeatForecast(plant_id, slot, band, kWh_th)   EffluentForecast(plant_id, slot, T, m3)
Measurement(ts, plant_id, sensor, value)     Event(ts, plant_id, type, rs_per_day, kg_coal_per_day)
Plan(plant_id, date, slot, hp_kW, tank_kWh, boiler_kW)   Savings(plant_id, period, GJ, kWh, rs, tCO2, CI)
```

### 10.5 Stack
Next.js + Tailwind · FastAPI · PostgreSQL + TimescaleDB · OR-Tools/PuLP + HiGHS · NumPy/SciPy (pinch, physics) · scikit-learn · Mosquitto MQTT · Docker Compose · LLM API with structured output.

### 10.6 Sponsor fit
Schneider frames this hackathon around helping to **"electrify, automate and digitalise"** India. Electrifying industrial heat **adds** electric load to MSMEs — metering, switchgear, VFDs for heat-pump compressors and pumps, power quality, energy software. UshmaShift is the **decision layer that makes MSME heat electrification bankable and operable**. (Name specific Schneider products only after checking current catalogue names.)

---

# 11. Sensing kit and onboarding

| Item | Purpose |
|---|---|
| Stack temperature + O₂ | Boiler efficiency, fouling trend (highest insight per rupee) |
| Feedwater (or steam) flow | Boiler output |
| 4–6 RTDs | Tank, effluent, fresh-water, trap ΔT |
| Modbus energy meter | kW/kVA headroom before a heat pump |
| 4G gateway | Edge + MQTT, store-and-forward |
| Batch plan + fuel log | ERP/CSV or 1-minute mobile entry |

- **Kit estimate ₹2–5 L installed (assumption — a fixed O₂ analyser and flow meter dominate; get quotes).** No change to dyeing machine controls.
- 2–4 weeks baseline before recommendations (needed for M&V).

---

# 12. Data strategy and evaluation

### 12.1 Synthetic process house
8–12 jet/soft-flow machines with representative recipes (cotton reactive dyeing 60–80 °C; soaping ~90–95 °C; scour/bleach ~95–98 °C; polyester HTHP ~130 °C steam-only) — labelled representative. Boiler (efficiency vs load, excess air), distribution losses, condensate fraction, effluent drains, heat pump, tank, PV, MSEDCL tariff, kVA limit. Injected faults: excess air, condensate dump, trap failures, HX fouling, gradual boiler fouling, batch slips.

### 12.2 Real data
Tarapur–Boisar and Ichalkaranji units via Insteel/EPC contacts and associations; one anonymised fuel and power bill before Nov 22; calibrate against SAMEEEKSHA/BEE DPRs (e.g., a Surat DPR unit processing ~20,000 m/day on ~7.85 t lignite/day, boiler running 24 h). Never fabricate validation.

### 12.3 Evaluation protocol (fixed before code)

| Component | Metric | Ground truth |
|---|---|---|
| E1 Recipe Compiler | Heat-forecast MAPE per band and per day | Simulator |
| E2 Boiler efficiency / waste | Abs. error (pp); precision/recall on injected events (**hidden seed, different author**) | Injection log |
| E3 Auto-Pinch | Matches hand-computed problem table on textbook test cases; recovery vs simulated achievable | Textbook examples + simulator |
| E5 Dispatcher | ₹, GJ, tCO₂, peak kVA vs (a) no heat pump, (b) "run whenever demand" rule, 30 days with batch slips; median and 10th–90th percentile | Same days, same disruptions |
| E6 Equipment Health | Lead time before threshold; false alarms/month; cleaning-date error | Injected gradual degradation |
| M&V | CV(RMSE), bias on held-out baseline days | Simulated counterfactual |

---

# 13. Quantified benefit — reference process house "Plant T" [simulated/estimated]

### 13.1 Baseline

| Parameter | Value | Label |
|---|---|---|
| Fabric processed | 8 t/day, 330 days/yr | Assumption |
| Thermal fuel intensity | 15 MJ/kg | Within 10–23 MJ/kg (Vasudha); recipe-compiled check ≈12.4 MJ/kg |
| Fuel input | **120 GJ/day ≈ 6.4 t coal/day** | Derived (GCV 4,500 kcal/kg assumed) |
| Boiler × distribution efficiency | 65% × 85% = 55% | Assumption (sources 39–70%) |
| Useful heat at machines | 66 GJ/day | Derived |
| Share deliverable at ≤90 °C (incl. preheat) | 50% used (recipe compiler suggests far more) | Conservative assumption |
| Coal | ₹9/kg → ₹478/GJ | Assumption (sensitivity ₹7–12) |
| Electricity HT-I | ₹8.44/kVAh, PF 0.95; ToD ×0.8 / ×1.0 / ×1.2 | Secondary source — verify |
| Plant electricity | 0.15 kWh/kg → 1,200 kWh/day | Top of sourced range |
| **Fuel cost** | **~₹1.89 crore/yr** | Derived |
| **Emissions** | **~3,860 tCO₂/yr ≈ 1.46 kgCO₂/kg fabric** | Derived (CEA v22 factors) |
| **SEC (final energy)** | **15.5 MJ/kg fabric** | Derived |

### 13.2 The clock flip (₹ per GJ of useful heat)

| Source | ₹/GJ |
|---|---:|
| Coal boiler today (55%) | 865 |
| Coal boiler after fixes (65%) | 737 |
| **Heat pump, solar hours** | **581** ✅ |
| Heat pump, normal hours | 726 |
| Heat pump, evening peak | 872 ❌ |

CO₂ per GJ useful heat: coal ~0.140 t vs heat pump on the FY25-26 grid ~0.054 t (**~−60%**).

### 13.3 Staged results (cumulative, no double counting)

| Stage | Measures | Fuel vs base | Net ₹/yr | CO₂ vs base | Capex |
|---|---|---:|---:|---:|---|
| 1 | Waste fixes (E2/E6): boiler 65→72%, distribution 85→90% | **−14.7%** | **₹27.9 L** | — | ₹5–15 L (assumption) |
| 2 | Effluent heat recovery (E3): 6.6 GJ/day ≈ 1/6 of pinch-theoretical | **−23.3%** | **₹44.0 L total** | **−22% (−835 t/yr)** | ₹10–25 L (assumption) |
| 3a | Heat pump (COP 3.5), 70% of remaining ≤90 °C demand, **solar hours**, 74 m³ tank (E4/E5) | −47.1% fuel; +1,518 kWh/day (~190 kW_e for 8 h) | **+₹9.6 L** | **−35% (−1,353 t/yr)** | **Breakeven (4-yr payback): ₹38 L** |
| 3b | 3a + rooftop PV at ₹4/kWh | same | **+₹25.1 L** | **−44% (−1,691 t/yr)** | **Breakeven: ₹1.0 crore** |

Same heat pump in normal hours ≈ +₹0.7 L/yr; **in evening peak ≈ −₹8.2 L/yr**. Coal-price sensitivity (3a): ₹7/kg → −₹0.5 L · ₹9 → +₹9.6 L · ₹12 → +₹24.6 L.

### 13.4 Headline

- **SEC:** 15.5 → **12.1 MJ/kg (−22%)** after Stages 1–2 → **9.2 MJ/kg (−41%)** with Stage 3 [estimated].
- **Stages 1–2:** fuel −23%, **~₹44 L/yr**, **~840 tCO₂/yr**, ~1-year payback [estimated].
- **Stage 3:** emissions **−35% to −44%**; pays only when timed to solar hours and/or with PV — the engine computes the breakeven capex per plant.
- Recipes and throughput unchanged (hard constraints).
- Cluster illustration: ~100 Ichalkaranji processing units at Stage 1–2 ≈ ~83,000 tCO₂/yr [illustrative; unit sizes vary].

---

# 14. Sustainability (energy, water, emissions, people, grid)

1. **Energy:** SEC −22% to −41%.
2. **Emissions:** direct Scope 1 coal reduction; electrified heat ~60% lower-carbon per GJ today.
3. **Water:** condensate return cuts boiler make-up water and treatment chemicals; effluent heat recovery lowers effluent temperature before treatment (quantify only with data).
4. **Air & workers:** less coal and ash in poorly ventilated boiler areas.
5. **Grid:** heat-pump load placed in solar hours, away from the evening peak — what MSEDCL's tariff is designed to encourage.

---

# 15. Design artefacts (to produce in the prototype phase)

| Artefact | Content |
|---|---|
| Owner dashboard | SEC trend vs baseline, staged roadmap, breakeven capex card, verified savings |
| Operator mobile view | Live boiler efficiency, alerts with ₹/hour, tomorrow's heat plan, accept/modify/reject |
| Recipe Compiler view | Batch Gantt with heat bands; effluent supply curve |
| Pinch view | Hot/cold composite curves, pinch, recovery target, heat-pump placement |
| Dispatcher view | Tank state of charge over 24 h, HP and boiler output, tariff windows, kVA line |
| Carbon sheet | kgCO₂/kg fabric, Scope 1/2, method, factor versions |
| Deployment schematic | Sensor locations on boiler, header, tank, drains; gateway; network |

---

# 16. Business model and scale-up

| Element | Plan |
|---|---|
| Segment | Coal-fired textile process houses with HT supply; Maharashtra first |
| Entry | **4-week "Heat X-Ray"**: kit + baseline + Stage 1 actions + pinch report; pays back from Stage 1 savings |
| Expansion | Stage 2/3 partners (HX, heat-pump, solar EPCs) use our sizing; we run dispatch, health and M&V |
| Pricing hypotheses (to test) | Fixed fee for the Heat X-Ray; subscription for dispatch + M&V capped at a share of verified savings |
| Channel | Cluster associations (Tarapur; Ichalkaranji/DKTE network), boiler and dyeing-machine suppliers, heat-pump/solar EPCs, electrical contractors and Schneider channel partners, brand clean-heat supplier programmes |
| Scale-up | Tarapur → Bhiwandi/Ichalkaranji → **Surat** → Tiruppur/Pali; then other low-temperature heat MSMEs (dairy, food processing, pharma intermediates, electroplating) by swapping recipe templates |
| Moat | Recipe-level thermal models and calibrated machine libraries across plants; verified-savings record |

---

# 17. Killer demo (6 minutes)

1. "This dye house burns 6.4 t of coal a day." **Recipe Compiler**: tomorrow's 18 batches become a heat forecast by temperature band — two-thirds under 95 °C.
2. **Live view:** boiler at 55% end-to-end; three waste events priced in ₹.
3. **Auto-Pinch:** composite curves appear; "40 GJ/day of effluent heat leaves above 40 °C; we plan to recover one-sixth."
4. **The clock flip:** ₹581 at noon vs ₹872 at 8 PM vs coal ₹737.
5. **Dispatcher:** tank charges 9–5, discharges overnight; boiler only for >95 °C; kVA under limit.
6. **Disruption:** 3 batches slip → re-plan live.
7. **Predictive maintenance:** simulated boiler fouling → "cleaning pays back from 14 Nov" [simulated].
8. **Swap to Gujarat tariff** → plan and breakeven change.
9. **Breakeven card:** "Heat pump + tank pays in 4 years below ₹38 L; with PV, below ₹1 crore."
10. **Carbon sheet:** 1.46 → ~0.95 kgCO₂/kg fabric.

---

# 18. Judge Q&A

| Question | Answer |
|---|---|
| Why textiles? | Wet processing is mostly coal-fired heat; textile mills are named in the challenge; fuel switching is an explicit challenge goal electric-only tools can't address. |
| Is pinch analysis realistic for an MSME? | Not when done by consultants. We automate it from recipes and sensors; the MSME sees a recovery target and a tank size, not composite curves (unless they want them). |
| Batch processes break pinch, no? | Time-average pinch overestimates batch recovery; we use time slices and storage, and bank only ~1/6 of the theoretical recovery. |
| Isn't electrification too expensive? | Often, today. Stages 1–2 pay first; for Stage 3 we compute breakeven capex and say "not yet" when it doesn't pay. |
| Heat pump just moves emissions to the grid? | ~0.140 tCO₂/GJ (coal) vs ~0.054 (heat pump, FY25-26 grid): ~−60%, lower with solar. |
| Why an optimiser? | Costs flip by hour; tank state, recipe timing and contract demand couple every slot. A simple rule loses money in the peak. |
| Where's predictive maintenance? | E6: boiler fouling, traps, HX fouling, heat-pump COP, motors — each in coal/day with a predicted action date. |
| Real-time? | E0: 1-minute boiler efficiency and MJ/kg per batch. |
| Why AI? | ML calibrates recipe-heat models per machine, forecasts demand, detects anomalies; physics, pinch and MILP compute; LLM explains. |
| Dyeing quality risk? | Recipes are hard constraints; heat pump serves ≤90 °C water only; steam stays on the boiler. |
| Data? | Physics simulator calibrated to SAMEEEKSHA/BEE/Vasudha ranges; all values labelled; pilot plan in Tarapur/Ichalkaranji. |
| Biomass plants? | Biogenic CO₂ reported separately; value shifts to cost and air quality. |
| Beyond Maharashtra? | ToD solar rebates are national (Rule 8A; 23 states + 5 UTs); Surat is the scale market; recipe templates extend to dairy and food. |

---

# 19. Team plan (3 people)

| Role | Owns |
|---|---|
| **A — Thermal modelling & optimisation** | E1 physics, E3 Auto-Pinch, E4 planner, E5 MILP, M&V |
| **B — Data, simulator & ML** | Simulator, fault/degradation injection, E1 calibration, E2 events, E6 health models, evaluation harness |
| **C — Product & pitch** | Next.js app (all views in §15), carbon sheet, LLM notes, deck, video, field outreach |

Rule: B injects faults; A or C writes detectors.

| Window | Goal | Exit criterion |
|---|---|---|
| Oct 11–18 | Thermal primer (3 days); simulator v1; recipe library; tariff configs | One simulated day end-to-end |
| Oct 19–25 | E1 compiler + E0 live view + E2 boiler efficiency/events | Heat forecast by band; 3 event types |
| Oct 26–Nov 1 | E3 Auto-Pinch (time-average + time-slice); tank sizing | Composite curves + recovery target |
| Nov 2–8 | E5 MILP dispatcher; E4 planner + breakeven; E6 (fouling, traps, HX) | Dispatcher beats both baselines on 30 days |
| Nov 9–15 | M&V; carbon sheet; UX polish; Gujarat swap; outreach inserts | Full demo run |
| Nov 16–22 | **Freeze**; recorded fallback demo; Q&A drill; verify every source | Submitted early |

---

# 20. PASTE-READY IDEA SUBMISSION

> Trim to YouNoodle field limits. Keep the labels.

### Title
**UshmaShift — recipe-aware, pinch-guided, solar-timed heat for India's textile MSMEs**

### Tagline
**Heat has a clock.** *(Ushma = heat in Hindi/Marathi/Sanskrit. UshmaShift moves heat across temperature and time.)*

### Short summary (≈60 words)
Textile dyeing houses burn coal to make mostly hot water and pour hot effluent down the drain. UshmaShift compiles each day's dyeing recipes into a heat forecast, automates pinch analysis to recover effluent heat, decides whether and how to electrify with heat pumps, and schedules them into Maharashtra's cheap solar hours using hot-water storage — with live monitoring, predictive maintenance and verified savings.

### Problem
Textile wet-processing MSMEs run mostly on thermal energy — about 84% of energy in a typical dyeing cluster (SAMEEEKSHA) — from small coal boilers that audits find at 39–70% efficiency. Most of that steam heats water below 100 °C (cotton dyeing needs 80–96 °C), while 60–95 °C effluent goes to drain. Most units see only monthly fuel and power bills, and energy-monitoring tools measure electricity, so the largest cost and emissions source is invisible. Fuel switching is the clear decarbonisation route, but MSMEs cannot tell whether a heat pump pays back, how large it should be, or how to run it: under Maharashtra's tariff, heat-pump heat is cheaper than coal heat during the 9 AM–5 PM solar-hour window and more expensive in the evening peak. Global brands are asking suppliers to phase out coal.

### Solution
A staged decision engine for the process house:
1. **Live monitoring:** 1-minute boiler efficiency, coal/steam rate and MJ per kg fabric per batch, benchmarked against BEE cluster ranges.
2. **Recipe-to-Heat Compiler:** turns tomorrow's dyeing batch plan into a 15-minute heat-demand and hot-effluent forecast by temperature band.
3. **Waste detection & predictive maintenance:** boiler losses, condensate loss, steam-trap failures, boiler and heat-exchanger fouling and heat-pump performance, each priced in kg of coal per day with a predicted maintenance date.
4. **Auto-Pinch:** automated batch pinch analysis that sets the heat-recovery target, sizes storage and places a heat pump correctly.
5. **Electrification Planner:** sizes heat pump, hot-water tank and rooftop solar, and computes the breakeven capex for the owner's payback target — including saying "not yet".
6. **Thermal-Battery Dispatcher:** a daily MILP that makes electric heat in solar hours, stores it, fires the boiler only for steam, keeps every recipe on time and stays within contract demand.
Savings are verified with an IPMVP-style baseline normalised for production; fuel saved, electricity added and rupees are reported separately. Every recommendation is approved by the operator.

### Architecture
Connected products: stack O₂/temperature sensor, feedwater/steam flow meter, RTDs, a Modbus energy meter, fuel and batch logs. Edge: gateway with Modbus/4–20 mA inputs, store-and-forward, MQTT. Apps: TimescaleDB; physics models (recipe heat, boiler efficiency, heat-pump COP, storage); pinch analysis; ML for calibration, forecasting and anomaly detection; MILP dispatcher; M&V; carbon sheet; an LLM that only explains validated numbers. Integrates with the production plan via ERP/CSV export; tariffs are versioned configuration per DISCOM.

### Quantified benefit (reference process house, 8 t fabric/day, estimated)
- Baseline: ~120 GJ coal/day, ~₹1.89 crore/yr fuel, ~3,860 tCO₂/yr, 15.5 MJ/kg fabric [simulated].
- Stages 1–2 (waste fixes + effluent heat recovery): **SEC −22%, ~₹44 lakh/yr, ~840 tCO₂/yr**, ~1-year payback.
- Stage 3 (solar-timed heat pump + storage): **SEC −41%, emissions −35%** (−44% with rooftop solar). The same heat pump run in the evening peak would lose ~₹8 lakh/yr — which is why daily dispatch matters.
- Recipes and throughput unchanged.

### Feasibility & affordability
Retrofit kit estimated ₹2–5 lakh with no change to dyeing machines; Stage 1–2 measures estimated ₹15–40 lakh with ~1-year payback; heat pumps recommended only where the computed breakeven capex is met.

### Sustainability
Direct Scope 1 coal reduction; ~60% lower CO₂ per GJ from heat pumps on today's grid; solar-hour operation supports renewable integration and avoids the evening peak; condensate and effluent heat recovery reduce water and treatment burden; less coal smoke for boiler workers.

### Deployment & scale-up
Pilot in Maharashtra's coal-fired processing clusters (Tarapur–Boisar, Ichalkaranji), then Surat and Tiruppur/Pali by swapping tariff and fuel configuration, then other low-temperature heat MSMEs (dairy, food processing). Entry product: a 4-week Heat X-Ray that pays back from Stage 1 savings; ongoing dispatch, health monitoring and verification by subscription capped at a share of verified savings (to be validated).

### What makes it different
It works on the thermal side most tools ignore; it brings pinch analysis — normally a consultant's tool for large plants — to MSMEs automatically; and it treats fuel switching as a time-dependent daily decision, honest enough to say "not yet".

---

# 21. Assumption registry

| # | Assumption | Value | Source | Confidence | Type |
|---|---|---|---|---|---|
| A1 | Idea deadline | Oct 4, 11:59 PM IST | Official FAQ | High | Fact |
| A2 | MSEDCL ToD windows | Solar 09–17, Peak 17–24, Normal 00–09 | MERC MYT; law-firm/CEEW summaries | High | Benchmark |
| A3 | Solar rebate HT-I | ~15%/~25% FY26–27 (20% annual used) | Secondary | **Medium — verify** | Benchmark |
| A4 | Peak premium HT-I | +20% used (20–25%) | Secondary | **Medium — verify** | Benchmark |
| A5 | HT-I energy charge | ₹8.44/kVAh | Secondary | **Medium — verify** | Benchmark |
| A6 | Thermal intensity | 10–23 MJ/kg (15 used) | Vasudha 2025 | Medium | Benchmark |
| A7 | Boiler × distribution | 55% → 65% after fixes | Sources 39–70% | Medium | Assumption |
| A8 | Share ≤90 °C (incl. preheat) | 50% (compiler gives ~67% cotton mix) | Team | Low — measured by E1/E2 | Assumption |
| A9 | Liquor ratio | 1:8 (range 1:6–1:10 jet/soft-flow) | Team | Low — per machine | Assumption |
| A10 | ΔT_min for pinch | 10 K | Team | Medium | Assumption |
| A11 | Practical recovery | 6.6 GJ/day (~1/6 of theoretical 40 GJ) | Team + time-average pinch | Low | Assumption |
| A12 | Heat-pump COP | 3.5 | Below Energy Innovation 3.7 | Medium | Benchmark-based |
| A13 | HP coverage | 70% of remaining ≤90 °C | Team | Low | Assumption |
| A14 | Tank loss | 3%/day | Team | Low | Assumption |
| A15 | Coal price / GCV | ₹9/kg, 4,500 kcal/kg | Team | **Low — local quotes** | Assumption |
| A16 | Coal EF | 90.6 tCO₂/TJ | CEA v22 Appendix B (Indian coal) | High | Benchmark |
| A17 | Grid EF | 0.675 tCO₂/MWh | CEA v22 (FY 2025-26) | High | Benchmark |
| A18 | Rooftop PV cost | ₹4/kWh | Team | Low | Assumption |
| A19 | Kit cost | ₹2–5 L | Estimate | Low — quotes | Estimate |
| A20 | Stage 1–2 capex | ₹15–40 L | Estimate | Low — quotes | Estimate |
| A21 | Operating days | 330/yr | Team | Medium | Assumption |
| A22 | Ichalkaranji processing units | ~100 | Lok Sabha statement (2022) | Medium | Benchmark |
| A23 | PinCH batch capability | Exists as expert desktop tool | Team knowledge | **Medium — verify** | Benchmark |

---

# 22. Tonight's checklist

1. ☐ **Name locked: UshmaShift** · tagline "Heat has a clock." · ☐ check ushmashift.com/.in and the GitHub handle (if taken, use "UshmaShift Labs", do not rename).
2. ☐ Paste §20 into YouNoodle; trim to field limits.
3. ☐ Attach (if allowed): §10.1 architecture, §13.2 clock-flip table, §13.3 staged table.
4. ☐ Every number labelled; no other teams named.
5. ☐ All 3 members accepted on YouNoodle.
6. ☐ **Submit by 10:00 PM**; confirm "Submitted" tag and email.

---

# 23. Non-negotiables

1. Challenge 4; textile wet processing; Maharashtra (Tarapur–Boisar, Ichalkaranji) default; Surat scale-up.
2. Thesis: **move heat across temperature and time** — recipe compiler, pinch, electrification decision, thermal-battery dispatch.
3. Never state heat-pump savings without the operating window.
4. Fuel, electricity, ₹ always separate; breakeven capex instead of guessed payback.
5. Labels on every number; no fabricated validation; no naming other teams.
6. Physics/pinch/MILP compute; ML calibrates and forecasts; LLM explains.
7. Recipes and throughput are hard constraints.
8. Evaluation before detection code; injector ≠ detector author.
9. Scope per §8; add nothing to MVP without removing something.

---

# Appendix A — Foundry research (v1–v3, fallback only)

**Use only if the team abandons the pivot. Expect a crowded field.**

| Fact | Value | Source |
|---|---|---|
| Kolhapur cluster electricity | ~1,185 GWh/yr (2014, old) | SAMEEEKSHA newsletter |
| Unit SEC | 1,000–1,200 kWh/t good castings; melting 600–700 kWh/t | SAMEEEKSHA cluster profile |
| Theory / best Indian | 396 kWh/t to 1,500 °C / ~584 kWh/t | SAMEEEKSHA guide / BEE mapping |
| SCR → IGBT | ~680 → ~540 kWh/t | SAMEEEKSHA Agra DPR |
| Slag penalty | ~10 kWh/t per 1% slag | SAMEEEKSHA guide |
| Open-bath radiation (1 t, 1,500 °C) | ~47–63 kW (physics estimate) | Our calculation |

- v3 reference foundry [estimated]: SEC 1,138 → 1,092 kWh/t (−4.0%); energy charge −8.1% (~₹19.4 L/yr), of which ToD shifting saves ₹ but **zero kWh**; ~79 tCO₂/yr.
- CBAM: definitive iron & steel scope counts direct emissions and covers few finished castings → not a lever for induction foundries.
- Public competitors: **EcoCast AI** (Kolhapur, furnace twin, ToU scheduler, CBAM ledger); **UrjaLens** (foundry digital twin, constraint-aware ToD heat scheduler, waste detectors, IPMVP Option B, APFC, Tamil/English WhatsApp, carbon passport).
- Only remaining foundry differentiators: plant-level multi-furnace contract-demand scheduling under the current MERC tariff, and **charge-mix optimisation** (scrap/pig iron/ferroalloy blending LP linked to holding and slag energy).

# Appendix B — Ideas considered and dropped

| Idea | Why dropped |
|---|---|
| NILM/energy fingerprinting | No core job in the thermal product; replaced by recipe compilation |
| Composite "Energy Health Score" | Arbitrary weights; replaced by MJ/kg vs cluster benchmarks |
| CBAM-led carbon pitch | Weak for induction foundries; textile carbon pitch is buyer/brand-led |
| Changing region within foundries | Does not change the idea judges score |
| Full autonomous control | Trust and safety; advisory first |
| Peer benchmarking, financing package | Need many plants; roadmap |

---

# Sources

- Yuva Yodha official site, challenges, FAQ — https://www.yuvayodhatech.com/ · /challenges · /faq
- Public Challenge-4 repos (internal reference): github.com/Arkz-Deepak/yuva-yodha-hackathon · github.com/Hemanth-Chilakala/urjalens
- SAMEEEKSHA: Jetpur, Tirupur, Ludhiana cluster profiles; Pali DPRs; Surat 3/4 TPH boiler DPRs; Kolhapur profile, newsletter, best-practice guide; Agra profile
- BEE: Surat and Solapur situation analyses; Pali case material; Foundry Sector Energy Mapping
- Vasudha Foundation: *Electrifying the Textile Industry* (Jul 2025); *Electrification of Textile Heat*
- Energy Innovation: *Electrifying Industrial Heat in India*
- Global Efficiency Intelligence: textile heating electrification in India; demand response for textile heating in SE Asia (2025)
- Good Business Lab via IDR (2025): dyeing MSME audits
- Mongabay India (Feb 2024): Surat textiles, common boilers, brand pressure
- Apparel Impact Institute: textile heat-pump pilot grants
- MPCB consent agenda records (Tarapur textile units, coal boilers); Lok Sabha statement on Ichalkaranji (2022)
- MERC Case 75 of 2025 (post-remand, 25 Mar 2026); CEEW tariff analysis
- CEA CO₂ Baseline Database v22 (Aug 2026); Apparel Impact Institute, steam heat pump lessons (Jul 2026); IIT Madras IEAC audit of a Tiruppur dye house (2022: Indonesian coal ₹11/kg; ₹63 L/yr savings for ₹20.5 L); IPCC 2006 emission factors; GHG Protocol; EVO IPMVP
- Pinch analysis method: Linnhoff/Kemp, *Pinch Analysis and Process Integration* (problem table, time-slice batch models, heat-pump placement across the pinch)
- Foundry-Planet (Jul 2026): CBAM and foundries
