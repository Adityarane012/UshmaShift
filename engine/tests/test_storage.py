import pytest

from ushma import storage


def test_capacity():
    assert storage.capacity_kwh_th(74, 40) == pytest.approx(74 * 1.163 * 40)


def test_loss_per_slot_compounds_to_daily_loss():
    per_slot = storage.loss_per_slot(0.03)
    assert (1 - per_slot) ** 96 == pytest.approx(0.97)
    assert storage.loss_per_slot(0.0) == 0
    with pytest.raises(ValueError):
        storage.loss_per_slot(1.0)


def test_idle_tank_loses_three_percent_a_day():
    soc, per_slot = 1000.0, storage.loss_per_slot(0.03)
    for _ in range(96):
        soc = storage.next_soc_kwh_th(soc, 0, 0, per_slot)
    assert soc == pytest.approx(970)


def test_soc_balance():
    assert storage.next_soc_kwh_th(100, 30, 10, 0) == 120


def test_tank_sizing_rule():
    # 2400 kWh_th made in 8 h -> 16/24 of it is stored
    assert storage.tank_m3_for(2400, 8, 40) == pytest.approx(1600 / (1.163 * 40))
    assert storage.tank_m3_for(2400, 24, 40) == 0
    with pytest.raises(ValueError):
        storage.tank_m3_for(2400, 0, 40)
