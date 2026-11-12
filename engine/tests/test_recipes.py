import pytest

from ushma import recipes


def test_liquor_mass():
    assert recipes.liquor_t(8000, 8) == 64


def test_water_only_bath_heat():
    # 64 t water x 4.186 MJ/(t.K) x 68 K = 18.2 GJ
    assert recipes.bath_heat_water_only_gj(8000, 8, 30, 98) == pytest.approx(18.2175, abs=1e-3)
    assert recipes.bath_heat_water_only_gj(8000, 8, 30, 30) == 0
    with pytest.raises(ValueError):
        recipes.bath_heat_water_only_gj(8000, 8, 60, 30)
