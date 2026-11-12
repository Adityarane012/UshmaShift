"""Load config/*.yaml into frozen dataclasses. The ONLY module that reads YAML.

Config directory: $USHMA_CONFIG_DIR if set, else <repo>/config.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from ushma.types import Machine, Plant, Recipe, RecipeStep, Tariff, TariffWindow, Valued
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
    "hp_share_of_remaining_low": ("stage3_heat_pump", "share_of_remaining_low", "fraction"),
    "hp_kw_th_max": ("stage3_heat_pump", "hp_kw_th_max", "kW_th"),
    "tank_m3": ("stage3_heat_pump", "tank_m3", "m³"),
    "tank_delta_t_k": ("stage3_heat_pump", "tank_delta_t_k", "K"),
    "tank_loss_per_day": ("stage3_heat_pump", "tank_loss_per_day", "fraction/day"),
    "pv_rs_per_kwh": ("stage3_heat_pump", "pv_rs_per_kwh", "₹/kWh"),
    "payback_target_years": ("planner", "payback_target_years", "years"),
    "plant_kwh_per_kg_fabric": ("electricity", "plant_kwh_per_kg_fabric", "kWh/kg"),
    "contract_kva": ("electricity", "contract_kva", "kVA"),
    "pf": ("electricity", "pf", "-"),
    "md_interval_min": ("electricity", "md_interval_min", "min"),
    "grid_ef_t_per_mwh": ("emission_factors", "grid_t_per_mwh", "tCO₂/MWh"),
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

    numbers = {f: (int(v.value) if f in _INT_FIELDS else v.value) for f, v in inputs.items()}
    return Plant(
        id=d["id"], name=d["name"], cluster=d["cluster"], tariff_id=d["tariff_id"],
        provenance=d["provenance"],
        fuel_type=fuel_type,
        hp_run_window=d["stage3_heat_pump"]["run_window"],
        machines=tuple(Machine(**m) for m in d.get("machines", [])),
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
    return Tariff(
        id=d["id"], billing_basis=d["billing_basis"],
        energy_rs_per_kvah=float(d["energy_rs_per_kvah"]),
        windows=windows, multipliers=multipliers,
        demand_rs_per_kva_month=None if demand is None else float(demand),
        provenance=d["provenance"], verified=bool(d["verified"]),
    )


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


def load_golden_sanity_case() -> dict[str, Any]:
    """The water-only recipe case of SPEC §9 (config/recipes.yaml → golden_sanity_case). Test data."""
    return _read(config_dir() / "recipes.yaml")["golden_sanity_case"]
