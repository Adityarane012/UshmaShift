# UshmaShift final evaluation (30-day, 20 runs)

All result figures in this report are **simulated**. There is no plant data. This is **not a blind evaluation**: one developer wrote both
the fault injector and the detectors (D23).

**Two result sets are below. Quote only the first.** The 28 Nov results charged the electricity energy rate alone and are
**superseded** (D47). They are kept further down for the record.

# CURRENT: results of 29 Nov 2026, with wheeling and the demand charge (D47)

## 0. What changed, and the header

| Item | Value |
|---|---|
| Command, default case | `.venv/Scripts/python.exe eval/run.py --out <file>` (then copied to `eval/reports/final_evaluation_d47.json`) |
| Sensitivity cases | the same command with `--contract-demand-kva 150`, `--contract-demand-kva 350`, `--no-billing-floor` |
| Seed | **the same evaluation seed as 28 Nov** (not shown), read by the harness from its default file |
| HEAD commit | `a6fbbed`, working tree clean (0 dirty files) |
| Freeze tag `detectors-frozen-v2` | `boiler.py`, `health.py`, `config/detectors.yaml` unchanged (harness check: match) |
| Date | 2026-11-29 |
| Tariff | energy 8.44 Rs/kVAh with time-of-day, wheeling 0.81 Rs/kVAh flat, demand 650 Rs/kVA/month |
| Billed demand | max(demand 06:00-22:00, 75% of contract demand), over 30.4167 days a month. **Assumption** (Circular 347, not read) |
| Contract demand | 250 kVA (assumption; was 600) |
| Plant, season, recovery | `plant-t`, annual average, Stage 2 recovery 6.63 GJ/day |
| Other parameters | unchanged from 28 Nov: 20 runs of 30 days, slip probability 0.5 a day, 1 to 3 slipped batches, meter noise 1 % |
| Check on the rerun | all 40 detector and fouling metrics are **identical, run for run**, to the 28 Nov report in all four cases |

## 1. Dispatcher against the two baselines [simulated, 250 kVA]

Sign convention: rupees and fuel are **baseline minus dispatcher** (positive means the dispatcher is cheaper or burns less coal).
Electricity and demand are **dispatcher minus baseline** (positive means the dispatcher adds them). The columns are never netted.
Rupees are coal, heat-pump electricity with wheeling, and the demand charge. Moving load in time saves rupees, not kWh.

### Against (a): no heat pump (boiler only)

| Statistic | Rupees saved | of which demand charge | Coal fuel saved, GJ | Heat-pump electricity added, kWh | Demand 06-22 added, kVA |
|---|---|---|---|---|---|
| Per day: median over runs of each run's daily median (P10 to P90) | **1,355 (1,352 to 1,357)** | 0 (0 to 0) | 19.92 (19.91 to 19.92) | 1,025 (1,025 to 1,025) | 135 (135 to 135) |
| Per day: all 600 days pooled, median (P10 to P90) | 1,355 (1,337 to 1,360) | 0 (0 to 0) | 19.92 (19.88 to 19.93) | 1,025 (1,025 to 1,025) | 135 (135 to 135) |
| Per day: lowest and highest of all 600 days | 1,301 and 1,361 | 0 and 0 | 19.80 and 19.93 | 1,025 and 1,025 | 135 and 135 |
| 30-day sum per run, median (P10 to P90) | 40,546 (40,472 to 40,616) | 0 (0 to 0) | 597.28 (597.13 to 597.43) | 30,750 (30,750 to 30,750) | not meaningful |

### Against (b): heat pump whenever needed (run on demand)

| Statistic | Rupees saved | of which demand charge | Coal fuel saved, GJ | Heat-pump electricity added, kWh | Demand 06-22 added, kVA |
|---|---|---|---|---|---|
| Per day: median over runs of each run's daily median (P10 to P90) | **3,124 (2,973 to 3,199)** | 1,263 (1,263 to 1,263) | -23.53 (-24.06 to -23.04) | -1,209 (-1,237 to -1,183) | -59 (-59 to -59) |
| Per day: all 600 days pooled, median (P10 to P90) | 3,105 (2,476 to 3,699) | 1,263 (1,263 to 1,263) | -23.49 (-26.50 to -20.25) | -1,208 (-1,362 to -1,040) | -59 (-59 to -59) |
| Per day: lowest and highest of all 600 days | 1,766 and 4,540 | 1,263 and 1,263 | -30.11 and -13.45 | -1,548 and -692 | -59 and -59 |
| 30-day sum per run, median (P10 to P90) | 92,290 (89,408 to 96,652) | 37,899 (37,899 to 37,899) | -703.97 (-717.78 to -695.96) | -36,177 (-36,879 to -35,766) | not meaningful |

**Read these two together.** Against (b) the dispatcher now **burns more coal** and uses less electricity: running whenever there is
demand buys electricity that costs more than the coal it saves, and raises billed demand. (b) is also dearer than having no heat pump
at all, so a saving against (b) is not a saving over having no heat pump. The comparison that matters is (a). Both baselines
already include the boiler fixes and effluent recovery (Stages 1 and 2): (a) is not the plant as it runs now.
Location-based CO2 is not computed by the harness.

### What each strategy costs

| Median day (median over runs) | This plan | No heat pump | Run on demand |
|---|---|---|---|
| Day cost, Rs | 48,932 | 50,280 | 52,048 |
| of which coal, Rs | 36,766 | 46,273 | 25,486 |
| of which heat-pump electricity, Rs | 8,159 | 0 | 21,222 |
| of which demand charge, Rs | 4,007 | 4,007 | 5,270 |
| Coal fuel, GJ | 76.97 | 96.87 | 53.35 |
| Heat-pump electricity, kWh | 1,025 | 0 | 2,234 |
| Maximum demand 06-22, kVA | 187.5 | 52.6 | 246.6 |
| Billed demand, kVA | 187.5 | 187.5 | 246.6 |

### Billing on the month's highest day

The dispatcher plans each day on its own and charges that day's share of its own demand. A real bill takes the month's highest demand.
Re-priced on the highest day of each run, the median saving per day is **1,352 (1,349 to 1,354)**
against (a) and **3,076 (2,980 to 3,222)** against (b), close to the day-by-day figures,
because every simulated day reaches the same peak. A plant whose days differ more would see a larger gap.

## 2. Sensitivity to the contract demand and the floor [simulated, same seed]

| | 250 kVA (default) | 150 kVA | 350 kVA | 250 kVA, no floor |
|---|---|---|---|---|
| Contract demand, kVA | 250 | 150 | 350 | 250 |
| Billing floor, kVA | 187.5 | 112.5 | 262.5 | 0.0 |
| Plan's maximum demand 06-22, kVA | 187.5 | 112.5 | 246.6 | 52.6 |
| **vs no heat pump:** rupees saved a day | **1,355 (1,352 to 1,357)** | **604 (604 to 604)** | **1,930 (1,925 to 1,938)** | **0 (0 to 0)** |
| of which demand charge | 0 (0 to 0) | 0 (0 to 0) | 0 (0 to 0) | 0 (0 to 0) |
| billed on each run's highest day | 1,352 (1,349 to 1,354) | 603 (603 to 604) | 1,924 (1,917 to 1,933) | 0 (0 to 0) |
| coal fuel saved, GJ a day | 19.92 (19.91 to 19.92) | 8.85 (8.85 to 8.85) | 28.61 (28.60 to 28.62) | 0.00 (0.00 to 0.00) |
| heat-pump electricity added, kWh a day | 1,025 (1,025 to 1,025) | 455 (455 to 455) | 1,474 (1,474 to 1,474) | 0 (0 to 0) |
| **vs run on demand:** rupees saved a day | **3,124 (2,973 to 3,199)** | **1,750 (1,679 to 1,802)** | **2,439 (2,279 to 2,506)** | **4,649 (4,501 to 4,727)** |
| of which demand charge | 1,263 (1,263 to 1,263) | 801 (801 to 801) | 0 (0 to 0) | 4,145 (4,145 to 4,145) |
| billed on each run's highest day | 3,076 (2,980 to 3,222) | 1,718 (1,680 to 1,789) | 2,385 (2,296 to 2,529) | 4,608 (4,509 to 4,754) |
| coal fuel saved, GJ a day (negative: burns more) | -23.53 (-24.06 to -23.04) | -18.42 (-18.88 to -18.00) | -14.87 (-15.36 to -14.39) | -43.44 (-43.98 to -42.93) |
| heat-pump electricity added, kWh a day (negative: uses less) | -1,209 (-1,237 to -1,183) | -947 (-971 to -926) | -762 (-788 to -734) | -2,234 (-2,262 to -2,208) |
| Days costlier than no heat pump, of 600 | 0 | 0 | 0 | 0 |
| Days costlier than run on demand, of 600 | 0 | 0 | 0 | 0 |
| Infeasible days | 0 | 0 | 0 | 0 |
| M&V true fuel saved over the reporting days, GJ | 199.1 (199.0 to 199.2) | 88.4 (88.4 to 88.5) | 286.0 (284.3 to 286.1) | 0.0 (0.0 to 0.0) |
| M&V estimate minus true, GJ | 1.26 (-4.86 to 4.64) | 1.18 (-5.38 to 4.55) | 1.54 (-4.45 to 4.45) | 1.13 (-5.79 to 4.48) |

- The result depends mainly on the contract demand, which is an assumption. The floor is demand the plant pays for anyway; the
  heat pump is free to use it, and at these prices it does not pay to go above it.
- **No floor:** billing the recorded demand only, the heat pump never runs. Against no heat pump (after those fixes) the saving is zero.
- **150 kVA** is under the LT limit (Supply Code 2021, Reg. 3.2(b)); it is a what-if priced at HT rates.

## 3. Detectors [simulated]

Unchanged: same seed, same frozen files, identical results. See section 2 of the superseded report below; those tables still hold.

## 4. Measurement and verification [simulated, 250 kVA]

The metered fuel of the reporting period is the new dispatcher plan, so the saving to be measured is smaller than on 28 Nov.

| Measure | Median (P10 to P90), n = 20 |
|---|---|
| CV(RMSE) on held-out days, % | 0.956 (0.597 to 1.564) |
| Estimated fuel saved, GJ | 200.41 (194.29 to 203.62) |
| True fuel saved, GJ | 199.11 (198.97 to 199.15) |
| Error (estimate minus true), GJ | 1.256 (-4.856 to 4.636) |
| Error, % of true | 0.63 (-2.44 to 2.33) |
| 90 % interval width, GJ | 15.195 (11.385 to 18.078) |
| Fits accepted / 90 % interval holds the truth | 20 of 20 / 20 of 20 |
| "Interval may be narrow" warnings | 1 of 20 |

The M&V limitations of 28 Nov still apply: fabric weight did not vary, and the CV sits near the injected meter noise.

## 5. Limitations that are new or changed

- **The billed-demand rule is an assumption.** It was taken from Circular 347, which was not read. The order it should be checked
  against (MYT order, Case 217 of 2024) or a real HT bill is still needed (Q19).
- **The eleven-month ratchet is not modelled.** It could only raise billed demand.
- **Both sides are billed under the same 250 kVA HT contract.** The plant's own peak is 52.6 kVA, which is LT scale. If the plant
  takes this contract only to host the heat pump, the charge on the 187.5 kVA floor is a cost of the heat pump. At HT rates that
  charge (Rs 10.5 lakh a year, docs/NUMBERS.md section 3) is larger than the saving. What the plant pays on LT today is not
  modelled, so the true comparison for that case is unknown.
- Duties, taxes, adjustments, capital and maintenance are not in any rupee figure. **No figure here is a net bill saving.**
- One contract demand, one plant, one tariff, annual-average season, no forecast error. All limitations of 28 Nov about the
  detectors, the seed and the harness still apply.

## 6. Could not verify

- Circular 347 itself, and the MYT order. Later amendments to Supply Code Reg. 3.2.
- That the harness's new demand figures are right beyond the engine's own tests: the harness was edited in this session, and its
  scoring was not independently audited. These runs were made by the main session, not the separate evaluator agent (D41).

---
---

# SUPERSEDED: results of 28 Nov 2026 (energy charge only; do not quote the rupee, fuel, electricity or M&V figures)

Superseded by the section above (D47): no wheeling, no demand charge, contract demand 600 kVA. The detector tables (its section 2)
are unchanged by D47 and still current.

## Header

| Item | Value |
|---|---|
| Command (run once) | `.venv/Scripts/python.exe eval/run.py --out eval/reports/final_evaluation.json` |
| Seed | **evaluation seed (not shown)**; default seed file, `--seed-file` not passed |
| HEAD commit | `6501c6f0fa32cdc70a8d0d838f808e7f1a082a93` (branch `main`) |
| Freeze tag `detectors-frozen-v2`, commit | `99072e336041fb01c054d2b2f3fd85bc72b6a1ac` |
| `boiler.py`, `health.py`, `config/detectors.yaml` against the tag | unchanged (`git diff --quiet` exit 0; the harness also reports a match at tag, HEAD and working tree) |
| `git status --short` before the run | clean (after the run: only the new untracked `eval/reports/final_evaluation.json`, before this report was written) |
| Date | 2026-11-28 |
| Tests before the run | `2175 passed, 17 skipped in 310.86s (0:05:10)` |
| Parameters (fixed before the seed was generated) | 20 runs, 30 days, slip probability 0.5 per day, 1 to 3 slipped batches, delay 15 to 360 min in steps of 15, detector plan `reference`, meter noise 1 % from config. The JSON metadata shows these values |
| Plant and tariff | `plant-t`, `msedcl_ht1`, annual-average season, Stage 2 recovery 6.63 GJ/day |
| Exit code, runtime | 0, 81.5 s |
| Full output | `eval/reports/final_evaluation.json` |

Percentiles use linear interpolation. "Median (P10 to P90)" is across the n = 20 runs unless a row says otherwise. Run numbers below count
from 1.

## 1. Dispatcher against the two baselines [simulated]

Sign convention: rupees and fuel are **baseline minus dispatcher** (positive means the dispatcher is cheaper or burns less coal).
Electricity and peak kVA are **dispatcher minus baseline** (positive means the dispatcher adds them). The columns are never netted.
Moving load in time saves rupees, not kWh. No kWh or location-based CO2 saving is claimed.

The rupee figure is **coal cost plus heat-pump electricity cost only**. It contains **no demand charge, capital cost or maintenance**
(see "Limitations").

### Against (a): no heat pump (boiler only)

| Statistic | Rupees saved | Coal fuel saved, GJ | Heat-pump electricity added, kWh | Peak kVA added |
|---|---|---|---|---|
| **Per day: median over runs of each run's daily median** (P10 to P90) | **3,742** (3,723 to 3,750) | **58.40** (57.83 to 58.94) | **3,013** (2,984 to 3,038) | **194** (194 to 194) |
| Per day: all 600 days pooled, median (P10 to P90) | 3,738 (3,640 to 3,803) | 58.41 (54.16 to 60.72) | 3,013 (2,795 to 3,133) | 194 (194 to 194) |
| Per day: lowest and highest of all 600 days | 3,105 and 3,857 | 45.39 and 60.86 | 2,342 and 3,133 | 194 and 194 |
| Per day: within-run daily P10 / P90, median over runs | 3,652 / 3,804 | 54.38 / 60.70 | 2,808 / 3,133 | 194 / 194 |
| 30-day sum per run, median (P10 to P90) | 111,835 (111,239 to 112,443) | 1,730.94 (1,714.92 to 1,757.71) | 89,322 (88,531 to 90,729) | not meaningful (kVA is not summed) |

### Against (b): heat pump whenever needed (run on demand)

| Statistic | Rupees saved | Coal fuel saved, GJ | Heat-pump electricity added, kWh | Peak kVA added |
|---|---|---|---|---|
| **Per day: median over runs of each run's daily median** (P10 to P90) | **2,275** (2,184 to 2,427) | **14.40** (13.95 to 15.27) | **750** (727 to 795) | **0** (0 to 0) |
| Per day: all 600 days pooled, median (P10 to P90) | 2,278 (1,721 to 2,896) | 14.48 (10.97 to 17.91) | 755 (574 to 931) | 0 (0 to 0) |
| Per day: lowest and highest of all 600 days | 1,077 and 3,683 | 2.82 and 23.08 | 153 and 1,196 | 0 and 0 |
| Per day: within-run daily P10 / P90, median over runs | 1,747 / 2,862 | 11.21 / 17.75 | 586 / 922 | 0 / 0 |
| 30-day sum per run, median (P10 to P90) | 69,070 (65,969 to 72,065) | 430.38 (411.34 to 453.83) | 22,443 (21,442 to 23,629) | not meaningful |

Against (b) the dispatcher **uses more heat-pump electricity** and less coal on all 600 days. Its rupee difference therefore comes with more
heat-pump running, not only with different running times. The harness does not split the two.

### Losing, infeasible and other days

| Item | Result |
|---|---|
| Days the dispatcher costs more than (a) (tolerance Rs 0.01) | **zero** of 600 (none to list) |
| Days the dispatcher costs more than (b) | **zero** of 600 (none to list) |
| Worst single day per run, rupees saved, against (a), median (P10 to P90) | 3,556 (3,462 to 3,604) |
| Worst single day per run, rupees saved, against (b), median (P10 to P90) | 1,429 (1,239 to 1,560) |
| Infeasible days (any strategy) | **zero** (none to list) |
| Days excluded (plan or compile failed) | zero |
| Dispatcher fallback days | zero |
| Days where demand differed between strategies | zero |
| Days evaluated per run | 30 in every run |
| Days with a batch slip per run, median (P10 to P90; range) | 15.0 (11.9 to 18.0; 10 to 24) |
| Slip draws rejected and redrawn per run, median (P10 to P90; range) | 4.0 (1.0 to 7.1; 1 to 8) |

## 2. Detectors [simulated]

Scored by window overlap, on one simulated 30-day telemetry run per sub-run. A run with no detected event of a kind has no precision and is
left out of that median (n shows how many entered). The batch slips here are detector faults, separate from the slips in section 1.

### Per kind

| Kind | Precision, median (P10 to P90), n | Recall, median (P10 to P90), n | Pooled precision (true events / events) | Pooled recall (faults hit / faults logged) |
|---|---|---|---|---|
| excess_air | 1.00 (1.00 to 1.00), 20 | 1.00 (1.00 to 1.00), 20 | 1.00 (39/39) | 1.00 (39/39) |
| **condensate family (PRIMARY)**: steam trap + condensate dump | 1.00 (1.00 to 1.00), 20 | **0.75** (0.48 to 1.00), 20 | 1.00 (42/42) | **0.75** (46/61) |
| hx_fouling | 1.00 (1.00 to 1.00), **17** | 1.00 (**0.00** to 1.00), 20 | 1.00 (17/17) | 0.85 (17/20) |
| batch_slip | 1.00 (**0.20** to 1.00), **13** | **0.50** (0.00 to 1.00), 20 | 0.87 (13/15) | **0.43** (13/30) |

For the condensate family, 46 faults were hit by 42 true events, so some events overlapped more than one logged fault.

### SECONDARY: per-kind recall inside the condensate family

These mean "detected as the condensate family". They do **not** show that the two kinds can be told apart.

| Kind (SECONDARY) | Recall, median (P10 to P90), n | Pooled recall |
|---|---|---|
| SECONDARY steam_trap | **0.50** (0.00 to 1.00), 20 | **0.48** (14/29) |
| SECONDARY condensate_dump | 1.00 (1.00 to 1.00), 20 | 1.00 (32/32) |

### False alarms

- False alarm events per 30 days: median 0.00 (P10 to P90 0.00 to 0.10), n = 20; range 0 to 1.
- Pooled: 2 false alarm events in 20 runs of 30 days, both batch_slip (runs 11 and 12).

### Boiler fouling (trend forecast, one logged fouling fault in every run)

| Measure | Result |
|---|---|
| Flagged before the logged cleaning | 20/20 faults (never flagged: 0) |
| Lead time, days, median (P10 to P90; range), n = 20 | 10.8 (7.3 to 11.4; 5.7 to 11.7) |
| Cleaning-day error, days, median (P10 to P90; range), n = 20 | **8.3 (4.5 to 14.1; 2.1 to 87.1)** |
| Flag days outside any fouling, per 30 days | 0.0 (0.0 to 0.0) |

The cleaning-day error is a **consistency figure, not an accuracy**. It is the predicted payback day (at the first flag) minus the cleaning
day in the simulator's log, and the simulator cleans on a drawn day, not when cleaning pays. The error was positive in all 20 runs (the
predicted day was later than the logged one). The largest values were 87.1 days (run 19) and 26.7 days (run 15). Because every run holds a
fouling fault, there is no run with a fouling-free boiler.

## 3. Measurement and verification [simulated]

Each run: 14 fit days, 6 held-out days, 10 reporting days. Baseline-period metered fuel is the no-heat-pump strategy, reporting-period
metered fuel is the dispatcher plan, both with 1 % relative noise. The saving is **coal fuel only**, summed over the 10 reporting days; added
heat-pump electricity is not netted into it. It is not a time-shifting saving.

| Measure | Median (P10 to P90), n = 20 | Range |
|---|---|---|
| CV(RMSE) on held-out days, % | 0.956 (0.597 to 1.564) | 0.511 to 1.674 |
| Estimated fuel saved, GJ (tagged simulated, because its inputs are simulated, D43) | 576.45 (560.36 to 590.64) | 554.41 to 600.94 |
| True fuel saved, GJ | 575.36 (560.34 to 591.11) | 550.20 to 595.71 |
| Error (estimate minus true), GJ | 1.583 (-3.014 to 3.522) | -4.613 to 5.237 |
| Error, % of true | 0.27 (-0.51 to 0.63) | -0.81 to 0.88 |
| 90 % interval, lower end, GJ | 568.32 (551.78 to 585.07) | 545.44 to 592.27 |
| 90 % interval, upper end, GJ | 584.59 (568.81 to 598.40) | 563.37 to 609.62 |
| 90 % interval width, GJ | 15.195 (11.385 to 18.078) | 8.503 to 19.460 |
| Residual lag-1 autocorrelation | -0.18 (-0.53 to 0.19) | -0.54 to 0.37 |

| Count | Result |
|---|---|
| Fits accepted (CV(RMSE) at most 20 %) | 20/20 |
| Fits refused | 0/20 |
| 90 % interval holds the true saving | **20 of 20 runs** (1.00; nominal 0.90). Above nominal; 20 runs are too few to judge calibration |
| "Interval may be narrow" autocorrelation warnings | 1/20 (run 17) |
| Savings status `insufficient_data` | 0/20 |

In all 20 runs the fit dropped `kg_fabric` because it did not vary. The CV(RMSE) sits near the injected 1 % noise, so it says little about
what a real meter and plant would give.

## 4. Limitations

- **Not blind.** One developer wrote both the injector and the detectors (D23). Isolation was by agent contexts, a reading ban and a git tag
  (D41), not by independent authors.
- The thresholds were tuned on the dev seed, and one was changed after dev-seed scoring: the heat-exchanger de-bounce, 360 to 1440 min (D42).
- The agent that edited the harness incidentally saw a few docstring lines of `health.py` through a grep (as reported by the main session).
- The detector simulation repeats the reference batch plan the detectors were tuned on. This is the **easier** test.
- Detector baselines are the run median (a stated assumption). Drawn fault durations are capped at 40 % of the run, so the evaluation does
  **not** test that assumption.
- The fouling trend has no load or O2 correction.
- The cleaning cost (Rs 20,000) is a placeholder.
- The 1 % meter noise and the batch-slip parameters are assumptions.
- kg of fabric is constant across generated days, so M&V production normalisation was **not** exercised.
- A condensate dump and a failed steam trap cannot be told apart.
- Everything is simulated (no plant data), for one plant and one tariff, with no price or demand forecast error.
- **The rupee figures exclude demand charges, capital cost and maintenance.** Against (a) the dispatcher adds 194 kVA of peak. The recorded
  HT I(A) demand charge is Rs 650/kVA/month (D39), and the dispatcher cost (coal plus electricity per kWh) does not include it. The effect on
  the monthly bill was not computed. At that rate and that added kVA it could be large against the rupee savings above, depending on how
  billed demand is determined. The rupee figures against (a) are not a net bill saving or a payback.

### The harness's own limitations, verbatim from the JSON

1. Not a blind evaluation: one developer wrote the injector and the detectors (D23, D41); isolation is by agent contexts, a reading ban, the detectors-frozen-v2 tag and the seed kept outside the repository, not by independent authors.
2. The simulator has no noise and no faults beyond SPEC 7a; detector scores say how the detectors do against this simulator only.
3. Few faults per run: precision and recall are undefined in runs with nothing detected or logged (null); pooled values are given.
4. Condensate is scored at family level (primary): a steam trap or a condensate dump counts as one truth entry and any detected condensate event overlapping it is a hit; precision is defined on the family. The per-kind recalls for steam trap and for condensate dump are SECONDARY: they mean 'detected as the condensate family', not that the two kinds were told apart (D42: the detectors emit one kind and SPEC 7a gives them no way to separate them).
5. The detector run repeats one batch plan every day; only the fault draw changes between runs (default plan: the reference plan).
6. Detector baselines are the run median (D42): a symptom that covers more than half of a run is read as normal. The fault draws of this evaluation stay inside that assumption (drawn fault durations are capped at 40 % of the run), so the evaluation does not test it; a real fault lasting most of a period would be missed.
7. Boiler-fouling trend uses stack temperature with no load or O2 correction (SPEC 7a: the simulator has no such dependence); on a real boiler a load or excess-air change would look like fouling or hide it.
8. One detector threshold was changed after the first dev-seed scoring: the heat-exchanger de-bounce gap, 360 -> 1440 min (D42). The thresholds are therefore tuned on the dev seed; the evaluation seed was generated after the freeze.
9. Cleaning cost is a placeholder assumption; cleaning-day error compares a payback day with the simulator's drawn cleaning day.
10. Dispatcher comparison: one plant, one tariff, annual-average season, no price or demand forecast error; batch-slip probability, count and size are harness assumptions.
11. Time-shifting saves rupees, not kWh: rupees, fuel GJ and electricity kWh are separate fields; no kWh or location-based CO2 saving is claimed from moving load in time.
12. M&V: the meter carries relative Gaussian noise of meter_noise_pct (config/eval_protocol.yaml; 1 % unless overridden; assumption chosen by the user on 24 Nov, TODO verify against a real meter, so CV(RMSE) is only as realistic as that figure); the interval assumes independent constant-variance daily noise (D43), and the report also gives the lag-1 autocorrelation of the fit residuals and counts runs where the mv module warns it is above 0.3 (interval may be too narrow) and runs that ended as insufficient_data; fuel only. generate_batch_plan hits the daily tonnage exactly, so kg of fabric does not vary between days and mv.py drops it as a regressor: the baseline is fitted on compiled heat alone and the production normalisation is not exercised.

## 5. Not reported (from PROJECT.md section 8)

| Metric | Why it is not here |
|---|---|
| E1 daily heat MAPE per band | The harness does not compute it. The compiled heat is used as the demand itself, so this run has no separate measured heat to compare with |
| E2 boiler-efficiency absolute error (pp) | Indirect boiler efficiency is not built; it waits on the BEE Guide Book 2 worked example (D42) |
| tCO2 (E5) | The harness computes no CO2, and no CO2 saving is claimed from shifting load in time |
| M&V bias on held-out days | Not implemented (D43). The estimate-minus-true error in section 3 is on the reporting days and is not this metric |

E3 (pinch against the textbook and golden cases) is not part of this harness; it belongs to the test suite, whose summary line is in the header.

## 6. Could not verify

- That the evaluation seed was generated after the freeze tag, was generated only once, or was not used in an earlier run. I did not look at
  the seed directory. This was the only evaluation run I made, and `eval/reports/` held only `.gitkeep` before it.
- That the parameters were fixed before the seed existed. This is the main session's statement; I checked only that the run used them.
- That the report and JSON hold no seed value. That is the harness's own check; I did not look for one.
- The harness's scoring correctness. I read most of `eval/run.py` but did not audit it and did not read `eval/dev_score.py`. It was written
  within the same one-developer project.
- The injector and detector behaviour behind the limitations (40 % cap, simulator noise, thresholds): I did not read their source.
- The separation of the injector and detector sessions, and the reported grep sighting of `health.py` lines.
- That evaluation-day plans pass the independent plan validator. The harness checks equal demand across strategies; it does not run the
  validator on these days.
- Whether any day used up all slip redraws and ran without a slip (not recorded separately).
- Byte-identical reproducibility of the JSON (only one run was made).
- Why 17 tests were skipped.
- Anything about a real plant, meter, tariff bill or demand charge.

Access note: while checking whether demand charges were modelled, one text search I ran had a file filter (`config/*.yaml`) that also covered
the banned `config/faults.yaml`. The search returned no line from that file, so none of its contents were shown to me. It was after the
evaluation run and changed nothing.

## Addendum, added after the run (28 Nov, main session; no result above was changed or recomputed)

- **Wheeling charge also excluded.** The MERC order (p.100) shows 0.81 Rs/kVAh of wheeling on top of the 8.44 Rs/kVAh energy
  charge for HT I(A). The model charges only the energy rate. This affects **both** comparisons, including run on demand,
  because the plan uses more heat-pump electricity than either baseline. Rough hand arithmetic, not a harness output (flat adder,
  no re-planning): about Rs 1,170 a day against no heat pump and Rs 1,640 against run on demand, in place of 3,742 and 2,275.
- **Demand billing rule unknown.** This order does not define billed demand; see DECISIONS D46. The earlier limitation stands, and
  "peak kVA added 0" against run on demand compares whole-day peaks only: a rule counting only some hours could differ.
- No rupee figure in this report is a net bill saving.

