import pytest

from ushma import tariff as tariff_mod


def test_price_per_window(tariff):
    base = 8.44 / 0.95
    assert tariff_mod.price_rs_per_kwh(tariff, "normal", 0.95) == pytest.approx(base)
    assert tariff_mod.price_rs_per_kwh(tariff, "solar", 0.95) == pytest.approx(base * 0.80)
    assert tariff_mod.price_rs_per_kwh(tariff, "peak", 0.95) == pytest.approx(base * 1.20)


def test_lower_pf_costs_more_per_kwh(tariff):
    assert tariff_mod.price_rs_per_kwh(tariff, "normal", 0.90) > tariff_mod.price_rs_per_kwh(tariff, "normal", 0.95)
    with pytest.raises(ValueError):
        tariff_mod.price_rs_per_kwh(tariff, "normal", 0)


def test_window_boundaries_are_half_open(tariff):
    assert tariff_mod.window_at(tariff, 0) == "normal"
    assert tariff_mod.window_at(tariff, 539) == "normal"
    assert tariff_mod.window_at(tariff, 540) == "solar"
    assert tariff_mod.window_at(tariff, 1019) == "solar"
    assert tariff_mod.window_at(tariff, 1020) == "peak"
    assert tariff_mod.window_at(tariff, 1439) == "peak"
    with pytest.raises(ValueError):
        tariff_mod.window_at(tariff, 1440)


def test_window_hours(tariff):
    assert tariff_mod.window_hours(tariff, "normal") == 9
    assert tariff_mod.window_hours(tariff, "solar") == 8
    assert tariff_mod.window_hours(tariff, "peak") == 7


def test_slot_prices(tariff):
    prices = tariff_mod.slot_prices_rs_per_kwh(tariff, 0.95)
    assert len(prices) == 96
    base = 8.44 / 0.95
    assert prices[35] == pytest.approx(base)          # 08:45
    assert prices[36] == pytest.approx(base * 0.80)   # 09:00
    assert prices[67] == pytest.approx(base * 0.80)   # 16:45
    assert prices[68] == pytest.approx(base * 1.20)   # 17:00
    assert sum(1 for p in prices if p == pytest.approx(base * 0.80)) == 32


def test_seasonal_multipliers(tariff):
    assert tariff_mod.season_for_month(tariff, 11) == "oct_mar"
    assert tariff_mod.season_for_month(tariff, 2) == "oct_mar"
    assert tariff_mod.season_for_month(tariff, 6) == "apr_sep"
    winter = tariff_mod.price_rs_per_kwh(tariff, "solar", 0.95, "oct_mar")
    summer = tariff_mod.price_rs_per_kwh(tariff, "solar", 0.95, "apr_sep")
    assert winter == pytest.approx(8.44 / 0.95 * 0.75)
    assert summer == pytest.approx(8.44 / 0.95 * 0.85)


def test_flat_tariff_has_no_time_signal(flat_tariff):
    assert len(set(tariff_mod.slot_prices_rs_per_kwh(flat_tariff, 0.95))) == 1
    assert tariff_mod.season_for_month(flat_tariff, 11) == "annual_average"
