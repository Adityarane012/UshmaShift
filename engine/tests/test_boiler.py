import pytest

from ushma import boiler


def test_coal_cost_per_gj_fuel():
    # Rs 9/kg at 4500 kcal/kg = 18.8406 MJ/kg
    assert boiler.coal_rs_per_gj_fuel(9.0, 4500) == pytest.approx(9.0 / 18.8406 * 1000)


def test_useful_cost_rises_as_efficiency_falls():
    assert boiler.coal_rs_per_gj_useful(9.0, 4500, 0.5) == pytest.approx(2 * boiler.coal_rs_per_gj_fuel(9.0, 4500))
    with pytest.raises(ValueError):
        boiler.coal_rs_per_gj_useful(9.0, 4500, 0)


def test_coal_tonnes():
    assert boiler.coal_t_per_day(18.8406, 4500) == pytest.approx(1.0)
