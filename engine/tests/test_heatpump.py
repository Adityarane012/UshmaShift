import pytest

from ushma import heatpump


def test_cop_carnot():
    # 50 °C source, 90 °C sink: 363.15 / 40
    assert heatpump.cop_carnot(50, 90) == pytest.approx(9.079, abs=0.001)
    with pytest.raises(ValueError):
        heatpump.cop_carnot(90, 90)


def test_cop_from_carnot_fraction(plant):
    got = heatpump.cop(plant.hp_eta_carnot_fraction, 50, 90, plant.hp_max_delivery_temp_c)
    assert got == pytest.approx(0.5 * 363.15 / 40)
    assert 3 < got < 5    # the fixed P0 COP of 3.5 sits in the computed range for 40–60 °C sources


def test_delivery_above_limit_rejected(plant):
    with pytest.raises(ValueError, match="D5"):
        heatpump.cop(plant.hp_eta_carnot_fraction, 50, 91, plant.hp_max_delivery_temp_c)


def test_electricity_per_gj():
    assert heatpump.hp_elec_kwh_per_gj_useful(3.5) == pytest.approx(277.78 / 3.5)
    assert heatpump.hp_elec_kwh_per_gj_useful(3.5, 0.03) == pytest.approx(277.78 / 3.5 * 1.03)
    with pytest.raises(ValueError):
        heatpump.hp_elec_kwh_per_gj_useful(0)


def test_cost_scales_with_price():
    assert heatpump.hp_rs_per_gj_useful(3.5, 0.03, 10.0) == pytest.approx(
        2 * heatpump.hp_rs_per_gj_useful(3.5, 0.03, 5.0))


def test_co2_excludes_tank_loss():
    assert heatpump.co2_hp_t_per_gj_useful(3.5, 0.675) == pytest.approx(277.78 / 3.5 * 0.675 / 1000)
