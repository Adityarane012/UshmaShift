"""docs/NUMBERS.md: the figures the deck and the write-up may quote, written from engine output (D47).

Pure: no file, network or clock access; `scenarios.py` loads the inputs and writes the file. Nothing here computes a
model figure. Values and provenance tags are the payloads' and the evaluation report's own; this chooses which to list,
prints them for people, and attaches the documents and pages behind the config inputs. The one arithmetic done here is
section 10's: a change between two engine figures, and a daily figure times the days in a year.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from ushma.types import Plant, Tariff, Valued, derive_provenance

RATES = "MERC 75/2025 p.100"
TOD = "MERC 75/2025 Table 8, pp.76-77"
RULE = "Circular 347, unread (D47)"
SUPPLY_CODE = "Supply Code 2021, Reg. 3.2(b)-(c)"
CEA = "CEA v22"
LEGEND = (
    "- **MERC 75/2025**: MERC order, Case 75 of 2025, 25 Mar 2026 (page numbers are PDF pages).",
    "- **Circular 347**: MSEDCL Commercial Circular 347, as the user stated it. It was not found or read.",
    "- **Supply Code 2021**: MERC Electricity Supply Code and Standards of Performance Regulations, 2021.",
    "- **CEA v22**: CEA CO2 Baseline Database, version 22 (Aug 2026).",
    "- **SPEC §n**: docs/SPEC_MODELS.md, the formula the engine computes the figure with.",
)
CASES = ("250", "150", "350", "nofloor")
"""Keys of the evaluation reports: contract demand in kVA, or "nofloor" (the default contract, recorded demand only)."""


def case_label(key: str, report: Mapping[str, Any]) -> str:
    """The case's name, from the report's own parameters."""
    contract = report["metadata"]["parameters"]["contract_demand_kva"]
    if key == "nofloor":
        return f"{contract:.0f} kVA, no floor"
    return f"{contract:.0f} kVA" + (" (default)" if key == "250" else "")


# ---------------------------------------------------------------- arithmetic (section 10)
def change_frac(before: float, after: float) -> float:
    """(after - before) / before, a fraction; negative is a fall. ValueError unless before > 0 and both are finite."""
    if not (math.isfinite(before) and math.isfinite(after) and before > 0):
        raise ValueError(f"a change needs a positive starting figure and a finite end, got {before} -> {after}")
    return (after - before) / before


def per_year(value_per_day: float, operating_days_per_year: float) -> float:
    """value/year = value/day x operating days. ValueError for a non-finite value or days outside 1..366."""
    if not (math.isfinite(value_per_day) and 1 <= operating_days_per_year <= 366):
        raise ValueError(f"cannot make a year of {value_per_day} a day over {operating_days_per_year} days")
    return value_per_day * operating_days_per_year


# ---------------------------------------------------------------- printing
def _group(x: float, decimals: int) -> str:
    """Indian digit grouping: 1234567 -> 12,34,567."""
    sign = "-" if round(x, decimals) < 0 else ""
    whole, _, frac = f"{abs(x):.{decimals}f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join([head, *parts, tail] if head else [*parts, tail])
    return sign + whole + ("." + frac if frac else "")


def _rs(x: float, per: str = "") -> str:
    sign = "-" if x < 0 else ""
    a = abs(x)
    if a >= 1e7:
        return f"{sign}₹{a / 1e7:.2f} crore{per}"
    if a >= 1e5:
        return f"{sign}₹{a / 1e5:.1f} lakh{per}"
    return f"{sign}₹{_group(a, 0)}{per}"


def _num(x: float, unit: str, decimals: int = 0) -> str:
    return f"{_group(x, decimals)} {unit}".strip()


def _fmt(v: Mapping[str, Any], decimals: int = 0) -> str:
    """A tagged engine number as text, by its unit."""
    value, unit = v["value"], v["unit"]
    if unit.startswith("₹/yr"):
        return _rs(value, " a year")
    if unit == "₹":
        return _rs(value)
    if unit in ("₹/day", "₹/GJ"):
        return _rs(value, unit[1:])
    if unit in ("₹/kg", "₹/kWh", "₹/kVAh"):
        return f"₹{value:.2f}{unit[1:]}"
    if unit == "₹/kVA/month":
        return f"₹{_group(value, 0)}/kVA/month"
    if unit == "fraction":
        return f"{value * 100:.0f} %"
    return _num(value, unit, decimals)


def _row(name: str, value: str, tag: str, source: str) -> str:
    return f"| {name} | {value} | {tag} | {source} |"


def _table(rows: Sequence[str]) -> list[str]:
    return ["| Number | Value | Tag | Source |", "|---|---|---|---|", *rows, ""]


def _v(name: str, v: Mapping[str, Any], source: str, decimals: int = 0) -> str:
    return _row(name, _fmt(v, decimals), v["provenance"], source)


# ---------------------------------------------------------------- sections
def _tod_text(tariff: Tariff) -> str:
    """The annual-average time-of-day table in words, from config."""
    parts = []
    for w in tariff.windows:
        change = round((tariff.multipliers["annual_average"][w.name] - 1) * 100)
        hours = f"{w.name} {w.start_min // 60:02d}-{w.end_min // 60:02d}"
        parts.append(f"{hours} {change:+d} %" if change else f"{hours} no change")
    return ", ".join(parts)


def _tariff_rows(tariff: Tariff, plant: Plant, ref: Mapping[str, Any]) -> list[str]:
    wheeling = tariff.inputs["wheeling_rs_per_kvah"]
    contract = plant.inputs["contract_kva"]
    lt_kva, lt_kw = tariff.inputs["lt_max_kva"], tariff.inputs["lt_max_kw"]
    peak = ref["dispatch"]["baselines"]["run_on_demand"]["totals"]["peak_kva"]["value"]
    return _table([
        _row("Energy charge, HT I(A), FY 2026-27", f"₹{tariff.energy_rs_per_kvah:.2f}/kVAh", tariff.provenance, RATES),
        _row("Wheeling charge, HT, every hour", f"₹{wheeling.value:.2f}/kVAh", wheeling.provenance,
             f"{RATES}; no time-of-day on it: {TOD}"),
        _row("Time-of-day on the energy charge, annual average", _tod_text(tariff), tariff.provenance, TOD),
        _row("Demand charge rate", f"₹{_group(tariff.demand_rs_per_kva_month, 0)}/kVA/month", tariff.provenance, RATES),
        _row("Billed demand rule",
             f"max(demand 06:00-22:00, {tariff.billing_floor_frac:.0%} of contract demand)", "assumption", RULE),
        _row("Contract demand assumed for the plant", f"{contract.value:.0f} kVA", contract.provenance,
             f"smallest round value at or above the {peak:.1f} kVA peak with the heat pump running on demand (D47)"),
        _row("Low-tension limit (above it, HT supply)", f"{lt_kw.value:.0f} kW / {lt_kva.value:.0f} kVA",
             lt_kva.provenance, SUPPLY_CODE),
    ])


def _price_rows(ref: Mapping[str, Any]) -> list[str]:
    planner = ref["planner"]
    flip = {c["id"]: c["rs_per_gj_useful"] for c in planner["clock_flip"]}
    paid = f"computed (SPEC §1, §3): energy × time-of-day + wheeling, power factor, COP, tank loss; {RATES}; {TOD}"
    coal = "computed (SPEC §2) from assumed coal price, calorific value and efficiencies (config)"
    rows = [_v("Coal heat today, per useful GJ", flip["coal_today"], coal),
            _v("Coal heat after boiler fixes", flip["coal_after_fixes"], coal),
            _v("Heat-pump heat, solar hours, with wheeling", flip["heat_pump_solar"], paid),
            _v("Heat-pump heat, normal hours, with wheeling", flip["heat_pump_normal"], paid),
            _v("Heat-pump heat, evening peak, with wheeling", flip["heat_pump_peak"], paid),
            _v("Heat-pump heat from own solar (no wheeling)", planner["window_cost_rs_per_gj"]["pv"],
               "computed (SPEC §3) from the assumed PV price")]
    rows += [_v(f"Electricity price paid, {w['name']} hours", w["price_rs_per_kwh"], paid) for w in ref["tariff"]["windows"]]
    return _table(rows)


def _headroom_rows(ref: Mapping[str, Any]) -> list[str]:
    d = ref["planner"]["demand"]
    how = f"computed (SPEC §8a); {RULE}; plant load and COP assumed (config)"
    return _table([
        _v("Billing floor", d["billing_floor_kva"], how, 1),
        _v("Plant's own peak, no heat pump", d["base_md_kva"], "computed from assumed electricity use, flat load shape", 1),
        _v("Free demand headroom", d["free_headroom_kva"], how, 1),
        _v("Heat pump that fits under it", d["fits_hp_kw_th"], how),
        _v("Largest heat pump the contract demand allows", d["contract_allows_hp_kw_th"], how),
        _v("Demand charge on the headroom if the contract exists only for the heat pump", d["headroom_charge_rs_per_year"],
           f"computed (SPEC §8a): 12 × rate × (floor − own peak); {RATES}; {RULE}"),
    ])


def _planner_rows(ref: Mapping[str, Any], grid: Mapping[str, Any], decision: Mapping[str, Any]) -> list[str]:
    planner = ref["planner"]
    how = f"computed (SPEC §8a, §9) at the plant's assumed inputs; {RATES}; {RULE}"
    reference = planner["energy_only_reference"]
    rows = [
        _v("Recommended heat pump (yes up to this; beyond that, not yet)", decision["hp_kw_th"], how),
        _v("Planner's full design", decision["planned_hp_kw_th"], how),
        _v("Net saving a year at the recommended size", decision["net_rs_per_year"], how),
        _v(f"Most to pay for it ({planner['payback_target_years']['value']:.0f}-year payback)",
           decision["breakeven_capex_rs"], how),
        _v("Demand charge the full design would add", decision["planned_demand_charge_rs_per_year"], how),
        _v("Net saving a year of the full design", decision["planned_net_rs_per_year"], how),
        _v("Coal price below which no heat pump pays (solar)", grid["flip_coal_rs_per_kg"]["solar"], how),
        _v("Coal price above which the full design pays more", grid["full_size_coal_rs_per_kg"]["solar"], how),
        _v("Coal price at which normal-hours running starts to pay", grid["flip_coal_rs_per_kg"]["normal"], how),
        _v("Coal price at which evening running starts to pay", grid["flip_coal_rs_per_kg"]["peak"], how),
        _v("Net saving a year, full design on own solar PV", planner["s3_net_rs_per_year"]["pv"],
           "computed (SPEC §9); PV price assumed, behind the meter, no wheeling or demand charge"),
        _v("Fuel saved by boiler fixes (Stage 1)", planner["saving_rs_per_year"]["s1"], "computed (SPEC §9); coal only"),
        _v("Fuel saved by effluent recovery (Stage 2)", planner["saving_rs_per_year"]["s2"], "computed (SPEC §9); coal only"),
    ]
    golden = "SPEC §9 golden value (reference/golden.py): no wheeling, no demand charge. Not what the plant pays"
    rows_ref = [_v(f"Energy-only reference: heat pump per GJ, {w}", reference["window_cost_rs_per_gj"][w], golden)
                for w in ("solar", "normal", "peak")]
    rows_ref += [_v("Energy-only reference: Stage 3 net a year, solar", reference["s3_net_rs_per_year"]["solar"], golden),
                 _v("Energy-only reference: breakeven price, solar", reference["breakeven_capex_rs"]["solar"], golden)]
    return _table(rows) + ["### Energy-only reference (the golden figures)", ""] + _table(rows_ref)


def _plant_rows(ref: Mapping[str, Any]) -> list[str]:
    planner = ref["planner"]
    how = "computed (SPEC §9), the top-down planner on assumed plant inputs"
    co2 = f"computed (SPEC §9); emission factors: {CEA}"
    fuel, sec = planner["fuel_gj_per_day"], planner["sec_mj_per_kg"]
    year, kg = planner["co2_t_per_year"], planner["co2_kg_per_kg_fabric"]
    inputs = {i["field"]: i["value"] for i in ref["plant"]["inputs"]}
    rows = [
        _v("Fabric processed", inputs["fabric_t_per_day"], "assumption (config)", 0),
        _v("Coal burnt today", planner["coal_t_per_day_base"], how, 2),
        _v("Fuel cost a year today", planner["fuel_cost_rs_per_year_base"], how),
        _row(f"Share of useful heat needed at {inputs['hp_max_delivery_temp_c']['value']:.0f} °C or below",
             _fmt(inputs["low_temp_share"]),
             inputs["low_temp_share"]["provenance"], "assumption (config), the planner's input"),
    ]
    for key, label in (("base", "today"), ("s1", "after boiler fixes"), ("s12", "after effluent recovery"),
                       ("s3", "with the full heat-pump design")):
        rows.append(_v(f"Fuel input {label}", fuel[key], how, 1))
    for key, label in (("base", "today"), ("s12", "after fixes and recovery"),
                       ("s3_recommended", "with the recommended heat pump"), ("s3", "with the full design")):
        rows.append(_v(f"Energy per kg of fabric, {label}", sec[key], how, 2))
    for key, label in (("base", "today"), ("s12", "after fixes and recovery"),
                       ("s3_grid_recommended", "with the recommended heat pump"), ("s3_grid", "with the full design"),
                       ("s3_pv", "with the full design on own solar")):
        rows.append(_v(f"CO₂ a year, {label}", year[key], co2))
    for key, label in (("base", "today"), ("s3_grid_recommended", "with the recommended heat pump")):
        rows.append(_v(f"CO₂ per kg of fabric, {label}", kg[key], co2, 2))
    return _table(rows)


def _day_rows(ref: Mapping[str, Any], delayed: Mapping[str, Any]) -> list[str]:
    dispatch = ref["dispatch"]
    how = f"computed: dispatcher on the simulated reference day (SPEC §8); {RATES}; {RULE}"
    plans = (("this plan", dispatch["plan"]), ("no heat pump", dispatch["baselines"]["no_heat_pump"]),
             ("run on demand", dispatch["baselines"]["run_on_demand"]))
    rows = []
    for label, plan in plans:
        t = plan["totals"]
        rows += [_v(f"Day cost, {label}", t["cost_rs_per_day"], how), _v(f"of which demand charge, {label}",
                 t["demand_charge_rs_per_day"], how), _v(f"CO₂ a day, {label}", t["co2_t_per_day"], how + f"; {CEA}", 2)]
    for key, label in (("vs_no_heat_pump", "no heat pump"), ("vs_run_on_demand", "run on demand")):
        c = dispatch["comparison"][key]
        rows += [_v(f"Saved a day against {label}", c["saving_rs_per_day"], how),
                 _v(f"Coal fuel saved against {label} (negative: more coal)", c["fuel_saved_gj_per_day"], how, 1),
                 _v(f"Electricity added against {label} (negative: less)", c["electricity_added_kwh_per_day"], how)]
    totals = dispatch["plan"]["totals"]
    rows += [_v("Maximum demand of the plan, 06:00-22:00", totals["md_kva"], how, 1),
             _v("Heat from the heat pump a day", totals["hp_heat_gj_per_day"], how, 1)]
    diff = delayed["disruption"]["diff"]
    rows += [_row("Slots changed when three batches start 3 h late", str(len(diff["changed_slots"])),
                  diff["cost_rs_per_day"]["provenance"], how),
             _v("Change in day cost with that delay", diff["cost_rs_per_day"], how)]
    bath = ref["demand"]["totals"]
    preheat = next(i["value"]["value"] for i in ref["plant"]["inputs"] if i["field"] == "max_preheat_temp_c")
    compiled = (f"computed: recipe compiler on the simulated reference day (SPEC §5); preheat up to {preheat:.0f} °C "
                "assumed (D26)")
    rows += [_v("Bath heat in the compiled day", bath["bath_heat_gj_per_day"], compiled, 1),
             _v("of which a heat pump may serve, preheat included", bath["eligible_gj_per_day"], compiled, 1),
             _v("Share of the compiled bath heat a heat pump may serve", bath["eligible_share"],
                compiled + "; bath heat only, not the planner's low-temperature input of section 5")]
    pinch = ref["pinch"]
    source = "computed: pinch on the compiled reference day (SPEC §6); recipes assumed"
    rows += [_v("Heat recoverable from effluent, pinch limit", pinch["recoverable_gj_per_day"], source, 1),
             _v("Heat the plan banks from effluent", pinch["claimed_gj_per_day"], "assumed share of low-temperature heat (D12)", 1),
             _v("Share of the pinch limit banked", pinch["claimed_share_of_recoverable"], source)]
    return _table(rows)


def _metric(report: Mapping[str, Any], name: str) -> Mapping[str, float]:
    return report["metrics"][name]


def _band(report: Mapping[str, Any], name: str, decimals: int = 0) -> str:
    m = _metric(report, name)
    return f"{_group(m['median'], decimals)} ({_group(m['p10'], decimals)} to {_group(m['p90'], decimals)})"


def _evaluation(reports: Mapping[str, Any]) -> list[str]:
    main = reports["250"]
    meta = main["metadata"]
    source = f"evaluation of {meta['date']}, {meta['runs']} runs of {meta['days']} days (eval/reports/final.md)"
    rows = []
    for short, label in (("vs_no_hp", "no heat pump"), ("vs_run_on_demand", "run on demand")):
        rows += [
            _row(f"Median day saved against {label} (P10 to P90)", f"₹{_band(main, f'{short}.cost_saved_rs.daily_median')}",
                 "simulated", source),
            _row(f"of which demand charge, against {label}",
                 f"₹{_band(main, f'{short}.demand_charge_saved_rs.daily_median')}", "simulated", source),
            _row(f"Billed on each run's highest day, against {label}",
                 f"₹{_band(main, f'{short}.cost_saved_month_billed_rs_per_day')}", "simulated", source),
            _row(f"Coal fuel saved a day against {label} (negative: more coal)",
                 f"{_band(main, f'{short}.fuel_saved_gj.daily_median', 1)} GJ", "simulated", source),
            _row(f"Heat-pump electricity added a day against {label}",
                 f"{_band(main, f'{short}.hp_elec_added_kwh.daily_median')} kWh", "simulated", source),
        ]
    days = sum(_metric(main, "days.evaluated")["per_run"])
    for short, label in (("vs_no_hp", "no heat pump"), ("vs_run_on_demand", "run on demand")):
        lost = sum(_metric(main, f"{short}.days_dispatcher_costlier")["per_run"])
        rows.append(_row(f"Days the plan costs more than {label}", f"{lost:.0f} of {days:.0f}", "simulated", source))
    pooled = main["pooled_over_runs"]
    for kind, label in (("excess_air", "excess air"), ("condensate", "condensate faults"),
                        ("hx_fouling", "heat-exchanger fouling"), ("batch_slip", "batch slip")):
        p = pooled[kind]
        rows.append(_row(f"Detector recall, {label} (pooled)", f"{p['recall']:.2f} ({p['faults_hit']} of {p['faults_in_log']})",
                         "simulated", source + "; not a blind test"))
        rows.append(_row(f"Detector precision, {label} (pooled)", f"{p['precision']:.2f}", "simulated",
                         source + "; not a blind test"))
    rows += [
        _row("Boiler fouling flagged before cleaning",
             f"{pooled['boiler_fouling']['flagged_before_cleaning']} of {pooled['boiler_fouling']['faults_in_log']}",
             "simulated", source),
        _row("M&V CV(RMSE) on held-out days", f"{_band(main, 'mv.cv_rmse_pct', 2)} %", "simulated",
             source + "; meter noise assumed"),
        _row("M&V estimated minus true fuel saved", f"{_band(main, 'mv.error_pct_of_true', 1)} % of true", "simulated",
             source),
    ]
    return _table(rows)


def _sensitivity(reports: Mapping[str, Any]) -> list[str]:
    source = "evaluation harness, same seed, eval/reports/final_evaluation_d47*.json"
    rows = []
    for key in CASES:
        r = reports[key]
        label = case_label(key, r)
        p = r["metadata"]["parameters"]
        md = _metric(r, "strategy.dispatch.md_kva.daily_median")["median"]
        rows += [
            _row(f"{label}: billing floor", f"{p['billing_floor_kva']:.1f} kVA", "estimated", RULE),
            _row(f"{label}: plan's maximum demand", f"{md:.1f} kVA", "simulated", source),
            _row(f"{label}: saved a day against no heat pump", f"₹{_band(r, 'vs_no_hp.cost_saved_rs.daily_median')}",
                 "simulated", source),
            _row(f"{label}: saved a day against run on demand",
                 f"₹{_band(r, 'vs_run_on_demand.cost_saved_rs.daily_median')}", "simulated", source),
            _row(f"{label}: coal fuel saved a day against no heat pump",
                 f"{_band(r, 'vs_no_hp.fuel_saved_gj.daily_median', 1)} GJ", "simulated", source),
        ]
    return _table(rows)


def _health_rows(health: Mapping[str, Any]) -> list[str]:
    dated = [f for f in health["forecasts"] if f["cleaning_day"] is not None]
    source = "computed: fouling trend on the dev-seed telemetry (SPEC §7); cleaning cost is a placeholder assumption"
    rows = []
    for f, day_label, from_label in (
            (dated[0], "First day on which a cleaning date can be given", "Cleaning pays from, as forecast on that day"),
            (dated[-1], "Latest day with a cleaning date (the demo's step 6)",
             "Cleaning pays from, as forecast on the latest such day")):
        tag = f["cleaning_day"]["provenance"]
        rows += [_row(day_label, f"day {f['seq']}", tag, source),
                 _row(from_label, f"day {f['cleaning_day']['value']:.0f} of the run", tag, source)]
    return _table(rows)


def _write_up_rows(ref: Mapping[str, Any], report: Mapping[str, Any], plant: Plant,
                   costs: Mapping[str, Valued]) -> list[str]:
    planner, days = ref["planner"], plant.inputs["operating_days_per_year"]
    rows = []
    changes = (
        ("Energy per kg of fabric", "sec_mj_per_kg",
         (("s12", "after fixes and recovery"), ("s3_recommended", "with the recommended heat pump"),
          ("s3", "with the full design"))),
        ("CO₂ a year", "co2_t_per_year",
         (("s12", "after fixes and recovery"), ("s3_grid_recommended", "with the recommended heat pump"),
          ("s3_grid", "with the full design"), ("s3_pv", "with the full design on own solar"))),
    )
    for what, series, steps in changes:
        base = planner[series]["base"]
        for key, label in steps:
            after = planner[series][key]
            rows.append(_row(f"{what}, change {label}", f"{change_frac(base['value'], after['value']) * 100:.0f} %",
                             derive_provenance((base["provenance"], after["provenance"])),
                             "computed (SPEC §9), against today; same fabric processed"))
    rows.append(_v("Coal saving a year, Stages 1 and 2 together", planner["saving_rs_per_year"]["s12"],
                   "computed (SPEC §9); coal only, equipment cost not modelled"))
    fuel = planner["fuel_gj_per_day"]
    rows.append(_row("Coal fuel not burnt a year, Stages 1 and 2 together",
                     _num(per_year(fuel["base"]["value"] - fuel["s12"]["value"], days.value), "GJ"),
                     derive_provenance((fuel["base"]["provenance"], fuel["s12"]["provenance"], days.provenance)),
                     f"computed: fuel input a day today minus after Stage 2, × {days.value:.0f} operating days (assumption)"))
    for metric, against in (("vs_no_hp", "no heat pump"), ("vs_run_on_demand", "a heat pump run on demand")):
        median = _metric(report, f"{metric}.cost_saved_rs.daily_median")["median"]
        rows.append(_row(f"Dispatch saving a year against {against}: median day × operating days",
                         _rs(per_year(median, days.value), " a year"), derive_provenance(("simulated", days.provenance)),
                         f"evaluation median day × {days.value:.0f} operating days (assumption); not a measured year, and "
                         "not the planner's top-down figure"))
    for key, label in (("sensing_kit_installed_low_rs", "Sensing kit installed, low estimate"),
                       ("sensing_kit_installed_high_rs", "Sensing kit installed, high estimate")):
        cost = costs[key]
        rows.append(_row(label, _rs(cost.value), cost.provenance, f"config/costs.yaml: {cost.source}"))
    return _table(rows)


def numbers_markdown(payloads: Mapping[str, Mapping[str, Any]], reports: Mapping[str, Any], tariff: Tariff,
                     plant: Plant, decision: Mapping[str, Any] | None = None,
                     costs: Mapping[str, Valued] | None = None) -> str:
    """The whole file as text. `payloads` is scenarios.build_payloads(), `reports` the evaluation reports by case key
    (see CASES), `decision` the engine's answer for the plant's own inputs in the solar window.
    ValueError when a report is missing: a number is never left blank."""
    missing = [key for key in CASES if not reports.get(key)]
    if missing or decision is None:
        raise ValueError(f"evaluation reports missing for cases {missing}; run eval/run.py for each first")
    if not costs:
        raise ValueError("the equipment costs are missing (config/costs.yaml)")
    ref, grid = payloads["reference_day.json"], payloads["planner_grid.json"]
    lines = [
        "# NUMBERS.md: every figure the deck and the write-up may quote",
        "",
        "**Generated by `python -m ushma.scenarios numbers`. Do not edit by hand;** a test fails when this file and the engine",
        "disagree. Quote nothing that is not here. All plant figures are **simulated or estimated** for an assumed reference",
        "plant; there is no plant data. Moving load in time saves rupees, not kWh.",
        "",
        "Before quoting a rupee figure, quote its conditions:",
        "- The billed-demand rule is an assumption (Circular 347, not read) and its eleven-month ratchet is not modelled.",
        f"- The plant is assumed to hold a {plant.contract_kva:.0f} kVA HT contract with or without a heat pump. Its own "
        "peak is LT scale.",
        "- Duties, taxes, capital and maintenance are not in any saving. These are not net bill savings.",
        "- \"No heat pump\" is the plant after the boiler fixes and effluent recovery, not the plant as it runs now.",
        "- Problem-statement facts from outside sources are in PROJECT.md section 2, not here.",
        "",
        "Sources, as abbreviated below:",
        *LEGEND,
        "",
        "## 1. Tariff and contract inputs", "", *_tariff_rows(tariff, plant, ref),
        "## 2. Heat has a clock: cost per useful GJ", "", *_price_rows(ref),
        "## 3. Free demand headroom", "", *_headroom_rows(ref),
        "## 4. Planner: should the plant buy a heat pump?", "", *_planner_rows(ref, grid, decision),
        "## 5. Plant, fuel, energy per kg and CO₂", "", *_plant_rows(ref),
        "## 6. Reference day (simulated)", "", *_day_rows(ref, payloads["delay_3h.json"]),
        f"## 7. Evaluation (simulated, {plant.contract_kva:.0f} kVA contract)", "", *_evaluation(reports),
        "## 8. Sensitivity to the contract demand and the floor (simulated, same seed)", "", *_sensitivity(reports),
        f"At {reports['150']['metadata']['parameters']['contract_demand_kva']:.0f} kVA the plant would be under the "
        "LT limit; that case is a what-if priced at HT rates.", "",
        "## 9. Equipment health (simulated)", "", *_health_rows(payloads["health.json"]),
        "## 10. For the write-up: changes, yearly figures and kit cost", "",
        *_write_up_rows(ref, reports["250"], plant, costs),
        "The equipment cost of Stages 1 and 2 and of the heat pump is not modelled, so there is no payback for the sensing "
        "kit or for Stages 1 and 2. For the heat pump quote only the most to pay (section 4).", "",
    ]
    return "\n".join(lines).rstrip() + "\n"
