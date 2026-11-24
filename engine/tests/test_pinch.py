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


# =====================================================================================================
# P1 review round (DECISIONS D44): time-slice tank rules and the placement check, tested from the rules.
#
# Rules under test (D44, pinch.time_slice_pinch docstring), all numbers below derived by hand, not from the code:
#   * recovery_gj = sum over slices of the in-slice max recovery.
#   * released_i = Q_c,min of slice i (hot heat left over); needed_i = Q_h,min of slice i (cold demand left).
#   * cross_gj = max_recovery(all streams as one slice) - recovery_gj: the cap on heat moved across slices.
#   * A slice draws only from stock released by EARLIER slices (never its own surplus); no wrap-around.
#   * Draws are spent against the cap in time order, so the LATEST draws are trimmed first.
#   * Matching is FIFO (oldest stock is drawn first). FIFO is a conservative simplification: the tank it reports
#     is an upper bound of what a smarter matching would need. The tests pin the FIFO figure on purpose.
#   * required_tank_gj = max over slice boundaries b of the heat released before b that is drawn at or after b.
# CP is in the K = 1000 convention of this file: duty_GJ = CP x dT / 1000, so CP 200 over 50 K is 10 GJ. dT_min = 10 K.
# =====================================================================================================
import typing

from ushma.types import HeatPumpPlacement, TimeSlicePinchResult

DT10 = 10.0


def H(t_from_c, t_to_c, cp):
    """Hot stream shorthand."""
    return Stream(t_from_c, t_to_c, cp)


def C(t_from_c, t_to_c, cp):
    """Cold stream shorthand."""
    return Stream(t_from_c, t_to_c, cp)


IDLE = ([], [])


@pytest.mark.parametrize("name, slices, recovery_gj, tank_gj", [
    pytest.param(
        "multi_origin_fifo",
        [([H(100, 50, 200)], []), ([H(100, 50, 200)], []), ([], [C(40, 90, 200)]), ([], [C(40, 90, 200)])], 0, 20,
        id="1-multi-origin-fifo"),
    pytest.param(
        "partly_drawn_parcel",
        [([H(100, 50, 400)], []), ([], [C(40, 90, 200)]), ([], [C(40, 90, 200)])], 0, 20,
        id="2-partly-drawn-parcel"),
    pytest.param(
        "no_wrap_around",
        [([], [C(40, 90, 200)]), ([H(100, 50, 200)], [])], 0, 0,
        id="3-no-wrap-around"),
    pytest.param(
        "cap_binds_fully",
        [([H(45, 35, 1000)], []), ([], [C(60, 90, 1000)])], 0, 0,
        id="4-cap-binds-fully"),
    pytest.param(
        "cap_trims_partly",
        [([H(45, 35, 1000), H(100, 90, 500)], []), ([], [C(60, 90, 1000)])], 0, 5,
        id="5-cap-trims-partly"),
    pytest.param(
        "no_draw_from_a_later_release",
        [([H(60, 40, 1000)], [C(70, 90, 1000)]), ([H(100, 50, 1000)], [])], 0, 0,
        id="6-no-draw-from-a-later-release"),
    pytest.param(
        "undrawn_stock_is_not_stored",
        [([H(100, 50, 200)], []), ([H(100, 50, 200)], []), ([], [C(40, 90, 200)])], 0, 10,
        id="8-undrawn-stock-is-not-stored"),
    pytest.param(
        "cold_slice_before_hot_slice_draws_nothing",
        [([], [C(40, 90, 200)]), ([H(100, 50, 200)], []), ([], [C(40, 90, 200)])], 0, 10,
        id="9-first-slice-need-is-unfed"),
    pytest.param(
        "in_slice_recovery_is_not_stored_again",
        [([H(100, 50, 200)], [C(40, 90, 200)]), ([], [C(40, 90, 200)])], 10, 0,
        id="10-in-slice-recovery-not-stored"),
    pytest.param(
        "no_self_draw_cap_would_be_used_up",
        [([H(60, 40, 1000)], [C(70, 90, 1000)]), ([], [C(40, 60, 1000)])], 0, 10,
        id="11-no-self-draw"),
    pytest.param(
        "cap_is_cumulative_across_draws",
        [([H(100, 50, 200)], []), ([], [C(40, 90, 100)]), ([], [C(130, 180, 100)])], 0, 5,
        id="12-cap-is-cumulative"),
    pytest.param(
        "cap_subtracts_in_slice_recovery",
        [([H(45, 35, 1000), H(100, 50, 200)], [C(40, 90, 200)]), ([], [C(60, 90, 1000)])], 10, 0,
        id="13-cap-subtracts-in-slice-recovery"),
    pytest.param(
        "cap_trims_the_latest_draw_first",
        [([H(100, 50, 100)], []), ([], [C(40, 90, 100)]), ([H(100, 50, 100)], []), ([H(100, 50, 100)], []),
         ([], [C(40, 90, 100)]), ([], [C(130, 180, 100)])], 0, 5,
        id="14-trim-latest-first"),
    pytest.param(
        "fifo_not_lifo",
        [([H(100, 50, 200)], []), ([], [C(40, 90, 100)]), ([H(100, 50, 200)], []), ([], [C(40, 90, 100)])], 0, 10,
        id="15-fifo-not-lifo"),
])
def test_tank_hand_cases(name, slices, recovery_gj, tank_gj):
    """D44 tank rules, hand-derived (dT_min 10 K, duty = CP x dT / 1000).

    1 multi-origin FIFO. S0, S1: hot 100->50 CP 200 (10 GJ released each); S2, S3: cold 40->90 CP 200 (10 GJ needed each).
      Shifted ranges coincide, so the time-average recovers min(20, 20) = 20; slices alone recover 0, so cap = 20.
      S2 draws 10 (S0 parcel), S3 draws 10 (S1 parcel). Held at boundaries 1|2|3 = 10, 20, 10 -> tank 20, recovery 0.
    2 partly drawn parcel. S0 hot 100->50 CP 400 releases 20; S1, S2 need 10 each; cap 20. Boundaries hold 20, 10 -> tank 20.
    3 no wrap-around. S0 needs 10 but nothing is released before it; S1's heat has no later slice. No draw -> tank 0.
    4 cap binds fully. S0 hot 45->35 (10 GJ), S1 cold 60->90 (30 GJ). Shifted hot 40->30, cold 65->95: no overlap, so the
      time-average recovery is 0 and the cap is 0. The tank is 0 although 10 GJ is released and 30 GJ is needed.
    5 cap trims partly. S0 adds hot 100->90 CP 500 (5 GJ): S0 releases 15. Time-average: shifted hot 95->85 meets cold 65->95
      over 85-95: net -5 there, -20 on 65-85, 0 on 40-65, +10 on 30-40 -> cascade 0,-5,-25,-25,-15 -> Q_h,min 25, recovery
      30 - 25 = 5 = cap. S1 would draw min(30, 15) = 15, trimmed to 5 -> tank 5.
    6 no draw from a later release. S0 holds hot 60->40 and cold 70->90 (recovery 0, needs 20, releases 20), S1 holds hot
      100->50 (releases 50, needs 0). All streams as one slice recover 20, so the cap is 20; but S0's need can only come
      from slices BEFORE S0 (none), and nothing after S0 needs heat -> tank 0. This pins "no draw from a LATER slice"
      (S1's 50 GJ must not feed S0). It does NOT pin "no self-draw": letting S0 draw its own 20 GJ would not cross a
      slice boundary and could not change the tank. That rule is case 11.
    8 undrawn stock is not stored. S0, S1 release 10 each; only S2 (needs 10) draws, FIFO from S0. Boundaries hold 10, 10
      -> tank 10, not the 20 of 'everything released'.
    9 S0 needs but has no earlier stock; S1 releases 10; S2 draws it. Boundaries hold 0, 10 -> tank 10 (time-average
      recovers 10 of 20 cold demand, cap 10).
    10 S0 recovers 10 inside (hot and cold exactly dT_min apart) and releases nothing (Q_c,min 0); time-average recovery
      is 10 too, so cap = 0: tank 0, recovery 10. This pins only that in-slice recovery is not stored again (S0 has no
      stock to draw even if the cap were wrongly 10). The cap subtraction itself is case 13.
    11 no self-draw (hand cascade). S0: hot 60->40 CP 1000 (20 GJ), cold 70->90 CP 1000 (20 GJ); S1: cold 40->60 CP 1000
      (20 GJ). Per slice: S0 shifted hot 55-35 and cold 75-95 never overlap -> recovery 0, Q_h,min 20, Q_c,min 20
      (releases 20, needs 20); S1 Q_h,min 20, releases 0. All streams: shifted hot 55-35, cold1 75-95, cold2 45-65;
      intervals 95-75 cold -20, 75-65 0, 65-55 -10, 55-45 hot-cold 0, 45-35 hot +10 -> cascade 0,-20,-20,-30,-30,-20,
      Q_h,min 30, cold duty 40, recovery 10, cap = 10 - 0 = 10. S0 has no EARLIER stock, so draws 0 (if it could draw its
      own surplus it would use up the cap and S1 would get nothing, tank 0). S1 draws min(20, 20, cap 10) = 10 from S0's
      parcel, held at boundary 1: tank 10, recovery 0.
    12 cap is cumulative. S0 hot 100->50 CP 200 releases 10; S1 cold 40->90 CP 100 needs 5; S2 cold 130->180 CP 100 needs 5.
      All streams: shifted hot 95-45 CP 200, cold1 45-95 CP 100, cold2 135-185 CP 100 (above every hot stream, no
      overlap). Cold1 is covered by the hot stream: recovery 100 x 50 / 1000 = 5, cap 5. S1 draws min(5, 10, 5) = 5 and
      uses the whole cap; S2 draws 0 although 5 GJ of stock is left. Held at boundary 1: 5 -> tank 5. A cap applied
      per draw instead of cumulatively would let S2 draw 5 too (tank 10).
    13 cap subtracts in-slice recovery. S0: hot 45->35 CP 1000 (10 GJ) and hot 100->50 CP 200 (10 GJ), cold 40->90 CP 200
      (10 GJ); S1: cold 60->90 CP 1000 (30 GJ). S0: shifted hot2 95-45 and cold 45-95 coincide -> recovers 10; hot1 40-30
      has no partner -> releases 10, Q_h,min 0. S1 alone: needs 30. All streams: intervals 95-65 hot 200 cold 1200
      -> -30, 65-45 0, 45-40 0, 40-30 hot +10 -> cascade 0,-30,-30,-30,-20, Q_h,min 30, cold duty 40, recovery 10.
      cap = 10 - 10 (in-slice) = 0, so S1 draws 0 although S0 holds 10 GJ and S1 needs 30: tank 0, recovery 10. Without
      subtracting the in-slice recovery the cap would be 10 and the tank 10.
    14 trim order. Six slices, each stream 5 GJ (CP 100 over 50 K): S0 releases 5, S1 needs 5, S2 releases 5, S3 releases
      5, S4 needs 5, S5 needs 5 (cold 130->180, above every hot stream). All streams: 3 hot (CP 300 over 95-45 shifted)
      against cold1 + cold4 (CP 200 over 45-95): both colds are covered, recovery 10 = cap; S5 has no partner. Draws
      before the cap: S1 5, S4 5, S5 5 = 15. Spent in time order the cap (10) covers S1 and S4 and trims S5 to 0. FIFO:
      S1 takes S0's parcel (held at boundary 1), S4 takes S2's parcel (held at boundaries 3 and 4). Stock at
      boundaries 1..5: 5, 0, 5, 5, 0 -> tank 5. Trimming the EARLIEST draw first would zero S1, S4 would take S0's
      parcel (boundaries 1-4) and S5 S2's (boundaries 3-5): peak 10.
    15 FIFO not LIFO. S0 hot 100->50 CP 200 releases 10; S1 cold 40->90 CP 100 needs 5; S2 releases 10; S3 needs 5. All
      streams: hot CP 400 on 95-45 vs cold CP 200 on 45-95: recovery 10 = cap, spent in full. S1 takes 5 of S0's parcel;
      FIFO gives S3 the oldest remaining stock, S0's other 5 (held at boundaries 1, 2, 3). Boundary 1 holds 5 + 5 = 10:
      tank 10. LIFO would give S3 the S2 parcel (held at boundary 3 only): peak 5. FIFO is the documented rule (D44), so
      this test pins the conservative upper bound.
    """
    r = _time_slice(slices, DT10)
    assert r.recovery_gj == pytest.approx(recovery_gj, abs=1e-9), name
    assert r.required_tank_gj == pytest.approx(tank_gj, abs=1e-9), name


def test_idle_slice_between_slices_leaves_the_result_unchanged():
    """An idle slice (no streams) contributes 0 and holds the stock as it is (docstring). Case 1 with an idle slice
    between S0 and S1, at the start, and at the end: tank 20, recovery 0 as without it."""
    s = [([H(100, 50, 200)], []), ([H(100, 50, 200)], []), ([], [C(40, 90, 200)]), ([], [C(40, 90, 200)])]
    for pos in range(len(s) + 1):
        r = _time_slice(s[:pos] + [IDLE] + s[pos:], DT10)
        assert r.recovery_gj == pytest.approx(0, abs=1e-9), pos
        assert r.required_tank_gj == pytest.approx(20, abs=1e-9), pos


@pytest.mark.parametrize("n", [1, 2, 5])
def test_all_idle_slices_give_zero_and_zero(n):
    """Docstring: if every slice is idle the result is 0 and 0."""
    r = _time_slice([IDLE] * n, DT10)
    assert (r.recovery_gj, r.required_tank_gj) == (0, 0)


def test_tank_is_zero_for_a_single_slice_whatever_it_holds():
    """'One slice holding everything gives 0': stock released in a slice is never drawn by that same slice."""
    for hot, cold in ((TEXT_HOT, TEXT_COLD), ([H(100, 50, K)], []), ([], [C(40, 90, K)]),
                      ([H(60, 40, K)], [C(70, 90, K)])):
        assert _time_slice([(hot, cold)], DT10).required_tank_gj == pytest.approx(0, abs=1e-9)


def test_order_of_slices_matters_hot_first_stores_cold_first_does_not():
    """Heat has a clock: hot slice then cold slice needs a 10 GJ store; the same two slices in the other order need none
    (no wrap-around). Both recover 0 inside slices."""
    hot_s, cold_s = ([H(100, 50, 200)], []), ([], [C(40, 90, 200)])
    assert _time_slice([hot_s, cold_s], DT10).required_tank_gj == pytest.approx(10, abs=1e-9)
    assert _time_slice([cold_s, hot_s], DT10).required_tank_gj == pytest.approx(0, abs=1e-9)


def test_time_slice_inputs_are_not_mutated_and_result_is_repeatable():
    """engine/CLAUDE.md: pure functions."""
    slices = [([H(100, 50, 200)], []), ([], [C(40, 90, 200)])]
    snapshot = [(list(h), list(c)) for h, c in slices]
    a = pinch.time_slice_pinch(slices, DT10)
    b = pinch.time_slice_pinch(slices, DT10)
    assert slices == snapshot
    assert a == b
    assert isinstance(a, TimeSlicePinchResult)


# ------------------------------------------------------------------ time-slice: invalid input
_GOOD_SLICES = [([H(100, 50, 200)], []), ([], [C(40, 90, 200)])]


def test_time_slice_rejects_no_slices():
    """Docstring: ValueError for no slices."""
    with pytest.raises(ValueError):
        pinch.time_slice_pinch([], DT10)
    with pytest.raises(ValueError):
        pinch.time_slice_pinch((), DT10)


@pytest.mark.parametrize("make_bad_slice", [
    pytest.param(lambda: ([H(100, 50, 200)],), id="one-tuple"),
    pytest.param(lambda: ([H(100, 50, 200)], [], []), id="triple"),
    pytest.param(lambda: (x for x in ([H(100, 50, 200)], [])), id="generator-even-with-two-items"),
    pytest.param(lambda: None, id="None"),
    pytest.param(lambda: 42, id="number"),
    pytest.param(lambda: ["not a stream"], id="bare-list-of-text"),
])
def test_time_slice_rejects_a_slice_that_is_not_a_hot_cold_pair(make_bad_slice):
    """A slice must be a (hot_streams, cold_streams) pair (docstring). Anything else is a ValueError, never TypeError,
    AttributeError or a silent wrong number (reviewer finding: a generator used to raise TypeError)."""
    with pytest.raises(ValueError):
        pinch.time_slice_pinch([_GOOD_SLICES[0], make_bad_slice()], DT10)


@pytest.mark.parametrize("hot, cold", [
    pytest.param(["not a stream"], [], id="hot-item-not-a-Stream"),
    pytest.param([], ["not a stream"], id="cold-item-not-a-Stream"),
    pytest.param([Stream(40, 100, 200)], [], id="hot-stream-pointing-up"),
    pytest.param([], [Stream(90, 40, 200)], id="cold-stream-pointing-down"),
    pytest.param([Stream(100, 50, -200)], [], id="negative-cp"),
    pytest.param([Stream(100, 50, math.nan)], [], id="nan-cp"),
    pytest.param([], [Stream(math.inf, 90, 200)], id="inf-temperature"),
])
def test_time_slice_rejects_malformed_streams(hot, cold):
    """Docstring: ValueError for malformed streams (same checks as problem_table)."""
    with pytest.raises(ValueError):
        pinch.time_slice_pinch(_GOOD_SLICES + [(hot, cold)], DT10)


def _one_shot_generator(streams):
    """A generator of VALID streams: one pass only, so a validating pass would exhaust it and a later pass would see nothing."""
    return (s for s in streams)


@pytest.mark.parametrize("which", ["hot", "cold"])
@pytest.mark.parametrize("bad_kind", ["generator", "none"])
def test_problem_table_rejects_a_generator_or_none_as_a_stream_list(which, bad_kind):
    """Both lists must be Sequences (signature). A generator of valid streams or None is a ValueError, never a result:
    a silently consumed generator would be read as an empty list and return a wrong number. (Expectation comes from the
    caller's contract; the docstring only says Sequence. ValueError strictly, so TypeError/AttributeError also fail.)"""
    bad = _one_shot_generator([H(100, 50, 200)] if which == "hot" else [C(40, 90, 200)]) if bad_kind == "generator" else None
    hot = bad if which == "hot" else [H(100, 50, 200)]
    cold = bad if which == "cold" else [C(40, 90, 200)]
    with pytest.raises(ValueError):
        pinch.problem_table(hot, cold, DT10)


@pytest.mark.parametrize("position", ["first", "last"])
@pytest.mark.parametrize("which", ["hot", "cold"])
@pytest.mark.parametrize("bad_kind", ["generator", "none"])
def test_time_slice_rejects_a_generator_or_none_as_a_stream_list(position, which, bad_kind):
    """Same rule inside a slice pair: the (hot, cold) pair is well formed but one of its two lists is a generator of valid
    streams or None. ValueError strictly (the expectation is the caller's; the docstring says 'malformed streams')."""
    bad = _one_shot_generator([H(100, 50, 200)] if which == "hot" else [C(40, 90, 200)]) if bad_kind == "generator" else None
    pair = (bad, [C(40, 90, 200)]) if which == "hot" else ([H(100, 50, 200)], bad)
    good = ([H(100, 50, 200)], [C(40, 90, 200)])
    slices = [pair, good] if position == "first" else [good, pair]
    with pytest.raises(ValueError):
        pinch.time_slice_pinch(slices, DT10)


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, -10.0, -0.001])
def test_time_slice_rejects_bad_dt_min(bad):
    """Docstring: ValueError for a bad dt_min_k (NaN, infinite, negative)."""
    with pytest.raises(ValueError):
        pinch.time_slice_pinch(_GOOD_SLICES, bad)


# ------------------------------------------------------------------ time-slice: properties
_slice = st.tuples(_hots, _colds)
_slices = st.lists(_slice, min_size=1, max_size=4)


def _slice_figures(slices, dt):
    """Per-slice problem-table figures (rec, released, needed) and the all-in-one-slice recovery."""
    rec, rel, need = [], [], []
    for h, c in slices:
        if not h and not c:
            rec.append(0.0), rel.append(0.0), need.append(0.0)
            continue
        r = pinch.problem_table(h, c, dt)
        rec.append(r.max_recovery_gj), rel.append(r.q_cold_min_gj), need.append(r.q_hot_min_gj)
    all_h = [s for h, _ in slices for s in h]
    all_c = [s for _, c in slices for s in c]
    return rec, rel, need, pinch.problem_table(all_h, all_c, dt).max_recovery_gj


@PROP
@given(_slices, _dt)
def test_property_tank_bounds(slices, dt):
    """D44: tank <= heat moved across slices <= cap; tank <= heat released by slices that have a later slice;
    tank <= demand left unmet by slices that have an earlier slice; recovery is the sum of in-slice recoveries;
    recovery + tank never exceeds the time-average recovery (the cap is average minus in-slice recovery)."""
    assume(any(h or c for h, c in slices))
    rec, rel, need, avg = _slice_figures(slices, dt)
    r = _time_slice(slices, dt)
    cross = avg - sum(rec)
    assert r.recovery_gj == pytest.approx(sum(rec), abs=TOL)
    assert r.required_tank_gj >= -TOL
    assert r.required_tank_gj <= cross + TOL
    assert r.required_tank_gj <= sum(rel[:-1]) + TOL           # the last slice's surplus has no later slice to use it
    assert r.required_tank_gj <= sum(need[1:]) + TOL           # the first slice's need has no earlier stock to draw
    assert r.recovery_gj + r.required_tank_gj <= avg + TOL
    if len(slices) >= 2:
        # Lower bound: slice 1 draws against the full cap and S0's stock alone (nothing else is drawn yet), and that draw
        # sits at boundary 1, so the tank is at least min(released_0, needed_1, cap). An always-0 tank fails this.
        assert r.required_tank_gj >= min(rel[0], need[1], max(0.0, cross)) - TOL


@PROP
@given(st.tuples(_hots, _colds), st.tuples(_hots, _colds), _dt)
def test_property_two_slices_tank_is_the_smallest_of_release_need_and_cap(first, second, dt):
    """D44 closed form for two slices: S0 can only release, S1 can only draw, so tank = min(Q_c,min of S0, Q_h,min of S1,
    cap) with cap = time-average recovery - sum of the two in-slice recoveries."""
    assume(any(h or c for h, c in (first, second)))
    rec, rel, need, avg = _slice_figures([first, second], dt)
    r = _time_slice([first, second], dt)
    assert r.required_tank_gj == pytest.approx(min(rel[0], need[1], max(0.0, avg - sum(rec))), abs=TOL)


def _reference_time_slice(slices, dt):
    """Independent plain-Python statement of the D44 rules. Per-slice and all-streams numbers come from problem_table only.
    Returns (recovery_gj, required_tank_gj)."""
    rec, rel, need, avg = _slice_figures(slices, dt)
    n = len(slices)
    budget = max(0.0, avg - sum(rec))
    parcels = []                      # FIFO queue of [origin_slice, remaining_gj], oldest first
    draws = []                        # (origin_slice, drawing_slice, gj)
    for j in range(n):
        want = min(need[j], sum(p[1] for p in parcels), budget)    # only stock from slices < j is in the queue
        budget -= want
        left = want
        for p in parcels:
            if left <= 0:
                break
            take = min(p[1], left)
            p[1] -= take
            left -= take
            draws.append((p[0], j, take))
        parcels = [p for p in parcels if p[1] > 1e-12]
        parcels.append([j, rel[j]])                                  # released only AFTER slice j has drawn
    tank = 0.0
    for b in range(1, n):             # boundary b sits between slice b-1 and slice b
        tank = max(tank, sum(g for origin, drawer, g in draws if origin < b <= drawer))
    return sum(rec), tank


_one_sided_slice = st.one_of(st.tuples(_hots, st.just([])), st.tuples(st.just([]), _colds), st.tuples(_hots, _colds))


@settings(deadline=10_000, max_examples=200)
@given(st.lists(_one_sided_slice, min_size=1, max_size=6), _dt)
def test_property_time_slice_equals_independent_reference(slices, dt):
    """Differential test: time_slice_pinch equals a plain-Python statement of the D44 rules (in-slice recovery summed;
    FIFO draws from earlier slices only; cumulative cap spent in time order; peak over boundaries of stock drawn later)."""
    assume(any(h or c for h, c in slices))
    want_recovery_gj, want_tank_gj = _reference_time_slice(slices, dt)
    r = _time_slice(slices, dt)
    assert r.recovery_gj == pytest.approx(want_recovery_gj, abs=TOL)
    assert r.required_tank_gj == pytest.approx(want_tank_gj, abs=TOL)


@pytest.mark.parametrize("slices, tank_gj", [
    pytest.param([([H(100, 50, 200)], []), ([], [C(40, 90, 100)]), ([], [C(130, 180, 100)])], 5, id="cap-cumulative"),
    pytest.param([([H(100, 50, 200)], []), ([], [C(40, 90, 100)]), ([H(100, 50, 200)], []), ([], [C(40, 90, 100)])], 10,
                 id="fifo"),
    pytest.param([([H(100, 50, 100)], []), ([], [C(40, 90, 100)]), ([H(100, 50, 100)], []), ([H(100, 50, 100)], []),
                  ([], [C(40, 90, 100)]), ([], [C(130, 180, 100)])], 5, id="trim-latest-first"),
])
def test_reference_implementation_reproduces_the_hand_cases(slices, tank_gj):
    """Guard on the reference itself: it must give the hand-derived tanks (so a differential test against it is not vacuous
    and an always-0 implementation cannot agree with it)."""
    assert _reference_time_slice(slices, DT10)[1] == pytest.approx(tank_gj, abs=1e-9)


@PROP
@given(_slice, _dt)
def test_property_single_slice_needs_no_tank(one, dt):
    """One slice holding everything gives tank 0 and the time-average recovery."""
    assume(one[0] or one[1])
    r = _time_slice([one], dt)
    assert r.required_tank_gj == pytest.approx(0, abs=TOL)
    assert r.recovery_gj == pytest.approx(pinch.problem_table(one[0], one[1], dt).max_recovery_gj, abs=TOL)


@PROP
@given(_slices, _dt, st.integers(0, 4))
def test_property_idle_slice_anywhere_changes_nothing(slices, dt, pos):
    """Metamorphic: an idle slice inserted at any position leaves recovery and tank unchanged."""
    assume(any(h or c for h, c in slices))
    pos = min(pos, len(slices))
    a = _time_slice(slices, dt)
    b = _time_slice(slices[:pos] + [IDLE] + slices[pos:], dt)
    assert b.recovery_gj == pytest.approx(a.recovery_gj, abs=TOL)
    assert b.required_tank_gj == pytest.approx(a.required_tank_gj, abs=TOL)


@PROP
@given(_slices, _dt, st.integers(1, 5))
def test_property_cp_scaling_scales_recovery_and_tank(slices, dt, k):
    """Metamorphic: every duty and the cap are linear in CP, so recovery and tank scale by k."""
    assume(any(h or c for h, c in slices))
    big = [([dataclasses.replace(s, cp_mj_per_k=k * s.cp_mj_per_k) for s in h],
            [dataclasses.replace(s, cp_mj_per_k=k * s.cp_mj_per_k) for s in c]) for h, c in slices]
    a, b = _time_slice(slices, dt), _time_slice(big, dt)
    assert b.recovery_gj == pytest.approx(k * a.recovery_gj, abs=TOL * k)
    assert b.required_tank_gj == pytest.approx(k * a.required_tank_gj, abs=TOL * k)


# ------------------------------------------------------------------ heat-pump placement (hand-built PinchResult)
# The 90 C sink limit of invariant 4 is NOT tested here: the caller (E1/E5) enforces it before asking for a placement,
# and heat_pump_placement only compares temperatures against the pinch (SPEC §6, D24).
_HAND_PINCH = PinchResult(q_hot_min_gj=0.0, q_cold_min_gj=0.0, pinch_shifted_c=50.0, pinch_shifted_top_c=70.0,
                          cold_duty_gj=0.0, max_recovery_gj=0.0)
_EFFLUENT_TARGET_C = 40.0


@pytest.mark.parametrize("source_c, sink_c, expect", [
    pytest.param(30.0, 80.0, (True, True), id="source-passes-sink-passes"),
    pytest.param(45.0, 80.0, (False, True), id="source-fails-sink-passes"),
    pytest.param(30.0, 60.0, (True, False), id="source-passes-sink-fails"),
    pytest.param(45.0, 60.0, (False, False), id="both-fail"),
])
def test_placement_the_two_checks_are_independent(source_c, sink_c, expect):
    """SPEC §6 / D24 on a hand-built PinchResult (pinch region 50-70 shifted, dT_min 10, effluent target 40 C).
    source test: inlet <= 40. sink test: sink + 5 >= 70, i.e. sink >= 65 C. 45 C fails the source test (45 > 40);
    60 C fails the sink test (65 < 70); 30 C and 80 C pass."""
    assert _placement(_HAND_PINCH, source_c, sink_c, _EFFLUENT_TARGET_C, 10.0) == expect


def test_placement_sink_uses_pinch_shifted_top_not_the_cold_end_of_the_region():
    """D24: the sink must clear the HOTTEST zero-flow temperature (70), not pinch_shifted_c (50). A 50 C sink shifts to 55:
    above 50 but below 70, so it fails. 65 C shifts to exactly 70 and passes (equality passes); 64.9 C fails."""
    assert _placement(_HAND_PINCH, 30, 50, _EFFLUENT_TARGET_C, 10.0)[1] is False
    assert _placement(_HAND_PINCH, 30, 65, _EFFLUENT_TARGET_C, 10.0)[1] is True
    assert _placement(_HAND_PINCH, 30, 64.9, _EFFLUENT_TARGET_C, 10.0)[1] is False


@pytest.mark.parametrize("dt, pass_c, fail_c", [(0.0, 70.0, 69.9), (10.0, 65.0, 64.9), (20.0, 60.0, 59.9)])
def test_placement_sink_shift_is_half_dt_min(dt, pass_c, fail_c):
    """The sink is a cold stream, shifted by +dt_min/2: threshold 70 - dt/2 (70, 65, 60 C for dt 0, 10, 20 K)."""
    assert _placement(_HAND_PINCH, 30, pass_c, _EFFLUENT_TARGET_C, dt)[1] is True
    assert _placement(_HAND_PINCH, 30, fail_c, _EFFLUENT_TARGET_C, dt)[1] is False


def test_placement_source_depends_on_effluent_target_only():
    """The source test ignores the pinch and the sink: inlet <= effluent target, equality passes."""
    for target in (35.0, 40.0, 60.0):
        assert _placement(_HAND_PINCH, target, 80, target, 10.0)[0] is True
        assert _placement(_HAND_PINCH, target + 0.1, 80, target, 10.0)[0] is False


def test_placement_returns_a_frozen_heat_pump_placement_of_plain_bools():
    r = pinch.heat_pump_placement(_HAND_PINCH, source_inlet_c=30, sink_temp_c=80, effluent_target_c=40, dt_min_k=10)
    assert isinstance(r, HeatPumpPlacement)
    assert type(r.source_outside_pinch_streams) is bool and type(r.sink_above_pinch) is bool
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.sink_above_pinch = False                                       # type: ignore[misc]


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("where", ["source_inlet_c", "sink_temp_c", "effluent_target_c"])
def test_placement_rejects_non_finite_temperatures(where, bad):
    """Docstring: ValueError for non-finite inputs."""
    kw = dict(source_inlet_c=30.0, sink_temp_c=80.0, effluent_target_c=40.0, dt_min_k=10.0)
    kw[where] = bad
    with pytest.raises(ValueError):
        pinch.heat_pump_placement(_HAND_PINCH, **kw)


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, -10.0, -0.001])
def test_placement_rejects_bad_dt_min(bad):
    """Docstring: ValueError for non-finite dt_min_k or dt_min_k < 0."""
    with pytest.raises(ValueError):
        pinch.heat_pump_placement(_HAND_PINCH, source_inlet_c=30, sink_temp_c=80, effluent_target_c=40, dt_min_k=bad)


# ------------------------------------------------------------------ units in names (new result types)
def test_new_result_types_carry_units_or_clear_names():
    """Invariant 6: TimeSlicePinchResult fields are energies in GJ (suffix _gj, thermal by context: stored heat in GJ_th);
    HeatPumpPlacement fields are booleans, so they carry no unit but must read as the question they answer, and the
    function parameters carry _c / _k."""
    assert [f.name for f in dataclasses.fields(TimeSlicePinchResult)] == ["recovery_gj", "required_tank_gj"]
    for f in dataclasses.fields(TimeSlicePinchResult):
        assert f.name.endswith("_gj"), f.name
    assert [f.name for f in dataclasses.fields(HeatPumpPlacement)] == ["source_outside_pinch_streams", "sink_above_pinch"]
    hints = typing.get_type_hints(HeatPumpPlacement)
    assert all(hints[f.name] is bool for f in dataclasses.fields(HeatPumpPlacement))
    assert "dt_min_k" in inspect.signature(pinch.time_slice_pinch).parameters
    params = inspect.signature(pinch.heat_pump_placement).parameters
    for name in ("source_inlet_c", "sink_temp_c", "effluent_target_c", "dt_min_k"):
        assert name in params and params[name].kind is inspect.Parameter.KEYWORD_ONLY, name
