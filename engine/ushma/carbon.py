"""Scope 1 (fuel) + Scope 2 (grid, location-based) carbon (SPEC §2, §3; factors D7).

Location-based only: moving load in time does not change these numbers (D4).

Inputs must be finite and non-negative (zero is allowed); anything else raises ValueError rather than
returning a silent wrong number.
"""
from __future__ import annotations

import math


def _require_non_negative_finite(name: str, value: float) -> None:
    """Raise ValueError unless value is a finite number >= 0 (zero allowed)."""
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value}")
    if value < 0:
        raise ValueError(f"{name} must not be negative, got {value}")


def co2_fuel_t_per_gj_useful(fuel_ef_t_per_gj: float, eff: float) -> float:
    """Coal CO2 per useful GJ (SPEC §2, D7).

    Equation: co2_coal_t_per_gj_useful = fuel_ef_t_per_gj / (η_boiler × η_distribution)
    Units: fuel_ef_t_per_gj [tCO₂/GJ fuel]; eff = η_boiler × η_distribution, a fraction in (0, 1];
    result [tCO₂/GJ useful].
    Raises ValueError if the emission factor is negative or non-finite, or eff is outside (0, 1].
    """
    _require_non_negative_finite("fuel emission factor (t CO2 per GJ)", fuel_ef_t_per_gj)
    if not 0 < eff <= 1:
        raise ValueError(f"eff must be in (0, 1], got {eff}")
    return fuel_ef_t_per_gj / eff


def co2_t_per_day(fuel_gj_per_day: float, fuel_ef_t_per_gj: float,
                  grid_kwh_per_day: float, grid_ef_t_per_mwh: float) -> float:
    """Daily CO2, Scope 1 + Scope 2, location-based (SPEC §2, D4, D7).

    Equation: co2_t_per_day = fuel_gj_per_day × fuel_ef_t_per_gj + grid_kwh_per_day × grid_ef_t_per_mwh / 1000
    Units: fuel_gj_per_day [GJ/day]; fuel_ef_t_per_gj [tCO₂/GJ]; grid_kwh_per_day [kWh/day];
    grid_ef_t_per_mwh [tCO₂/MWh] (÷1000 converts kWh to MWh); result [tCO₂/day].
    Raises ValueError if any input is negative or non-finite (zero is allowed).
    """
    _require_non_negative_finite("fuel use (GJ per day)", fuel_gj_per_day)
    _require_non_negative_finite("fuel emission factor (t CO2 per GJ)", fuel_ef_t_per_gj)
    _require_non_negative_finite("grid electricity (kWh per day)", grid_kwh_per_day)
    _require_non_negative_finite("grid emission factor (t CO2 per MWh)", grid_ef_t_per_mwh)
    return fuel_gj_per_day * fuel_ef_t_per_gj + grid_kwh_per_day * grid_ef_t_per_mwh / 1000


def co2_kg_per_kg_fabric(co2_t_per_day_value: float, fabric_t_per_day: float) -> float:
    """Carbon intensity per kg of fabric (SPEC §2).

    Equation: co2_kg_per_kg_fabric = co2_t_per_day / fabric_t_per_day   (t/t = kg/kg)
    Units: co2_t_per_day_value [tCO₂/day]; fabric_t_per_day [t fabric/day]; result [kgCO₂/kg fabric].
    Raises ValueError if the CO2 total is negative or non-finite, or the fabric tonnage is not a
    finite number > 0 (a plant with no throughput has no intensity).
    """
    _require_non_negative_finite("CO2 total (t per day)", co2_t_per_day_value)
    if not math.isfinite(fabric_t_per_day) or fabric_t_per_day <= 0:
        raise ValueError(f"fabric_t_per_day must be a finite number above zero, got {fabric_t_per_day}")
    return co2_t_per_day_value / fabric_t_per_day
