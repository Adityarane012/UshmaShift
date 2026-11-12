"""Hot-water tank: capacity, standing loss, state of charge, sizing (SPEC §4)."""
from __future__ import annotations

from ushma.units import KWH_TH_PER_M3_K, SLOTS_PER_DAY


def capacity_kwh_th(volume_m3: float, delta_t_k: float) -> float:
    """capacity_kwh_th = volume_m3 × 1.163 × ΔT_usable_K   [kWh_th]  (SPEC §4)."""
    return volume_m3 * KWH_TH_PER_M3_K * delta_t_k


def loss_per_slot(loss_per_day: float, slots_per_day: int = SLOTS_PER_DAY) -> float:
    """loss_per_slot = 1 − (1 − loss_per_day)^(1/slots_per_day)   [fraction]  (SPEC §4)."""
    if not 0 <= loss_per_day < 1:
        raise ValueError(f"loss_per_day must be in [0, 1), got {loss_per_day}")
    return 1 - (1 - loss_per_day) ** (1 / slots_per_day)


def next_soc_kwh_th(soc_kwh_th: float, charge_kwh_th: float, discharge_kwh_th: float,
                    loss_frac_per_slot: float) -> float:
    """soc[t+1] = soc[t] × (1 − loss_per_slot) + charge[t] − discharge[t]   [kWh_th]  (SPEC §4)."""
    return soc_kwh_th * (1 - loss_frac_per_slot) + charge_kwh_th - discharge_kwh_th


def tank_m3_for(hp_heat_kwh_th_per_day: float, hp_run_h: float, delta_t_k: float) -> float:
    """tank_m3 = hp_heat_kwh_th × (24 − hp_run_h)/24 / (1.163 × ΔT)   [m³]  (SPEC §4).

    Sizing rule: the tank holds the share of a day's heat-pump heat used outside its run hours.
    """
    if not 0 < hp_run_h <= 24:
        raise ValueError(f"hp_run_h must be in (0, 24], got {hp_run_h}")
    return hp_heat_kwh_th_per_day * (24 - hp_run_h) / 24 / (KWH_TH_PER_M3_K * delta_t_k)
