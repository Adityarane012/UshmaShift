"""Time-of-day electricity price (SPEC §1).

What the plant pays per kWh is the energy charge under time-of-day, plus a flat wheeling charge (D47).

Time-shifting changes rupees, never kWh (invariant 2, D4): this module prices
energy, it does not create or remove any.
"""
from __future__ import annotations

import dataclasses

from ushma.types import Tariff
from ushma.units import MINUTES_PER_DAY, SLOTS_PER_DAY

ANNUAL_AVERAGE = "annual_average"
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def price_rs_per_kwh(tariff: Tariff, window: str, pf: float, season: str = ANNUAL_AVERAGE) -> float:
    """price_rs_per_kwh = (energy_rs_per_kvah × multiplier(window) + wheeling_rs_per_kvah) / pf   [₹/kWh]  (SPEC §1, D47).

    The time-of-day multiplier applies to the energy charge only; wheeling is the same in every window.
    kVAh billing: kvah = kwh / pf, so a kWh costs more at a lower power factor.
    """
    if not 0 < pf <= 1:
        raise ValueError(f"pf must be in (0, 1], got {pf}")
    return (tariff.energy_rs_per_kvah * tariff.multipliers[season][window] + tariff.wheeling_rs_per_kvah) / pf


def md_slots(tariff: Tariff, slots_per_day: int = SLOTS_PER_DAY) -> tuple[bool, ...]:
    """True for each slot whose start counts for maximum demand: md_start_min <= start < md_end_min  (SPEC §1, D47)."""
    slot_min = MINUTES_PER_DAY // slots_per_day
    return tuple(tariff.md_start_min <= s * slot_min < tariff.md_end_min for s in range(slots_per_day))


def demand_rs_per_kva_day(tariff: Tariff) -> float:
    """demand_rs_per_kva_month / billing_days_per_month   [₹ per billed kVA per day]  (SPEC §1, D47).

    0 when the tariff has no demand charge.
    """
    if tariff.demand_rs_per_kva_month is None or not tariff.billing_days_per_month:
        return 0.0
    return tariff.demand_rs_per_kva_month / tariff.billing_days_per_month


def billing_floor_kva(tariff: Tariff, contract_kva: float) -> float:
    """billing_floor_frac × contract demand   [kVA]  (SPEC §1, D47). 0 when there is no demand charge."""
    return tariff.billing_floor_frac * contract_kva if demand_rs_per_kva_day(tariff) > 0 else 0.0


def energy_only(tariff: Tariff) -> Tariff:
    """The same tariff with only the energy charge: no wheeling, no demand charge.

    This is the view the golden values of SPEC §9 are stated in (the energy-only reference, D47). It is not what a plant pays.
    """
    return dataclasses.replace(tariff, wheeling_rs_per_kvah=0.0, demand_rs_per_kva_month=None)


def window_at(tariff: Tariff, minute_of_day: int) -> str:
    """Name of the tariff window containing a minute after midnight, [start, end)."""
    if not 0 <= minute_of_day < MINUTES_PER_DAY:
        raise ValueError(f"minute_of_day out of range: {minute_of_day}")
    for w in tariff.windows:
        if w.start_min <= minute_of_day < w.end_min:
            return w.name
    raise ValueError(f"tariff {tariff.id!r} has no window at minute {minute_of_day}")


def window_hours(tariff: Tariff, window: str) -> float:
    """Total hours per day in a named window   [h]."""
    minutes = sum(w.end_min - w.start_min for w in tariff.windows if w.name == window)
    if minutes == 0:
        raise ValueError(f"tariff {tariff.id!r} has no window named {window!r}")
    return minutes / 60


def slot_prices_rs_per_kwh(tariff: Tariff, pf: float, season: str = ANNUAL_AVERAGE,
                           slots_per_day: int = SLOTS_PER_DAY) -> tuple[float, ...]:
    """Price for each slot of the day, taken at the slot's start   [₹/kWh]  (SPEC §1, §8)."""
    slot_min = MINUTES_PER_DAY // slots_per_day
    return tuple(price_rs_per_kwh(tariff, window_at(tariff, s * slot_min), pf, season)
                 for s in range(slots_per_day))


def season_for_month(tariff: Tariff, month: int) -> str:
    """Season key whose 'mmm_mmm' name covers a calendar month (1–12), e.g. 11 -> 'oct_mar'.

    Falls back to 'annual_average' when the tariff has no seasonal table for that month.
    """
    if not 1 <= month <= 12:
        raise ValueError(f"month out of range: {month}")
    for season in tariff.multipliers:
        parts = season.split("_")
        if len(parts) == 2 and parts[0] in _MONTHS and parts[1] in _MONTHS:
            first, last = _MONTHS.index(parts[0]) + 1, _MONTHS.index(parts[1]) + 1
            covered = first <= month <= last if first <= last else (month >= first or month <= last)
            if covered:
                return season
    return ANNUAL_AVERAGE
