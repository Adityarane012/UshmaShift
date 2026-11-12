"""E1 Recipe-to-Heat Compiler — SPEC §5, D17. Edge cases from docs/PLAN.md phase 1.

Hand numbers use the lab plant in conftest: 1000 kg at liquor 1:10 → 10 t water;
C = 10×4.186 + 2×0.5 + 1×1.3 = 44.16 MJ/K;  UA = 0.5 kW/K;  ambient 30 °C;  limit 90 °C.
"""
import dataclasses
import random

import pytest

from conftest import make_recipe, make_step
from ushma import config, recipes
from ushma.types import Batch, Machine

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
