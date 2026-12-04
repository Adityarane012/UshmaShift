"""Load config/*.yaml into frozen dataclasses. The ONLY module that reads YAML.

Config directory: $USHMA_CONFIG_DIR if set, else <repo>/config.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml

from ushma.types import (PROVENANCES, Batch, BatchPlan, DetectorConfig, FaultConfig, Machine, Plant, Range, Recipe,
                         RecipeStep, Tariff, TariffWindow, Valued)
from ushma.units import MINUTES_PER_DAY


def config_dir() -> Path:
    env = os.environ.get("USHMA_CONFIG_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "config"


def _read(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a YAML mapping at the top level")
    return data


def _minutes(hhmm: str) -> int:
    """'09:00' -> 540. '24:00' is allowed as end of day."""
    h, m = str(hhmm).split(":")
    minutes = int(h) * 60 + int(m)
    if not 0 <= minutes <= MINUTES_PER_DAY:
        raise ValueError(f"time out of range: {hhmm!r}")
    return minutes


# Plant field -> (YAML section, YAML key, display unit). Every one must be a tagged mapping in the YAML.
_PLANT_NUMBERS: dict[str, tuple[str, str, str]] = {
    "fabric_t_per_day": ("production", "fabric_t_per_day", "t/day"),
    "operating_days_per_year": ("production", "operating_days_per_year", "days/yr"),
    "coal_rs_per_kg": ("fuel", "price_rs_per_kg", "₹/kg"),
    "coal_gcv_kcal_per_kg": ("fuel", "gcv_kcal_per_kg", "kcal/kg"),
    "fuel_mj_per_kg_fabric": ("fuel", "intensity_mj_per_kg_fabric", "MJ/kg"),
    "boiler_eff_base": ("boiler", "efficiency_base", "fraction"),
    "boiler_eff_after_fixes": ("boiler", "efficiency_after_fixes", "fraction"),
    "distribution_eff_base": ("boiler", "distribution_eff_base", "fraction"),
    "distribution_eff_after_fixes": ("boiler", "distribution_eff_after_fixes", "fraction"),
    "boiler_min_turndown_frac": ("boiler", "min_turndown_frac", "fraction"),
    "boiler_rated_kw_th": ("boiler", "rated_output_kw_th", "kW_th"),
    "low_temp_share": ("heat_demand", "low_temp_share", "fraction"),
    "recovery_share_of_low_temp": ("stage2_recovery", "share_of_low_temp_demand", "fraction"),
    "pinch_dt_min_k": ("stage2_recovery", "dt_min_k", "K"),
    "hp_cop": ("stage3_heat_pump", "cop", "-"),
    "hp_eta_carnot_fraction": ("stage3_heat_pump", "eta_carnot_fraction", "fraction"),
    "hp_max_delivery_temp_c": ("stage3_heat_pump", "max_delivery_temp_c", "°C"),
    "max_preheat_temp_c": ("stage3_heat_pump", "max_preheat_temp_c", "°C"),
    "hp_share_of_remaining_low": ("stage3_heat_pump", "share_of_remaining_low", "fraction"),
    "hp_kw_th_max": ("stage3_heat_pump", "hp_kw_th_max", "kW_th"),
    "tank_m3": ("stage3_heat_pump", "tank_m3", "m³"),
    "tank_delta_t_k": ("stage3_heat_pump", "tank_delta_t_k", "K"),
    "tank_loss_per_day": ("stage3_heat_pump", "tank_loss_per_day", "fraction/day"),
    "pv_rs_per_kwh": ("stage3_heat_pump", "pv_rs_per_kwh", "₹/kWh"),
    "payback_target_years": ("planner", "payback_target_years", "years"),
    "plant_kwh_per_kg_fabric": ("electricity", "plant_kwh_per_kg_fabric", "kWh/kg"),
    "contract_kva": ("electricity", "contract_demand_kva", "kVA"),
    "pf": ("electricity", "pf", "-"),
    "md_interval_min": ("electricity", "md_interval_min", "min"),
    "grid_ef_t_per_mwh": ("emission_factors", "grid_t_per_mwh", "tCO₂/MWh"),
    "step_changeover_min": ("production", "step_changeover_min", "min"),
    "non_recipe_heat_gj_per_day": ("heat_demand", "non_recipe_heat_gj_per_day", "GJ/day"),
    "ambient_temp_c": ("thermal", "ambient_temp_c", "°C"),
    "cp_steel_kj_per_kg_k": ("thermal", "cp_steel_kj_per_kg_k", "kJ/(kg·K)"),
    "cp_fabric_kj_per_kg_k": ("thermal", "cp_fabric_kj_per_kg_k", "kJ/(kg·K)"),
}
_INT_FIELDS = {"operating_days_per_year", "md_interval_min"}


def _valued(raw: Any, unit: str, where: str) -> Valued:
    """Turn a YAML {value, provenance, source?} mapping into a Valued. A bare number is an error (D25)."""
    if not isinstance(raw, dict) or "value" not in raw or "provenance" not in raw:
        raise ValueError(f"{where}: expected {{value, provenance, source?}}, got {raw!r} — untagged numbers are not allowed")
    extra = set(raw) - {"value", "provenance", "source"}
    if extra:
        raise ValueError(f"{where}: unexpected keys {sorted(extra)}")
    if isinstance(raw["value"], bool) or not isinstance(raw["value"], (int, float)):
        raise ValueError(f"{where}: value must be a number, got {raw['value']!r}")
    try:
        return Valued(float(raw["value"]), unit, raw["provenance"], raw.get("source"))
    except ValueError as e:
        raise ValueError(f"{where}: {e}") from None


def _provenance(raw: Any, where: str) -> str:
    if raw not in PROVENANCES:
        raise ValueError(f"{where}: provenance must be one of {PROVENANCES}, got {raw!r}")
    return raw


def config_key(field: str) -> str:
    """The YAML path behind a Plant.inputs key: 'coal_rs_per_kg' -> 'plant.fuel.price_rs_per_kg'."""
    if field in _PLANT_NUMBERS:
        section, key, _ = _PLANT_NUMBERS[field]
        return f"plant.{section}.{key}"
    if field == "fuel_ef_t_per_gj":
        return "plant.emission_factors.<fuel type>_t_per_gj"
    if field.startswith("fibre_mix."):
        return f"plant.production.{field}"
    if field.startswith("ua_kw_per_k."):
        return f"plant.machine_types.{field.split('.', 1)[1]}.ua_kw_per_k"
    raise KeyError(f"no config key for plant input {field!r}")


def load_plant(name: str = "plant_reference") -> Plant:
    """Load config/<name>.yaml. Rejects a heat pump configured above 90 °C (invariant 4, D5).

    Every number arrives tagged; the tags are kept in Plant.inputs for the API (invariant 5).
    """
    path = config_dir() / f"{name}.yaml"
    d = _read(path)

    inputs: dict[str, Valued] = {
        field: _valued(d[section][key], unit, f"{path.name}: {section}.{key}")
        for field, (section, key, unit) in _PLANT_NUMBERS.items()
    }
    fuel_type = d["fuel"]["type"]
    ef_key = f"{fuel_type}_t_per_gj"
    if ef_key not in d["emission_factors"]:
        raise ValueError(f"{path}: no emission factor '{ef_key}' for fuel type {fuel_type!r}")
    inputs["fuel_ef_t_per_gj"] = _valued(d["emission_factors"][ef_key], "tCO₂/GJ",
                                         f"{path.name}: emission_factors.{ef_key}")

    if inputs["hp_max_delivery_temp_c"].value > 90:
        raise ValueError(f"{path}: heat pump max_delivery_temp_c "
                         f"{inputs['hp_max_delivery_temp_c'].value} > 90 °C (D5)")

    if inputs["max_preheat_temp_c"].value > inputs["hp_max_delivery_temp_c"].value:
        raise ValueError(f"{path}: max_preheat_temp_c is above the heat pump's max_delivery_temp_c")

    numbers = {f: (int(v.value) if f in _INT_FIELDS else v.value) for f, v in inputs.items()}

    run_window = d["stage3_heat_pump"]["run_window"]
    if not isinstance(run_window, dict) or not isinstance(run_window.get("value"), str):
        raise ValueError(f"{path}: stage3_heat_pump.run_window must be {{value: <window name>, provenance: ...}}")

    shape = d["electricity"]["base_load_shape"]
    weights = [float(w) for w in shape.get("hourly_weights", [])]
    if shape.get("provenance") not in PROVENANCES:
        raise ValueError(f"{path}: electricity.base_load_shape needs a provenance")
    if len(weights) != 24 or min(weights) < 0 or sum(weights) <= 0:
        raise ValueError(f"{path}: electricity.base_load_shape.hourly_weights must be 24 non-negative numbers, not all zero")
    base_load_shape = tuple(w / sum(weights) for w in weights)        # shares of the day's kWh per hour

    # fibre mix: tagged shares that must sum to 1
    fibre_mix: dict[str, float] = {}
    for fibre, raw in d["production"]["fibre_mix"].items():
        v = _valued(raw, "fraction", f"{path.name}: production.fibre_mix.{fibre}")
        if v.value < 0:
            raise ValueError(f"{path}: fibre_mix.{fibre} is negative")
        inputs[f"fibre_mix.{fibre}"] = v
        fibre_mix[fibre] = v.value
    if abs(sum(fibre_mix.values()) - 1.0) > 1e-9:
        raise ValueError(f"{path}: production.fibre_mix sums to {sum(fibre_mix.values())}, not 1")

    # machine types carry the heat-loss coefficient and the recipes a machine can run
    type_ua: dict[str, float] = {}
    type_recipes: dict[str, tuple[str, ...]] = {}
    for type_name, spec in d.get("machine_types", {}).items():
        v = _valued(spec["ua_kw_per_k"], "kW/K", f"{path.name}: machine_types.{type_name}.ua_kw_per_k")
        if v.value < 0:
            raise ValueError(f"{path}: machine_types.{type_name}.ua_kw_per_k is negative")
        inputs[f"ua_kw_per_k.{type_name}"] = v
        type_ua[type_name] = v.value
        type_recipes[type_name] = tuple(spec.get("recipe_ids", ()))

    machines = []
    seen: set[str] = set()
    for m in d.get("machines", []):
        if m["id"] in seen:
            raise ValueError(f"{path}: duplicate machine id {m['id']!r}")
        seen.add(m["id"])
        if m["type"] not in type_ua:
            raise ValueError(f"{path}: machine {m['id']!r} has type {m['type']!r} with no machine_types entry")
        machines.append(Machine(**m, ua_kw_per_k=type_ua[m["type"]], recipe_ids=type_recipes[m["type"]]))

    return Plant(
        id=d["id"], name=d["name"], cluster=d["cluster"], tariff_id=d["tariff_id"],
        provenance=d["provenance"],
        fuel_type=fuel_type,
        hp_run_window=run_window["value"],
        hp_run_window_provenance=_provenance(run_window.get("provenance"),
                                             f"{path.name}: stage3_heat_pump.run_window.provenance"),
        fibre_mix=fibre_mix,
        base_load_shape=base_load_shape,
        base_load_shape_provenance=shape["provenance"],
        machines_provenance=_provenance(d.get("machines_provenance"), f"{path.name}: machines_provenance"),
        machines=tuple(machines),
        inputs=inputs,
        **numbers,
    )


def load_tariff(tariff_id: str) -> Tariff:
    """Load config/tariffs/<tariff_id>.yaml. Windows must tile 00:00–24:00 with no gap or overlap."""
    path = config_dir() / "tariffs" / f"{tariff_id}.yaml"
    d = _read(path)
    windows = tuple(sorted(
        (TariffWindow(w["name"], _minutes(w["start"]), _minutes(w["end"])) for w in d["windows"]),
        key=lambda w: w.start_min,
    ))
    cursor = 0
    for w in windows:
        if w.start_min != cursor or w.end_min <= w.start_min:
            raise ValueError(f"{path}: windows must tile the day; problem at {w.name!r}")
        cursor = w.end_min
    if cursor != MINUTES_PER_DAY:
        raise ValueError(f"{path}: windows end at minute {cursor}, not 24:00")

    raw = d["multipliers"]
    multipliers: dict[str, dict[str, float]] = {}
    for season, table in {"annual_average": raw["annual_average"], **raw.get("seasonal", {})}.items():
        missing = {w.name for w in windows} - set(table)
        if missing:
            raise ValueError(f"{path}: season {season!r} has no multiplier for {sorted(missing)}")
        multipliers[season] = {k: float(v) for k, v in table.items()}

    demand = d.get("demand_rs_per_kva_month")
    inputs: dict[str, Valued] = {}
    if "wheeling_rs_per_kvah" in d:
        inputs["wheeling_rs_per_kvah"] = _valued(d["wheeling_rs_per_kvah"], "₹/kVAh", f"{path.name}: wheeling_rs_per_kvah")
        if not 0 <= inputs["wheeling_rs_per_kvah"].value < float("inf"):
            raise ValueError(f"{path.name}: wheeling_rs_per_kvah must be zero or more")
    for key, unit in (("lt_max_kva", "kVA"), ("lt_max_kw", "kW")):
        if key in d.get("supply_limits", {}):
            inputs[key] = _valued(d["supply_limits"][key], unit, f"{path.name}: supply_limits.{key}")
    billing: dict[str, Any] = {}
    if demand is not None:
        if not 0 <= float(demand) < float("inf"):
            raise ValueError(f"{path.name}: demand_rs_per_kva_month must be zero or more")
        rule = d.get("billing_demand")
        if not isinstance(rule, dict):
            raise ValueError(f"{path.name}: a demand charge needs a billing_demand block (how billed demand is set, D47)")
        for key, name, unit in (("floor_frac_of_contract", "billing_floor_frac", "fraction"),
                                ("days_per_month", "billing_days_per_month", "days")):
            inputs[name] = _valued(rule[key], unit, f"{path.name}: billing_demand.{key}")
            billing[name] = inputs[name].value
        if not 0 <= billing["billing_floor_frac"] <= 1:
            raise ValueError(f"{path.name}: billing_demand.floor_frac_of_contract must be in [0, 1]")
        if not 28 <= billing["billing_days_per_month"] <= 31:
            raise ValueError(f"{path.name}: billing_demand.days_per_month must be a month's length, 28 to 31")
        window = rule["md_window"]
        billing["md_start_min"], billing["md_end_min"] = _minutes(window["from"]), _minutes(window["to"])
        if not billing["md_start_min"] < billing["md_end_min"]:
            raise ValueError(f"{path.name}: billing_demand.md_window must end after it starts")
        inputs["md_window"] = Valued((billing["md_end_min"] - billing["md_start_min"]) / 60, "h/day",
                                     _provenance(window.get("provenance"), f"{path.name}: billing_demand.md_window.provenance"),
                                     window.get("source"))
    return Tariff(
        wheeling_rs_per_kvah=inputs["wheeling_rs_per_kvah"].value if "wheeling_rs_per_kvah" in inputs else 0.0,
        inputs=inputs,
        **billing,
        id=d["id"], billing_basis=d["billing_basis"],
        energy_rs_per_kvah=float(d["energy_rs_per_kvah"]),
        windows=windows, multipliers=multipliers,
        demand_rs_per_kva_month=None if demand is None else float(demand),
        provenance=d["provenance"], verified=bool(d["verified"]),
    )


def recipes_provenance() -> str:
    """The tag on config/recipes.yaml as a whole (representative recipes: an assumption)."""
    return _provenance(_read(config_dir() / "recipes.yaml").get("provenance"), "recipes.yaml: provenance")


def load_recipes() -> dict[str, Recipe]:
    """Load config/recipes.yaml -> {recipe_id: Recipe}."""
    d = _read(config_dir() / "recipes.yaml")
    return {
        r["id"]: Recipe(
            id=r["id"], fibre=r["fibre"],
            steps=tuple(RecipeStep(**{k: (v if k == "name" else float(v) if k != "seq" else int(v))
                                      for k, v in s.items()}) for s in r["steps"]),
        )
        for r in d["recipes"]
    }


def load_scenario_config() -> dict[str, Any]:
    """config/scenarios.yaml: named what-if scenarios, the planner grid axes and request limits.

    Returned as plain data; validated here so a typo fails at load, not mid-demo.
    """
    path = config_dir() / "scenarios.yaml"
    d = _read(path)
    _provenance(d.get("provenance"), f"{path.name}: provenance")
    scenarios = d.get("scenarios") or {}
    if "reference_day" not in scenarios:
        raise ValueError(f"{path}: a 'reference_day' scenario is required")
    for sid, spec in scenarios.items():
        if not str(sid).replace("_", "").isalnum():
            raise ValueError(f"{path}: scenario id {sid!r} must be letters, digits and underscores")
        for key in spec.get("overrides", {}):
            if key not in _PLANT_NUMBERS:
                raise ValueError(f"{path}: scenario {sid!r} overrides unknown plant input {key!r}")
        for delay in spec.get("delays", []):
            if not delay.get("batch_ids") or int(delay.get("delay_min", 0)) <= 0:
                raise ValueError(f"{path}: scenario {sid!r} has a delay without batch_ids or a positive delay_min")
    for axis in ("coal_rs_per_kg", "payback_target_years"):
        a = d["planner_grid"][axis]
        if not 0 < a["min"] <= a["max"] or a["step"] <= 0:
            raise ValueError(f"{path}: planner_grid.{axis} needs 0 < min <= max and a positive step")
    return d


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def load_batch_plan(name: str = "batch_plan_reference") -> BatchPlan:
    """Load config/<name>.yaml. Start times are 'HH:MM' within the day; ids must be unique."""
    path = config_dir() / f"{name}.yaml"
    d = _read(path)
    batches = []
    seen: set[str] = set()
    for b in d.get("batches") or []:
        if b["id"] in seen:
            raise ValueError(f"{path}: duplicate batch id {b['id']!r}")
        seen.add(b["id"])
        start = _minutes(b["planned_start"])
        if start >= MINUTES_PER_DAY:
            raise ValueError(f"{path}: batch {b['id']!r} starts at 24:00; use 00:00")
        batches.append(Batch(
            id=b["id"], machine_id=b["machine_id"], recipe_id=b["recipe_id"],
            kg_fabric=float(b["kg_fabric"]), planned_start_min=start,
            flexible=bool(b.get("flexible", False)),
        ))
    seed = d.get("seed")
    return BatchPlan(id=d["id"], provenance=d["provenance"], batches=tuple(batches),
                     seed=None if seed is None else int(seed))


def dump_batch_plan(plan: BatchPlan, header: str = "") -> str:
    """Render a BatchPlan as the YAML text load_batch_plan reads. Returns text; writes nothing."""
    lines = [f"# {line}" for line in header.splitlines()]
    lines += [f"id: {plan.id}", f"provenance: {plan.provenance}",
              f"seed: {'null' if plan.seed is None else plan.seed}", "batches:"]
    for b in plan.batches:
        kg = int(b.kg_fabric) if float(b.kg_fabric).is_integer() else b.kg_fabric
        lines.append(
            f"  - {{id: {b.id}, machine_id: {b.machine_id}, recipe_id: {b.recipe_id}, "
            f"kg_fabric: {kg}, planned_start: \"{_hhmm(b.planned_start_min)}\", "
            f"flexible: {'true' if b.flexible else 'false'}}}")
    return "\n".join(lines) + "\n"


def load_golden_sanity_case() -> dict[str, Any]:
    """The water-only recipe case of SPEC §9 (config/recipes.yaml → golden_sanity_case). Test data."""
    return _read(config_dir() / "recipes.yaml")["golden_sanity_case"]


def load_mv_limits() -> dict[str, Valued]:
    """config/mv.yaml: the M&V limits of SPEC §10 and D43 -> {"cv_rmse_max_pct", "min_baseline_days",
    "max_abs_kg_heat_correlation", "min_reporting_days", "autocorr_warn_above_lag1"}, each a Valued. Every number must be
    tagged; the CV(RMSE) limit must be positive and finite, the day counts whole numbers >= 1, the correlation limit in
    (0, 1] and the autocorrelation warning level in [0, 1)."""
    path = config_dir() / "mv.yaml"
    d = _read(path)
    _provenance(d.get("provenance"), f"{path.name}: provenance")
    out: dict[str, Valued] = {}
    for name, (section, key, unit) in {"cv_rmse_max_pct": ("cv_rmse", "max_pct", "%"),
                                       "min_baseline_days": ("baseline", "min_days", "days"),
                                       "max_abs_kg_heat_correlation": ("collinearity", "max_abs_r", "-"),
                                       "min_reporting_days": ("reporting", "min_days", "days"),
                                       "autocorr_warn_above_lag1": ("autocorrelation", "warn_above_lag1", "-")}.items():
        where = f"{path.name}: {section}.{key}"
        if not isinstance(d.get(section), dict) or key not in d[section]:
            raise ValueError(f"{where}: missing")
        out[name] = _valued(d[section][key], unit, where)
    limit, days = out["cv_rmse_max_pct"].value, out["min_baseline_days"].value
    if not 0 < limit < float("inf"):
        raise ValueError(f"{path.name}: cv_rmse.max_pct must be positive and finite, got {limit}")
    if not 1 <= days < float("inf") or days != int(days):
        raise ValueError(f"{path.name}: baseline.min_days must be a whole number >= 1, got {days}")
    rdays = out["min_reporting_days"].value
    if not 1 <= rdays < float("inf") or rdays != int(rdays):
        raise ValueError(f"{path.name}: reporting.min_days must be a whole number >= 1, got {rdays}")
    r_max = out["max_abs_kg_heat_correlation"].value
    if not 0 < r_max <= 1:
        raise ValueError(f"{path.name}: collinearity.max_abs_r must be in (0, 1], got {r_max}")
    rho = out["autocorr_warn_above_lag1"].value
    if not 0 <= rho < 1:
        raise ValueError(f"{path.name}: autocorrelation.warn_above_lag1 must be in [0, 1), got {rho}")
    return out


_FAULT_RANGES: dict[str, tuple[str, ...]] = {
    "excess_air": ("count", "duration_min", "o2_rise_pct"),
    "condensate_dump": ("count", "duration_min", "return_drop_pct"),
    "steam_trap": ("count", "duration_min", "return_drop_pct"),
    "hx_fouling": ("count", "duration_min", "ramp_factor"),
    "boiler_fouling": ("count", "duration_min", "stack_rise_c"),
    "batch_slip": ("count", "batches_per_slip", "delay_min"),
}
_FAULT_BASELINES = ("stack_temp_c", "o2_pct", "condensate_return_pct", "fouling_stack_rise_c_per_efficiency_pp")


def load_fault_config() -> FaultConfig:
    """Load config/faults.yaml: telemetry baselines and fault ranges for ushma.simulate. Every entry must be
    tagged; a range needs min <= max. Detector code must not call this (D40)."""
    path = config_dir() / "faults.yaml"
    d = _read(path)
    base = d["baseline"]
    baselines = {k: _valued(base[k], "-", f"{path.name}: baseline.{k}").value for k in _FAULT_BASELINES}
    if baselines["fouling_stack_rise_c_per_efficiency_pp"] <= 0:
        raise ValueError(f"{path}: baseline.fouling_stack_rise_c_per_efficiency_pp must be positive")
    ranges: dict[str, Range] = {}
    for kind, params in _FAULT_RANGES.items():
        for param in params:
            where = f"{path.name}: {kind}.{param}"
            raw = d[kind][param]
            if not isinstance(raw, dict) or "min" not in raw or "max" not in raw:
                raise ValueError(f"{where}: expected {{min, max, provenance}}, got {raw!r}")
            _provenance(raw.get("provenance"), f"{where}.provenance")
            lo, hi = float(raw["min"]), float(raw["max"])
            if not 0 <= lo <= hi:
                raise ValueError(f"{where}: needs 0 <= min <= max, got {lo}, {hi}")
            ranges[f"{kind}.{param}"] = Range(lo, hi)
    limits = d.get("limits")
    if not isinstance(limits, dict) or "max_duration_fraction_of_run" not in limits:
        raise ValueError(f"{path.name}: limits.max_duration_fraction_of_run: missing")
    cap = _valued(limits["max_duration_fraction_of_run"], "-", f"{path.name}: limits.max_duration_fraction_of_run").value
    if not 0 < cap <= 1:
        raise ValueError(f"{path.name}: limits.max_duration_fraction_of_run must be in (0, 1], got {cap}")
    return FaultConfig(ranges=ranges, max_fraction_of_run=cap, **baselines)


def load_dev_seed() -> int:
    """config/eval.yaml: the development seed detectors are tuned on (D40). The file holds nothing else."""
    path = config_dir() / "eval.yaml"
    d = _read(path)
    if set(d) != {"dev_seed"} or isinstance(d["dev_seed"], bool) or not isinstance(d["dev_seed"], int):
        raise ValueError(f"{path}: expected exactly one integer key, dev_seed")
    return d["dev_seed"]


def load_health_settings() -> dict[str, Valued]:
    """config/health.yaml: settings of the Health screen that are not detector thresholds -> {"cleaning_cost_rs": Valued}."""
    path = config_dir() / "health.yaml"
    d = _read(path)
    _provenance(d.get("provenance"), f"{path.name}: provenance")
    if "cleaning_cost_rs" not in d:
        raise ValueError(f"{path.name}: cleaning_cost_rs: missing")
    cost = _valued(d["cleaning_cost_rs"], "₹", f"{path.name}: cleaning_cost_rs")
    if not 0 < cost.value < float("inf"):
        raise ValueError(f"{path.name}: cleaning_cost_rs must be positive, got {cost.value}")
    return {"cleaning_cost_rs": cost}


def load_costs() -> dict[str, Valued]:
    """config/costs.yaml: equipment cost estimates quoted in the write-up, read by no model ->
    {"sensing_kit_installed_low_rs", "sensing_kit_installed_high_rs"}, each a tagged Valued in ₹. ValueError when one is
    missing, untagged, not positive and finite, or the range is not in order."""
    path = config_dir() / "costs.yaml"
    d = _read(path)
    _provenance(d.get("provenance"), f"{path.name}: provenance")
    out: dict[str, Valued] = {}
    for key in ("sensing_kit_installed_low_rs", "sensing_kit_installed_high_rs"):
        if key not in d:
            raise ValueError(f"{path.name}: {key}: missing")
        out[key] = _valued(d[key], "₹", f"{path.name}: {key}")
    if not 0 < out["sensing_kit_installed_low_rs"].value <= out["sensing_kit_installed_high_rs"].value < float("inf"):
        raise ValueError(f"{path.name}: the kit cost range must satisfy 0 < low <= high, both finite")
    return out


def load_pinch_settings() -> dict[str, Valued]:
    """config/pinch.yaml: the effluent target temperature and the published fuel-intensity range of the Recipe & Pinch
    screen, each a tagged Valued. ValueError when one is missing or the range is not in order."""
    path = config_dir() / "pinch.yaml"
    d = _read(path)
    _provenance(d.get("provenance"), f"{path.name}: provenance")
    out: dict[str, Valued] = {}
    for key, unit in (("effluent_target_temp_c", "°C"), ("fuel_intensity_low_mj_per_kg", "MJ/kg"),
                      ("fuel_intensity_high_mj_per_kg", "MJ/kg")):
        if key not in d:
            raise ValueError(f"{path.name}: {key}: missing")
        out[key] = _valued(d[key], unit, f"{path.name}: {key}")
    if not 0 < out["fuel_intensity_low_mj_per_kg"].value < out["fuel_intensity_high_mj_per_kg"].value:
        raise ValueError(f"{path.name}: the fuel-intensity range must satisfy 0 < low < high")
    return out


def load_evaluation_report() -> dict | None:
    """The committed final evaluation report (eval/reports/final_evaluation_d47.json, written by eval/run.py), or None if it
    does not exist. The 28 Nov report beside it (energy charge only) is superseded (D47) and kept for the record. $USHMA_EVAL_REPORT points tests elsewhere. It holds no seed (D40)."""
    env = os.environ.get("USHMA_EVAL_REPORT")
    path = Path(env) if env else Path(__file__).resolve().parents[2] / "eval" / "reports" / "final_evaluation_d47.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def load_evaluation_sensitivity() -> dict[str, dict | None]:
    """The D47 evaluation reports by case: "250" (the main report), "150", "350", "nofloor"; None where a file is missing."""
    reports = Path(__file__).resolve().parents[2] / "eval" / "reports"
    out: dict[str, dict | None] = {"250": load_evaluation_report()}
    for key, name in (("150", "cd150"), ("350", "cd350"), ("nofloor", "nofloor")):
        path = reports / f"final_evaluation_d47_{name}.json"
        out[key] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    return out


def load_eval_protocol() -> dict[str, Valued]:
    """config/eval_protocol.yaml: settings of the evaluation harness that are neither seeds nor detector thresholds
    -> {"meter_noise_pct": Valued} (relative sd of the metered daily fuel in the M&V part, D43). It holds no seed (D40)."""
    path = config_dir() / "eval_protocol.yaml"
    d = _read(path)
    _provenance(d.get("provenance"), f"{path.name}: provenance")
    if "meter_noise_pct" not in d:
        raise ValueError(f"{path.name}: meter_noise_pct: missing")
    noise = _valued(d["meter_noise_pct"], "%", f"{path.name}: meter_noise_pct")
    if not 0 <= noise.value < 100:
        raise ValueError(f"{path.name}: meter_noise_pct must be in [0, 100), got {noise.value}")
    return {"meter_noise_pct": noise}


# DetectorConfig fields that are fractions of something (unit "-"): they must lie in [0, 1]
_DETECTOR_FRACTIONS = ("hx_ramp_attainment_shortfall_frac", "batch_slip_min_displaced_energy_frac")

# DetectorConfig field -> (YAML section, YAML key, unit, may be zero)
_DETECTOR_NUMBERS: dict[str, tuple[str, str, str, bool]] = {
    "excess_air_o2_rise_pct": ("excess_air", "o2_rise_pct", "%", False),
    "excess_air_min_duration_min": ("excess_air", "min_duration_min", "min", False),
    "excess_air_debounce_gap_min": ("excess_air", "debounce_gap_min", "min", True),
    "condensate_return_drop_pct": ("condensate", "return_drop_pct", "%", False),
    "condensate_min_duration_min": ("condensate", "min_duration_min", "min", False),
    "condensate_debounce_gap_min": ("condensate", "debounce_gap_min", "min", True),
    "hx_ramp_attainment_shortfall_frac": ("hx_fouling", "ramp_attainment_shortfall_frac", "-", False),
    "hx_min_duration_min": ("hx_fouling", "min_duration_min", "min", False),
    "hx_debounce_gap_min": ("hx_fouling", "debounce_gap_min", "min", True),
    "batch_slip_min_reference_days": ("batch_slip", "min_reference_days", "days", False),
    "batch_slip_min_displaced_energy_frac": ("batch_slip", "min_displaced_energy_frac", "-", False),
    "batch_slip_min_centroid_lag_min": ("batch_slip", "min_centroid_lag_min", "min", False),
    "batch_slip_hx_guard_days": ("batch_slip", "hx_guard_days", "days", True),
    "fouling_min_history_days": ("fouling", "min_history_days", "days", False),
    "fouling_min_segment_days": ("fouling", "min_segment_days", "days", False),
    "fouling_cleaning_drop_c": ("fouling", "cleaning_drop_c", "°C", False),
    "fouling_min_trend_c_per_day": ("fouling", "min_trend_c_per_day", "°C/day", False),
    "fouling_bin_min": ("fouling", "bin_min", "min", False),
    "fouling_onset_step_min": ("fouling", "onset_step_min", "min", False),
    "fouling_min_ramp_days": ("fouling", "min_ramp_days", "days", False),
    "stack_rise_c_per_efficiency_pp": ("fouling", "stack_rise_c_per_efficiency_pp", "°C per efficiency point", False),
}


def load_detector_config() -> DetectorConfig:
    """Load config/detectors.yaml: detection thresholds, minimum durations, de-bounce gaps and the SPEC §7 stack-rise
    coefficient. Every number must be tagged; a threshold must be positive (a gap may be zero); a fraction must not exceed 1."""
    path = config_dir() / "detectors.yaml"
    d = _read(path)
    inputs: dict[str, Valued] = {}
    for name, (section, key, unit, may_be_zero) in _DETECTOR_NUMBERS.items():
        where = f"{path.name}: {section}.{key}"
        if section not in d or not isinstance(d[section], dict) or key not in d[section]:
            raise ValueError(f"{where}: missing")
        v = _valued(d[section][key], unit, where)
        if v.value != v.value or v.value in (float("inf"), float("-inf")) or v.value < 0 or (v.value == 0 and not may_be_zero):
            raise ValueError(f"{where}: must be {'non-negative' if may_be_zero else 'positive'} and finite, got {v.value}")
        if name in _DETECTOR_FRACTIONS and v.value > 1:
            raise ValueError(f"{where}: a fraction must be in [0, 1], got {v.value}")
        inputs[name] = v
    return DetectorConfig(inputs=inputs, **{name: v.value for name, v in inputs.items()})
