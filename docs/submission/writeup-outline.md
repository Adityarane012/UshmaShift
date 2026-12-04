# Write-up outline (draft starts Sat 5 Dec)

One PDF covers five of the six required deliverables; the repository and the video cover the prototype. Length, format
and field limits are **not confirmed**: check the submission page before writing to length.

Rules for the text:
- Copy every figure from `docs/NUMBERS.md` with its tag and its conditions. Nothing from memory, and nothing from the
  master brief's old results, deck or form-answer sections: they predate wheeling and the demand charge.
- All plant figures are simulated or estimated for an assumed plant. There is no plant data. Say it on page one.
- Moving load in time saves rupees, not kWh. Fuel saved, electricity added and rupees stay separate.
- Say what is designed and not built wherever it comes up.

## 1. Problem, users, mechanism and assumptions (deliverable 1)
- Problem: the sourced facts of PROJECT.md section 2, keeping their framing.
- Users and their decisions: PROJECT.md section 3. The operator mobile view and the buyer's carbon sheet are not built.
- Mechanism, one paragraph each: recipes to heat; pinch on effluent; the clock (tariff windows, wheeling, demand
  charge); heat pump and tank; boiler watching; savings check against a production-normalised baseline.
- Assumptions: a short table of the ones that move the answer (coal price, contract demand and billing rule,
  efficiencies, low-temperature share, recovery share, COP). Sources: `config/`, NUMBERS sections 1 and 5.
- Fit with Indian SMEs: no new controls on dyeing machines; tariffs and fuels are configuration; "not yet" is an answer.

## 2. Architecture and integration (deliverable 2)
- Built: engine (pure library) to API to web, with saved results so the app runs without the engine. Diagram:
  PROJECT.md section 6.
- Designed, not built: sensors to 4G gateway to MQTT to storage; topic list in PROJECT.md section 6; ERP or CSV batch
  plan into the recipe compiler. The prototype reads the batch plan from a YAML file; there is no CSV importer and no
  Modbus code.
- Human approval: recommendations only; nothing writes setpoints.
- Provenance: every number carries its tag from the engine to the screen. No language model produces a number; the
  prototype uses none.

## 3. Design artefacts (deliverable 3)
- Screenshots of every screen at 1280×720.
- Data model drawn from `engine/ushma/types.py`.
- Sensor deployment schematic and sensing list: stack temperature and O₂; feedwater or steam flow; temperature probes
  on tank, effluent, fresh water and traps; Modbus energy meter; 4G gateway; batch plan and fuel log.

## 4. The prototype and how to run it (deliverable 4)
- What exists and what does not: the table in README.md.
- Quick start and the guided walk: README.md. A simulated plant; no hardware.

## 5. Quantified improvement against a defined baseline (deliverable 5, largest scoring weight)
- Define the baselines first: "today" (as the plant runs now); "after boiler fixes and effluent recovery" (the
  dispatcher's "no heat pump"); "heat pump run on demand".
- Energy per kg and CO₂, absolute (NUMBERS section 5) and as changes (section 10).
- Money, in this order: coal saved by Stages 1 and 2 (sections 4 and 10; equipment cost not modelled), then daily
  dispatch (sections 6, 7 and 10), then the heat pump with its condition (sections 3 and 4).
- Two yearly heat-pump figures exist and differ. The buy decision rests on the planner's net saving and most-to-pay
  (section 4), a top-down yearly estimate. The evaluation's median day times operating days (section 10) is evidence of
  how the plant would be run, solved slot by slot on simulated days. Never add them or swap one for the other.
- Throughput and quality: no batch moved, no bath cooler, fabric per day unchanged; the delay example (section 6).
- Evidence: 30-day evaluation (section 7), sensitivity to the contract demand (section 8), detector recall and
  precision, savings-check error. Not a blind test: say so.
- Verification method: production-normalised baseline (SPEC section 10).

## 6. Deployment and business model (deliverable 6)
- Segment: coal-fired textile processing clusters in Maharashtra first; other states need their tariff and fuel
  configuration, and the tariff must be checked against the regulator's order.
- Steps: baseline weeks, boiler fixes, effluent recovery, then the heat pump only if a quote is under the computed price.
- Install cost: sensing kit range (section 10), an estimate with no vendor quote.
- Payback: for the heat pump, the target and the most to pay (section 4). **No payback figure exists for the kit or for
  Stages 1 and 2**, because their equipment cost is not modelled; say that vendor quotes are the next step.
- Commercial model and scale-up: proposal, to be validated with plants.

## 7. Limits
- Assumed plant, no measured data; the evaluation is simulated and not blind.
- The billed-demand rule is an assumption (Circular 347, not read); the eleven-month ratchet is not modelled.
- The heat pump result holds only if the plant already holds the assumed HT contract.
- Duties, taxes, maintenance and capital are not in the savings.
- Not built: live monitoring, indirect boiler efficiency, operator mobile view, carbon sheet, language-model notes,
  machine-learned calibration, other states' tariffs, heat-pump and pump health.

## Still to be decided by the team
| # | Question |
|---|---|
| A | What the submission page asks for: deadline and time zone, video length and format, write-up format and limits |
| B | How the judges get the code (the repository is private) |
| C | Carbon sheet in or out |
| D | Whether to quote an equipment cost range for Stages 1 and 2. The only one in hand is an unquoted team estimate (master brief, assumption A20) |
| E | What the terms' bar on "unauthorized AI-generated content" allows, and how AI assistance is to be declared (docs/HANDOFF.md section 3) |
