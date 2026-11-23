import dataclasses

import pytest

from ushma import planner


def test_stages_only_reduce_fuel(plan):
    assert plan.recovered_gj_per_day + plan.hp_heat_gj_per_day <= plan.low_temp_gj_per_day
    assert plan.fuel_base_gj_per_day > plan.fuel_s1_gj_per_day > plan.fuel_s12_gj_per_day > plan.fuel_s3_gj_per_day


def test_window_order(plan):
    net = plan.s3_net_rs_per_year_by_window
    assert net["solar"] > net["normal"] > net["peak"]


def test_flat_tariff_has_one_window(plant, flat_tariff):
    flat_plant = dataclasses.replace(plant, hp_run_window="flat")
    assert list(planner.staged(flat_plant, flat_tariff).s3_net_rs_per_year_by_window) == ["flat"]


def test_cheap_coal_gives_not_yet(plant, tariff):
    """D6: at Rs 7/kg coal the heat pump loses money even in solar hours."""
    cheap = planner.staged(dataclasses.replace(plant, coal_rs_per_kg=7.0), tariff)
    dear = planner.staged(dataclasses.replace(plant, coal_rs_per_kg=12.0), tariff)
    assert cheap.breakeven_capex_rs_run_window < 0
    assert dear.breakeven_capex_rs_run_window > 0


def test_seasonal_rebate_changes_rupees_not_energy(plant, tariff, plan):
    """Invariant 2: a cheaper window moves rupees only; kWh, fuel and CO2 stay put."""
    winter = planner.staged(plant, tariff, season="oct_mar")
    assert winter.s3_net_rs_per_year_by_window["solar"] > plan.s3_net_rs_per_year_by_window["solar"]
    assert winter.hp_elec_kwh_per_day == plan.hp_elec_kwh_per_day
    assert winter.fuel_s3_gj_per_day == plan.fuel_s3_gj_per_day
    assert winter.co2_s3_grid_t_per_year == plan.co2_s3_grid_t_per_year


def test_breakeven_and_payback():
    assert planner.breakeven_capex_rs(1_000_000, 4) == 4_000_000
    assert planner.simple_payback_years(3_000_000, 1_000_000) == 3
    assert planner.simple_payback_years(3_000_000, 0) is None
    assert planner.simple_payback_years(3_000_000, -5) is None


def test_sec():
    assert planner.sec_mj_per_kg(120.0, 1200.0, 8.0) == pytest.approx(15.54)


# ------------------------------------------------------------------ Phase 5: verdict, flip price, window costs (D36)
import math

from ushma import heatpump, planner as planner_mod
from ushma.types import Verdict

WINDOWS = ("normal", "solar", "peak", "pv")


def test_verdict_states_by_hand():
    # no quote: worth doing up to net × target
    v = planner_mod.verdict(1_000_000, 4)
    assert (v.state, v.breakeven_capex_rs, v.payback_years, v.gap_rs, v.reasons) == ("go_if_at_most", 4_000_000, None, None, ())
    # a quote inside the target pays back
    v = planner_mod.verdict(1_000_000, 4, quote_rs=3_000_000)
    assert v.state == "go" and v.payback_years == 3 and v.gap_rs is None
    # a quote above breakeven: still "go if", with the gap in rupees
    v = planner_mod.verdict(1_000_000, 4, quote_rs=5_000_000)
    assert v.state == "go_if_at_most" and v.payback_years == 5 and v.gap_rs == 1_000_000
    # net not positive: not yet, whatever the quote
    for quote in (None, 1.0, 9e9):
        v = planner_mod.verdict(-250_000, 4, quote)
        assert v.state == "not_yet" and v.payback_years is None and v.gap_rs is None
        assert v.reasons == ("window_dearer_than_coal",) and v.breakeven_capex_rs == -1_000_000
    zero = planner_mod.verdict(0.0, 4, 100.0)
    assert zero.state == "not_yet" and zero.reasons == ("no_saving",)


def test_quote_equal_to_breakeven_is_go_with_payback_equal_to_target():
    for net, target in ((956_746.06, 4), (1.0 / 3.0, 3), (2_512_885.11, 6)):
        breakeven = planner_mod.breakeven_capex_rs(net, target)
        v = planner_mod.verdict(net, target, quote_rs=breakeven)
        assert v.state == "go" and v.payback_years == pytest.approx(target, rel=1e-12)
        assert planner_mod.verdict(net, target, quote_rs=breakeven * (1 + 1e-6)).state == "go_if_at_most"


@pytest.mark.parametrize("quote", [0, -1, -1e6, float("nan"), float("inf")])
def test_bad_quote_is_refused(quote):
    with pytest.raises(ValueError, match="quote"):
        planner_mod.verdict(1e6, 4, quote)


@pytest.mark.parametrize("net, target", [(float("nan"), 4), (float("inf"), 4), (1e6, 0), (1e6, -2), (1e6, float("nan"))])
def test_bad_net_or_target_is_refused(net, target):
    with pytest.raises(ValueError):
        planner_mod.verdict(net, target)


def test_window_names_and_prices(plant, tariff):
    assert planner_mod.window_names(tariff) == ["normal", "solar", "peak", "pv"]
    assert planner_mod.window_price_rs_per_kwh(plant, tariff, "pv") == plant.pv_rs_per_kwh
    assert planner_mod.window_price_rs_per_kwh(plant, tariff, "solar") == pytest.approx(8.44 / 0.95 * 0.80)


def test_window_costs_match_spec_and_the_heat_pump_module(plant, tariff):
    got = {w: planner_mod.run_window_rs_per_gj(plant, tariff, w) for w in WINDOWS}
    assert got["solar"] == pytest.approx(581, abs=1) and got["normal"] == pytest.approx(726, abs=1)
    assert got["peak"] == pytest.approx(872, abs=1)                                   # SPEC §9
    assert got["pv"] == pytest.approx(heatpump.hp_rs_per_gj_useful(3.5, 0.03, 4.0))


def test_stage3_breakdown_adds_up_for_every_window(plant, tariff, plan):
    """Invariant 2: fuel saved and electricity bought are separate; net is exactly their difference."""
    for w in WINDOWS:
        b = planner_mod.stage3_breakdown(plant, tariff, w)
        net = plan.s3_net_pv_rs_per_year if w == "pv" else plan.s3_net_rs_per_year_by_window[w]
        assert b.net_rs_per_year == pytest.approx(net, rel=1e-9)
        assert b.fuel_saved_rs_per_year - b.electricity_cost_rs_per_year == pytest.approx(b.net_rs_per_year, rel=1e-12)
        assert b.fuel_saved_gj_per_day == pytest.approx(plan.fuel_s12_gj_per_day - plan.fuel_s3_gj_per_day)
        assert b.electricity_added_kwh_per_day == plan.hp_elec_kwh_per_day
    fuel = {planner_mod.stage3_breakdown(plant, tariff, w).fuel_saved_rs_per_year for w in WINDOWS}
    assert len(fuel) == 1                                       # the window never changes how much coal is saved


def test_flip_price_makes_net_zero(plant, tariff):
    for w in WINDOWS:
        flip = planner_mod.flip_coal_rs_per_kg(plant, tariff, w)
        at_flip = dataclasses.replace(plant, coal_rs_per_kg=flip)
        assert planner_mod.stage3_breakdown(at_flip, tariff, w).net_rs_per_year == pytest.approx(0, abs=1.0)
        above = dataclasses.replace(plant, coal_rs_per_kg=flip + 0.5)
        below = dataclasses.replace(plant, coal_rs_per_kg=flip - 0.5)
        assert planner_mod.stage3_breakdown(above, tariff, w).net_rs_per_year > 0 > planner_mod.stage3_breakdown(below, tariff, w).net_rs_per_year


def test_flip_price_values_and_order(plant, tariff):
    flips = {w: planner_mod.flip_coal_rs_per_kg(plant, tariff, w) for w in WINDOWS}
    assert flips == pytest.approx({"pv": 3.99, "solar": 7.09, "normal": 8.87, "peak": 10.64}, abs=0.01)
    assert flips["pv"] < flips["solar"] < flips["normal"] < flips["peak"]       # dearer electricity needs dearer coal
    # independent of the plant's own coal price and of the payback target
    other = dataclasses.replace(plant, coal_rs_per_kg=12.0, payback_target_years=2.0)
    assert planner_mod.flip_coal_rs_per_kg(other, tariff, "solar") == pytest.approx(flips["solar"], rel=1e-12)


def test_flip_price_is_none_when_nothing_is_saved(plant, tariff):
    no_hp = dataclasses.replace(plant, hp_share_of_remaining_low=0.0)
    assert planner_mod.flip_coal_rs_per_kg(no_hp, tariff, "solar") is None


def test_verdict_over_coal_prices_moves_in_order(plant, tariff):
    """Raising the coal price can only move a window's verdict toward 'go': not_yet → go_if_at_most → go."""
    order = {"not_yet": 0, "go_if_at_most": 1, "go": 2}
    for w in WINDOWS:
        states = []
        for tenths in range(70, 121, 5):
            p = dataclasses.replace(plant, coal_rs_per_kg=tenths / 10)
            net = planner_mod.stage3_breakdown(p, tariff, w).net_rs_per_year
            states.append(planner_mod.verdict(net, 4, quote_rs=3_000_000).state)
        ranks = [order[s] for s in states]
        assert ranks == sorted(ranks), (w, states)
    # with a fixed quote all three states appear in the solar window
    seen = set()
    for tenths in range(70, 121, 5):
        p = dataclasses.replace(plant, coal_rs_per_kg=tenths / 10)
        net = planner_mod.stage3_breakdown(p, tariff, "solar").net_rs_per_year
        seen.add(planner_mod.verdict(net, 4, quote_rs=3_000_000).state)
    assert seen == {"not_yet", "go_if_at_most", "go"}


def test_verdict_dataclass_is_frozen():
    v = planner_mod.verdict(1e6, 4)
    assert isinstance(v, Verdict)
    with pytest.raises(dataclasses.FrozenInstanceError):
        v.state = "go"  # type: ignore[misc]
