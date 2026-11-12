import pytest

from ushma import carbon


def test_fuel_co2_per_useful_gj():
    assert carbon.co2_fuel_t_per_gj_useful(0.0906, 0.648) == pytest.approx(0.0906 / 0.648)
    with pytest.raises(ValueError):
        carbon.co2_fuel_t_per_gj_useful(0.0906, 1.2)


def test_scope_1_plus_2():
    assert carbon.co2_t_per_day(100, 0.0906, 1000, 0.675) == pytest.approx(9.06 + 0.675)
    assert carbon.co2_t_per_day(0, 0.0906, 1000, 0.675) == pytest.approx(0.675)


def test_intensity():
    assert carbon.co2_kg_per_kg_fabric(11.682, 8.0) == pytest.approx(1.46025)
