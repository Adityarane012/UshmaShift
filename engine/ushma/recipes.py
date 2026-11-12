"""E1 Recipe-to-Heat Compiler (SPEC §5).

Only the water-only bath heat exists so far — enough for the SPEC §9 sanity row.
The full compiler (machine mass, fabric, hold losses, 15-min slots, eligible vs
boiler-only split, effluent slots) is the next build step.
"""
from __future__ import annotations

from ushma.units import CP_WATER_MJ_PER_T_K


def liquor_t(kg_fabric: float, liquor_ratio: float) -> float:
    """m_liquor_t = kg_fabric × liquor_ratio / 1000   [t water]  (SPEC §5)."""
    return kg_fabric * liquor_ratio / 1000


def bath_heat_water_only_gj(kg_fabric: float, liquor_ratio: float,
                            fill_temp_c: float, target_temp_c: float) -> float:
    """Q = m_liquor_t × 4.186 × (T_target − T_fill) / 1000   [GJ]  (SPEC §5, water-only sanity case).

    No machine mass, no fabric, no hold losses.
    """
    if target_temp_c < fill_temp_c:
        raise ValueError(f"target {target_temp_c} °C is below fill {fill_temp_c} °C")
    return liquor_t(kg_fabric, liquor_ratio) * CP_WATER_MJ_PER_T_K * (target_temp_c - fill_temp_c) / 1000
