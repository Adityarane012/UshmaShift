"""M&V tests: production-normalised baseline regression, savings verification, CV(RMSE) gate (SPEC §10; PLAN row 6f).

Written from SPEC §10, PLAN 6f, PROJECT §8, UI_SPEC (M&V chart), CLAUDE.md invariants 2, 5, 6 and `types.py` only. ushma.mv did
not exist when this file was written, so every test fails with "missing ..." until it does. The module body was never read.

SPEC §10 is three lines. It gives the model (fuel = a + b*kg + c*compiled_heat + e, >= 14 baseline days), savings_t = baseline_pred_t -
metered_t, a 90 % prediction interval on the sum, and "CV(RMSE) <= 20 % on held-out baseline days". It gives NO CV(RMSE) formula, no
interval formula, no held-out protocol, no bias formula, no electricity or rupee M&V. Where a test needs one of those it is a skip
marked "SPEC GAP" (bottom of the file) or it is written so that every reasonable reading gives the same verdict.
"""
import importlib
import math
import random
from dataclasses import fields as dc_fields, is_dataclass
from functools import lru_cache
from typing import Any, NamedTuple

import pytest
from hypothesis import HealthCheck, assume, given, settings, strategies as st

from ushma.types import PROVENANCES, Valued

# =====================================================================================================================
# ADAPTER BLOCK. Everything this file assumes about ushma.mv lives here and nowhere else.
# SPEC §10 gives the rule, not function names, argument names, result types or status words: ALL OF THIS IS AN ASSUMPTION of
# the test author, to be reconciled by the main session (edit this block, or the module). types.py has no M&V types; the
# module's result types belong in types.py (engine/CLAUDE.md: no dataclass outside types.py).
#
#   mv.fit_baseline(kg_fabric, compiled_heat_gj, fuel_gj_per_day, *,
#                   heldout_kg_fabric, heldout_compiled_heat_gj, heldout_fuel_gj_per_day, input_provenances) -> BaselineFit
#       Three equal-length sequences of baseline days (floats) fit the model; the held-out days are passed SEPARATELY and the
#       CV(RMSE) is computed on them (SPEC §10 "on held-out baseline days"; how a caller picks them is a SPEC GAP).
#       input_provenances: the tags of the input series; the output tag comes from types.derive_provenance.
#       ValueError, or a result whose .status != "ok", for any input the SPEC cannot give a number for. Never NaN/inf.
#   mv.predict_baseline_gj_per_day(fit, kg_fabric, compiled_heat_gj) -> sequence of floats   (a + b*kg + c*heat, per day)
#   mv.verify_savings(fit, kg_fabric, compiled_heat_gj, metered_fuel_gj_per_day, *, input_provenances) -> SavingsReport
#   mv.cv_rmse_pct(actual, predicted) -> float                       (percent; held-out days)
#   mv.baseline_quality_ok(cv_rmse_pct) -> bool                      (SPEC §10: True when cv <= 20.0)
#
#   BaselineFit fields (names in FIT below): status ("ok" | anything else = refused), reason (text, or None when ok),
#       n_baseline_days (int), intercept_gj_per_day, kg_coef_gj_per_kg, heat_coef_gj_per_gj, regressors (tuple of names),
#       cv_rmse_pct, note (text or None), provenance (a Provenance string).
#   SavingsReport fields (names in REPORT below): status, reason, fuel_saved_gj (the sum), fuel_saved_gj_per_day (tuple),
#       fuel_saved_low_gj / fuel_saved_high_gj (the 90 % interval of the sum), baseline_gj, provenance. When the baseline is
#       refused or too noisy, fuel_saved_gj is None (no savings figure) and status != "ok".
#   Any numeric field may be a types.Valued instead of a float: the accessors unwrap .value.
# =====================================================================================================================
try:
    _mv = importlib.import_module("ushma.mv")
except ModuleNotFoundError as _exc:   # until mv.py exists
    if _exc.name != "ushma.mv":
        raise
    _mv = None

STATUS_OK = "ok"
FIT = dict(status="status", reason="reason", n_days="n_baseline_days", intercept="intercept_gj_per_day",
           kg_coef="kg_coef_gj_per_kg", heat_coef="heat_coef_gj_per_gj", regressors="regressors", cv="cv_rmse_pct",
           note="note", provenance="provenance")
REPORT = dict(status="status", reason="reason", total="fuel_saved_gj", per_day="fuel_saved_gj_per_day",
              low="fuel_saved_low_gj", high="fuel_saved_high_gj", baseline_total="baseline_gj", provenance="provenance")
SIM = ("simulated",)


def _fn(name):
    if _mv is None:
        pytest.fail("missing: module ushma.mv (not implemented yet)")
    fn = getattr(_mv, name, None)
    if fn is None:
        pytest.fail(f"missing: ushma.mv.{name} (not implemented yet)")
    return fn


def fit_baseline(kg, heat, fuel, held=None, prov=SIM):
    hk, hh, hf = held if held is not None else held_out(0.0)
    return _fn("fit_baseline")(tuple(kg), tuple(heat), tuple(fuel), heldout_kg_fabric=tuple(hk),
                               heldout_compiled_heat_gj=tuple(hh), heldout_fuel_gj_per_day=tuple(hf),
                               input_provenances=tuple(prov))


def predict(fit, kg, heat):
    return tuple(_fn("predict_baseline_gj_per_day")(fit, tuple(kg), tuple(heat)))


def verify(fit, kg, heat, metered, prov=SIM):
    return _fn("verify_savings")(fit, tuple(kg), tuple(heat), tuple(metered), input_provenances=tuple(prov))


def cv_rmse_pct(actual, predicted):
    return num(_fn("cv_rmse_pct")(tuple(actual), tuple(predicted)))


def quality_ok(cv_pct):
    return bool(_fn("baseline_quality_ok")(cv_pct))


def num(x):
    """A number whether the module returns a float or a types.Valued (UI_SPEC: CV(RMSE) is a Valued)."""
    return x.value if isinstance(x, Valued) else x


def field(obj, table, key):
    name = table[key]
    if not hasattr(obj, name):
        pytest.fail(f"CONTRACT GAP: {type(obj).__name__} has no .{name} (adapter assumes it; see ADAPTER BLOCK)")
    return getattr(obj, name)


def status_of(obj):
    return getattr(obj, "status", None)


class Attempt(NamedTuple):
    value: Any
    rejected: bool       # raised ValueError, or came back with status != ok (or no savings figure for a report)
    text: str            # the ValueError message or the .reason


def attempt(call, *, report=False) -> Attempt:
    """Run `call`. The SPEC does not say whether bad input raises or comes back as a refusal; both count as rejected."""
    try:
        result = call()
    except ValueError as exc:
        return Attempt(None, True, str(exc))
    status = status_of(result)
    if status is not None and status != STATUS_OK:
        return Attempt(result, True, str(getattr(result, "reason", "") or ""))
    if report and num(field(result, REPORT, "total")) is None:
        return Attempt(result, True, str(getattr(result, "reason", "") or ""))
    return Attempt(result, False, "")


def attempt_fit(*args, **kw):
    return attempt(lambda: fit_baseline(*args, **kw))


@pytest.fixture(scope="session")
def mv_present():
    """Fails once, before hypothesis starts shrinking, when the module or a function is missing."""
    f = fit_baseline(*clean_days(16))
    verify(f, [1000.0], [10.0], [20.0])
    cv_rmse_pct([1.0], [1.0])
    quality_ok(0.0)
    predict(f, [1000.0], [10.0])


# ---------------------------------------------------------------------------------------------------- test data
# The SPEC §10 model with round synthetic coefficients (test inputs, not plant data): fuel = a + b*kg + c*heat.
A_GJ_PER_DAY = 5.0
B_GJ_PER_KG = 0.01          # 10 GJ per tonne of fabric
C_GJ_PER_GJ = 0.5
MIN_BASELINE_DAYS = 14      # SPEC §10 "(>= 14 baseline days)"
CV_LIMIT_PCT = 20.0         # SPEC §10 "CV(RMSE) <= 20 %" (ASHRAE G14 daily guidance; SPEC says "verify threshold")
TOL = dict(abs=1e-6)


def model(kg, heat, a=A_GJ_PER_DAY, b=B_GJ_PER_KG, c=C_GJ_PER_GJ):
    """The SPEC §10 model, used ONLY to synthesise data. Hand check: kg=1000, heat=10 -> 5 + 10 + 5 = 20.0 GJ."""
    return a + b * kg + c * heat


def clean_days(n=16, a=A_GJ_PER_DAY):
    """n noise-free baseline days. kg cycles with period 4 and heat with period 3, so they are not collinear.
    Returns (kg, heat, fuel); fuel is exactly a + 0.01 kg + 0.5 heat."""
    kg = [(1000.0, 1100.0, 1200.0, 1300.0)[i % 4] for i in range(n)]
    heat = [(10.0, 12.0, 14.0)[i % 3] for i in range(n)]
    return kg, heat, [model(k, h, a=a) for k, h in zip(kg, heat)]


def noisy_days(delta, n=16, a=A_GJ_PER_DAY):
    """n baseline days on a 2x2 factorial (kg in {1000,1200}, heat in {10,14}); day i gets +/-delta, the sign alternating by
    block of 4, so inside every cell the errors sum to zero. The error is then orthogonal to [1, kg, heat]: OLS returns
    (a, 0.01, 0.5) EXACTLY and every in-sample residual is +/-delta. (n must be a multiple of 8.)"""
    cells = [(1000.0, 10.0), (1000.0, 14.0), (1200.0, 10.0), (1200.0, 14.0)]
    kg = [cells[i % 4][0] for i in range(n)]
    heat = [cells[i % 4][1] for i in range(n)]
    sign = [1.0 if (i // 4) % 2 == 0 else -1.0 for i in range(n)]
    return kg, heat, [model(k, h, a=a) + s * delta for k, h, s in zip(kg, heat, sign)]


HELD_KG = (1000.0, 1000.0, 1200.0, 1200.0)
HELD_HEAT = (10.0, 14.0, 10.0, 14.0)
HELD_TRUE_GJ = (20.0, 22.0, 22.0, 24.0)       # hand: 5+10+5, 5+10+7, 5+12+5, 5+12+7


def held_out(e_gj, a=A_GJ_PER_DAY):
    """Four held-out days whose fuel is the model plus an error of +e, -e, +e, -e GJ. Metered mean = 22.0 GJ/day.
    The error is known exactly, so the held-out RMSE is exactly |e| (divisor n) and CV is |e| / 22."""
    sign = (1.0, -1.0, 1.0, -1.0)
    fuel = tuple(model(k, h, a=a) + s * e_gj for k, h, s in zip(HELD_KG, HELD_HEAT, sign))
    return HELD_KG, HELD_HEAT, fuel


def reporting_days(n=30):
    kg = [(1000.0, 1050.0, 1100.0, 1150.0, 1200.0)[d % 5] for d in range(n)]
    heat = [(10.0, 11.0, 12.0, 13.0, 14.0, 15.0)[d % 6] for d in range(n)]
    return kg, heat


def metered_from_model(kg, heat, saving_gj_per_day, a=A_GJ_PER_DAY):
    return [model(k, h, a=a) - saving_gj_per_day for k, h in zip(kg, heat)]


@lru_cache(maxsize=None)
def clean_fit_cached():
    return fit_baseline(*clean_days(16))


def scaled(series, lam, shift=0.0):
    return [lam * v + shift for v in series]


# =====================================================================================================================
# 1. BASELINE REGRESSION: SPEC §10 line 1  "fuel_gj_per_day = a + b x kg_fabric + c x compiled_heat_gj + e"
# =====================================================================================================================
def test_baseline_recovers_exact_coefficients_noise_free(mv_present):
    # SPEC §10 baseline line: noise-free data y = 5 + 0.01 kg + 0.5 heat -> a, b, c recovered exactly.
    fit = fit_baseline(*clean_days(16))
    assert field(fit, FIT, "status") == STATUS_OK
    assert num(field(fit, FIT, "intercept")) == pytest.approx(5.0, **TOL)
    assert num(field(fit, FIT, "kg_coef")) == pytest.approx(0.01, **TOL)
    assert num(field(fit, FIT, "heat_coef")) == pytest.approx(0.5, **TOL)
    assert len(field(fit, FIT, "regressors")) == 2        # kg and compiled heat both kept when not collinear


def test_baseline_cv_rmse_is_zero_on_noise_free_data(mv_present):
    # SPEC §10 quality line: a perfect fit on perfect held-out days gives CV(RMSE) = 0 (any formula gives 0).
    fit = fit_baseline(*clean_days(16), held=held_out(0.0))
    assert num(field(fit, FIT, "cv")) == pytest.approx(0.0, **TOL)


def test_baseline_prediction_hand_computed(mv_present):
    # SPEC §10 baseline line: kg=1500, heat=16 -> 5 + 15 + 8 = 28.0; kg=0, heat=0 -> the intercept 5.0 (idle-plant day).
    fit = clean_fit_cached()
    assert predict(fit, [1500.0, 0.0, 1000.0], [16.0, 0.0, 10.0]) == pytest.approx((28.0, 5.0, 20.0), **TOL)


def test_baseline_noisy_fit_days_still_recover_coefficients(mv_present):
    # SPEC §10 baseline line (OLS): errors orthogonal to [1, kg, heat] leave the coefficients at exactly (5, 0.01, 0.5).
    fit = fit_baseline(*noisy_days(0.1), held=held_out(0.5))
    assert field(fit, FIT, "status") == STATUS_OK
    assert num(field(fit, FIT, "intercept")) == pytest.approx(5.0, **TOL)
    assert num(field(fit, FIT, "kg_coef")) == pytest.approx(0.01, **TOL)
    assert num(field(fit, FIT, "heat_coef")) == pytest.approx(0.5, **TOL)


def test_baseline_cv_small_noise_is_positive_and_passes(mv_present):
    # SPEC §10 quality line: held-out errors of +/-1 GJ on ~22 GJ/day days. CV is 4.5 % (divisor n) or 9.1 % (divisor n-p):
    # both are > 0 and well under 20 %, so the verdict is the same on either reading of the formula.
    fit = fit_baseline(*noisy_days(0.1), held=held_out(1.0))
    cv = num(field(fit, FIT, "cv"))
    assert 0.0 < cv < CV_LIMIT_PCT
    assert field(fit, FIT, "status") == STATUS_OK


@pytest.mark.skip(reason=(
    "SPEC GAP: SPEC §10 names CV(RMSE) but gives no formula. Held-out errors +1,-1,+1,-1 on metered mean 22.0 GJ/day: with divisor n "
    "(n=4) CV = 1/22 = 4.5455 %; with the ASHRAE G14 divisor n-p (p=3) CV = 2/22 = 9.0909 %. A human decides which, then edit "
    "EXPECTED_CV_PCT and remove this skip."))
def test_cv_rmse_noisy_dataset_hand_computed(mv_present):
    # SPEC §10 quality line, exact value. Fit days are exact, so the held-out residuals are exactly the planted errors.
    EXPECTED_CV_PCT = 100.0 / 22.0     # divisor n; the n-p reading would be 200 / 22
    fit = fit_baseline(*clean_days(16), held=held_out(1.0))
    assert num(field(fit, FIT, "cv")) == pytest.approx(EXPECTED_CV_PCT, abs=1e-6)
    assert cv_rmse_pct(held_out(1.0)[2], HELD_TRUE_GJ) == pytest.approx(EXPECTED_CV_PCT, abs=1e-6)


# =====================================================================================================================
# 2. SAVINGS = BASELINE - METERED: SPEC §10 line 2  "savings_t = baseline_pred_t - metered_t ; report sum savings with 90 % PI"
# =====================================================================================================================
def test_savings_30_day_reporting_period_hand_computed(mv_present):
    # SPEC §10 savings line: metered = baseline_pred - 3.0 GJ every day for 30 days -> 3.0 GJ/day, sum 90.0 GJ.
    fit = clean_fit_cached()
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0))
    assert field(report, REPORT, "status") == STATUS_OK
    per_day = list(field(report, REPORT, "per_day"))
    assert len(per_day) == 30
    assert per_day == pytest.approx([3.0] * 30, **TOL)
    assert num(field(report, REPORT, "total")) == pytest.approx(90.0, **TOL)


def test_savings_total_is_sum_of_daily_savings(mv_present):
    # SPEC §10 savings line: the reported sum is the sum of the daily baseline_pred_t - metered_t.
    fit = clean_fit_cached()
    kg, heat = reporting_days(30)
    deltas = [(-1.0) ** d * (0.5 + 0.1 * d) for d in range(30)]
    metered = [model(k, h) - dl for k, h, dl in zip(kg, heat, deltas)]
    report = verify(fit, kg, heat, metered)
    assert list(field(report, REPORT, "per_day")) == pytest.approx(deltas, **TOL)
    assert num(field(report, REPORT, "total")) == pytest.approx(sum(deltas), **TOL)


def test_negative_savings_are_reported_negative_not_clamped(mv_present):
    # PLAN 6f: negative savings reported as negative. Metered 2 GJ/day above baseline for 30 days -> -2.0/day, sum -60.0.
    fit = clean_fit_cached()
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, -2.0))
    assert field(report, REPORT, "status") == STATUS_OK
    assert list(field(report, REPORT, "per_day")) == pytest.approx([-2.0] * 30, **TOL)
    assert num(field(report, REPORT, "total")) == pytest.approx(-60.0, **TOL)
    assert num(field(report, REPORT, "low")) <= num(field(report, REPORT, "total")) <= num(field(report, REPORT, "high"))


def test_zero_savings_when_metered_equals_baseline(mv_present):
    # SPEC §10 savings line: metered == baseline_pred -> savings exactly 0.
    fit = clean_fit_cached()
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 0.0))
    assert num(field(report, REPORT, "total")) == pytest.approx(0.0, **TOL)


def test_idle_day_zero_production_uses_the_intercept(mv_present):
    # SPEC §10 baseline line: a day with kg=0, heat=0 has baseline = a = 5.0, so metered 5.0 saves 0 and metered 4.0 saves 1.0.
    report = verify(clean_fit_cached(), [0.0, 0.0], [0.0, 0.0], [5.0, 4.0])
    assert list(field(report, REPORT, "per_day")) == pytest.approx([0.0, 1.0], **TOL)
    assert num(field(report, REPORT, "total")) == pytest.approx(1.0, **TOL)


# ---- the 90 % prediction interval: SPEC §10 "report sum savings with 90% prediction interval" (formula is a SPEC GAP)
def test_interval_accompanies_point_value_and_brackets_it(mv_present):
    # SPEC §10 + PLAN 6f "interval always shown with the point value": low <= point <= high, all finite.
    fit = fit_baseline(*noisy_days(0.5), held=held_out(1.0))
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0))
    total, low, high = (num(field(report, REPORT, k)) for k in ("total", "low", "high"))
    assert all(math.isfinite(v) for v in (total, low, high))
    assert low <= total <= high


def test_interval_has_zero_width_on_a_perfect_fit(mv_present):
    # SPEC §10 interval: with zero residual variance (noise-free fit and held-out days) a prediction interval collapses to the
    # point. Assumes the interval is built from the residual variance, as any prediction interval is.
    fit = fit_baseline(*clean_days(16), held=held_out(0.0))
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0))
    assert num(field(report, REPORT, "low")) == pytest.approx(90.0, abs=1e-5)
    assert num(field(report, REPORT, "high")) == pytest.approx(90.0, abs=1e-5)


def test_interval_has_positive_width_on_a_noisy_fit(mv_present):
    # SPEC §10 interval: noisy baseline -> a prediction interval with real width.
    fit = fit_baseline(*noisy_days(0.5), held=held_out(1.0))
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0))
    assert num(field(report, REPORT, "high")) - num(field(report, REPORT, "low")) > 0.0


def test_interval_widens_when_the_baseline_gets_noisier(mv_present):
    # SPEC §10 interval (metamorphic): double the error on fit days and held-out days -> a strictly wider interval, same point.
    kg, heat = reporting_days(30)
    metered = metered_from_model(kg, heat, 3.0)
    narrow = verify(fit_baseline(*noisy_days(0.2), held=held_out(0.4)), kg, heat, metered)
    wide = verify(fit_baseline(*noisy_days(0.4), held=held_out(0.8)), kg, heat, metered)
    width = lambda r: num(field(r, REPORT, "high")) - num(field(r, REPORT, "low"))
    assert width(wide) > width(narrow) > 0.0
    assert num(field(wide, REPORT, "total")) == pytest.approx(num(field(narrow, REPORT, "total")), **TOL)


def test_interval_covers_the_true_saving_about_ninety_percent_of_the_time(mv_present):
    # SPEC §10 "90% prediction interval": statistical oracle. 300 seeded trials, Gaussian noise sigma = 1 GJ/day, true saving 3.0
    # GJ/day for 30 days = 90.0 GJ. A correct 90 % interval covers 90.0 in about 270 trials; accept 82 %..98.5 %.
    # A failure below the band usually means the interval ignores that the parameter error is shared by all 30 days.
    rng = random.Random(20261124)
    covered, trials = 0, 300
    for _ in range(trials):
        def day():
            return rng.uniform(900.0, 1300.0), rng.uniform(8.0, 14.0)
        fit_pts = [day() for _ in range(28)]
        held_pts = [day() for _ in range(6)]
        rep_pts = [day() for _ in range(30)]
        y = lambda pts: [model(k, h) + rng.gauss(0.0, 1.0) for k, h in pts]
        cols = lambda pts: ([p[0] for p in pts], [p[1] for p in pts])
        fit = fit_baseline(*cols(fit_pts), y(fit_pts), held=(*cols(held_pts), y(held_pts)))
        rep_kg, rep_heat = cols(rep_pts)
        metered = [model(k, h) - 3.0 + rng.gauss(0.0, 1.0) for k, h in rep_pts]
        report = verify(fit, rep_kg, rep_heat, metered)
        covered += num(field(report, REPORT, "low")) <= 90.0 <= num(field(report, REPORT, "high"))
    assert 0.82 <= covered / trials <= 0.985, f"interval covered the true 90.0 GJ in {covered}/{trials} trials"


# =====================================================================================================================
# 3. PRODUCTION NORMALISATION (the "production-normalised baseline" of SPEC §10 / IPMVP Option B)
# =====================================================================================================================
@pytest.mark.parametrize("production_factor", [0.5, 1.3, 2.0])
def test_no_saving_is_claimed_when_only_production_changed(mv_present, production_factor):
    # SPEC §10 baseline line: reporting days at any production level whose metered fuel equals the model have savings 0.
    # (A raw comparison against baseline-period fuel would show a fake loss or gain.)
    fit = clean_fit_cached()
    kg, heat = reporting_days(30)
    kg2, heat2 = scaled(kg, production_factor), scaled(heat, production_factor)
    report = verify(fit, kg2, heat2, metered_from_model(kg2, heat2, 0.0))
    assert num(field(report, REPORT, "total")) == pytest.approx(0.0, **TOL)


def test_daily_saving_unchanged_when_production_doubles(mv_present):
    # SPEC §10 savings line: a 3.0 GJ/day saving stays 3.0 GJ/day when kg and compiled heat both double.
    fit = clean_fit_cached()
    kg, heat = reporting_days(30)
    kg2, heat2 = scaled(kg, 2.0), scaled(heat, 2.0)
    report = verify(fit, kg2, heat2, metered_from_model(kg2, heat2, 3.0))
    assert list(field(report, REPORT, "per_day")) == pytest.approx([3.0] * 30, **TOL)
    assert num(field(report, REPORT, "total")) == pytest.approx(90.0, **TOL)


def test_proportional_load_saving_per_kg_unchanged_when_production_doubles(mv_present):
    # SPEC §10 baseline line with a = 0 (fully proportional load): metered = 0.8 x baseline -> 20 % saving. Doubling production
    # doubles the saving in GJ and leaves GJ per kg of fabric unchanged.
    fit = fit_baseline(*clean_days(16, a=0.0), held=held_out(0.0, a=0.0))
    kg, heat = reporting_days(30)
    kg2, heat2 = scaled(kg, 2.0), scaled(heat, 2.0)
    r1 = verify(fit, kg, heat, [0.8 * model(k, h, a=0.0) for k, h in zip(kg, heat)])
    r2 = verify(fit, kg2, heat2, [0.8 * model(k, h, a=0.0) for k, h in zip(kg2, heat2)])
    s1, s2 = num(field(r1, REPORT, "total")), num(field(r2, REPORT, "total"))
    assert s2 == pytest.approx(2.0 * s1, rel=1e-9)
    assert s1 / sum(kg) == pytest.approx(s2 / sum(kg2), rel=1e-9)
    # hand check: baseline of the 30 days / 5-day kg block: sum is 0.2 x baseline total
    assert s1 == pytest.approx(0.2 * sum(model(k, h, a=0.0) for k, h in zip(kg, heat)), rel=1e-9)


def test_collinear_kg_and_heat_fall_back_to_one_regressor_with_a_note(mv_present):
    # PLAN 6f: kg and compiled heat collinear -> one regressor and a note. heat = 0.01 kg exactly, so y = 5 + 0.015 kg.
    kg = [(1000.0, 1100.0, 1200.0, 1300.0)[i % 4] for i in range(16)]
    heat = [0.01 * k for k in kg]
    fuel = [model(k, h) for k, h in zip(kg, heat)]
    held_kg = (1000.0, 1100.0, 1200.0, 1300.0)
    fit = fit_baseline(kg, heat, fuel, held=(held_kg, tuple(0.01 * k for k in held_kg),
                                              tuple(model(k, 0.01 * k) for k in held_kg)))
    assert field(fit, FIT, "status") == STATUS_OK
    assert len(field(fit, FIT, "regressors")) == 1
    note = field(fit, FIT, "note")
    assert note and "collinear" in note.lower()
    # whichever regressor was kept, days on the same line are predicted exactly: kg 1500 -> 5 + 0.015 x 1500 = 27.5
    assert predict(fit, [1500.0, 1000.0], [15.0, 10.0]) == pytest.approx((27.5, 20.0), **TOL)


def test_independent_regressors_carry_no_collinearity_note(mv_present):
    # PLAN 6f (converse): independent kg and heat -> both kept, no fall-back note.
    fit = clean_fit_cached()
    assert len(field(fit, FIT, "regressors")) == 2
    assert not field(fit, FIT, "note")


# =====================================================================================================================
# 4. QUALITY GATE: SPEC §10 line 3  "CV(RMSE) <= 20 % on held-out baseline days before claiming savings"
# =====================================================================================================================
def test_acceptance_at_the_boundary_passes(mv_present):
    # SPEC §10 quality line: "<= 20 %", so exactly 20.0 is accepted.
    assert quality_ok(20.0) is True


def test_acceptance_just_below_the_boundary_passes(mv_present):
    # SPEC §10 quality line: 19.999 % is accepted.
    assert quality_ok(19.999) is True
    assert quality_ok(0.0) is True


def test_acceptance_just_above_the_boundary_fails(mv_present):
    # SPEC §10 quality line + PLAN 6f "CV(RMSE) > 20 %": 20.001 % is rejected.
    assert quality_ok(20.001) is False
    assert quality_ok(250.0) is False


def test_cv_rmse_primitive_hand_computed_at_the_limit(mv_present):
    # SPEC §10 quality line: held-out metered 50 GJ/day every day, predicted 40 -> RMSE 10, mean 50 -> CV 20 %. A constant
    # error makes the value independent of the divisor, so this is the boundary under every reading of the formula.
    assert cv_rmse_pct([50.0] * 4, [40.0] * 4) == pytest.approx(20.0, abs=1e-9)
    assert quality_ok(cv_rmse_pct([50.0] * 4, [40.0] * 4)) is True
    assert quality_ok(cv_rmse_pct([50.0] * 4, [39.9] * 4)) is False


def test_too_noisy_baseline_is_refused_with_the_plan_wording_and_no_savings(mv_present):
    # PLAN 6f: CV(RMSE) > 20 % -> "baseline too noisy to claim savings", and no savings figure (session-b prompt).
    # Held-out errors of +/-10 GJ on ~22 GJ/day days: CV about 45 % (or 91 % with divisor n-p): above 20 % on either reading.
    fit = fit_baseline(*clean_days(16), held=held_out(10.0))
    assert field(fit, FIT, "status") != STATUS_OK
    assert "too noisy" in str(field(fit, FIT, "reason")).lower()
    assert num(field(fit, FIT, "cv")) > CV_LIMIT_PCT         # the number is still shown (UI_SPEC pass/fail line)
    kg, heat = reporting_days(30)
    out = attempt(lambda: verify(fit, kg, heat, metered_from_model(kg, heat, 3.0)), report=True)
    assert out.rejected, "savings were claimed on a baseline that fails the CV(RMSE) gate"


def test_a_good_baseline_does_allow_a_savings_claim(mv_present):
    # SPEC §10 quality line (converse): CV(RMSE) well under 20 % -> savings are reported.
    fit = fit_baseline(*clean_days(16), held=held_out(1.0))
    kg, heat = reporting_days(30)
    out = attempt(lambda: verify(fit, kg, heat, metered_from_model(kg, heat, 3.0)), report=True)
    assert not out.rejected
    assert num(field(out.value, REPORT, "total")) == pytest.approx(90.0, **TOL)


# =====================================================================================================================
# 5. MINIMUM DATA: SPEC §10 "(>= 14 baseline days)"; PLAN 6f "< 14 baseline days -> refuses"
# =====================================================================================================================
def test_exactly_14_baseline_days_are_enough(mv_present):
    # SPEC §10: >= 14 baseline days. 14 fit days (+ 4 held-out) is accepted on either reading of what the 14 count.
    out = attempt_fit(*clean_days(14))
    assert not out.rejected
    assert num(field(out.value, FIT, "intercept")) == pytest.approx(5.0, **TOL)


def test_thirteen_baseline_days_are_refused_with_a_reason(mv_present):
    # PLAN 6f: < 14 baseline days -> refuses with a reason. 9 fit + 4 held-out = 13 days: refused on either reading.
    out = attempt_fit(*clean_days(9))
    assert out.rejected
    assert "14" in out.text, "the refusal must say how many days are needed"


@pytest.mark.parametrize("n", [0, 1, 3, 4, 7])
def test_very_few_baseline_days_are_refused(mv_present, n):
    # PLAN 6f: far under the minimum (including fewer days than the 3 coefficients) -> refused, no fit, no exception type but ValueError.
    kg, heat, fuel = clean_days(n)
    out = attempt_fit(kg, heat, fuel, held=held_out(0.0))
    assert out.rejected


@pytest.mark.skip(reason=("SPEC GAP: does '>= 14 baseline days' count the held-out days too? 10 fit + 4 held-out = 14 total is "
                          "accepted on one reading and refused on the other. A human decides; then replace this skip with a test."))
def test_fourteen_total_days_including_held_out(mv_present):
    assert not attempt_fit(*clean_days(10)).rejected


# =====================================================================================================================
# 6. INVALID AND DEGENERATE INPUT (the SPEC is silent: the minimum asserted is "rejected, never a returned NaN or inf")
# =====================================================================================================================
def _finite_fit(fit):
    return all(math.isfinite(num(field(fit, FIT, k))) for k in ("intercept", "kg_coef", "heat_coef", "cv"))


def test_mismatched_baseline_lengths_are_rejected(mv_present):
    # SPEC §10 baseline line: kg, heat and fuel are paired per day; 16 kg with 15 heat values cannot be fitted.
    kg, heat, fuel = clean_days(16)
    assert attempt_fit(kg, heat[:-1], fuel).rejected
    assert attempt_fit(kg, heat, fuel[:-1]).rejected
    assert attempt_fit(kg[:-1], heat, fuel).rejected


def test_mismatched_held_out_lengths_are_rejected(mv_present):
    # SPEC §10 quality line: the held-out days are paired too.
    hk, hh, hf = held_out(0.0)
    assert attempt_fit(*clean_days(16), held=(hk, hh[:-1], hf)).rejected


def test_mismatched_reporting_lengths_are_rejected(mv_present):
    # SPEC §10 savings line: baseline_pred_t - metered_t needs one metered value per reporting day.
    fit = clean_fit_cached()
    kg, heat = reporting_days(30)
    metered = metered_from_model(kg, heat, 3.0)
    assert attempt(lambda: verify(fit, kg, heat, metered[:-1]), report=True).rejected
    assert attempt(lambda: verify(fit, kg[:-1], heat, metered), report=True).rejected


def test_empty_reporting_period_is_rejected(mv_present):
    # SPEC §10 savings line: no reporting days, no sum to report.
    assert attempt(lambda: verify(clean_fit_cached(), [], [], []), report=True).rejected


@pytest.mark.parametrize("which", ["kg", "heat", "fuel"])
def test_negative_baseline_values_are_rejected(mv_present, which):
    # SPEC §10: kg of fabric, compiled heat and fuel are physical quantities >= 0 (units live in names, GJ and kg).
    kg, heat, fuel = clean_days(16)
    {"kg": kg, "heat": heat, "fuel": fuel}[which][5] = -1.0
    assert attempt_fit(kg, heat, fuel).rejected


def test_negative_metered_fuel_is_rejected(mv_present):
    # SPEC §10 savings line: a negative metered fuel is a bad reading, not a saving.
    kg, heat = reporting_days(30)
    metered = metered_from_model(kg, heat, 3.0)
    metered[7] = -4.0
    assert attempt(lambda: verify(clean_fit_cached(), kg, heat, metered), report=True).rejected


def test_infinite_values_are_rejected(mv_present):
    # SPEC §10: an infinite reading cannot enter a regression.
    kg, heat, fuel = clean_days(16)
    fuel[3] = math.inf
    assert attempt_fit(kg, heat, fuel).rejected


def test_nan_baseline_days_are_dropped_or_the_fit_refused_never_used(mv_present):
    # SPEC §10 baseline line: NaN gaps are not data. Two NaN days among 16 clean ones: either refuse, or fit on the clean 16 only.
    kg, heat, fuel = clean_days(16)
    kg2, heat2, fuel2 = kg + [1100.0, 1200.0], heat + [12.0, 14.0], fuel + [math.nan, math.nan]
    out = attempt_fit(kg2, heat2, fuel2)
    if not out.rejected:
        assert _finite_fit(out.value)
        assert num(field(out.value, FIT, "intercept")) == pytest.approx(5.0, **TOL)
        assert num(field(out.value, FIT, "kg_coef")) == pytest.approx(0.01, **TOL)
        assert num(field(out.value, FIT, "heat_coef")) == pytest.approx(0.5, **TOL)


def test_nan_days_do_not_count_toward_the_14_day_minimum(mv_present):
    # SPEC §10 (>= 14 baseline days) + PLAN 6f: 11 clean days and 4 NaN days = 15 rows but only 11 usable -> refused.
    kg, heat, fuel = clean_days(11)
    kg, heat, fuel = kg + [1000.0] * 4, heat + [10.0] * 4, fuel + [math.nan] * 4
    assert attempt_fit(kg, heat, fuel, held=held_out(0.0)).rejected


def test_nan_in_the_reporting_period_never_reaches_the_total(mv_present):
    # SPEC §10 savings line: one NaN metered day among 30. Either refuse, or total over the 29 valid days = 29 x 3.0 = 87.0.
    fit = clean_fit_cached()
    kg, heat = reporting_days(30)
    metered = metered_from_model(kg, heat, 3.0)
    metered[11] = math.nan
    out = attempt(lambda: verify(fit, kg, heat, metered), report=True)
    if not out.rejected:
        total = num(field(out.value, REPORT, "total"))
        assert math.isfinite(total)
        assert total == pytest.approx(87.0, **TOL)


def test_constant_fuel_gives_exact_mean_model_and_zero_cv(mv_present):
    # SPEC §10 baseline line: zero-variance fuel (20.0 GJ every day) with varying kg and heat -> a = 20, b = c = 0, CV = 0.
    kg, heat, _ = clean_days(16)
    held = (HELD_KG, HELD_HEAT, (20.0,) * 4)
    out = attempt_fit(kg, heat, [20.0] * 16, held=held)
    assert not out.rejected
    assert num(field(out.value, FIT, "intercept")) == pytest.approx(20.0, **TOL)
    assert num(field(out.value, FIT, "kg_coef")) == pytest.approx(0.0, abs=1e-8)
    assert num(field(out.value, FIT, "heat_coef")) == pytest.approx(0.0, abs=1e-8)
    assert num(field(out.value, FIT, "cv")) == pytest.approx(0.0, **TOL)


def test_constant_regressors_predict_the_mean_or_are_refused(mv_present):
    # SPEC §10 baseline line: kg and heat identical every day carry no information (collinear with the intercept). Either
    # refuse, or predict that same day as the mean fuel, 22.0, and stay finite.
    out = attempt_fit([1000.0] * 16, [10.0] * 16, [21.0, 23.0] * 8, held=((1000.0,) * 4, (10.0,) * 4, (21.0, 23.0, 21.0, 23.0)))
    if not out.rejected:
        assert _finite_fit(out.value)
        assert predict(out.value, [1000.0], [10.0]) == pytest.approx((22.0,), **TOL)


def test_all_zero_production_baseline_is_finite_or_refused(mv_present):
    # SPEC §10 baseline line: a plant that never produced in the baseline gives no kg slope; refuse or stay finite.
    kg, heat, fuel = clean_days(16)
    out = attempt_fit([0.0] * 16, heat, [model(0.0, h) for h in heat], held=((0.0,) * 4, HELD_HEAT, tuple(model(0.0, h) for h in HELD_HEAT)))
    if not out.rejected:
        assert _finite_fit(out.value)


def test_zero_mean_fuel_cannot_give_a_cv(mv_present):
    # SPEC §10 quality line: CV(RMSE) divides by the mean fuel; all-zero fuel has no CV. Refuse (or raise); never NaN/inf.
    kg, heat, _ = clean_days(16)
    out = attempt_fit(kg, heat, [0.0] * 16, held=(HELD_KG, HELD_HEAT, (0.0,) * 4))
    if not out.rejected:
        assert _finite_fit(out.value)


def test_cv_rmse_primitive_rejects_mismatched_or_empty_input(mv_present):
    # SPEC §10 quality line: actual and predicted are paired per held-out day.
    assert attempt(lambda: cv_rmse_pct([1.0, 2.0], [1.0])).rejected
    assert attempt(lambda: cv_rmse_pct([], [])).rejected


# =====================================================================================================================
# 7. INVARIANTS: 2 (fuel, electricity, rupees never netted), 5 (provenance), 6 (units in names)
# =====================================================================================================================
def _public_names(obj):
    return [f.name for f in dc_fields(obj)] if is_dataclass(obj) else [n for n in vars(obj) if not n.startswith("_")]


def _typical_report_and_fit():
    fit = clean_fit_cached()
    kg, heat = reporting_days(30)
    return fit, verify(fit, kg, heat, metered_from_model(kg, heat, 3.0))


def test_report_has_fuel_gj_and_no_netted_energy_field(mv_present):
    # CLAUDE.md invariant 2 + PLAN row 6f: fuel saved is a _gj field; nothing nets GJ with kWh into one "energy saved" number.
    _, report = _typical_report_and_fit()
    names = _public_names(report)
    assert REPORT["total"] in names and REPORT["total"].endswith("_gj")
    bare = {"energy", "energy_saved", "saved_energy", "net_energy", "total_energy", "savings", "saving", "saved", "cost"}
    assert not bare & set(names), f"bare or netted field name in the report: {bare & set(names)}"
    assert not [n for n in names if "gj" in n and "kwh" in n], "a field mixes GJ and kWh"


def test_numeric_field_names_carry_units(mv_present):
    # CLAUDE.md invariant 6: units live in names. Every plain-float field of the fit and the report ends in a unit suffix.
    suffixes = ("_gj", "_per_day", "_per_kg", "_per_gj", "_pct", "_rs", "_kwh", "_frac")
    fit, report = _typical_report_and_fit()
    for obj in (fit, report):
        for name in _public_names(obj):
            value = getattr(obj, name)
            if isinstance(value, float) and not isinstance(value, bool):
                assert name.endswith(suffixes), f"{type(obj).__name__}.{name} is a bare number without a unit suffix"


def test_outputs_from_simulated_inputs_are_tagged_simulated_never_measured(mv_present):
    # CLAUDE.md invariant 5: synthetic input -> `simulated`, and never `measured` (types.derive_provenance: any simulated -> simulated).
    fit = fit_baseline(*clean_days(16), prov=("simulated", "simulated", "simulated"))
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0), prov=("simulated", "simulated"))
    for obj in (fit, report):
        tag = field(obj, FIT if obj is fit else REPORT, "provenance")
        assert tag == "simulated"
        assert tag != "measured"


def test_one_simulated_input_makes_the_output_simulated(mv_present):
    # CLAUDE.md invariant 5, types.derive_provenance: measured fuel with a simulated compiled heat is simulated, not measured.
    fit = fit_baseline(*clean_days(16), prov=("measured", "simulated"))
    assert field(fit, FIT, "provenance") == "simulated"
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0), prov=("measured", "simulated"))
    assert field(report, REPORT, "provenance") == "simulated"


def test_estimated_with_simulated_inputs_is_simulated(mv_present):
    # CLAUDE.md invariant 5, types.derive_provenance: precedence simulated over estimated.
    fit = fit_baseline(*clean_days(16), prov=("estimated", "simulated"))
    assert field(fit, FIT, "provenance") == "simulated"


def test_every_valued_number_in_the_outputs_carries_the_output_tag(mv_present):
    # CLAUDE.md invariant 5 + UI_SPEC M&V chart (CV(RMSE) as Valued): a number returned as a Valued has a valid, matching tag.
    fit, report = _typical_report_and_fit()
    for obj in (fit, report):
        for name in _public_names(obj):
            value = getattr(obj, name)
            if isinstance(value, Valued):
                assert value.provenance == "simulated"
                assert value.provenance in PROVENANCES
                assert value.unit


def test_provenance_tag_is_a_known_tag(mv_present):
    # CLAUDE.md invariant 5: the tag is one of the five.
    fit, report = _typical_report_and_fit()
    assert field(fit, FIT, "provenance") in PROVENANCES
    assert field(report, REPORT, "provenance") in PROVENANCES


# =====================================================================================================================
# 8. METAMORPHIC TESTS
# =====================================================================================================================
@pytest.mark.parametrize("constant_gj", [1.0, 25.0, 400.0])
def test_adding_a_constant_to_baseline_and_actual_leaves_savings_unchanged(mv_present, constant_gj):
    # SPEC §10 savings line (metamorphic): +K GJ/day on every baseline, held-out and metered value shifts the intercept by K
    # and leaves baseline_pred - metered, hence the sum and the interval, unchanged. (CV(RMSE) is NOT unchanged: its mean moves.)
    kg, heat = reporting_days(30)
    metered = [m + 0.3 * (d % 3) for d, m in enumerate(metered_from_model(kg, heat, 3.0))]
    base_fit = fit_baseline(*noisy_days(0.3), held=held_out(0.6))
    kg_b, heat_b, fuel_b = noisy_days(0.3)
    _, _, held_fuel = held_out(0.6)
    shifted_fit = fit_baseline(kg_b, heat_b, scaled(fuel_b, 1.0, constant_gj),
                               held=(HELD_KG, HELD_HEAT, tuple(scaled(held_fuel, 1.0, constant_gj))))
    r0 = verify(base_fit, kg, heat, metered)
    r1 = verify(shifted_fit, kg, heat, scaled(metered, 1.0, constant_gj))
    assert num(field(shifted_fit, FIT, "intercept")) == pytest.approx(num(field(base_fit, FIT, "intercept")) + constant_gj, **TOL)
    assert num(field(r1, REPORT, "total")) == pytest.approx(num(field(r0, REPORT, "total")), **TOL)
    assert num(field(r1, REPORT, "low")) == pytest.approx(num(field(r0, REPORT, "low")), abs=1e-5)
    assert num(field(r1, REPORT, "high")) == pytest.approx(num(field(r0, REPORT, "high")), abs=1e-5)


def test_the_same_demand_is_not_a_saving_whatever_the_baseline_level(mv_present):
    # SPEC §10 + invariant 2 (metamorphic): moving the whole fuel level changes the baseline but a metered day equal to its
    # own baseline never saves anything. Intercepts 5 and 105 both give 0.0 on metered = prediction.
    kg, heat = reporting_days(30)
    for a in (5.0, 105.0):
        fit = fit_baseline(*clean_days(16, a=a), held=held_out(0.0, a=a))
        report = verify(fit, kg, heat, metered_from_model(kg, heat, 0.0, a=a))
        assert num(field(report, REPORT, "total")) == pytest.approx(0.0, **TOL)


# =====================================================================================================================
# 9. PROPERTY TESTS (hypothesis): conservation and monotonicity (PLAN §1)
# =====================================================================================================================
_FAST = settings(deadline=10_000, max_examples=50, suppress_health_check=[HealthCheck.too_slow])
_actual = st.lists(st.floats(min_value=1.0, max_value=10_000.0, allow_nan=False, allow_infinity=False), min_size=1, max_size=20)


@st.composite
def _actual_and_predicted(draw):
    actual = draw(_actual)
    predicted = draw(st.lists(st.floats(min_value=-10_000.0, max_value=10_000.0, allow_nan=False, allow_infinity=False),
                              min_size=len(actual), max_size=len(actual)))
    return actual, predicted


@_FAST
@given(_actual_and_predicted())
def test_property_cv_rmse_is_never_negative(mv_present, data):
    # SPEC §10 quality line: CV(RMSE) = RMSE / mean >= 0 and finite, for any held-out days with a positive mean.
    actual, predicted = data
    cv = cv_rmse_pct(actual, predicted)
    assert math.isfinite(cv) and cv >= 0.0


@_FAST
@given(_actual)
def test_property_perfect_fit_gives_zero_cv_rmse(mv_present, actual):
    # SPEC §10 quality line: predicted == actual on every held-out day -> CV(RMSE) = 0.
    assert cv_rmse_pct(actual, list(actual)) == pytest.approx(0.0, abs=1e-12)


@_FAST
@given(_actual_and_predicted(), st.floats(min_value=0.001, max_value=1_000.0))
def test_property_cv_rmse_is_unit_free(mv_present, data, lam):
    # SPEC §10 quality line (scaling): CV is a ratio, so GJ -> MJ (x 1000) or any rescaling leaves it unchanged.
    actual, predicted = data
    assert cv_rmse_pct([lam * v for v in actual], [lam * v for v in predicted]) == pytest.approx(
        cv_rmse_pct(actual, predicted), rel=1e-6, abs=1e-9)


@_FAST
@given(st.lists(st.tuples(st.floats(500.0, 2_000.0), st.floats(5.0, 30.0), st.floats(0.0, 100.0)), min_size=1, max_size=40))
def test_property_savings_sign_follows_baseline_minus_metered(mv_present, days):
    # SPEC §10 savings line: sign(sum saving) = sign(sum of (5 + 0.01 kg + 0.5 heat) - metered), computed here from the formula.
    kg, heat, metered = [d[0] for d in days], [d[1] for d in days], [d[2] for d in days]
    expected = sum(model(k, h) - m for k, h, m in zip(kg, heat, metered))
    assume(abs(expected) > 1e-3)
    total = num(field(verify(clean_fit_cached(), kg, heat, metered), REPORT, "total"))
    assert (total > 0) == (expected > 0)
    assert total == pytest.approx(expected, abs=1e-6, rel=1e-9)


@_FAST
@given(st.floats(min_value=0.01, max_value=1_000.0))
def test_property_scaling_units_scales_savings_linearly(mv_present, lam):
    # SPEC §10 (scaling): GJ -> any unit x lam. Intercept, coefficients, sum, per-day savings and interval all scale by lam;
    # CV(RMSE) does not change.
    kg, heat = reporting_days(30)
    metered = [m + 0.4 * (d % 4) for d, m in enumerate(metered_from_model(kg, heat, 3.0))]
    kg_b, heat_b, fuel_b = noisy_days(0.3)
    held = held_out(0.6)
    f1 = fit_baseline(kg_b, heat_b, fuel_b, held=held)
    f2 = fit_baseline(kg_b, heat_b, scaled(fuel_b, lam), held=(held[0], held[1], tuple(scaled(held[2], lam))))
    r1, r2 = verify(f1, kg, heat, metered), verify(f2, kg, heat, scaled(metered, lam))
    approx = lambda v: pytest.approx(v, rel=1e-6, abs=1e-6)
    assert num(field(f2, FIT, "intercept")) == approx(lam * num(field(f1, FIT, "intercept")))
    assert num(field(f2, FIT, "cv")) == pytest.approx(num(field(f1, FIT, "cv")), rel=1e-6, abs=1e-9)
    for key in ("total", "low", "high"):
        assert num(field(r2, REPORT, key)) == approx(lam * num(field(r1, REPORT, key)))
    assert list(field(r2, REPORT, "per_day")) == approx([lam * v for v in field(r1, REPORT, "per_day")])


@_FAST
@given(st.floats(min_value=0.0, max_value=200.0), st.floats(min_value=-5.0, max_value=5.0))
def test_property_saving_is_baseline_minus_actual_whatever_the_level(mv_present, level_gj, delta_gj):
    # SPEC §10 savings line: for any constant delta per day, 30 days give 30 x delta, with the sign of delta.
    kg, heat = reporting_days(30)
    metered = [model(k, h) + level_gj - delta_gj for k, h in zip(kg, heat)]
    fit = fit_baseline(*clean_days(16, a=A_GJ_PER_DAY + level_gj), held=held_out(0.0, a=A_GJ_PER_DAY + level_gj))
    total = num(field(verify(fit, kg, heat, metered), REPORT, "total"))
    assert total == pytest.approx(30.0 * delta_gj, abs=1e-5)


# =====================================================================================================================
# 10. SPEC GAPS: not testable until a human decides (each skip says what is missing)
# =====================================================================================================================
@pytest.mark.skip(reason=("SPEC GAP: PROJECT §8 and UI_SPEC §M&V chart list 'bias on held-out days' as a Valued next to CV(RMSE), "
                          "but SPEC §10 has no bias formula (sign convention, ASHRAE G14 NMBE or a plain mean error, divisor). "
                          "Add the formula to SPEC §10, then write the test."))
def test_bias_on_held_out_days():
    raise AssertionError("unreachable")


@pytest.mark.skip(reason=("SPEC GAP: invariant 2 requires fuel GJ, electricity kWh and rupees as separate fields, but SPEC §10 "
                          "regresses fuel GJ only. There is no electricity regression, no coal price or GJ-to-rupee rule for M&V "
                          "(a coal-price conversion would be invented). A human decides whether M&V reports electricity kWh and "
                          "rupees at all, and from which config values."))
def test_savings_report_separates_fuel_gj_electricity_kwh_and_rupees():
    raise AssertionError("unreachable")


@pytest.mark.skip(reason=("SPEC GAP: SPEC §10 gives no formula for the 90 % prediction interval of the summed savings (t or normal "
                          "quantile, degrees of freedom, whether the parameter error is shared across days, whether held-out "
                          "residuals feed the variance) and no held-out split protocol. Only structure, zero width on a perfect "
                          "fit, widening with noise and ~90 % coverage are tested above."))
def test_interval_exact_width():
    raise AssertionError("unreachable")
