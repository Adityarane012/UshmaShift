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
