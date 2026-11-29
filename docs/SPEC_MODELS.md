# SPEC_MODELS.md — formulas, units and golden test values

The engine must reproduce §9 exactly (tolerance stated per row) from `reference/golden.py`, which is the **energy-only
reference**: no wheeling, no demand charge (D47). Numbers quoted in the deck and write-up come from `docs/NUMBERS.md`, which
the engine generates. If you change a model, update this file and regenerate that one.

Notation: `_th` thermal, `_e` electric. GJ = 277.78 kWh. Water c_p = 4.186 MJ/(t·K). 1 m³ water over
1 K = 1.163 kWh_th. 1 kcal = 4.1868 kJ.

---

## 1. Tariff (E5, E4)
```
price_rs_per_kwh(window) = energy_rs_per_kvah / pf × multiplier(window)
windows (MSEDCL HT-I):  normal 00:00–09:00 ×1.00 | solar 09:00–17:00 ×0.80 | peak 17:00–24:00 ×1.20
```
- ×0.80 is the annual average of a 15% (Apr–Sep) / 25% (Oct–Mar) seasonal solar rebate; the MERC order states the 20% average itself
  (Case 75 of 2025, 25 Mar 2026, para 18.15). Peak +20% and night 0% are its Table 8, pp.76–77 (DECISIONS D39). From FY 2027-28 the
  solar rebate grows to 20% / 30%. One open doubt: Q18 (the table's `#` mark on the peak figure).
- The engine must support a **seasonal** multiplier table; golden tests use the annual average.
- kVAh billing: `kvah = kwh / pf`. Power-factor improvements are a separate lever (out of scope).

**What the plant pays (D47).** The formula above is the energy charge only. Every live price adds wheeling:
```
price_rs_per_kwh(window) = (energy_rs_per_kvah × multiplier(window) + wheeling_rs_per_kvah) / pf
```
Wheeling 0.81 ₹/kVAh (order p.100) is flat: Table 8 (pp.76–77) states ToD as a percentage of the energy charge. The §9 rows
are computed with `wheeling_rs_per_kvah = 0` and no demand charge (`tariff.energy_only`).

**Demand charge (D47; the billing rule is an `assumption`):**
```
md_kva            = max plant kVA over the 15-min slots starting in [06:00, 22:00)
billed_kva        = max(md_kva, billing_floor_frac × contract_demand_kva)             billing_floor_frac = 0.75
demand_rs_per_day = demand_rs_per_kva_month × billed_kva / billing_days_per_month     billing_days_per_month = 365/12
```

## 2. Coal heat cost and carbon
```
coal_rs_per_gj_fuel   = coal_rs_per_kg / (gcv_kcal_per_kg × 4.1868 / 1000) × 1000
coal_rs_per_gj_useful = coal_rs_per_gj_fuel / (η_boiler × η_distribution)
co2_coal_t_per_gj_useful = 0.0906 / (η_boiler × η_distribution)       # CEA Indian coal, GCV basis
```

## 3. Heat pump (E4, E5)
```
COP_carnot = T_sink_K / (T_sink_K − T_source_K)
COP        = η_hp × COP_carnot            η_hp ∈ [0.45, 0.55]   (config)
golden uses fixed COP = 3.5 for ≤90 °C delivery from 40–60 °C effluent source
hp_rs_per_gj_useful(window) = 277.78 / COP × (1 + tank_loss) × price_rs_per_kwh(window)
co2_hp_t_per_gj_useful      = 277.78 / COP × grid_ef_t_per_mwh / 1000
```
- Delivery temperature **≤ 90 °C** (D5). Reject configs with `T_sink_c > 90`.
- COP must be computed per slot in E5 from forecast source/sink temps once SIM provides them; the
  fixed 3.5 is the P0 simplification and must stay as a config fallback.

## 4. Storage (hot-water tank)
```
capacity_kwh_th = volume_m3 × 1.163 × ΔT_usable_K       (ΔT_usable = 90 → 50 °C = 40 K default, D16)
soc[t+1] = soc[t] × (1 − loss_per_slot) + charge[t] − discharge[t]
loss_per_slot = 1 − (1 − loss_per_day)^(1/96)           (loss_per_day = 0.03)
tank_m3 (sizing) = hp_heat_kwh_th × (24 − hp_run_h)/24 / (1.163 × ΔT)
```

## 5. Recipe-to-Heat Compiler (E1)
For each batch step:
```
m_liquor_t = kg_fabric × liquor_ratio / 1000
Q_heat_MJ  = (m_liquor_t × 4.186 + m_machine_t × 0.50 + kg_fabric/1000 × 1.30) × (T_target − T_fill)
             + Q_loss(hold_min, T_target)                # loss model: UA × (T − T_amb) × hold time
heating time (min) = (T_target − T_fill) / ramp_c_per_min
spread Q_heat over the heating minutes, then bin into 15-min slots and temperature bands:
   band_low  : T_target ≤ 60 °C
   band_mid  : 60 < T_target ≤ 90 °C       → heat-pump eligible
   band_high : T_target > 90 °C or steam   → boiler; heat pump may preheat up to 90 °C
drain events → EffluentSlot(slot, temp_c = drain_temp_c, volume_m3 = m_liquor_t)
```
- **Output to the dispatcher (D17):** two numbers per slot, `eligible_kwh_th` and `boiler_only_kwh_th`.
  ```
  eligible share of a step's heating = (min(T_target, T_cap) − T_fill) / (T_target − T_fill)   (liquor, machine, fabric alike)
  hold losses: eligible if T_target ≤ T_cap, else boiler-only
  T_cap = `stage3_heat_pump.max_preheat_temp_c` = 80 °C (D26): a 90 °C tank cannot deliver 90 °C into a bath through a heat
  exchanger, so heat-pump heat is credited only up to 80 °C. The heat pump's own limit stays 90 °C (invariant 4).
  ```
  The three bands above are for charts only and still split at 60 and 90 °C (D26). The heat-exchanger approach temperature is
  covered by crediting the heat pump only up to T_cap, not 90 °C.
- c_p steel 0.50 kJ/(kg·K), cotton ~1.30 kJ/(kg·K) — assumptions, config.
- Golden sanity case uses **water only** (no machine mass, no losses) — see §9.

**As built (D27):**
```
timeline of one bath:  fill (instant) → ramp → hold → drain → changeover (step_changeover_min)
ramp used  = min(recipe ramp, machine max_ramp_c_per_min)        same energy, longer time, warning recorded
Q_loss     = UA_machine × max(T_target − T_ambient, 0) × hold_min / 60        kWh_th, hold only
placement  : constant power. Within a ramp the eligible heat comes first (bath below T_cap = 80 °C, D26),
             the boiler-only heat after the bath crosses T_cap. Hold loss is spread over the hold.
past 24:00 : heat wraps to the start of the same cyclic day (matches soc_0 = soc_96 in §8)
effluent   : one EffluentSlot per bath at the end of its hold, volume = liquor, including cold drains
```
- Each bath heats liquor, steel and fabric from the fill temperature. Steel and fabric are really warmer
  after a hot bath, so this slightly overstates heat.
- UA per machine type, ambient temperature and changeover time are assumptions in `config/`.
- Bath heat only: dryers, stenters and distribution losses are not in the recipes. On the reference day
  the compiler gives 52.3 GJ/day against the plant's assumed 66.3 GJ/day of useful heat.

## 6. Auto-Pinch (E3) — problem table algorithm (Linnhoff)
```
inputs: hot streams (effluent drains: T_supply → T_target_ETP, CP), cold streams (fills: T_inlet → T_bath, CP)
CP_MJ_per_K = m_t_per_day × 4.186
1. shift hot by −ΔT_min/2, cold by +ΔT_min/2       (ΔT_min = 10 K, config)
2. sort all shifted temperatures descending → intervals
3. per interval: net = Σ CP_hot × ΔT − Σ CP_cold × ΔT      (streams spanning the interval)
4. cascade from 0; Q_h,min = −min(cascade); add it to the cascade; zero point = pinch
5. Q_c,min = last cascade value; max recovery = Σ cold duty − Q_h,min
```
- The cascade can be zero over a range. Report both ends: `pinch_shifted_c` (coldest) and
  `pinch_shifted_top_c` (hottest). The golden case is such a region, 35–55 °C shifted, with Q_c,min = 0 (D24).
- **Time-slice extension (P1):** run the cascade per time slice (e.g. 1 h); heat that would cross slices
  is only recoverable through storage → output required tank capacity. As built (D44):
  `recovery_gj` = Σ over slices of that slice's own `max_recovery_gj` (direct exchange only);
  `required_tank_gj` = **peak cumulative stored heat** in GJ_th: a slice's unmet demand (`q_hot_min`) may be drawn only from
  heat released (`q_cold_min`) by EARLIER slices, FIFO, never from its own surplus, no wrap-around; heat never drawn is not
  counted; total heat moved across slices ≤ (time-average `max_recovery_gj` of all streams) − `recovery_gj`, spent in time
  order. FIFO makes the tank a conservative upper bound, and the temperature quality of stored heat is not checked, so the
  figure is an estimate, not a design size.
- **Heat-pump placement check (D24):** the textbook rule is "source below the pinch, sink above it". On the
  golden case it has nothing to test: Q_c,min = 0, so no stream in the problem table has surplus heat below
  the pinch. Our heat pump does not draw from those streams. Its **source is the effluent after recovery,
  cooled further below its 40 °C discharge target** — heat that lies outside the pinch streams entirely — and
  its sink is water at ≤ 90 °C, above the pinch region. The check therefore outputs:
  `source_outside_pinch_streams` (source inlet ≤ effluent target temperature) and
  `sink_above_pinch` (sink temperature, shifted, ≥ `pinch_shifted_top_c`).
- Plot hot and cold composite curves (T vs cumulative enthalpy) for the UI.

## 7. Boiler (E2, E6)
**Indirect method (BEE Guide Book 2, Ch. 2):** η = 100 − (L1 dry flue gas + L2 H₂ in fuel + L3 fuel moisture
+ L4 air moisture + L5 CO + L6 radiation + L7/L8 unburnt in ash).
```
excess_air_pct   = O2_pct / (21 − O2_pct) × 100
theoretical_air  = [11.6 C + 34.8 (H − O/8) + 4.35 S] / 100      kg air / kg fuel   (ultimate analysis, %)
actual_air       = theoretical_air × (1 + excess_air_pct/100)
m_dry_flue_gas   ≈ actual_air + 1 − (ash + moisture)/100 … (follow the book's worked example exactly)
L1 = m_dry_flue_gas × 0.23 × (T_stack − T_amb) / GCV × 100
```
- **Unit test:** transcribe the coal-fired worked example from BEE Guide Book 2 Ch. 2 *from the book itself*
  and reproduce its efficiency within ±0.5 pp. Do **not** type coal analysis values from memory.
- Plant coal ultimate analysis = `assumption` until a lab report exists.

**Fouling (E6):** at constant load and O₂, stack temperature drifts up.
```
rule of thumb: ~1% efficiency per ~22 °C stack-temperature rise   [BEE guidance — cite page when used]
extra_coal_kg_per_day = fuel_gj_per_day × Δη/η × 1000 / gcv_mj_per_kg
cleaning pays when cumulative extra_coal_rs ≥ cleaning_cost_rs → predicted date from linear trend of residual
```

## 7a. Detector contract: simulated boiler-house telemetry (SIM → E2, E6)
What a detector may rely on when it reads simulator output (D23, D40). It holds **no injection times, magnitudes or
seeds**; those live only in the simulator's config and in the ground-truth log, which a detector never receives.
Code reading this section needs `types.py` only: `TELEMETRY_COLUMNS`, `SAMPLE_INTERVAL_MIN`, `SimulationRun`. Detector code
must **not** use the `Fault` classes (they describe what was injected; D40) and must not import `simulate.py`. Telemetry is `simulated` provenance.

**Shape.** `simulate(plant, batch_plan, faults, seed, …)` → `SimulationRun(telemetry, truth, seed, n_days)`. `telemetry` maps
each column name to a tuple of samples, `n_days × 1440` long; sample `m` is the state averaged over minute `[m, m+1)` and
`time_min` counts from 00:00 of day 0. The same plan repeats every day. Sample interval: **1 minute**.

| Column | Unit | Meaning |
|---|---|---|
| `time_min` | min | integer minutes since the start of the run, step 1 |
| `boiler_load_kw_th` | kW_th | boiler thermal output = (compiled recipe heat + non-recipe heat) ÷ η_distribution (§5, §8, D30) |
| `stack_temp_c` | °C | flue-gas temperature at the stack |
| `o2_pct` | % | O₂ in dry flue gas |
| `ambient_temp_c` | °C | boiler-house air |
| `condensate_return_pct` | % | share of steam condensate returned to the feed |
| `fuel_rate_kg_per_h` | kg/h | coal burned = `boiler_load_kw_th` ÷ η_boiler × 3.6 ÷ GCV (§2, §7) |
| `ramp_attainment_frac` | – | achieved ÷ compiled heating ramp (§5), lowest among machines ramping now; 1 when none is or none is slowed |

- **No random noise.** With no fault, every channel equals its fault-free value at every sample: `boiler_load_kw_th` follows the
  compiled recipes; the other channels except `fuel_rate_kg_per_h` are constant; `fuel_rate_kg_per_h` follows the load.
  Stack temperature and O₂ do **not** depend on load in this version; the model has no such relation.
- **NaN convention.** NaN in a channel means that sample is missing (sensor offline). `time_min` is never NaN. A consumer skips
  NaN samples and does not invent values across a gap. This version of the simulator emits **no** NaN.
- **Fault effects add** where faults overlap. `condensate_return_pct` does not go below 0.
- **`faults=None` draws faults at random** from the simulator's config using `seed`; it does not mean "no faults" (pass an
  empty sequence for that). A fault listed in `truth` may have no visible symptom (for example a heat-exchanger fault whose
  window holds no batch start, or a batch slip whose window holds no day start).
- **Efficiency link.** Only boiler fouling changes η_boiler, by the §7 rule of thumb (≈ 1% per ≈ 22 °C of stack rise); the other
  fuel effects of §7 need a coal analysis the config does not hold, so they are not modelled.

| Fault kind (`FAULT_KINDS`) | Physical symptom (direction in telemetry) |
|---|---|
| `excess_air` | `o2_pct` ↑ for the window; no other channel changes (no efficiency or fuel effect, see above) |
| `condensate_dump` | `condensate_return_pct` ↓ for the window; no other channel changes |
| `steam_trap` | `condensate_return_pct` ↓ for the window, for both `mode` values; there is no trap-ΔT channel, so open and closed look alike |
| `hx_fouling` | `ramp_attainment_frac` < 1 while the fouled machine heats a bath; its batches last longer, so `boiler_load_kw_th` is lower during their ramps and the heat arrives later; affects batches that *start* inside the window |
| `boiler_fouling` | `stack_temp_c` ↑ gradually (monotone) at unchanged load and `o2_pct`; `fuel_rate_kg_per_h` ↑ at unchanged load; the end of the window is a cleaning: both return to normal in one step |
| `batch_slip` | named batches start late on the affected days: the `boiler_load_kw_th` profile shifts later, and a later batch on the same machine may be pushed back too; no other channel changes |

**Not in this version** (so a detector cannot be scored on it): sensor dropout, stuck sensor and spike faults; a
steam-trap ΔT channel; measurement noise; a load dependence of stack temperature or O₂; excess-air or condensate effects on fuel.

## 8. Dispatcher (E5)
**P0 is a plain LP (D19):** no `on_t`, no boiler minimum load, no `x_{k,s}`. Differences from the full
formulation below:
```
inputs per slot : eligible_kwh_th, boiler_only_kwh_th (E1, D17, D26), recovered_kwh_th (Stage 2, D18)
variables (kWh_th per slot, ≥ 0): q heat-pump heat, ch heat pump→tank, dis tank→process, soc, b boiler on eligible
minimise   Σ_t [ price_t / COP × q_t + boiler_rs_per_kwh_th × b_t ]          boiler at the after-fixes efficiency
           + tie-breakers, not part of the reported cost (D29, D45):
             1e-5 × ch_t  + 1e-5 × |q_t − q_{t−1}|  + 1e-6 × soc_t           the last: an idle tank reads empty
eligible_t − recovered_t = (q_t − ch_t) + dis_t + b_t        equality: demand is never unmet or moved
boiler-only_t            = served by the boiler, a constant
demand charge (§1, D47): billed_kva ≥ billing_floor_frac × contract_demand_kva
                         billed_kva ≥ base_kva_t + q_t / COP / Δt / pf        for slots starting 06:00–21:45
                         minimise … + demand_rs_per_kva_month / billing_days_per_month × billed_kva
ch_t ≤ q_t ;  soc_{t+1} = soc_t (1 − loss) + ch_t − dis_t ;  soc_96 = soc_0 ;  soc_t ≤ capacity(tank_m3)
q_t ≤ min( hp_kw_th_max × Δt , (contract_kva − base_kva_t) × pf × COP × Δt )
warnings, not constraints (D28): boiler output = useful ÷ η_distribution, 15-min average,
   above rated output  → "Demand above boiler rating in N slots"
   0 < … < min_turndown_frac × rated → "Boiler below 30% load in N slots"
```
Baselines: (a) boiler only; (b) `q_t = min(eligible_t − recovered_t, limit_t)`, no tank.
If the plant's own `base_kva_t` exceeds `contract_kva` in any slot, **all three strategies** (plan, (a), (b)) return status
`infeasible` with the hours named (D44). A baseline that breaks the contract is never reported `optimal`.
Heat outside the recipes (D30): `non_recipe_kwh_th = non_recipe_heat_gj_per_day × 277.78 / 96` per slot, served
by the boiler in every strategy; it adds equal rupees to all three and changes no decision.
Outputs are published through `ushma/payloads.py` with provenance from `types.derive_provenance` (D31, D32).
Totals report ₹, fuel GJ and heat-pump kWh separately, plus tank loss. As built: D29.
The binding list says "Billed demand limits the heat pump" only for counted slots at the billed demand where heat it could
serve is still on the boiler. An idle heat pump says why: no room under the contract, the demand charge, or dearer electricity.
All three strategies are costed by one rule (D47): `cost = coal + heat-pump electricity (with wheeling) + demand charge`,
the demand charge being the plant's whole one, with or without a heat pump. Totals also report `md_kva`, `billed_kva` and
the demand charge on its own. The contract-demand limit applies to every slot, night included; only billing ignores night.
The full MILP stays as the P1/stretch target.

Slots t = 0…95 (15 min). Δt = 0.25 h. Decision variables (≥ 0 unless stated):
```
p_t        heat-pump electric power, kW_e          ≤ P_hp_max
q_hp_t     heat-pump heat = COP_t × p_t, kW_th
ch_t, dis_t tank charge / discharge, kW_th
soc_t      tank state, kWh_th                      ≤ S_max
b_t        boiler heat, kW_th
on_t ∈{0,1} boiler on                              b_t ≥ b_min × on_t ; b_t ≤ b_max × on_t
x_{k,s}∈{0,1} (optional) flexible batch k starts in slot s, Σ_s x = 1, only within its window

minimise Σ_t [ price_t × p_t / PF + coal_rs_per_kwh_th × b_t / η_boiler ] × Δt
         (+ optional co2_price × emissions)

subject to, for every slot t:
  mid-band demand_t   = q_hp_t − ch_t + dis_t + b_mid_t          (≤ 90 °C duty)
  high-band demand_t  = b_high_t  (+ optional HP preheat term ≤ preheat share)
  b_t = b_mid_t + b_high_t
  soc_{t+1} = soc_t × (1 − loss) + (ch_t − dis_t) × Δt ;  soc_0 = soc_96 (cyclic day)
  existing_kva_t + p_t / PF ≤ contract_kva
  demand_t comes from E1 (fixed batches) or from x_{k,s} (flexible batches)
```
- Report: plan per slot, ₹ total, fuel GJ, electricity kWh, peak kVA, binding constraints.
- **Baselines** (same demand, same day): (a) no heat pump; (b) heat pump runs whenever mid-band demand
  exists, no tank strategy. E5 must beat both on ₹ for the reference day.
- Infeasible → return the first violated constraint family in plain words (never crash the UI).

## 8a. Planner Stage 3 with the demand charge (E4, D47)
```
size_kw_th    planner heat-pump size for the run window (§9 sizing)
base_md_kva   the plant's own MD (§1), without a heat pump
base_peak_kva the plant's own highest load in any slot (the contract binds all day, night included)
floor_kva     billing_floor_frac × contract_demand_kva
headroom_kva  = max(floor_kva − base_md_kva, 0)                  "free demand headroom"
fit_kw_th     = headroom_kva × pf × COP                          the size that adds no demand charge
cap_kw_th     = max(contract_demand_kva − base_peak_kva, 0) × pf × COP     MD never exceeds the contract demand
added_kva(x)  = max(base_md_kva + x / COP / pf, floor_kva) − max(base_md_kva, floor_kva)
demand_rs_yr(x) = 12 × demand_rs_per_kva_month × added_kva(x)
net(x)        = x / size_kw_th × (fuel saved ₹ − electricity ₹ with wheeling) per year − demand_rs_yr(x)
top           = min(size_kw_th, cap_kw_th)                      every window, own solar included
recommended   = fit_kw_th when 0 < fit_kw_th < top and net(fit_kw_th) ≥ net(top); else top
                (a window that carries no demand charge: top)
flip_coal     = coal price at which net(recommended) = 0: the energy flip where 0 < fit_kw_th, else with top's demand charge
full_size_coal= coal price at which net(top) = net(fit_kw_th); none unless 0 < fit_kw_th < top with a demand charge
headroom_charge_rs_yr = 12 × demand_rs_per_kva_month × headroom_kva   (the headroom's cost if the contract is only for it)
footprint(s)  fuel_gj = F2 − s × (F2 − F3) ;  hp_kwh_e = s × Stage 3's ;  SEC and CO₂ as §9
              s = recommended / size_kw_th when net(recommended) > 0, else 0
```
The verdict (D36) is taken on `net(recommended)`. A size limit is shown when `recommended < size_kw_th` and that size saves
money ("yes up to X"), or when `top` is 0 (the contract leaves no room). A run window with
no time inside 06:00–22:00, and the plant's own solar, carry no demand charge. The heat pump is assumed to coincide with the
plant's own peak (conservative).

## 9. Golden values: the energy-only reference (`python reference/golden.py`)

**These exclude wheeling and the demand charge (D47). They check the engine; they are not what the plant would pay.**
| Quantity | Value | Tolerance |
|---|---:|---|
| Coal heat today (η = 0.5525) | **₹865 /GJ useful** | ±1 |
| Coal heat after fixes (η = 0.648) | **₹737 /GJ** | ±1 |
| Heat pump, solar hours | **₹581 /GJ** | ±1 |
| Heat pump, normal hours | **₹726 /GJ** | ±1 |
| Heat pump, evening peak | **₹872 /GJ** | ±1 |
| CO₂ coal (after fixes) / heat pump | **0.140 / 0.054 t per GJ useful** (−61.7%) | ±0.001 |
| Recipe bath heat, 8 t @ 1:8, 4 baths (water only) | **54.4 GJ/day = 6.80 MJ/kg useful** | ±0.1 |
| Pinch (time-average, ΔT_min 10 K) | **Q_h,min 14.2 GJ · max recovery 40.2 GJ/day (74%) · shifted pinch 35 °C** | ±0.1 |
| Fuel input baseline | **120.0 GJ/day ≈ 6.37 t coal/day** | ±0.05 |
| Fuel after Stage 1 / Stage 1–2 / Stage 3 | **102.3 / 92.1 / 63.4 GJ/day** | ±0.1 |
| Fuel cost baseline | **₹1.89 crore/yr** | ±0.01 cr |
| Savings Stage 1 / Stage 2 / Stages 1–2 | **₹27.9 L / ₹16.1 L / ₹44.0 L per yr** | ±0.1 L |
| Stage 3 net, solar / normal / peak / on ₹4 solar PV | **+₹9.6 L / +₹0.7 L / −₹8.2 L / +₹25.1 L per yr** | ±0.1 L |
| Breakeven capex, 4-yr payback, solar / PV | **₹38.3 L / ₹1.01 crore** | ±0.2 L |
| SEC final energy | **15.54 → 12.05 → 9.15 MJ/kg** | ±0.02 |
| CO₂ per yr: base / S1–2 / S3 grid / S3 PV | **3,855 / 3,020 / 2,502 / 2,164 t** | ±2 |
| CO₂ intensity | **1.46 → 1.14 → 0.95 (0.82 PV) kg/kg fabric** | ±0.01 |
| Heat pump electricity / power | **1,518 kWh/day · 190 kW_e · 645 kW_th over 8 h** | ±2 |
| Tank size | **73.9 m³** (ΔT 40 K) | ±0.2 |

These are **simulated / estimated** values, never "results". Label them so in the UI.

## 10. M&V (IPMVP Option-B-style)
```
baseline:  fuel_gj_per_day = a + b × kg_fabric + c × compiled_heat_gj (from E1) + ε     (≥ 14 baseline days)
savings_t = baseline_pred_t − metered_t ;   report Σ savings with 90% prediction interval
quality:   CV(RMSE) ≤ 20% on held-out baseline days before claiming savings (ASHRAE G14 daily guidance — verify threshold)
```
