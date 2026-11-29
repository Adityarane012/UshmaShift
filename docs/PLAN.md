# PLAN.md — the whole build, phase by phase

Written 12 Nov 2026. Deadline **7 Dec 2026, 23:59**. One person covers all roles (D23).
This file says *what gets built when, how each piece is tested, and what gets cut first*.
Formulas live in `SPEC_MODELS.md`, reasons in `DECISIONS.md`, screen detail in `UI_SPEC.md`.

Rule carried from `PROJECT.md`: **nothing moves up a tier without something moving down.**

---

## 0. Calendar

Exams: **19, 23, 25, 27 Nov · 2, 3 Dec.** Full build days are the ones before the 19th and after the 3rd.
Days between exams are study days with at most one small, self-contained unit in the evening.

| Date | Day type | Phase |
|---|---|---|
| Thu 12 Nov | half | 1 — batch plan, E1 start |
| Fri 13 Nov | full | 1 — E1 finish |
| Sat 14 Nov | full | 2 — dispatcher LP + baselines |
| Sun 15 Nov | full | 2 finish (re-plan, infeasibility) · 3 — scenario JSON, API |
| Mon 16 Nov | full | 3 finish · 4 — web foundation |
| Tue 17 Nov | full | 4 — Dispatcher screen |
| Wed 18 Nov | half (exam eve) | 4 — landing static frame, slice hardening → **M1** |
| Thu 19 Nov | exam | — |
| Fri 20 Nov | full | 5 — planner engine + Planner screen |
| Sat 21 Nov | full | 5 — Owner Overview → **M2 (all never-cut items done)** |
| 22–27 Nov | exams 23, 25, 27 | 6a, 6b in evenings of 24 and 26 only |
| Sat 28 – Mon 30 Nov | half days | 6c, 6d, 6e |
| Tue 1 Dec | evening | 6f |
| 2–3 Dec | exams | — |
| Fri 4 Dec | full | 7 — 30-day evaluation, evidence, carbon |
| Sat 5 Dec | full | 8 — polish, operator view, drills |
| Sun 6 Dec | full | 9 — freeze, video, write-up, package |
| Mon 7 Dec | buffer | submit by noon; 12 h of slack before the deadline |

**Milestones**
- **M1 (18 Nov) — vertical slice.** Demo steps 1–4 run end to end from scenario JSON: recipe → heat → dispatch → delay re-plan, on the Dispatcher screen.
- **M2 (21 Nov) — P0 complete.** Everything on the never-cut list exists and is tested. If the project stopped here it would still be submittable.
- **M3 (4 Dec) — evidence.** One command produces the 30-day evaluation table.
- **M4 (6 Dec) — frozen.** Video recorded, package assembled.

---

## 1. How we work (applies to every phase)

**Definition of done for any unit**
1. Test written first, including the edge cases listed for that unit below.
2. `pytest engine/tests -q` green, `test_golden.py` untouched.
3. Docstring carries equation, units and SPEC section. No number typed into code or UI.
4. Any new config value is a tagged mapping with `provenance: assumption` and a `TODO verify`.
5. One commit per finished unit on a short branch, merged to `main` only when green.
6. If a model changed: SPEC and DECISIONS updated in the same commit.

**Test layers**
| Layer | Tool | What it proves |
|---|---|---|
| Golden | pytest | SPEC §9 rows, typed from the spec |
| Parity | pytest | engine equals `reference/golden.py` to 1e-9 |
| Unit + edge | pytest | each module's boundaries (lists per phase below) |
| Property | pytest, seeded `random` | conservation laws hold on 200 random inputs (no new dependency) |
| Contract | pytest + JSON walk | every number crossing the API is a `Valued`; scenario JSON matches schema |
| Freshness | pytest | regenerating `data/scenarios/` is byte-identical to what is committed |
| UI unit | Vitest | formatters, offline fallback, plan diff |
| UI end-to-end | Playwright | demo script click-through, API-down, reduced motion, 360 px width, keyboard only |
| Static guards | grep-based tests | no raw hex in components, no numeric literals beside units, no `gsap`/`lenis` outside `(landing)` |
| Demo drill | by hand | the 6-minute script, timed, on the presenting laptop, Wi-Fi off |

**Conservation laws used by property tests** (cheap and catch most physics bugs)
- E1: Σ slot heat = Σ batch heat. eligible + boiler_only = total. low + mid + high = total.
- E5: every slot, supply = demand (invariant 3 — never unmet, never shifted). Σ charge − Σ discharge − losses = 0 over the cyclic day.
- E5: same demand in ⇒ same fuel + heat-pump heat out, whatever the tariff. Only rupees and timing may move (invariant 2).
- Pinch: Q_h,min + hot duty = cold duty + Q_c,min.

---

## 2. Things the plan already knows will happen (read before Phase 2)

**R1 — resolved by D26.** The dispatcher electrifies what is cheaper, credited up to 80 °C; demo step 3 rewritten.
Original note kept below.

**R1 (original) — the dispatcher will electrify far more than the planner says.** Under D17 about 94% of bath heat on the
reference recipes is eligible. Heat-pump heat bought at the normal rate costs about ₹705/GJ direct
(277.78 / 3.5 × 8.884), which beats coal at ₹737/GJ. So the LP will run the heat pump roughly 00:00–17:00,
not only 09:00–17:00, and leave the boiler nearly idle. Consequences:
- Stage 3 fuel in the dispatcher will be well below the golden 63.4 GJ/day. D18 says they differ; the size
  of the gap will surprise a jury unless we explain it first.
- The night-time margin is thin and flips at coal ≈ ₹8.6/kg. That is a good live demo ("the plan changes
  with the coal price"), but demo step 3 in `PROJECT.md §9` ("charges 09–17 only") will be wrong as written.
- "Boiler below 30% load" will fire on most slots.

**Decision needed before Phase 2 ends (proposed D26).** Pick one:
1. **Accept it (recommended).** Show the result as it is, rewrite demo step 3, and present the idle boiler as
   the finding. Add one realism limit: `preheat_max_temp_c` (assumption, e.g. 80 °C) so a 90 °C tank is not
   credited with heating a bath to 90 °C. This narrows the gap for a physical reason.
2. Cap heat-pump energy at the planner's 18.6 GJ/day. Matches the deck, but it is an arbitrary constraint
   and the optimiser stops being an optimiser.

**R2 — the kVA cap never binds on the reference plant.** Base load is about 50 kW average against a 600 kVA
contract. The constraint is implemented and tested, the UI shows "checked — headroom N%", and one
alternate scenario (`contract_kva: 250`) exists purely to show it binding.

**R3 — new inputs the engine needs that are not in config yet.** Each is added as an assumption and listed
in the phase that needs it: machine heat-loss UA, ambient temperature, c_p of steel/cotton/polyester,
base electrical load shape, boiler cleaning cost, fault magnitudes.

**R4 — two things only a human can do.** Transcribe the BEE Guide Book 2 worked example from the book
(E2 unit test), and check the textbook four-stream pinch case against its source (D24).

---

## Phase 0 — Foundation ✔ done 12 Nov
Config loader with tagged values, tariff, boiler heat cost, heat pump, storage, carbon, planner staged
model, pinch problem table, water-only recipe heat. 68 tests: every SPEC §9 row plus parity.

---

## Phase 1 — Heat forecast: batch plan + E1 compiler · ✔ done 12 Nov · P0

**Result (D27):** 14 batches, 8,000 kg, 52.3 GJ/day of bath heat, 91% heat-pump eligible. Peak demand
2,344 kW_th against a 605 kW_th average — see R5 below. Drains are emitted for every bath, cold ones included.

**R5 — resolved by D28** (rating 2,500 kW_th, warning not constraint). Original note:
**R5 — peak demand exceeds the boiler rating (found in Phase 1, blocks Phase 2).** Every one of 200 seeded
days peaks above the 1,500 kW_th rating. A hard boiler-capacity constraint would make the "no heat pump"
baseline infeasible on every day. Options: (1) **recommended** — no boiler-capacity constraint in P0;
report "demand above boiler rating in N slots" as a warning next to the low-load warning; the tank
shaving these peaks then becomes a visible benefit. (2) Raise the rating until it fits (hides the
problem). (3) Limit ramps to available steam, which lengthens batches — a simulator feature, not P0.

**Goal:** one committed reference day of batches, compiled into 96 slots of heat demand and effluent.

**Build**
| File | Content |
|---|---|
| `config/plant_reference.yaml` | add `thermal:` block — `ambient_temp_c`, `cp_steel_kj_per_kg_k` (0.50), `cp_fibre_kj_per_kg_k` per fibre (cotton 1.30), `ua_kw_per_k` per machine type; add `recipe_ids` allowed per machine type (HTHT recipes only on `htht`) |
| `types.py` | `BatchPlan`, `StepHeat`, `DemandSlot(slot, eligible_kwh_th, boiler_only_kwh_th, low/mid/high_kwh_th)`, `CompiledDay(slots, effluent, per_batch, warnings)` |
| `config.py` | `load_batch_plan(name)` |
| `simulate.py` | `generate_batch_plan(plant, recipes, seed)` — only the day generator for now |
| `config/batch_plan_reference.yaml` | generated from a fixed seed, **hand-reviewed**, committed (D22) |
| `recipes.py` | `step_heat()`, `compile_batch()`, `compile_day()` per SPEC §5 + D17 |

**Edge cases — batch plan generator**
- Same seed → byte-identical plan. Different seed → different plan.
- Total fabric is exactly the plant's `fabric_t_per_day` (last batch trimmed, never rounded away).
- No two batches overlap on a machine, including drain time. No batch exceeds machine capacity.
- Fibre mix lands within ±5 points of config. HTHT recipe never placed on a non-HTHT machine.
- A plant with one machine, and a plant whose capacity cannot reach the daily tonnage → clear error, not a loop.

**Edge cases — E1**
| Case | Expected |
|---|---|
| Step with target = fill (cold rinse), ramp 0 | zero heat, zero heating time, no division by zero; hold still occupies the machine |
| Target exactly 90 °C | 100% eligible |
| Target 90.5 °C | split at 90; boiler share = 0.5 / (T − fill) |
| HTHT 130 °C from 30 °C | 60% eligible, 40% boiler-only |
| Fill above 90 °C | 0% eligible |
| Recipe ramp faster than machine `max_ramp_c_per_min` | clamped to the machine; same energy, longer time; warning recorded |
| Heating shorter than one slot / spanning 3 slots / ending exactly on a boundary | Σ slots = step heat to 1e-9 |
| Batch running past 24:00 | wraps to the start of the same cyclic day (matches `soc_0 = soc_96`); flagged `wraps_midnight` |
| Hold loss on a 60 °C bath vs a 98 °C bath | first eligible, second boiler-only (D17) |
| Bath at ambient | zero hold loss, never negative |
| Partial load (400 kg in a 1000 kg machine) | liquor scales with kg; machine-mass heat does not |
| kg = 0, kg > capacity, unknown recipe, unknown machine | `ValueError` naming the batch |
| Two batches overlapping on one machine | `ValueError` naming both |
| Empty plan (holiday) | 96 zero slots, no error |
| Water-only mode on the golden case | 54.4 GJ (SPEC §9) — same function, flags off |
| Drain events | one `EffluentSlot` per step with a drain above ambient; volume = liquor; slot = end of hold |

Property tests: energy conservation on 200 random plans; doubling kg doubles liquor heat exactly;
shifting every start by k slots rotates the demand vector by k and changes no total.

**Exit:** `compile_day(reference plan)` total is within the sourced 10–23 MJ/kg fuel range after dividing by
η; band chart data exists; all cases above pass.
**Record:** E1's eligible share on the reference day, in DECISIONS (it feeds R1).

---

## Phase 2 — Dispatch: E5 LP, baselines, re-plan · ✔ done 12 Nov · P0

**Result (D26, D28, D29):** reference day ₹30,013 vs ₹33,674 (no heat pump) and ₹32,867 (run on demand); solve ≈ 0.3 s;
heat pump binding in 59 slots, zero in the evening peak; peak boiler output 665 vs 2,262 kW_th. Every edge case
below is a test in `test_dispatch.py`. `python -m ushma.scenarios dispatch [--delay … --by … --coal … --month …]`
prints the comparison. Open: Q13 (heat outside the recipes).

**Goal:** a daily plan that beats both baselines on rupees, re-solves in under 2 s, and never crashes.

**Build**
| File | Content |
|---|---|
| `pyproject.toml`, `THIRD_PARTY.md` | add `pulp` |
| `config/plant_reference.yaml` | `electricity.base_load_shape` (24 hourly weights, assumption) |
| `types.py` | `DispatchInput`, `DispatchPlan(slots, totals, warnings, binding, status)`, `DispatchTotals` with **separate** `fuel_gj`, `hp_elec_kwh`, `cost_rs`, `co2_t`, `peak_kva`; `PlanDiff` |
| `dispatch.py` | `recovered_profile()` (D18), `solve()` (LP, SPEC §8 P0), `baseline_no_heat_pump()`, `baseline_run_on_demand()`, `diff_plans()`, `explain_infeasible()` |

**Formulation notes**
- Variables per slot: `hp_kw_th`, `ch`, `dis`, `soc`, `b_mid`, `b_high`. Electric power is `hp_kw_th / COP`, never a second variable.
- Tie-breaking: add 1e-6 × Σ|change in heat-pump power| so equal-cost plans come out smooth and identical on every run. Test that it never changes cost beyond 0.01%.
- Baseline (b): heat pump follows eligible demand slot by slot up to capacity, no tank.
- Infeasibility: solve an elastic copy with slack on each constraint family; report the family with slack in plain words plus the slots affected.

**Edge cases — E5**
| Case | Expected |
|---|---|
| Flat tariff | cost within 0.1% of baseline (b); time-shift value ≈ 0 (the tariff, not the tank, creates the value) |
| Tank volume 0 | plan equals baseline (b) wherever that is cheapest; no division by zero |
| Heat pump capacity 0 | plan equals baseline (a) exactly |
| Coal at ₹5/kg | heat pump never runs; status says so ("not yet" at dispatch level) |
| Coal at ₹12/kg | heat pump runs more, evenings included; the demand charge may still hold it below capacity (D47) |
| Coal at the night flip price (≈ ₹9.4, D47) | deterministic output on repeated runs |
| Contract kVA below base load | infeasible → "contract demand", slots listed; the plan and both baselines (D44) |
| Contract kVA just above base load | heat pump throttled in those slots; `binding` lists the kVA cap |
| Boiler-only demand above boiler rating in a slot | warning "Demand above boiler rating in N slots"; never infeasible (D28) |
| Eligible demand spike above heat pump + tank | the boiler serves the rest; no "heat supply" infeasibility exists in P0 (D29) |
| Tank loss 0 and loss 3%/day | cyclic SoC closes; no simultaneous charge and discharge above 1e-6 |
| Zero-demand day | nothing runs or burns; cost is the demand charge alone (D47) |
| Batch wrapped past midnight | solved as part of the cyclic day |
| Seasonal table, month 11 | uses `oct_mar` multipliers |
| CBC time limit hit (forced with a 0.001 s limit) | returns best found, `status: time_limit`, no exception |
| Recovered heat ≥ eligible demand in a slot | clipped to demand; remainder is not banked |

Invariant tests: supply = demand in all 96 slots; total heat delivered identical across plan and both
baselines; plan's fuel + heat-pump heat differ from baseline (b) only by tank losses, and that
difference is reported as extra kWh, never as a saving.

**Re-plan (demo step 4):** `solve()` on the delayed batch plan; `diff_plans(old, new)` returns the slots
whose heat-pump, tank or boiler values moved by more than 1 kW. Test: delaying three batches by 3 h keeps
total kg and total heat unchanged, and the diff is non-empty.

**Exit:** on the reference day E5 beats (a) and (b) on rupees; solve < 2 s; the R1 decision is recorded as D26.

---

## Phase 3 — Scenario JSON + API · ✔ done 13 Nov · P0

**Result (D30–D32):** four generated files in `data/scenarios/`, nine routes, `web/lib/types.ts`; 302 tests
(237 engine, 65 API). Live responses equal the committed files; every number is tagged; nothing writes.
Not done: `tsc` check of `types.ts` (needs the Phase 4 web toolchain).

**Goal:** the contract between engine and UI is frozen, and the UI can run with the server off.

**Build**
| File | Content |
|---|---|
| `scenarios.py` | `python -m ushma.scenarios build` → `data/scenarios/*.json` |
| `data/scenarios/` | `reference_day.json` (plant inputs, tariff, compiled demand, plan, baselines, staged plan), `delay_3h.json` (pre-solved disruption), `planner_grid.json` (coal 7–12 in 0.5 steps × window × payback 2–6 yr), `kva_tight.json` (R2) |
| `api/schemas.py` | pydantic mirror of `types.py`; every numeric leaf is `Valued` |
| `api/routes/` | `overview.py`, `dispatch.py` (`GET /dispatch`, `POST /dispatch/replan`), `planner.py` (`POST /plan`), `recipes.py`, `health.py` |
| `api/provenance.py` | rule table: engine output → `estimated`; simulator output → `simulated`; config passthrough keeps its own tag |
| `web/lib/types.ts` | hand-written mirror, same commit |

**Why precompute the planner grid:** the Planner's sliders must work with the API down, and the UI may not
calculate. The UI snaps to the nearest grid point offline and labels it "offline scenario".

**Edge cases — contract and API**
- A recursive walk of every response and every scenario file fails on any bare number outside an allow-list (`slot`, `seq`, ids, counts).
- Provenance is never upgraded: an output computed from any `assumption` input cannot be `measured`.
- Regenerating scenarios twice is byte-identical (sorted keys, fixed float rounding, no timestamps inside the data).
- Committed JSON equals regenerated JSON (freshness test) — stops a stale demo file.
- `POST /dispatch/replan` onto an occupied machine, with an unknown id, or outside the delay limits → 422 with the
  reason; never a 500. A batch delayed past midnight is accepted with a warning (D27).
- Infeasible plans return 200 with `status: infeasible` and the plain-words reason.
- `POST /plan` outside slider ranges → 422. Coal price 0 → 422.
- CORS allows only the local web origin. No endpoint writes anything (invariant 9).

**Exit:** `/docs` shows every route; contract and freshness tests green; `web/lib/types.ts` compiles against the JSON.

---

## Phase 4 — Web foundation + Dispatcher screen · ✔ done 13 Nov · P0 → M1 reached

**Result (D34):** landing static frame and the Dispatcher, live or offline. Demo steps 1–4 pass end to end in both
modes (46 slots change after delaying B01–B03 by 3 h). Tests: 317 pytest, 49 Vitest, 31 Playwright (+3 live-only
skips offline), axe clean on every page. Not built: Modify (needs engine support), hourly toggle (UI calculation).
**Follow-up (D35):** npm 11.21.1 replaces the legacy-peer workaround; Motion added; the landing day hero (P1, D14's
1-day slot) is built, so it leaves the cut list.

**Goal:** the screen the whole pitch stands on. Detail in `UI_SPEC.md §4.2`.

**Build order** (each step renders something real before the next starts)
1. Next.js app, Tailwind, `lib/tokens.css`, fonts, app shell (rail, top bar).
2. `lib/api.ts` with offline fallback and the "offline scenario" badge; `lib/format.ts` (Indian numbering).
3. `components/ui/Valued.tsx` + `ProvenanceChip` — the only way a number reaches the screen.
4. `components/charts/TariffRibbon.tsx` — shared 00–24 scale used by every time chart.
5. Dispatcher: supply stack, tank line, baseline table, constraint list, Accept / Modify / Reject.
6. "Simulate a delay": calls re-plan (or loads `delay_3h.json` offline), animates only the slots that moved.
7. `app/(landing)/page.tsx`: static final frame only (D22).

**Edge cases — UI** (Vitest + Playwright)
- API down at load, and API dying mid-session → page still renders from JSON, badge appears, no blank chart.
- Infeasible plan → red-tinted explanation card in place of the chart; Accept disabled with the reason.
- Plan where the heat pump never runs → empty-state copy, not an empty chart.
- Number formatting: 0, negatives (true minus sign), 99,999 → ₹1.0 L boundary, 1 crore boundary, `null`.
- 360 px, 768 px, 1280 px, 1920 px: no horizontal scroll; ribbon and chart stay aligned to the pixel.
- `prefers-reduced-motion`: no transitions, final states shown.
- Keyboard only: every control reachable, visible focus ring, chart has a data-table alternative.
- Double-click on "Simulate a delay" → one request, button shows progress.
- Static guards: no hex literal under `components/` or `app/`; no digit sequence next to a unit string in JSX.

**Exit (M1):** demo steps 1–4 clicked through from a cold start with Wi-Fi off.

---

## Phase 5 — Planner + Owner Overview · ✔ done 23 Nov (2 days late: exams) · P0 → M2 reached

**Result (D36):** `planner.verdict` / `flip_coal_rs_per_kg` in the engine; Overview and Planner screens, live and
offline; the offline view proven equal to the live engine at every grid point and window (sizing for Normal and Peak
needs the live engine, D36). Tests: 352 pytest, 79 Vitest, 115 Playwright
(+9 live-only skips offline), axe clean. Tagged `m2-p0-complete` locally. Next.js later upgraded to 16.4.6 (D37).

**Build**
| File | Content |
|---|---|
| `planner.py` | `verdict(plan, quote_rs)` → `go` / `go_if_at_most` / `not_yet`; `sensitivity_grid()`; ranked "do these first" list by net ₹/yr |
| `web/app/(app)/planner/` | coal slider, window toggle, payback slider, vendor-quote input, verdict card, breakeven + payback (D20) |
| `web/app/(app)/overview/` | SEC hero, clock-flip bars, heat clock, KPI tiles, ranked actions |

**Edge cases — E4**
| Case | Expected |
|---|---|
| Coal ₹7 | `not_yet`, breakeven ≤ 0 shown as "no price works yet", never a negative rupee target |
| Coal ₹12 | `go_if_at_most` with a breakeven above the ₹9 case |
| Quote empty | breakeven only; no payback line |
| Quote 0 or negative | input rejected inline |
| Quote = breakeven exactly | `go`, payback = target |
| Quote above breakeven | `go_if_at_most`, shows the gap in rupees |
| Net saving ≤ 0 with a quote | payback shown as "never", not ∞ or a negative number |
| Peak window selected | negative net shown in `peak` colour with the sentence "running at 8 PM costs more than coal" |
| PV toggle | uses `pv_rs_per_kwh`; CO₂ uses the PV case |
| Slider dragged fast | one request in flight; stale responses dropped |
| Verdict flips while dragging | card cross-fades once, no flicker at the threshold |

**Exit (M2):** every never-cut item exists: golden tests, E1, E5 + baselines, E4 breakeven, Dispatcher
screen, provenance tags. Tag the commit `m2-p0-complete`.

---

## Phase 6 — Exam-window units · 22 Nov – 1 Dec · P1

One unit per sitting, each ≤ 3 hours, each merged alone with its tests. **Never leave one half-done on `main`.**
If a sitting is lost to study, the unit is dropped in the cut order, not carried over.

**Status (28 Nov): built, except 6d's indirect efficiency (waits on Q17). Evaluation run once (`eval/reports/final.md`);
Recipe & Pinch, Health and Evidence screens built. Not built: carbon sheet, operator view, demo mode. See `docs/HANDOFF.md`.**
Original plan: runs as **two Claude Code sessions** (D40): Session A = 6a, 6b, 6c; Session B (fresh session) =
6d, 6e, 6f, then the local tag `detectors-frozen`. Prompts: `docs/handoff/phase6-session-a.md`, `phase6-session-b.md`.
Session B needs the BEE Guide Book 2 Ch. 2 PDF in `docs/` (Q17). Handoff state: `docs/HANDOFF.md`.

| # | Date | Unit | Edge cases |
|---|---|---|---|
| 6a | 24 Nov | **E3**: composite curves + time-slice cascade + required tank | single stream; hot only; cold only; ΔT_min 0; ΔT_min larger than any driving force (recovery 0); two streams with identical temperatures; curves monotone and ending at total duty; slice of 24 h reproduces the time-average result; slice of 1 h recovers ≤ time-average; placement check per SPEC §6 |
| 6b | 26 Nov | **Recipe & Pinch screen** | Gantt with one batch, with 20 batches, with a midnight wrap; empty plan; curves with no overlap region |
| 6c | 28 Nov | **SIM boiler telemetry + fault injection** (injector sitting — no detector code open) | seed determinism; no evaluation seed anywhere in the repo (it is generated after the `detectors-frozen` tag into a file outside the repo, D40); fault at t=0, at the last minute, overlapping faults; sensor dropout (NaN run), stuck sensor, spike |
| 6d | 29 Nov | **E2** indirect efficiency + waste events (detector sitting — injector code closed) | BEE worked example ±0.5 pp (R4); O₂ = 21% and O₂ > 21% → rejected, not ∞; O₂ = 0; stack below ambient; boiler off (no flow) → no efficiency reported; NaN gaps skipped, never interpolated across more than 5 min; event de-bounce so one fault is one event |
| 6e | 30 Nov | **E6** fouling trend + Health screen | flat trend → no date; falling trend → no date; < 7 days of data → "not enough history"; cleaning event resets the baseline; load or O₂ change is not mistaken for fouling (residual, not raw stack temperature); predicted date in the past → "overdue" |
| 6f | 1 Dec | **M&V** baseline regression | < 14 baseline days → refuses; CV(RMSE) > 20% → reports "baseline too noisy to claim savings"; kg and compiled heat collinear → falls back to one regressor with a note; negative savings reported as negative; interval always shown with the point value |

Open-source oracle for 6a (optional, test-only): OpenPinch on the golden and textbook cases (D15).

---

## Phase 7 — Evidence · 4 Dec · P0 for the table, P1/P2 for the rest → M3

**Build**
| File | Content |
|---|---|
| `evaluate.py` + `python -m ushma.evaluate` | 30 seeded days with batch slips; dispatcher vs (a) and (b); median and P10–P90 of ₹, GJ, tCO₂, peak kVA; E1 MAPE; E2/E6 scores if built |
| `carbon.py` + carbon sheet | Scope 1 and 2 per kg fabric, factor versions, biogenic line left empty |
| `web/app/(app)/evidence/` | evaluation table, M&V chart, **assumption register** rendered from `Plant.inputs` |
| deck / write-up numbers | replaced from the evaluation output (D18) |

**Edge cases — evaluation**
- Same seeds, same disruptions for all three strategies (paired comparison); a test asserts the demand vectors are identical per day.
- A day where the dispatcher loses to a baseline is kept and shown, not dropped.
- An infeasible day is counted and listed, not silently skipped.
- Rerun is byte-identical.
- Savings are reported as ₹, fuel GJ and added kWh in separate columns (invariant 2); no column called "energy saved by shifting".

**Exit (M3):** one command writes `data/evaluation/summary.json` and the table renders from it.

---

## Phase 8 — Polish and drills · 5 Dec · P1/P2

In this order; stop when the day ends.
1. Full demo script, timed, three times. Fix what stumbles.
2. Accessibility pass: axe on every screen, contrast check on `muted` text, keyboard walk.
3. Performance: no chart re-render on hover; landing hero < 150 KB; first screen < 2 s on the presenting laptop.
4. Operator mobile view (P2).
5. Landing animation (P1, only if 1–3 are clean; otherwise the static frame ships).
6. LLM shift note (stretch): generated from structured fields; every number in the text is checked against those fields and the note is dropped if any differs (invariant 1).

**Failure drills** (do each once, on the presenting machine)
| Drill | Pass condition |
|---|---|
| Kill the API mid-demo | UI keeps working, badge appears |
| Wi-Fi off from boot | fonts, charts and data all load |
| Browser zoom 125% and 150% | no overlap, ribbon aligned |
| Projector resolution 1280×720 | Dispatcher fits without scrolling |
| Cold start of everything | under 60 s with two commands |
| Wrong day's JSON committed | freshness test fails loudly |

---

## Phase 9 — Freeze and submit · 6–7 Dec

The six required deliverables, and where each comes from:
| # | Deliverable | Source |
|---|---|---|
| 1 | Write-up: mechanism, assumptions, fit with Indian SMEs | `PROJECT.md`, `DECISIONS.md`, assumption register |
| 2 | Architecture: sensors, edge/cloud, data flow, ERP integration | `PROJECT.md §6`, MQTT topics, Modbus path (designed, not built — D9) |
| 3 | Design artefacts: dashboards, data model, deployment schematic | screenshots of all screens, `types.py` diagram, kit BOM |
| 4 | Prototype or simulation | repo + recorded video + run instructions |
| 5 | Quantified SEC / emissions improvement vs baseline, quality and throughput preserved | 30-day evaluation; invariant 3 tests as the throughput proof |
| 6 | Deployment and business model: segment, install cost, payback, scale-up | Planner (breakeven + payback), brief §16 |

Checklist: 6 Dec — tag `v1.0-submission`; record the video from the frozen tag; licences in `THIRD_PARTY.md`
confirmed by a human; D23 limitation stated in the write-up; every "verify" flag either resolved or shown
as an assumption on screen. 7 Dec — submit by noon, keep the confirmation email.

---

## Cut order (first to go → last)
landing animation → LLM note → operator mobile → E0 live replay → carbon sheet → M&V interval → E6 → E2 →
Recipe & Pinch screen → E3 time-slice.
**Never cut:** golden tests, E1, E5 + baselines, E4 breakeven, Dispatcher screen, provenance tags, 30-day table.

## Open items that block a phase
| Item | Blocks | Needed by |
|---|---|---|
| D26: accept the dispatcher's larger electrification, or cap it (R1) | Phase 2 exit, demo step 3 | 15 Nov |
| Machine UA, ambient temperature, base-load shape — confirm the assumed values | Phase 1, 2 | 13 Nov |
| Q1: what the submission must contain | Phase 9 | 13 Nov |
| Q2/Q3: MSEDCL rebate %, peak %, MD interval, demand charge | tariff `verified: true` | 15 Nov, else shown as unverified |
| BEE Guide Book 2 worked example, transcribed from the book | 6d | 28 Nov |
| Textbook pinch case checked against its source | write-up | 4 Dec |
| Boiler cleaning cost (₹) | 6e | 29 Nov |
