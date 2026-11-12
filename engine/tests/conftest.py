import pytest

from ushma import config, planner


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
