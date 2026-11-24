import pytest

from ushma import pinch
from ushma.types import Stream


def test_textbook_four_stream_case():
    """Classic four-stream problem: dT_min 10 K -> hot utility 20, cold utility 60,
    pinch at 85 C shifted (90 hot / 80 cold). CP scaled x1000 so MJ/K -> GJ gives the same digits.
    TODO verify against the source (Kemp, Pinch Analysis and Process Integration, ch. 2) and cite the page.
    """
    hot = [Stream(170, 60, 3000), Stream(150, 30, 1500)]
    cold = [Stream(20, 135, 2000), Stream(80, 140, 4000)]
    r = pinch.problem_table(hot, cold, 10)
    assert r.q_hot_min_gj == pytest.approx(20)
    assert r.q_cold_min_gj == pytest.approx(60)
    assert r.pinch_shifted_c == r.pinch_shifted_top_c == 85
    assert r.cold_duty_gj == pytest.approx(470)
    assert r.max_recovery_gj == pytest.approx(450)


def test_energy_balance_closes():
    hot = [Stream(95, 40, 268), Stream(65, 40, 268)]
    cold = [Stream(30, 98, 268), Stream(30, 70, 268)]
    r = pinch.problem_table(hot, cold, 10)
    hot_duty = sum(s.cp_mj_per_k * (s.t_supply_c - s.t_target_c) for s in hot) / 1000
    assert r.q_hot_min_gj + hot_duty == pytest.approx(r.cold_duty_gj + r.q_cold_min_gj)


def test_larger_dt_min_recovers_less():
    hot, cold = [Stream(95, 40, 268)], [Stream(30, 98, 268)]
    assert pinch.problem_table(hot, cold, 20).max_recovery_gj < pinch.problem_table(hot, cold, 5).max_recovery_gj


def test_no_hot_streams_means_all_utility():
    r = pinch.problem_table([], [Stream(30, 60, 1000)], 10)
    assert r.q_hot_min_gj == pytest.approx(30)
    assert r.max_recovery_gj == pytest.approx(0)


def test_stream_direction_checked():
    with pytest.raises(ValueError):
        pinch.problem_table([Stream(40, 95, 1)], [], 10)
    with pytest.raises(ValueError):
        pinch.problem_table([], [Stream(98, 30, 1)], 10)


# =====================================================================================================
# Extended spec tests (SPEC_MODELS §6, §9; PLAN Phase 6 row 6a; D15, D18, D24).
# The tests above are kept as they were. Each test below names the SPEC rule it covers in its docstring.
#
# NAMES ASSUMED (SPEC and types.py do not fix them; the implementer reads them HERE, in one place):
#   pinch.problem_table(hot, cold, dt_min_k) -> PinchResult         exists today (signature from pydoc)
#   pinch.composite_curves(hot, cold) -> (hot_curve, cold_curve)    each a sequence of (enthalpy_gj, temp_c)
#                                                                   points, ascending, actual (unshifted) temps
#   pinch.time_slice_pinch(slices, dt_min_k) -> obj with .recovery_gj and .required_tank_gj
#                                                                   slices = sequence of (hot, cold) pairs, one
#                                                                   pair per time slice; tank in GJ_th (stored heat)
#   pinch.heat_pump_placement(result, *, source_inlet_c, sink_temp_c, effluent_target_c, dt_min_k) -> obj with
#                                                                   .source_outside_pinch_streams and
#                                                                   .sink_above_pinch (bools); the sink is treated as
#                                                                   a COLD stream, so it is shifted by +dt_min_k/2
# A missing name fails with "assumed name ... not implemented", so a missing function is told apart from a wrong value.
# =====================================================================================================
import dataclasses
import inspect
import math
from collections import namedtuple

from hypothesis import assume, given, settings, strategies as st

from ushma import config
from ushma.types import PinchResult

CP_WATER_MJ_PER_T_K_SPEC = 4.186        # SPEC §6: CP_MJ_per_K = m_t_per_day x 4.186
K = 1000.0                              # hand cases use CP x 1000 so that MJ/K x K -> GJ keeps the digits


def _need(name):
    fn = getattr(pinch, name, None)
    if fn is None:
        pytest.fail(f"assumed name pinch.{name} not implemented (SPEC §6 requires the feature; see header)")
    return fn


def _composite_curves(hot, cold):
    return _need("composite_curves")(hot, cold)


def _time_slice(slices, dt_min_k):
    r = _need("time_slice_pinch")(slices, dt_min_k)
    return namedtuple("Sliced", "recovery_gj required_tank_gj")(r.recovery_gj, r.required_tank_gj)


def _placement(result, source_inlet_c, sink_temp_c, effluent_target_c, dt_min_k):
    r = _need("heat_pump_placement")(result, source_inlet_c=source_inlet_c, sink_temp_c=sink_temp_c,
                                     effluent_target_c=effluent_target_c, dt_min_k=dt_min_k)
    return r.source_outside_pinch_streams, r.sink_above_pinch


def _duty_gj(streams):
    return sum(s.cp_mj_per_k * abs(s.t_supply_c - s.t_target_c) for s in streams) / 1000


def _same_result(a, b):
    for f in dataclasses.fields(PinchResult):
        assert getattr(a, f.name) == pytest.approx(getattr(b, f.name), abs=1e-9), f.name


TEXT_HOT = [Stream(170, 60, 3 * K), Stream(150, 30, 1.5 * K)]
TEXT_COLD = [Stream(20, 135, 2 * K), Stream(80, 140, 4 * K)]


# ------------------------------------------------------------------ hand-computed cases
def test_textbook_four_stream_hand_cascade():
    """SPEC §6 steps 1-5, solved by hand (CP x 1000, dT_min = 10 K, so shifts are -/+5 K).
    TODO verify against a printed textbook (Kemp, Pinch Analysis and Process Integration; Linnhoff) before citing.
      streams  H1 170->60 CP 3 | H2 150->30 CP 1.5 | C1 20->135 CP 2 | C2 80->140 CP 4   (CP in x1000 MJ/K)
      shifted  H1 165->55      | H2 145->25         | C1 25->140      | C2 85->145
      sorted shifted temps: 165, 145, 140, 85, 55, 25
      interval        dT   hot CP  cold CP   net = (hot - cold) x dT
      165-145         20   3.0     0         +60
      145-140          5   4.5     4 (C2)    +0.5 x 5  = +2.5
      140-85          55   4.5     6 (C1+C2) -1.5 x 55 = -82.5
      85-55           30   4.5     2 (C1)    +2.5 x 30 = +75
      55-25           30   1.5     2 (C1)    -0.5 x 30 = -15
      cascade from 0 at 165:  0, 60, 62.5, -20, 55, 40        -> min = -20 at 85
      Q_h,min = 20; adjusted cascade 20, 80, 82.5, 0, 75, 60 -> pinch at 85 (shifted), Q_c,min = 60
      cold duty = 2x115 + 4x60 = 470; hot duty = 3x110 + 1.5x120 = 510; recovery = 470 - 20 = 450
      first law: 20 + 510 = 470 + 60 = 530
    """  # SPEC §6 steps 1-5
    r = pinch.problem_table(TEXT_HOT, TEXT_COLD, 10)
    assert r.q_hot_min_gj == pytest.approx(20)
    assert r.q_cold_min_gj == pytest.approx(60)
    assert r.pinch_shifted_c == pytest.approx(85)
    assert r.pinch_shifted_top_c == pytest.approx(85)
    assert r.cold_duty_gj == pytest.approx(470)
    assert r.max_recovery_gj == pytest.approx(450)


def test_golden_case_from_config_with_hand_arithmetic(plant):
    """SPEC §9 row 'Pinch (time-average, dT_min 10 K)': Q_h,min 14.2 GJ, max recovery 40.2 GJ/day (74%), shifted pinch 35 C.
    Hand check. m_liquor = 8000 kg x 8 / 1000 = 64 t; CP = 64 x 4.186 = 267.904 MJ/K per stream.
      cold: 30->98, 30->60, 30->95, 30->70 : dT = 68+30+65+40 = 203 K -> 267.904 x 203 = 54.38 GJ
      hot : drains 95, 60, 90, 65 -> 40     : dT = 55+20+50+25 = 150 K -> 267.904 x 150 = 40.19 GJ
      Q_c,min = 0 (threshold problem, D24), so Q_h,min = 54.38 - 40.19 = 14.20 GJ and recovery = hot duty = 40.19 GJ
      40.19 / 54.38 = 0.739 -> 74 %.   Zero-flow region 35-55 C shifted (D24)
    """  # SPEC §9 pinch row, §6, D24
    case = config.load_golden_sanity_case()
    cp = case["fabric_kg"] * case["liquor_ratio"] / 1000 * CP_WATER_MJ_PER_T_K_SPEC
    hot = [Stream(t, case["effluent_target_temp_c"], cp) for t in case["drain_temps_c"]]
    cold = [Stream(t_fill, t_target, cp) for _, t_fill, t_target in case["baths"]]
    assert plant.pinch_dt_min_k == 10                                  # SPEC §6: dT_min = 10 K from config
    r = pinch.problem_table(hot, cold, plant.pinch_dt_min_k)
    assert r.q_hot_min_gj == pytest.approx(14.2, abs=0.1)
    assert r.max_recovery_gj == pytest.approx(40.2, abs=0.1)
    assert r.max_recovery_gj / r.cold_duty_gj == pytest.approx(0.74, abs=0.005)
    assert r.pinch_shifted_c == pytest.approx(35, abs=0.1)
    assert r.pinch_shifted_top_c == pytest.approx(55, abs=0.1)          # D24: region 35-55
    assert r.q_cold_min_gj == pytest.approx(0, abs=1e-6)
    assert r.cold_duty_gj == pytest.approx(54.4, abs=0.1)
    assert r.max_recovery_gj == pytest.approx(_duty_gj(hot), abs=1e-6)  # all hot heat is recovered


def test_overlapping_pair_cold_utility_only():
    """SPEC §6 steps 3-5. H 100->50 CP 1000 | C 40->80 CP 1000, dT_min 10 (hand arithmetic).
    shifted H 95->45, C 45->85. intervals: 95-85 hot only 1 x 10 = +10; 85-45 hot 1, cold 1 -> 0.
    cascade 0, 10, 10 -> min 0 -> Q_h,min = 0; Q_c,min = 10 (the last value); cold duty 40, recovery 40 - 0 = 40.
    Zero heat flow only at the top (95 shifted): the cascade is positive below it."""  # SPEC §6
    r = pinch.problem_table([Stream(100, 50, K)], [Stream(40, 80, K)], 10)
    assert r.q_hot_min_gj == pytest.approx(0)
    assert r.q_cold_min_gj == pytest.approx(10)
    assert r.cold_duty_gj == pytest.approx(40)
    assert r.max_recovery_gj == pytest.approx(40)
    assert r.pinch_shifted_c == pytest.approx(95)                       # docstring: coldest AND hottest zero-flow point
    assert r.pinch_shifted_top_c == pytest.approx(95)


def test_hot_and_cold_that_do_not_overlap():
    """SPEC §6 + PLAN 6a 'curves with no overlap'. H 60->40 CP 1000 | C 70->90 CP 1000, dT_min 10.
    shifted H 55->35, C 75->95. intervals: 95-75 cold -20; 75-55 none 0; 55-35 hot +20. cascade 0,-20,-20,0.
    Q_h,min = 20 (all cold duty), adjusted cascade 20,0,0,20 -> Q_c,min = 20 (all hot duty); recovery 20-20 = 0.
    Pinch region 55-75 shifted (zero flow between the two)."""  # SPEC §6, D24
    r = pinch.problem_table([Stream(60, 40, K)], [Stream(70, 90, K)], 10)
    assert r.q_hot_min_gj == pytest.approx(20)
    assert r.q_cold_min_gj == pytest.approx(20)
    assert r.max_recovery_gj == pytest.approx(0)
    assert r.pinch_shifted_c == pytest.approx(55)
    assert r.pinch_shifted_top_c == pytest.approx(75)


def test_streams_exactly_dt_min_apart_recover_everything():
    """SPEC §6 step 1, boundary 'exactly at dT_min'. H 100->50 | C 40->90, both CP 1000, dT_min 10.
    shifted H 95->45 and C 45->95 coincide: every interval nets 0, so Q_h,min = Q_c,min = 0, recovery = 50 = cold duty.
    Whole range 45-95 has zero flow: pinch region 45..95."""  # SPEC §6, D24
    r = pinch.problem_table([Stream(100, 50, K)], [Stream(40, 90, K)], 10)
    assert r.q_hot_min_gj == pytest.approx(0)
    assert r.q_cold_min_gj == pytest.approx(0)
    assert r.max_recovery_gj == pytest.approx(50)
    assert r.pinch_shifted_c == pytest.approx(45)
    assert r.pinch_shifted_top_c == pytest.approx(95)


def test_one_kelvin_inside_dt_min_needs_cold_utility_only():
    """SPEC §6, boundary just inside dT_min. H 100->50 | C 40->89, CP 1000, dT_min 10.
    shifted H 95->45, C 45->94. intervals 95-94 hot +1; 94-45 net 0. cascade 0,1,1 -> Q_h,min 0, Q_c,min 1.
    cold duty 49 = recovery."""  # SPEC §6
    r = pinch.problem_table([Stream(100, 50, K)], [Stream(40, 89, K)], 10)
    assert r.q_hot_min_gj == pytest.approx(0)
    assert r.q_cold_min_gj == pytest.approx(1)
    assert r.max_recovery_gj == pytest.approx(49)


def test_one_kelvin_beyond_dt_min_needs_hot_utility():
    """SPEC §6, boundary just beyond dT_min. H 100->50 | C 40->91, CP 1000, dT_min 10.
    shifted H 95->45, C 45->96. intervals 96-95 cold -1; 95-45 net 0. cascade 0,-1,-1 -> Q_h,min 1, Q_c,min 0.
    cold duty 51; recovery 51 - 1 = 50."""  # SPEC §6
    r = pinch.problem_table([Stream(100, 50, K)], [Stream(40, 91, K)], 10)
    assert r.q_hot_min_gj == pytest.approx(1)
    assert r.q_cold_min_gj == pytest.approx(0)
    assert r.max_recovery_gj == pytest.approx(50)


def test_dt_min_larger_than_any_driving_force_recovers_nothing():
    """PLAN 6a 'dT_min larger than any driving force (recovery 0)'. Textbook streams, dT_min 200 K: the hottest hot (170)
    minus the coldest cold (20) is 150 K < 200, so no hot heat can be used. Q_h,min = cold duty 470, Q_c,min = hot duty 510."""
    r = pinch.problem_table(TEXT_HOT, TEXT_COLD, 200)
    assert r.max_recovery_gj == pytest.approx(0)
    assert r.q_hot_min_gj == pytest.approx(470)
    assert r.q_cold_min_gj == pytest.approx(510)


def test_single_hot_stream_only_cold_utility():
    """PLAN 6a 'hot only / single stream'. H 90->40 CP 1000: hot duty 1000 x 50 / 1000 = 50 GJ, nothing to heat.
    Q_h,min 0, Q_c,min 50, cold duty 0, recovery 0."""
    r = pinch.problem_table([Stream(90, 40, K)], [], 10)
    assert r.q_hot_min_gj == pytest.approx(0)
    assert r.cold_duty_gj == pytest.approx(0)
    assert r.max_recovery_gj == pytest.approx(0)
    assert r.q_cold_min_gj == pytest.approx(50)


def test_single_cold_stream_only_hot_utility():
    """PLAN 6a 'cold only'. C 30->60 CP 1000: cold duty 30 GJ, no hot stream: Q_h,min 30, Q_c,min 0, recovery 0."""
    r = pinch.problem_table([], [Stream(30, 60, K)], 10)
    assert r.q_hot_min_gj == pytest.approx(30)
    assert r.q_cold_min_gj == pytest.approx(0)
    assert r.cold_duty_gj == pytest.approx(30)
    assert r.max_recovery_gj == pytest.approx(0)


def test_two_identical_streams_equal_one_stream_with_summed_cp():
    """PLAN 6a 'two streams with identical temperatures'. Two H 100->50 CP 500 + two C 40->80 CP 500
    equals H 100->50 CP 1000 + C 40->80 CP 1000 (same shifted breakpoints, zero-width intervals ignored)."""
    two = pinch.problem_table([Stream(100, 50, 500)] * 2, [Stream(40, 80, 500)] * 2, 10)
    one = pinch.problem_table([Stream(100, 50, K)], [Stream(40, 80, K)], 10)
    _same_result(two, one)


def test_hot_start_and_cold_target_with_same_shifted_temperature():
    """SPEC §6 step 2 (intervals): a hot supply of 90 C (shift 85) and a cold target of 80 C (shift 85) give the same
    shifted breakpoint; a zero-width interval must not break the cascade. H 90->50 | C 40->80, CP 1000, dT_min 10.
    shifted H 85->45, C 45->85: identical ranges -> all zero: Q_h,min 0, Q_c,min 0, recovery 40 = hot duty = cold duty."""
    r = pinch.problem_table([Stream(90, 50, K)], [Stream(40, 80, K)], 10)
    assert r.q_hot_min_gj == pytest.approx(0)
    assert r.q_cold_min_gj == pytest.approx(0)
    assert r.max_recovery_gj == pytest.approx(40)


def test_zero_demand_gives_zero_utilities():
    """Boundary 'zero demand'. SPEC §6 is silent on empty input; either a ValueError or all-zero utilities is acceptable,
    never a NaN or a made-up number (SPEC GAP: which one)."""
    try:
        r = pinch.problem_table([], [], 10)
    except ValueError:
        return
    assert (r.q_hot_min_gj, r.q_cold_min_gj, r.cold_duty_gj, r.max_recovery_gj) == (0, 0, 0, 0)


def test_zero_cp_stream_is_the_same_as_no_stream():
    """Boundary 'zero demand' per stream: CP 0 means zero duty. SPEC §6 is silent on whether CP = 0 is allowed;
    either ValueError or no effect on the result is acceptable."""
    base = pinch.problem_table(TEXT_HOT, TEXT_COLD, 10)
    for hot, cold in (([Stream(120, 40, 0)], []), ([], [Stream(25, 90, 0)])):
        try:
            r = pinch.problem_table(TEXT_HOT + hot, TEXT_COLD + cold, 10)
        except ValueError:
            continue
        _same_result(r, base)


@pytest.mark.parametrize("as_hot", [True, False])
def test_isothermal_stream_is_rejected_or_has_no_effect(as_hot):
    """Boundary 'equal supply and target'. types.Stream says 'hot if supply > target', so supply == target is neither hot nor
    cold (cf. the 30->30 cold_rinse bath in config/recipes.yaml). SPEC §6 is silent: ValueError or zero effect are both
    acceptable; a changed result is a silent wrong number (SPEC GAP: who filters these)."""
    base = pinch.problem_table(TEXT_HOT, TEXT_COLD, 10)
    s = Stream(60, 60, 5 * K)
    try:
        r = pinch.problem_table(TEXT_HOT + ([s] if as_hot else []), TEXT_COLD + ([] if as_hot else [s]), 10)
    except ValueError:
        return
    _same_result(r, base)


def test_stream_at_exactly_90_c_is_an_ordinary_temperature():
    """Boundary 'exactly 90 C'. The 90 C heat-pump limit belongs to E1/E5, not to the problem table: a hot stream starting
    at 90 C and a cold stream ending at 90 C are treated like any other. H 90->40 | C 40->90, CP 1000, dT_min 10:
    shifted H 85->35, C 45->95. intervals 95-85 cold -10; 85-45 net 0; 45-35 hot +10. cascade 0,-10,-10,0:
    Q_h,min 10, Q_c,min 10, cold duty 50, recovery 40."""  # SPEC §6 (the 90 C rule is SPEC §5/§3, not §6)
    r = pinch.problem_table([Stream(90, 40, K)], [Stream(40, 90, K)], 10)
    assert r.q_hot_min_gj == pytest.approx(10)
    assert r.q_cold_min_gj == pytest.approx(10)
    assert r.cold_duty_gj == pytest.approx(50)
    assert r.max_recovery_gj == pytest.approx(40)


# ------------------------------------------------------------------ metamorphic
def test_stream_order_does_not_matter():
    """SPEC §6 step 2 sorts temperatures: input order cannot change the answer."""
    _same_result(pinch.problem_table(TEXT_HOT[::-1], TEXT_COLD[::-1], 10), pinch.problem_table(TEXT_HOT, TEXT_COLD, 10))


def test_inputs_are_not_mutated_and_result_is_repeatable():
    """engine/CLAUDE.md: pure functions."""
    hot, cold = list(TEXT_HOT), list(TEXT_COLD)
    a = pinch.problem_table(hot, cold, 10)
    b = pinch.problem_table(hot, cold, 10)
    assert hot == TEXT_HOT and cold == TEXT_COLD
    assert a == b


def test_tuples_are_accepted_as_sequences():
    """Signature says Sequence[Stream]."""
    _same_result(pinch.problem_table(tuple(TEXT_HOT), tuple(TEXT_COLD), 10), pinch.problem_table(TEXT_HOT, TEXT_COLD, 10))


def test_cp_scales_every_result_linearly():
    """SPEC §6: duties are CP x dT, so tripling every CP triples every GJ figure and leaves temperatures alone."""
    base = pinch.problem_table(TEXT_HOT, TEXT_COLD, 10)
    big = pinch.problem_table([dataclasses.replace(s, cp_mj_per_k=3 * s.cp_mj_per_k) for s in TEXT_HOT],
                              [dataclasses.replace(s, cp_mj_per_k=3 * s.cp_mj_per_k) for s in TEXT_COLD], 10)
    for name in ("q_hot_min_gj", "q_cold_min_gj", "cold_duty_gj", "max_recovery_gj"):
        assert getattr(big, name) == pytest.approx(3 * getattr(base, name))
    assert big.pinch_shifted_c == base.pinch_shifted_c


def test_shifting_every_temperature_moves_only_the_pinch():
    """SPEC §6: only temperature differences enter the duties; +50 C on every stream keeps all GJ and moves the pinch by 50."""
    def up(s):
        return Stream(s.t_supply_c + 50, s.t_target_c + 50, s.cp_mj_per_k)
    r0 = pinch.problem_table(TEXT_HOT, TEXT_COLD, 10)
    r1 = pinch.problem_table([up(s) for s in TEXT_HOT], [up(s) for s in TEXT_COLD], 10)
    for name in ("q_hot_min_gj", "q_cold_min_gj", "cold_duty_gj", "max_recovery_gj"):
        assert getattr(r1, name) == pytest.approx(getattr(r0, name))
    assert r1.pinch_shifted_c == pytest.approx(r0.pinch_shifted_c + 50)


def test_problem_table_takes_no_price_or_tariff():
    """Invariant 2: the pinch result is energy only; rupees and tariffs cannot enter the problem table."""
    names = " ".join(inspect.signature(pinch.problem_table).parameters).lower()
    assert not any(w in names for w in ("price", "tariff", "rs", "cost"))


# ------------------------------------------------------------------ first law and identities
@pytest.mark.parametrize("hot, cold, dt", [
    (TEXT_HOT, TEXT_COLD, 10),
    (TEXT_HOT, TEXT_COLD, 200),
    ([Stream(60, 40, K)], [Stream(70, 90, K)], 10),
    ([Stream(100, 50, K)], [Stream(40, 90, K)], 10),
    ([], [Stream(30, 60, K)], 10),
    ([Stream(90, 40, K)], [], 10),
])
def test_first_law_identity_on_hand_cases(hot, cold, dt):
    """SPEC §6 / PLAN §1: Q_h,min + hot duty = cold duty + Q_c,min; both utilities >= 0; recovery = cold duty - Q_h,min."""
    r = pinch.problem_table(hot, cold, dt)
    assert r.q_hot_min_gj >= 0 and r.q_cold_min_gj >= 0
    assert r.q_hot_min_gj - r.q_cold_min_gj == pytest.approx(r.cold_duty_gj - _duty_gj(hot), abs=1e-9)
    assert r.cold_duty_gj == pytest.approx(_duty_gj(cold))
    assert r.max_recovery_gj == pytest.approx(r.cold_duty_gj - r.q_hot_min_gj)   # SPEC §6 step 5


# ------------------------------------------------------------------ invalid input
@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("where", ["t_supply_c", "t_target_c", "cp_mj_per_k"])
def test_non_finite_stream_values_are_rejected(where, bad):
    """Never a silent wrong number: NaN/inf in a stream raises ValueError (engine rule; SPEC GAP: not stated in §6)."""
    hot_good = dict(t_supply_c=100.0, t_target_c=40.0, cp_mj_per_k=1000.0)
    with pytest.raises(ValueError):
        pinch.problem_table([Stream(**{**hot_good, where: bad})], [Stream(20, 80, 1000)], 10)
    cold_good = dict(t_supply_c=20.0, t_target_c=80.0, cp_mj_per_k=1000.0)
    with pytest.raises(ValueError):
        pinch.problem_table([Stream(100, 40, 1000)], [Stream(**{**cold_good, where: bad})], 10)


def test_negative_flow_capacity_is_rejected():
    """Negative CP is non-physical; it would flip the sign of a duty. ValueError (SPEC GAP: not stated in §6)."""
    with pytest.raises(ValueError):
        pinch.problem_table([Stream(100, 40, -1000)], [Stream(20, 80, 1000)], 10)
    with pytest.raises(ValueError):
        pinch.problem_table([Stream(100, 40, 1000)], [Stream(20, 80, -1000)], 10)


@pytest.mark.parametrize("bad", [-10, -0.001, math.nan, math.inf])
def test_bad_dt_min_is_rejected(bad):
    """SPEC §6: dT_min is a positive config value (10 K). Negative, NaN or infinite raises ValueError."""
    with pytest.raises(ValueError):
        pinch.problem_table(TEXT_HOT, TEXT_COLD, bad)


def test_dt_min_zero_is_allowed():
    """PLAN 6a lists 'dT_min 0' as an edge case; SPEC §6 only forbids nothing here and textbooks allow dT_min = 0
    (composite curves touching, the thermodynamic limit). Decision (main session, 24 Nov): allowed, returns a normal result
    that obeys the first-law identity. Recorded as a spec gap in the report; flip this test if a human decides otherwise."""
    r = pinch.problem_table(TEXT_HOT, TEXT_COLD, 0)
    assert r.q_hot_min_gj >= 0 and r.q_cold_min_gj >= 0
    hot_duty = sum(s.cp_mj_per_k * (s.t_supply_c - s.t_target_c) for s in TEXT_HOT) / 1000.0
    assert r.q_hot_min_gj + hot_duty == pytest.approx(r.cold_duty_gj + r.q_cold_min_gj, abs=1e-9)   # first law


# ------------------------------------------------------------------ units in names
def test_units_live_in_names():
    """Invariant 6: every field and parameter of the pinch contract carries its unit. (A Kelvin value passed as t_*_c
    cannot be caught by any test; this checks names only.)"""
    assert [f.name for f in dataclasses.fields(Stream)] == ["t_supply_c", "t_target_c", "cp_mj_per_k"]
    for f in dataclasses.fields(PinchResult):
        assert f.name.endswith(("_gj", "_c")), f.name
    assert "dt_min_k" in inspect.signature(pinch.problem_table).parameters


def test_result_is_a_frozen_pinch_result():
    """types.py contract: PinchResult is a frozen dataclass; the pinch region is ordered (D24)."""
    r = pinch.problem_table(TEXT_HOT, TEXT_COLD, 10)
    assert isinstance(r, PinchResult)
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.q_hot_min_gj = 0.0                                             # type: ignore[misc]
    assert r.pinch_shifted_c <= r.pinch_shifted_top_c


# ------------------------------------------------------------------ hypothesis properties
_temp = st.integers(0, 200).map(float)
_drop = st.integers(1, 100).map(float)
_cp = st.integers(1, 5000).map(float)
_dt = st.integers(1, 60).map(float)


@st.composite
def _hot(draw):
    t = draw(_temp)
    return Stream(t + draw(_drop), t, draw(_cp))


@st.composite
def _cold(draw):
    t = draw(_temp)
    return Stream(t, t + draw(_drop), draw(_cp))


_hots = st.lists(_hot(), max_size=4)
_colds = st.lists(_cold(), max_size=4)
PROP = settings(deadline=10_000, max_examples=50)
TOL = 1e-6


@PROP
@given(_hots, _colds, _dt)
def test_property_first_law_and_nonnegative_utilities(hot, cold, dt):
    """SPEC §6 / PLAN §1: Q_h,min - Q_c,min = cold duty - hot duty; Q_h,min, Q_c,min >= 0;
    0 <= recovery <= min(hot duty, cold duty)."""
    assume(hot or cold)          # SPEC GAP: an empty problem is rejected (ValueError), see zero-demand test
    r = pinch.problem_table(hot, cold, dt)
    assert r.q_hot_min_gj >= -TOL and r.q_cold_min_gj >= -TOL
    assert r.q_hot_min_gj - r.q_cold_min_gj == pytest.approx(_duty_gj(cold) - _duty_gj(hot), abs=TOL)
    assert r.cold_duty_gj == pytest.approx(_duty_gj(cold), abs=TOL)
    assert -TOL <= r.max_recovery_gj <= min(_duty_gj(hot), _duty_gj(cold)) + TOL
    assert r.max_recovery_gj == pytest.approx(r.cold_duty_gj - r.q_hot_min_gj, abs=TOL)


@PROP
@given(_hots, _colds, _hot(), _dt)
def test_property_adding_a_hot_stream_never_raises_hot_utility(hot, cold, extra, dt):
    """A hot stream of duty D lifts every cascade point by between 0 and D: Q_h,min can only fall, Q_c,min only rise,
    and the first-law identity still holds."""
    assume(hot or cold)          # SPEC GAP: an empty problem is rejected (ValueError), see zero-demand test
    a = pinch.problem_table(hot, cold, dt)
    b = pinch.problem_table(hot + [extra], cold, dt)
    assert b.q_hot_min_gj <= a.q_hot_min_gj + TOL
    assert b.q_cold_min_gj >= a.q_cold_min_gj - TOL
    assert b.q_hot_min_gj - b.q_cold_min_gj == pytest.approx(b.cold_duty_gj - _duty_gj(hot + [extra]), abs=TOL)


@PROP
@given(_hots, _colds, _cold(), _dt)
def test_property_adding_a_cold_stream_never_lowers_hot_utility(hot, cold, extra, dt):
    """Mirror of the hot case: Q_h,min can only rise, Q_c,min only fall; identity still holds."""
    assume(hot or cold)          # SPEC GAP: an empty problem is rejected (ValueError), see zero-demand test
    a = pinch.problem_table(hot, cold, dt)
    b = pinch.problem_table(hot, cold + [extra], dt)
    assert b.q_hot_min_gj >= a.q_hot_min_gj - TOL
    assert b.q_cold_min_gj <= a.q_cold_min_gj + TOL
    assert b.q_hot_min_gj - b.q_cold_min_gj == pytest.approx(_duty_gj(cold + [extra]) - _duty_gj(hot), abs=TOL)


@PROP
@given(_hots, _colds, _dt, _dt)
def test_property_raising_dt_min_never_lowers_utilities(hot, cold, dt_a, dt_b):
    """Larger dT_min shrinks usable driving force: Q_h,min (and by the first law Q_c,min) never fall; recovery never rises."""
    assume(hot or cold)          # SPEC GAP: an empty problem is rejected (ValueError), see zero-demand test
    lo, hi = sorted((dt_a, dt_b))
    a = pinch.problem_table(hot, cold, lo)
    b = pinch.problem_table(hot, cold, hi)
    assert b.q_hot_min_gj >= a.q_hot_min_gj - TOL
    assert b.q_cold_min_gj >= a.q_cold_min_gj - TOL
    assert b.max_recovery_gj <= a.max_recovery_gj + TOL


@PROP
@given(_hots, _colds, _dt, st.integers(1, 5))
def test_property_cp_scaling_and_order_invariance(hot, cold, dt, k):
    """Metamorphic: reversing input order changes nothing; multiplying every CP by k multiplies the GJ figures by k."""
    assume(hot or cold)          # SPEC GAP: an empty problem is rejected (ValueError), see zero-demand test
    a = pinch.problem_table(hot, cold, dt)
    r = pinch.problem_table(hot[::-1], cold[::-1], dt)
    assert (r.q_hot_min_gj, r.q_cold_min_gj) == pytest.approx((a.q_hot_min_gj, a.q_cold_min_gj), abs=TOL)
    big = pinch.problem_table([dataclasses.replace(s, cp_mj_per_k=k * s.cp_mj_per_k) for s in hot],
                              [dataclasses.replace(s, cp_mj_per_k=k * s.cp_mj_per_k) for s in cold], dt)
    assert big.q_hot_min_gj == pytest.approx(k * a.q_hot_min_gj, abs=TOL * k)
    assert big.max_recovery_gj == pytest.approx(k * a.max_recovery_gj, abs=TOL * k)


@PROP
@given(_hots, _colds, _dt)
def test_property_pinch_region_is_ordered(hot, cold, dt):
    """D24: the coldest zero-flow shifted temperature never exceeds the hottest (checked only when streams exist)."""
    if not hot and not cold:
        return
    r = pinch.problem_table(hot, cold, dt)
    assert r.pinch_shifted_c <= r.pinch_shifted_top_c


# ------------------------------------------------------------------ P1: composite curves (SPEC §6 last bullet; PLAN 6a)
def test_composite_curves_hand_breakpoints():
    """SPEC §6 'Plot hot and cold composite curves (T vs cumulative enthalpy)'. Textbook streams, actual temperatures, hand sums:
      hot  breakpoints 30, 60, 150, 170: 30-60 H2 only 1.5 x 30 = 45; 60-150 H1+H2 4.5 x 90 = 405; 150-170 H1 3 x 20 = 60
           -> (0,30) (45,60) (450,150) (510,170)            span 510 = hot duty
      cold breakpoints 20, 80, 135, 140: 20-80 C1 2 x 60 = 120; 80-135 C1+C2 6 x 55 = 330; 135-140 C2 4 x 5 = 20
           -> (0,20) (120,80) (450,135) (470,140)            span 470 = cold duty
    Enthalpy is taken relative to each curve's first point (a horizontal offset is the implementer's choice)."""
    hot_pts, cold_pts = _composite_curves(TEXT_HOT, TEXT_COLD)
    for pts, expected in ((hot_pts, [(0, 30), (45, 60), (450, 150), (510, 170)]),
                          (cold_pts, [(0, 20), (120, 80), (450, 135), (470, 140)])):
        h0 = pts[0][0]
        got = [(h - h0, t) for h, t in pts]
        for e in expected:
            assert any(abs(e[0] - g[0]) < 1e-6 and abs(e[1] - g[1]) < 1e-6 for g in got), (e, got)


@PROP
@given(_hots, _colds)
def test_property_composite_curves_monotone_and_span_equals_duty(hot, cold):
    """PLAN 6a 'curves monotone and ending at total duty': enthalpy and temperature never decrease along each curve, and
    the enthalpy span (last - first) equals the stream duty. Temperatures run from the coldest to the hottest stream end."""
    hot_pts, cold_pts = _composite_curves(hot, cold)
    for pts, streams in ((hot_pts, hot), (cold_pts, cold)):
        if not streams:
            assert len(pts) == 0 or pts[-1][0] == pts[0][0]
            continue
        hs, ts = [p[0] for p in pts], [p[1] for p in pts]
        assert all(b >= a - TOL for a, b in zip(hs, hs[1:]))
        assert all(b >= a - TOL for a, b in zip(ts, ts[1:]))
        assert hs[-1] - hs[0] == pytest.approx(_duty_gj(streams), abs=TOL)
        lo = min(min(s.t_supply_c, s.t_target_c) for s in streams)
        hi = max(max(s.t_supply_c, s.t_target_c) for s in streams)
        assert (ts[0], ts[-1]) == pytest.approx((lo, hi))


# ------------------------------------------------------------------ P1: time-slice cascade and required tank (SPEC §6)
def test_one_slice_with_everything_equals_the_time_average():
    """PLAN 6a 'slice of 24 h reproduces time-average': one slice holding all streams recovers max_recovery_gj
    (450 on the textbook streams) and needs no tank."""
    r = _time_slice([(TEXT_HOT, TEXT_COLD)], 10)
    assert r.recovery_gj == pytest.approx(pinch.problem_table(TEXT_HOT, TEXT_COLD, 10).max_recovery_gj)
    assert r.recovery_gj == pytest.approx(450)
    assert r.required_tank_gj == pytest.approx(0, abs=1e-9)


def test_heat_that_crosses_slices_needs_storage():
    """SPEC §6 time-slice bullet: heat that would cross slices is only recoverable through storage -> required tank capacity.
    Slice 1: H 100->50 CP 1000 only. Slice 2: C 40->90 CP 1000 only (time-average recovers 50 GJ, see the exactly-dT_min test).
    Within each slice nothing can be exchanged: slice recovery 0. The 50 GJ that would cross needs a 50 GJ_th store.
    ASSUMPTION: tank capacity is reported as stored heat in GJ_th (SPEC does not say GJ or m3)."""
    r = _time_slice([([Stream(100, 50, K)], []), ([], [Stream(40, 90, K)])], 10)
    assert r.recovery_gj == pytest.approx(0)
    assert r.required_tank_gj == pytest.approx(50)


def test_slice_recovery_is_at_most_the_time_average_textbook():
    """PLAN 6a 'slice of 1 h recovers <= time-average'. Textbook streams split: slice 1 = H1, H2, C1; slice 2 = C2."""
    r = _time_slice([(TEXT_HOT, [TEXT_COLD[0]]), ([], [TEXT_COLD[1]])], 10)
    assert 0 <= r.recovery_gj <= 450 + 1e-9
    assert r.required_tank_gj >= 0


@PROP
@given(st.lists(st.tuples(_hots, _colds), min_size=1, max_size=3), _dt)
def test_property_sliced_recovery_at_most_time_average(slices, dt):
    """PLAN 6a: partitioning the same streams over slices never recovers more than the time-average problem table,
    and the required tank is never negative."""
    all_hot = [s for h, _ in slices for s in h]
    all_cold = [s for _, c in slices for s in c]
    assume(all_hot or all_cold)          # SPEC GAP: an empty problem is rejected (ValueError), as in the other property tests
    avg = pinch.problem_table(all_hot, all_cold, dt).max_recovery_gj
    r = _time_slice(slices, dt)
    assert -TOL <= r.recovery_gj <= avg + TOL
    assert r.required_tank_gj >= -TOL


# ------------------------------------------------------------------ P1: heat-pump placement check (SPEC §6, D24)
def _golden_pinch(plant):
    case = config.load_golden_sanity_case()
    cp = case["fabric_kg"] * case["liquor_ratio"] / 1000 * CP_WATER_MJ_PER_T_K_SPEC
    hot = [Stream(t, case["effluent_target_temp_c"], cp) for t in case["drain_temps_c"]]
    cold = [Stream(a, b, cp) for _, a, b in case["baths"]]
    return pinch.problem_table(hot, cold, plant.pinch_dt_min_k), case["effluent_target_temp_c"]


def test_placement_source_below_effluent_target_and_sink_above_pinch(plant):
    """SPEC §6 / D24: golden case, effluent target 40 C, pinch region 35-55 shifted. Source = effluent cooled to 30 C
    (<= 40): outside the pinch streams. Sink 90 C -> shifted 95 >= 55: above the pinch."""
    r, t_etp = _golden_pinch(plant)
    src, sink = _placement(r, 30, 90, t_etp, plant.pinch_dt_min_k)
    assert src is True and sink is True


def test_placement_source_boundary_is_the_effluent_target(plant):
    """SPEC §6 'source inlet <= effluent target temperature': exactly 40 passes, 40.5 fails."""
    r, t_etp = _golden_pinch(plant)
    assert _placement(r, t_etp, 90, t_etp, plant.pinch_dt_min_k)[0] is True
    assert _placement(r, t_etp + 0.5, 90, t_etp, plant.pinch_dt_min_k)[0] is False


def test_placement_sink_boundary_is_pinch_top(plant):
    """SPEC §6 'sink temperature, shifted, >= pinch_shifted_top_c': pinch top 55 and dT_min 10, so (assuming the sink is a
    cold stream shifted by +5 K) a 50 C sink sits exactly on the boundary (55 >= 55 passes) and 49.5 C fails."""
    r, t_etp = _golden_pinch(plant)
    assert _placement(r, 30, 50, t_etp, plant.pinch_dt_min_k)[1] is True
    assert _placement(r, 30, 49.5, t_etp, plant.pinch_dt_min_k)[1] is False
