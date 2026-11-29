"""Engine results → JSON-ready dicts in which every number is tagged (invariant 5, D31).

One builder for both outputs: `python -m ushma.scenarios build` writes these dicts to
data/scenarios/*.json, and the API returns the same dicts live. So the offline demo and the
live API cannot drift apart.

Pure: no file, network or clock access. Callers load config and pass the objects in.

Tags are never set by hand. A raw config value keeps its own tag and citation; every number
the engine derives gets `types.derive_provenance` over the tags of the inputs it depends on,
and its `source` lists those inputs' config keys.
"""
from __future__ import annotations

import dataclasses
import math
from typing import Any, Iterable, Mapping, Sequence

from ushma import boiler, config as config_keys, dispatch, heatpump, pinch, planner, recipes as recipes_mod
from ushma import simulate, storage, tariff as tariff_mod
from ushma.types import (BatchPlan, CompiledDay, DispatchInput, DispatchPlan, Plant, PlanDiff, Recipe, Stage3Decision,
                         StagedPlan, Stream, Tariff, Valued, ValuedSeries, derive_provenance)
from ushma.units import CP_WATER_MJ_PER_T_K, KWH_PER_GJ, MINUTES_PER_DAY

SCHEMA_VERSION = 1

STRUCTURAL_KEYS = frozenset({
    "schema_version", "slot", "seq", "slot_minutes", "rank", "changed_slots",
})
"""Keys whose numbers are positions or counts, not quantities, and may stay bare.
Keys ending in `_min` (minutes after midnight, durations in a timeline) are structural too."""


def is_structural(key: str) -> bool:
    return key in STRUCTURAL_KEYS or key.endswith("_min")


# ---------------------------------------------------------------- numbers
def num(x: float) -> float:
    """A float as stored in JSON: 9 significant digits, no negative zero, never NaN or infinite."""
    x = float(x)
    if not math.isfinite(x):
        raise ValueError(f"cannot publish a non-finite number: {x}")
    r = float(f"{x:.9g}")
    return 0.0 if r == 0 else r


def _valued_dict(v: Valued) -> dict[str, Any]:
    return {"value": num(v.value), "unit": v.unit, "provenance": v.provenance, "source": v.source}


# ---------------------------------------------------------------- dependency groups (plant field names + named inputs)
COAL = ("coal_rs_per_kg", "coal_gcv_kcal_per_kg")
ETA_TODAY = ("boiler_eff_base", "distribution_eff_base")
ETA_FIXED = ("boiler_eff_after_fixes", "distribution_eff_after_fixes")
PRICE = ("tariff", "wheeling", "pf")
HP_ELEC = ("hp_cop", "tank_loss_per_day")
EMISSIONS = ("fuel_ef_t_per_gj", "grid_ef_t_per_mwh")
TOP_DOWN = ("fabric_t_per_day", "fuel_mj_per_kg_fabric") + ETA_TODAY
RECOVERY = TOP_DOWN + ("low_temp_share", "recovery_share_of_low_temp")
STAGES = RECOVERY + ETA_FIXED + ("hp_share_of_remaining_low",)
RUPEES_YEAR = COAL + ("operating_days_per_year",)
BATCH = ("batch_plan",)
DAY_CORE = ("batch_plan", "recipes", "machines", "ambient_temp_c", "cp_steel_kj_per_kg_k",
            "cp_fabric_kj_per_kg_k", "step_changeover_min", "max_preheat_temp_c", "hp_max_delivery_temp_c")
PLANT_LOAD = ("plant_kwh_per_kg_fabric", "fabric_t_per_day", "base_load_shape", "pf")
FLOOR = ("billing_rule", "contract_kva")                # the billing floor (D47)
DEMAND = ("demand_rate",) + FLOOR                        # what a billed kVA costs and when it is billed
DISPATCH_CORE = (RECOVERY + PRICE + COAL + ETA_FIXED + PLANT_LOAD + DEMAND
                 + ("hp_cop", "hp_kw_th_max", "tank_m3", "tank_delta_t_k", "tank_loss_per_day",
                    "non_recipe_heat_gj_per_day"))


class Tagger:
    """Knows the tag and config key of every input, and turns numbers into tagged dicts.

    overrides: plant field → (Valued, key) for values that replace config in this run
    (a scenario's what-if, a request's slider value). They are tagged as given.
    """

    def __init__(self, plant: Plant, tariff: Tariff, *, recipes_provenance: str, batch_plan: BatchPlan | None = None,
                 overrides: Mapping[str, tuple[Valued, str]] | None = None,
                 run_window_source: tuple[str, str] | None = None):
        self.plant = plant
        self._raw: dict[str, Valued] = dict(plant.inputs)
        self._tags: dict[str, str] = {f: v.provenance for f, v in plant.inputs.items()}
        self._keys: dict[str, str] = {f: config_keys.config_key(f) for f in plant.inputs}
        if "fuel_ef_t_per_gj" in self._keys:      # the factor actually used, for this plant's fuel
            self._keys["fuel_ef_t_per_gj"] = f"plant.emission_factors.{plant.fuel_type}_t_per_gj"
        self._tags["tariff"], self._keys["tariff"] = tariff.provenance, f"tariffs/{tariff.id}"
        wheeling = tariff.inputs.get("wheeling_rs_per_kvah")         # its own tag and key (D47); none for a flat tariff
        self._tags["wheeling"] = wheeling.provenance if wheeling else tariff.provenance
        self._keys["wheeling"] = f"tariffs/{tariff.id}" + (".wheeling_rs_per_kvah" if wheeling else "")
        self._tags["demand_rate"], self._keys["demand_rate"] = tariff.provenance, f"tariffs/{tariff.id}"
        rule = tariff.inputs.get("billing_floor_frac")              # the billed-demand rule is an assumption (D47)
        self._tags["billing_rule"] = rule.provenance if rule else tariff.provenance
        self._keys["billing_rule"] = f"tariffs/{tariff.id}" + (".billing_demand" if rule else "")
        self._tags["recipes"], self._keys["recipes"] = recipes_provenance, "recipes"
        self._tags["machines"], self._keys["machines"] = plant.machines_provenance, "plant.machines"
        self._tags["base_load_shape"] = plant.base_load_shape_provenance
        self._keys["base_load_shape"] = "plant.electricity.base_load_shape"
        if batch_plan is not None:
            self._tags["batch_plan"], self._keys["batch_plan"] = batch_plan.provenance, batch_plan.id
        self._tags["run_window"], self._keys["run_window"] = run_window_source or (
            plant.hp_run_window_provenance, "plant.stage3_heat_pump.run_window")
        for field, (value, key) in (overrides or {}).items():
            if field not in self._tags:
                raise KeyError(f"cannot override unknown input {field!r}")
            self._raw[field], self._tags[field], self._keys[field] = value, value.provenance, key
        self.recipes_provenance = recipes_provenance
        self.ua_keys = tuple(sorted(k for k in plant.inputs if k.startswith("ua_kw_per_k.")))

    # day-based groups need the machine types actually in the plant
    @property
    def day(self) -> tuple[str, ...]:
        return DAY_CORE + self.ua_keys

    @property
    def dispatch_deps(self) -> tuple[str, ...]:
        return self.day + DISPATCH_CORE

    def _resolve(self, deps: Iterable[str]) -> tuple[str, str]:
        deps = tuple(dict.fromkeys(deps))
        missing = [d for d in deps if d not in self._tags]
        if missing:
            raise KeyError(f"unknown inputs {missing}; tag them in config or pass them as overrides")
        return derive_provenance(self._tags[d] for d in deps), ", ".join(sorted({self._keys[d] for d in deps}))

    def assumption_keys(self, deps: Iterable[str]) -> list[str]:
        """Config keys of the inputs among `deps` that are assumptions, sorted (the planner's honesty line)."""
        deps = tuple(dict.fromkeys(deps))
        missing = [d for d in deps if d not in self._tags]
        if missing:
            raise KeyError(f"unknown inputs {missing}; tag them in config or pass them as overrides")
        return sorted({self._keys[d] for d in deps if self._tags[d] == "assumption"})

    def raw(self, field: str) -> dict[str, Any]:
        """A config value passed through unchanged: its own tag, its own citation."""
        return _valued_dict(self._raw[field])

    def key_of(self, field: str) -> str:
        return self._keys[field]

    def recipe(self, value: float, unit: str, path: str) -> dict[str, Any]:
        """A number read straight from config/recipes.yaml."""
        return _valued_dict(Valued(value, unit, self.recipes_provenance, f"recipes.{path}"))

    def derived(self, value: float, unit: str, deps: Iterable[str]) -> dict[str, Any]:
        provenance, source = self._resolve(deps)
        return {"value": num(value), "unit": unit, "provenance": provenance, "source": source}

    def series(self, values: Iterable[float], unit: str, deps: Iterable[str]) -> dict[str, Any]:
        provenance, source = self._resolve(deps)
        v = ValuedSeries(tuple(num(x) for x in values), unit, provenance, source)
        return {"values": list(v.values), "unit": v.unit, "provenance": v.provenance, "source": v.source}


# ---------------------------------------------------------------- sections
def plant_section(t: Tagger) -> dict[str, Any]:
    """The assumption register: every tagged plant input with its config key."""
    p = t.plant
    return {"id": p.id, "name": p.name, "cluster": p.cluster,
            "inputs": [{"field": f, "key": t.key_of(f), "value": t.raw(f)} for f in sorted(p.inputs)]}


def _window_names(tariff: Tariff) -> list[str]:
    return list(dict.fromkeys(w.name for w in tariff.windows))


def tariff_demand_section(tariff: Tariff) -> dict[str, Any] | None:
    """The demand charge and how billed demand is set, as read from config: raw values with their own tags (D47)."""
    if tariff.demand_rs_per_kva_month is None:
        return None
    source = f"tariffs/{tariff.id}"
    return {
        "rs_per_kva_month": _valued_dict(Valued(tariff.demand_rs_per_kva_month, "₹/kVA/month", tariff.provenance, source)),
        "billing_floor_frac": _valued_dict(tariff.inputs["billing_floor_frac"]),
        "billing_days_per_month": _valued_dict(tariff.inputs["billing_days_per_month"]),
        "md_start_min": tariff.md_start_min, "md_end_min": tariff.md_end_min,
    }


def tariff_section(t: Tagger, tariff: Tariff, season: str) -> dict[str, Any]:
    pf = t.plant.pf
    wheeling = tariff.inputs.get("wheeling_rs_per_kvah")
    return {
        "id": tariff.id, "billing_basis": tariff.billing_basis, "verified": tariff.verified, "season": season,
        "wheeling_rs_per_kvah": _valued_dict(wheeling) if wheeling else None,
        "demand": tariff_demand_section(tariff),
        "windows": [{"name": w.name, "start_min": w.start_min, "end_min": w.end_min,
                     "price_rs_per_kwh": t.derived(tariff_mod.price_rs_per_kwh(tariff, w.name, pf, season),
                                                   "₹/kWh", PRICE)}
                    for w in tariff.windows],
    }


def batches_section(t: Tagger, day: CompiledDay, recipe_book: Mapping[str, Recipe]) -> list[dict[str, Any]]:
    out = []
    for bh in day.batches:
        recipe = recipe_book[bh.recipe_id]
        spec = {s.seq: s for s in recipe.steps}
        steps = []
        for st in bh.steps:
            path = f"{recipe.id}.{st.name}"
            steps.append({
                "seq": st.seq, "name": st.name, "band": st.band,
                "heat_start_min": num(st.heat_start_min),
                "heat_min": t.derived(st.heat_min, "min", t.day),
                "hold_min": t.derived(st.hold_min, "min", t.day),
                "drain_min": t.derived(st.drain_min, "min", t.day),
                "fill_temp_c": t.recipe(spec[st.seq].fill_temp_c, "°C", f"{path}.fill_temp_c"),
                "target_temp_c": t.recipe(spec[st.seq].target_temp_c, "°C", f"{path}.target_temp_c"),
                "heating_kwh_th": t.derived(st.heating_kwh_th, "kWh_th", t.day),
                "hold_loss_kwh_th": t.derived(st.hold_loss_kwh_th, "kWh_th", t.day),
                "eligible_kwh_th": t.derived(st.eligible_kwh_th, "kWh_th", t.day),
                "boiler_only_kwh_th": t.derived(st.boiler_only_kwh_th, "kWh_th", t.day),
                "ramp_clamped": st.ramp_clamped,
            })
        out.append({
            "id": bh.batch_id, "machine_id": bh.machine_id, "recipe_id": bh.recipe_id, "fibre": recipe.fibre,
            "kg_fabric": t.derived(bh.kg_fabric, "kg", BATCH),
            "start_min": num(bh.start_min), "end_min": num(bh.end_min), "wraps_midnight": bh.wraps_midnight,
            "heat_kwh_th": t.derived(bh.total_kwh_th, "kWh_th", t.day),
            "eligible_kwh_th": t.derived(bh.eligible_kwh_th, "kWh_th", t.day),
            "boiler_only_kwh_th": t.derived(bh.boiler_only_kwh_th, "kWh_th", t.day),
            "steps": steps,
        })
    return out


def effluent_section(t: Tagger, day: CompiledDay, recipe_book: Mapping[str, Recipe]) -> list[dict[str, Any]]:
    recipe_of = {b.batch_id: b.recipe_id for b in day.batches}
    return [{"slot": e.slot, "batch_id": e.batch_id, "step_name": e.step_name,
             "temp_c": t.recipe(e.temp_c, "°C", f"{recipe_of[e.batch_id]}.{e.step_name}.drain_temp_c"),
             "volume_m3": t.derived(e.volume_m3, "m³", t.day)}
            for e in day.effluent]


def day_streams(day: CompiledDay, recipe_book: Mapping[str, Recipe],
                effluent_target_temp_c: float) -> tuple[list[Stream], list[Stream]]:
    """The compiled day's pinch streams (SPEC §6): per drained bath, CP = liquor tonnes x 4.186 MJ/K (water only);
    hot = drain temperature -> effluent target, cold = fill -> bath temperature. Streams with no temperature change
    (a cold rinse, a drain already below the target) are left out: they carry no heat."""
    recipe_of = {b.batch_id: b.recipe_id for b in day.batches}
    hot: list[Stream] = []
    cold: list[Stream] = []
    for e in day.effluent:
        step = next(s for s in recipe_book[recipe_of[e.batch_id]].steps if s.name == e.step_name)
        cp = e.volume_m3 * CP_WATER_MJ_PER_T_K
        if step.drain_temp_c > effluent_target_temp_c:
            hot.append(Stream(step.drain_temp_c, effluent_target_temp_c, cp))
        if step.target_temp_c > step.fill_temp_c:
            cold.append(Stream(step.fill_temp_c, step.target_temp_c, cp))
    return hot, cold


def pinch_section(t: Tagger, day: CompiledDay, recipe_book: Mapping[str, Recipe], plant: Plant,
                  settings: Mapping[str, Valued], claimed_gj_per_day: float) -> dict[str, Any]:
    """Everything the Recipe & Pinch screen draws from the pinch engine (UI_SPEC §4.4), tagged. The screen computes
    nothing: curves are already placed, the claim's share and the range check are done here."""
    target = settings["effluent_target_temp_c"]
    t._tags["effluent_target"], t._keys["effluent_target"] = target.provenance, "pinch.effluent_target_temp_c"
    dt_min = t._raw["pinch_dt_min_k"].value
    deps = t.day + ("effluent_target", "pinch_dt_min_k")
    hot, cold = day_streams(day, recipe_book, target.value)
    table = pinch.problem_table(hot, cold, dt_min) if hot or cold else None
    placed = pinch.placed_composites(hot, cold, dt_min) if table else None
    gj = lambda v: t.derived(v, "GJ/day", deps)
    temp = lambda v: t.derived(v, "°C", deps)
    curve = lambda points: [{"enthalpy_gj": gj(h), "temp_c": temp(c)} for h, c in points]
    recoverable = table.max_recovery_gj if table else 0.0

    placement = None
    if table:
        sink_c = t._raw["max_preheat_temp_c"].value
        # D24: the heat pump draws from effluent that has already left recovery at the target and is cooled further.
        check = pinch.heat_pump_placement(table, source_inlet_c=target.value, sink_temp_c=sink_c,
                                          effluent_target_c=target.value, dt_min_k=dt_min)
        placement = {"source_outside_pinch_streams": check.source_outside_pinch_streams,
                     "sink_above_pinch": check.sink_above_pinch,
                     "source_inlet_c": _valued_dict(target), "sink_temp_c": t.raw("max_preheat_temp_c")}

    kg = day.kg_fabric
    eta = t._raw["boiler_eff_base"].value * t._raw["distribution_eff_base"].value
    fuel_mj_per_kg = day.total_kwh_th / KWH_PER_GJ * 1000 / kg / eta if kg else 0.0
    low, high = settings["fuel_intensity_low_mj_per_kg"], settings["fuel_intensity_high_mj_per_kg"]
    closest = None
    if placed and placed.closest_gj is not None:
        closest = {"enthalpy_gj": gj(placed.closest_gj), "hot_c": temp(placed.closest_hot_c),
                   "cold_c": temp(placed.closest_cold_c)}
    return {
        "dt_min_k": t.raw("pinch_dt_min_k"),
        "effluent_target_temp_c": _valued_dict(target),
        "hot_curve": curve(placed.hot) if placed else [],
        "cold_curve": curve(placed.cold) if placed else [],
        "cold_offset_gj": gj(placed.cold_offset_gj if placed else 0.0),
        "overlap_start_gj": gj(placed.overlap_start_gj) if placed and placed.overlap_start_gj is not None else None,
        "overlap_end_gj": gj(placed.overlap_end_gj) if placed and placed.overlap_end_gj is not None else None,
        "closest": closest,
        "pinch_shifted_low_c": temp(table.pinch_shifted_c) if table else None,
        "pinch_shifted_high_c": temp(table.pinch_shifted_top_c) if table else None,
        "recoverable_gj_per_day": gj(recoverable),
        "hot_utility_gj_per_day": gj(table.q_hot_min_gj if table else 0.0),
        "claimed_gj_per_day": t.derived(claimed_gj_per_day, "GJ/day", RECOVERY),
        "claimed_share_of_recoverable":
            t.derived(claimed_gj_per_day / recoverable, "fraction", deps + RECOVERY) if recoverable > 0 else None,
        "placement": placement,
        "intensity": {"fuel_mj_per_kg_fabric": t.derived(fuel_mj_per_kg, "MJ/kg", t.day + ETA_TODAY),
                      "low_mj_per_kg": _valued_dict(low), "high_mj_per_kg": _valued_dict(high),
                      "within_published_range": low.value <= fuel_mj_per_kg <= high.value},
    }


def demand_section(t: Tagger, day: CompiledDay) -> dict[str, Any]:
    n = len(day.slots)
    per_h = n / 24                              # kWh per slot → kW
    total = day.total_kwh_th
    kw = lambda name: t.series((getattr(s, name) * per_h for s in day.slots), "kW_th", t.day)
    gj = lambda kwh: t.derived(kwh / KWH_PER_GJ, "GJ/day", t.day)
    kg = day.kg_fabric
    return {
        "slot_minutes": MINUTES_PER_DAY // n,
        "eligible_kw_th": kw("eligible_kwh_th"), "boiler_only_kw_th": kw("boiler_only_kwh_th"),
        "low_kw_th": kw("low_kwh_th"), "mid_kw_th": kw("mid_kwh_th"), "high_kw_th": kw("high_kwh_th"),
        "totals": {
            "bath_heat_gj_per_day": gj(total),
            "eligible_gj_per_day": gj(day.eligible_kwh_th),
            "boiler_only_gj_per_day": gj(day.boiler_only_kwh_th),
            "eligible_share": t.derived(day.eligible_kwh_th / total if total else 0.0, "fraction", t.day),
            "bath_heat_mj_per_kg_fabric": t.derived(total / KWH_PER_GJ * 1000 / kg if kg else 0.0, "MJ/kg", t.day),
            "kg_fabric": t.derived(kg, "kg/day", BATCH),
        },
        "warnings": list(day.warnings),
    }


_SLOT_FIELDS: tuple[tuple[str, str, str], ...] = (
    # (DispatchSlot field, unit, dependency group name)
    ("price_rs_per_kwh", "₹/kWh", "price"),
    ("demand_eligible_kw_th", "kW_th", "day"),
    ("demand_boiler_only_kw_th", "kW_th", "day"),
    ("demand_non_recipe_kw_th", "kW_th", "non_recipe"),
    ("recovered_kw_th", "kW_th", "recovered"),
    ("hp_kw_e", "kW_e", "plan"),
    ("hp_kw_th", "kW_th", "plan"),
    ("hp_to_process_kw_th", "kW_th", "plan"),
    ("hp_to_tank_kw_th", "kW_th", "plan"),
    ("tank_to_process_kw_th", "kW_th", "plan"),
    ("tank_soc_kwh_th", "kWh_th", "plan"),
    ("boiler_eligible_kw_th", "kW_th", "plan"),
    ("boiler_only_kw_th", "kW_th", "day"),
    ("boiler_kw_th", "kW_th", "plan"),
    ("boiler_output_kw_th", "kW_th", "plan"),
    ("plant_kva", "kVA", "plan"),
    ("demand_total_kw_th", "kW_th", "plan"),
)

_TOTAL_FIELDS: tuple[tuple[str, str, str, float], ...] = (
    # (payload key, DispatchTotals field, unit, scale)
    ("cost_rs_per_day", "cost_rs", "₹/day", 1.0),
    ("fuel_cost_rs_per_day", "fuel_cost_rs", "₹/day", 1.0),
    ("electricity_cost_rs_per_day", "electricity_cost_rs", "₹/day", 1.0),
    ("demand_charge_rs_per_day", "demand_charge_rs", "₹/day", 1.0),
    ("md_kva", "md_kva", "kVA", 1.0),
    ("billed_kva", "billed_kva", "kVA", 1.0),
    ("fuel_gj_per_day", "fuel_gj", "GJ/day", 1.0),
    ("hp_elec_kwh_per_day", "hp_elec_kwh", "kWh/day", 1.0),
    ("hp_heat_gj_per_day", "hp_heat_kwh_th", "GJ/day", 1 / KWH_PER_GJ),
    ("boiler_heat_gj_per_day", "boiler_heat_kwh_th", "GJ/day", 1 / KWH_PER_GJ),
    ("recovered_gj_per_day", "recovered_kwh_th", "GJ/day", 1 / KWH_PER_GJ),
    ("tank_loss_kwh_th_per_day", "tank_loss_kwh_th", "kWh_th/day", 1.0),
    ("co2_t_per_day", "co2_t", "t CO₂/day", 1.0),
    ("peak_kva", "peak_kva", "kVA", 1.0),
    ("peak_boiler_output_kw_th", "peak_boiler_output_kw_th", "kW_th", 1.0),
)


def _groups(t: Tagger) -> dict[str, tuple[str, ...]]:
    return {"price": PRICE, "day": t.day, "non_recipe": ("non_recipe_heat_gj_per_day",),
            "recovered": t.day + RECOVERY, "plan": t.dispatch_deps}


def plan_section(t: Tagger, p: DispatchPlan, kg_planned: float | None = None,
                 kg_compiled: float | None = None, inp: DispatchInput | None = None) -> dict[str, Any]:
    groups = _groups(t)
    checks = checks_section(t, p, kg_planned, kg_compiled)
    parts = sentence_parts(t, p, inp, checks) if inp is not None else {"message": None, "checks": {}}
    out: dict[str, Any] = {"strategy": p.strategy, "status": p.status, "message": p.message,
                           "warnings": list(p.warnings), "binding": list(p.binding), "totals": None, "slots": None,
                           "checks": checks, "message_parts": parts["message"], "check_parts": parts["checks"]}
    if p.totals is not None:
        out["totals"] = {key: t.derived(getattr(p.totals, field) * scale, unit,
                                        t.dispatch_deps + (EMISSIONS if key.startswith("co2") else ()))
                         for key, field, unit, scale in _TOTAL_FIELDS}
        out["slots"] = {field: t.series((getattr(s, field) for s in p.slots), unit, groups[group])
                        for field, unit, group in _SLOT_FIELDS}
    return out


# ---------------------------------------------------------------- sentences with numbers in them (invariant 5)
# The engine's sentences (dispatch.py owns the wording) carry numbers: a kVA limit, a count of slots. The UI may not show a
# number without its tag, and may not parse one out of a string. So each such sentence also comes as a list of parts, built
# here from the plan's own fields: text, a clock time, or a Valued. `message` and the parts always say the same thing:
# a sentence is given parts only if `parts_text(parts)` spells it exactly, and one we cannot rebuild gets none (the UI then
# shows the plain string); test_payloads fails if that happens to any committed scenario.
Part = dict[str, Any]


def _text(s: str) -> Part:
    return {"text": s, "clock": None, "quantity": None}


def _clock_part(s: str) -> Part:
    return {"text": None, "clock": s, "quantity": None}


def _quantity(v: dict[str, Any]) -> Part:
    return {"text": None, "clock": None, "quantity": v}


def parts_text(parts: Sequence[Part]) -> str:
    """The sentence a list of parts spells, written the way dispatch.py writes it. A quantity prints as its number then its
    unit ('10 kVA', '96 slots'); a fraction as a percent ('30%'); a duration in minutes as in '15-minute average'."""
    out = []
    for part in parts:
        q = part["quantity"]
        if q is None:
            out.append(part["text"] if part["text"] is not None else part["clock"])
        elif q["unit"] == "fraction":
            out.append(f"{q['value'] * 100:.0f}%")
        elif q["unit"] == "min":
            out.append(f"{q['value']:.0f}-minute")
        else:
            out.append(f"{q['value']:.0f} {q['unit']}")
    return "".join(out)


def _runs(slots: Sequence[int]) -> list[tuple[int, int]]:
    """[4, 5, 6, 20] -> [(4, 7), (20, 21)]: first slot and one past the last, for each run of neighbours."""
    runs: list[tuple[int, int]] = []
    for s in sorted(slots):
        if runs and s == runs[-1][1]:
            runs[-1] = (runs[-1][0], s + 1)
        else:
            runs.append((s, s + 1))
    return runs


def _span_parts(slots: Sequence[int], slot_h: float) -> list[Part]:
    """'(01:00-01:45, 05:00-05:15)' as parts: every clock time is its own part, so the UI can print it on its own."""
    out = [_text("(")]
    for i, (a, b) in enumerate(_runs(slots)):
        out += [_text(", ")] if i else []
        out += [_clock_part(dispatch._clock(a, slot_h)), _text("\u2013"), _clock_part(dispatch._clock(b, slot_h))]
    return out + [_text(")")]


def sentence_parts(t: Tagger, p: DispatchPlan, inp: DispatchInput, checks: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Parts for the plan's message and for each check's message that holds a number.

    Returns {"message": parts | None, "checks": {check id: parts}}. Each candidate sentence is rebuilt from the plan's
    own slots and the day's DispatchInput with the same rules dispatch.py uses; it is attached only where it spells the
    engine's sentence exactly. Every quantity is a derived number (D31): its source names the config keys it comes from, so
    a limit read from config (the contract's kVA) is tagged `estimated`, not with the raw input's own tag.
    """
    h, tol = inp.slot_h, dispatch._TOL
    deps = t.dispatch_deps

    def count(n: int, d: Iterable[str] = deps) -> Part:
        return _quantity(t.derived(n, "slots", d))

    def contract() -> Part:
        return _quantity(t.derived(inp.contract_kva, "kVA", ("contract_kva",)))

    over = dispatch._over_contract(inp)
    over_deps = PLANT_LOAD + ("contract_kva",)

    candidates: list[list[Part]] = []
    if over:
        candidates.append([_text("Contract demand: the plant's own load is above the "), contract(), _text(" contract in "),
                           count(len(over), over_deps), _text(" "), *_span_parts(over, h),
                           _text(", before any heat pump runs. Raise the contract demand or move electrical load out of those hours.")])
        candidates.append([_text("The plant's own load is above the "), contract(), _text(" contract in "),
                           count(len(over), over_deps), _text(".")])
    candidates.append([_text("The solver gave no optimum within "),
                       _quantity(t.derived(dispatch.TIME_LIMIT_S, "s", deps)),
                       _text("; showing the run-on-demand plan instead.")])
    if p.slots:
        above = [s.slot for s in p.slots if s.boiler_output_kw_th > inp.boiler_rated_kw_th + tol]
        if above and p.totals is not None:
            candidates.append([_text("Demand above boiler rating in "), count(len(above)), _text(" "), *_span_parts(above, h),
                               _text(": "), _quantity(t.derived(h * 60, "min", BATCH)),
                               _text(" average boiler output up to "),
                               _quantity(t.derived(p.totals.peak_boiler_output_kw_th, "kW_th", deps)),
                               _text(" against "), _quantity(t.derived(inp.boiler_rated_kw_th, "kW_th", ("boiler_rated_kw_th",))),
                               _text(" rated. A real plant rides this out by ramping more slowly.")])
        floor = inp.boiler_min_turndown_frac * inp.boiler_rated_kw_th
        low = [s.slot for s in p.slots if tol < s.boiler_output_kw_th < floor - tol]
        if low:
            candidates.append([_text("Boiler below "), _quantity(t.derived(inp.boiler_min_turndown_frac, "fraction", ("boiler_min_turndown_frac",))), _text(" load in "),
                               count(len(low)), _text(". Part-load efficiency is not modelled yet, so fuel use there is understated.")])
        size_kwh = inp.hp_kw_th_max * h
        limit = dispatch._hp_limit_kwh_th(inp)
        q = [s.hp_kw_th * h for s in p.slots]
        at_size = [i for i in range(len(q)) if size_kwh > tol and dispatch._at_limit(q[i], size_kwh)]
        at_kva = [i for i in range(len(q)) if limit[i] < size_kwh - tol and limit[i] > tol
                  and dispatch._at_limit(q[i], limit[i])]
        full = [s.slot for s in p.slots
                if inp.tank_capacity_kwh_th > tol and dispatch._at_limit(s.tank_soc_kwh_th, inp.tank_capacity_kwh_th)]
        candidates += [
            [_text("Heat pump at full capacity ("), _quantity(t.derived(inp.hp_kw_th_max, "kW_th", ("hp_kw_th_max",))), _text(") in "), count(len(at_size))],
            [_text("Contract demand ("), contract(), _text(") limits the heat pump in "), count(len(at_kva))],
            [_text("Tank full in "), count(len(full))],
        ]
        if p.totals is not None:
            held = dispatch._held_by_billed_demand(inp, q, p.totals.billed_kva,
                                                   [s.boiler_eligible_kw_th * h for s in p.slots])
            candidates.append([_text("Billed demand ("), _quantity(t.derived(p.totals.billed_kva, "kVA", deps)),
                               _text(") limits the heat pump in "), count(len(held))])
    by_text = {parts_text(c): c for c in candidates}

    def attach(sentence: str) -> list[Part] | None:
        return by_text.get(sentence) if any(ch.isdigit() for ch in sentence) else None

    by_check = {c["id"]: attach(c["message"]) for c in checks}
    return {"message": attach(p.message), "checks": {k: v for k, v in by_check.items() if v is not None}}


def checks_section(t: Tagger, p: DispatchPlan, kg_planned: float | None, kg_compiled: float | None) -> list[dict[str, Any]]:
    """The constraint list the Dispatcher shows, decided here so the UI only renders it.

    status: ok | warning | fail. A margin is a tagged number when there is one to show.
    """
    if p.status == "infeasible":
        return [{"id": "feasible", "status": "fail", "message": p.message, "margin": None}]
    out: list[dict[str, Any]] = []
    gap = max(abs(s.hp_to_process_kw_th + s.tank_to_process_kw_th + s.boiler_kw_th - s.demand_total_kw_th)
              for s in p.slots)
    out.append({"id": "demand_met", "status": "ok" if gap < 1e-3 else "fail",
                "message": ("Every slot gets its heat on time; no batch is moved and no bath is cooler"
                            if gap < 1e-3 else "A slot's heat demand is not met"), "margin": None})
    if kg_planned is not None and kg_compiled is not None:
        same = abs(kg_planned - kg_compiled) < 1e-6
        out.append({"id": "throughput", "status": "ok" if same else "fail",
                    "message": "Fabric processed equals the plan" if same else "Fabric processed differs from the plan",
                    "margin": t.derived(kg_compiled, "kg/day", BATCH)})
    limit_ok = t.plant.hp_max_delivery_temp_c <= 90
    out.append({"id": "hp_temperature", "status": "ok" if limit_ok else "fail",
                "message": "Heat pump serves water only up to its limit; hotter heat and all steam stay on the boiler",
                "margin": t.raw("hp_max_delivery_temp_c")})
    contract = t.plant.contract_kva
    within = all(s.plant_kva <= contract * (1 + 1e-9) for s in p.slots)
    out.append({"id": "within_contract", "status": "ok" if within else "fail",
                "message": ("No slot draws more than the contract demand" if within
                            else "A slot draws more than the contract demand"),
                "margin": t.derived(p.totals.peak_kva, "kVA", t.dispatch_deps)})
    headroom = (contract - p.totals.peak_kva) / contract * 100 if contract > 0 else 0.0
    out.append({"id": "contract_headroom", "status": "ok" if headroom > 1 else "warning",
                "message": "Contract demand headroom at the plan's peak" if headroom > 1
                           else "Plan peak is at the contract demand",
                "margin": t.derived(headroom, "%", t.dispatch_deps)})
    if p.status == "fallback":
        out.append({"id": "fallback", "status": "warning", "message": p.message, "margin": None})
    out += [{"id": f"binding_{i}", "status": "warning", "message": b, "margin": None}
            for i, b in enumerate(p.binding, start=1)]
    out += [{"id": f"warning_{i}", "status": "warning", "message": w, "margin": None}
            for i, w in enumerate(p.warnings, start=1)]
    return out


def comparison(t: Tagger, plan: DispatchPlan, baseline: DispatchPlan) -> dict[str, Any] | None:
    """Plan against one baseline. Three separate figures, never one 'energy saved' (invariant 2)."""
    if plan.totals is None or baseline.totals is None:
        return None
    a, b = plan.totals, baseline.totals
    return {
        "saving_rs_per_day": t.derived(b.cost_rs - a.cost_rs, "₹/day", t.dispatch_deps),
        "fuel_saved_gj_per_day": t.derived(b.fuel_gj - a.fuel_gj, "GJ/day", t.dispatch_deps),
        "electricity_added_kwh_per_day": t.derived(a.hp_elec_kwh - b.hp_elec_kwh, "kWh/day", t.dispatch_deps),
        # part of saving_rs_per_day: negative when the plan's demand charge is the higher one
        "demand_charge_saved_rs_per_day": t.derived(b.demand_charge_rs - a.demand_charge_rs, "₹/day", t.dispatch_deps),
    }


def dispatch_section(t: Tagger, tariff: Tariff, season: str,
                     plans: tuple[DispatchPlan, DispatchPlan, DispatchPlan],
                     kg_planned: float | None = None, kg_compiled: float | None = None,
                     inp: DispatchInput | None = None) -> dict[str, Any]:
    best, none, on_demand = plans
    by_window: dict[str, float] = {w: 0.0 for w in _window_names(tariff)}
    for s in best.slots:
        w = tariff_mod.window_at(tariff, round(s.slot * MINUTES_PER_DAY / len(best.slots)))
        by_window[w] += s.hp_kw_th * 24 / len(best.slots) / KWH_PER_GJ
    return {
        "season": season,
        "plan": plan_section(t, best, kg_planned, kg_compiled, inp),
        "baselines": {"no_heat_pump": plan_section(t, none, kg_planned, kg_compiled, inp),
                      "run_on_demand": plan_section(t, on_demand, kg_planned, kg_compiled, inp)},
        "tank_capacity_kwh_th": t.derived(storage.capacity_kwh_th(t.plant.tank_m3, t.plant.tank_delta_t_k),
                                         "kWh_th", ("tank_m3", "tank_delta_t_k")),
        "billing_floor_kva": t.derived(tariff_mod.billing_floor_kva(tariff, t.plant.contract_kva), "kVA", FLOOR),
        "comparison": {"vs_no_heat_pump": comparison(t, best, none),
                       "vs_run_on_demand": comparison(t, best, on_demand)},
        "hp_heat_gj_by_window": ({w: t.derived(v, "GJ/day", t.dispatch_deps) for w, v in by_window.items()}
                                 if best.totals is not None else None),
    }


def diff_section(t: Tagger, d: PlanDiff) -> dict[str, Any]:
    return {"changed_slots": list(d.changed_slots),
            "cost_rs_per_day": t.derived(d.cost_rs, "₹/day", t.dispatch_deps),
            "fuel_gj_per_day": t.derived(d.fuel_gj, "GJ/day", t.dispatch_deps),
            "hp_elec_kwh_per_day": t.derived(d.hp_elec_kwh, "kWh/day", t.dispatch_deps),
            "demand_charge_rs_per_day": t.derived(d.demand_charge_rs, "₹/day", t.dispatch_deps)}


ENERGY_NET_DEPS = STAGES + RUPEES_YEAR + ("tariff", "pf") + HP_ELEC + ("pv_rs_per_kwh",)
"""Inputs of Stage 3's net rupees on the energy-only reference (SPEC §9)."""

SIZE_DEPS = STAGES + HP_ELEC + DEMAND + PLANT_LOAD + ("tariff", "wheeling", "run_window", "hp_max_delivery_temp_c")
"""Inputs of the heat-pump size the verdict recommends (SPEC §8a)."""

NET_DEPS = STAGES + RUPEES_YEAR + PRICE + HP_ELEC + ("pv_rs_per_kwh",) + DEMAND + PLANT_LOAD
"""Inputs of Stage 3's net rupees for one window, wheeling and demand charge included."""

PLANNER_ALL = NET_DEPS + ("run_window", "payback_target_years", "tank_delta_t_k", "plant_kwh_per_kg_fabric") + EMISSIONS
"""Every input the planner section can depend on (for the count of assumptions behind it)."""


def _window_price_deps(window: str) -> tuple[str, ...]:
    """What a heat-pump electricity price depends on: the plant's own solar price, or the tariff and power factor."""
    return ("pv_rs_per_kwh",) if window == planner.PV_WINDOW else PRICE


def _flip_direction(net_rs_per_year: float) -> str:
    """Which way the verdict flips as coal gets dearer or cheaper: a window that saves money (net > 0)
    flips when coal falls below the flip price, one that does not flips when coal rises above it."""
    return "below" if net_rs_per_year > 0 else "above"


def _net_by_window(staged: StagedPlan) -> dict[str, float]:
    return {**staged.s3_net_rs_per_year_by_window, "pv": staged.s3_net_pv_rs_per_year}


def headroom_section(t: Tagger, tariff: Tariff) -> dict[str, Any]:
    """Free demand headroom and the sizes it and the contract allow (SPEC §8a, D47)."""
    h = planner.demand_headroom(t.plant, tariff)
    base = FLOOR + PLANT_LOAD
    return {"contract_demand_kva": t.raw("contract_kva"),
            "billing_floor_kva": t.derived(h.floor_kva, "kVA", FLOOR),
            "base_md_kva": t.derived(h.base_md_kva, "kVA", PLANT_LOAD + ("billing_rule",)),
            "free_headroom_kva": t.derived(h.headroom_kva, "kVA", base),
            "fits_hp_kw_th": t.derived(h.fit_kw_th, "kW_th", base + ("hp_cop",)),
            "contract_allows_hp_kw_th": t.derived(h.cap_kw_th, "kW_th", PLANT_LOAD + ("contract_kva", "hp_cop")),
            "headroom_charge_rs_per_year": t.derived(h.headroom_charge_rs_per_year, "₹/yr", base + ("demand_rate",))}


def energy_only_reference_section(t: Tagger, tariff: Tariff, season: str, payback: float,
                                  payback_field: str) -> dict[str, Any]:
    """The SPEC §9 view, labelled as such: energy charge only, no wheeling, no demand charge. Not what the plant pays."""
    bare = tariff_mod.energy_only(tariff)
    reference = planner.staged(t.plant, bare, season)
    net = _net_by_window(reference)
    price_deps = ("tariff", "pf") + HP_ELEC
    return {
        "window_cost_rs_per_gj": {w: t.derived(planner.run_window_rs_per_gj(t.plant, bare, w, season), "₹/GJ", price_deps)
                                  for w in _window_names(tariff)},
        "s3_net_rs_per_year": {w: t.derived(v, "₹/yr", ENERGY_NET_DEPS) for w, v in net.items()},
        "breakeven_capex_rs": {w: t.derived(planner.breakeven_capex_rs(v, payback), "₹",
                                            ENERGY_NET_DEPS + (payback_field,)) for w, v in net.items()},
    }


def _recommended_share(t: Tagger, tariff: Tariff, season: str, window: str) -> float:
    """Share of the planner's own heat pump that the verdict recommends; 0 when it recommends none."""
    d = planner.stage3_decision(t.plant, tariff, window, season)
    size = planner.planned_hp_kw_th(t.plant, tariff, window, season)
    return d.recommended.hp_kw_th / size if d.recommended.net_rs_per_year > 0 and size > 0 else 0.0


def planner_section(t: Tagger, tariff: Tariff, season: str, staged: StagedPlan,
                    payback_field: str = "payback_target_years") -> dict[str, Any]:
    """The top-down staged plan (E4). Every output is an estimate; no batch plan goes into it."""
    p = t.plant
    net_deps = NET_DEPS
    gj = lambda v, deps: t.derived(v, "GJ/day", deps)
    rs_year = lambda v, deps: t.derived(v, "₹/yr", deps)
    payback = staged.payback_target_years
    net = {w: planner.stage3_decision(p, tariff, w, season).recommended.net_rs_per_year
           for w in planner.window_names(tariff)}
    footprint = planner.stage3_footprint(p, staged, _recommended_share(t, tariff, season, p.hp_run_window))
    sec_deps = STAGES + HP_ELEC + ("plant_kwh_per_kg_fabric",)
    co2_deps = STAGES + HP_ELEC + EMISSIONS + ("plant_kwh_per_kg_fabric", "operating_days_per_year")
    co2_kg = STAGES + HP_ELEC + EMISSIONS + ("plant_kwh_per_kg_fabric",)
    size_deps = STAGES + HP_ELEC + ("tariff", "run_window", "tank_delta_t_k")
    flip = [
        {"id": "coal_today", "rs_per_gj_useful": t.derived(
            boiler.coal_rs_per_gj_useful(p.coal_rs_per_kg, p.coal_gcv_kcal_per_kg, p.eff_base), "₹/GJ", COAL + ETA_TODAY)},
        {"id": "coal_after_fixes", "rs_per_gj_useful": t.derived(
            boiler.coal_rs_per_gj_useful(p.coal_rs_per_kg, p.coal_gcv_kcal_per_kg, p.eff_after_fixes), "₹/GJ",
            COAL + ETA_FIXED)},
    ] + [
        {"id": f"heat_pump_{w}", "rs_per_gj_useful": t.derived(
            planner.run_window_rs_per_gj(p, tariff, w, season), "₹/GJ", PRICE + HP_ELEC)}
        for w in _window_names(tariff)
    ]
    window_cost = {w: t.derived(planner.run_window_rs_per_gj(p, tariff, w, season), "₹/GJ",
                                HP_ELEC + _window_price_deps(w))
                   for w in planner.window_names(tariff)}
    return {
        "season": season,
        "run_window": p.hp_run_window,
        "payback_target_years": t.raw(payback_field),
        "useful_gj_per_day": gj(staged.useful_gj_per_day, TOP_DOWN),
        "low_temp_gj_per_day": gj(staged.low_temp_gj_per_day, TOP_DOWN + ("low_temp_share",)),
        "recovered_gj_per_day": gj(staged.recovered_gj_per_day, RECOVERY),
        "hp_heat_gj_per_day": gj(staged.hp_heat_gj_per_day, STAGES),
        "fuel_gj_per_day": {"base": gj(staged.fuel_base_gj_per_day, ("fabric_t_per_day", "fuel_mj_per_kg_fabric")),
                            "s1": gj(staged.fuel_s1_gj_per_day, TOP_DOWN + ETA_FIXED),
                            "s12": gj(staged.fuel_s12_gj_per_day, RECOVERY + ETA_FIXED),
                            "s3": gj(staged.fuel_s3_gj_per_day, STAGES)},
        "coal_t_per_day_base": t.derived(staged.coal_base_t_per_day, "t/day",
                                         ("fabric_t_per_day", "fuel_mj_per_kg_fabric", "coal_gcv_kcal_per_kg")),
        "fuel_cost_rs_per_year_base": rs_year(staged.fuel_cost_base_rs_per_year,
                                              ("fabric_t_per_day", "fuel_mj_per_kg_fabric") + RUPEES_YEAR),
        "saving_rs_per_year": {"s1": rs_year(staged.saving_s1_rs_per_year, TOP_DOWN + ETA_FIXED + RUPEES_YEAR),
                               "s2": rs_year(staged.saving_s2_rs_per_year, RECOVERY + ETA_FIXED + RUPEES_YEAR),
                               "s12": rs_year(staged.saving_s12_rs_per_year, RECOVERY + ETA_FIXED + RUPEES_YEAR)},
        "s3_net_rs_per_year": {w: rs_year(v, net_deps) for w, v in net.items()},
        "breakeven_capex_rs": {w: t.derived(planner.breakeven_capex_rs(v, payback), "₹", net_deps + (payback_field,))
                               for w, v in net.items()},
        "sec_mj_per_kg": {"base": t.derived(staged.sec_base_mj_per_kg, "MJ/kg", sec_deps),
                          "s12": t.derived(staged.sec_s12_mj_per_kg, "MJ/kg", sec_deps),
                          "s3": t.derived(staged.sec_s3_mj_per_kg, "MJ/kg", sec_deps),
                          "s3_recommended": t.derived(footprint.sec_mj_per_kg, "MJ/kg", SIZE_DEPS + sec_deps + RUPEES_YEAR
                                                      + COAL)},
        "co2_t_per_year": {"base": t.derived(staged.co2_base_t_per_year, "t CO₂/yr", co2_deps),
                           "s12": t.derived(staged.co2_s12_t_per_year, "t CO₂/yr", co2_deps),
                           "s3_grid": t.derived(staged.co2_s3_grid_t_per_year, "t CO₂/yr", co2_deps),
                           "s3_pv": t.derived(staged.co2_s3_pv_t_per_year, "t CO₂/yr", co2_deps),
                           "s3_grid_recommended": t.derived(footprint.co2_t_per_year, "t CO₂/yr",
                                                            SIZE_DEPS + co2_deps + COAL)},
        "co2_kg_per_kg_fabric": {"base": t.derived(staged.co2_base_kg_per_kg_fabric, "kg CO₂/kg", co2_kg),
                                 "s12": t.derived(staged.co2_s12_kg_per_kg_fabric, "kg CO₂/kg", co2_kg),
                                 "s3_grid": t.derived(staged.co2_s3_grid_kg_per_kg_fabric, "kg CO₂/kg", co2_kg),
                                 "s3_pv": t.derived(staged.co2_s3_pv_kg_per_kg_fabric, "kg CO₂/kg", co2_kg),
                                 "s3_grid_recommended": t.derived(footprint.co2_kg_per_kg_fabric, "kg CO₂/kg",
                                                                  SIZE_DEPS + co2_kg + RUPEES_YEAR + COAL)},
        "sizing": {"hp_kw_th": t.derived(staged.hp_kw_th, "kW_th", size_deps),
                   "hp_kw_e": t.derived(staged.hp_kw_e, "kW_e", size_deps),
                   "tank_m3": t.derived(staged.tank_m3, "m³", size_deps),
                   "hp_elec_kwh_per_day": t.derived(staged.hp_elec_kwh_per_day, "kWh/day", STAGES + HP_ELEC),
                   "hp_run_h": t.derived(staged.hp_run_h, "h/day", ("tariff", "run_window"))},
        "clock_flip": flip,
        "window_cost_rs_per_gj": window_cost,
        "demand": headroom_section(t, tariff),
        "energy_only_reference": energy_only_reference_section(t, tariff, season, payback, payback_field),
        "assumption_keys": t.assumption_keys(PLANNER_ALL),
    }


def _shown_limit(choice: Stage3Decision) -> str | None:
    """The size limit a screen may show (SPEC §8a): only where the recommended size saves money ("yes up to X"), or where
    the contract leaves no room at all."""
    if choice.recommended.net_rs_per_year > 0 or choice.planned.hp_kw_th == 0:
        return choice.size_limit
    return None


def decision_section(t: Tagger, staged: StagedPlan, run_window: str, quote: tuple[Valued, str] | None,
                     tariff: Tariff, season: str = tariff_mod.ANNUAL_AVERAGE,
                     payback_field: str = "payback_target_years") -> dict[str, Any]:
    """The Planner's answer for one run window (D6, D20, D36, D47): verdict, breakeven capex always, simple payback
    once a quote is entered, the coal price that would flip the verdict, and Stage 3 split into fuel saved, electricity
    added, demand charge and net (invariant 2). Every figure is for the recommended heat-pump size; `size_limit` says why
    that is smaller than the planned one. Never pays back → payback null + note."""
    if run_window not in planner.window_names(tariff):
        raise ValueError(f"run_window must be one of {sorted(planner.window_names(tariff))}, got {run_window!r}")
    choice = planner.stage3_decision(t.plant, tariff, run_window, season)
    part, whole = choice.recommended, choice.planned
    net = part.net_rs_per_year
    deps = NET_DEPS + ("run_window",)
    size_deps = SIZE_DEPS + RUPEES_YEAR + COAL
    price_deps = _window_price_deps(run_window) + ("run_window",)
    kw = lambda v: t.derived(v, "kW_th", size_deps)
    rs_year = lambda v, d: t.derived(v, "₹/yr", d)
    out: dict[str, Any] = {
        "run_window": run_window,
        "net_rs_per_year": rs_year(net, deps),
        "breakeven_capex_rs": t.derived(planner.breakeven_capex_rs(net, staged.payback_target_years), "₹",
                                        deps + (payback_field,)),
        "quote_rs": None, "payback_years": None, "payback_note": None,
        "hp_kw_th": kw(part.hp_kw_th),
        "planned_hp_kw_th": kw(whole.hp_kw_th),
        "planned_net_rs_per_year": rs_year(whole.net_rs_per_year, deps),
        "planned_demand_charge_rs_per_year": rs_year(whole.demand_charge_rs_per_year, DEMAND + PLANT_LOAD + size_deps),
        "size_limit": _shown_limit(choice),
    }
    quote_value = None if quote is None else quote[0].value
    verdict = planner.verdict(net, staged.payback_target_years, quote_value)
    out["fuel_saved_gj_per_day"] = t.derived(part.fuel_saved_gj_per_day, "GJ/day", size_deps)
    out["fuel_saved_rs_per_year"] = rs_year(part.fuel_saved_rs_per_year, size_deps)
    out["electricity_added_kwh_per_day"] = t.derived(part.electricity_added_kwh_per_day, "kWh/day", size_deps)
    out["electricity_cost_rs_per_year"] = rs_year(part.electricity_cost_rs_per_year, size_deps + price_deps)
    out["demand_charge_rs_per_year"] = rs_year(part.demand_charge_rs_per_year, DEMAND + PLANT_LOAD + size_deps)
    flip_price = planner.flip_coal_rs_per_kg(t.plant, tariff, run_window, season)
    flip_deps = STAGES + HP_ELEC + DEMAND + PLANT_LOAD + ("coal_gcv_kcal_per_kg", "operating_days_per_year") + price_deps
    out["flip_coal_rs_per_kg"] = None if flip_price is None else t.derived(flip_price, "₹/kg", flip_deps)
    out["flip_direction"] = None if flip_price is None else _flip_direction(net)
    full = planner.full_size_coal_rs_per_kg(t.plant, tariff, run_window, season)
    out["full_size_coal_rs_per_kg"] = None if full is None else t.derived(full, "₹/kg", flip_deps)
    out["verdict"] = {"state": verdict.state, "gap_rs": None, "reasons": list(verdict.reasons)}
    if quote is not None:
        value, key = quote
        out["quote_rs"] = _valued_dict(value)
        if verdict.gap_rs is not None:
            provenance, source = t._resolve(deps + (payback_field,))
            out["verdict"]["gap_rs"] = {"value": num(verdict.gap_rs), "unit": "₹",
                                         "provenance": derive_provenance([provenance, value.provenance]),
                                         "source": ", ".join(sorted({*source.split(", "), key}))}
        years = planner.simple_payback_years(value.value, net)
        if years is None:
            out["payback_note"] = "Never pays back: running in this window costs more than the coal it saves."
        else:
            provenance, source = t._resolve(deps)
            out["payback_years"] = {"value": num(years), "unit": "years",
                                    "provenance": derive_provenance([provenance, value.provenance]),
                                    "source": ", ".join(sorted({*source.split(", "), key}))}
    return out


def overview_section(t: Tagger, planner_part: dict[str, Any], dispatch_part: dict[str, Any],
                     choice: Stage3Decision) -> dict[str, Any]:
    """KPI tiles and 'do these first', ranked by net rupees a year. All values come from the sections above."""
    plan_totals = dispatch_part["plan"]["totals"]
    on_demand = dispatch_part["baselines"]["run_on_demand"]["totals"]
    kpis = [
        {"id": "fuel_cost_per_year", "value": planner_part["fuel_cost_rs_per_year_base"]},
        {"id": "coal_per_day", "value": planner_part["coal_t_per_day_base"]},
        {"id": "co2_per_kg_fabric", "value": planner_part["co2_kg_per_kg_fabric"]["base"]},
    ]
    if plan_totals is not None:
        kpis.append({"id": "plan_cost_per_day", "value": plan_totals["cost_rs_per_day"]})
    if on_demand is not None:
        kpis.append({"id": "on_demand_cost_per_day", "value": on_demand["cost_rs_per_day"]})
    hp_net = planner_part["s3_net_rs_per_year"][planner_part["run_window"]]["value"]
    hp_verdict = planner.verdict(hp_net, planner_part["payback_target_years"]["value"]).state
    actions = [
        ("boiler_fixes", planner_part["saving_rs_per_year"]["s1"], "maintenance", "health"),
        ("effluent_recovery", planner_part["saving_rs_per_year"]["s2"], "small capex", "recipes"),
        ("heat_pump_and_tank", t.derived(planner_part["s3_net_rs_per_year"][planner_part["run_window"]]["value"],
                                          "₹/yr", NET_DEPS + ("run_window",)), "investment", "planner"),
    ]
    actions.sort(key=lambda a: -a[1]["value"])
    size = t.derived(choice.recommended.hp_kw_th, "kW_th", SIZE_DEPS + RUPEES_YEAR + COAL)
    limit = _shown_limit(choice)
    return {"kpis": kpis,
            "actions": [{"rank": i, "id": a, "net_rs_per_year": v, "needs": needs, "screen": screen,
                         "verdict": hp_verdict if a == "heat_pump_and_tank" else None,
                         "size_limit": limit if a == "heat_pump_and_tank" else None,
                         "hp_kw_th": size if a == "heat_pump_and_tank" else None}
                        for i, (a, v, needs, screen) in enumerate(actions, start=1)],
            "sec_mj_per_kg": planner_part["sec_mj_per_kg"]}


# ---------------------------------------------------------------- whole payloads
def _override(field: str, raw: Mapping[str, Any], key: str) -> tuple[Valued, str]:
    return Valued(float(raw["value"]), raw.get("unit", ""), raw["provenance"], raw.get("source")), key


def apply_overrides(plant: Plant, overrides: Mapping[str, tuple[Valued, str]]) -> Plant:
    """A copy of the plant with override values in place, carrying the plant's own units on the Valued."""
    fields = {f: (int(v.value) if isinstance(getattr(plant, f), int) else v.value) for f, (v, _) in overrides.items()}
    return dataclasses.replace(plant, **fields)


def solve_day(plant: Plant, tariff: Tariff, recipe_book: Mapping[str, Recipe], batches, season: str):
    """Compile a day and solve it three ways. Returns (day, the DispatchInput, the three plans).
    Raises ValueError for an unworkable batch list."""
    day = recipes_mod.compile_day(batches, plant, recipe_book)
    recovered = planner.staged(plant, tariff, season).recovered_gj_per_day
    inp = dispatch.build_input(plant, tariff, day, recovered, season)
    return day, inp, (dispatch.solve(inp), dispatch.baseline_no_heat_pump(inp), dispatch.baseline_run_on_demand(inp))


def run_day(plant: Plant, tariff: Tariff, recipe_book: Mapping[str, Recipe], batches, season: str):
    """solve_day without the DispatchInput: (day, the three plans)."""
    day, _, plans = solve_day(plant, tariff, recipe_book, batches, season)
    return day, plans


def apply_delays(batches, delays: Sequence[Mapping[str, Any]]):
    for group in delays:
        batches = simulate.delay_batches(batches, list(group["batch_ids"]), int(group["delay_min"]))
    return batches


def scenario_payload(scenario_id: str, spec: Mapping[str, Any], plant: Plant, tariff: Tariff,
                     recipe_book: Mapping[str, Recipe], recipes_provenance: str, plan: BatchPlan,
                     season: str = tariff_mod.ANNUAL_AVERAGE) -> dict[str, Any]:
    """One named scenario from config/scenarios.yaml, complete: what data/scenarios/<id>.json holds."""
    overrides = {f: _override(f, raw, f"scenarios.{scenario_id}.overrides.{f}")
                 for f, raw in spec.get("overrides", {}).items()}
    overrides = {f: (dataclasses.replace(v, unit=plant.inputs[f].unit), k) for f, (v, k) in overrides.items()}
    run_plant = apply_overrides(plant, overrides)
    delays = list(spec.get("delays", []))
    batches = apply_delays(plan.batches, delays)
    t = Tagger(run_plant, tariff, recipes_provenance=recipes_provenance, batch_plan=plan, overrides=overrides)
    day, day_input, plans = solve_day(run_plant, tariff, recipe_book, batches, season)
    staged = planner.staged(run_plant, tariff, season)
    planner_part = planner_section(t, tariff, season, staged)
    dispatch_part = dispatch_section(t, tariff, season, plans,
                                     kg_planned=sum(b.kg_fabric for b in batches), kg_compiled=day.kg_fabric,
                                     inp=day_input)
    disruption = None
    if delays:
        _, base_plans = run_day(run_plant, tariff, recipe_book, plan.batches, season)
        disruption = {"delays": [{"batch_ids": list(g["batch_ids"]),
                                  "delay_min": t.derived(int(g["delay_min"]), "min", BATCH)} for g in delays],
                      "diff": (diff_section(t, dispatch.diff_plans(base_plans[0], plans[0]))
                               if base_plans[0].totals and plans[0].totals else None)}
    return {
        "schema_version": SCHEMA_VERSION,
        "scenario": {"id": scenario_id, "title": spec["title"], "description": spec["description"]},
        "plant": plant_section(t),
        "tariff": tariff_section(t, tariff, season),
        "batches": batches_section(t, day, recipe_book),
        "effluent": effluent_section(t, day, recipe_book),
        "demand": demand_section(t, day),
        "pinch": pinch_section(t, day, recipe_book, run_plant, config_keys.load_pinch_settings(), staged.recovered_gj_per_day),
        "dispatch": dispatch_part,
        "planner": planner_part,
        "overview": overview_section(t, planner_part, dispatch_part,
                                     planner.stage3_decision(run_plant, tariff, run_plant.hp_run_window, season)),
        "disruption": disruption,
    }


def _axis(spec: Mapping[str, float]) -> list[float]:
    n = int(round((spec["max"] - spec["min"]) / spec["step"]))
    return [num(spec["min"] + i * spec["step"]) for i in range(n + 1)]


def planner_grid_payload(grid: Mapping[str, Any], plant: Plant, tariff: Tariff, recipes_provenance: str,
                         season: str = tariff_mod.ANNUAL_AVERAGE) -> dict[str, Any]:
    """Every planner answer the sliders can ask for, so the Planner works with the API down.

    The recommended heat-pump size depends on the run window and the coal price (D47), so fuel saved, electricity,
    demand charge and size are given per window at every point."""
    coal_key, pay_key = "scenarios.planner_grid.coal_rs_per_kg", "scenarios.planner_grid.payback_target_years"
    coal_unit, pay_unit = plant.inputs["coal_rs_per_kg"].unit, plant.inputs["payback_target_years"].unit
    points = []
    windows = planner.window_names(tariff)
    for coal in _axis(grid["coal_rs_per_kg"]):
        for years in _axis(grid["payback_target_years"]):
            overrides = {"coal_rs_per_kg": (Valued(coal, coal_unit, "assumption", "planner grid point"), coal_key),
                         "payback_target_years": (Valued(years, pay_unit, "assumption", "planner grid point"), pay_key)}
            p = apply_overrides(plant, overrides)
            t = Tagger(p, tariff, recipes_provenance=recipes_provenance, overrides=overrides)
            choice = {w: planner.stage3_decision(p, tariff, w, season) for w in windows}
            part = {w: c.recommended for w, c in choice.items()}
            net = {w: x.net_rs_per_year for w, x in part.items()}
            size_deps = SIZE_DEPS + RUPEES_YEAR + COAL
            per = lambda unit, field, deps: {w: t.derived(getattr(part[w], field), unit, deps(w)) for w in windows}
            points.append({
                "coal_rs_per_kg": t.raw("coal_rs_per_kg"),
                "payback_target_years": t.raw("payback_target_years"),
                "s3_net_rs_per_year": {w: t.derived(v, "₹/yr", NET_DEPS) for w, v in net.items()},
                "breakeven_capex_rs": {w: t.derived(planner.breakeven_capex_rs(v, years), "₹",
                                                    NET_DEPS + ("payback_target_years",)) for w, v in net.items()},
                "hp_kw_th": per("kW_th", "hp_kw_th", lambda w: size_deps),
                "fuel_saved_gj_per_day": per("GJ/day", "fuel_saved_gj_per_day", lambda w: size_deps),
                "fuel_saved_rs_per_year": per("₹/yr", "fuel_saved_rs_per_year", lambda w: size_deps),
                "electricity_added_kwh_per_day": per("kWh/day", "electricity_added_kwh_per_day", lambda w: size_deps),
                "electricity_cost_rs_per_year": per("₹/yr", "electricity_cost_rs_per_year",
                                                    lambda w: size_deps + _window_price_deps(w)),
                "demand_charge_rs_per_year": per("₹/yr", "demand_charge_rs_per_year", lambda w: size_deps),
                "planned_net_rs_per_year": {w: t.derived(choice[w].planned.net_rs_per_year, "₹/yr", NET_DEPS)
                                            for w in windows},
                "size_limit": {w: _shown_limit(choice[w]) for w in windows},
                "verdict_state": {w: planner.verdict(net[w], years).state for w in windows},
                "flip_direction": {w: _flip_direction(net[w]) for w in windows},
            })
    # independent of the coal price and the payback target, so published once
    base = Tagger(plant, tariff, recipes_provenance=recipes_provenance)
    flips = {w: planner.flip_coal_rs_per_kg(plant, tariff, w, season) for w in windows}
    full = {w: planner.full_size_coal_rs_per_kg(plant, tariff, w, season) for w in windows}
    flip_deps = STAGES + HP_ELEC + DEMAND + PLANT_LOAD + ("coal_gcv_kcal_per_kg", "operating_days_per_year", "run_window")
    planned = {w: planner.stage3_decision(plant, tariff, w, season).planned.hp_kw_th for w in windows}
    return {"schema_version": SCHEMA_VERSION, "season": season, "windows": windows, "points": points,
            "planned_hp_kw_th": {w: base.derived(v, "kW_th", SIZE_DEPS) for w, v in planned.items()},
            "flip_coal_rs_per_kg": {w: base.derived(f, "₹/kg", flip_deps + _window_price_deps(w))
                                    for w, f in flips.items() if f is not None},
            "full_size_coal_rs_per_kg": {w: base.derived(f, "₹/kg", flip_deps + _window_price_deps(w))
                                         for w, f in full.items() if f is not None}}


def request_value(value: float, unit: str, field: str) -> tuple[Valued, str]:
    """A number typed into the UI: the user's own what-if, tagged as an assumption."""
    return Valued(float(value), unit, "assumption", "entered in the request"), f"request.{field}"


def replan_payload(scenario_id: str, spec: Mapping[str, Any], plant: Plant, tariff: Tariff,
                   recipe_book: Mapping[str, Recipe], recipes_provenance: str, plan: BatchPlan,
                   delays: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """A named scenario re-planned under `delays` (demo step 4). The request's delays REPLACE the scenario's own
    (user decision, 24 Nov): re-planning `delay_3h` with delay D is the same plan as re-planning the base scenario
    with D, and an empty `delays` means no delay at all. The diff is against the same scenario with no delays.
    Raises ValueError for an unknown batch or two batches on one machine."""
    combined = {**spec, "delays": list(delays)}
    full = scenario_payload(scenario_id, combined, plant, tariff, recipe_book, recipes_provenance, plan)
    return {"scenario_id": scenario_id, "batches": full["batches"], "demand": full["demand"],
            "dispatch": full["dispatch"], "disruption": full["disruption"]}


def plan_request_payload(plant: Plant, tariff: Tariff, recipes_provenance: str, *, coal_rs_per_kg: float,
                         payback_target_years: float, run_window: str, quote_rs: float | None = None,
                         month: int | None = None) -> dict[str, Any]:
    """The Planner screen's answer for slider values typed by the user (tagged as assumptions).

    run_window is a tariff window name or 'pv'; PV-powered running keeps the plant's own run window
    for sizing. Raises ValueError for an unknown window or month.
    """
    windows = _window_names(tariff)
    if run_window not in windows + ["pv"]:
        raise ValueError(f"run_window must be one of {windows + ['pv']}, got {run_window!r}")
    season = tariff_mod.ANNUAL_AVERAGE if month is None else tariff_mod.season_for_month(tariff, month)
    overrides = {
        "coal_rs_per_kg": request_value(coal_rs_per_kg, plant.inputs["coal_rs_per_kg"].unit, "coal_rs_per_kg"),
        "payback_target_years": request_value(payback_target_years, plant.inputs["payback_target_years"].unit,
                                              "payback_target_years"),
    }
    p = apply_overrides(plant, overrides)
    if run_window != "pv":
        p = dataclasses.replace(p, hp_run_window=run_window)
    t = Tagger(p, tariff, recipes_provenance=recipes_provenance, overrides=overrides,
               run_window_source=("assumption", "request.run_window"))
    staged = planner.staged(p, tariff, season)
    quote = None if quote_rs is None else request_value(quote_rs, "₹", "quote_rs")
    return {"planner": planner_section(t, tariff, season, staged),
            "decision": decision_section(t, staged, run_window, quote, tariff, season)}


_VALUED_KEYS = frozenset({"value", "unit", "provenance", "source"})
_SERIES_KEYS = frozenset({"values", "unit", "provenance", "source"})


def untagged_numbers(obj: Any, path: str = "$") -> list[str]:
    """Paths of every number in a payload that is not inside a Valued or ValuedSeries and not under a
    structural key. Empty means the payload honours invariant 5. Booleans are not numbers here."""
    found: list[str] = []
    if isinstance(obj, dict):
        keys = set(obj)
        if keys == _VALUED_KEYS and isinstance(obj["value"], (int, float)) and not isinstance(obj["value"], bool):
            return found
        if keys == _SERIES_KEYS and isinstance(obj["values"], list) and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in obj["values"]):
            return found
        for k, v in obj.items():
            if is_structural(str(k)) and (isinstance(v, (int, float)) and not isinstance(v, bool)
                                          or isinstance(v, list) and all(isinstance(x, int) for x in v)):
                continue
            found += untagged_numbers(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            found += untagged_numbers(v, f"{path}[{i}]")
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        found.append(path)
    return found
