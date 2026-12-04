# UI_SPEC.md — every screen, component and state

`UI_BRIEF.md` sets the direction and the colour tokens. This file is the build spec: what is on each
screen, where each value comes from, and how every state looks. If the two disagree, the brief wins on
direction and this file wins on detail.

Standing rules (from `web/CLAUDE.md`): no number typed into a component, no calculation in the UI beyond
formatting, tokens only, a tariff ribbon above every time chart, provenance chip on every number.

---

## 1. The idea in one sentence
**An instrument panel at night, where time is always visible.** Every screen answers one decision, shows
the 24-hour clock that drives it, and labels how much each number can be trusted.

Three things make it feel like an operations tool and not a student dashboard:
1. **One shared time axis.** Every time chart on every screen uses the same 00–24 scale, the same pixel
   width per hour, and the same tariff ribbon on top. The eye learns it once.
2. **Numbers set like instruments.** Monospace, tabular, right-aligned, unit attached, trust chip attached.
3. **Restraint.** One accent colour per meaning, no gradients on data, no decoration that carries no information.

---

## 2. Foundations

### 2.1 Layout grid
- Base unit **4 px**. Spacing scale: 4 · 8 · 12 · 16 · 24 · 32 · 48 · 64.
- App shell: left rail **64 px** (icons, expands to 220 px on hover or focus), top bar **56 px**, content
  max-width **1440 px**, 12-column grid, 24 px gutters, 32 px page padding (16 px under 768 px).
- Cards: `panel` background, 1 px `line` border, radius **10 px**, padding 20 px. No drop shadows — depth
  comes from `panel` on `bg` and `panel-sunk` inside `panel`.
- Chart plots sit on `panel-sunk` with a 1 px `line` frame and 12 px inner padding.
- Breakpoints: **360** (operator phone) · **768** · **1280** (projector floor) · **1920**.
  The Dispatcher must fit 1280×720 without scrolling.

### 2.2 Type scale
| Role | Font | Size / line | Weight | Use |
|---|---|---|---|---|
| Display | Space Grotesk | 56 / 60 | 700 | landing line, one hero number per screen |
| H1 | Space Grotesk | 28 / 34 | 600 | page title |
| H2 | Space Grotesk | 18 / 24 | 600 | card title — always a takeaway sentence |
| Body | IBM Plex Sans | 14 / 22 | 400 | prose, labels |
| Small | IBM Plex Sans | 12 / 18 | 400 | captions, chip text, axis titles |
| Number L | IBM Plex Mono | 40 / 44 | 500 | KPI tiles |
| Number M | IBM Plex Mono | 20 / 26 | 500 | table totals, verdict figures |
| Number S | IBM Plex Mono | 13 / 18 | 400 | table cells, axis ticks |
Fonts are self-hosted through `next/font` so the demo works with Wi-Fi off. `font-variant-numeric: tabular-nums` everywhere a number appears.

### 2.3 Colour use (tokens are in `UI_BRIEF.md §2`)
| Meaning | Token | Never use it for |
|---|---|---|
| Heat, coal cost, primary action | `ember` | success states |
| Solar window | `solar` | warnings |
| Evening premium, losses, "not yet" | `peak` | generic errors unrelated to cost |
| Recovered heat, savings, tank discharge | `recovered` | "good" in an unrelated chart |
| Heat pump, electric heat | `electric` | links |
| Boiler output | `coal` | disabled states |
Series that must be told apart also differ in lightness and in pattern: boiler = solid, heat pump to
process = solid, heat pump to tank = 45° hatch, tank to process = dotted outline. A colour-blind viewer can
read the stack from pattern alone.

### 2.4 Number formatting (`web/lib/format.ts` — formatting only, never arithmetic on meaning)
| Quantity | Format | Example |
|---|---|---|
| Rupees ≥ 1 crore | 2 decimals + `Cr` | ₹1.89 Cr |
| Rupees ≥ 1 lakh | 1 decimal + `L` | ₹27.9 L |
| Rupees < 1 lakh | Indian grouping, no decimals | ₹82,290 |
| ₹/GJ, kW, kVA, t CO₂/yr | integer | ₹581 /GJ |
| GJ/day, m³ | 1 decimal | 92.1 GJ/day |
| MJ/kg, kg CO₂/kg | 2 decimals | 12.05 MJ/kg |
| Percent | 0 decimals, 1 if under 10 | 74% · 3.0% |
| Negative | true minus `−`, `peak` colour, never brackets | −₹8.2 L |
| Missing | em-rule `—` with tooltip "not available" | — |
Units are a separate span in `muted`, one thin space after the number, never wrapped onto a new line.
Thermal and electric power always carry the suffix: `kW_th`, `kW_e` (subscript rendered).

### 2.5 Motion tokens
| Token | Duration | Easing | Use |
|---|---|---|---|
| `instant` | 0 ms | — | reduced motion, all cases |
| `quick` | 150 ms | ease-out | hover, focus, chip reveal |
| `enter` | 280 ms | cubic-bezier(.2,.8,.2,1) | card and row entrance, 40 ms stagger, max 6 items |
| `count` | 600 ms | ease-out | KPI count-up, once per mount |
| `replan` | 700 ms | cubic-bezier(.4,0,.2,1) | bars that moved slide to their new slot |
Only transform, opacity and stroke-dashoffset animate. A motion that explains no state change is removed.

---

## 3. Shared components

### 3.1 `Valued` — the only way a number is shown
`[ 12.05 ] [MJ/kg] [EST]`
- Props come straight from the API: `value, unit, provenance, source`. The component accepts nothing else numeric.
- Sizes `L / M / S` map to the number styles above.
- Chip: 10 px uppercase mono, 1 px border in the provenance colour, 4 px radius: `MEAS · SIM · EST · BENCH · ASSUME`
  (`ASSUME` has a dashed border).
- Hover or focus on the chip opens a popover: full word, one-line meaning, `source` text, and for engine
  outputs the SPEC section. Keyboard: chip is focusable, `Esc` closes.
- In dense tables the chip collapses to a 6 px coloured dot with the same popover; the table header carries a legend.
- If `provenance` is missing the component renders a red `UNTAGGED` chip. This is deliberate: an untagged
  number is a visible bug, not a silent one.

### 3.2 `TariffRibbon`
- 14 px high band above every time chart, exactly as wide as the plot area, 00–24.
- Segments: normal = `line`, solar = `solar` at 35% opacity with a solid 2 px top edge, peak = ribbon fill
  `#7F1D1D` token with a 2 px `peak` top edge.
- Each segment is labelled inside when wide enough: `NORMAL ₹8.88` · `SOLAR ₹7.11` · `PEAK ₹10.66 /kWh` — all three are `Valued` from the API.
- Thin vertical guides drop from the 09:00 and 17:00 boundaries through the chart below.
- Unverified tariff: a small `UNVERIFIED` tag at the right end linking to the tariff source note.
- A "now" marker appears only in live replay (E0).

### 3.3 `HeatClock`
A 24-hour ring, midnight at the top, clockwise. Outer ring = tariff windows. Inner ring = 96 thin ticks
whose length encodes eligible heat demand and whose colour shows who serves it (`electric`, `recovered`,
`coal`). Centre: one `Valued` (cost of a GJ at the hovered hour). Hovering a tick highlights the same slot in
every other chart on the page (shared hover context).

### 3.4 `SupplyStack`
Stacked bars per hour (96 slots summed to 24 for display; a toggle shows 15-minute resolution).
Order bottom-to-top: boiler · heat pump → process · tank → process, and above the demand line as a hatched
overlay: heat pump → tank. A 1.5 px `text` line traces demand; the stack must meet it in every bar — if it
ever does not, the bar is outlined in `peak` (this would be an invariant-3 bug).
Tooltip: slot time, tariff window, each series as a `Valued`, and the price per kWh.

### 3.5 `TankGauge` and SoC line
- Line chart on the shared axis: state of charge in kWh_th on the left, percent on the right, area fill
  `recovered` at 12%.
- Beside it, a vertical tank glyph (SVG, 48×120) whose fill height follows the hovered slot; labels
  "90 °C full" and "50 °C empty" from config.

### 3.6 `ClockFlipBars`
Horizontal bars, ₹ per GJ of useful heat: coal today, coal after fixes, heat pump at solar / normal / peak.
A vertical reference line sits at the coal-after-fixes value. Bars left of the line are `recovered`-edged
(cheaper than coal), bars right of it `peak`-edged. Title is the takeaway: "The same heat costs ₹581 at
noon and ₹872 at 8 PM" — the numbers in the title are `Valued` spans, not typed text.

### 3.7 `ConstraintList`
Rows of: status icon · constraint in plain words · measured margin as `Valued`.
`✓ Every batch gets its heat on time` · `✓ No bath temperature lowered` · `✓ 8,000 kg processed` ·
`✓ Heat pump never above 90 °C` · `✓ Contract demand: 41% headroom` · `! Boiler below 30% load for 61 slots`.
Checks use ✓ in `text`; warnings use `!` in `solar`; failures use ✕ in `peak`. Never colour alone.

### 3.8 `PlanDiff`
After a re-plan: moved slots get a 2 px `ember` outline for 4 s, a ghost of the old bar stays at 25% opacity,
and a summary strip reads "3 batches delayed 3 h → 14 slots changed · cost +₹1,240 · fuel +0.0 GJ ·
electricity +38 kWh" (all `Valued`, three separate figures per invariant 2).

### 3.9 `VerdictCard`
Three states, each with its own look, none styled as an error:
| State | Border / tint | Headline pattern |
|---|---|---|
| Go | `recovered` | "Go. Pays back in {payback} at your quote." |
| Go if | `solar` | "Go if the installed price is ≤ {breakeven}." |
| Not yet | `peak`, card tinted 6% | "Not yet. At {coal price} coal, no heat-pump price pays back in {target}." |
Below the headline, always the same three lines: fuel saved (GJ/day, ₹/yr) · electricity added (kWh/day,
₹/yr) · net (₹/yr). Then "What would change this" with the flip coal price.

### 3.10 Feedback states (same on every screen)
| State | Look |
|---|---|
| Loading | skeleton blocks in `panel-sunk` matching final layout; no spinners; charts draw axes first |
| Offline scenario | pill in the top bar: `● OFFLINE SCENARIO · reference day` in `solar`; all controls that need the server show the nearest precomputed result |
| Infeasible plan | chart replaced by a card: what failed in plain words, which hours, what to change; Accept disabled |
| Empty (no batches) | centred line: "No batches planned for this day." plus the day picker |
| Engine error | card with the message and a "copy details" button; never a blank page, never a stack trace |

---

## 4. Screens

Navigation rail order: Overview · Dispatcher · Planner · Recipe & Pinch · Health · Evidence · Carbon.
Top bar: plant name and cluster · day picker · tariff name with `UNVERIFIED` tag if so · offline pill ·
provenance legend button.

### 4.1 Owner Overview (P0) — "what is my heat costing me, and what do I do first?"
```
┌ H1 Plant T · Tarapur-Boisar ───────────────────────────────── [day] [legend] ┐
│ ┌ SEC hero (7 cols) ───────────────────┐ ┌ Clock-flip bars (5 cols) ───────┐ │
│ │ 15.54 → 12.05 → 9.15 MJ/kg  [EST]    │ │ coal today      ████████ 865    │ │
│ │ today · after fixes+recovery · +HP   │ │ coal fixed      ███████  737 ┃  │ │
│ │ stepped line, three labelled points  │ │ HP solar        █████    581 ┃  │ │
│ └──────────────────────────────────────┘ │ HP normal       ███████  726 ┃  │ │
│ ┌ KPI ┐ ┌ KPI ┐ ┌ KPI ┐ ┌ KPI ┐          │ HP peak         █████████ 872   │ │
│ │fuel │ │coal │ │CO₂/ │ │today│          └─────────────────────────────────┘ │
│ │cost │ │t/day│ │kg   │ │plan │ ┌ Heat clock (4) ┐ ┌ Do these first (8) ──┐ │
│ └─────┘ └─────┘ └─────┘ └─────┘ │   24 h ring    │ │ 1 Fix boiler  ₹27.9 L│ │
│                                 └────────────────┘ │ 2 Recover     ₹16.1 L│ │
│                                                    │ 3 Heat pump   Go if… │ │
└────────────────────────────────────────────────────┴──────────────────────┴─┘
```
- **SEC hero:** the one Display-size number on the screen. Three stages on a stepped line; each point is a
  `Valued`. Caption: "Final energy per kg of fabric. Simulated plant, estimated stages."
- **KPI tiles (4):** fuel cost per year · coal per day · CO₂ per kg fabric · today's planned cost vs
  "run on demand". Each tile: label, Number L, unit, chip, and one line of context in `muted`.
- **Do these first:** ranked by net ₹/yr. Each row: rank, action, net ₹/yr, what it needs (capex class:
  "maintenance", "small capex", "investment — see planner"), and a link to the screen that justifies it.
  Stage 3 shows the verdict text, not a bare number.
- **States:** offline → identical, with the pill. No plan for the day → the fourth tile reads "No plan yet"
  with a link to the Dispatcher.
- **Motion:** KPI count-up once; clock-flip bars grow from zero in order, 80 ms apart.

### 4.2 Dispatcher (P0) — "what runs when, tomorrow?"
```
┌ H1 Make heat at noon. Use it at night. ──────────── [Simulate a delay] [15 min|1 h] ┐
│ ┌ Plan (9 cols) ──────────────────────────────────────┐ ┌ Decision (3 cols) ─────┐ │
│ │ TARIFF RIBBON  NORMAL ₹8.88 │ SOLAR ₹7.11 │ PEAK ₹10.66│ │ Plan cost    ₹ … [EST] │ │
│ │ ┌ supply stack, kW_th ─────────────────────────────┐ │ │ vs no HP     −₹ …      │ │
│ │ │ ▇▇▆▆▅▅▇▇█████████▇▇▆▅▄▃▃▂▂   demand line ───     │ │ │ vs on-demand −₹ …      │ │
│ │ └──────────────────────────────────────────────────┘ │ │ ─────────────────────  │ │
│ │ ┌ tank state of charge, kWh_th ───────────┐ ┌tank┐   │ │ fuel       … GJ        │ │
│ │ │      ╱‾‾‾‾‾‾‾‾╲___                      │ │▓▓▓▓│   │ │ electricity … kWh      │ │
│ │ └─────────────────────────────────────────┘ └────┘   │ │ peak demand … kVA      │ │
│ │ ┌ plant demand, kVA  ───── contract line ─────────┐  │ │ ─────────────────────  │ │
│ │ └─────────────────────────────────────────────────┘  │ │ ✓ constraints (list)   │ │
│ └──────────────────────────────────────────────────────┘ │ [Accept][Modify][Reject]│ │
│ ┌ Plan vs two baselines (table, 12 cols) ─────────────────────────────────────────┐ │
│ │            cost ₹/day │ fuel GJ │ electricity kWh │ CO₂ t │ peak kVA            │ │
│ │ This plan  …          │ …       │ …               │ …     │ …                   │ │
│ │ No heat pump …  · Run on demand …   (difference row under each, in ₹ only)      │ │
│ └─────────────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────────────┘
```
- **Three stacked charts, one axis.** Supply stack (tall), tank SoC (medium), plant kVA with the contract
  line (short). One ribbon on top; guides at 09:00 and 17:00 run through all three. Hover is synchronised:
  one vertical cursor, one tooltip listing all three charts' values for that slot.
- **Decision column.** Cost first, then the two baseline differences in ₹. Below a divider: fuel,
  electricity, peak demand — **never** a "kWh saved" figure (invariant 2). Then the constraint list. Then
  the three buttons.
- **Accept / Modify / Reject.** Accept records the decision locally and shows "Accepted 14:02 — nothing is
  sent to equipment in this prototype" (invariant 9). Modify opens a side sheet with two adjustable
  limits only: heat-pump maximum and "do not run after HH:MM"; re-solves on apply. Reject asks for a
  one-line reason and keeps the previous plan.
- **Simulate a delay.** Opens a compact batch list (machine, recipe, kg, start). Select batches, choose a
  delay (30 min steps, up to 6 h), "Re-plan". Result arrives in under 2 s; `PlanDiff` runs. A toast shows
  the solve time as a `Valued`. Offline: the button offers the one pre-solved disruption and says so.
- **Baseline table.** Three rows × five columns of `Valued`. Difference rows show ₹ only. The column
  header for electricity reads "electricity used" — the plan uses *more* than baseline (a), and the
  table shows that plainly.
- **Warnings shown here.** "Boiler below 30% load for N slots" appears as a `!` row with a one-line
  explanation: "After electrification this boiler is oversized. Part-load efficiency is not yet modelled."
- **States.** Infeasible: charts replaced by the explanation card, baselines still shown. Heat pump never
  runs: stack is all `coal`, banner "At this coal price the cheapest plan is all boiler." kVA binding:
  the bound slots are outlined on the kVA chart and listed in the constraint row.
- **Keyboard.** `←/→` move the slot cursor, `Shift+←/→` jump an hour, `T` toggles the data table view of
  each chart, `D` opens "Simulate a delay", `A`/`M`/`R` trigger the three decisions after a confirm.
- **Under 1280 px** the decision column drops below the charts; under 768 px the baseline table becomes
  three stacked cards.

### 4.3 Planner (P0) — "should I buy a heat pump, and what is the most I should pay?"
```
┌ H1 Fuel-switch planner ─────────────────────────────────────────────────────┐
│ ┌ Inputs (4 cols) ───────────┐ ┌ Verdict (8 cols) ────────────────────────┐ │
│ │ Coal price   ₹[ 9.0 ]/kg   │ │  GO IF THE INSTALLED PRICE IS ≤ ₹38.3 L  │ │
│ │ 7 ───●──────────── 12      │ │  fuel saved        28.6 GJ/day  ₹ … /yr  │ │
│ │ Runs in  (Solar)(Normal)   │ │  electricity added 1,518 kWh/day ₹ … /yr │ │
│ │          (Peak)(Own PV)    │ │  net               +₹9.6 L /yr           │ │
│ │ Payback target  [4] yr     │ │  What would change this: coal ≥ ₹… /kg   │ │
│ │ Vendor quote  ₹[      ] L  │ └──────────────────────────────────────────┘ │
│ └────────────────────────────┘ ┌ Staged plan (8 cols) ────────────────────┐ │
│ ┌ Sizing (4 cols) ───────────┐ │ waterfall: 120.0 → 102.3 → 92.1 → 63.4   │ │
│ │ heat pump 645 kW_th        │ │ GJ/day, labelled Stage 1 · 2 · 3         │ │
│ │ electric  190 kW_e         │ └──────────────────────────────────────────┘ │
│ │ tank      73.9 m³ (90→50°C)│ ┌ Coal-price sensitivity (8 cols) ─────────┐ │
│ └────────────────────────────┘ │ breakeven capex vs coal ₹7–12, 4 lines   │ │
│                                │ zero line marked "not yet below here"    │ │
│                                └──────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────┘
```
- **Coal slider:** ₹7–12 in ₹0.5 steps, tick at the config value labelled "your plant". Arrow keys step,
  `Home`/`End` jump to the ends. The value field is editable and clamps with a note.
- **Run window:** segmented control. Each option carries its ₹/GJ underneath as a `Valued`, so the choice
  is informed before it is made. "Own PV" shows the assumed PV cost with its `ASSUME` chip.
- **Vendor quote:** empty by default with the hint "Enter a quote to see payback". Once filled, the
  verdict headline switches to the payback form and the sensitivity chart gains a horizontal quote line.
- **Sensitivity chart:** the current coal price is a vertical cursor that tracks the slider. Where a line
  crosses zero, a small marker reads the flip price.
- **Verdict transitions:** cross-fade over `enter`; the card border colour changes with it. No bounce.
- **Honesty line** under the card, always visible: "Estimate from a top-down model with {n} assumptions.
  The dispatcher's day-by-day result differs — see Evidence." with a link (D18).

### 4.4 Recipe & Pinch (P1) — "where does the heat go, and how much can come back?"
- **Batch Gantt:** rows = machines, x = the shared 00–24 axis with ribbon. Each batch is a bar segmented
  by step; segment colour = heat band (three sequential band tokens); hatch = boiler-only share. Drain
  events are small downward triangles sized by volume, coloured by temperature.
- **Compiled heat:** stacked area of low / mid / high on the same axis; beside it three totals and the
  two dispatcher inputs (eligible, boiler-only), all `Valued`.
- **Range sanity bar:** a horizontal scale 10–23 MJ/kg (benchmark, chip `BENCH`) with the plant's compiled
  value as a marker. Outside the range the marker turns `solar` with "outside the published range — check recipes".
- **Composite curves:** temperature (y) vs cumulative enthalpy (x). Hot curve `ember`, cold curve
  `electric`, overlap region shaded `recovered` at 15% and labelled with the recoverable GJ. The pinch
  region 35–55 °C is a horizontal band with its label; ΔT_min is drawn as a bracket at the closest approach.
- **"We bank one-sixth" card:** theoretical recovery vs what Stage 2 claims, with the four reasons
  (batch timing, fouling, ETP limits, space) as short lines.
- **Placement check:** two rows per SPEC §6 — "source is effluent below its discharge target ✓" and
  "sink is above the pinch region ✓".

### 4.5 Health (P1) — "is the boiler wasting coal today, and when should it be cleaned?"
- **Efficiency strip:** current indirect efficiency vs target as `Valued`, with the loss breakdown as a
  single horizontal stacked bar (dry flue gas, moisture, radiation, unburnt…), largest loss labelled.
- **Events list:** one row per detected event — kind, since when, ₹/day and kg coal/day, evidence line
  ("O₂ 9.8% for 3 h at 60% load"). Sorted by ₹/day. Everything is `SIM`.
- **Fouling trend:** residual stack temperature over days, fitted line, shaded uncertainty, a vertical
  marker "cleaning pays from {date}" and the running extra cost. Not enough history → the chart shows the
  points it has and the line "Need 7 days to project a date."

### 4.6 Evidence (P1) — "why should anyone believe this?"
- **30-day table:** rows = this plan, no heat pump, run on demand; columns = ₹, fuel GJ, electricity kWh,
  tCO₂, peak kVA, each as median with a P10–P90 range bar drawn in the cell.
- **Day strip:** 30 small squares, coloured by saving vs baseline (b); a losing day is `peak`-outlined and
  clickable. Infeasible days are hatched.
- **M&V chart:** baseline prediction band vs metered fuel, daily, with CV(RMSE) and bias as `Valued` and the
  pass/fail line against the 20% threshold.
- **Assumption register:** a table rendered from `Plant.inputs` — name, value, unit, provenance, source.
  Filter chips by provenance. This is the closing slide of the demo: "every number tagged".

### 4.7 Carbon sheet (P2) — for a brand's sourcing team
One printable page (A4, light print stylesheet): Scope 1 and Scope 2 per kg fabric by stage, factor names
and versions (CEA v22), location-based method stated, biogenic line present and empty, and the sentence
"Time-shifting electricity does not change these figures" (D4).

### 4.8 Operator mobile (P2) — 360 px, one thumb
- One card at a time. Top: efficiency ring vs target. Middle: the single most costly alert with ₹/hour,
  two 56 px buttons **Done** / **Not now**. Bottom: next plan step ("Heat pump starts 09:00").
- Sentences of eight words or fewer. No tables, no charts with axes. Touch targets ≥ 44 px, text ≥ 16 px.
- Stretch only: a Hindi / Marathi label set. Not built unless everything above is done.

### 4.9 Landing (static frame now, animated later — D22)
Final frame only: the tariff ring at full day, the tank glyph, three figures (₹581 · ₹726 · ₹872 against
the ₹737 coal line, all `Valued` from the scenario JSON), the line **Heat has a clock.**, the SEC step
15.5 → 12.1 MJ/kg, and one button **Open the plant** → Overview. If the animation is built, it scrubs
toward exactly this frame, so nothing is thrown away.

---

## 5. Demo mode
`?demo=1` adds a slim step rail at the bottom: the eight steps of `PROJECT.md §9`, current step highlighted.
- Keys `1`–`8` jump to the screen and scroll position for that step; `Space` advances.
- Step 4 pre-selects the three batches and the 3 h delay, so one key press runs the re-plan.
- Step 7 animates the coal slider ₹7 → ₹12 at a fixed pace so the verdict flip is seen, then hands the
  slider back.
- A small timer shows elapsed time against six minutes. None of this appears without the query flag.

---

## 6. Accessibility
- Text contrast ≥ 4.5:1 (`muted` on `panel` is the tightest pair — tested). Non-text marks ≥ 3:1.
- Every chart: `aria-label` stating the takeaway, plus a "view as table" toggle that renders the same data
  as a real `<table>`.
- Focus ring: 2 px `electric`, 2 px offset, on every interactive element; never removed.
- Colour is never the only signal: icons, patterns and text carry the same meaning.
- `prefers-reduced-motion`: all durations become `instant`; count-ups show the final number.
- Language set on `<html>`; rupee and unit symbols have text alternatives for screen readers ("rupees per gigajoule").

## 7. Copy rules
- Card titles are takeaways with a verb: "Make heat at noon. Use it at night."
- Say what the number is, never what the feature is called. "Coal burnt per day", not "Fuel KPI".
- Simulated and estimated values are called that in the sentence, not only in the chip.
- Never write "savings" next to kWh for a time shift. Rupees only.
- Errors say what happened, in the plant's terms, and what to do next.
- "Not yet" is a recommendation. It is written with the same confidence as "Go".

## 8. What is deliberately absent
Pie charts, 3D, gradients on data, gauges with needles, a login screen, settings pages, dark/light toggle,
notification centre, any control that writes to equipment.

## 9. Built in Phase 5 — where the build differs from this spec (D36)
- **Health (28 Nov):** a simulated development-seed month, not live data. No efficiency strip (indirect efficiency is not
  built, Q17; the notice saying so sits below the trend and events, 4 Dec), no rupees or coal per event (SPEC §7 gives no formula, so events are in time order), no uncertainty band, and
  days into the month instead of calendar dates. An "as of day" slider replays the forecast; it opens on the latest day.
- **Recipe & Pinch (28 Nov):** the claim card is not titled "We bank one-sixth": on the reference day the engine's share is
  about a fifth, so the card shows the share it computes. The hatch marks a step with boiler-only heat, not the share's size.
- **Evidence (28 Nov):** shows what the final evaluation measured. The table is the plan *against* each baseline (rupees saved,
  coal fuel saved, heat-pump electricity added, peak added), not per-strategy totals; no tCO₂ column, no M&V bias and no
  daily baseline-band chart, because the report holds none. The limits, including the excluded demand charge, come first.
- **Overview:** loads the whole scenario, not `GET /overview`. Row order: SEC hero + price bars, four tiles, heat clock +
  "Do these first". The 30-day chart is not built (Phase 7). Actions for screens that do not exist yet say "screen coming later".
- **Heat clock:** one focusable ring (arrow keys, Shift for an hour, pointer) instead of 96 tab stops; the readout shows
  that slot's boiler, heat pump and tank values.
- **Clock-flip bars:** coloured by what they are (boiler, heat pump); the dashed line is coal after fixes.
- **Planner:** staged plan as descending bars, not a waterfall; own-PV flip price listed in text when off the axis;
  a "View as table" toggle on the sensitivity chart; sliders step by the precomputed grid's steps; the "not yet" sentence
  names the selected window and its hours.

**D47 (29 Nov): wheeling and the demand charge.** The figures drawn in the wireframes above (₹581, ₹872, ₹38.3 L, 9.15 MJ/kg)
are the energy-only reference; the screens show the figures of docs/NUMBERS.md. Added to the screens:
- Planner: "Yes up to X kW_th; beyond that, not yet" above the verdict, a "Demand charge added" row, what the whole design
  would net, and a card for the free demand headroom with its condition and the energy-only reference prices. The sizing card
  is titled "The full design".
- Dispatcher: billed demand and demand charge in the decision column and table, the billed floor on the kVA chart, the demand
  charge in the re-plan summary.
- Overview: the third SEC step is the recommended heat pump, with the full design beside it; the heat-pump action names the size.
- The Dispatcher headline is "Make heat at noon. Use it into the evening.": the tank no longer lasts the night.
- Demo mode (§5): step 6 opens the Health forecast on the latest day that gives a cleaning date; step 7 walks the coal
  price up and then rests on the plant's own price; the clock has a restart button.
- Landing: the three story sentences were rewritten (the heat pump no longer runs flat out, and the tank covers only the start
  of the evening).
\r\n