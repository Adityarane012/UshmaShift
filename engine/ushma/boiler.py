"""Boiler heat: what a GJ from coal costs (SPEC §2).

E2 (indirect efficiency, waste events — SPEC §7) will be added here later.
"""
from __future__ import annotations

from ushma.units import gcv_mj_per_kg


def coal_rs_per_gj_fuel(coal_rs_per_kg: float, gcv_kcal_per_kg: float) -> float:
    """coal_rs_per_gj_fuel = coal_rs_per_kg / gcv_mj_per_kg × 1000   [₹/GJ fuel]  (SPEC §2)."""
    return coal_rs_per_kg / gcv_mj_per_kg(gcv_kcal_per_kg) * 1000


def coal_rs_per_gj_useful(coal_rs_per_kg: float, gcv_kcal_per_kg: float, eff: float) -> float:
    """coal_rs_per_gj_useful = coal_rs_per_gj_fuel / (η_boiler × η_distribution)   [₹/GJ useful]  (SPEC §2).

    eff is the combined boiler × distribution efficiency, as a fraction.
    """
    if not 0 < eff <= 1:
        raise ValueError(f"eff must be in (0, 1], got {eff}")
    return coal_rs_per_gj_fuel(coal_rs_per_kg, gcv_kcal_per_kg) / eff


def coal_t_per_day(fuel_gj_per_day: float, gcv_kcal_per_kg: float) -> float:
    """coal_t_per_day = fuel_gj_per_day / gcv_mj_per_kg   [t/day]  (GJ ÷ MJ/kg = t)."""
    return fuel_gj_per_day / gcv_mj_per_kg(gcv_kcal_per_kg)
