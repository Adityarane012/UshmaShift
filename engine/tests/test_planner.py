import dataclasses

import pytest

from ushma import planner, tariff as tariff_mod


@pytest.fixture(scope="module")
def reference(tariff):
    """The tariff of SPEC §9: energy charge only, no wheeling, no demand charge (D47)."""
    return tariff_mod.energy_only(tariff)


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
    assert planner_mod.window_price_rs_per_kwh(plant, tariff, "pv") == plant.pv_rs_per_kwh      # own solar: no wheeling
    assert planner_mod.window_price_rs_per_kwh(plant, tariff, "solar") == pytest.approx((8.44 * 0.80 + 0.81) / 0.95)


def test_window_costs_match_spec_and_the_heat_pump_module(plant, reference):
    got = {w: planner_mod.run_window_rs_per_gj(plant, reference, w) for w in WINDOWS}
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


def test_flip_price_values_and_order(plant, reference):
    flips = {w: planner_mod.flip_coal_rs_per_kg(plant, reference, w) for w in WINDOWS}
    assert flips == pytest.approx({"pv": 3.99, "solar": 7.09, "normal": 8.87, "peak": 10.64}, abs=0.01)
    assert flips["pv"] < flips["solar"] < flips["normal"] < flips["peak"]       # dearer electricity needs dearer coal
    # independent of the plant's own coal price and of the payback target
    other = dataclasses.replace(plant, coal_rs_per_kg=12.0, payback_target_years=2.0)
    assert planner_mod.flip_coal_rs_per_kg(other, reference, "solar") == pytest.approx(flips["solar"], rel=1e-12)


def test_wheeling_raises_the_flip_price(plant, tariff):
    """Hand: each energy-only flip x paid price / energy price. Solar 7.09 x (7.562 / 6.752) = 7.94."""
    flips = {w: planner_mod.flip_coal_rs_per_kg(plant, tariff, w) for w in WINDOWS}
    assert flips == pytest.approx({"pv": 3.99, "solar": 7.94, "normal": 9.72, "peak": 11.49}, abs=0.01)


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


# =====================================================================================================================
# Stage 3 with the demand charge (SPEC §8a, D47). Hand figures for the reference plant at 250 kVA contract:
#   own demand 0.15 kWh/kg x 8000 kg / 24 h / 0.95 = 52.63 kVA;  floor 0.75 x 250 = 187.5;  headroom 134.87 kVA
#   fits 134.87 x 0.95 x 3.5 = 448.4 kW_th;  contract allows (250 - 52.63) x 0.95 x 3.5 = 656.3 kW_th
#   planned size 644.6 kW_th = 193.86 kVA, so it takes demand to 246.49: 58.99 kVA over the floor x 650 x 12 = 4.60 lakh/yr
#   energy net with wheeling, solar: fuel saved 45.16 lakh - electricity 39.86 lakh = 5.30 lakh/yr
# =====================================================================================================================
LAKH = 1e5


def test_free_demand_headroom(plant, tariff):
    h = planner.demand_headroom(plant, tariff)
    assert h.contract_kva == 250 and h.floor_kva == pytest.approx(187.5)
    assert h.base_md_kva == pytest.approx(52.63, abs=0.01)
    assert h.headroom_kva == pytest.approx(134.87, abs=0.01)
    assert h.fit_kw_th == pytest.approx(448.4, abs=0.1)
    assert h.cap_kw_th == pytest.approx(656.3, abs=0.1)


def test_a_size_under_the_floor_adds_no_demand_charge(plant, tariff):
    h = planner.demand_headroom(plant, tariff)
    fits = planner.stage3_at_size(plant, tariff, "solar", h.fit_kw_th)
    assert fits.demand_charge_rs_per_year == pytest.approx(0, abs=1e-6)
    half = planner.stage3_at_size(plant, tariff, "solar", h.fit_kw_th / 2)
    assert half.net_rs_per_year == pytest.approx(fits.net_rs_per_year / 2)


def test_above_the_floor_each_kva_is_charged_twelve_months(plant, tariff):
    whole = planner.stage3_at_size(plant, tariff, "solar", 644.6)
    assert whole.demand_charge_rs_per_year == pytest.approx(58.99 * 650 * 12, rel=1e-3)
    assert whole.net_rs_per_year == pytest.approx(
        whole.fuel_saved_rs_per_year - whole.electricity_cost_rs_per_year - whole.demand_charge_rs_per_year)
    assert whole.electricity_cost_rs_per_year == pytest.approx(39.86 * LAKH, rel=1e-3)


def test_the_verdict_size_stops_at_the_free_headroom(plant, tariff):
    d = planner.stage3_decision(plant, tariff, "solar")
    assert d.size_limit == "demand_charge"
    assert d.planned.hp_kw_th == pytest.approx(644.6, abs=0.1)
    assert d.recommended.hp_kw_th == pytest.approx(448.4, abs=0.1)
    assert d.recommended.demand_charge_rs_per_year == pytest.approx(0, abs=1e-6)
    assert d.recommended.net_rs_per_year == pytest.approx(3.69 * LAKH, abs=0.01 * LAKH)
    assert d.planned.net_rs_per_year == pytest.approx(0.70 * LAKH, abs=0.01 * LAKH)
    assert d.recommended.fuel_saved_gj_per_day == pytest.approx(d.planned.fuel_saved_gj_per_day * 448.4 / 644.6, rel=1e-3)


def test_dear_enough_coal_buys_the_whole_planned_size(plant, tariff):
    """Hand: the extra 30.4 % saves 13.74 lakh x c/9 and costs 12.13 lakh of electricity plus 4.60 of demand: c = 10.96."""
    c = planner.full_size_coal_rs_per_kg(plant, tariff, "solar")
    assert c == pytest.approx(10.96, abs=0.01)
    below = planner.stage3_decision(dataclasses.replace(plant, coal_rs_per_kg=c - 0.05), tariff, "solar")
    above = planner.stage3_decision(dataclasses.replace(plant, coal_rs_per_kg=c + 0.05), tariff, "solar")
    assert below.size_limit == "demand_charge" and above.size_limit is None
    assert above.recommended.hp_kw_th == pytest.approx(644.6, abs=0.1)
    assert above.recommended.demand_charge_rs_per_year > 0


def test_a_larger_contract_makes_the_whole_size_free(plant, tariff):
    """350 kVA: floor 262.5 is above the 246.5 kVA peak."""
    big = dataclasses.replace(plant, contract_kva=350.0)
    d = planner.stage3_decision(big, tariff, "solar")
    assert d.size_limit is None and d.recommended.demand_charge_rs_per_year == 0
    assert planner.full_size_coal_rs_per_kg(big, tariff, "solar") is None


def test_the_contract_demand_caps_the_size(plant, tariff):
    """150 kVA: contract allows (150 - 52.63) x 3.325 = 323.8 kW_th; the floor 112.5 gives 199.1 free."""
    small = dataclasses.replace(plant, contract_kva=150.0)
    d = planner.stage3_decision(small, tariff, "solar")
    assert d.planned.hp_kw_th == pytest.approx(323.8, abs=0.1)
    assert d.recommended.hp_kw_th == pytest.approx(199.1, abs=0.1) and d.size_limit == "demand_charge"
    dear = planner.stage3_decision(dataclasses.replace(small, coal_rs_per_kg=14.0), tariff, "solar")
    assert dear.size_limit == "contract_demand" and dear.recommended.hp_kw_th == pytest.approx(323.8, abs=0.1)


def test_without_a_floor_every_kva_of_heat_pump_is_charged(plant, tariff):
    """Billing the recorded peak only: no headroom. 193.86 kVA x 7800 = 15.12 lakh against 5.30 of energy net: not yet."""
    peak_only = dataclasses.replace(tariff, billing_floor_frac=0.0)
    assert planner.demand_headroom(plant, peak_only).headroom_kva == 0
    d = planner.stage3_decision(plant, peak_only, "solar")
    assert d.size_limit is None
    assert d.recommended.net_rs_per_year == pytest.approx((5.30 - 15.12) * LAKH, abs=0.01 * LAKH)
    assert planner.flip_coal_rs_per_kg(plant, peak_only, "solar") == pytest.approx(10.96, abs=0.01)


def test_own_solar_carries_no_wheeling_and_no_demand_charge(plant, tariff, reference):
    d = planner.stage3_decision(plant, tariff, "pv")
    assert d.size_limit is None and d.recommended.demand_charge_rs_per_year == 0
    assert d.recommended.net_rs_per_year == pytest.approx(planner.staged(plant, reference).s3_net_pv_rs_per_year)


def test_energy_only_reference_has_no_demand_limit(plant, reference, plan):
    d = planner.stage3_decision(plant, reference, "solar")
    assert d.size_limit is None and d.recommended.demand_charge_rs_per_year == 0
    assert d.recommended.net_rs_per_year == pytest.approx(
        planner.staged(plant, reference).s3_net_rs_per_year_by_window["solar"])


def test_the_demand_charge_is_money_only(plant, tariff, reference):
    """Invariant 2: wheeling and demand move rupees; the staged heat, fuel, electricity and CO2 do not move."""
    paid, bare = planner.staged(plant, tariff), planner.staged(plant, reference)
    for name in ("hp_heat_gj_per_day", "fuel_s3_gj_per_day", "hp_elec_kwh_per_day", "co2_s3_grid_t_per_year"):
        assert getattr(paid, name) == getattr(bare, name), name


def test_footprint_at_a_smaller_heat_pump(plant, tariff):
    """None of Stage 3 gives the Stage 2 figures, all of it gives Stage 3's; fuel and electricity are linear between."""
    full = planner.staged(plant, tariff)
    none, whole = planner.stage3_footprint(plant, full, 0.0), planner.stage3_footprint(plant, full, 1.0)
    assert (none.sec_mj_per_kg, none.co2_t_per_year) == pytest.approx((full.sec_s12_mj_per_kg, full.co2_s12_t_per_year))
    assert (whole.sec_mj_per_kg, whole.co2_t_per_year) == pytest.approx((full.sec_s3_mj_per_kg, full.co2_s3_grid_t_per_year))
    half = planner.stage3_footprint(plant, full, 0.5)
    assert half.fuel_gj_per_day == pytest.approx((full.fuel_s12_gj_per_day + full.fuel_s3_gj_per_day) / 2)
    assert half.hp_elec_kwh_per_day == pytest.approx(full.hp_elec_kwh_per_day / 2)


def test_what_the_headroom_costs_if_the_contract_is_only_for_the_heat_pump(plant, tariff):
    """SPEC §8a: 12 x 650 x (187.5 - 52.63) = 10.52 lakh a year, more than Stage 3's net at the recommended size."""
    h = planner.demand_headroom(plant, tariff)
    assert h.headroom_charge_rs_per_year == pytest.approx(12 * 650 * (187.5 - 52.63), rel=1e-3)
    assert h.headroom_charge_rs_per_year > planner.stage3_decision(plant, tariff, "solar").recommended.net_rs_per_year
    assert planner.demand_headroom(plant, tariff_mod.energy_only(tariff)).headroom_charge_rs_per_year == 0


# ------------------------------------------------------------------ review of D47
def test_when_electricity_itself_loses_the_smaller_loss_is_the_size_that_fits(plant, tariff):
    """SPEC §8a: recommended = fit when net(fit) >= net(top). Evening running loses on energy, so the part that adds no demand
    charge loses less than the whole."""
    d = planner.stage3_decision(plant, tariff, "peak")
    h = planner.demand_headroom(plant, tariff)
    assert d.recommended.hp_kw_th == pytest.approx(h.fit_kw_th) and d.size_limit == "demand_charge"
    assert 0 > d.recommended.net_rs_per_year > d.planned.net_rs_per_year
    assert d.recommended.demand_charge_rs_per_year == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("window", ["solar", "normal", "peak"])
def test_the_recommended_net_passes_through_zero_at_the_flip_price(plant, tariff, window):
    """D36: the flip is the price at which a window saves exactly nothing. No jump on either side."""
    flip = planner.flip_coal_rs_per_kg(plant, tariff, window)
    net = lambda coal: planner.stage3_decision(dataclasses.replace(plant, coal_rs_per_kg=coal), tariff,
                                               window).recommended.net_rs_per_year
    assert net(flip - 0.001) < 0 < net(flip + 0.001)
    assert net(flip) == pytest.approx(0, abs=1.0)
    assert abs(net(flip + 0.001) - net(flip - 0.001)) < 0.01 * LAKH


def test_the_contract_demand_caps_every_window_own_solar_too(plant, tariff):
    """SPEC §8a: top = min(size, cap), whatever the window. 200 kVA: (200 - 52.63) x 3.325 = 490 kW_th."""
    small = dataclasses.replace(plant, contract_kva=200.0)
    for window in ("solar", "pv"):
        assert planner.stage3_decision(small, tariff, window).planned.hp_kw_th == pytest.approx(490.0, abs=0.1), window


def test_the_cap_uses_the_plants_highest_load_at_any_hour_and_headroom_the_counted_hours(plant, tariff):
    """A load that peaks at night: billed demand ignores it, the contract does not."""
    weights = [3.0 if hour < 6 else 1.0 for hour in range(24)]
    shaped = dataclasses.replace(plant, base_load_shape=tuple(w / sum(weights) for w in weights))
    h = planner.demand_headroom(shaped, tariff)
    daily_kva_h = 0.15 * 8000 / 0.95
    night, day = daily_kva_h * 3 / 36, daily_kva_h / 36
    assert h.base_md_kva == pytest.approx(day)
    assert h.headroom_kva == pytest.approx(187.5 - day)
    assert h.cap_kw_th == pytest.approx((250 - night) * 0.95 * 3.5)


def test_a_run_window_outside_the_counted_hours_carries_no_demand_charge(plant, tariff):
    counted_later = dataclasses.replace(tariff, md_start_min=10 * 60, md_end_min=22 * 60)
    d = planner.stage3_decision(plant, counted_later, "normal")          # normal is 00:00-09:00
    assert d.size_limit is None and d.recommended.demand_charge_rs_per_year == 0


def test_a_contract_that_leaves_no_room_is_named(plant, tariff):
    d = planner.stage3_decision(dataclasses.replace(plant, contract_kva=10.0), tariff, "solar")
    assert d.recommended.hp_kw_th == 0 and d.size_limit == "contract_demand"
