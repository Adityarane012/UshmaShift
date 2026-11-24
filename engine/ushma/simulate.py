"""SIM — process-house simulator: the day generator (a seeded batch plan) and boiler telemetry with
injected faults (SPEC §7a, PROJECT §8, D23, D40).

Randomness only through an explicit seed; the same seed always gives the same result.
Detector code (boiler.py, health.py) must never import this module (D40): the telemetry contract
lives in types.py (TELEMETRY_COLUMNS, the Fault dataclasses, SimulationRun) and in SPEC §7a.
"""
from __future__ import annotations

import math
import random
from dataclasses import replace
from typing import Mapping, Sequence

from ushma import config as config_mod
from ushma import recipes as recipes_mod
from ushma.types import (SAMPLE_INTERVAL_MIN, TELEMETRY_COLUMNS, Batch, BatchPlan, BatchSlipFault,
                         BoilerFoulingFault, CondensateDumpFault, ExcessAirFault, Fault, FaultConfig,
                         HxFoulingFault, Plant, Recipe, SimulationRun, SteamTrapFault)
from ushma.units import KWH_PER_GJ, MINUTES_PER_DAY, MJ_PER_KWH, gcv_mj_per_kg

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


# ------------------------------------------------------------------ boiler telemetry and fault injection



def fault_kind(fault: Fault) -> str:
    """The kind name of a fault: excess_air | condensate_dump | steam_trap | hx_fouling | boiler_fouling | batch_slip."""
    for cls, kind in ((ExcessAirFault, "excess_air"), (CondensateDumpFault, "condensate_dump"),
                      (SteamTrapFault, "steam_trap"), (HxFoulingFault, "hx_fouling"),
                      (BoilerFoulingFault, "boiler_fouling"), (BatchSlipFault, "batch_slip")):
        if isinstance(fault, cls):
            return kind
    raise ValueError(f"not a fault: {fault!r}")


def _is_int(x: object) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


_MAGNITUDE_FIELD = {"excess_air": "o2_rise_pct", "condensate_dump": "return_drop_pct", "steam_trap": "return_drop_pct",
                    "hx_fouling": "ramp_factor", "boiler_fouling": "stack_rise_c", "batch_slip": "delay_min"}


def _validate_faults(faults: Sequence[Fault], plant: Plant, plan: BatchPlan, total_min: int) -> None:
    machine_ids = {m.id for m in plant.machines}
    batch_ids = {b.id for b in plan.batches}
    for f in faults:
        kind = fault_kind(f)
        where = f"{kind} fault {f!r}"
        if not (_is_int(f.start_min) and _is_int(f.end_min)) or not 0 <= f.start_min < f.end_min <= total_min:
            raise ValueError(f"{where}: needs integer 0 <= start_min < end_min <= {total_min} (the run length in minutes)")
        field_name = _MAGNITUDE_FIELD[kind]
        value = getattr(f, field_name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{where}: {field_name} must be a finite number")
        if kind == "hx_fouling":
            if not 0 < value <= 1:
                raise ValueError(f"{where}: ramp_factor must be in (0, 1]")
            if f.machine_id not in machine_ids:
                raise ValueError(f"{where}: unknown machine {f.machine_id!r}")
        elif value < 0:
            raise ValueError(f"{where}: {field_name} must not be negative")
        if kind == "steam_trap" and f.mode not in ("open", "closed"):
            raise ValueError(f"{where}: mode must be 'open' or 'closed'")
        if kind == "batch_slip":
            if not _is_int(f.delay_min):
                raise ValueError(f"{where}: delay_min must be an integer number of minutes")
            missing = [i for i in f.batch_ids if i not in batch_ids]
            if missing:
                raise ValueError(f"{where}: unknown batch ids {missing}")


def _draw_faults(plan: BatchPlan, cfg: FaultConfig, seed: int, total_min: int, n_days: int) -> tuple[Fault, ...]:
    """Faults drawn from the config ranges with a seeded random.Random. Kinds are drawn in FAULT_KINDS
    order, so the same seed and config always give the same list.

    Duration cap (D42, 24 Nov). Every drawn fault of the five kinds that have a duration_min (excess_air,
    condensate_dump, steam_trap, hx_fouling, boiler_fouling) lasts at most
        cap_min = max(1, floor(cfg.max_fraction_of_run x n_days x 1440 + 1e-9))   [whole minutes]
    A longer draw is CLIPPED to cap_min, never redrawn: the random draw order is unchanged, so the kinds,
    counts, start minutes and magnitudes drawn for a seed do not depend on the cap (the start minute is
    drawn over the run-clipped duration, as before the cap existed, and the capped window sits inside
    that range). The clip to the run length still applies (duration <= n_days x 1440, at least 1 minute).
    batch_slip is exempt: its window is one plant day. Explicit faults never pass through here."""
    rng = random.Random(seed)
    r = cfg.ranges
    machines_used = sorted({b.machine_id for b in plan.batches})
    batch_ids = sorted(b.id for b in plan.batches)
    cap_min = max(1, math.floor(cfg.max_fraction_of_run * total_min + 1e-9))

    def count(kind: str, name: str = "count") -> int:
        lo, hi = r[f"{kind}.{name}"].min, r[f"{kind}.{name}"].max
        return rng.randint(round(lo), round(hi))

    def window(kind: str) -> tuple[int, int]:
        duration = min(count(kind, "duration_min"), total_min)      # clip to the run length
        start = rng.randint(0, total_min - duration)                 # stream identical with or without the cap
        return start, start + min(duration, cap_min)                 # D42 cap (clip, not redraw)

    def magnitude(key: str) -> float:
        return rng.uniform(r[key].min, r[key].max)

    out: list[Fault] = []
    for _ in range(count("excess_air")):
        a, b = window("excess_air")
        out.append(ExcessAirFault(a, b, magnitude("excess_air.o2_rise_pct")))
    for _ in range(count("condensate_dump")):
        a, b = window("condensate_dump")
        out.append(CondensateDumpFault(a, b, magnitude("condensate_dump.return_drop_pct")))
    for _ in range(count("steam_trap")):
        a, b = window("steam_trap")
        mode = "open" if rng.random() < 0.5 else "closed"
        out.append(SteamTrapFault(a, b, mode, magnitude("steam_trap.return_drop_pct")))
    for _ in range(count("hx_fouling")):
        a, b = window("hx_fouling")
        if machines_used:
            out.append(HxFoulingFault(a, b, rng.choice(machines_used),
                                      magnitude("hx_fouling.ramp_factor")))
    for _ in range(count("boiler_fouling")):
        a, b = window("boiler_fouling")
        out.append(BoilerFoulingFault(a, b, magnitude("boiler_fouling.stack_rise_c")))
    for _ in range(count("batch_slip")):
        if not batch_ids:
            break
        day = rng.randrange(n_days)
        k = min(count("batch_slip", "batches_per_slip"), len(batch_ids))
        chosen = tuple(sorted(rng.sample(batch_ids, k)))
        out.append(BatchSlipFault(day * MINUTES_PER_DAY, (day + 1) * MINUTES_PER_DAY, chosen,
                                  count("batch_slip", "delay_min")))
    return tuple(out)


def _bins(offset_min: int, size: int, start_min: float, end_min: float) -> range:
    """Indices of the one-minute bins [start_min, end_min) touches; bin i of the array is minute i - offset_min."""
    return range(max(math.floor(start_min), -offset_min), min(math.ceil(end_min), size - offset_min))


def _deposit(arr: list[float], offset_min: int, start_min: float, end_min: float, kwh: float) -> None:
    """Spread kwh uniformly over [start_min, end_min) into one-minute bins."""
    if kwh == 0 or end_min <= start_min:
        return
    for i in _bins(offset_min, len(arr), start_min, end_min):
        overlap = min(end_min, i + 1) - max(start_min, i)
        if overlap > 0:
            arr[i + offset_min] += kwh * overlap / (end_min - start_min)


def _mark_min(arr: list[float], offset_min: int, start_min: float, end_min: float, value: float) -> None:
    """arr[bin] = min(arr[bin], value) for every one-minute bin that [start_min, end_min) touches."""
    for i in _bins(offset_min, len(arr), start_min, end_min):
        arr[i + offset_min] = min(arr[i + offset_min], value)


def simulate(plant: Plant, batch_plan: BatchPlan, faults: Sequence[Fault] | None, seed: int, *,
             recipes: Mapping[str, Recipe] | None = None, n_days: int = 1,
             fault_config: FaultConfig | None = None) -> SimulationRun:
    """Boiler-house telemetry for `n_days` repetitions of one batch plan, with faults injected (SPEC §7a).

    Returns a SimulationRun, a frozen object holding two separate things:
      .telemetry  mapping column name -> tuple of samples. Keys are types.TELEMETRY_COLUMNS (names, units and
                  meanings are there and in SPEC §7a), one sample per types.SAMPLE_INTERVAL_MIN minute,
                  n_days x 1440 samples per column, time_min = 0, 1, ... Missing samples are NaN (see §7a);
                  this version of the simulator never emits NaN. For a table use
                  pandas.DataFrame(dict(run.telemetry)) where pandas is installed (it is not in the locked
                  environment, so simulate() does not use it).
      .truth      tuple of the faults actually applied (types.Fault classes): the ground-truth fault log,
                  for scoring only. A detector never receives it.
      .seed, .n_days  echoed back.

    Arguments
      plant        the plant (config.load_plant). Its machines, ambient temperature, fuel GCV, boiler and
                   distribution efficiency feed the model.
      batch_plan   one day's batches; the same plan repeats every day of the run. Run time 0 is 00:00 of day 0.
      faults       None, or the faults to inject exactly as given (a sequence of types.Fault objects; they
                   may overlap, start at minute 0 or end at the last minute). With None the faults are
                   drawn from the ranges in config/faults.yaml using `seed`; read the result from .truth.
                   Each fault has start_min and end_min in run minutes, [start_min, end_min), with
                   0 <= start_min < end_min <= n_days x 1440. An invalid fault raises ValueError.
                   Duration cap (D42): when simulate() DRAWS the faults (faults=None), the duration of every
                   drawn excess_air, condensate_dump, steam_trap, hx_fouling and boiler_fouling fault is at
                   most fault_config.max_fraction_of_run x n_days x 1440 minutes (config/faults.yaml
                   limits.max_duration_fraction_of_run, 0.4), rounded down to whole minutes and never below
                   1 minute. A longer draw is clipped to the cap, not redrawn, so the kinds and counts drawn
                   for a seed do not change. batch_slip (a one-plant-day window) is exempt. Explicit faults
                   are applied exactly as given, with no cap.
      seed         non-negative integer, the only source of randomness. It matters only when faults is
                   None. The same seed, plant, plan and config always give identical telemetry and truth.
      recipes      recipe table; None loads config/recipes.yaml.
      n_days       length of the run in whole days (>= 1). Slow faults need several days to be visible.
      fault_config baselines and draw ranges; None loads config/faults.yaml. Not needed to read the output.

    Model. There is no random noise: with no faults every channel equals its fault-free value at every sample.
      boiler_load_kw_th   = (E1 recipe heat + non-recipe heat, kW_th) / distribution_eff_base    (SPEC §5, §8, D30)
      fuel_rate_kg_per_h  = boiler_load_kw_th / eta_boiler x 3.6 / GCV_MJ_per_kg                 (SPEC §2, §7)
          eta_boiler = boiler_eff_base - (stack-temperature rise / K-per-percentage-point) / 100
          (SPEC §7 fouling rule of thumb). Only boiler fouling changes eta; excess air changes o2_pct only,
          because the SPEC gives no coal analysis to turn O2 into a loss.
      stack_temp_c, o2_pct, condensate_return_pct = fault-free baseline + the sum of the active faults' effects
      ramp_attainment_frac = achieved / compiled heating ramp (SPEC §5), lowest over machines ramping now
      A batch never starts before its machine is free: a late batch pushes the next batch on that machine
      later. Batches that run past midnight continue into the next day; the day before day 0 repeats the
      plan, so day 0 does not start from an empty plant.
    The symptom of each fault kind is in SPEC §7a. Nothing here writes a setpoint (invariant 9).
    """
    if not _is_int(n_days) or n_days < 1:
        raise ValueError(f"n_days must be an integer >= 1, got {n_days!r}")
    if not _is_int(seed) or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    cfg = fault_config if fault_config is not None else config_mod.load_fault_config()
    rcp = recipes if recipes is not None else config_mod.load_recipes()
    total_min = n_days * MINUTES_PER_DAY
    machines = {m.id: m for m in plant.machines}
    for b in batch_plan.batches:
        if b.machine_id not in machines:
            raise ValueError(f"batch {b.id!r}: unknown machine {b.machine_id!r}")
        if b.recipe_id not in rcp:
            raise ValueError(f"batch {b.id!r}: unknown recipe {b.recipe_id!r}")

    applied: tuple[Fault, ...] = (_draw_faults(batch_plan, cfg, seed, total_min, n_days)
                                  if faults is None else tuple(faults))
    _validate_faults(applied, plant, batch_plan, total_min)

    # ---- recipe heat: every batch on one absolute timeline, day -1 .. n_days-1
    pad = MINUTES_PER_DAY                                   # day -1 warms the plant up
    heat_kwh = [0.0] * (total_min + pad)                    # kWh per one-minute bin; bin i = minute i - pad
    ramp_frac = [1.0] * (total_min + pad)
    slips = [f for f in applied if isinstance(f, BatchSlipFault)]
    hx = [f for f in applied if isinstance(f, HxFoulingFault)]
    for machine_id, machine in machines.items():
        queue: list[tuple[float, str, Batch]] = []
        for day in range(-1, n_days):
            for b in batch_plan.batches:
                if b.machine_id != machine_id:
                    continue
                delay = sum(f.delay_min for f in slips
                            if b.id in f.batch_ids and day >= 0 and f.start_min <= day * MINUTES_PER_DAY < f.end_min)
                queue.append((day * MINUTES_PER_DAY + b.planned_start_min + delay, b.id, b))
        free_at = -math.inf
        for planned, _, b in sorted(queue, key=lambda q: (q[0], q[1])):
            start = max(float(planned), free_at)
            factor = 1.0
            for f in hx:
                if f.machine_id == machine_id and f.start_min <= start < f.end_min:
                    factor *= f.ramp_factor
            fouled = replace(machine, max_ramp_c_per_min=machine.max_ramp_c_per_min * factor) if factor < 1 else machine
            recipe = rcp[b.recipe_id]
            bh = recipes_mod.compile_batch(replace(b, planned_start_min=0), fouled, recipe, plant)
            specs = {s.seq: s for s in recipe.steps}
            for st in bh.steps:
                ramp_start = start + st.heat_start_min
                ramp_end = ramp_start + st.heat_min
                _deposit(heat_kwh, pad, ramp_start, ramp_end, st.heating_kwh_th)
                _deposit(heat_kwh, pad, ramp_end, ramp_end + st.hold_min, st.hold_loss_kwh_th)
                spec = specs[st.seq]
                if spec.target_temp_c > spec.fill_temp_c and st.heat_min > 0:
                    _mark_min(ramp_frac, pad, ramp_start, ramp_end,
                              recipes_mod.effective_ramp_c_per_min(spec, fouled)
                              / recipes_mod.effective_ramp_c_per_min(spec, machine))
            free_at = start + bh.end_min

    non_recipe_kw_th = plant.non_recipe_heat_gj_per_day * KWH_PER_GJ / 24.0         # D30: flat, GJ/day -> kW
    boiler_load_kw_th = [(kwh * 60.0 + non_recipe_kw_th) / plant.distribution_eff_base    # kWh per minute -> kW
                         for kwh in heat_kwh[pad:]]

    # ---- symptoms of the boiler-side faults
    stack_rise_c = [0.0] * total_min
    o2_rise_pct = [0.0] * total_min
    return_drop_pct = [0.0] * total_min
    for f in applied:
        length = f.end_min - f.start_min
        for m in range(f.start_min, f.end_min):
            if isinstance(f, BoilerFoulingFault):
                stack_rise_c[m] += f.stack_rise_c * (m - f.start_min + 1) / length
            elif isinstance(f, ExcessAirFault):
                o2_rise_pct[m] += f.o2_rise_pct
            elif isinstance(f, (CondensateDumpFault, SteamTrapFault)):
                return_drop_pct[m] += f.return_drop_pct

    eta_boiler = [plant.boiler_eff_base - rise / cfg.fouling_stack_rise_c_per_efficiency_pp / 100.0
                  for rise in stack_rise_c]
    if min(eta_boiler) <= 0:
        raise ValueError("boiler fouling drives boiler efficiency to zero or below; lower stack_rise_c")
    gcv = gcv_mj_per_kg(plant.coal_gcv_kcal_per_kg)

    telemetry = {
        "time_min": tuple(range(0, total_min, SAMPLE_INTERVAL_MIN)),
        "boiler_load_kw_th": tuple(boiler_load_kw_th),
        "stack_temp_c": tuple(cfg.stack_temp_c + rise for rise in stack_rise_c),
        "o2_pct": tuple(cfg.o2_pct + rise for rise in o2_rise_pct),
        "ambient_temp_c": (plant.ambient_temp_c,) * total_min,
        "condensate_return_pct": tuple(max(cfg.condensate_return_pct - drop, 0.0) for drop in return_drop_pct),
        "fuel_rate_kg_per_h": tuple(load / eta * MJ_PER_KWH / gcv for load, eta in zip(boiler_load_kw_th, eta_boiler)),
        "ramp_attainment_frac": tuple(ramp_frac[pad:]),
    }
    return SimulationRun(telemetry=telemetry, truth=applied, seed=seed, n_days=n_days)
