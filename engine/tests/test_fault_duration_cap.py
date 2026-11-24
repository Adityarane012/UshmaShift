"""D42: the fault INJECTOR caps the duration of every fault it DRAWS (faults=None) at config limits.max_duration_fraction_of_run
of the run (config/faults.yaml: 0.4, loaded into types.FaultConfig.max_fraction_of_run). Injector side of the two-sided
protocol (D23, D40): written from the simulate() docstring, SPEC §7a, config/faults.yaml and types.py only; no detector code
or detector test was read.

What is checked (item numbers are the commissioning list of 24 Nov):
  1. every drawn fault is no longer than max_fraction_of_run x n_days x 1440 minutes, 200 seeds, runs of 1, 7 and 30 days;
  2. the old clip to the run length still holds (window inside [0, n_days x 1440], at least one minute);
  3. explicit faults are applied EXACTLY as given, with no cap;
  4. a fault_config override of 1.0 restores the old behaviour, 0.1 caps at 10 %;
  5. same seed -> identical run;
  6. the cap does not change which kinds or how many faults are drawn (only checkable on 30-day runs, see the test);
  7. config loader rules for limits.max_duration_fraction_of_run (bottom of the file);
  8. boiler_fouling note below.

ASSUMPTIONS (stated because the SPEC and config are silent):
  A1. A drawn duration above the cap is CLIPPED to the cap (not redrawn). Where the configured minimum of a kind is already
      above the cap (short runs), the duration is therefore exactly the cap. The cap is never below one minute.
  A2. Caps in these tests are whole minutes (0.4 and 0.1 of 1, 7 or 30 days), so no rounding rule is needed. A non-integer
      cap (for example 0.4 of 1 minute) is NOT tested; rounding is a gap in the written rule.
  A3. batch_slip is EXEMPT from the cap (decided by the main session, 24 Nov): its "window" is one plant day, not a duration
      the median-baseline limitation applies to (a slip day is 1/30 of a 30-day run); on a 1-day run a cap on it would be
      meaningless. The cap applies to the five kinds that have duration_min. One test pins the exemption.

NOTE (item 8) config/faults.yaml boiler_fouling.duration_min is 10080 to 30240 min (7 to 21 days). 40 % of a 30-day run is
12 days = 17280 min, so a boiler-fouling draw above 12 days is now clipped on a 30-day run; and on a 7-day run (cap 4032 min
= 2.8 days) the whole configured range is above the cap, so every drawn boiler fouling has exactly the cap duration. On a
1-day run (cap 576 min) the configured minimum of steam_trap, hx_fouling and boiler_fouling (720, 720, 10080 min) is above
the cap too.
"""
from __future__ import annotations

import dataclasses
import math
from collections import Counter

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from ushma import config, simulate
from ushma.types import (
    FAULT_KINDS,
    BatchSlipFault,
    BoilerFoulingFault,
    CondensateDumpFault,
    ExcessAirFault,
    FaultConfig,
    HxFoulingFault,
    SteamTrapFault,
)

MIN_PER_DAY = 1440
DURATION_KINDS = ("excess_air", "condensate_dump", "steam_trap", "hx_fouling", "boiler_fouling")   # have duration_min in config
LIMIT_KEY = "max_duration_fraction_of_run"
N_SEEDS_DEFAULT = 200      # draws under the production config
N_SEEDS_OVERRIDE = 100     # draws under an overridden cap (kept lower: a 30-day run is the slow case)
RUN_LENGTHS_DAYS = (1, 7, 30)


# ------------------------------------------------------------------ helpers and fixtures
@pytest.fixture(scope="module")
def fc() -> FaultConfig:
    return config.load_fault_config()


def duration_min(fault) -> int:
    """The drawn window length in minutes: end_min - start_min (the duration_min of config/faults.yaml)."""
    return fault.end_min - fault.start_min


def cap_min(fraction: float, n_days: int) -> float:
    """D42: a drawn fault lasts at most fraction x n_days x 1440 minutes."""
    return round(fraction * n_days * MIN_PER_DAY, 6)     # rounds off float noise (0.4 x 7 x 1440 = 4032.0000000000005)


@pytest.fixture(scope="module")
def drawn(plant, ref_plan):
    """drawn(cap, n_days) -> tuple of truths, index = seed. cap None = the production path (fault_config=None).
    Cached for the module: a seed is simulated once per (cap, n_days)."""
    cache: dict = {}
    base = config.load_fault_config()

    def get(cap, n_days):
        key = (cap, n_days)
        if key not in cache:
            fault_config = None if cap is None else dataclasses.replace(base, max_fraction_of_run=cap)
            n_seeds = N_SEEDS_DEFAULT if cap is None else N_SEEDS_OVERRIDE
            cache[key] = tuple(
                simulate.simulate(plant, ref_plan, None, seed, n_days=n_days, fault_config=fault_config).truth
                for seed in range(n_seeds))
        return cache[key]
    return get


def of_kind(truths, kind):
    return [f for truth in truths for f in truth if simulate.fault_kind(f) == kind]


def mid(fc, key):
    r = fc.ranges[key]
    return (r.min + r.max) / 2.0


def explicit_fault(kind, start_min, end_min, plant, ref_plan, fc):
    """A valid explicit fault of `kind` over [start_min, end_min), magnitudes from the middle of the config ranges."""
    machine = next(b for b in ref_plan.batches if b.id == "B04").machine_id
    return {
        "excess_air": lambda: ExcessAirFault(start_min, end_min, mid(fc, "excess_air.o2_rise_pct")),
        "condensate_dump": lambda: CondensateDumpFault(start_min, end_min, mid(fc, "condensate_dump.return_drop_pct")),
        "steam_trap": lambda: SteamTrapFault(start_min, end_min, "open", mid(fc, "steam_trap.return_drop_pct")),
        "hx_fouling": lambda: HxFoulingFault(start_min, end_min, machine, 0.5),
        "boiler_fouling": lambda: BoilerFoulingFault(start_min, end_min, mid(fc, "boiler_fouling.stack_rise_c")),
        "batch_slip": lambda: BatchSlipFault(start_min, end_min, ("B01",), 30),
    }[kind]()


# ================================================================== item 1: the cap on drawn faults
@pytest.mark.parametrize("kind", DURATION_KINDS)
@pytest.mark.parametrize("n_days", RUN_LENGTHS_DAYS)
def test_drawn_duration_never_exceeds_the_cap_fraction_of_the_run(drawn, fc, kind, n_days):
    # D42 / item 1: duration_min <= max_fraction_of_run x n_days x 1440 for every drawn fault, 200 seeds. The cap comes
    # from the loaded config (its value 0.4 is asserted in the loader tests), not from a typed constant.
    cap = cap_min(fc.max_fraction_of_run, n_days)
    faults = of_kind(drawn(None, n_days), kind)
    assert faults, "every kind is drawn at least once per run (count min >= 1 in config/faults.yaml)"
    longest = max(duration_min(f) for f in faults)
    assert longest <= cap + 1e-9, f"{kind}: longest drawn {longest} min > cap {cap} min on a {n_days}-day run"


@pytest.mark.parametrize("n_days", [7, 30])
def test_the_longest_fault_of_a_long_run_exceeds_the_cap_of_a_one_day_run(drawn, fc, n_days):
    # D42: the cap is a FRACTION of the run, not a fixed number of minutes: a longer run may hold longer faults
    # (guards against a cap implemented as a constant of 576 min). 7-day cap 4032 min and 30-day cap 17280 min.
    shorter = cap_min(fc.max_fraction_of_run, 1)
    longest = max(duration_min(f) for truth in drawn(None, n_days) for f in truth if simulate.fault_kind(f) != "batch_slip")
    assert longest > shorter


# ================================================================== item 2: clipping to the run still holds
@pytest.mark.parametrize("n_days", RUN_LENGTHS_DAYS)
def test_drawn_windows_stay_inside_the_run_and_last_at_least_one_minute(drawn, n_days):
    # simulate() docstring: 0 <= start_min < end_min <= n_days x 1440 (so a duration is never below 1 minute); holds
    # with the cap on (production config)
    run_len = n_days * MIN_PER_DAY
    for truth in drawn(None, n_days):
        for f in truth:
            assert 0 <= f.start_min < f.end_min <= run_len
            assert duration_min(f) >= 1


@pytest.mark.parametrize("n_days", RUN_LENGTHS_DAYS)
def test_cap_one_windows_stay_inside_the_run_and_no_fault_exceeds_the_run_length(drawn, n_days):
    # item 2 + item 4: with the cap at 1.0 the only limit is the run length (the old clip): duration <= n_days x 1440
    run_len = n_days * MIN_PER_DAY
    for truth in drawn(1.0, n_days):
        for f in truth:
            assert 0 <= f.start_min < f.end_min <= run_len and duration_min(f) <= run_len


# ================================================================== clipping to the cap (assumption A1)
@pytest.mark.parametrize("kind,n_days", [
    ("steam_trap", 1), ("hx_fouling", 1), ("boiler_fouling", 1),    # configured minimum 720, 720, 10080 min > cap 576 min
    ("boiler_fouling", 7),                                           # configured minimum 10080 min > cap 4032 min
])
def test_duration_is_exactly_the_cap_when_the_configured_minimum_exceeds_it(drawn, fc, kind, n_days):
    # Assumption A1: an over-long draw is clipped to the cap (windows are placed whole inside the run). When even the
    # configured minimum is above the cap, every drawn fault of that kind is exactly cap minutes long.
    cap = cap_min(fc.max_fraction_of_run, n_days)
    assert fc.ranges[f"{kind}.duration_min"].min > cap, "precondition: the configured minimum is above the cap"
    durations = {duration_min(f) for f in of_kind(drawn(None, n_days), kind)}
    assert durations == {cap}


def test_a_duration_below_the_cap_is_not_stretched(drawn, fc):
    # A1 converse: excess_air (configured 60 to 360 min) fits under the 1-day cap, so its draws vary and stay in range
    r = fc.ranges["excess_air.duration_min"]
    assert r.max <= cap_min(fc.max_fraction_of_run, 1), "precondition: the whole configured range fits under the cap"
    durations = [duration_min(f) for f in of_kind(drawn(None, 1), "excess_air")]
    assert min(durations) >= r.min and max(durations) <= r.max
    assert len(set(durations)) > 1


# ================================================================== item 8: boiler_fouling on a 30-day run
def test_boiler_fouling_on_a_30_day_run_is_clipped_to_12_days(drawn, fc):
    # Item 8: config boiler_fouling duration_min is 7 to 21 days (10080 to 30240 min); 40 % of 30 days is 12 days = 17280
    # min, so a draw above 12 days is clipped. About 64 % of a uniform draw over the range is above the cap, so over 200
    # seeds some are exactly the cap (A1, clipped not redrawn) and none is above it.
    cap = cap_min(fc.max_fraction_of_run, 30)
    r = fc.ranges["boiler_fouling.duration_min"]
    assert r.min < cap < r.max, "precondition: the cap falls inside the configured boiler_fouling range"
    durations = [duration_min(f) for f in of_kind(drawn(None, 30), "boiler_fouling")]
    assert max(durations) <= cap + 1e-9
    assert any(d == cap for d in durations)
    assert any(d < cap for d in durations)      # draws that already fit are left alone (the range minimum is 7 days)


# ================================================================== item 4: fault_config overrides
def test_cap_one_restores_the_old_behaviour_on_a_7_day_run(drawn, fc):
    # Item 4: with max_fraction_of_run = 1.0 only the run length limits a drawn fault. boiler_fouling's configured minimum
    # (10080 min) equals the 7-day run, so every drawn boiler fouling spans the whole run (A1: clipped to the run).
    run_len = 7 * MIN_PER_DAY
    assert fc.ranges["boiler_fouling.duration_min"].min >= run_len, "precondition from config"
    assert {duration_min(f) for f in of_kind(drawn(1.0, 7), "boiler_fouling")} == {run_len}


def test_cap_one_lets_faults_exceed_forty_percent_on_a_one_day_run(drawn, fc):
    # Item 4: on a 1-day run the 0.4 cap is 576 min; with cap 1.0 steam_trap and hx_fouling (configured 720 to 4320 min)
    # exceed it, and boiler_fouling (minimum 10080 min) spans the whole day.
    run_len = MIN_PER_DAY
    old_cap = cap_min(fc.max_fraction_of_run, 1)
    truths = drawn(1.0, 1)
    for kind in ("steam_trap", "hx_fouling"):
        assert all(duration_min(f) > old_cap for f in of_kind(truths, kind))
    assert {duration_min(f) for f in of_kind(truths, "boiler_fouling")} == {run_len}


@pytest.mark.parametrize("n_days", [1, 7])
@pytest.mark.parametrize("kind", DURATION_KINDS)
def test_cap_tenth_limits_every_drawn_fault_to_ten_percent(drawn, kind, n_days):
    # Item 4: max_fraction_of_run = 0.1 caps at 10 % of the run (144 min on 1 day, 1008 min on 7 days)
    cap = cap_min(0.1, n_days)
    faults = of_kind(drawn(0.1, n_days), kind)
    assert faults and max(duration_min(f) for f in faults) <= cap + 1e-9


@pytest.mark.parametrize("kind,n_days", [("steam_trap", 1), ("hx_fouling", 1), ("boiler_fouling", 1), ("boiler_fouling", 7)])
def test_cap_tenth_clips_to_exactly_ten_percent_where_the_configured_minimum_is_above_it(drawn, fc, kind, n_days):
    # Item 4 + A1: 144 min on 1 day (config minima 720, 720, 10080) and 1008 min on 7 days (boiler minimum 10080)
    cap = cap_min(0.1, n_days)
    assert fc.ranges[f"{kind}.duration_min"].min > cap
    assert {duration_min(f) for f in of_kind(drawn(0.1, n_days), kind)} == {cap}


def test_batch_slip_is_exempt_from_the_cap(drawn):
    # A3: a slip window is one plant day whatever the cap (cap 0.1 of a 1-day run would be 144 min)
    windows = {duration_min(f) for f in of_kind(drawn(0.1, 1), "batch_slip")}
    assert windows == {MIN_PER_DAY}


def test_the_override_is_read_from_the_fault_config_argument(plant, ref_plan, fc):
    # Item 4: the cap is part of the FaultConfig passed in, not of the file only: two caps, same seed, different
    # boiler-fouling length on a 7-day run (cap 0.4 -> 4032 min, cap 1.0 -> the whole 10080-min run)
    out = {}
    for cap in (0.4, 1.0):
        truth = simulate.simulate(plant, ref_plan, None, 5, n_days=7,
                                  fault_config=dataclasses.replace(fc, max_fraction_of_run=cap)).truth
        out[cap] = duration_min(next(f for f in truth if isinstance(f, BoilerFoulingFault)))
    assert out[0.4] == cap_min(0.4, 7) and out[1.0] == 7 * MIN_PER_DAY


def test_default_fault_config_applies_the_configured_cap(plant, ref_plan, fc):
    # simulate() docstring: fault_config=None loads config/faults.yaml, so the cap in the file applies without an argument
    for seed in range(5):
        default = simulate.simulate(plant, ref_plan, None, seed, n_days=7)
        explicit = simulate.simulate(plant, ref_plan, None, seed, n_days=7, fault_config=fc)
        assert default == explicit


# ================================================================== item 3: explicit faults are applied exactly
@pytest.mark.parametrize("cap", [None, 0.1, 1.0])
@pytest.mark.parametrize("kind", FAULT_KINDS)
def test_explicit_full_run_fault_is_applied_exactly_as_given(plant, ref_plan, fc, kind, cap):
    # Item 3 / simulate() docstring: explicit faults are "injected exactly as given". A window over the whole 1-day run
    # (100 % of the run) is far above a 0.4 or 0.1 cap and must be kept: truth equals the input, no clipping.
    cfg = None if cap is None else dataclasses.replace(fc, max_fraction_of_run=cap)
    f = explicit_fault(kind, 0, MIN_PER_DAY, plant, ref_plan, fc)
    run = simulate.simulate(plant, ref_plan, (f,), 0, n_days=1, fault_config=cfg)
    assert run.truth == (f,)
    assert duration_min(run.truth[0]) == MIN_PER_DAY


@pytest.mark.parametrize("kind", FAULT_KINDS)
def test_explicit_fault_telemetry_does_not_depend_on_the_cap(plant, ref_plan, fc, kind):
    # Item 3: the cap acts only on drawn faults, so an explicit fault gives the same telemetry whatever the cap
    f = explicit_fault(kind, 0, MIN_PER_DAY, plant, ref_plan, fc)
    runs = [simulate.simulate(plant, ref_plan, (f,), 0, n_days=1,
                              fault_config=dataclasses.replace(fc, max_fraction_of_run=cap)) for cap in (0.1, 0.4, 1.0)]
    assert runs[0].telemetry == runs[1].telemetry == runs[2].telemetry
    assert runs[0].truth == runs[1].truth == runs[2].truth


def test_explicit_excess_air_over_the_whole_day_raises_o2_at_every_minute_under_a_tenth_cap(plant, ref_plan, fc):
    # Item 3: [0, 1440) is 100 % of the run; with cap 0.1 an (illegal) clip would leave most minutes at baseline.
    # §7a excess_air row: o2_pct = baseline + o2_rise_pct while active.
    rise = mid(fc, "excess_air.o2_rise_pct")
    f = ExcessAirFault(0, MIN_PER_DAY, rise)
    run = simulate.simulate(plant, ref_plan, (f,), 0, n_days=1, fault_config=dataclasses.replace(fc, max_fraction_of_run=0.1))
    assert run.truth == (f,)
    assert all(o2 == pytest.approx(fc.o2_pct + rise) for o2 in run.telemetry["o2_pct"])


def test_explicit_boiler_fouling_longer_than_forty_percent_of_a_week_is_kept(plant, ref_plan, fc):
    # Item 3: a 6-day boiler fouling on a 7-day run (86 % of the run, above the 0.4 cap of 4032 min) is allowed when
    # passed explicitly, with the default config (cap 0.4). types.BoilerFoulingFault: full rise at the last minute.
    end = 6 * MIN_PER_DAY
    assert end > cap_min(fc.max_fraction_of_run, 7)
    f = BoilerFoulingFault(0, end, 40.0)
    run = simulate.simulate(plant, ref_plan, (f,), 0, n_days=7)
    assert run.truth == (f,)
    assert run.telemetry["stack_temp_c"][end - 1] == pytest.approx(fc.stack_temp_c + 40.0)
    assert run.telemetry["stack_temp_c"][end] == fc.stack_temp_c


def test_empty_faults_stay_empty_whatever_the_cap(plant, ref_plan, fc):
    # simulate() docstring: () means no faults; the cap does not turn it into a draw
    for cap in (0.1, 0.4, 1.0):
        run = simulate.simulate(plant, ref_plan, (), 3, n_days=3, fault_config=dataclasses.replace(fc, max_fraction_of_run=cap))
        assert run.truth == ()


# ================================================================== item 5: determinism
@pytest.mark.parametrize("n_days", RUN_LENGTHS_DAYS)
def test_same_seed_gives_identical_run_with_the_cap_on(plant, ref_plan, n_days):
    # Item 5 / simulate() docstring: same seed, plant, plan and config give identical telemetry and truth
    a = simulate.simulate(plant, ref_plan, None, 17, n_days=n_days)
    b = simulate.simulate(plant, ref_plan, None, 17, n_days=n_days)
    assert a == b


@pytest.mark.parametrize("cap", [0.1, 0.4, 1.0])
def test_same_seed_gives_identical_run_under_an_overridden_cap(plant, ref_plan, fc, cap):
    cfg = dataclasses.replace(fc, max_fraction_of_run=cap)
    first = simulate.simulate(plant, ref_plan, None, 23, n_days=7, fault_config=cfg)
    simulate.simulate(plant, ref_plan, None, 24, n_days=7, fault_config=cfg)         # an interleaved call changes nothing
    assert simulate.simulate(plant, ref_plan, None, 23, n_days=7, fault_config=cfg) == first


def test_a_capped_drawn_run_is_reproduced_by_replaying_its_truth(plant, ref_plan):
    # simulate() docstring: "read the result from .truth"; the capped faults replayed explicitly give the same telemetry
    drawn_run = simulate.simulate(plant, ref_plan, None, 9, n_days=7)
    replay = simulate.simulate(plant, ref_plan, drawn_run.truth, 0, n_days=7)
    assert replay.telemetry == drawn_run.telemetry and replay.truth == drawn_run.truth


# ================================================================== item 6: the cap leaves kinds and counts alone
def test_the_cap_does_not_change_which_kinds_or_how_many_faults_are_drawn(drawn, fc):
    # Item 6. It can only be tested where no draw is clipped, and that exists only on 30-day runs: on 1 day steam_trap and
    # hx_fouling (min 720 min) always exceed the 576-min cap, on 7 days boiler_fouling (min 10080 min) always exceeds 4032,
    # but on 30 days (cap 17280 min) only boiler_fouling (up to 30240 min) can. So: take the seeds whose cap-1.0 run
    # already has every fault within the 0.4 cap, and compare the count of each kind with the production (0.4) run of the
    # same seed. Full truth equality is deliberately NOT asserted (it would over-specify how the cap is implemented).
    # NOTE: while simulate.py ignores the cap this test is green for the wrong reason (both runs are identical); read it
    # together with the cap tests above.
    n_days = 30
    cap = cap_min(fc.max_fraction_of_run, n_days)
    uncapped, capped = drawn(1.0, n_days), drawn(None, n_days)
    fitting = [s for s in range(N_SEEDS_OVERRIDE) if all(duration_min(f) <= cap for f in uncapped[s])]
    assert len(fitting) >= 5, "the test would pass vacuously without seeds whose durations already fit"
    for s in fitting:
        assert Counter(simulate.fault_kind(f) for f in uncapped[s]) == Counter(simulate.fault_kind(f) for f in capped[s])


def test_every_kind_is_still_drawn_at_least_once_per_run_under_the_cap(drawn):
    # config/faults.yaml: every kind has count min >= 1; the cap shortens faults, it does not drop them
    for n_days in RUN_LENGTHS_DAYS:
        for truth in drawn(None, n_days)[:50]:
            assert {simulate.fault_kind(f) for f in truth} == set(FAULT_KINDS)


# ================================================================== property tests (hypothesis)
@settings(max_examples=40, deadline=10_000)
@given(seed=st.integers(0, 2**31 - 1), n_days=st.integers(1, 3), fraction=st.sampled_from([0.1, 0.25, 0.4, 0.5, 1.0]))
def test_property_no_drawn_duration_kind_exceeds_the_cap_or_the_run(plant, ref_plan, fc, seed, n_days, fraction):
    # D42 + old clip: duration <= min(fraction, 1) x run length, window inside the run, for any seed and cap fraction
    # (whole-minute caps: 0.1, 0.25, 0.4, 0.5 and 1.0 of 1 to 3 days)
    run = simulate.simulate(plant, ref_plan, None, seed, n_days=n_days,
                            fault_config=dataclasses.replace(fc, max_fraction_of_run=fraction))
    run_len = n_days * MIN_PER_DAY
    for f in run.truth:
        assert 0 <= f.start_min < f.end_min <= run_len
        if not isinstance(f, BatchSlipFault):
            assert duration_min(f) <= cap_min(fraction, n_days) + 1e-9


@settings(max_examples=25, deadline=10_000)
@given(seed=st.integers(0, 2**31 - 1), n_days=st.integers(1, 3), fraction=st.sampled_from([0.1, 0.4, 1.0]))
def test_property_same_seed_same_cap_gives_the_same_truth(plant, ref_plan, fc, seed, n_days, fraction):
    # D42 determinism, metamorphic: repeating a call changes nothing, for any seed and cap
    cfg = dataclasses.replace(fc, max_fraction_of_run=fraction)
    a = simulate.simulate(plant, ref_plan, None, seed, n_days=n_days, fault_config=cfg)
    b = simulate.simulate(plant, ref_plan, None, seed, n_days=n_days, fault_config=cfg)
    assert a.truth == b.truth


# ================================================================== item 7: the config loader
BASE_FILE = config.config_dir() / "faults.yaml"
PATH = ("limits", LIMIT_KEY)


def _write(tmp_path, monkeypatch, mutate=None) -> None:
    """Copy config/faults.yaml to tmp_path (optionally edited) and point $USHMA_CONFIG_DIR at it (pattern of test_mv_config)."""
    data = yaml.safe_load(BASE_FILE.read_text(encoding="utf-8"))
    if mutate is not None:
        mutate(data)
    (tmp_path / "faults.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))


def _load_modified(tmp_path, monkeypatch, mutate=None) -> FaultConfig:
    _write(tmp_path, monkeypatch, mutate)
    return config.load_fault_config()


def _set_value(value):
    def mutate(data):
        data["limits"][LIMIT_KEY]["value"] = value
    return mutate


def _replace_entry(entry):
    def mutate(data):
        data["limits"][LIMIT_KEY] = entry
    return mutate


def test_the_loaded_cap_is_the_d42_value(fc):
    # D42 (user, 24 Nov): config/faults.yaml limits.max_duration_fraction_of_run is 0.4 and reaches FaultConfig
    assert fc.max_fraction_of_run == 0.4


def test_fault_config_default_is_no_cap():
    # types.FaultConfig: max_fraction_of_run defaults to 1.0 (a FaultConfig built without it is the old behaviour)
    cfg = FaultConfig(stack_temp_c=220.0, o2_pct=7.0, condensate_return_pct=60.0,
                      fouling_stack_rise_c_per_efficiency_pp=22.0, ranges={})
    assert cfg.max_fraction_of_run == 1.0


def test_control_an_unmodified_copy_loads_to_the_same_config(tmp_path, monkeypatch, fc):
    # control: if this fails the rejection tests below prove nothing (copy or env var handling is wrong)
    assert _load_modified(tmp_path, monkeypatch) == fc


def test_control_a_valid_change_is_seen_so_nothing_is_cached(tmp_path, monkeypatch):
    # control: the loader reads $USHMA_CONFIG_DIR on every call; a changed value comes back
    assert _load_modified(tmp_path, monkeypatch, _set_value(0.25)).max_fraction_of_run == 0.25


@pytest.mark.parametrize("value", [0.4, 0.25, 0.01, 1.0, 1])
def test_valid_fraction_in_zero_exclusive_one_inclusive_loads(tmp_path, monkeypatch, value):
    # item 7: 0 < fraction <= 1; the upper bound 1.0 (no cap) is allowed, and a whole-number 1 is a number
    assert _load_modified(tmp_path, monkeypatch, _set_value(value)).max_fraction_of_run == value


def test_missing_limits_block_is_rejected(tmp_path, monkeypatch):
    # item 7: missing -> ValueError (no silent fall back to "no cap")
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, lambda d: d.pop("limits"))


def test_missing_limits_key_is_rejected(tmp_path, monkeypatch):
    # item 7: `limits:` present but without max_duration_fraction_of_run
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, lambda d: d["limits"].pop(LIMIT_KEY))


@pytest.mark.parametrize("value", [0, 0.0, -0.1, -1, 1.0001, 1.5, 2, 40, math.nan, math.inf])
def test_fraction_outside_zero_exclusive_one_inclusive_is_rejected(tmp_path, monkeypatch, value):
    # item 7: 0 -> ValueError, > 1 -> ValueError; a negative fraction and nan/inf are not in (0, 1] either
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, _set_value(value))


@pytest.mark.parametrize("value", ["0.4", "forty percent", "", None, [0.4], {"a": 0.4}])
def test_non_number_fraction_is_rejected(tmp_path, monkeypatch, value):
    # item 7: non-number -> ValueError (a string is not coerced). Python bool is not tested: True is an int subclass and
    # the SPEC/config say nothing about it (reported as an open point).
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, _set_value(value))


def test_untagged_bare_number_is_rejected(tmp_path, monkeypatch):
    # item 7 / CLAUDE.md invariant 5 and test_config.test_untagged_number_rejected: a bare 0.4 has no provenance tag
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, _replace_entry(0.4))


def test_entry_without_provenance_is_rejected(tmp_path, monkeypatch):
    # item 7: {value: 0.4} with no provenance tag
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, _replace_entry({"value": 0.4}))


def test_entry_with_unknown_provenance_word_is_rejected(tmp_path, monkeypatch):
    # item 7 / invariant 5: the tag must be one of measured | simulated | estimated | benchmark | assumption
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, _replace_entry({"value": 0.4, "provenance": "guess"}))


def test_entry_without_value_is_rejected(tmp_path, monkeypatch):
    # item 7: a tag with no value
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, _replace_entry({"provenance": "assumption"}))


def test_other_fault_config_fields_are_unchanged_by_the_cap_entry(tmp_path, monkeypatch, fc):
    # the new block does not disturb baselines or ranges: only max_fraction_of_run differs between a 0.25 file and the real one
    changed = _load_modified(tmp_path, monkeypatch, _set_value(0.25))
    assert dataclasses.replace(changed, max_fraction_of_run=fc.max_fraction_of_run) == fc
