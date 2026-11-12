"""Heat pump: COP and the cost of a useful GJ (SPEC §3).

The heat pump serves water at ≤ 90 °C only (invariant 4, D5).
"""
from __future__ import annotations

from ushma.units import KWH_PER_GJ

_KELVIN = 273.15


def cop_carnot(t_source_c: float, t_sink_c: float) -> float:
    """COP_carnot = T_sink_K / (T_sink_K − T_source_K)   [-]  (SPEC §3)."""
    if t_sink_c <= t_source_c:
        raise ValueError(f"sink ({t_sink_c} °C) must be hotter than source ({t_source_c} °C)")
    return (t_sink_c + _KELVIN) / (t_sink_c - t_source_c)


def cop(eta_carnot_fraction: float, t_source_c: float, t_sink_c: float, max_delivery_temp_c: float) -> float:
    """COP = η_hp × COP_carnot   [-]  (SPEC §3). Rejects delivery above max_delivery_temp_c (D5)."""
    if t_sink_c > max_delivery_temp_c:
        raise ValueError(f"heat pump delivery {t_sink_c} °C exceeds the {max_delivery_temp_c} °C limit (D5)")
    return eta_carnot_fraction * cop_carnot(t_source_c, t_sink_c)


def hp_elec_kwh_per_gj_useful(cop_value: float, tank_loss_per_day: float = 0.0) -> float:
    """kwh_e per GJ useful = 277.78 / COP × (1 + tank_loss)   [kWh_e/GJ]  (SPEC §3)."""
    if cop_value <= 0:
        raise ValueError(f"COP must be positive, got {cop_value}")
    return KWH_PER_GJ / cop_value * (1 + tank_loss_per_day)


def hp_rs_per_gj_useful(cop_value: float, tank_loss_per_day: float, price_rs_per_kwh: float) -> float:
    """hp_rs_per_gj_useful = 277.78 / COP × (1 + tank_loss) × price_rs_per_kwh   [₹/GJ useful]  (SPEC §3)."""
    return hp_elec_kwh_per_gj_useful(cop_value, tank_loss_per_day) * price_rs_per_kwh


def co2_hp_t_per_gj_useful(cop_value: float, grid_ef_t_per_mwh: float) -> float:
    """co2_hp_t_per_gj_useful = 277.78 / COP × grid_ef_t_per_mwh / 1000   [tCO₂/GJ useful]  (SPEC §3).

    Location-based: independent of the hour the heat pump runs (D4).
    """
    return hp_elec_kwh_per_gj_useful(cop_value) * grid_ef_t_per_mwh / 1000
