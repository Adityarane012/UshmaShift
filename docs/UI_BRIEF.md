# UI_BRIEF.md — how UshmaShift should look and behave

Visual reference: the **UshmaShift UI Inspiration** design canvas (claude.ai, private to Aditya — share it
with teammates from its Share menu). Five boards: Owner Overview, Dispatcher, Recipe Compiler + Auto-Pinch,
Fuel-Switch Planner (interactive), Boiler operator (mobile). Treat them as direction, not pixel specs.

## 1. Concept: "an instrument panel at night"
Dark, calm, numeric. An energy-company jury should feel they are looking at an operations tool, not a
student dashboard. One signature element repeats everywhere: **the 24-hour tariff ribbon** (normal / solar /
peak) sits above every time-based chart, so "heat has a clock" is visible on every screen.

## 2. Tokens (put these in `web/lib/tokens.css` and Tailwind config — never hard-code elsewhere)
| Token | Hex | Meaning — use only for this |
|---|---|---|
| `bg` | #0F1115 | page ground |
| `panel` | #171A21 | cards |
| `panel-sunk` | #13161C | rows, chart plots |
| `line` | #2A2F3A | hairlines, borders |
| `text` | #EDEAE6 | primary text |
| `muted` | #A8A29E | labels, axes (passes 4.5:1 on `panel`) |
| `ember` | #FF6B2C | heat, coal, primary action |
| `solar` | #FBBF24 | solar-hour window, estimates |
| `peak` | #F87171 (ribbon fill #7F1D1D) | evening premium, losses |
| `recovered` | #2DD4BF | recovered heat, savings, tank discharge |
| `electric` | #38BDF8 | heat-pump / electric heat |
| `coal` | #78716C | boiler output |
| heat bands (sequential) | #FDBA74 ≤60 °C · #FF6B2C 60–90 °C · #C2410C >90 °C/steam | E1 charts only |

Colour carries meaning, so never reuse `solar` for decoration or `recovered` for "good" in an unrelated chart.

## 3. Type
- **Space Grotesk** 600–700 for headings · **IBM Plex Sans** for body · **IBM Plex Mono** for *every* number,
  axis label and unit. Numbers right-aligned in tables, tabular figures.
- Units always visible and suffixed: `MJ/kg`, `kW_th`, `kW_e`, `₹/GJ`, `GJ/day`.

## 4. Provenance chips (mandatory — CLAUDE.md invariant 5)
| Chip | Border/text | When |
|---|---|---|
| `MEAS` | #38BDF8 | from a sensor or bill (none in the prototype) |
| `SIM` | #A78BFA | from the simulator |
| `EST` | #FBBF24 | engine estimate from assumptions |
| `BENCH` | #78716C | published benchmark (show source on hover) |
| `ASSUME` | #A8A29E, dashed border | team assumption awaiting plant data (D21) |
Render from the API's `provenance` field — never hard-code a chip next to a number.

## 5. Screens (priority order = build order)
1. **Dispatcher** (P0) — tariff ribbon; stacked hourly supply (boiler / HP→process / HP→tank / tank→process);
   tank state-of-charge line; plan vs 2 baselines table; constraints-checked list; Accept / Modify / Reject;
   "Simulate a delay" re-plans live.
2. **Owner Overview** (P0) — SEC hero (15.5 → 12.1 MJ/kg), 30-day M&V chart, 4 KPI tiles, heat clock,
   "Do these first" ranked by net ₹/yr, clock-flip bars.
3. **Planner** (P0, interactive) — coal-price slider, run-window toggle, payback-target slider, vendor-quote input
   → verdict (Go / Go if ≤ ₹X / Not yet). Formula is in `docs/SPEC_MODELS.md §9`; the design board already
   implements it in JS and matches golden values at defaults.
4. **Recipe & Pinch** (P1) — Gantt by temperature band, compiled heat totals, range sanity bar vs 10–23 MJ/kg,
   composite curves, "we bank 1/6" card, heat-pump placement check.
5. **Operator mobile** (P2) — efficiency ring vs target, one alert at a time with ₹/hr and Done / Not now,
   fouling prediction, next plan step. 44 px touch targets.

## 6. Interaction rules
- Every recommendation shows: the action, ₹/yr (or ₹/hr), the constraint checks, and the provenance chip.
- "Not yet" is a first-class state with its own styling (red-tinted card), not an error.
- Re-plans must show what changed (diff the plan; highlight slots that moved).
- Empty / API-down state: fall back to `data/scenarios/*.json` and show a small "offline scenario" badge.
- Accessibility: real `<button>`/`<a>`/`<label>`; colours that must be told apart also differ in lightness;
  every chart has an `aria-label` that states its takeaway.

## 6a. Motion (D14)
- **Landing hero — one pinned section, scrubbed by scroll, 00:00 → 24:00:**
  1. tariff ring draws; hour hand sweeps with scroll progress
  2. 09:00 ring segment goes `solar`; heat pump on; tank level rises
  3. 17:00 segment goes `peak`; heat pump off; tank drains into night baths
  4. counter tracks the hour: ₹581 → ₹726 → ₹872 /GJ against a fixed coal line at ₹737
  5. final frame: *Heat has a clock* · SEC 15.5 → 12.1 MJ/kg · **Open the plant** → Owner Overview
- All values come from `data/scenarios/*.json` with their provenance chips. No typed-in numbers.
- GSAP ScrollTrigger owns this section only; everything else uses Motion (entrances ≤ 300 ms, count-ups on
  KPI tiles, layout transitions when the dispatcher re-plans — animate the slots that *moved*).
- `prefers-reduced-motion`: render the final frame statically. Animate only transform, opacity,
  `stroke-dashoffset`. SVG + code only, target < 150 KB for the hero. Test on the presenting laptop.
- Motion must explain a state change. If removing an animation loses no information, remove it.

## 7. Charts
- Recharts. One idea per chart; the title states the takeaway ("Make heat at noon. Use it at night.").
- Time axis always 00–24 with the tariff ribbon aligned to it.
- Stacked bars for supply mix; lines for state (tank SoC, SEC); horizontal bars for ₹/GJ comparisons.
- No pie charts, no 3D, no gradients on data.
