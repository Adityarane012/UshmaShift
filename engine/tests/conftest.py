import dataclasses

import pytest

from ushma import config, planner, recipes
from ushma.types import Machine, Recipe, RecipeStep


@pytest.fixture(scope="session")
def plant():
    return config.load_plant("plant_reference")


@pytest.fixture(scope="session")
def tariff(plant):
    return config.load_tariff(plant.tariff_id)


@pytest.fixture(scope="session")
def flat_tariff():
    return config.load_tariff("flat_test")


@pytest.fixture(scope="session")
def plan(plant, tariff):
    return planner.staged(plant, tariff)


@pytest.fixture(scope="session")
def recipe_book():
    return config.load_recipes()


@pytest.fixture(scope="session")
def ref_plan():
    return config.load_batch_plan("batch_plan_reference")


@pytest.fixture(scope="session")
def ref_day(plant, recipe_book, ref_plan):
    return recipes.compile_day(ref_plan.batches, plant, recipe_book)


# ---- a tiny, fully controlled plant for edge cases: round numbers, nothing hidden ----
def make_step(seq=1, name="bath", fill=30.0, target=60.0, ramp=2.0, hold=0.0, drain=None):
    return RecipeStep(seq=seq, name=name, fill_temp_c=fill, target_temp_c=target, ramp_c_per_min=ramp,
                      hold_min=hold, drain_temp_c=target if drain is None else drain)


def make_recipe(*steps, id="r", fibre="cotton"):
    return Recipe(id=id, fibre=fibre, steps=tuple(steps))


@pytest.fixture(scope="session")
def lab_plant(plant):
    """One-fibre test plant. M1/M2: 1000 kg, liquor 1:10, 2 t steel, UA 0.5 kW/K, fast ramp.
    SLOW: same but limited to 1 °C/min. BARE: no steel, no loss (water + fabric only).
    Preheat limit set equal to the 90 °C delivery limit so hand numbers split at 90."""
    def m(id, **kw):
        base = dict(type="lab", capacity_kg=1000, liquor_ratio=10, mass_kg=2000,
                    max_ramp_c_per_min=5.0, ua_kw_per_k=0.5, recipe_ids=())
        return Machine(id=id, **{**base, **kw})
    return dataclasses.replace(
        plant, machines=(m("M1"), m("M2"), m("SLOW", max_ramp_c_per_min=1.0), m("BARE", mass_kg=0, ua_kw_per_k=0.0)),
        step_changeover_min=0.0, ambient_temp_c=30.0, cp_steel_kj_per_kg_k=0.5, cp_fabric_kj_per_kg_k=1.3,
        hp_max_delivery_temp_c=90.0, max_preheat_temp_c=90.0, fibre_mix={"cotton": 1.0},
    )
