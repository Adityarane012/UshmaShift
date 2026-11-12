"""Physical constants and unit conversions (SPEC notation block).

These are physics, not plant data: prices, efficiencies, emission factors and
tariffs never live here — they come from config/. Values match
reference/golden.py digit for digit so the golden tests reproduce exactly.
"""
from __future__ import annotations

KJ_PER_KCAL = 4.1868
"""kJ per kcal."""

KWH_PER_GJ = 277.78
"""kWh per GJ (rounded as in the spec)."""

MJ_PER_KWH = 3.6
"""MJ per kWh."""

CP_WATER_MJ_PER_T_K = 4.186
"""Specific heat of water, MJ per tonne per kelvin."""

KWH_TH_PER_M3_K = 1.163
"""Heat to raise 1 m³ of water by 1 K, kWh_th."""

SLOTS_PER_DAY = 96
"""15-minute slots in a day (D10)."""

MINUTES_PER_DAY = 1440


def gcv_mj_per_kg(gcv_kcal_per_kg: float) -> float:
    """gcv_mj_per_kg = gcv_kcal_per_kg × 4.1868 / 1000   [MJ/kg]  (SPEC §2)."""
    return gcv_kcal_per_kg * KJ_PER_KCAL / 1000
