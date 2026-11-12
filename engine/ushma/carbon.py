"""Scope 1 (fuel) + Scope 2 (grid, location-based) carbon (SPEC §2, §3; factors D7).

Location-based only: moving load in time does not change these numbers (D4).
"""
from __future__ import annotations


def co2_fuel_t_per_gj_useful(fuel_ef_t_per_gj: float, eff: float) -> float:
    """co2_coal_t_per_gj_useful = fuel_ef_t_per_gj / (η_boiler × η_distribution)   [tCO₂/GJ useful]  (SPEC §2)."""
    if not 0 < eff <= 1:
        raise ValueError(f"eff must be in (0, 1], got {eff}")
    return fuel_ef_t_per_gj / eff


def co2_t_per_day(fuel_gj_per_day: float, fuel_ef_t_per_gj: float,
                  grid_kwh_per_day: float, grid_ef_t_per_mwh: float) -> float:
    """co2_t_per_day = fuel_gj × fuel_ef  +  grid_kwh × grid_ef / 1000   [tCO₂/day]  (Scope 1 + Scope 2)."""
    return fuel_gj_per_day * fuel_ef_t_per_gj + grid_kwh_per_day * grid_ef_t_per_mwh / 1000


def co2_kg_per_kg_fabric(co2_t_per_day_value: float, fabric_t_per_day: float) -> float:
    """co2_kg_per_kg_fabric = co2_t_per_day / fabric_t_per_day   [kgCO₂/kg fabric]  (t/t = kg/kg)."""
    return co2_t_per_day_value / fabric_t_per_day
