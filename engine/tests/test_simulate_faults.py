"""SIM fault injection: simulate() and fault_kind(), written from SPEC §7a (and §7 for the fouling rule of thumb),
PROJECT §8, the types.py contract and the simulate() docstring only. Injector side of the two-sided protocol (D23, D40).

Expected values come from the SPEC and from config/ (baselines, ranges, the 22 °C-per-percentage-point rule), never from
simulate.py. Every window is derived from the reference batch plan or from the run length, not typed as a plant constant.
Each test carries a comment citing the SPEC line it checks.
"""
from __future__ import annotations

import copy
import dataclasses
import math
import re
from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from ushma import config, recipes, simulate
from ushma.types import (
    FAULT_KINDS,
    SAMPLE_INTERVAL_MIN,
    TELEMETRY_COLUMNS,
    BatchPlan,
    BatchSlipFault,
    BoilerFoulingFault,
    CondensateDumpFault,
    ExcessAirFault,
    HxFoulingFault,
    SimulationRun,
    SteamTrapFault,
)

MIN_PER_DAY = 1440
MJ_PER_KWH = 3.6                 # SPEC §7a fuel_rate row
MJ_PER_KCAL = 4.1868 / 1000      # SPEC §0 notation: 1 kcal = 4.1868 kJ
KWH_PER_GJ = 277.78              # SPEC §0 notation
COLUMNS = tuple(name for name, _ in TELEMETRY_COLUMNS)
ALL_BUT_TIME = tuple(c for c in COLUMNS if c != "time_min")
ROOT = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ helpers
@pytest.fixture(scope="module")
def fc():
    return config.load_fault_config()


def run_sim(plant, plan, faults=(), seed=0, n_days=1, **kw) -> SimulationRun:
    return simulate.simulate(plant, plan, faults, seed, n_days=n_days, **kw)


@pytest.fixture(scope="module")
def control(plant, ref_plan):
    return run_sim(plant, ref_plan, (), 0, 1)


@pytest.fixture(scope="module")
def control3(plant, ref_plan):
    return run_sim(plant, ref_plan, (), 0, 3)


def changed_channels(a: SimulationRun, b: SimulationRun) -> set[str]:
    return {c for c in COLUMNS if a.telemetry[c] != b.telemetry[c]}


def get_batch(plan, batch_id):
    return next(b for b in plan.batches if b.id == batch_id)


def mini_plan(*batches) -> BatchPlan:
    return BatchPlan(id="t", provenance="simulated", batches=tuple(batches))


def expected_fuel_kg_per_h(load_kw_th, stack_rise_c, plant, fc):
    """SPEC §7a fuel_rate row with the §7 rule of thumb: eta = eta_base - (rise / K-per-pp) / 100."""
    eta = plant.boiler_eff_base - stack_rise_c / fc.fouling_stack_rise_c_per_efficiency_pp / 100.0
    gcv_mj_per_kg = plant.coal_gcv_kcal_per_kg * MJ_PER_KCAL
    return load_kw_th / eta * MJ_PER_KWH / gcv_mj_per_kg


def assert_fuel_follows_load(run, plant, fc):
    """fuel = load / eta x 3.6 / GCV at every sample, eta lowered only by the stack rise above the baseline."""
    t = run.telemetry
    for load, stack, fuel in zip(t["boiler_load_kw_th"], t["stack_temp_c"], t["fuel_rate_kg_per_h"]):
        assert fuel == pytest.approx(expected_fuel_kg_per_h(load, stack - fc.stack_temp_c, plant, fc), rel=1e-9)


def mid(fc, key):
    r = fc.ranges[key]
    return (r.min + r.max) / 2.0


# kind -> builder(start, end) with a valid magnitude, for window and validity tests
def _builders(plant, ref_plan, fc):
    machine = get_batch(ref_plan, "B04").machine_id
    return {
        "excess_air": lambda s, e: ExcessAirFault(s, e, mid(fc, "excess_air.o2_rise_pct")),
        "condensate_dump": lambda s, e: CondensateDumpFault(s, e, mid(fc, "condensate_dump.return_drop_pct")),
        "steam_trap": lambda s, e: SteamTrapFault(s, e, "open", mid(fc, "steam_trap.return_drop_pct")),
        "hx_fouling": lambda s, e: HxFoulingFault(s, e, machine, 0.5),
        "boiler_fouling": lambda s, e: BoilerFoulingFault(s, e, mid(fc, "boiler_fouling.stack_rise_c")),
        "batch_slip": lambda s, e: BatchSlipFault(s, e, ("B01",), 30),
    }


@pytest.fixture(scope="module")
def builders(plant, ref_plan, fc):
    return _builders(plant, ref_plan, fc)


# Reference-plan facts, all derived from the plan and E1 (an independent module), not typed.
@pytest.fixture(scope="module")
def h1(ref_plan, ref_day):
    """The machine of B04, its first two batches, and B04's first ramp as compiled by E1."""
    b04 = get_batch(ref_plan, "B04")
    on_machine = sorted((b for b in ref_plan.batches if b.machine_id == b04.machine_id),
                        key=lambda b: b.planned_start_min)
    assert on_machine[0].id == "B04" and len(on_machine) >= 2
    heat = next(b for b in ref_day.batches if b.batch_id == "B04")
    step0 = heat.steps[0]
    return dict(machine=b04.machine_id, start=b04.planned_start_min, next_start=on_machine[1].planned_start_min,
                ctrl_end=heat.end_min, ramp_start=step0.heat_start_min, ramp_min=step0.heat_min,
                ramp_clamped=step0.ramp_clamped)


# ================================================================== shape and column contract (§7a Shape, table)
def test_columns_set_and_order_equal_telemetry_columns(control):
    # §7a table: one key per TELEMETRY_COLUMNS name, in order
    assert tuple(control.telemetry) == COLUMNS


def test_every_column_has_n_days_times_1440_samples(control, control3):
    # §7a Shape: each column is n_days x 1440 long
    assert all(len(v) == MIN_PER_DAY for v in control.telemetry.values())
    assert all(len(v) == 3 * MIN_PER_DAY for v in control3.telemetry.values())
    assert control3.n_days == 3 and control.n_days == 1


def test_time_min_runs_zero_to_end_in_sample_interval_steps(control3):
    # §7a table time_min: integer minutes since the start of the run, step 1 (SAMPLE_INTERVAL_MIN)
    t = control3.telemetry["time_min"]
    assert t == tuple(range(0, 3 * MIN_PER_DAY, SAMPLE_INTERVAL_MIN))
    assert all(float(x).is_integer() for x in t)


def test_sample_interval_is_one_minute():
    # §7a Shape: "Sample interval: 1 minute"
    assert SAMPLE_INTERVAL_MIN == 1


def test_units_live_in_column_names():
    # CLAUDE.md invariant 6 / §7a table: every non-bare column name ends in its unit
    assert all(re.search(r"_(min|kw_th|c|pct|kg_per_h|frac)$", name) for name in COLUMNS)


def test_no_nan_in_a_normal_run(control, control3):
    # §7a NaN convention: this version of the simulator emits no NaN
    for run in (control, control3):
        assert all(not math.isnan(x) for col in run.telemetry.values() for x in col)


def test_no_nan_with_every_kind_of_fault_active(plant, ref_plan, builders):
    # §7a NaN convention: no NaN emitted even with faults
    faults = tuple(b(100, 900) for b in builders.values())
    run = run_sim(plant, ref_plan, faults)
    assert all(not math.isnan(x) for col in run.telemetry.values() for x in col)


def test_columns_are_plain_tuples_of_numbers(control):
    # types.SimulationRun: "plain tuples"; two runs compare with ==
    assert all(isinstance(v, tuple) for v in control.telemetry.values())
    assert all(isinstance(x, (int, float)) for v in control.telemetry.values() for x in v)


def test_simulation_run_is_frozen(control):
    # types.SimulationRun is "a frozen object"
    with pytest.raises(dataclasses.FrozenInstanceError):
        control.seed = 99  # type: ignore[misc]


def test_run_echoes_seed_and_n_days(plant, ref_plan):
    # simulate() docstring: ".seed, .n_days echoed back"
    run = run_sim(plant, ref_plan, (), seed=17, n_days=2)
    assert (run.seed, run.n_days) == (17, 2)


# ================================================================== the fault-free model (§7a "No random noise")
def test_no_fault_channels_equal_baselines_everywhere(control, plant, fc):
    # §7a: with no fault every channel equals its fault-free value; the other channels except fuel are constant
    t = control.telemetry
    assert set(t["stack_temp_c"]) == {fc.stack_temp_c}
    assert set(t["o2_pct"]) == {fc.o2_pct}
    assert set(t["condensate_return_pct"]) == {fc.condensate_return_pct}
    assert set(t["ambient_temp_c"]) == {plant.ambient_temp_c}
    assert set(t["ramp_attainment_frac"]) == {1.0}   # §7a table: 1 when none is slowed


def test_no_fault_load_integrates_to_compiled_heat_over_distribution_efficiency(control, plant, ref_day):
    # §7a table boiler_load_kw_th = (compiled recipe heat + non-recipe heat) / eta_distribution; one-minute samples
    expected_kwh = (ref_day.total_kwh_th + plant.non_recipe_heat_gj_per_day * KWH_PER_GJ) / plant.distribution_eff_base
    assert sum(control.telemetry["boiler_load_kw_th"]) / 60.0 == pytest.approx(expected_kwh, rel=1e-3)


def test_no_fault_load_is_positive_and_varies_with_recipes(control):
    # §7a: load follows the compiled recipes (so it is not flat) and is a positive power
    load = control.telemetry["boiler_load_kw_th"]
    assert min(load) > 0.0 and max(load) > min(load)


def test_no_fault_fuel_rate_follows_load(control, plant, fc):
    # §7a table fuel_rate_kg_per_h = load / eta_boiler x 3.6 / GCV, eta_boiler = boiler_eff_base with no fault
    assert_fuel_follows_load(control, plant, fc)


def test_stack_and_o2_do_not_depend_on_load(control):
    # §7a: stack temperature and O2 do not depend on load in this version; the load varies, they do not
    assert len(set(control.telemetry["boiler_load_kw_th"])) > 1
    assert len(set(control.telemetry["stack_temp_c"])) == 1 and len(set(control.telemetry["o2_pct"])) == 1


def test_baselines_come_from_fault_config(plant, ref_plan, fc):
    # types.FaultConfig: fault-free baselines are config, not code (invariant 7); fault_config argument overrides
    other = dataclasses.replace(fc, stack_temp_c=fc.stack_temp_c + 30.0, o2_pct=fc.o2_pct + 1.0,
                                condensate_return_pct=fc.condensate_return_pct - 10.0)
    t = run_sim(plant, ref_plan, (), fault_config=other).telemetry
    assert set(t["stack_temp_c"]) == {other.stack_temp_c}
    assert set(t["o2_pct"]) == {other.o2_pct}
    assert set(t["condensate_return_pct"]) == {other.condensate_return_pct}


def test_default_fault_config_and_recipes_are_the_config_files(plant, ref_plan, recipe_book, fc, control):
    # simulate() docstring: recipes=None loads config/recipes.yaml; fault_config=None loads config/faults.yaml
    explicit = run_sim(plant, ref_plan, (), recipes=recipe_book, fault_config=fc)
    assert explicit.telemetry == control.telemetry


def test_fouling_rule_of_thumb_comes_from_config(plant, ref_plan, fc):
    # §7: ~1 % per K-per-pp stack rise; the K-per-pp figure is config (FaultConfig.fouling_stack_rise_c_per_efficiency_pp)
    other = dataclasses.replace(fc, fouling_stack_rise_c_per_efficiency_pp=fc.fouling_stack_rise_c_per_efficiency_pp / 2)
    run = run_sim(plant, ref_plan, (BoilerFoulingFault(100, 400, 30.0),), fault_config=other)
    assert_fuel_follows_load(run, plant, other)


# ================================================================== §7a fault kinds: direction and channel isolation
def test_fault_kind_names(builders):
    # simulate.fault_kind docstring: excess_air | condensate_dump | steam_trap | hx_fouling | boiler_fouling | batch_slip
    assert FAULT_KINDS == ("excess_air", "condensate_dump", "steam_trap", "hx_fouling", "boiler_fouling", "batch_slip")
    for kind, build in builders.items():
        assert simulate.fault_kind(build(10, 20)) == kind


def test_steam_trap_kind_for_both_modes():
    # §7a steam_trap row: both `mode` values are the steam_trap kind
    assert {simulate.fault_kind(SteamTrapFault(0, 10, m, 5.0)) for m in ("open", "closed")} == {"steam_trap"}


def test_excess_air_raises_o2_in_window_only_and_no_other_channel(plant, ref_plan, control, fc):
    # §7a excess_air row: o2_pct up for the window; no other channel changes (no efficiency or fuel effect)
    rise = mid(fc, "excess_air.o2_rise_pct")
    run = run_sim(plant, ref_plan, (ExcessAirFault(200, 500, rise),))
    o2, base = run.telemetry["o2_pct"], control.telemetry["o2_pct"]
    assert all(o2[m] == pytest.approx(base[m] + rise) for m in range(200, 500))
    assert all(o2[m] == base[m] for m in list(range(0, 200)) + list(range(500, MIN_PER_DAY)))
    assert changed_channels(run, control) == {"o2_pct"}


def test_condensate_dump_lowers_return_in_window_only_and_no_other_channel(plant, ref_plan, control, fc):
    # §7a condensate_dump row: condensate_return_pct down for the window; no other channel changes
    drop = mid(fc, "condensate_dump.return_drop_pct")
    run = run_sim(plant, ref_plan, (CondensateDumpFault(200, 500, drop),))
    ret, base = run.telemetry["condensate_return_pct"], control.telemetry["condensate_return_pct"]
    assert all(ret[m] == pytest.approx(base[m] - drop) for m in range(200, 500))
    assert all(ret[m] == base[m] for m in list(range(0, 200)) + list(range(500, MIN_PER_DAY)))
    assert changed_channels(run, control) == {"condensate_return_pct"}


@pytest.mark.parametrize("mode", ["open", "closed"])
def test_steam_trap_lowers_return_in_window_only_for_both_modes(plant, ref_plan, control, fc, mode):
    # §7a steam_trap row: condensate_return_pct down for the window, for both modes; no other channel changes
    drop = mid(fc, "steam_trap.return_drop_pct")
    run = run_sim(plant, ref_plan, (SteamTrapFault(200, 500, mode, drop),))
    ret, base = run.telemetry["condensate_return_pct"], control.telemetry["condensate_return_pct"]
    assert all(ret[m] == pytest.approx(base[m] - drop) for m in range(200, 500))
    assert all(ret[m] == base[m] for m in list(range(0, 200)) + list(range(500, MIN_PER_DAY)))
    assert changed_channels(run, control) == {"condensate_return_pct"}


def test_steam_trap_open_and_closed_look_alike(plant, ref_plan, fc):
    # §7a steam_trap row: "there is no trap-ΔT channel, so open and closed look alike"
    drop = mid(fc, "steam_trap.return_drop_pct")
    a = run_sim(plant, ref_plan, (SteamTrapFault(200, 500, "open", drop),))
    b = run_sim(plant, ref_plan, (SteamTrapFault(200, 500, "closed", drop),))
    assert a.telemetry == b.telemetry


def test_steam_trap_and_dump_of_equal_size_look_alike(plant, ref_plan):
    # §7a: both lower condensate_return_pct only; identical size and window -> identical telemetry
    a = run_sim(plant, ref_plan, (CondensateDumpFault(200, 500, 12.0),))
    b = run_sim(plant, ref_plan, (SteamTrapFault(200, 500, "open", 12.0),))
    assert a.telemetry == b.telemetry


def test_hx_fouling_slows_ramps_of_batches_starting_in_window(plant, ref_plan, control, h1):
    # §7a hx_fouling row: ramp_attainment_frac < 1 while the fouled machine heats a bath (batch starts inside window)
    s = h1["start"]
    run = run_sim(plant, ref_plan, (HxFoulingFault(s - 10, s + 10, h1["machine"], 0.5),))
    att = run.telemetry["ramp_attainment_frac"]
    assert min(att) < 1.0
    ramp_minutes = range(int(h1["ramp_start"]) + 1, int(h1["ramp_start"] + h1["ramp_min"]) - 1)
    assert all(att[m] < 1.0 for m in ramp_minutes)
    assert all(att[m] == 1.0 for m in range(0, s))                 # nothing is slowed before the fouled batch starts
    assert all(att[m] == 1.0 for m in range(h1["next_start"], MIN_PER_DAY))   # nor after it, later batches unaffected


def test_hx_fouling_attainment_equals_factor_on_a_clamped_ramp(plant, ref_plan, h1):
    # §7a ramp_attainment_frac = achieved / compiled; types.HxFoulingFault: achieved = ramp_factor x machine maximum.
    # A step E1 clamped to the machine limit has compiled ramp = the maximum, so attainment is the factor itself.
    assert h1["ramp_clamped"], "precondition: first step of B04 is clamped to the machine limit"
    s, f = h1["start"], 0.5
    att = run_sim(plant, ref_plan, (HxFoulingFault(s - 10, s + 10, h1["machine"], f),)).telemetry["ramp_attainment_frac"]
    assert min(att) == pytest.approx(f, abs=1e-9)
    assert all(a >= f - 1e-9 for a in att)
    assert all(att[m] == pytest.approx(f, abs=1e-9)
               for m in range(int(h1["ramp_start"]) + 1, int(h1["ramp_start"] + h1["ramp_min"]) - 1))


def test_hx_fouling_lowers_load_during_the_ramp_and_changes_no_unrelated_channel(plant, ref_plan, control, h1):
    # §7a hx_fouling row: boiler_load_kw_th is lower during their ramps; stack, O2, ambient, condensate untouched
    s = h1["start"]
    run = run_sim(plant, ref_plan, (HxFoulingFault(s - 10, s + 10, h1["machine"], 0.5),))
    first = range(int(h1["ramp_start"]), int(h1["ramp_start"] + h1["ramp_min"]))
    assert all(run.telemetry["boiler_load_kw_th"][m] < control.telemetry["boiler_load_kw_th"][m] for m in first)
    assert {"ramp_attainment_frac", "boiler_load_kw_th"} <= changed_channels(run, control)
    assert changed_channels(run, control) <= {"ramp_attainment_frac", "boiler_load_kw_th", "fuel_rate_kg_per_h"}


def test_hx_fouling_batch_lasts_longer_and_heat_arrives_later(plant, ref_plan, control, h1):
    # §7a hx_fouling row: its batches last longer, so the heat arrives later
    s = h1["start"]
    run = run_sim(plant, ref_plan, (HxFoulingFault(s - 10, s + 10, h1["machine"], 0.5),))
    load, base = run.telemetry["boiler_load_kw_th"], control.telemetry["boiler_load_kw_th"]
    end = int(math.ceil(h1["ctrl_end"]))
    assert any(load[m] > base[m] for m in range(end, h1["next_start"]))     # still drawing heat after the planned end
    first_end = int(h1["ramp_start"] + h1["ramp_min"])
    assert sum(load[:first_end]) < sum(base[:first_end])                      # less heat delivered by the planned end of ramp 1
    assert load[:s] == base[:s]                                               # nothing happens before the batch starts


def test_hx_fouling_slows_every_ramp_of_the_batch_not_only_the_first(plant, ref_plan, h1):
    # §7a hx_fouling row: "affects batches that start inside the window", so ramps after the window ends are slowed too
    s = h1["start"]
    att = run_sim(plant, ref_plan, (HxFoulingFault(s, s + 1, h1["machine"], 0.5),)).telemetry["ramp_attainment_frac"]
    later = range(int(h1["ramp_start"] + h1["ramp_min"]) + 60, h1["next_start"])
    assert any(att[m] < 1.0 for m in later)


def test_hx_fouling_does_not_touch_later_batch_outside_window(plant, ref_plan, control, h1):
    # §7a hx_fouling row: only batches that START inside the window; the next batch on the machine runs as in the control
    s = h1["start"]
    run = run_sim(plant, ref_plan, (HxFoulingFault(s - 10, s + 10, h1["machine"], 0.5),))
    n = h1["next_start"]
    for c in ALL_BUT_TIME:
        assert run.telemetry[c][n:] == control.telemetry[c][n:]


def test_hx_fouling_window_without_a_batch_start_has_no_symptom(plant, ref_plan, control, h1):
    # §7a: a fault in `truth` may have no visible symptom, e.g. a heat-exchanger window holding no batch start
    f = HxFoulingFault(h1["start"] + 1, h1["next_start"], h1["machine"], 0.5)
    run = run_sim(plant, ref_plan, (f,))
    assert run.telemetry == control.telemetry
    assert run.truth == (f,)


def test_hx_fouling_window_ending_exactly_at_batch_start_has_no_symptom(plant, ref_plan, control, h1):
    # §7a hx_fouling + [start_min, end_min): the batch STARTS at end_min, which is outside the half-open window
    run = run_sim(plant, ref_plan, (HxFoulingFault(h1["start"] - 20, h1["start"], h1["machine"], 0.5),))
    assert run.telemetry == control.telemetry


def test_hx_fouling_window_starting_at_batch_start_is_inside(plant, ref_plan, control, h1):
    # §7a hx_fouling + [start_min, end_min): single-minute window [s, s+1) holds the batch start, so it has a symptom
    run = run_sim(plant, ref_plan, (HxFoulingFault(h1["start"], h1["start"] + 1, h1["machine"], 0.5),))
    assert min(run.telemetry["ramp_attainment_frac"]) < 1.0


def test_hx_fouling_window_that_overlaps_a_running_batch_but_not_its_start_has_no_symptom(plant, ref_plan, control, h1):
    # §7a hx_fouling row: "batches that START inside the window"; B04 started before this window opens
    run = run_sim(plant, ref_plan, (HxFoulingFault(h1["start"] + 5, h1["start"] + 100, h1["machine"], 0.5),))
    assert run.telemetry == control.telemetry


def test_hx_fouling_on_a_machine_with_no_batch_start_in_window_has_no_symptom(plant, ref_plan, control, h1):
    # §7a: no symptom when the window holds no start; here another machine has no start in B04's window either
    other = next(m.id for m in plant.machines if m.id != h1["machine"]
                 and not any(b.machine_id == m.id and h1["start"] - 10 <= b.planned_start_min < h1["start"] + 10
                             for b in ref_plan.batches))
    run = run_sim(plant, ref_plan, (HxFoulingFault(h1["start"] - 10, h1["start"] + 10, other, 0.5),))
    assert run.telemetry == control.telemetry


def test_hx_fouling_full_factor_is_no_slowdown(plant, ref_plan, control, h1):
    # types.HxFoulingFault: 0 < f <= 1 of the maximum ramp; f = 1 is the full ramp, so nothing is slowed
    s = h1["start"]
    run = run_sim(plant, ref_plan, (HxFoulingFault(s - 10, s + 10, h1["machine"], 1.0),))
    assert run.telemetry == control.telemetry


def test_hx_fouling_never_reduces_the_heat_delivered(plant, ref_plan, control, h1):
    # invariant 3 proxy (telemetry has no kg column): a slower ramp may not skip heat, total boiler energy does not fall
    s = h1["start"]
    run = run_sim(plant, ref_plan, (HxFoulingFault(s - 10, s + 10, h1["machine"], 0.5),))
    assert sum(run.telemetry["boiler_load_kw_th"]) >= sum(control.telemetry["boiler_load_kw_th"]) * (1 - 1e-9)


def test_hx_fouling_on_two_machines_attainment_is_the_lowest_among_machines(plant, ref_plan, control):
    # §7a ramp_attainment_frac: lowest among machines ramping now; run-wide minimum is the smaller factor
    first = {b.machine_id: b for b in ref_plan.batches}
    h1_id, h2_id = get_batch(ref_plan, "B04").machine_id, get_batch(ref_plan, "B01").machine_id
    assert h1_id != h2_id
    faults = (HxFoulingFault(0, MIN_PER_DAY, h1_id, 0.5), HxFoulingFault(0, MIN_PER_DAY, h2_id, 0.25))
    att = run_sim(plant, ref_plan, faults).telemetry["ramp_attainment_frac"]
    assert min(att) == pytest.approx(0.25, abs=1e-9)
    assert all(a >= 0.25 - 1e-9 for a in att)
    assert first  # plan not empty


def test_boiler_fouling_raises_stack_gradually_and_cleaning_returns_it_in_one_step(plant, ref_plan, control, fc):
    # §7a boiler_fouling row: stack_temp_c up gradually (monotone); end of window is a cleaning, back to normal in one step
    rise, a, b = 40.0, 300, 700
    run = run_sim(plant, ref_plan, (BoilerFoulingFault(a, b, rise),))
    stack = run.telemetry["stack_temp_c"]
    base = fc.stack_temp_c
    assert all(stack[m] == base for m in list(range(0, a)) + list(range(b, MIN_PER_DAY)))
    window = stack[a:b]
    assert all(x2 >= x1 for x1, x2 in zip(window, window[1:]))            # monotone
    assert window[-1] > window[0] >= base
    assert stack[b - 1] == pytest.approx(base + rise)                      # types.BoilerFoulingFault: full rise at the last minute
    assert stack[b] == base                                               # cleaning: normal again at end_min


def test_boiler_fouling_rise_is_linear(plant, ref_plan, fc):
    # types.BoilerFoulingFault: "climbs linearly" to stack_rise_c
    a, b = 300, 700
    stack = run_sim(plant, ref_plan, (BoilerFoulingFault(a, b, 40.0),)).telemetry["stack_temp_c"][a:b]
    steps = [y - x for x, y in zip(stack, stack[1:])]
    assert all(s == pytest.approx(steps[0], abs=1e-9) for s in steps) and steps[0] > 0


def test_boiler_fouling_leaves_load_o2_and_other_channels_unchanged(plant, ref_plan, control):
    # §7a boiler_fouling row: stack up "at unchanged load and o2_pct"; only stack and fuel rate change
    run = run_sim(plant, ref_plan, (BoilerFoulingFault(300, 700, 40.0),))
    assert changed_channels(run, control) == {"stack_temp_c", "fuel_rate_kg_per_h"}
    assert run.telemetry["boiler_load_kw_th"] == control.telemetry["boiler_load_kw_th"]


def test_boiler_fouling_raises_fuel_rate_at_unchanged_load_and_returns_in_one_step(plant, ref_plan, control, fc):
    # §7a boiler_fouling row + efficiency link: fuel_rate up at unchanged load, per the §7 ~1 % per ~22 °C rule;
    # both return to normal at the window end
    a, b = 300, 700
    run = run_sim(plant, ref_plan, (BoilerFoulingFault(a, b, 40.0),))
    fuel, base = run.telemetry["fuel_rate_kg_per_h"], control.telemetry["fuel_rate_kg_per_h"]
    assert all(fuel[m] > base[m] for m in range(a + 1, b))
    assert fuel[b - 1] > base[b - 1]
    assert all(fuel[m] == base[m] for m in list(range(0, a)) + list(range(b, MIN_PER_DAY)))
    assert_fuel_follows_load(run, plant, fc)


def test_boiler_fouling_single_minute_window_shows_the_full_rise(plant, ref_plan, control, fc):
    # types.BoilerFoulingFault: full rise at the LAST minute of the window; a one-minute window is only that minute
    run = run_sim(plant, ref_plan, (BoilerFoulingFault(500, 501, 35.0),))
    stack = run.telemetry["stack_temp_c"]
    assert stack[500] == pytest.approx(fc.stack_temp_c + 35.0)
    assert stack[499] == fc.stack_temp_c and stack[501] == fc.stack_temp_c
    assert sum(1 for x in stack if x != fc.stack_temp_c) == 1


def test_boiler_fouling_over_several_days_keeps_rising_across_midnight(plant, ref_plan, fc):
    # simulate() docstring: "Slow faults need several days to be visible"; one window can span days, monotone throughout
    n = 3 * MIN_PER_DAY
    stack = run_sim(plant, ref_plan, (BoilerFoulingFault(0, n, 50.0),), n_days=3).telemetry["stack_temp_c"]
    assert all(y >= x for x, y in zip(stack, stack[1:]))
    assert stack[-1] == pytest.approx(fc.stack_temp_c + 50.0)


def test_batch_slip_shifts_the_load_profile_later_by_the_delay(plant, ref_plan, control):
    # §7a batch_slip row: the named batch starts late, the boiler_load_kw_th profile shifts later; plan has one batch
    a = dataclasses.replace(get_batch(ref_plan, "B02"))
    delay = 60
    solo = mini_plan(a)
    base = run_sim(plant, solo)
    slipped = run_sim(plant, solo, (BatchSlipFault(0, 1, ("B02",), delay),))
    n = MIN_PER_DAY
    for c in ("boiler_load_kw_th", "fuel_rate_kg_per_h"):
        assert all(slipped.telemetry[c][m] == pytest.approx(base.telemetry[c][(m - delay) % n]) for m in range(n))
    assert changed_channels(slipped, base) == {"boiler_load_kw_th", "fuel_rate_kg_per_h"}   # no other channel changes


def test_batch_slip_leaves_unnamed_batches_alone(plant, ref_plan, control):
    # §7a batch_slip row: only the named batches start late; before the earliest named batch starts nothing differs
    named = get_batch(ref_plan, "B09")
    run = run_sim(plant, ref_plan, (BatchSlipFault(0, 1, ("B09",), 45),))
    s = named.planned_start_min
    for c in ALL_BUT_TIME:
        assert run.telemetry[c][:s] == control.telemetry[c][:s]
    assert run.telemetry["boiler_load_kw_th"] != control.telemetry["boiler_load_kw_th"]


def test_batch_slip_changes_only_load_and_fuel_channels(plant, ref_plan, control, fc):
    # §7a batch_slip row: "no other channel changes"; fuel rate follows the load so it moves with it
    run = run_sim(plant, ref_plan, (BatchSlipFault(0, 1, ("B03", "B09"), 60),))
    assert changed_channels(run, control) == {"boiler_load_kw_th", "fuel_rate_kg_per_h"}
    assert_fuel_follows_load(run, plant, fc)


def test_batch_slip_pushes_the_next_batch_on_the_same_machine(plant, ref_plan):
    # §7a batch_slip row: "a later batch on the same machine may be pushed back too" (simulate docstring: a batch
    # never starts before its machine is free). b follows a on one jet with a small gap; slip a. Control for the push:
    # the same b on the identical second jet (type, size and ramp equal), which nothing pushes.
    rb = config.load_recipes()
    a = get_batch(ref_plan, "B02")                                   # on J6, a jet
    twin = next(m for m in plant.machines if m.id != a.machine_id and m.type == "jet")
    assert next(m for m in plant.machines if m.id == a.machine_id).mass_kg == twin.mass_kg   # precondition: identical jets
    heat_a = recipes.compile_day((a,), plant, rb).batches[0]
    gap, delay, n = 10, 60, MIN_PER_DAY
    b_start = int(math.ceil(heat_a.end_min)) + gap
    b_same = dataclasses.replace(get_batch(ref_plan, "B05"), id="B99", machine_id=a.machine_id, planned_start_min=b_start)
    b_twin = dataclasses.replace(b_same, machine_id=twin.id)
    recipes.compile_day((a, b_same), plant, rb)                        # precondition: the unslipped plan is workable
    slip = (BatchSlipFault(0, 1, ("B02",), delay),)
    pushed = run_sim(plant, mini_plan(a, b_same), slip).telemetry["boiler_load_kw_th"]
    free = run_sim(plant, mini_plan(a, b_twin), slip).telemetry["boiler_load_kw_th"]
    # b not pushed: a shifted by the delay, b where planned (framework check of the whole-minute shifts)
    la = run_sim(plant, mini_plan(a)).telemetry["boiler_load_kw_th"]
    lb = run_sim(plant, mini_plan(b_twin)).telemetry["boiler_load_kw_th"]
    base = la[0]
    assert all(free[m] == pytest.approx(base + (la[(m - delay) % n] - base) + (lb[m] - base), abs=1e-6) for m in range(n))
    # b pushed: it cannot start until a frees the machine, delay minutes after a's planned end
    freed = int((heat_a.end_min + delay) // 1)
    assert all(pushed[m] < free[m] for m in range(b_start + 1, freed - 1))        # b has not started yet on J6
    assert any(pushed[m] > free[m] for m in range(freed, n))                       # and finishes later
    assert sum(pushed) == pytest.approx(sum(free), rel=1e-9)                       # the same heat, later


def test_batch_slip_window_without_a_day_start_has_no_symptom(plant, ref_plan, control):
    # §7a: "a batch slip whose window holds no day start" has no visible symptom; day 0's midnight is minute 0
    f = BatchSlipFault(1, MIN_PER_DAY, ("B01", "B02", "B03"), 90)
    run = run_sim(plant, ref_plan, (f,))
    assert run.telemetry == control.telemetry and run.truth == (f,)


def test_batch_slip_acts_on_days_whose_midnight_is_in_the_window(plant, ref_plan, control3):
    # types.BatchSlipFault: "every plant day whose midnight falls in [start_min, end_min)". Window = day 1's midnight only.
    a = get_batch(ref_plan, "B02")
    delay, n = 60, MIN_PER_DAY
    solo = mini_plan(a)
    base = run_sim(plant, solo, (), n_days=3).telemetry["boiler_load_kw_th"]
    run = run_sim(plant, solo, (BatchSlipFault(n, n + 1, ("B02",), delay),), n_days=3).telemetry["boiler_load_kw_th"]
    assert run[:n] == base[:n]                                             # day 0 untouched
    assert run[2 * n:] == base[2 * n:]                                     # day 2 untouched
    assert all(run[n + m] == pytest.approx(base[n + (m - delay) % n]) for m in range(n))   # day 1 shifted by the delay


def test_batch_slip_on_every_day_of_the_run(plant, ref_plan):
    # types.BatchSlipFault: a window holding every day start slips the batch on every day
    a = get_batch(ref_plan, "B02")
    delay, n = 60, MIN_PER_DAY
    solo = mini_plan(a)
    base = run_sim(plant, solo, (), n_days=3).telemetry["boiler_load_kw_th"]
    run = run_sim(plant, solo, (BatchSlipFault(0, 3 * n, ("B02",), delay),), n_days=3).telemetry["boiler_load_kw_th"]
    assert all(run[m] == pytest.approx(base[(m - delay) % (3 * n)]) for m in range(3 * n))


def test_batch_slip_window_end_is_exclusive_for_day_starts(plant, ref_plan, control3):
    # [start_min, end_min): window [0, 1440) holds day 0's midnight but not day 1's
    n = MIN_PER_DAY
    run = run_sim(plant, ref_plan, (BatchSlipFault(0, n, ("B03",), 60),), n_days=3)
    for c in ALL_BUT_TIME:
        assert run.telemetry[c][n:] == control3.telemetry[c][n:]          # day 1 and day 2 unchanged (no wrap in the plan)
    assert run.telemetry["boiler_load_kw_th"][:n] != control3.telemetry["boiler_load_kw_th"][:n]


def test_batch_slip_conserves_heat_over_the_run(plant, ref_plan, control3):
    # invariant 3 proxy (no kg column): a slip only moves heat in time, total boiler energy over the run is unchanged
    run = run_sim(plant, ref_plan, (BatchSlipFault(0, 3 * MIN_PER_DAY, ("B03", "B09"), 60),), n_days=3)
    assert sum(run.telemetry["boiler_load_kw_th"]) == pytest.approx(sum(control3.telemetry["boiler_load_kw_th"]), rel=1e-9)


# ================================================================== overlap (§7a "Fault effects add")
def test_two_excess_air_faults_add(plant, ref_plan, control, fc):
    # §7a: fault effects add where faults overlap (same kind included): o2 = baseline + a + b in the overlap
    run = run_sim(plant, ref_plan, (ExcessAirFault(100, 400, 2.0), ExcessAirFault(300, 600, 3.0)))
    o2 = run.telemetry["o2_pct"]
    assert o2[150] == pytest.approx(fc.o2_pct + 2.0)
    assert o2[350] == pytest.approx(fc.o2_pct + 5.0)
    assert o2[500] == pytest.approx(fc.o2_pct + 3.0)
    assert o2[700] == fc.o2_pct


def test_two_boiler_fouling_faults_add_their_stack_rises(plant, ref_plan, fc):
    # §7a: fault effects add; stack_temp_c = baseline + the sum of the active faults' effects
    fa, fb = BoilerFoulingFault(100, 600, 20.0), BoilerFoulingFault(300, 900, 30.0)
    both = run_sim(plant, ref_plan, (fa, fb)).telemetry["stack_temp_c"]
    one = run_sim(plant, ref_plan, (fa,)).telemetry["stack_temp_c"]
    two = run_sim(plant, ref_plan, (fb,)).telemetry["stack_temp_c"]
    assert all(both[m] == pytest.approx(one[m] + two[m] - fc.stack_temp_c) for m in range(MIN_PER_DAY))


def test_condensate_dump_and_steam_trap_overlapping_add(plant, ref_plan, fc):
    # §7a: fault effects add across kinds sharing a channel
    run = run_sim(plant, ref_plan, (CondensateDumpFault(100, 400, 10.0), SteamTrapFault(300, 600, "closed", 7.0)))
    ret = run.telemetry["condensate_return_pct"]
    assert ret[200] == pytest.approx(fc.condensate_return_pct - 10.0)
    assert ret[350] == pytest.approx(fc.condensate_return_pct - 17.0)
    assert ret[500] == pytest.approx(fc.condensate_return_pct - 7.0)


def test_condensate_return_does_not_go_below_zero(plant, ref_plan, fc):
    # §7a: condensate_return_pct does not go below 0; one big drop and two that sum past the baseline
    big = fc.condensate_return_pct + 40.0
    single = run_sim(plant, ref_plan, (CondensateDumpFault(100, 400, big),)).telemetry["condensate_return_pct"]
    assert min(single) == 0.0 and single[200] == 0.0
    pair = run_sim(plant, ref_plan, (CondensateDumpFault(100, 400, fc.condensate_return_pct * 0.7),
                                     SteamTrapFault(100, 400, "open", fc.condensate_return_pct * 0.7))
                   ).telemetry["condensate_return_pct"]
    assert min(pair) == 0.0 and pair[200] == 0.0 and pair[50] == fc.condensate_return_pct


def test_overlapping_faults_of_different_kinds_each_keep_their_own_channel(plant, ref_plan, control, fc):
    # §7a: effects add; a delta in one channel is the sum of the individual deltas of the faults that touch it
    air = ExcessAirFault(100, 700, 3.0)
    dump = CondensateDumpFault(200, 800, 12.0)
    trap = SteamTrapFault(300, 900, "closed", 5.0)
    foul = BoilerFoulingFault(150, 650, 30.0)
    combo = run_sim(plant, ref_plan, (air, dump, trap, foul))
    singles = [run_sim(plant, ref_plan, (f,)) for f in (air, dump, trap, foul)]
    for c in ("o2_pct", "condensate_return_pct", "stack_temp_c"):
        for m in range(MIN_PER_DAY):
            delta = sum(s.telemetry[c][m] - control.telemetry[c][m] for s in singles)
            assert combo.telemetry[c][m] == pytest.approx(control.telemetry[c][m] + delta, abs=1e-9)
    assert combo.telemetry["boiler_load_kw_th"] == control.telemetry["boiler_load_kw_th"]
    assert combo.telemetry["ramp_attainment_frac"] == control.telemetry["ramp_attainment_frac"]
    assert_fuel_follows_load(combo, plant, fc)


def test_all_six_kinds_at_once_are_accepted_and_logged(plant, ref_plan, builders):
    # simulate() docstring: faults may overlap; truth = the faults actually applied, in order given
    faults = tuple(b(100, 900) for b in builders.values())
    run = run_sim(plant, ref_plan, faults)
    assert run.truth == faults
    assert [simulate.fault_kind(f) for f in run.truth] == list(FAULT_KINDS)


# ================================================================== windows [start_min, end_min)
@pytest.mark.parametrize("start,end", [
    (0, 1),                          # a single-minute window at the very start
    (0, MIN_PER_DAY),                # whole run
    (MIN_PER_DAY - 1, MIN_PER_DAY),  # single minute at the last sample
    (700, 701),                      # single minute mid-day
    (0, 400),                        # fault at start_min = 0
    (1000, MIN_PER_DAY),             # ending at the last minute
])
def test_window_is_half_open_and_hits_exactly_the_named_minutes(plant, ref_plan, control, fc, start, end):
    # simulate() docstring: windows are [start_min, end_min) with 0 <= start < end <= n_days x 1440; shown on o2
    o2 = run_sim(plant, ref_plan, (ExcessAirFault(start, end, 4.0),)).telemetry["o2_pct"]
    for m in range(MIN_PER_DAY):
        want = fc.o2_pct + 4.0 if start <= m < end else fc.o2_pct
        assert o2[m] == pytest.approx(want)


@pytest.mark.parametrize("kind", FAULT_KINDS)
def test_every_kind_accepts_start_zero_and_end_at_run_length(plant, ref_plan, builders, kind):
    # simulate() docstring: faults "may ... start at minute 0 or end at the last minute"
    run = run_sim(plant, ref_plan, (builders[kind](0, MIN_PER_DAY),))
    assert len(run.truth) == 1 and simulate.fault_kind(run.truth[0]) == kind


@pytest.mark.parametrize("kind", FAULT_KINDS)
def test_every_kind_accepts_a_single_minute_window(plant, ref_plan, builders, kind):
    # simulate() docstring: 0 <= start_min < end_min, so end = start + 1 is the shortest legal window
    run = run_sim(plant, ref_plan, (builders[kind](500, 501),))
    assert run.truth[0].end_min - run.truth[0].start_min == 1


def test_window_in_later_day_only_touches_that_day(plant, ref_plan, control3, fc):
    # §7a Shape: minutes count from day 0; a fault in day 1 does not appear on day 0 or day 2
    n = MIN_PER_DAY
    o2 = run_sim(plant, ref_plan, (ExcessAirFault(n + 100, n + 200, 4.0),), n_days=3).telemetry["o2_pct"]
    assert all(o2[m] == fc.o2_pct for m in list(range(0, n + 100)) + list(range(n + 200, 3 * n)))
    assert all(o2[m] == pytest.approx(fc.o2_pct + 4.0) for m in range(n + 100, n + 200))


def test_window_may_end_at_the_last_minute_of_a_multi_day_run(plant, ref_plan, fc):
    # simulate() docstring: end_min <= n_days x 1440
    n = 2 * MIN_PER_DAY
    o2 = run_sim(plant, ref_plan, (ExcessAirFault(n - 50, n, 4.0),), n_days=2).telemetry["o2_pct"]
    assert o2[n - 1] == pytest.approx(fc.o2_pct + 4.0) and o2[n - 51] == fc.o2_pct


# ================================================================== invalid faults raise ValueError
@pytest.mark.parametrize("kind", FAULT_KINDS)
@pytest.mark.parametrize("start,end,why", [
    (100, 100, "start == end"),
    (200, 100, "start > end"),
    (-1, 100, "start < 0"),
    (-50, -10, "window wholly before 0"),
    (0, MIN_PER_DAY + 1, "end beyond the run"),
    (MIN_PER_DAY, MIN_PER_DAY + 10, "window wholly after the run"),
    (MIN_PER_DAY, MIN_PER_DAY, "empty window at the end"),
])
def test_invalid_window_raises_value_error(plant, ref_plan, builders, kind, start, end, why):
    # simulate() docstring: 0 <= start_min < end_min <= n_days x 1440; "An invalid fault raises ValueError"
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, (builders[kind](start, end),))


def test_end_is_checked_against_n_days_not_one_day(plant, ref_plan, builders):
    # simulate() docstring: end_min <= n_days x 1440; the same window is legal for n_days=2 and illegal for n_days=1
    f = (builders["excess_air"](MIN_PER_DAY, MIN_PER_DAY + 100),)
    run_sim(plant, ref_plan, f, n_days=2)
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, f, n_days=1)


def test_unknown_batch_id_raises_value_error(plant, ref_plan):
    # simulate() docstring: "An invalid fault raises ValueError"; a slip names batches, which must exist in the plan
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, (BatchSlipFault(0, 1, ("NOPE",), 30),))


def test_one_unknown_batch_id_among_known_ones_raises_value_error(plant, ref_plan):
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, (BatchSlipFault(0, 1, ("B01", "NOPE"), 30),))


def test_unknown_machine_id_raises_value_error(plant, ref_plan):
    # types.HxFoulingFault: names a machine of the plant; an unknown one is an invalid fault
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, (HxFoulingFault(0, 100, "NOPE", 0.5),))


@pytest.mark.parametrize("fault", [
    ExcessAirFault(0, 100, -1.0),
    CondensateDumpFault(0, 100, -1.0),
    SteamTrapFault(0, 100, "open", -1.0),
    SteamTrapFault(0, 100, "closed", -1.0),
    BoilerFoulingFault(0, 100, -1.0),
    BatchSlipFault(0, 1, ("B01",), -30),
], ids=lambda f: type(f).__name__)
def test_negative_magnitude_raises_value_error(plant, ref_plan, fault):
    # simulate() docstring: an invalid fault raises ValueError; a negative magnitude has no physical reading in §7a
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, (fault,))


@pytest.mark.parametrize("factor", [0.0, -0.5, 1.5])
def test_hx_ramp_factor_outside_zero_one_raises_value_error(plant, ref_plan, factor):
    # types.HxFoulingFault: ramp_factor in (0 < f <= 1)
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, (HxFoulingFault(0, 100, get_batch(ref_plan, "B04").machine_id, factor),))


@pytest.mark.parametrize("fault", [
    ExcessAirFault(0, 100, math.nan),
    CondensateDumpFault(0, 100, math.nan),
    SteamTrapFault(0, 100, "open", math.nan),
    BoilerFoulingFault(0, 100, math.nan),
    HxFoulingFault(0, 100, "H1", math.nan),
    ExcessAirFault(math.nan, 100, 3.0),
    ExcessAirFault(0, math.nan, 3.0),
], ids=lambda f: type(f).__name__ + "-" + repr(f)[-30:])
def test_nan_in_a_fault_raises_value_error(plant, ref_plan, fault):
    # §7a NaN convention reserves NaN for a missing telemetry sample; a NaN fault parameter is invalid input
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, (fault,))


def test_unknown_steam_trap_mode_raises_value_error(plant, ref_plan):
    # types.SteamTrapFault: mode is "open" or "closed"
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, (SteamTrapFault(0, 100, "ajar", 5.0),))  # type: ignore[arg-type]


def test_one_invalid_fault_in_a_list_rejects_the_whole_call(plant, ref_plan):
    # simulate() docstring: an invalid fault raises ValueError (no partial run)
    with pytest.raises(ValueError):
        run_sim(plant, ref_plan, (ExcessAirFault(0, 100, 3.0), ExcessAirFault(100, 100, 3.0)))


# ================================================================== faults=None versus () versus explicit
def test_empty_sequence_means_no_faults(plant, ref_plan, control):
    # §7a: `()` means no faults; truth is empty, telemetry is the fault-free control
    assert control.truth == ()
    assert run_sim(plant, ref_plan, [], seed=5).telemetry == control.telemetry


def test_none_draws_faults_not_no_faults(plant, ref_plan, control):
    # §7a: "faults=None draws faults at random ... it does not mean no faults"
    for seed in range(5):
        run = run_sim(plant, ref_plan, None, seed=seed, n_days=3)
        assert len(run.truth) >= len(FAULT_KINDS)          # every kind's count range has min >= 1 (config/faults.yaml)
        assert run.telemetry != run_sim(plant, ref_plan, (), n_days=3).telemetry


def test_none_draws_at_least_one_of_every_kind(plant, ref_plan):
    # config/faults.yaml: every kind has count min >= 1, so a drawn run holds all six kinds
    run = run_sim(plant, ref_plan, None, seed=3, n_days=3)
    assert {simulate.fault_kind(f) for f in run.truth} == set(FAULT_KINDS)


def test_explicit_faults_make_seed_irrelevant(plant, ref_plan):
    # simulate() docstring: seed matters only when faults is None; explicit faults are applied exactly as given
    faults = (ExcessAirFault(100, 300, 3.0), BoilerFoulingFault(50, 900, 25.0), BatchSlipFault(0, 1, ("B03",), 40))
    a, b = run_sim(plant, ref_plan, faults, seed=1), run_sim(plant, ref_plan, faults, seed=999)
    assert a.telemetry == b.telemetry and a.truth == b.truth == faults


def test_empty_faults_make_seed_irrelevant(plant, ref_plan):
    # simulate() docstring: seed matters only when faults is None
    assert run_sim(plant, ref_plan, (), seed=1).telemetry == run_sim(plant, ref_plan, (), seed=2).telemetry


@pytest.mark.parametrize("container", [list, tuple])
def test_truth_equals_the_faults_passed_in_order(plant, ref_plan, container):
    # simulate() docstring: truth = the faults actually applied, in the order given (a tuple whatever the input type)
    faults = [BoilerFoulingFault(50, 900, 25.0), ExcessAirFault(100, 300, 3.0), ExcessAirFault(0, 20, 1.0)]
    assert run_sim(plant, ref_plan, container(faults)).truth == tuple(faults)


def test_fault_order_does_not_change_telemetry(plant, ref_plan):
    # §7a: effects add, and addition does not care about order; truth keeps the order given
    a = (ExcessAirFault(100, 300, 3.0), CondensateDumpFault(150, 450, 10.0), BoilerFoulingFault(50, 900, 25.0))
    ra, rb = run_sim(plant, ref_plan, a), run_sim(plant, ref_plan, a[::-1])
    assert ra.truth == a and rb.truth == a[::-1]
    for c in COLUMNS:
        assert ra.telemetry[c] == pytest.approx(rb.telemetry[c], abs=1e-9)


# ================================================================== determinism and drawn faults
def test_same_seed_gives_identical_run(plant, ref_plan):
    # §7a / simulate() docstring: the same seed, plant, plan and config give identical telemetry and truth
    assert run_sim(plant, ref_plan, None, seed=11, n_days=3) == run_sim(plant, ref_plan, None, seed=11, n_days=3)


def test_same_seed_is_stable_across_interleaved_calls(plant, ref_plan):
    # engine/CLAUDE.md: no global state; another call in between does not change the result
    first = run_sim(plant, ref_plan, None, seed=11, n_days=3)
    run_sim(plant, ref_plan, None, seed=12, n_days=3)
    assert run_sim(plant, ref_plan, None, seed=11, n_days=3) == first


def test_different_seeds_draw_different_faults_and_telemetry(plant, ref_plan):
    # simulate() docstring: with None the faults are drawn using `seed`; different seeds differ
    runs = [run_sim(plant, ref_plan, None, seed=s, n_days=3) for s in range(10)]
    assert len({r.truth for r in runs}) == 10
    assert len({tuple(r.telemetry["o2_pct"]) for r in runs}) == 10


@pytest.mark.parametrize("n_days", [1, 3])
def test_drawn_faults_respect_config_ranges_and_the_run(plant, ref_plan, fc, n_days):
    # simulate() docstring + config/faults.yaml: drawn counts, durations (clipped to the run) and magnitudes are in range
    # NOTE (D42): since 24 Nov a drawn duration is also capped at max_fraction_of_run (0.4) of the run, so the upper bound
    # below is looser than the truth; boiler_fouling's configured 7 to 21 days exceeds 40 % of a 30-day run (12 days) and is
    # now clipped. The cap itself is tested in test_fault_duration_cap.py.
    run_len = n_days * MIN_PER_DAY
    params = {ExcessAirFault: ("excess_air", "o2_rise_pct"),
              CondensateDumpFault: ("condensate_dump", "return_drop_pct"),
              SteamTrapFault: ("steam_trap", "return_drop_pct"),
              HxFoulingFault: ("hx_fouling", "ramp_factor"),
              BoilerFoulingFault: ("boiler_fouling", "stack_rise_c")}
    ids = {b.id for b in ref_plan.batches}
    machines = {m.id for m in plant.machines}
    for seed in range(30):
        truth = run_sim(plant, ref_plan, None, seed=seed, n_days=n_days).truth
        counts: dict[str, int] = {}
        for f in truth:
            kind = simulate.fault_kind(f)
            counts[kind] = counts.get(kind, 0) + 1
            assert 0 <= f.start_min < f.end_min <= run_len                              # a valid window inside the run
            dur = fc.ranges[f"{kind}.duration_min"] if kind != "batch_slip" else None
            if dur:
                assert f.end_min - f.start_min <= min(dur.max, run_len)
            if type(f) in params:
                _, magnitude = params[type(f)]
                r = fc.ranges[f"{kind}.{magnitude}"]
                assert r.min <= getattr(f, magnitude) <= r.max
            if isinstance(f, SteamTrapFault):
                assert f.mode in ("open", "closed")
            if isinstance(f, HxFoulingFault):
                assert f.machine_id in machines
            if isinstance(f, BatchSlipFault):
                assert set(f.batch_ids) <= ids
                assert fc.ranges["batch_slip.batches_per_slip"].min <= len(f.batch_ids) <= fc.ranges["batch_slip.batches_per_slip"].max
                assert fc.ranges["batch_slip.delay_min"].min <= f.delay_min <= fc.ranges["batch_slip.delay_min"].max
        for kind in FAULT_KINDS:
            r = fc.ranges[f"{kind}.count"]
            assert counts.get(kind, 0) >= r.min
            if kind != "batch_slip":   # AMBIGUOUS in config: batch_slip.count is "slip days per run"; see report
                assert counts[kind] <= r.max


def test_drawn_faults_are_applied_exactly_as_logged(plant, ref_plan):
    # simulate() docstring: "read the result from .truth"; passing the logged faults back reproduces the telemetry
    drawn = run_sim(plant, ref_plan, None, seed=7, n_days=3)
    replay = run_sim(plant, ref_plan, drawn.truth, seed=0, n_days=3)
    assert replay.telemetry == drawn.telemetry and replay.truth == drawn.truth


# ================================================================== n_days, purity, invariant 3
def test_daily_structure_repeats_every_day(control3):
    # §7a Shape: "The same plan repeats every day"; no fault, so day k equals day 0 in every channel but time_min
    n = MIN_PER_DAY
    for c in ALL_BUT_TIME:
        col = control3.telemetry[c]
        assert col[n:2 * n] == pytest.approx(col[:n], rel=1e-12) and col[2 * n:] == pytest.approx(col[:n], rel=1e-12)


def test_day_zero_does_not_start_from_an_empty_plant(plant, ref_plan, recipe_book):
    # simulate() docstring: the day before day 0 repeats the plan, so a batch running past midnight is already running
    # at minute 0. Plan with one late batch whose compiled run crosses midnight: load at minute 0 is above the idle load.
    late = dataclasses.replace(get_batch(ref_plan, "B02"), planned_start_min=MIN_PER_DAY - 60)
    run = run_sim(plant, mini_plan(late), n_days=2)
    load = run.telemetry["boiler_load_kw_th"]
    idle = min(load)
    assert load[0] > idle
    assert load[0:60] == load[MIN_PER_DAY:MIN_PER_DAY + 60]                 # day 1 starts exactly as day 0 does


def test_first_day_of_a_longer_run_equals_the_one_day_run(plant, ref_plan, control):
    # §7a Shape: same plan every day, no fault -> the first 1440 samples do not depend on n_days
    long_run = run_sim(plant, ref_plan, (), n_days=3)
    for c in ALL_BUT_TIME:
        assert long_run.telemetry[c][:MIN_PER_DAY] == control.telemetry[c]


def test_fault_on_day_zero_gives_same_day_zero_whatever_n_days(plant, ref_plan):
    # §7a Shape: nothing in day 0 depends on how many days follow when the fault ends within day 0
    f = (ExcessAirFault(100, 300, 3.0), BoilerFoulingFault(200, 500, 20.0))
    short, long_run = run_sim(plant, ref_plan, f, n_days=1), run_sim(plant, ref_plan, f, n_days=3)
    for c in ALL_BUT_TIME:
        assert long_run.telemetry[c][:MIN_PER_DAY] == short.telemetry[c]


def test_simulate_does_not_mutate_its_inputs(plant, ref_plan, recipe_book, fc):
    # engine/CLAUDE.md pure functions; simulate() docstring: purity of the call
    faults = [ExcessAirFault(100, 300, 3.0), BatchSlipFault(0, 1, ("B03",), 40), HxFoulingFault(0, 400, "H1", 0.5)]
    snap = (copy.deepcopy(plant), copy.deepcopy(ref_plan), copy.deepcopy(recipe_book), copy.deepcopy(fc),
            copy.deepcopy(faults))
    run_sim(plant, ref_plan, faults, recipes=recipe_book, fault_config=fc)
    run_sim(plant, ref_plan, None, seed=4, n_days=3, recipes=recipe_book, fault_config=fc)
    assert (plant, ref_plan, recipe_book, fc, faults) == snap


def test_batch_plan_throughput_is_untouched_by_slip_and_hx_fouling(plant, ref_plan, h1):
    # invariant 3: the plan (kg per batch, recipes, machines) is input only; faults never rewrite it
    kg = [(b.id, b.kg_fabric, b.recipe_id, b.machine_id) for b in ref_plan.batches]
    run_sim(plant, ref_plan, (BatchSlipFault(0, 1, ("B03",), 60), HxFoulingFault(0, MIN_PER_DAY, h1["machine"], 0.5)))
    assert [(b.id, b.kg_fabric, b.recipe_id, b.machine_id) for b in ref_plan.batches] == kg


# ================================================================== property tests (hypothesis)
_SETTINGS = settings(max_examples=50, deadline=10_000)


@_SETTINGS
@given(seed=st.integers(0, 2**31 - 1), n_days=st.integers(1, 3),
       stack=st.floats(100.0, 400.0), o2=st.floats(1.0, 15.0), ret=st.floats(1.0, 99.0))
def test_property_no_faults_telemetry_equals_baseline_at_every_sample(plant, ref_plan, fc, seed, n_days, stack, o2, ret):
    # §7a: no noise; with no faults every channel is its fault-free value at every sample, for any config baseline
    cfg = dataclasses.replace(fc, stack_temp_c=stack, o2_pct=o2, condensate_return_pct=ret)
    run = run_sim(plant, ref_plan, (), seed=seed, n_days=n_days, fault_config=cfg)
    t = run.telemetry
    assert run.truth == ()
    assert set(t["stack_temp_c"]) == {stack} and set(t["o2_pct"]) == {o2} and set(t["condensate_return_pct"]) == {ret}
    assert set(t["ambient_temp_c"]) == {plant.ambient_temp_c} and set(t["ramp_attainment_frac"]) == {1.0}
    assert t["time_min"] == tuple(range(0, n_days * MIN_PER_DAY, SAMPLE_INTERVAL_MIN))
    assert min(t["boiler_load_kw_th"]) > 0
    assert_fuel_follows_load(run, plant, cfg)


def _window(n_days):
    run_len = n_days * MIN_PER_DAY
    return st.integers(0, run_len - 1).flatmap(lambda s: st.tuples(st.just(s), st.integers(s + 1, run_len)))


@st.composite
def _fault_lists(draw, run_len, ids, machines):
    out = []
    for _ in range(draw(st.integers(0, 6))):
        s = draw(st.integers(0, run_len - 1))
        e = draw(st.integers(s + 1, run_len))
        kind = draw(st.sampled_from(FAULT_KINDS))
        mag = draw(st.floats(0.5, 90.0))
        if kind == "excess_air":
            out.append(ExcessAirFault(s, e, mag / 10))
        elif kind == "condensate_dump":
            out.append(CondensateDumpFault(s, e, mag))
        elif kind == "steam_trap":
            out.append(SteamTrapFault(s, e, draw(st.sampled_from(("open", "closed"))), mag))
        elif kind == "hx_fouling":
            # lower bound = config hx_fouling.ramp_factor min: a far smaller factor over a whole day makes a batch run
            # longer than a day and simulate() raises ValueError (reported as an ambiguity, not tested)
            out.append(HxFoulingFault(s, e, draw(st.sampled_from(machines)), draw(st.floats(0.4, 1.0))))
        elif kind == "boiler_fouling":
            out.append(BoilerFoulingFault(s, e, mag))
        else:
            chosen = tuple(draw(st.lists(st.sampled_from(ids), min_size=1, max_size=3, unique=True)))
            out.append(BatchSlipFault(s, e, chosen, draw(st.integers(1, 120))))
    return out


@_SETTINGS
@given(data=st.data())
def test_property_truth_equals_faults_passed_and_run_is_well_formed(plant, ref_plan, fc, data):
    # simulate() docstring: truth = the faults passed, in order; §7a: no NaN, shape, ramp attainment in (0, 1],
    # condensate never below 0, fuel follows load, whatever valid faults overlap
    n_days = 2
    faults = data.draw(_fault_lists(n_days * MIN_PER_DAY, [b.id for b in ref_plan.batches],
                                    [m.id for m in plant.machines]))
    run = run_sim(plant, ref_plan, faults, n_days=n_days)
    t = run.telemetry
    assert run.truth == tuple(faults)
    assert tuple(t) == COLUMNS and all(len(v) == n_days * MIN_PER_DAY for v in t.values())
    assert all(not math.isnan(x) for col in t.values() for x in col)
    assert all(0.0 < a <= 1.0 for a in t["ramp_attainment_frac"])
    assert min(t["condensate_return_pct"]) >= 0.0
    assert min(t["stack_temp_c"]) >= fc.stack_temp_c and min(t["o2_pct"]) >= fc.o2_pct
    assert min(t["boiler_load_kw_th"]) > 0.0
    assert_fuel_follows_load(run, plant, fc)


@_SETTINGS
@given(rises=st.lists(st.tuples(st.integers(0, 2 * MIN_PER_DAY - 1), st.integers(1, 600), st.floats(0.1, 8.0)),
                      min_size=0, max_size=4))
def test_property_excess_air_effects_add_at_every_sample(plant, ref_plan, fc, rises):
    # §7a: fault effects add where faults overlap: o2 = baseline + sum of the active rises; nothing else moves
    n_days = 2
    run_len = n_days * MIN_PER_DAY
    faults = tuple(ExcessAirFault(s, min(s + d, run_len), r) for s, d, r in rises)
    run = run_sim(plant, ref_plan, faults, n_days=n_days)
    o2 = run.telemetry["o2_pct"]
    for m in range(run_len):
        want = fc.o2_pct + sum(f.o2_rise_pct for f in faults if f.start_min <= m < f.end_min)
        assert o2[m] == pytest.approx(want, abs=1e-9)
    ctrl = run_sim(plant, ref_plan, (), n_days=n_days)
    assert changed_channels(run, ctrl) <= {"o2_pct"}
    assert run.truth == faults


@_SETTINGS
@given(drops=st.lists(st.tuples(st.integers(0, MIN_PER_DAY - 1), st.integers(1, 600), st.floats(0.5, 80.0),
                                st.sampled_from(["dump", "open", "closed"])), min_size=0, max_size=4))
def test_property_condensate_drops_add_and_clip_at_zero(plant, ref_plan, fc, drops):
    # §7a: effects add and condensate_return_pct does not go below 0, for dumps and both trap modes
    faults = tuple(CondensateDumpFault(s, min(s + d, MIN_PER_DAY), x) if k == "dump"
                   else SteamTrapFault(s, min(s + d, MIN_PER_DAY), k, x) for s, d, x, k in drops)
    ret = run_sim(plant, ref_plan, faults).telemetry["condensate_return_pct"]
    for m in range(MIN_PER_DAY):
        total = sum(f.return_drop_pct for f in faults if f.start_min <= m < f.end_min)
        assert ret[m] == pytest.approx(max(0.0, fc.condensate_return_pct - total), abs=1e-9)


@_SETTINGS
@given(window=_window(2), rise=st.floats(1.0, 80.0))
def test_property_boiler_fouling_is_monotone_linear_and_cleans_in_one_step(plant, ref_plan, control, fc, window, rise):
    # §7a boiler_fouling row + types.BoilerFoulingFault: gradual monotone climb to the full rise at end_min - 1,
    # back to normal at end_min; load and O2 untouched; fuel up per the §7 rule
    a, b = window
    run = run_sim(plant, ref_plan, (BoilerFoulingFault(a, b, rise),), n_days=2)
    stack = run.telemetry["stack_temp_c"]
    base = fc.stack_temp_c
    assert all(stack[m] == base for m in range(0, a)) and all(stack[m] == base for m in range(b, 2 * MIN_PER_DAY))
    win = stack[a:b]
    assert all(y >= x for x, y in zip(win, win[1:])) and min(win) >= base
    assert win[-1] == pytest.approx(base + rise)
    ctrl = run_sim(plant, ref_plan, (), n_days=2)
    assert run.telemetry["boiler_load_kw_th"] == ctrl.telemetry["boiler_load_kw_th"]
    assert run.telemetry["o2_pct"] == ctrl.telemetry["o2_pct"]
    assert all(f >= c for f, c in zip(run.telemetry["fuel_rate_kg_per_h"], ctrl.telemetry["fuel_rate_kg_per_h"]))
    assert_fuel_follows_load(run, plant, fc)


@_SETTINGS
@given(window=_window(1), rise=st.floats(1.0, 40.0))
def test_property_boiler_fouling_rise_scales_with_stack_rise_c(plant, ref_plan, fc, window, rise):
    # metamorphic: the climb is linear to stack_rise_c, so doubling stack_rise_c doubles the rise at every sample
    a, b = window
    one = run_sim(plant, ref_plan, (BoilerFoulingFault(a, b, rise),)).telemetry["stack_temp_c"]
    two = run_sim(plant, ref_plan, (BoilerFoulingFault(a, b, 2 * rise),)).telemetry["stack_temp_c"]
    assert all((y - fc.stack_temp_c) == pytest.approx(2 * (x - fc.stack_temp_c), abs=1e-9) for x, y in zip(one, two))


@_SETTINGS
@given(factor=st.floats(0.1, 1.0))
def test_property_hx_fouling_minimum_attainment_is_the_ramp_factor(plant, ref_plan, h1, factor):
    # §7a ramp_attainment_frac = achieved / compiled; types.HxFoulingFault: achieved = factor x machine maximum;
    # B04's first step is clamped to the machine maximum, so the run minimum is the factor and nothing exceeds 1
    s = h1["start"]
    att = run_sim(plant, ref_plan, (HxFoulingFault(s - 10, s + 10, h1["machine"], factor),)).telemetry["ramp_attainment_frac"]
    assert min(att) == pytest.approx(factor, abs=1e-9)
    assert max(att) <= 1.0


@_SETTINGS
@given(ids=st.lists(st.sampled_from(["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B09", "B10", "B11", "B12"]),
                    min_size=1, max_size=3, unique=True),
       delay=st.integers(1, 100))
def test_property_batch_slip_conserves_total_heat_and_changes_only_load_and_fuel(plant, ref_plan, control3, fc, ids, delay):
    # invariant 3 proxy + §7a batch_slip row: a slip moves heat later, never changes it; only load and fuel channels move.
    # Every named batch ends well before midnight even after the delay and any pushes, so no heat leaves the run.
    run = run_sim(plant, ref_plan, (BatchSlipFault(0, 3 * MIN_PER_DAY, tuple(ids), delay),), n_days=3)
    assert sum(run.telemetry["boiler_load_kw_th"]) == pytest.approx(sum(control3.telemetry["boiler_load_kw_th"]), rel=1e-9)
    assert changed_channels(run, control3) <= {"boiler_load_kw_th", "fuel_rate_kg_per_h"}
    assert_fuel_follows_load(run, plant, fc)


@_SETTINGS
@given(delay=st.integers(1, 200), day_shift=st.integers(0, 2))
def test_property_batch_slip_shifts_a_lone_batch_by_exactly_the_delay(plant, ref_plan, delay, day_shift):
    # §7a batch_slip row: the load profile shifts later by delay_min; a lone batch (no machine conflict) moves rigidly,
    # on the day whose midnight is in the window and no other
    n = MIN_PER_DAY
    solo = mini_plan(get_batch(ref_plan, "B02"))
    base = run_sim(plant, solo, (), n_days=3).telemetry["boiler_load_kw_th"]
    run = run_sim(plant, solo, (BatchSlipFault(day_shift * n, day_shift * n + 1, ("B02",), delay),), n_days=3
                  ).telemetry["boiler_load_kw_th"]
    for d in range(3):
        for m in range(n):
            i = d * n + m
            want = base[d * n + (m - delay) % n] if d == day_shift else base[i]
            assert run[i] == pytest.approx(want, rel=1e-9)


# ================================================================== no evaluation seed exists (D40, §8)
def test_eval_yaml_holds_exactly_the_dev_seed():
    # D40 / config.load_dev_seed docstring: config/eval.yaml holds the development seed and nothing else
    data = yaml.safe_load((ROOT / "config" / "eval.yaml").read_text(encoding="utf-8"))
    assert set(data) == {"dev_seed"}
    assert isinstance(data["dev_seed"], int) and data["dev_seed"] >= 0
    assert config.load_dev_seed() == data["dev_seed"]


def test_no_evaluation_seed_in_config_or_engine_source():
    # D40: the evaluation seed does not exist until the detectors are frozen and is stored outside the repo.
    # NOTE: D40 also says a future ushma.evaluate module writes %USERPROFILE%\.ushmashift\eval_seed.txt; if that file is
    # added under engine/ushma/ this test (as commissioned) will fail and needs a human decision. See report.
    needles = ("eval_seed", ".ushmashift")
    suffixes = {".py", ".yaml", ".yml", ".json", ".txt", ".md", ".toml", ".cfg", ".ini"}
    hits = []
    for folder in (ROOT / "config", ROOT / "engine" / "ushma"):
        for path in folder.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix in suffixes:
                text = path.read_text(encoding="utf-8", errors="replace")
                hits += [f"{path.relative_to(ROOT)}: {n}" for n in needles if n in text]
    assert hits == []
