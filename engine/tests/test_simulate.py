"""SIM day generator — docs/PLAN.md phase 1."""
import dataclasses

import pytest

from ushma import recipes, simulate
from ushma.types import Machine


def test_same_seed_same_plan(plant, recipe_book):
    assert simulate.generate_batch_plan(plant, recipe_book, 7) == simulate.generate_batch_plan(plant, recipe_book, 7)


def test_different_seeds_differ(plant, recipe_book):
    plans = {simulate.generate_batch_plan(plant, recipe_book, s).batches for s in range(10)}
    assert len(plans) == 10


def test_every_seed_gives_a_feasible_day(plant, recipe_book):
    """200 seeds: exact tonnage, exact fibre mix, valid loads, start marks, done by 24:00, compiles cleanly."""
    machines = {m.id: m for m in plant.machines}
    total_kg = plant.fabric_t_per_day * 1000
    for seed in range(200):
        plan = simulate.generate_batch_plan(plant, recipe_book, seed)
        assert plan.seed == seed and plan.provenance == "simulated"
        assert sum(b.kg_fabric for b in plan.batches) == total_kg

        by_fibre: dict[str, float] = {}
        for b in plan.batches:
            m, r = machines[b.machine_id], recipe_book[b.recipe_id]
            assert b.recipe_id in m.recipe_ids                      # HTHT recipes only on HTHT machines
            assert 0 < b.kg_fabric <= m.capacity_kg
            assert b.kg_fabric >= simulate.MIN_LOAD_FRAC * min(x.capacity_kg for x in plant.machines)
            assert b.planned_start_min % simulate.START_STEP_MIN == 0
            by_fibre[r.fibre] = by_fibre.get(r.fibre, 0) + b.kg_fabric
        for fibre, share in plant.fibre_mix.items():
            assert by_fibre[fibre] == pytest.approx(share * total_kg)

        assert [b.id for b in plan.batches] == [f"B{i:02d}" for i in range(1, len(plan.batches) + 1)]
        starts = [b.planned_start_min for b in plan.batches]
        assert starts == sorted(starts)

        day = recipes.compile_day(plan.batches, plant, recipe_book)   # raises on any machine overlap
        assert all(not bh.wraps_midnight and bh.end_min <= 1440 for bh in day.batches)


def test_fleet_too_small_is_an_error_not_a_loop(plant, recipe_book):
    tiny = dataclasses.replace(plant, machines=(plant.machines[-1],), fibre_mix={"cotton": 1.0})   # one 400 kg winch
    with pytest.raises(ValueError, match="cannot place the last .* kg of cotton"):
        simulate.generate_batch_plan(tiny, recipe_book, 1)


def test_fibre_with_no_machine_is_an_error(plant, recipe_book):
    cotton_only = dataclasses.replace(plant, machines=tuple(m for m in plant.machines if m.type != "htht"))
    with pytest.raises(ValueError, match="no machine can run a polyester recipe"):
        simulate.generate_batch_plan(cotton_only, recipe_book, 1)


def test_zero_share_fibre_is_skipped(plant, recipe_book):
    cotton_day = dataclasses.replace(plant, fibre_mix={"cotton": 1.0, "polyester": 0.0})
    plan = simulate.generate_batch_plan(cotton_day, recipe_book, 3)
    assert all(recipe_book[b.recipe_id].fibre == "cotton" for b in plan.batches)
    assert sum(b.kg_fabric for b in plan.batches) == 8000


def test_one_machine_plant_within_capacity(plant, recipe_book):
    big = Machine("BIG", "soft_flow", capacity_kg=1000, liquor_ratio=8, mass_kg=4000, max_ramp_c_per_min=3.0,
                  ua_kw_per_k=0.15, recipe_ids=("cotton_reactive_light",))
    small_day = dataclasses.replace(plant, machines=(big,), fibre_mix={"cotton": 1.0}, fabric_t_per_day=2.5)
    plan = simulate.generate_batch_plan(small_day, recipe_book, 5)
    assert sum(b.kg_fabric for b in plan.batches) == 2500
    recipes.compile_day(plan.batches, small_day, recipe_book)


def test_awkward_tonnage_still_sums_exactly(plant, recipe_book):
    for tonnes in (0.05, 1.234, 7.777, 9.999):
        odd = dataclasses.replace(plant, fabric_t_per_day=tonnes)
        for seed in range(20):
            plan = simulate.generate_batch_plan(odd, recipe_book, seed)
            assert sum(b.kg_fabric for b in plan.batches) == pytest.approx(round(tonnes * 1000))
