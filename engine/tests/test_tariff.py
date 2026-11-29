import pytest

from ushma import tariff as tariff_mod


# MERC Case 75 of 2025, p.100, HT I(A), FY 2026-27: energy 8.44 and wheeling 0.81 Rs/kVAh. ToD is a percentage of the
# energy charge (Table 8, pp.76-77), so wheeling is the same in every window (D47). Typed from the order.
ENERGY, WHEELING, PF = 8.44, 0.81, 0.95


def _paid(multiplier):
    return (ENERGY * multiplier + WHEELING) / PF


def test_price_per_window(tariff):
    assert tariff_mod.price_rs_per_kwh(tariff, "normal", PF) == pytest.approx(_paid(1.00))
    assert tariff_mod.price_rs_per_kwh(tariff, "solar", PF) == pytest.approx(_paid(0.80))
    assert tariff_mod.price_rs_per_kwh(tariff, "peak", PF) == pytest.approx(_paid(1.20))


def test_wheeling_is_added_in_every_slot(tariff):
    paid = tariff_mod.slot_prices_rs_per_kwh(tariff, PF)
    energy = tariff_mod.slot_prices_rs_per_kwh(tariff_mod.energy_only(tariff), PF)
    assert len(paid) == len(energy) == 96
    assert all(a - b == pytest.approx(WHEELING / PF) for a, b in zip(paid, energy))


@pytest.mark.parametrize("season", ["annual_average", "apr_sep", "oct_mar"])
@pytest.mark.parametrize("window", ["normal", "solar", "peak"])
def test_time_of_day_does_not_touch_wheeling(tariff, season, window):
    m = tariff.multipliers[season][window]
    got = tariff_mod.price_rs_per_kwh(tariff, window, PF, season)
    assert got == pytest.approx((ENERGY * m + WHEELING) / PF)
    if m != 1.0:
        assert got != pytest.approx((ENERGY + WHEELING) * m / PF)      # the multiplier is not applied to wheeling


def test_energy_only_is_the_golden_reference_view(tariff):
    """SPEC section 9 rows are the energy charge alone: no wheeling, no demand charge. The tariff itself is untouched."""
    bare = tariff_mod.energy_only(tariff)
    assert bare.wheeling_rs_per_kvah == 0.0 and bare.demand_rs_per_kva_month is None
    assert (bare.windows, bare.multipliers, bare.energy_rs_per_kvah) == (tariff.windows, tariff.multipliers, ENERGY)
    assert tariff.wheeling_rs_per_kvah == WHEELING and tariff.demand_rs_per_kva_month == 650.0
    assert tariff_mod.price_rs_per_kwh(bare, "normal", PF) == pytest.approx(ENERGY / PF)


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
    prices = tariff_mod.slot_prices_rs_per_kwh(tariff, PF)
    assert len(prices) == 96
    assert prices[35] == pytest.approx(_paid(1.00))   # 08:45
    assert prices[36] == pytest.approx(_paid(0.80))   # 09:00
    assert prices[67] == pytest.approx(_paid(0.80))   # 16:45
    assert prices[68] == pytest.approx(_paid(1.20))   # 17:00
    assert sum(1 for p in prices if p == pytest.approx(_paid(0.80))) == 32


def test_seasonal_multipliers(tariff):
    assert tariff_mod.season_for_month(tariff, 11) == "oct_mar"
    assert tariff_mod.season_for_month(tariff, 2) == "oct_mar"
    assert tariff_mod.season_for_month(tariff, 6) == "apr_sep"
    winter = tariff_mod.price_rs_per_kwh(tariff, "solar", 0.95, "oct_mar")
    summer = tariff_mod.price_rs_per_kwh(tariff, "solar", 0.95, "apr_sep")
    assert winter == pytest.approx(_paid(0.75))
    assert summer == pytest.approx(_paid(0.85))


def test_flat_tariff_has_no_time_signal(flat_tariff):
    assert len(set(tariff_mod.slot_prices_rs_per_kwh(flat_tariff, 0.95))) == 1
    assert tariff_mod.season_for_month(flat_tariff, 11) == "annual_average"
    assert flat_tariff.wheeling_rs_per_kvah == 0.0      # the test tariff states none, so none is charged


def test_demand_window_floor_and_daily_rate(tariff, flat_tariff):
    """D47: demand is counted in the slots starting 06:00-21:45; the day carries 650 / (365/12) per billed kVA."""
    counted = tariff_mod.md_slots(tariff)
    assert [i for i, on in enumerate(counted) if on] == list(range(24, 88))
    assert tariff_mod.demand_rs_per_kva_day(tariff) == pytest.approx(650 * 12 / 365, rel=1e-6)
    assert tariff_mod.billing_floor_kva(tariff, 250.0) == pytest.approx(187.5)
    for none in (flat_tariff, tariff_mod.energy_only(tariff)):
        assert tariff_mod.demand_rs_per_kva_day(none) == 0 and tariff_mod.billing_floor_kva(none, 250.0) == 0
