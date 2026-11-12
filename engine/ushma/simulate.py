"""SIM — process-house simulator. So far: the day generator (a seeded batch plan).

Boiler telemetry and fault injection come later (PLAN phase 6c). Randomness only through
an explicit seed; the same seed always gives the same plan.
"""
from __future__ import annotations

import math
import random
from typing import Mapping, Sequence

from ushma import recipes as recipes_mod
from ushma.types import Batch, BatchPlan, Plant, Recipe
from ushma.units import MINUTES_PER_DAY

START_STEP_MIN = 15
"""Batch start times fall on 15-minute marks."""

LOAD_RANGE = (0.8, 1.0)
"""A normal load is 80–100% of machine capacity."""

MIN_LOAD_FRAC = 0.3
"""No batch is planned below 30% of the smallest suitable machine, unless the fibre's whole target is smaller."""


def _fibre_targets_kg(plant: Plant) -> dict[str, int]:
    """Whole kilograms per fibre that sum exactly to the day's fabric."""
    total_kg = round(plant.fabric_t_per_day * 1000)
    targets = {fibre: int(share * total_kg) for fibre, share in sorted(plant.fibre_mix.items())}
    shortfall = total_kg - sum(targets.values())
    if targets and shortfall:
        targets[max(targets, key=lambda f: (plant.fibre_mix[f], f))] += shortfall
    return targets


def generate_batch_plan(plant: Plant, recipes: Mapping[str, Recipe], seed: int,
                        plan_id: str = "generated") -> BatchPlan:
    """A feasible day of batches for the plant: exact daily tonnage, exact fibre mix, no machine
    double-booked, every batch finished by 24:00, each recipe only on a machine type that can run it.

    Loads are 80–100% of capacity (the last one per fibre is trimmed to hit the target exactly);
    start times are spread over the 24 h on 15-minute marks. Raises ValueError when the fleet
    cannot process the day's fabric.
    """
    rng = random.Random(seed)
    machines = sorted(plant.machines, key=lambda m: m.id)
    busy_min = {m.id: 0 for m in machines}                       # occupancy rounded up to start marks
    loads: dict[str, list[tuple[str, float, int]]] = {m.id: [] for m in machines}   # recipe, kg, occupancy

    def occupancy(recipe_id: str, machine) -> int:
        minutes = recipes_mod.batch_duration_min(recipes[recipe_id], machine, plant.step_changeover_min)
        return math.ceil(minutes / START_STEP_MIN) * START_STEP_MIN        # round up to a start mark

    for fibre, target_kg in _fibre_targets_kg(plant).items():
        if target_kg <= 0:
            continue
        candidates = [m for m in machines
                      if any(r in recipes and recipes[r].fibre == fibre for r in m.recipe_ids)]
        if not candidates:
            raise ValueError(f"no machine can run a {fibre} recipe, but the plan needs {target_kg} kg of it")
        min_load_kg = MIN_LOAD_FRAC * min(m.capacity_kg for m in candidates)
        remaining = float(target_kg)
        while remaining > 0:
            placed = False
            order = candidates[:]
            rng.shuffle(order)
            for m in order:
                if remaining <= 0:
                    break
                recipe_id = rng.choice(sorted(r for r in m.recipe_ids if r in recipes and recipes[r].fibre == fibre))
                occ = occupancy(recipe_id, m)
                if busy_min[m.id] + occ > MINUTES_PER_DAY:
                    continue
                kg = min(remaining, round(m.capacity_kg * rng.uniform(*LOAD_RANGE) / 10) * 10)
                leftover = remaining - kg
                if 0 < leftover < min_load_kg:        # do not strand a tiny last batch
                    kg = remaining if remaining <= m.capacity_kg else remaining - min_load_kg
                loads[m.id].append((recipe_id, float(kg), occ))
                busy_min[m.id] += occ
                remaining -= kg
                placed = True
            if not placed:
                raise ValueError(f"cannot place the last {remaining:.0f} kg of {fibre}: "
                                 f"every suitable machine is busy for the whole day")

    batches: list[Batch] = []
    for m in machines:
        if not loads[m.id]:
            continue
        free_marks = (MINUTES_PER_DAY - busy_min[m.id]) // START_STEP_MIN
        offsets = sorted(rng.randint(0, free_marks) for _ in loads[m.id])   # idle marks before each batch
        elapsed = 0
        for (recipe_id, kg, occ), offset in zip(loads[m.id], offsets):
            batches.append(Batch(id="", machine_id=m.id, recipe_id=recipe_id, kg_fabric=kg,
                                 planned_start_min=offset * START_STEP_MIN + elapsed))
            elapsed += occ

    batches.sort(key=lambda b: (b.planned_start_min, b.machine_id))
    numbered = tuple(Batch(id=f"B{i:02d}", machine_id=b.machine_id, recipe_id=b.recipe_id,
                           kg_fabric=b.kg_fabric, planned_start_min=b.planned_start_min)
                     for i, b in enumerate(batches, start=1))
    return BatchPlan(id=plan_id, provenance="simulated", batches=numbered, seed=seed)


def delay_batches(batches: Sequence[Batch], batch_ids: Sequence[str], delay_min: int) -> tuple[Batch, ...]:
    """A disruption: the named batches start delay_min later; nothing else about them changes.

    A start pushed past 24:00 wraps into the same cyclic day. Whether the delayed plan is still
    workable (no two batches on one machine) is checked by recipes.compile_day, not here.
    """
    known = {b.id for b in batches}
    missing = [i for i in batch_ids if i not in known]
    if missing:
        raise ValueError(f"cannot delay unknown batch ids {missing}")
    if delay_min < 0:
        raise ValueError("delay_min must not be negative: the dispatcher never starts a batch early")
    moved = set(batch_ids)
    return tuple(
        Batch(id=b.id, machine_id=b.machine_id, recipe_id=b.recipe_id, kg_fabric=b.kg_fabric,
              planned_start_min=(b.planned_start_min + delay_min) % MINUTES_PER_DAY, flexible=b.flexible)
        if b.id in moved else b
        for b in batches)
