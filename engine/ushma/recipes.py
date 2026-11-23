"""E1 Recipe-to-Heat Compiler (SPEC §5, D17).

A batch plan becomes, per 15-minute slot: heat the heat pump may serve (eligible),
heat only the boiler can serve (boiler_only), the same heat split into chart bands,
and the hot baths drained to effluent.

Timeline of one bath:  fill (instant) → ramp to target → hold → drain → changeover.
Recipes and throughput are inputs, never changed here (invariant 3).

Simplifications, all stated in SPEC §5:
- Each bath heats liquor, machine steel and fabric from the fill temperature. In reality steel and
  fabric start warmer after a hot bath, so this slightly overstates heat.
- Heat loss is counted during the hold only, at the hold temperature.
- Heat-pump heat is credited up to max_preheat_temp_c (80 °C), a fixed approach below the 90 °C tank (D26).
"""
from __future__ import annotations

import math
from typing import Mapping, Sequence

from ushma.types import (Band, Batch, BatchHeat, CompiledDay, DemandSlot, EffluentSlot, Machine,
                         Plant, Recipe, RecipeStep, StepHeat)
from ushma.units import CP_WATER_MJ_PER_T_K, MINUTES_PER_DAY, MJ_PER_KWH, SLOTS_PER_DAY

BAND_LOW_MAX_C = 60.0
"""Chart band edge (SPEC §5): low ≤ 60 °C < mid ≤ heat-pump limit < high."""


def _require_finite(name: str, value: float) -> None:
    """Raise ValueError if value is NaN or infinite: NaN slips past every comparison and becomes a silent wrong number."""
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value}")


def liquor_t(kg_fabric: float, liquor_ratio: float) -> float:
    """m_liquor_t = kg_fabric × liquor_ratio / 1000   [t water]  (SPEC §5).

    kg_fabric [kg] must be finite and not negative; liquor_ratio [kg water per kg fabric] finite and positive.
    Raises ValueError otherwise.
    """
    _require_finite("kg_fabric", kg_fabric)
    _require_finite("liquor_ratio", liquor_ratio)
    if kg_fabric < 0:
        raise ValueError(f"kg_fabric must not be negative, got {kg_fabric}")
    if liquor_ratio <= 0:
        raise ValueError(f"liquor_ratio must be positive, got {liquor_ratio}")
    return kg_fabric * liquor_ratio / 1000


def bath_heat_water_only_gj(kg_fabric: float, liquor_ratio: float,
                            fill_temp_c: float, target_temp_c: float) -> float:
    """Q = m_liquor_t × 4.186 × (T_target − T_fill) / 1000   [GJ]  (SPEC §5, water-only sanity case).

    No machine mass, no fabric, no hold losses. kg_fabric [kg], liquor_ratio [kg/kg], temperatures [°C].
    Raises ValueError for non-finite or non-physical arguments, or a target below the fill.
    """
    _require_finite("fill_temp_c", fill_temp_c)
    _require_finite("target_temp_c", target_temp_c)
    if target_temp_c < fill_temp_c:
        raise ValueError(f"target {target_temp_c} °C is below fill {fill_temp_c} °C")
    return liquor_t(kg_fabric, liquor_ratio) * CP_WATER_MJ_PER_T_K * (target_temp_c - fill_temp_c) / 1000


def heat_capacity_mj_per_k(kg_fabric: float, machine: Machine,
                           cp_steel_kj_per_kg_k: float, cp_fabric_kj_per_kg_k: float) -> float:
    """C = m_liquor_t × 4.186 + m_machine_t × cp_steel + m_fabric_t × cp_fabric   [MJ/K]  (SPEC §5).

    kJ/(kg·K) equals MJ/(t·K), so masses in tonnes give MJ/K directly.
    Raises ValueError for a non-finite or negative machine steel mass_kg [kg] (it would remove heat).
    """
    _require_finite("machine mass_kg", machine.mass_kg)
    if machine.mass_kg < 0:
        raise ValueError(f"machine {machine.id!r}: mass_kg must not be negative, got {machine.mass_kg}")
    return (liquor_t(kg_fabric, machine.liquor_ratio) * CP_WATER_MJ_PER_T_K
            + machine.mass_kg / 1000 * cp_steel_kj_per_kg_k
            + kg_fabric / 1000 * cp_fabric_kj_per_kg_k)


def band_of(target_temp_c: float, hp_max_delivery_temp_c: float) -> Band:
    """Chart band by bath target (SPEC §5): low ≤ 60 °C, mid ≤ heat-pump limit, high above it   [°C].

    Raises ValueError for a NaN or infinite temperature: it belongs to no band.
    """
    _require_finite("target_temp_c", target_temp_c)
    _require_finite("hp_max_delivery_temp_c", hp_max_delivery_temp_c)
    if target_temp_c <= BAND_LOW_MAX_C:
        return "low"
    return "mid" if target_temp_c <= hp_max_delivery_temp_c else "high"


def effective_ramp_c_per_min(step: RecipeStep, machine: Machine) -> float:
    """The recipe's ramp, limited to what the machine can do   [°C/min]."""
    return min(step.ramp_c_per_min, machine.max_ramp_c_per_min)


def heat_minutes(step: RecipeStep, machine: Machine) -> float:
    """heating time = (T_target − T_fill) / ramp   [min]  (SPEC §5). Zero when there is nothing to heat."""
    rise = step.target_temp_c - step.fill_temp_c
    if rise < 0:
        raise ValueError(f"step {step.name!r}: target {step.target_temp_c} °C is below fill {step.fill_temp_c} °C")
    if rise == 0:
        return 0.0
    ramp = effective_ramp_c_per_min(step, machine)
    if ramp <= 0:
        raise ValueError(f"step {step.name!r}: needs heating but has ramp {ramp} °C/min")
    return rise / ramp


def batch_duration_min(recipe: Recipe, machine: Machine, changeover_min: float) -> float:
    """Machine occupancy for one batch = Σ (ramp + hold + changeover) over its baths   [min]."""
    return sum(heat_minutes(s, machine) + s.hold_min + changeover_min for s in recipe.steps)


def compile_batch(batch: Batch, machine: Machine, recipe: Recipe, plant: Plant) -> BatchHeat:
    """Heat for every bath of one batch (SPEC §5, D17).

        Q_heat  = C × (T_target − T_fill)                      C from heat_capacity_mj_per_k
        Q_loss  = UA × (T_target − T_ambient) × hold time      never negative
        eligible share of Q_heat = (min(T_target, T_preheat) − T_fill) / (T_target − T_fill), within [0, 1]
        Q_loss is eligible if T_target ≤ T_preheat, else boiler-only
        T_preheat = max_preheat_temp_c (80 °C, D26): what a 90 °C tank can deliver into a bath

    All heat in kWh_th. Raises ValueError for a batch the machine cannot run, or for a
    non-finite kg_fabric, ambient temperature or step temperature, ramp or hold time.
    """
    if not math.isfinite(batch.kg_fabric):
        raise ValueError(f"batch {batch.id!r}: kg_fabric must be finite, got {batch.kg_fabric}")
    if batch.kg_fabric <= 0:
        raise ValueError(f"batch {batch.id!r}: kg_fabric must be positive, got {batch.kg_fabric}")
    if batch.kg_fabric > machine.capacity_kg:
        raise ValueError(f"batch {batch.id!r}: {batch.kg_fabric} kg exceeds machine {machine.id!r} "
                         f"capacity {machine.capacity_kg} kg")
    if machine.recipe_ids and recipe.id not in machine.recipe_ids:
        raise ValueError(f"batch {batch.id!r}: machine {machine.id!r} ({machine.type}) cannot run recipe {recipe.id!r}")
    if not 0 <= batch.planned_start_min < MINUTES_PER_DAY:
        raise ValueError(f"batch {batch.id!r}: planned_start_min {batch.planned_start_min} is outside the day")

    for name, value in (("ambient_temp_c", plant.ambient_temp_c), ("max_preheat_temp_c", plant.max_preheat_temp_c),
                        ("machine ua_kw_per_k", machine.ua_kw_per_k)):
        _require_finite(name, value)

    limit_c = plant.max_preheat_temp_c
    capacity_mj_per_k = heat_capacity_mj_per_k(batch.kg_fabric, machine,
                                               plant.cp_steel_kj_per_kg_k, plant.cp_fabric_kj_per_kg_k)
    liquor_m3 = liquor_t(batch.kg_fabric, machine.liquor_ratio)    # 1 t water ≈ 1 m³

    steps: list[StepHeat] = []
    clock = float(batch.planned_start_min)
    for step in sorted(recipe.steps, key=lambda s: s.seq):
        for name, value in (("fill_temp_c", step.fill_temp_c), ("target_temp_c", step.target_temp_c),
                            ("ramp_c_per_min", step.ramp_c_per_min), ("hold_min", step.hold_min),
                            ("drain_temp_c", step.drain_temp_c)):
            if not math.isfinite(value):
                raise ValueError(f"batch {batch.id!r}, step {step.name!r}: {name} must be finite, got {value}")
        if step.hold_min < 0:
            raise ValueError(f"batch {batch.id!r}, step {step.name!r}: negative hold time")
        rise_k = step.target_temp_c - step.fill_temp_c
        ramp_min = heat_minutes(step, machine)
        heating_kwh = capacity_mj_per_k * rise_k / MJ_PER_KWH

        eligible_rise_k = min(max(min(step.target_temp_c, limit_c) - step.fill_temp_c, 0.0), rise_k)
        eligible_heating_kwh = heating_kwh * (eligible_rise_k / rise_k) if rise_k > 0 else 0.0

        loss_kw = machine.ua_kw_per_k * max(step.target_temp_c - plant.ambient_temp_c, 0.0)
        hold_loss_kwh = loss_kw * step.hold_min / 60
        hold_eligible = step.target_temp_c <= limit_c

        eligible_kwh = eligible_heating_kwh + (hold_loss_kwh if hold_eligible else 0.0)
        steps.append(StepHeat(
            batch_id=batch.id, seq=step.seq, name=step.name,
            band=band_of(step.target_temp_c, plant.hp_max_delivery_temp_c),
            heat_start_min=clock, heat_min=ramp_min, hold_min=step.hold_min,
            drain_min=clock + ramp_min + step.hold_min,
            heating_kwh_th=heating_kwh, hold_loss_kwh_th=hold_loss_kwh,
            eligible_heating_kwh_th=eligible_heating_kwh, eligible_kwh_th=eligible_kwh,
            boiler_only_kwh_th=heating_kwh + hold_loss_kwh - eligible_kwh,
            liquor_m3=liquor_m3, drain_temp_c=step.drain_temp_c,
            ramp_clamped=rise_k > 0 and step.ramp_c_per_min > machine.max_ramp_c_per_min,
        ))
        clock += ramp_min + step.hold_min + plant.step_changeover_min

    if clock - batch.planned_start_min > MINUTES_PER_DAY:
        raise ValueError(f"batch {batch.id!r}: runs {clock - batch.planned_start_min:.0f} min, longer than a day")
    return BatchHeat(
        batch_id=batch.id, machine_id=batch.machine_id, recipe_id=recipe.id, kg_fabric=batch.kg_fabric,
        start_min=float(batch.planned_start_min), end_min=clock, steps=tuple(steps),
        wraps_midnight=clock > MINUTES_PER_DAY,
    )


def _spread(vector: list[float], start_min: float, end_min: float, kwh: float, slots_per_day: int) -> None:
    """Add kwh to slot totals at constant power over [start_min, end_min); slots wrap past midnight."""
    if kwh == 0:
        return
    duration = end_min - start_min
    if duration <= 0:
        raise ValueError("heat with no duration cannot be placed in time")
    slot_min = MINUTES_PER_DAY / slots_per_day
    index = int(start_min // slot_min)
    while index * slot_min < end_min:
        overlap = min(end_min, (index + 1) * slot_min) - max(start_min, index * slot_min)
        if overlap > 0:
            vector[index % slots_per_day] += kwh * overlap / duration
        index += 1


def _overlap_cyclic(a: BatchHeat, b: BatchHeat) -> bool:
    """True if two occupancy intervals overlap on the cyclic day."""
    return any(a.start_min < b.end_min + shift and b.start_min + shift < a.end_min
               for shift in (-MINUTES_PER_DAY, 0, MINUTES_PER_DAY))


def compile_day(batches: Sequence[Batch], plant: Plant, recipes: Mapping[str, Recipe],
                slots_per_day: int = SLOTS_PER_DAY) -> CompiledDay:
    """Compile a day's batches into slot demand and effluent (SPEC §5, D17).

    Heat is placed at constant power: the ramp's eligible part while the bath is below the
    preheat limit, its boiler-only part after, hold loss across the hold. A batch running past
    24:00 wraps to the start of the same cyclic day, matching the dispatcher's soc_0 = soc_96.

    Raises ValueError (naming the batch) for unknown machines or recipes, duplicate ids,
    loads the machine cannot take, and two batches on one machine at the same time, and for
    slots_per_day below 1.
    """
    if slots_per_day < 1:
        raise ValueError(f"slots_per_day must be at least 1, got {slots_per_day}")
    machines = {m.id: m for m in plant.machines}

    compiled: list[BatchHeat] = []
    seen: set[str] = set()
    for batch in batches:
        if batch.id in seen:
            raise ValueError(f"duplicate batch id {batch.id!r}")
        seen.add(batch.id)
        if batch.machine_id not in machines:
            raise ValueError(f"batch {batch.id!r}: unknown machine {batch.machine_id!r}")
        if batch.recipe_id not in recipes:
            raise ValueError(f"batch {batch.id!r}: unknown recipe {batch.recipe_id!r}")
        compiled.append(compile_batch(batch, machines[batch.machine_id], recipes[batch.recipe_id], plant))

    by_machine: dict[str, list[BatchHeat]] = {}
    for bh in compiled:
        for other in by_machine.setdefault(bh.machine_id, []):
            if _overlap_cyclic(bh, other):
                raise ValueError(f"batches {other.batch_id!r} and {bh.batch_id!r} overlap on machine {bh.machine_id!r}")
        by_machine[bh.machine_id].append(bh)

    eligible = [0.0] * slots_per_day
    boiler_only = [0.0] * slots_per_day
    bands: dict[str, list[float]] = {b: [0.0] * slots_per_day for b in ("low", "mid", "high")}
    effluent: list[EffluentSlot] = []
    warnings: list[str] = []
    slot_min = MINUTES_PER_DAY / slots_per_day

    for bh in compiled:
        recipe_steps = {s.seq: s for s in recipes[bh.recipe_id].steps}
        for st in bh.steps:
            spec = recipe_steps[st.seq]
            heat_end = st.heat_start_min + st.heat_min
            if st.heating_kwh_th > 0:
                eligible_heating = st.eligible_heating_kwh_th
                boiler_heating = st.heating_kwh_th - eligible_heating
                # the bath crosses the preheat limit this far into the ramp
                cross = st.heat_start_min + st.heat_min * (eligible_heating / st.heating_kwh_th)
                if eligible_heating > 0:
                    _spread(eligible, st.heat_start_min, cross, eligible_heating, slots_per_day)
                if boiler_heating > 0:
                    _spread(boiler_only, cross, heat_end, boiler_heating, slots_per_day)
                _spread(bands[st.band], st.heat_start_min, heat_end, st.heating_kwh_th, slots_per_day)
            if st.hold_loss_kwh_th > 0:
                hold_is_eligible = st.eligible_kwh_th - st.eligible_heating_kwh_th > 0
                _spread(eligible if hold_is_eligible else boiler_only, heat_end, st.drain_min,
                        st.hold_loss_kwh_th, slots_per_day)
                _spread(bands[st.band], heat_end, st.drain_min, st.hold_loss_kwh_th, slots_per_day)
            effluent.append(EffluentSlot(
                slot=int(st.drain_min // slot_min) % slots_per_day,
                temp_c=st.drain_temp_c, volume_m3=st.liquor_m3,
                batch_id=bh.batch_id, step_name=st.name,
            ))
            if st.ramp_clamped:
                warnings.append(
                    f"batch {bh.batch_id}, {st.name}: recipe ramp {spec.ramp_c_per_min:g} °C/min exceeds machine "
                    f"{bh.machine_id} limit; heating takes {st.heat_min:.0f} min instead")
        if bh.wraps_midnight:
            warnings.append(f"batch {bh.batch_id} runs past 24:00; its late heat is counted at the start of the day")

    slots = tuple(DemandSlot(slot=i, eligible_kwh_th=eligible[i], boiler_only_kwh_th=boiler_only[i],
                             low_kwh_th=bands["low"][i], mid_kwh_th=bands["mid"][i], high_kwh_th=bands["high"][i])
                  for i in range(slots_per_day))
    return CompiledDay(slots=slots, effluent=tuple(effluent), batches=tuple(compiled), warnings=tuple(warnings))
