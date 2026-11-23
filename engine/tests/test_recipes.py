"""E1 Recipe-to-Heat Compiler — SPEC §5, D17. Edge cases from docs/PLAN.md phase 1.

Hand numbers use the lab plant in conftest: 1000 kg at liquor 1:10 → 10 t water;
C = 10×4.186 + 2×0.5 + 1×1.3 = 44.16 MJ/K;  UA = 0.5 kW/K;  ambient 30 °C;  limit 90 °C.
"""
import dataclasses
import inspect
import math
import random
import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from conftest import make_recipe, make_step
from ushma import config, recipes
from ushma.types import Batch, BatchHeat, CompiledDay, DemandSlot, EffluentSlot, Machine, StepHeat

C_LAB = 10 * 4.186 + 2 * 0.5 + 1 * 1.3      # MJ/K
KWH = 1 / 3.6                               # MJ -> kWh


def one(lab_plant, step, kg=1000.0, machine="M1", start=0):
    """Compile a single one-bath batch; return (CompiledDay, StepHeat)."""
    book = {"r": make_recipe(step)}
    day = recipes.compile_day([Batch("B1", machine, "r", kg, start)], lab_plant, book)
    return day, day.batches[0].steps[0]


# ------------------------------------------------------------------ single-bath physics
def test_heat_capacity(lab_plant):
    m = lab_plant.machines[0]
    assert recipes.heat_capacity_mj_per_k(1000, m, 0.5, 1.3) == pytest.approx(C_LAB)


def test_heating_energy_and_time(lab_plant):
    day, st = one(lab_plant, make_step(fill=30, target=60, ramp=2))
    assert st.heating_kwh_th == pytest.approx(C_LAB * 30 * KWH)
    assert st.heat_min == 15
    assert day.total_kwh_th == pytest.approx(st.heating_kwh_th)


def test_cold_rinse_needs_no_heat_and_no_ramp(lab_plant):
    """target = fill with ramp 0: no division by zero, no heat, no loss at ambient; the hold still takes time."""
    day, st = one(lab_plant, make_step(fill=30, target=30, ramp=0, hold=10))
    assert (st.heating_kwh_th, st.hold_loss_kwh_th, st.heat_min) == (0, 0, 0)
    assert st.drain_min == 10
    assert day.total_kwh_th == 0
    assert day.batches[0].end_min == 10


def test_target_exactly_at_limit_is_fully_eligible(lab_plant):
    _, st = one(lab_plant, make_step(fill=30, target=90))
    assert st.eligible_kwh_th == pytest.approx(st.heating_kwh_th)
    assert st.boiler_only_kwh_th == pytest.approx(0, abs=1e-9)
    assert st.band == "mid"


def test_target_just_above_limit_splits_at_90(lab_plant):
    _, st = one(lab_plant, make_step(fill=30, target=90.5))
    assert st.boiler_only_kwh_th / st.heating_kwh_th == pytest.approx(0.5 / 60.5)
    assert st.band == "high"


def test_htht_130_is_sixty_percent_eligible(lab_plant):
    _, st = one(lab_plant, make_step(fill=30, target=130))
    assert st.eligible_kwh_th / st.heating_kwh_th == pytest.approx(0.60)


def test_fill_above_limit_is_all_boiler(lab_plant):
    _, st = one(lab_plant, make_step(fill=95, target=98))
    assert st.eligible_kwh_th == 0
    assert st.boiler_only_kwh_th == pytest.approx(C_LAB * 3 * KWH)


@pytest.mark.parametrize("target, band", [(30, "low"), (60, "low"), (60.1, "mid"), (90, "mid"), (90.1, "high"), (130, "high")])
def test_band_edges(lab_plant, target, band):
    assert recipes.band_of(target, lab_plant.hp_max_delivery_temp_c) == band


def test_hold_loss_follows_the_hold_temperature(lab_plant):
    """Q_loss = UA × (T − T_amb) × t. Eligible at 60 °C, boiler-only at 98 °C (D17)."""
    _, warm = one(lab_plant, make_step(fill=30, target=60, hold=60))
    _, hot = one(lab_plant, make_step(fill=30, target=98, hold=60))
    assert warm.hold_loss_kwh_th == pytest.approx(0.5 * 30 * 1.0)
    assert hot.hold_loss_kwh_th == pytest.approx(0.5 * 68 * 1.0)
    assert warm.boiler_only_kwh_th == pytest.approx(0, abs=1e-9)
    assert hot.boiler_only_kwh_th == pytest.approx(C_LAB * 8 * KWH + hot.hold_loss_kwh_th)


def test_bath_colder_than_ambient_never_gains_negative_loss(lab_plant):
    cool = dataclasses.replace(lab_plant, ambient_temp_c=40.0)
    _, st = one(cool, make_step(fill=30, target=35, hold=60))
    assert st.hold_loss_kwh_th == 0


def test_machine_ramp_limit_stretches_time_not_energy(lab_plant):
    fast_day, fast = one(lab_plant, make_step(fill=30, target=90, ramp=2), machine="M1")
    slow_day, slow = one(lab_plant, make_step(fill=30, target=90, ramp=2), machine="SLOW")
    assert (fast.heat_min, slow.heat_min) == (30, 60)
    assert slow.heating_kwh_th == pytest.approx(fast.heating_kwh_th)
    assert slow.ramp_clamped and not fast.ramp_clamped
    assert len(slow_day.warnings) == 1 and "SLOW" in slow_day.warnings[0]
    assert fast_day.warnings == ()


def test_partial_load_scales_liquor_and_fabric_but_not_steel(lab_plant):
    _, full = one(lab_plant, make_step(fill=30, target=60), kg=1000)
    _, half = one(lab_plant, make_step(fill=30, target=60), kg=500)
    steel_kwh = 2 * 0.5 * 30 * KWH
    assert full.heating_kwh_th - steel_kwh == pytest.approx(2 * (half.heating_kwh_th - steel_kwh))
    assert half.liquor_m3 == 5


# ------------------------------------------------------------------ the 80 °C preheat cap (D26)
def test_preheat_cap_sits_below_the_delivery_limit(lab_plant):
    """Tank at 90 °C, credited into a bath only up to 80 °C; chart bands still split at 60 and 90."""
    capped = dataclasses.replace(lab_plant, max_preheat_temp_c=80.0)
    _, hot = one(capped, make_step(fill=30, target=98, hold=60))
    assert hot.eligible_heating_kwh_th / hot.heating_kwh_th == pytest.approx(50 / 68)
    _, at_90 = one(capped, make_step(fill=30, target=90, hold=60))
    assert at_90.band == "mid"                                    # chart band unchanged
    assert at_90.eligible_heating_kwh_th / at_90.heating_kwh_th == pytest.approx(50 / 60)
    assert at_90.boiler_only_kwh_th == pytest.approx(C_LAB * 10 * KWH + at_90.hold_loss_kwh_th)   # held above 80
    day, at_80 = one(capped, make_step(fill=30, target=80, hold=60))
    assert at_80.boiler_only_kwh_th == pytest.approx(0, abs=1e-9)   # heating and hold both eligible
    assert day.boiler_only_kwh_th == pytest.approx(0, abs=1e-9)


def test_reference_plant_uses_the_cap(plant):
    assert plant.max_preheat_temp_c == 80 and plant.max_preheat_temp_c <= plant.hp_max_delivery_temp_c


# ------------------------------------------------------------------ placement in time
def test_eligible_heat_comes_first_then_boiler_tops_up(lab_plant):
    """30 → 98 °C at 2 °C/min from 00:00: below 90 °C until minute 30, boiler-only for minutes 30–34."""
    day, st = one(lab_plant, make_step(fill=30, target=98, ramp=2))
    per_min = C_LAB * 2 * KWH
    assert st.heat_min == 34
    assert day.slots[0].eligible_kwh_th == pytest.approx(15 * per_min)
    assert day.slots[1].eligible_kwh_th == pytest.approx(15 * per_min)
    assert day.slots[0].boiler_only_kwh_th == day.slots[1].boiler_only_kwh_th == 0
    assert day.slots[2].eligible_kwh_th == pytest.approx(0, abs=1e-9)
    assert day.slots[2].boiler_only_kwh_th == pytest.approx(4 * per_min)
    assert sum(s.total_kwh_th for s in day.slots[3:]) == 0


@pytest.mark.parametrize("start, target, ramp", [
    (3, 36, 2),        # 3 minutes of heating inside one slot
    (10, 110, 2),      # 40 minutes across four slots
    (0, 60, 2),        # ends exactly on a slot boundary (15 min)
    (14, 32, 2),       # one minute, ending on the boundary
    (7, 97, 0.7),      # awkward non-integer duration
])
def test_slot_totals_equal_step_heat(lab_plant, start, target, ramp):
    day, st = one(lab_plant, make_step(fill=30, target=target, ramp=ramp, hold=23), start=start)
    assert day.total_kwh_th == pytest.approx(st.total_kwh_th, rel=1e-12)
    assert day.eligible_kwh_th == pytest.approx(st.eligible_kwh_th, rel=1e-12, abs=1e-9)


def test_heat_ending_on_a_boundary_does_not_leak_into_the_next_slot(lab_plant):
    day, _ = one(lab_plant, make_step(fill=30, target=60, ramp=2), machine="BARE")   # 15 min, no hold loss
    assert day.slots[0].total_kwh_th > 0
    assert day.slots[1].total_kwh_th == 0


def test_batch_past_midnight_wraps_into_the_same_day(lab_plant):
    step = make_step(fill=30, target=90, ramp=1, hold=30)               # 60 min ramp + 30 min hold
    day, st = one(lab_plant, step, start=23 * 60 + 30)
    assert day.batches[0].wraps_midnight
    assert any("24:00" in w for w in day.warnings)
    assert day.slots[94].total_kwh_th > 0 and day.slots[0].total_kwh_th > 0
    assert day.total_kwh_th == pytest.approx(st.total_kwh_th)
    assert day.effluent[0].slot == 4                                     # drains at 25:00 → 01:00


def test_bands_and_dispatch_split_are_two_views_of_the_same_heat(ref_day):
    for s in ref_day.slots:
        assert s.low_kwh_th + s.mid_kwh_th + s.high_kwh_th == pytest.approx(s.total_kwh_th, abs=1e-9)
        assert min(s.eligible_kwh_th, s.boiler_only_kwh_th, s.low_kwh_th, s.mid_kwh_th, s.high_kwh_th) >= 0


def test_other_slot_counts_conserve_too(lab_plant):
    book = {"r": make_recipe(make_step(fill=30, target=98, ramp=1.3, hold=40))}
    batch = [Batch("B1", "M1", "r", 800, 125)]
    totals = {n: recipes.compile_day(batch, lab_plant, book, slots_per_day=n).total_kwh_th for n in (24, 48, 96, 1440)}
    assert len({round(v, 6) for v in totals.values()}) == 1


# ------------------------------------------------------------------ effluent
def test_one_drain_per_bath_with_liquor_volume(lab_plant):
    book = {"r": make_recipe(make_step(1, "a", 30, 90, 2, hold=15, drain=85),
                             make_step(2, "b", 30, 30, 0, hold=10, drain=30))}
    day = recipes.compile_day([Batch("B1", "M1", "r", 600, 60)], lab_plant, book)
    first, second = day.effluent
    assert (first.temp_c, first.volume_m3, first.batch_id, first.step_name) == (85, 6.0, "B1", "a")
    assert first.slot == (60 + 30 + 15) // 15                            # drained at 01:45
    assert second.slot == (60 + 45 + 10) // 15
    assert second.temp_c == 30


# ------------------------------------------------------------------ whole-day behaviour
def test_empty_plan_is_a_quiet_day(lab_plant):
    day = recipes.compile_day([], lab_plant, {})
    assert len(day.slots) == 96
    assert day.total_kwh_th == 0 and day.effluent == () and day.warnings == () and day.kg_fabric == 0


def test_changeover_delays_the_next_bath(lab_plant):
    book = {"r": make_recipe(make_step(1, "a", 30, 60, 2), make_step(2, "b", 30, 60, 2))}
    gap = dataclasses.replace(lab_plant, step_changeover_min=10.0)
    steps = recipes.compile_day([Batch("B1", "M1", "r", 1000, 0)], gap, book).batches[0].steps
    assert steps[1].heat_start_min == 15 + 10
    assert recipes.batch_duration_min(book["r"], gap.machines[0], 10.0) == 50


def test_back_to_back_batches_on_one_machine_are_allowed(lab_plant):
    book = {"r": make_recipe(make_step(fill=30, target=60, ramp=2))}      # 15 min
    day = recipes.compile_day([Batch("B1", "M1", "r", 1000, 0), Batch("B2", "M1", "r", 1000, 15)], lab_plant, book)
    assert len(day.batches) == 2


def test_water_only_mode_reproduces_the_golden_case(lab_plant):
    """SPEC §9: 8 t at 1:8, four baths, water only → 54.4 GJ. Same compiler, steel/fabric/loss switched off."""
    case = config.load_golden_sanity_case()
    vat = Machine("VAT", "lab", capacity_kg=case["fabric_kg"], liquor_ratio=case["liquor_ratio"], mass_kg=0,
                  max_ramp_c_per_min=5.0, ua_kw_per_k=0.0)
    bare = dataclasses.replace(lab_plant, machines=(vat,), cp_fabric_kj_per_kg_k=0.0)
    book = {"r": make_recipe(*[make_step(i, n, t0, t1, 2.0) for i, (n, t0, t1) in enumerate(case["baths"], 1)])}
    day = recipes.compile_day([Batch("B1", "VAT", "r", case["fabric_kg"], 0)], bare, book)
    assert day.total_kwh_th * 3.6 / 1000 == pytest.approx(54.4, abs=0.1)
    by_hand = sum(recipes.bath_heat_water_only_gj(case["fabric_kg"], case["liquor_ratio"], t0, t1)
                  for _, t0, t1 in case["baths"])
    assert day.total_kwh_th * 3.6 / 1000 == pytest.approx(by_hand)


def test_recipes_are_never_altered(lab_plant):
    """Invariant 3: the compiler reports the recipe's own temperatures and the plan's own kg."""
    step = make_step(fill=30, target=98, ramp=2, hold=45, drain=95)
    day, st = one(lab_plant, step, kg=730)
    assert day.kg_fabric == 730
    assert day.effluent[0].temp_c == 95
    assert st.hold_min == 45


# ------------------------------------------------------------------ bad input is refused by name
def test_bad_batches_are_refused(lab_plant):
    book = {"r": make_recipe(make_step(fill=30, target=60, ramp=2, hold=60))}
    def compile_(*batches, book=book, plant=lab_plant):
        return recipes.compile_day(list(batches), plant, book)

    with pytest.raises(ValueError, match="B1.*positive"):
        compile_(Batch("B1", "M1", "r", 0, 0))
    with pytest.raises(ValueError, match="B1.*capacity"):
        compile_(Batch("B1", "M1", "r", 1001, 0))
    with pytest.raises(ValueError, match="B1.*unknown machine 'NOPE'"):
        compile_(Batch("B1", "NOPE", "r", 500, 0))
    with pytest.raises(ValueError, match="B1.*unknown recipe 'ghost'"):
        compile_(Batch("B1", "M1", "ghost", 500, 0))
    with pytest.raises(ValueError, match="duplicate batch id 'B1'"):
        compile_(Batch("B1", "M1", "r", 500, 0), Batch("B1", "M2", "r", 500, 0))
    with pytest.raises(ValueError, match="outside the day"):
        compile_(Batch("B1", "M1", "r", 500, 1440))


def test_overlap_on_one_machine_names_both_batches(lab_plant):
    book = {"r": make_recipe(make_step(fill=30, target=60, ramp=2, hold=60))}       # 75 min
    with pytest.raises(ValueError, match="'B1' and 'B2' overlap on machine 'M1'"):
        recipes.compile_day([Batch("B1", "M1", "r", 500, 0), Batch("B2", "M1", "r", 500, 74)], lab_plant, book)
    # same times on different machines are fine
    recipes.compile_day([Batch("B1", "M1", "r", 500, 0), Batch("B2", "M2", "r", 500, 74)], lab_plant, book)


def test_overlap_is_checked_across_midnight(lab_plant):
    book = {"r": make_recipe(make_step(fill=30, target=60, ramp=2, hold=60))}       # 75 min
    with pytest.raises(ValueError, match="overlap"):
        recipes.compile_day([Batch("LATE", "M1", "r", 500, 23 * 60 + 30), Batch("EARLY", "M1", "r", 500, 15)],
                            lab_plant, book)


def test_recipe_not_allowed_on_machine_type(plant, recipe_book):
    with pytest.raises(ValueError, match="J1.*cannot run recipe 'polyester_disperse_ht'"):
        recipes.compile_day([Batch("B1", "J1", "polyester_disperse_ht", 500, 0)], plant, recipe_book)


def test_impossible_recipe_steps_are_refused(lab_plant):
    with pytest.raises(ValueError, match="below fill"):
        one(lab_plant, make_step(fill=60, target=30))
    with pytest.raises(ValueError, match="needs heating but has ramp"):
        one(lab_plant, make_step(fill=30, target=60, ramp=0))
    with pytest.raises(ValueError, match="negative hold"):
        one(lab_plant, make_step(fill=30, target=60, hold=-1))
    with pytest.raises(ValueError, match="longer than a day"):
        one(lab_plant, make_step(fill=30, target=60, ramp=2, hold=1500))


# ------------------------------------------------------------------ property tests (seeded, no extra dependency)
def _random_case(rng):
    steps = []
    for seq in range(1, rng.randint(1, 5) + 1):
        fill = rng.choice([25, 30, 40])
        target = fill + rng.choice([0, 5, 30, 60, 65, 100])
        steps.append(make_step(seq, f"s{seq}", fill, target, rng.choice([0.7, 1, 2, 3.3]) if target > fill else 0,
                               hold=rng.choice([0, 7, 20, 45])))
    book = {"r": make_recipe(*steps)}
    batches = [Batch(f"B{i}", m, "r", rng.randint(1, 100) * 10, rng.randrange(1440))
               for i, m in enumerate(rng.sample(["M1", "M2", "SLOW", "BARE"], rng.randint(1, 4)))]
    return book, batches


def test_property_energy_is_conserved_on_random_days(lab_plant):
    rng = random.Random(4)
    for _ in range(200):
        book, batches = _random_case(rng)
        day = recipes.compile_day(batches, lab_plant, book)
        by_step = sum(s.total_kwh_th for b in day.batches for s in b.steps)
        assert day.total_kwh_th == pytest.approx(by_step, rel=1e-9, abs=1e-9)
        assert day.eligible_kwh_th + day.boiler_only_kwh_th == pytest.approx(by_step, rel=1e-9, abs=1e-9)
        assert day.eligible_kwh_th == pytest.approx(sum(b.eligible_kwh_th for b in day.batches), rel=1e-9, abs=1e-9)
        assert all(s.eligible_kwh_th >= -1e-12 and s.boiler_only_kwh_th >= -1e-12 for s in day.slots)
        assert len(day.effluent) == sum(len(b.steps) for b in day.batches)


def test_property_shifting_the_plan_rotates_the_demand(lab_plant):
    """Moving every batch k slots later moves the same heat k slots later; no total changes."""
    rng = random.Random(9)
    for _ in range(50):
        book, batches = _random_case(rng)
        k = rng.randrange(96)
        moved = [dataclasses.replace(b, planned_start_min=(b.planned_start_min + 15 * k) % 1440) for b in batches]
        a = recipes.compile_day(batches, lab_plant, book)
        b = recipes.compile_day(moved, lab_plant, book)
        for i in range(96):
            assert b.slots[(i + k) % 96].eligible_kwh_th == pytest.approx(a.slots[i].eligible_kwh_th, abs=1e-6)
            assert b.slots[(i + k) % 96].boiler_only_kwh_th == pytest.approx(a.slots[i].boiler_only_kwh_th, abs=1e-6)


def test_property_compile_is_deterministic(plant, recipe_book, ref_plan):
    assert recipes.compile_day(ref_plan.batches, plant, recipe_book) == recipes.compile_day(ref_plan.batches, plant, recipe_book)


# ------------------------------------------------------------------ small helpers kept from phase 0
def test_liquor_mass():
    assert recipes.liquor_t(8000, 8) == 64


def test_water_only_bath_heat():
    assert recipes.bath_heat_water_only_gj(8000, 8, 30, 98) == pytest.approx(18.2175, abs=1e-3)
    assert recipes.bath_heat_water_only_gj(8000, 8, 30, 30) == 0
    with pytest.raises(ValueError):
        recipes.bath_heat_water_only_gj(8000, 8, 60, 30)


# =====================================================================================================
# SPEC-derived additions (spec-tester pass). Each test cites the SPEC_MODELS.md §5 line it covers
# ("L52" = line 52 of docs/SPEC_MODELS.md); D26 supersedes the 90 °C split text on L64-65 with
# max_preheat_temp_c. Expected values are typed from the SPEC by hand; the arithmetic is in comments.
# Lab plant: 1000 kg, 1:10 → 10 t liquor; C_LAB = 44.16 MJ/K; C_BARE (no steel) = 43.16 MJ/K.
# =====================================================================================================
C_BARE = 10 * 4.186 + 1 * 1.3               # MJ/K, machine BARE: no steel
PROP = settings(deadline=10_000, max_examples=50)
CAPPED = {"max_preheat_temp_c": 80.0}      # D26: heat-pump heat credited up to 80 °C only


def run(plant, steps, kg=1000.0, machine="M1", start=0, batch_id="B1"):
    """Compile one batch of the given steps; return the CompiledDay."""
    book = {"r": make_recipe(*steps)}
    return recipes.compile_day([Batch(batch_id, machine, "r", kg, start)], plant, book)


def _by_hand_eligible_share(fill_c, target_c, preheat_c):
    """SPEC L64 with D26: (min(T_target, T_preheat) − T_fill) / (T_target − T_fill), clipped to [0, 1]."""
    if target_c <= fill_c:
        return 0.0
    return max(0.0, min(1.0, (min(target_c, preheat_c) - fill_c) / (target_c - fill_c)))


# ------------------------------------------------------------------ L52 liquor mass, L53 heat capacity
def test_liquor_t_is_kg_fabric_times_liquor_ratio_over_1000():
    """L52: m_liquor_t = kg × ratio / 1000. 1000 kg × 10 = 10 t; 250 kg × 6 = 1.5 t; 8000 × 8 = 64 t."""
    assert recipes.liquor_t(1000, 10) == pytest.approx(10.0)
    assert recipes.liquor_t(250, 6) == pytest.approx(1.5)
    assert recipes.liquor_t(8000, 8) == pytest.approx(64.0)


def test_liquor_t_of_zero_fabric_is_zero():
    """L52, boundary (assumed contract for the helper): 0 kg × ratio / 1000 = 0 t."""
    assert recipes.liquor_t(0, 8) == 0


def test_heat_capacity_adds_liquor_steel_and_fabric_mj_per_k(lab_plant):
    """L53: C = m_liquor×4.186 + m_machine×0.50 + m_fabric×1.30. 500 kg, 1:10, 2 t steel:
    5×4.186 = 20.93; 2×0.5 = 1.0; 0.5×1.3 = 0.65  →  22.58 MJ/K."""
    m1, bare = lab_plant.machines[0], lab_plant.machines[3]
    assert recipes.heat_capacity_mj_per_k(500, m1, 0.5, 1.3) == pytest.approx(22.58)
    assert recipes.heat_capacity_mj_per_k(1000, bare, 0.5, 1.3) == pytest.approx(43.16)    # 41.86 + 0 + 1.3


def test_heat_capacity_with_zero_fabric_is_the_steel_alone_mj_per_k(lab_plant):
    """L53, zero-fabric boundary (assumed contract for the helper): 0 liquor, 0 fabric, 2 t × 0.5 = 1.0 MJ/K."""
    assert recipes.heat_capacity_mj_per_k(0, lab_plant.machines[0], 0.5, 1.3) == pytest.approx(1.0)


def test_bath_fill_heat_is_c_times_delta_t_in_kwh_th(lab_plant):
    """L53: Q = C × ΔT. 500 kg M1, 30→60: 22.58 × 30 = 677.4 MJ = 677.4 / 3.6 = 188.1667 kWh_th."""
    st_ = run(lab_plant, [make_step(fill=30, target=60, ramp=2)], kg=500).batches[0].steps[0]
    assert st_.heating_kwh_th == pytest.approx(677.4 / 3.6)
    assert st_.liquor_m3 == pytest.approx(5.0)                       # L52, 500 kg × 10 / 1000


def test_one_cubic_metre_of_water_over_one_kelvin_is_1163_wh(lab_plant):
    """SPEC preamble: 1 m³ water over 1 K = 1.163 kWh_th. Water only (no steel, no fabric), 10 m³, 30→31 °C:
    10 × 1.163 = 11.63 kWh_th (the exact 4.186/3.6 gives 11.6278; the preamble rounds to 1.163)."""
    water = dataclasses.replace(lab_plant, cp_fabric_kj_per_kg_k=0.0)
    st_ = run(water, [make_step(fill=30, target=31, ramp=1)], machine="BARE").batches[0].steps[0]
    assert st_.heating_kwh_th == pytest.approx(11.63, rel=1e-3)


def test_two_baths_each_reheat_steel_and_fabric_from_fill_temperature_kwh_th(lab_plant):
    """L81 (D27): steel and fabric are heated from the fill temperature in every bath, so two identical baths
    need exactly twice one bath: 2 × 44.16 × 30 / 3.6 = 736 kWh_th."""
    one_bath = run(lab_plant, [make_step(1, "a", 30, 60)])
    two_baths = run(lab_plant, [make_step(1, "a", 30, 60), make_step(2, "b", 30, 60)])
    assert one_bath.total_kwh_th == pytest.approx(368.0)             # 44.16 × 30 / 3.6
    assert two_baths.total_kwh_th == pytest.approx(736.0)


# ------------------------------------------------------------------ L55 heating time, L74 ramp clamp
def test_heating_time_is_delta_t_over_ramp_min(lab_plant):
    """L55: (60−30)/2 = 15 min; (98−30)/2 = 34 min; nothing to heat = 0 (even with ramp 0)."""
    m1 = lab_plant.machines[0]
    assert recipes.heat_minutes(make_step(fill=30, target=60, ramp=2), m1) == pytest.approx(15)
    assert recipes.heat_minutes(make_step(fill=30, target=98, ramp=2), m1) == pytest.approx(34)
    assert recipes.heat_minutes(make_step(fill=30, target=30, ramp=0), m1) == 0


def test_effective_ramp_is_the_smaller_of_recipe_and_machine_c_per_min(lab_plant):
    """L74: ramp used = min(recipe ramp, machine max). M1 limit 5, SLOW limit 1: min(2,5)=2; min(8,5)=5; min(2,1)=1."""
    m1, slow = lab_plant.machines[0], lab_plant.machines[2]
    assert recipes.effective_ramp_c_per_min(make_step(ramp=2), m1) == 2
    assert recipes.effective_ramp_c_per_min(make_step(ramp=8), m1) == 5
    assert recipes.effective_ramp_c_per_min(make_step(ramp=2), slow) == 1
    assert recipes.heat_minutes(make_step(fill=30, target=60, ramp=2), slow) == pytest.approx(30)     # 30 K at 1 K/min


def test_clamped_ramp_keeps_the_recipe_temperatures_and_records_a_warning(lab_plant):
    """L74 + invariant 3: slowed ramp, same drain temperature, same hold, warning names the machine."""
    day = run(lab_plant, [make_step(fill=30, target=90, ramp=4, hold=10, drain=88)], machine="SLOW")
    st_ = day.batches[0].steps[0]
    assert st_.ramp_clamped and st_.heat_min == pytest.approx(60)
    assert (st_.hold_min, st_.drain_temp_c) == (10, 88)
    assert len(day.warnings) == 1 and "SLOW" in day.warnings[0]


# ------------------------------------------------------------------ L75 hold loss
def test_hold_loss_uses_hold_minutes_over_60_in_kwh_th(lab_plant):
    """L75: Q_loss = UA × max(T − T_amb, 0) × hold_min / 60. M1 UA 0.5 kW/K, 80 °C, 90 min:
    0.5 × (80 − 30) × 90/60 = 37.5 kWh_th."""
    st_ = run(lab_plant, [make_step(fill=30, target=80, hold=90)]).batches[0].steps[0]
    assert st_.hold_loss_kwh_th == pytest.approx(37.5)


def test_hold_loss_does_not_depend_on_fabric_kg(lab_plant):
    """L75: loss = UA × ΔT × t, no kg term. 200 kg and 1000 kg lose the same 15 kWh_th (0.5 × 30 × 1 h at 60 °C)."""
    light = run(lab_plant, [make_step(fill=30, target=60, hold=60)], kg=200).batches[0].steps[0]
    full = run(lab_plant, [make_step(fill=30, target=60, hold=60)], kg=1000).batches[0].steps[0]
    assert light.hold_loss_kwh_th == pytest.approx(15.0) == pytest.approx(full.hold_loss_kwh_th)


def test_zero_hold_has_zero_loss_and_a_bath_at_ambient_loses_nothing_while_heating(lab_plant):
    """L75: hold 0 → 0 kWh_th. Hold at exactly ambient (20→30 °C, ambient 30) → 0 loss, heating still 44.16×10/3.6."""
    none = run(lab_plant, [make_step(fill=30, target=60, hold=0)]).batches[0].steps[0]
    at_amb = run(lab_plant, [make_step(fill=20, target=30, hold=60)]).batches[0].steps[0]
    assert none.hold_loss_kwh_th == 0
    assert at_amb.hold_loss_kwh_th == 0
    assert at_amb.heating_kwh_th == pytest.approx(44.16 * 10 / 3.6)


def test_step_that_starts_at_its_target_still_loses_heat_while_held(lab_plant):
    """Boundary: fill = target = 60 °C, ramp 0, hold 60: no heating, no heating time, loss 0.5 × 30 × 1 = 15 kWh_th,
    all of it eligible (60 ≤ 90). L75 and PLAN E1 'target = fill'."""
    day = run(lab_plant, [make_step(fill=60, target=60, ramp=0, hold=60)])
    st_ = day.batches[0].steps[0]
    assert (st_.heating_kwh_th, st_.heat_min) == (0, 0)
    assert st_.hold_loss_kwh_th == pytest.approx(15.0)
    assert st_.eligible_kwh_th == pytest.approx(15.0) and st_.boiler_only_kwh_th == pytest.approx(0, abs=1e-9)
    assert day.total_kwh_th == pytest.approx(15.0)


# ------------------------------------------------------------------ L56 binning into slots, L76-77 placement
def test_heat_is_spread_at_constant_power_over_the_heating_minutes_kwh_th(lab_plant):
    """L55-56, L76: 30→60 at 2 °C/min starting at minute 10 heats during minutes 10-25. Slot 0 holds 5 of the 15
    minutes, slot 1 holds 10. Q = 43.16 × 30 / 3.6 = 359.6667 kWh_th (BARE, no hold loss)."""
    day = run(lab_plant, [make_step(fill=30, target=60, ramp=2)], machine="BARE", start=10)
    q = C_BARE * 30 / 3.6
    assert day.slots[0].total_kwh_th == pytest.approx(q * 5 / 15)
    assert day.slots[1].total_kwh_th == pytest.approx(q * 10 / 15)
    assert sum(s.total_kwh_th for s in day.slots[2:]) == 0


def test_hold_loss_is_spread_over_the_hold_not_the_ramp_kwh_th(lab_plant):
    """L77: hold loss spread over the hold. 30→60 at 2 °C/min (15 min) then hold 30 min on M1: ramp heat
    44.16 × 30 / 3.6 = 368 kWh_th in slot 0; loss 0.5 × 30 × 0.5 h = 7.5 kWh_th over minutes 15-45 → 3.75 in each of slots 1, 2."""
    day = run(lab_plant, [make_step(fill=30, target=60, ramp=2, hold=30)])
    assert day.slots[0].total_kwh_th == pytest.approx(368.0)
    assert day.slots[1].total_kwh_th == pytest.approx(3.75)
    assert day.slots[2].total_kwh_th == pytest.approx(3.75)
    assert sum(s.total_kwh_th for s in day.slots[3:]) == 0


def test_two_baths_run_one_after_the_other_with_changeover_between(lab_plant):
    """L73: fill → ramp → hold → drain → changeover. Two 30→60 baths at 2 °C/min (15 min), hold 5, changeover 10:
    bath 1 heats 0-15, holds to 20, machine free at 30; bath 2 starts heating at minute 30."""
    gap = dataclasses.replace(lab_plant, step_changeover_min=10.0)
    day = run(gap, [make_step(1, "a", 30, 60, 2, hold=5), make_step(2, "b", 30, 60, 2, hold=5)])
    first, second = day.batches[0].steps
    assert (first.heat_start_min, first.drain_min) == (0, 20)
    assert second.heat_start_min == 30
    assert day.batches[0].end_min == pytest.approx(60)               # 30 + 15 + 5 + 10


def test_batch_duration_is_ramp_plus_hold_plus_changeover_per_bath_min(lab_plant):
    """L73: occupancy = Σ (ramp + hold + changeover). One bath 15 + 20 + 10 = 45 min; two baths with hold 20/0 → 45 + (15 + 0 + 10) = 70."""
    m1 = lab_plant.machines[0]
    one_bath = make_recipe(make_step(fill=30, target=60, ramp=2, hold=20))
    two_baths = make_recipe(make_step(1, "a", 30, 60, 2, hold=20), make_step(2, "b", 30, 60, 2, hold=0))
    assert recipes.batch_duration_min(one_bath, m1, 10.0) == pytest.approx(45)
    assert recipes.batch_duration_min(two_baths, m1, 10.0) == pytest.approx(70)


# ------------------------------------------------------------------ L56-59 chart bands (by bath target)
@pytest.mark.parametrize("target, field", [(60, "low_kwh_th"), (75, "mid_kwh_th"), (98, "high_kwh_th")])
def test_a_whole_bath_lands_in_the_band_of_its_target(lab_plant, target, field):
    """L57-59: band_low T ≤ 60, band_mid 60 < T ≤ 90, band_high T > 90. The bath's heating and hold loss both go
    in the band of its target temperature, nothing in the other two bands (charts only, L67)."""
    day = run(lab_plant, [make_step(fill=30, target=target, ramp=2, hold=20)])
    bands = {"low_kwh_th": 0.0, "mid_kwh_th": 0.0, "high_kwh_th": 0.0}
    for s in day.slots:
        for name in bands:
            bands[name] += getattr(s, name)
    assert bands[field] == pytest.approx(day.total_kwh_th)
    assert sum(v for k, v in bands.items() if k != field) == pytest.approx(0, abs=1e-9)


# ------------------------------------------------------------------ L64-65 + D26 eligible split at max_preheat_temp_c
@pytest.mark.parametrize("fill, target, preheat", [
    (30, 80, 80), (30, 80, 90), (30, 90, 80), (30, 90, 90), (30, 130, 80), (30, 130, 90), (85, 98, 80), (80, 98, 80),
    (30, 85, 80), (50, 60, 80),
])
def test_eligible_heating_share_is_clipped_to_the_preheat_limit(lab_plant, fill, target, preheat):
    """L64 (stale 90 → D26 max_preheat_temp_c): share = (min(T, T_preheat) − fill) / (T − fill), within [0, 1].
    e.g. 30→98, limit 80: 50/68; 30→90, limit 80: 50/60; 30→80: 1; fill 80, limit 80: 0."""
    plant = dataclasses.replace(lab_plant, max_preheat_temp_c=float(preheat))
    st_ = run(plant, [make_step(fill=fill, target=target, ramp=2)]).batches[0].steps[0]
    assert st_.eligible_heating_kwh_th / st_.heating_kwh_th == pytest.approx(_by_hand_eligible_share(fill, target, preheat))


def test_fill_exactly_at_the_preheat_limit_is_all_boiler_under_d26(lab_plant):
    """L64 + D26 boundary: fill = 80 = limit, target 98: (80 − 80)/18 = 0 eligible; boiler-only = 44.16 × 18 / 3.6 = 220.8 kWh_th."""
    capped = dataclasses.replace(lab_plant, **CAPPED)
    st_ = run(capped, [make_step(fill=80, target=98, ramp=2)]).batches[0].steps[0]
    assert st_.eligible_kwh_th == pytest.approx(0, abs=1e-9)
    assert st_.boiler_only_kwh_th == pytest.approx(220.8)


def test_hold_at_exactly_90_with_nothing_to_heat_is_boiler_only_under_d26(lab_plant):
    """L65 + D26: fill = target = 90, hold 60, limit 80: no heating; loss 0.5 × 60 × 1 = 30 kWh_th, boiler-only
    (90 > 80). With the limit at 90 the same loss is eligible (90 ≤ 90)."""
    step = make_step(fill=90, target=90, ramp=0, hold=60)
    capped = run(dataclasses.replace(lab_plant, **CAPPED), [step]).batches[0].steps[0]
    open_ = run(lab_plant, [step]).batches[0].steps[0]
    assert (capped.eligible_kwh_th, capped.boiler_only_kwh_th) == (0, pytest.approx(30.0))
    assert (open_.boiler_only_kwh_th, open_.eligible_kwh_th) == (pytest.approx(0, abs=1e-9), pytest.approx(30.0))


def test_target_just_above_the_preheat_limit_puts_the_hold_loss_on_the_boiler(lab_plant):
    """L65 + D26: target 80.5, limit 80, hold 60. Heating 44.16 × 50.5 / 3.6 = 619.4667 kWh_th, eligible share 50/50.5;
    loss 0.5 × 50.5 = 25.25 kWh_th is boiler-only. Boiler-only total = 44.16 × 0.5 / 3.6 + 25.25 = 6.1333 + 25.25."""
    capped = dataclasses.replace(lab_plant, **CAPPED)
    st_ = run(capped, [make_step(fill=30, target=80.5, ramp=2, hold=60)]).batches[0].steps[0]
    assert st_.hold_loss_kwh_th == pytest.approx(25.25)
    assert st_.eligible_kwh_th == pytest.approx(44.16 * 50 / 3.6)
    assert st_.boiler_only_kwh_th == pytest.approx(44.16 * 0.5 / 3.6 + 25.25)


def test_chart_band_stays_at_the_delivery_limit_while_eligibility_moves_to_80(lab_plant):
    """L57-58, L67 + D26: a bath held at 85 °C is chart band 'mid' (60 < 85 ≤ 90) but only (80 − 30)/(85 − 30) = 50/55
    of its heating is eligible."""
    capped = dataclasses.replace(lab_plant, **CAPPED)
    st_ = run(capped, [make_step(fill=30, target=85, ramp=2)]).batches[0].steps[0]
    assert st_.band == "mid"
    assert st_.eligible_heating_kwh_th / st_.heating_kwh_th == pytest.approx(50 / 55)


def test_eligible_heat_comes_before_boiler_heat_within_the_ramp_under_d26(lab_plant):
    """L76 + D26: 30→98 at 2 °C/min with limit 80: minutes 0-25 are below 80 °C (eligible), minutes 25-34 boiler-only.
    Per minute 44.16 × 2 / 3.6 = 24.5333 kWh_th. Slot 0 (min 0-15): 15 min eligible; slot 1 (15-30): 10 eligible + 5 boiler;
    slot 2 (30-34): 4 boiler."""
    capped = dataclasses.replace(lab_plant, **CAPPED)
    day = run(capped, [make_step(fill=30, target=98, ramp=2)])
    per_min = 44.16 * 2 / 3.6
    assert day.slots[0].eligible_kwh_th == pytest.approx(15 * per_min)
    assert day.slots[1].eligible_kwh_th == pytest.approx(10 * per_min)
    assert day.slots[1].boiler_only_kwh_th == pytest.approx(5 * per_min)
    assert day.slots[2].boiler_only_kwh_th == pytest.approx(4 * per_min)


# ------------------------------------------------------------------ L62 + D17: energy split is conservative
def test_eligible_plus_boiler_only_equals_total_for_every_step_kwh_th(lab_plant):
    """L62: the split is a partition of the total. 30→130 at 2 °C/min, hold 40 on M1 under both limits:
    total = 44.16 × 100 / 3.6 + 0.5 × 100 × 40/60 = 1226.6667 + 33.3333 = 1260 kWh_th."""
    for preheat in (80.0, 90.0):
        plant = dataclasses.replace(lab_plant, max_preheat_temp_c=preheat)
        day = run(plant, [make_step(fill=30, target=130, ramp=2, hold=40)])
        st_ = day.batches[0].steps[0]
        assert st_.total_kwh_th == pytest.approx(1260.0)
        assert st_.eligible_kwh_th + st_.boiler_only_kwh_th == pytest.approx(1260.0)
        assert day.eligible_kwh_th + day.boiler_only_kwh_th == pytest.approx(1260.0)


def test_reference_day_bath_heat_and_eligible_share(ref_day):
    """L85: 'the compiler gives 52.3 GJ/day' on the reference day; D26: eligible 42.4 of 52.3 GJ at the 80 °C limit
    (81%); D27: 8,000 kg in 14 batches. Quoted to one decimal, so ±0.1 GJ."""
    total_gj = ref_day.total_kwh_th * 3.6 / 1000
    assert total_gj == pytest.approx(52.3, abs=0.1)
    assert ref_day.eligible_kwh_th * 3.6 / 1000 == pytest.approx(42.4, abs=0.1)
    assert ref_day.boiler_only_kwh_th * 3.6 / 1000 == pytest.approx(52.3 - 42.4, abs=0.15)
    assert ref_day.kg_fabric == pytest.approx(8000)
    assert len(ref_day.batches) == 14


def test_non_recipe_heat_is_not_in_the_compiled_day(ref_day, plant):
    """L84-85 + D30: dryers, stenters and similar (14 GJ/day) are not in the recipes, so the compiled day stays
    near 52.3 GJ, far below the plant's 66.3 GJ/day of useful heat."""
    assert ref_day.total_kwh_th * 3.6 / 1000 < 66.3 - 0.5 * plant.non_recipe_heat_gj_per_day


# ------------------------------------------------------------------ L60, L79 effluent
def test_every_bath_drains_once_at_its_drain_temperature_and_liquor_volume(lab_plant):
    """L60, L79: one EffluentSlot per bath, temp = recipe drain_temp_c, volume = liquor (600 kg × 10 / 1000 = 6 m³),
    cold drains included."""
    steps = [make_step(1, "hot", 30, 90, 2, hold=10, drain=85), make_step(2, "cold", 30, 30, 0, hold=5, drain=30),
             make_step(3, "warm", 30, 60, 2, hold=0, drain=55)]
    day = run(lab_plant, steps, kg=600)
    assert [(e.step_name, e.temp_c, e.volume_m3) for e in day.effluent] == [("hot", 85, 6.0), ("cold", 30, 6.0), ("warm", 55, 6.0)]


@pytest.mark.parametrize("hold, expected_slot", [(20, 2), (30, 3), (29.9, 2), (0, 1)])
def test_drain_slot_is_the_slot_containing_the_end_of_the_hold(lab_plant, hold, expected_slot):
    """L79: drain at the end of the hold. 30→60 at 2 °C/min = 15 min ramp from minute 0: drain at 15 + hold.
    35 → slot 2; 45 → slot 3 (exactly on a boundary belongs to the next slot); 44.9 → 2; 15 → slot 1."""
    day = run(lab_plant, [make_step(fill=30, target=60, ramp=2, hold=hold)])
    assert day.effluent[0].slot == expected_slot


def test_batch_ending_exactly_on_24_00_conserves_heat_and_drains_into_cyclic_slot_0(lab_plant):
    """L78: start 23:00 (1380), 15 min ramp + 45 min hold → drain at exactly minute 1440 = cyclic slot 0.
    Heat ends at 1440, so slot 0 gets none of it; ramp 368 kWh_th in slot 92, loss 0.5 × 30 × 0.75 h = 11.25 kWh_th
    spread over 1395-1440 (slots 93-95, 3.75 each). The wrap flag at exactly 24:00 is an ambiguity, not asserted."""
    day = run(lab_plant, [make_step(fill=30, target=60, ramp=2, hold=45)], start=1380)
    assert day.effluent[0].slot == 0
    assert day.slots[0].total_kwh_th == 0
    assert day.slots[92].total_kwh_th == pytest.approx(368.0)
    assert [day.slots[i].total_kwh_th for i in (93, 94, 95)] == pytest.approx([3.75] * 3)
    assert day.total_kwh_th == pytest.approx(368.0 + 11.25)


def test_heat_that_starts_one_minute_before_midnight_wraps_to_slot_0(lab_plant):
    """L78: start 1439, 15 min of heating (BARE, no loss): 1 minute in slot 95, 14 minutes in slot 0 of the same day.
    Q = 43.16 × 30 / 3.6 = 359.6667 kWh_th."""
    day = run(lab_plant, [make_step(fill=30, target=60, ramp=2)], machine="BARE", start=1439)
    q = C_BARE * 30 / 3.6
    assert day.batches[0].wraps_midnight
    assert day.slots[95].total_kwh_th == pytest.approx(q / 15)
    assert day.slots[0].total_kwh_th == pytest.approx(q * 14 / 15)
    assert day.total_kwh_th == pytest.approx(q)
    assert any("24:00" in w for w in day.warnings)


def test_last_minute_start_is_inside_the_day_but_minute_1440_is_not(lab_plant):
    """BatchPlan docs: planned_start_min within [0, 1440). 1439 compiles; -1 and 1440 are refused."""
    step = [make_step(fill=30, target=60, ramp=2)]
    run(lab_plant, step, start=1439)
    for bad in (-1, 1440):
        with pytest.raises(ValueError):
            run(lab_plant, step, start=bad)


# ------------------------------------------------------------------ whole-day: single batch, overlapping batches, order
def test_a_single_batch_compiles_to_96_slots_and_one_batch_entry(lab_plant):
    """PLAN E1: single batch. 96 slots, one BatchHeat, day total = batch total, effluent one per bath."""
    day = run(lab_plant, [make_step(fill=30, target=60, ramp=2, hold=10)])
    assert len(day.slots) == 96 and len(day.batches) == 1 and len(day.effluent) == 1
    assert day.total_kwh_th == pytest.approx(day.batches[0].total_kwh_th)
    assert day.kg_fabric == 1000


def test_two_batches_in_the_same_minute_on_different_machines_double_the_slot_heat(lab_plant):
    """L56: simultaneous batches add. Two identical 1000 kg batches on M1 and M2 at minute 0 give twice one batch
    (2 × 368 = 736 kWh_th in slot 0)."""
    book = {"r": make_recipe(make_step(fill=30, target=60, ramp=2))}
    both = recipes.compile_day([Batch("A", "M1", "r", 1000, 0), Batch("B", "M2", "r", 1000, 0)], lab_plant, book)
    assert both.slots[0].total_kwh_th == pytest.approx(736.0)
    assert both.total_kwh_th == pytest.approx(736.0)
    assert len(both.effluent) == 2


def test_overlapping_batches_on_different_machines_are_the_sum_of_each_alone(lab_plant):
    """L56 (metamorphic): batches overlapping in time on different machines compile to the per-slot sum of each alone."""
    book = {"r": make_recipe(make_step(fill=30, target=98, ramp=2, hold=20))}
    a, b = Batch("A", "M1", "r", 700, 20), Batch("B", "M2", "r", 400, 35)
    both = recipes.compile_day([a, b], lab_plant, book)
    only_a = recipes.compile_day([a], lab_plant, book)
    only_b = recipes.compile_day([b], lab_plant, book)
    for i in range(96):
        assert both.slots[i].eligible_kwh_th == pytest.approx(only_a.slots[i].eligible_kwh_th + only_b.slots[i].eligible_kwh_th, abs=1e-9)
        assert both.slots[i].boiler_only_kwh_th == pytest.approx(only_a.slots[i].boiler_only_kwh_th + only_b.slots[i].boiler_only_kwh_th, abs=1e-9)


def test_batch_order_in_the_plan_does_not_change_the_slot_demand(lab_plant):
    """Purity: the demand vector is a function of the set of batches, not the order they are listed in."""
    book = {"r": make_recipe(make_step(fill=30, target=98, ramp=2, hold=20))}
    plan = [Batch("A", "M1", "r", 700, 20), Batch("B", "M2", "r", 400, 35), Batch("C", "SLOW", "r", 100, 500)]
    forward = recipes.compile_day(plan, lab_plant, book)
    backward = recipes.compile_day(plan[::-1], lab_plant, book)
    for f, b in zip(forward.slots, backward.slots):
        assert f.eligible_kwh_th == pytest.approx(b.eligible_kwh_th, abs=1e-9)
        assert f.boiler_only_kwh_th == pytest.approx(b.boiler_only_kwh_th, abs=1e-9)


def test_batches_that_just_touch_on_one_machine_are_allowed(lab_plant):
    """PLAN E1 overlap rule, boundary: one batch occupies 15 + 60 = 75 min (no changeover); the next may start at
    minute 75 exactly, but not at 74 (existing test)."""
    book = {"r": make_recipe(make_step(fill=30, target=60, ramp=2, hold=60))}
    day = recipes.compile_day([Batch("B1", "M1", "r", 500, 0), Batch("B2", "M1", "r", 500, 75)], lab_plant, book)
    assert len(day.batches) == 2


def test_changeover_time_counts_as_machine_occupancy_for_overlap(lab_plant):
    """L73: the machine is busy through the changeover. 15 + 60 + 10 = 85 min: a second batch at 84 overlaps, at 85 does not."""
    gap = dataclasses.replace(lab_plant, step_changeover_min=10.0)
    book = {"r": make_recipe(make_step(fill=30, target=60, ramp=2, hold=60))}
    recipes.compile_day([Batch("B1", "M1", "r", 500, 0), Batch("B2", "M1", "r", 500, 85)], gap, book)
    with pytest.raises(ValueError, match="overlap"):
        recipes.compile_day([Batch("B1", "M1", "r", 500, 0), Batch("B2", "M1", "r", 500, 84)], gap, book)


def test_compile_batch_matches_the_same_batch_inside_compile_day(lab_plant):
    """L53-L79: compiling one batch directly gives the BatchHeat that compile_day reports for it."""
    book = {"r": make_recipe(make_step(1, "a", 30, 98, 2, hold=15), make_step(2, "b", 30, 60, 2, hold=5))}
    batch = Batch("B1", "M1", "r", 800, 125)
    direct = recipes.compile_batch(batch, lab_plant.machines[0], book["r"], lab_plant)
    in_day = recipes.compile_day([batch], lab_plant, book).batches[0]
    assert isinstance(direct, BatchHeat)
    assert direct == in_day


def test_compile_batch_refuses_a_load_the_machine_cannot_take(lab_plant):
    """compile_batch docstring: ValueError for a batch the machine cannot run (1001 kg in a 1000 kg machine)."""
    recipe = make_recipe(make_step(fill=30, target=60))
    with pytest.raises(ValueError):
        recipes.compile_batch(Batch("B1", "M1", "r", 1001, 0), lab_plant.machines[0], recipe, lab_plant)


# ------------------------------------------------------------------ invariant 3: recipes and throughput are hard constraints
def test_compiling_reports_the_planned_kg_and_every_recipe_value_unchanged(lab_plant):
    """Invariant 3 / D27: kg processed, each bath's hold_min, drain temperature, name and chart band come from the
    recipe and plan exactly; nothing is delayed (heating starts at the planned minute)."""
    steps = [make_step(1, "scour", 30, 95, 2, hold=40, drain=90), make_step(2, "rinse", 30, 55, 2, hold=10, drain=50)]
    day = run(lab_plant, steps, kg=730, start=100)
    bh = day.batches[0]
    assert (bh.kg_fabric, day.kg_fabric, bh.start_min) == (730, 730, 100)
    assert [s.hold_min for s in bh.steps] == [40, 10]
    assert [s.drain_temp_c for s in bh.steps] == [90, 50]
    assert [e.temp_c for e in day.effluent] == [90, 50]
    assert [s.name for s in bh.steps] == ["scour", "rinse"]
    assert [s.band for s in bh.steps] == ["high", "low"]
    assert bh.steps[0].heat_start_min == 100


def test_compile_does_not_change_its_inputs(lab_plant):
    """Purity: the plan list, the recipe book and the plant are unchanged after compiling (and frozen dataclasses
    forbid mutation); two calls give equal results."""
    book = {"r": make_recipe(make_step(fill=30, target=98, ramp=2, hold=20))}
    plan = [Batch("A", "M1", "r", 700, 20), Batch("B", "M2", "r", 400, 35)]
    plan_before, book_before, plant_before = list(plan), dict(book), lab_plant
    first = recipes.compile_day(plan, lab_plant, book)
    second = recipes.compile_day(plan, lab_plant, book)
    assert first == second
    assert plan == plan_before and book == book_before and lab_plant == plant_before


def test_two_equal_plans_give_equal_days_across_independent_objects(lab_plant):
    """Purity: equal inputs rebuilt from scratch give an equal CompiledDay (no hidden state)."""
    def build():
        return recipes.compile_day([Batch("A", "M1", "r", 700, 20)],
                                   dataclasses.replace(lab_plant), {"r": make_recipe(make_step(fill=30, target=98, ramp=2, hold=20))})
    assert build() == build()


# ------------------------------------------------------------------ units live in names
def test_compiled_result_fields_carry_units_in_their_names():
    """Invariant 6 / CLAUDE.md: every numeric field of the E1 output shapes ends in its unit (_c, _min, _kwh_th, _m3, _kg)."""
    unit = re.compile(r"_(c|min|kwh_th|m3|kg)$")
    plain = {"slot", "seq"}                       # counters, not quantities
    for cls in (StepHeat, BatchHeat, DemandSlot, EffluentSlot):
        for f in dataclasses.fields(cls):
            if f.type in ("float", "int") and f.name not in plain:
                assert unit.search(f.name) or f.name.startswith("kg_"), f"{cls.__name__}.{f.name} has no unit"


def test_recipes_function_parameters_carry_units_in_their_names():
    """Invariant 6: numeric parameters of the public E1 functions name their unit; liquor_ratio is dimensionless (kg water / kg fabric)."""
    unit = re.compile(r"_(c|min|kwh_th|m3|kg|c_per_min|kj_per_kg_k|mj_per_k)$")
    for name in ("band_of", "batch_duration_min", "bath_heat_water_only_gj", "compile_day", "compile_batch",
                 "effective_ramp_c_per_min", "heat_capacity_mj_per_k", "heat_minutes", "liquor_t"):
        for p in inspect.signature(getattr(recipes, name)).parameters.values():
            if p.annotation in ("float", "int"):
                assert unit.search(p.name) or p.name.startswith("kg_") or p.name in {"liquor_ratio", "slots_per_day"}, f"{name}({p.name})"
    assert recipes.heat_capacity_mj_per_k.__name__.endswith("_mj_per_k") and recipes.heat_minutes.__name__.endswith("minutes")


def test_heat_totals_come_back_in_kwh_th_not_mj(lab_plant):
    """SPEC preamble: 1 kWh = 3.6 MJ. 30→60 on M1 is 44.16 × 30 = 1324.8 MJ; the field must read 368 (kWh_th), not 1324.8."""
    assert run(lab_plant, [make_step(fill=30, target=60)]).total_kwh_th == pytest.approx(368.0)


# ------------------------------------------------------------------ invalid input: never a silent wrong number
def test_negative_fabric_kg_is_refused_naming_the_batch(lab_plant):
    """compile_day docstring: ValueError naming the batch for loads the machine cannot take (negative kg)."""
    with pytest.raises(ValueError, match="B1"):
        run(lab_plant, [make_step(fill=30, target=60)], kg=-5)


@pytest.mark.parametrize("kg", [math.nan, math.inf, -math.inf])
def test_non_finite_fabric_kg_is_refused(lab_plant, kg):
    """L52: m_liquor = kg × ratio / 1000 must be a real number. NaN slips past `<= 0` and `> capacity` comparisons,
    so this needs an explicit finite check (assumed contract: ValueError, no message match)."""
    with pytest.raises(ValueError):
        run(lab_plant, [make_step(fill=30, target=60)], kg=kg)


@pytest.mark.parametrize("field", ["fill_temp_c", "target_temp_c", "ramp_c_per_min", "hold_min", "drain_temp_c"])
def test_nan_step_values_are_refused(lab_plant, field):
    """L53-L60: a NaN temperature, ramp or hold must not compile to a NaN or a quiet zero (assumed contract: ValueError)."""
    bad = dataclasses.replace(make_step(fill=30, target=60, ramp=2, hold=10), **{field: math.nan})
    with pytest.raises(ValueError):
        run(lab_plant, [bad])


def test_negative_ramp_on_a_heating_step_is_refused(lab_plant):
    """L55: heating time = ΔT / ramp; a negative ramp would give negative minutes (assumed contract: ValueError)."""
    with pytest.raises(ValueError):
        run(lab_plant, [make_step(fill=30, target=60, ramp=-2)])


@pytest.mark.parametrize("ratio", [0.0, -8.0, math.nan])
def test_machine_liquor_ratio_must_be_positive(lab_plant, ratio):
    """L52: liquor ratio ≤ 0 (or NaN) gives zero/negative/NaN liquor mass (assumed contract: ValueError)."""
    bad = dataclasses.replace(lab_plant.machines[0], liquor_ratio=ratio)
    plant = dataclasses.replace(lab_plant, machines=(bad,))
    with pytest.raises(ValueError):
        run(plant, [make_step(fill=30, target=60)])


def test_machine_that_cannot_ramp_cannot_heat(lab_plant):
    """L74: min(recipe ramp, machine max) = 0 would mean infinite heating time (assumed contract: ValueError, not inf)."""
    stuck = dataclasses.replace(lab_plant.machines[0], max_ramp_c_per_min=0.0)
    with pytest.raises(ValueError):
        run(dataclasses.replace(lab_plant, machines=(stuck,)), [make_step(fill=30, target=60, ramp=2)])


def test_negative_machine_steel_mass_is_refused(lab_plant):
    """L53: m_machine_t × 0.50 would remove heat (assumed contract: ValueError)."""
    bad = dataclasses.replace(lab_plant.machines[0], mass_kg=-2000)
    with pytest.raises(ValueError):
        run(dataclasses.replace(lab_plant, machines=(bad,)), [make_step(fill=30, target=60)])


def test_non_finite_ambient_temperature_is_refused(lab_plant):
    """L75: Q_loss = UA × (T − T_amb) × t. A NaN ambient would turn every hold loss NaN (assumed contract: ValueError)."""
    with pytest.raises(ValueError):
        run(dataclasses.replace(lab_plant, ambient_temp_c=math.nan), [make_step(fill=30, target=60, hold=10)])


@pytest.mark.parametrize("n_slots", [0, -96])
def test_non_positive_slot_count_is_refused(lab_plant, n_slots):
    """L56: binning into slots needs at least one slot (assumed contract: ValueError)."""
    with pytest.raises(ValueError):
        recipes.compile_day([], lab_plant, {}, slots_per_day=n_slots)


def test_water_only_helper_refuses_non_physical_arguments():
    """L53 water-only case (assumed contract for the helper): negative kg, non-positive ratio and NaN are ValueErrors."""
    for args in [(-1, 8, 30, 60), (1000, 0, 30, 60), (1000, -8, 30, 60), (math.nan, 8, 30, 60), (1000, 8, math.nan, 60)]:
        with pytest.raises(ValueError):
            recipes.bath_heat_water_only_gj(*args)


@pytest.mark.parametrize("kg", [-1.0, math.nan])
def test_liquor_helper_refuses_negative_or_nan_fabric_kg(kg):
    """L52 (assumed contract for the helper): negative or NaN kg raises ValueError rather than a negative or NaN mass."""
    with pytest.raises(ValueError):
        recipes.liquor_t(kg, 8)


@pytest.mark.parametrize("ratio", [0.0, -1.0, math.nan])
def test_liquor_helper_refuses_non_positive_or_nan_liquor_ratio(ratio):
    """L52 (assumed contract for the helper): liquor ratio <= 0 or NaN raises ValueError."""
    with pytest.raises(ValueError):
        recipes.liquor_t(100, ratio)


def test_band_of_refuses_a_nan_target():
    """L57-59: a NaN target is in no band (assumed contract: ValueError rather than a silent 'high')."""
    with pytest.raises(ValueError):
        recipes.band_of(math.nan, 90.0)


# ------------------------------------------------------------------ hypothesis property tests (deadline 10 s, 50 examples)
@st.composite
def step_lists(draw, max_steps=3):
    """Valid recipe steps: ramp > 0 exactly when heating is needed; total occupancy stays well under a day."""
    steps = []
    for seq in range(1, draw(st.integers(1, max_steps)) + 1):
        fill = draw(st.sampled_from([20.0, 25.0, 30.0, 40.0, 55.0]))
        delta = draw(st.sampled_from([0.0, 5.0, 30.0, 60.0, 65.0, 100.0]))
        ramp = draw(st.sampled_from([0.7, 1.0, 2.0, 3.3])) if delta > 0 else 0.0
        steps.append(make_step(seq, f"s{seq}", fill, fill + delta, ramp, hold=draw(st.sampled_from([0.0, 7.0, 20.0, 45.0])),
                               drain=draw(st.sampled_from([None, 30.0]))))
    return tuple(steps)


def _bare_plant(lab_plant, n=3, max_ramp=5.0):
    """Machines with no steel and no loss, 2000 kg capacity: total heat is then strictly linear in fabric kg."""
    machines = tuple(Machine(id=f"N{i}", type="lab", capacity_kg=2000, liquor_ratio=10, mass_kg=0,
                             max_ramp_c_per_min=max_ramp, ua_kw_per_k=0.0) for i in range(1, n + 1))
    return dataclasses.replace(lab_plant, machines=machines)


def _slot_vectors(day):
    return [(s.eligible_kwh_th, s.boiler_only_kwh_th, s.low_kwh_th, s.mid_kwh_th, s.high_kwh_th) for s in day.slots]


@PROP
@given(steps=step_lists(), kg=st.integers(1, 1000), start=st.integers(0, 1439))
def test_property_doubling_fabric_kg_doubles_every_slot_on_a_machine_without_steel_or_loss(lab_plant, steps, kg, start):
    """L52-53 linearity: with m_machine = 0 and UA = 0, Q = (ratio×4.186 + 1.3) × kg/1000 × ΔT, linear in kg. 2×kg gives
    2× the heat in every slot and band (timing does not move), 2× the drained volume, the same drain temperatures."""
    plant = _bare_plant(lab_plant, 1)
    one_day = run(plant, steps, kg=kg, machine="N1", start=start)
    two_day = run(plant, steps, kg=2 * kg, machine="N1", start=start)
    for a, b in zip(_slot_vectors(one_day), _slot_vectors(two_day)):
        assert b == pytest.approx(tuple(2 * x for x in a), rel=1e-9, abs=1e-9)
    assert two_day.total_kwh_th == pytest.approx(2 * one_day.total_kwh_th, rel=1e-9, abs=1e-9)
    assert [e.volume_m3 for e in two_day.effluent] == pytest.approx([2 * e.volume_m3 for e in one_day.effluent])
    assert [e.temp_c for e in two_day.effluent] == [e.temp_c for e in one_day.effluent]
    assert [e.slot for e in two_day.effluent] == [e.slot for e in one_day.effluent]


@PROP
@given(steps=step_lists(), kg=st.integers(1, 1000), start=st.integers(0, 1439))
def test_property_total_heat_matches_the_closed_form_on_a_machine_without_steel_or_loss(lab_plant, steps, kg, start):
    """L53: Σ over baths of (ratio×4.186 + 1.3) × (kg/1000) × (T_target − T_fill) MJ, divided by 3.6 for kWh_th."""
    plant = _bare_plant(lab_plant, 1)
    expected_kwh_th = sum((10 * 4.186 + 1.3) * kg / 1000 * (s.target_temp_c - s.fill_temp_c) for s in steps) / 3.6
    assert run(plant, steps, kg=kg, machine="N1", start=start).total_kwh_th == pytest.approx(expected_kwh_th, rel=1e-9, abs=1e-9)


@PROP
@given(steps=step_lists(), a=st.integers(1, 300), d=st.integers(1, 300))
def test_property_machine_with_steel_is_affine_in_kg_with_a_hand_slope(lab_plant, steps, a, d):
    """L53: with steel and loss the heat is c0 + slope × kg (not proportional). Three equally spaced kg values are collinear,
    and the slope per kg is Σ ΔT × (ratio×4.186 + 1.3)/1000 MJ/kg = Σ ΔT × 43.16/1000 / 3.6 kWh_th per kg (lab M1, ratio 10)."""
    totals = [run(lab_plant, steps, kg=a + i * d).total_kwh_th for i in range(3)]
    slope_kwh_per_kg = sum(s.target_temp_c - s.fill_temp_c for s in steps) * (10 * 4.186 + 1.3) / 1000 / 3.6
    assert totals[1] - totals[0] == pytest.approx(d * slope_kwh_per_kg, rel=1e-9, abs=1e-9)
    assert totals[2] - totals[1] == pytest.approx(d * slope_kwh_per_kg, rel=1e-9, abs=1e-9)


@PROP
@given(steps=step_lists(), kg_a=st.integers(1, 1000), kg_b=st.integers(1, 1000),
       machine=st.sampled_from(["M1", "SLOW", "BARE"]), start=st.integers(0, 1439), preheat=st.sampled_from([80.0, 90.0]))
def test_property_eligible_plus_boiler_only_is_total_and_nothing_is_negative(lab_plant, steps, kg_a, kg_b, machine, start, preheat):
    """L62, D17/D26: eligible + boiler_only = total (per step, per batch, per day, per slot = low + mid + high), all ≥ 0,
    finite, and each step's eligible share equals the hand formula (min(T, T_preheat) − fill)/(T − fill)."""
    plant = dataclasses.replace(lab_plant, max_preheat_temp_c=preheat)
    book = {"r": make_recipe(*steps)}
    day = recipes.compile_day([Batch("B1", machine, "r", kg_a, start)], plant, book)
    ua = next(m.ua_kw_per_k for m in plant.machines if m.id == machine)
    for recipe_step, st_ in zip(steps, day.batches[0].steps):
        share = _by_hand_eligible_share(recipe_step.fill_temp_c, recipe_step.target_temp_c, preheat)
        assert st_.eligible_heating_kwh_th == pytest.approx(share * st_.heating_kwh_th, rel=1e-9, abs=1e-9)
        loss = ua * max(recipe_step.target_temp_c - plant.ambient_temp_c, 0.0) * recipe_step.hold_min / 60
        assert st_.hold_loss_kwh_th == pytest.approx(loss, rel=1e-9, abs=1e-9)
        loss_eligible = loss if recipe_step.target_temp_c <= preheat else 0.0
        assert st_.eligible_kwh_th == pytest.approx(share * st_.heating_kwh_th + loss_eligible, rel=1e-9, abs=1e-9)
        assert st_.eligible_kwh_th + st_.boiler_only_kwh_th == pytest.approx(st_.total_kwh_th, rel=1e-9, abs=1e-9)
    total = day.batches[0].total_kwh_th
    assert day.total_kwh_th == pytest.approx(total, rel=1e-9, abs=1e-9)
    assert day.eligible_kwh_th + day.boiler_only_kwh_th == pytest.approx(total, rel=1e-9, abs=1e-9)
    for s in day.slots:
        values = (s.eligible_kwh_th, s.boiler_only_kwh_th, s.low_kwh_th, s.mid_kwh_th, s.high_kwh_th)
        assert all(math.isfinite(v) and v >= -1e-9 for v in values)
        assert s.low_kwh_th + s.mid_kwh_th + s.high_kwh_th == pytest.approx(s.total_kwh_th, abs=1e-9)
    assert sum(e.volume_m3 for e in day.effluent) == pytest.approx(len(steps) * kg_a * 10 / 1000)


@PROP
@given(steps=step_lists(), kgs=st.lists(st.integers(1, 500), min_size=1, max_size=3), starts=st.lists(st.integers(0, 1439), min_size=3, max_size=3))
def test_property_scaling_every_batch_by_two_scales_the_whole_day_by_two(lab_plant, steps, kgs, starts):
    """Doubling every batch's fabric kg (machines without steel or loss, batches on separate machines, any overlap in time)
    doubles every slot's heat, the day total and the drained volume; fabric processed doubles; temperatures are unchanged."""
    plant = _bare_plant(lab_plant, 3)
    book = {"r": make_recipe(*steps)}
    def day(factor):
        return recipes.compile_day([Batch(f"B{i}", f"N{i + 1}", "r", factor * kg, starts[i]) for i, kg in enumerate(kgs)], plant, book)
    base, doubled = day(1), day(2)
    for a, b in zip(_slot_vectors(base), _slot_vectors(doubled)):
        assert b == pytest.approx(tuple(2 * x for x in a), rel=1e-9, abs=1e-9)
    assert doubled.total_kwh_th == pytest.approx(2 * base.total_kwh_th, rel=1e-9, abs=1e-9)
    assert doubled.kg_fabric == pytest.approx(2 * base.kg_fabric)
    assert sum(e.volume_m3 for e in doubled.effluent) == pytest.approx(2 * sum(e.volume_m3 for e in base.effluent))
    assert sorted(e.temp_c for e in doubled.effluent) == sorted(e.temp_c for e in base.effluent)


@PROP
@given(steps=step_lists(), kg_a=st.integers(1, 1000), kg_b=st.integers(1, 1000),
       start_a=st.integers(0, 1439), start_b=st.integers(0, 1439))
def test_property_a_day_is_the_slot_sum_of_its_batches_on_different_machines(lab_plant, steps, kg_a, kg_b, start_a, start_b):
    """L56 metamorphic: A and B on different machines (so no overlap rule) compile to the per-slot sum of each alone, in
    both the dispatcher view and the chart bands; batch order in the plan does not matter."""
    book = {"r": make_recipe(*steps)}
    a, b = Batch("A", "M1", "r", kg_a, start_a), Batch("B", "M2", "r", kg_b, start_b)
    both = recipes.compile_day([a, b], lab_plant, book)
    swapped = recipes.compile_day([b, a], lab_plant, book)
    only_a, only_b = recipes.compile_day([a], lab_plant, book), recipes.compile_day([b], lab_plant, book)
    for x, y, z, w in zip(_slot_vectors(both), _slot_vectors(only_a), _slot_vectors(only_b), _slot_vectors(swapped)):
        assert x == pytest.approx(tuple(p + q for p, q in zip(y, z)), rel=1e-9, abs=1e-9)
        assert x == pytest.approx(w, rel=1e-9, abs=1e-9)


@PROP
@given(steps=step_lists(), kg=st.integers(1, 1000), start=st.integers(0, 1439), k=st.integers(0, 95))
def test_property_moving_the_batch_k_slots_rotates_the_demand_and_changes_no_total(lab_plant, steps, kg, start, k):
    """PLAN property: start + 15k min (cyclic) rotates the demand vector by k slots; totals and effluent volumes unchanged."""
    a = run(lab_plant, steps, kg=kg, start=start)
    b = run(lab_plant, steps, kg=kg, start=(start + 15 * k) % 1440)
    assert b.total_kwh_th == pytest.approx(a.total_kwh_th, rel=1e-9, abs=1e-9)
    for i in range(96):
        assert b.slots[(i + k) % 96].eligible_kwh_th == pytest.approx(a.slots[i].eligible_kwh_th, abs=1e-6)
        assert b.slots[(i + k) % 96].boiler_only_kwh_th == pytest.approx(a.slots[i].boiler_only_kwh_th, abs=1e-6)
    assert sorted(((e.slot - k) % 96, e.temp_c, e.volume_m3) for e in b.effluent) == sorted((e.slot, e.temp_c, e.volume_m3) for e in a.effluent)


@PROP
@given(steps=step_lists(), kg=st.integers(1, 1000), start=st.integers(0, 1439), n_slots=st.sampled_from([24, 48, 96, 1440]))
def test_property_slot_resolution_does_not_change_the_day_total(lab_plant, steps, kg, start, n_slots):
    """L56: binning into slots only redistributes heat; the day total is the same at 24, 48, 96 or 1440 slots."""
    book = {"r": make_recipe(*steps)}
    batch = [Batch("B1", "M1", "r", kg, start)]
    coarse = recipes.compile_day(batch, lab_plant, book, slots_per_day=n_slots)
    assert len(coarse.slots) == n_slots
    assert coarse.total_kwh_th == pytest.approx(recipes.compile_day(batch, lab_plant, book).total_kwh_th, rel=1e-9, abs=1e-9)


@PROP
@given(delta=st.sampled_from([5.0, 30.0, 60.0, 100.0]), recipe_ramp=st.sampled_from([0.7, 1.0, 2.0, 3.3]),
       limit=st.sampled_from([0.5, 1.0, 2.0, 5.0]), hold=st.sampled_from([0.0, 20.0]))
def test_property_machine_ramp_limit_changes_the_time_not_the_energy(lab_plant, delta, recipe_ramp, limit, hold):
    """L74: ramp used = min(recipe ramp, machine limit); heating minutes = ΔT / that; energy is unchanged and a
    warning appears exactly when the recipe ramp exceeds the limit."""
    def plant_with(limit_c_per_min):
        m = dataclasses.replace(lab_plant.machines[0], max_ramp_c_per_min=limit_c_per_min)
        return dataclasses.replace(lab_plant, machines=(m,))
    step = make_step(fill=30, target=30 + delta, ramp=recipe_ramp, hold=hold)
    limited, free = run(plant_with(limit), [step]), run(plant_with(100.0), [step])
    st_ = limited.batches[0].steps[0]
    assert st_.heating_kwh_th == pytest.approx(free.batches[0].steps[0].heating_kwh_th, rel=1e-9)
    assert st_.heat_min == pytest.approx(delta / min(recipe_ramp, limit), rel=1e-9)
    assert st_.ramp_clamped == (recipe_ramp > limit)
    assert (len(limited.warnings) == 1) == (recipe_ramp > limit)


@PROP
@given(fill=st.sampled_from([20.0, 30.0, 45.0]), t1=st.sampled_from([50.0, 60.0, 75.0, 90.0]), gap=st.sampled_from([0.5, 5.0, 30.0]),
       kg=st.integers(1, 999), hold=st.sampled_from([0.0, 30.0]))
def test_property_a_hotter_target_or_more_fabric_never_needs_less_heat(lab_plant, fill, t1, gap, kg, hold):
    """Monotonicity (L53, L75): raising the target by `gap` K, or adding 1 kg of fabric, strictly raises total heat in
    kWh_th and never lowers the eligible heating (the part of the ramp below the preheat limit). The eligible total
    including hold loss may fall when the target crosses the limit (the loss turns boiler-only, L65), so it is not asserted."""
    cool = run(lab_plant, [make_step(fill=fill, target=t1, ramp=2, hold=hold)], kg=kg)
    hot = run(lab_plant, [make_step(fill=fill, target=t1 + gap, ramp=2, hold=hold)], kg=kg)
    more = run(lab_plant, [make_step(fill=fill, target=t1, ramp=2, hold=hold)], kg=kg + 1)
    assert hot.total_kwh_th > cool.total_kwh_th
    assert more.total_kwh_th > cool.total_kwh_th
    assert hot.batches[0].steps[0].eligible_heating_kwh_th >= cool.batches[0].steps[0].eligible_heating_kwh_th - 1e-9


@PROP
@given(steps=step_lists(), kg=st.integers(1, 1000), start=st.integers(0, 1439))
def test_property_compiling_never_alters_the_recipe_or_the_throughput(lab_plant, steps, kg, start):
    """Invariant 3: kg processed, each bath's hold, drain temperature, name and heating start are the plan's and recipe's
    own values; the bath count equals the recipe's; compiling twice is identical (purity)."""
    day = run(lab_plant, steps, kg=kg, start=start)
    assert day == run(lab_plant, steps, kg=kg, start=start)
    bh = day.batches[0]
    assert day.kg_fabric == bh.kg_fabric == kg and bh.start_min == start
    assert len(bh.steps) == len(steps) == len(day.effluent)
    for recipe_step, st_, e in zip(steps, bh.steps, day.effluent):
        assert (st_.name, st_.hold_min, st_.drain_temp_c) == (recipe_step.name, recipe_step.hold_min, recipe_step.drain_temp_c)
        assert e.temp_c == recipe_step.drain_temp_c and e.volume_m3 == pytest.approx(kg * 10 / 1000)
        assert st_.band == recipes.band_of(recipe_step.target_temp_c, lab_plant.hp_max_delivery_temp_c)


@PROP
@given(kg=st.integers(1, 5000), ratio=st.sampled_from([4.0, 6.0, 8.0, 10.0]), fill=st.sampled_from([20.0, 30.0]),
       delta=st.sampled_from([0.0, 10.0, 68.0]))
def test_property_water_only_bath_heat_is_the_spec_formula_and_linear_in_kg(kg, ratio, fill, delta):
    """L53 water-only: Q_gj = kg × ratio / 1000 × 4.186 × ΔT / 1000, linear in kg, zero when target = fill, never negative."""
    q = recipes.bath_heat_water_only_gj(kg, ratio, fill, fill + delta)
    assert q == pytest.approx(kg * ratio / 1000 * 4.186 * delta / 1000, rel=1e-12, abs=1e-12)
    assert q >= 0
    assert recipes.bath_heat_water_only_gj(2 * kg, ratio, fill, fill + delta) == pytest.approx(2 * q, rel=1e-12, abs=1e-12)
