"""M&V tests: production-normalised baseline regression, savings verification, CV(RMSE) gate (SPEC §10; PLAN row 6f).

Written from SPEC §10, PLAN 6f, PROJECT §8, UI_SPEC (M&V chart), CLAUDE.md invariants 2, 5, 6 and `types.py` only. ushma.mv did
not exist when this file was first written (it does now; the module body was never read, only its pydoc: assumptions A1-A6).

SPEC §10 is three lines. It gives the model (fuel = a + b*kg + c*compiled_heat + e, >= 14 baseline days), savings_t = baseline_pred_t -
metered_t, a 90 % prediction interval on the sum, and "CV(RMSE) <= 20 % on held-out baseline days". It gives NO CV(RMSE) formula, no
interval formula (section 11 pins the module's own, assumption A4), no held-out protocol, no bias formula, no electricity or rupee M&V. Where a test needs one of those it is a skip
marked "SPEC GAP" (bottom of the file) or it is written so that every reasonable reading gives the same verdict.
"""
import importlib
import math
import random
from dataclasses import fields as dc_fields, is_dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import yaml
from hypothesis import HealthCheck, assume, given, settings, strategies as st

from ushma import config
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
#   Added with section 11 (reviewer's gaps): fit_baseline(..., limits=Mapping[str, Valued]) overrides config/mv.yaml; the fit also
#   exposes n_heldout_days, residual_dof, residual_sd_gj_per_day, coef_cov_gj2 (types.BaselineFit); and the Student-t oracle test
#   imports the PRIVATE ushma.mv._t_two_sided_quantile(level, dof) (two-sided level).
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
           note="note", provenance="provenance", n_heldout="n_heldout_days", dof="residual_dof",
           sd="residual_sd_gj_per_day", cov="coef_cov_gj2", corr="kg_heat_correlation", fallback="collinear_fallback")
REPORT = dict(status="status", reason="reason", total="fuel_saved_gj", per_day="fuel_saved_gj_per_day",
              low="fuel_saved_low_gj", high="fuel_saved_high_gj", baseline_total="baseline_gj", provenance="provenance",
              n_reporting="n_reporting_days", n_dropped="n_days_dropped", note="note",
              lag1="residual_autocorr_lag1", narrow="interval_may_be_narrow")     # last five: D43 (24 Nov)
SIM = ("simulated",)


def _fn(name):
    if _mv is None:
        pytest.fail("missing: module ushma.mv (not implemented yet)")
    fn = getattr(_mv, name, None)
    if fn is None:
        pytest.fail(f"missing: ushma.mv.{name} (not implemented yet)")
    return fn


def fit_baseline(kg, heat, fuel, held=None, prov=SIM, limits=None):
    hk, hh, hf = held if held is not None else held_out(0.0)
    extra = {} if limits is None else {"limits": limits}      # `limits=` is the explicit override of config/mv.yaml
    return _fn("fit_baseline")(tuple(kg), tuple(heat), tuple(fuel), heldout_kg_fabric=tuple(hk),
                               heldout_compiled_heat_gj=tuple(hh), heldout_fuel_gj_per_day=tuple(hf),
                               input_provenances=tuple(prov), **extra)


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
    verify(f, [1000.0] * 7, [10.0] * 7, [20.0] * 7)      # 7 days: D43 minimum, so this is a presence check only
    cv_rmse_pct([1.0], [1.0])
    quality_ok(0.0)
    predict(f, [1000.0], [10.0])


MV_YAML = Path(__file__).resolve().parents[2] / "config" / "mv.yaml"
MIN_REPORTING_DAYS = 7           # D43 (user, 24 Nov): fewer valid reporting days -> "insufficient_data"
COLLINEARITY_LIMIT = 0.98        # D43: |r(kg, compiled heat)| strictly above this -> compiled heat only
AUTOCORR_WARN_LAG1 = 0.3         # D43: lag-1 residual autocorrelation strictly above this -> warn


def use_config_copy(tmp_path, monkeypatch, overrides):
    """Point $USHMA_CONFIG_DIR at a copy of config/mv.yaml with some values changed.
    overrides: {"reporting.min_days": 3, ...} (yaml section.key -> new value). verify_savings has no `limits=` argument, so the
    reporting minimum and the autocorrelation level can only be changed through the config directory."""
    data = yaml.safe_load(MV_YAML.read_text(encoding="utf-8"))
    for dotted, value in overrides.items():
        section, key = dotted.split(".")
        data[section][key]["value"] = value
    (tmp_path / "mv.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))


@pytest.fixture
def one_day_reporting_minimum(tmp_path, monkeypatch):
    use_config_copy(tmp_path, monkeypatch, {"reporting.min_days": 1})


def limits_with(**changes):
    """The shipped five limits with some replaced by name, e.g. limits_with(max_abs_kg_heat_correlation=0.6)."""
    base = config.load_mv_limits()
    return dict(base, **{k: Valued(v, base[k].unit, "assumption") for k, v in changes.items()})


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


def test_cv_rmse_noisy_dataset_hand_computed(mv_present):
    # SPEC §10 quality line, exact value. Fit days are exact, so the held-out residuals are exactly the planted errors.
    # ASSUMPTION (main-session decision, replaces A1's n - p): CV(RMSE) on HELD-OUT days uses divisor n_heldout, because the
    # days are out-of-sample. Hand: errors +1,-1,+1,-1 -> sum(res^2) = 4; sqrt(4 / 4) = 1; mean metered = (21+21+23+23)/4 = 22.0
    # (held_out: 20+1, 22-1, 22+1, 24-1 = 21, 21, 23, 23); CV = 1 / 22 x 100 = 4.5455 %.
    EXPECTED_CV_PCT = 100.0 / 22.0       # = 4.5455
    fit = fit_baseline(*clean_days(16), held=held_out(1.0))
    assert num(field(fit, FIT, "cv")) == pytest.approx(EXPECTED_CV_PCT, abs=1e-6)
    assert cv_rmse_pct(held_out(1.0)[2], HELD_TRUE_GJ) == pytest.approx(EXPECTED_CV_PCT, abs=1e-6)
    assert num(field(fit, FIT, "cv")) == pytest.approx(4.5455, abs=1e-4)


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


def test_idle_day_zero_production_uses_the_intercept(mv_present, one_day_reporting_minimum):
    # SPEC §10 baseline line: a day with kg=0, heat=0 has baseline = a = 5.0, so metered 5.0 saves 0 and metered 4.0 saves 1.0.
    # UPDATED (D43): two reporting days are now "insufficient_data" under the shipped 7-day minimum, so this test lowers the
    # minimum to 1 through a config copy (fixture one_day_reporting_minimum); the SPEC §10 arithmetic is unchanged.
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


@pytest.mark.skip(reason=("Superseded: module assumption A2 (docstring, not SPEC §10) counts FIT days only, so 10 fit + 4 held-out is "
                          "refused. See test_ten_fit_days_plus_four_held_out_do_not_reach_the_minimum in section 11."))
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
    # SPEC §10 baseline line: kg and heat identical every day carry no information (collinear with the intercept). PINNED
    # (was either/or): both are dropped (p = 1), the fit predicts that day as the mean fuel, 22.0, and carries a note (A3).
    fit = fit_baseline([1000.0] * 16, [10.0] * 16, [21.0, 23.0] * 8,
                       held=((1000.0,) * 4, (10.0,) * 4, (21.0, 23.0, 21.0, 23.0)))
    assert field(fit, FIT, "status") == "ok"
    assert _finite_fit(fit)
    assert predict(fit, [1000.0], [10.0]) == pytest.approx((22.0,), **TOL)      # hand: (21 x 8 + 23 x 8) / 16 = 22.0
    assert num(field(fit, FIT, "intercept")) == pytest.approx(22.0, **TOL)
    assert num(field(fit, FIT, "kg_coef")) == 0.0 and num(field(fit, FIT, "heat_coef")) == 0.0
    assert tuple(field(fit, FIT, "regressors")) == ()
    assert "no variation" in str(field(fit, FIT, "note")).lower()


def test_all_zero_production_baseline_is_finite_or_refused(mv_present):
    # SPEC §10 baseline line: a plant that never produced in the baseline gives no kg slope; refuse or stay finite.
    kg, heat, fuel = clean_days(16)
    out = attempt_fit([0.0] * 16, heat, [model(0.0, h) for h in heat], held=((0.0,) * 4, HELD_HEAT, tuple(model(0.0, h) for h in HELD_HEAT)))
    if not out.rejected:
        assert _finite_fit(out.value)


def test_zero_mean_fuel_cannot_give_a_cv(mv_present):
    # SPEC §10 quality line: CV(RMSE) divides by the mean metered fuel; all-zero fuel has no CV. PINNED (was either/or): the
    # fit comes back status "refused" with a reason (not a raise, not a NaN/inf CV).
    kg, heat, _ = clean_days(16)
    fit = fit_baseline(kg, heat, [0.0] * 16, held=(HELD_KG, HELD_HEAT, (0.0,) * 4))
    assert field(fit, FIT, "status") == "refused"
    assert str(field(fit, FIT, "reason")).strip()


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
    # UPDATED (D43): two new plain-float fields are dimensionless statistics (a Pearson r and a lag-1 autocorrelation), so the
    # unit-suffix rule cannot apply to them. They are named exactly; any other new bare number still fails.
    dimensionless = {"kg_heat_correlation", "residual_autocorr_lag1"}
    fit, report = _typical_report_and_fit()
    for obj in (fit, report):
        for name in _public_names(obj):
            value = getattr(obj, name)
            if isinstance(value, float) and not isinstance(value, bool) and name not in dimensionless:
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


def test_output_provenance_is_derive_provenance_of_the_input_tags(mv_present):
    # CLAUDE.md invariant 5, assumption A5. REPLACES the old "every Valued carries the output tag" test, which passed vacuously
    # (ushma.mv returns plain floats, so no field is ever a Valued). The tag is a known tag and is what derive_provenance gives.
    # Expected values typed from types.derive_provenance's rules (measured only if ALL measured; simulated beats estimated):
    # UPDATED (D43): the counterfactual is `estimated` even when every input is measured, so the all-measured row changes from
    # "measured" to "estimated". The user decided on 26 Nov that an all-benchmark counterfactual is `estimated` too (a modelled
    # figure is not a published one). The oracle line below compares to derive_provenance only where the two agree.
    table = [(("measured", "measured"), "estimated"), (("measured", "simulated"), "simulated"),
             (("estimated", "measured"), "estimated"), (("measured", "assumption"), "estimated"),
             (("benchmark", "assumption"), "estimated"), (("benchmark", "benchmark"), "estimated"),
             (("simulated", "estimated"), "simulated"), (("assumption",), "estimated")]
    from ushma.types import derive_provenance
    for tags, expected in table:
        if "simulated" in tags or "estimated" in tags or "assumption" in tags:
            assert derive_provenance(tags) == expected    # the oracle itself, so a changed rule is noticed here
        fit = fit_baseline(*clean_days(16), prov=tags)
        assert field(fit, FIT, "provenance") in PROVENANCES
        assert field(fit, FIT, "provenance") == expected
        kg, heat = reporting_days(30)
        report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0), prov=tags)
        # A5: report tag = derive_provenance(report input tags + the fit's tag); all-same-tag inputs keep that tag.
        assert field(report, REPORT, "provenance") in PROVENANCES
        assert field(report, REPORT, "provenance") == derive_provenance(tags + (field(fit, FIT, "provenance"),)) == expected
    for obj in _typical_report_and_fit():                 # today every number is a plain float; if a field becomes a Valued
        for n in _public_names(obj):                      # (UI_SPEC: CV(RMSE) as Valued) its tag must match the result's tag
            value = getattr(obj, n)
            if isinstance(value, Valued):
                assert value.provenance == obj.provenance and value.unit


def test_report_tag_is_never_upgraded_above_the_fit_tag(mv_present):
    # Invariant 5 / A5: a simulated fit with all-measured reporting inputs stays simulated (derive_provenance includes the fit's tag).
    fit = fit_baseline(*clean_days(16), prov=("simulated",))
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0), prov=("measured", "measured"))
    assert field(fit, FIT, "provenance") == "simulated"
    assert field(report, REPORT, "provenance") == "simulated"


def test_all_measured_inputs_tag_the_counterfactual_estimated(mv_present):
    # D43 (user, 24 Nov), REPLACES test_known_limitation_all_measured_inputs_tag_the_counterfactual_measured: the baseline and the
    # savings are a regression counterfactual (what the plant WOULD have burnt), so they are `estimated` even when every input
    # series is `measured`. The old test pinned the superseded behaviour ("measured") and is obsolete, not a bug.
    fit = fit_baseline(*clean_days(16), prov=("measured", "measured", "measured"))
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0), prov=("measured", "measured"))
    assert field(fit, FIT, "provenance") == "estimated"
    assert field(report, REPORT, "provenance") == "estimated"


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
@given(st.lists(st.tuples(st.floats(500.0, 2_000.0), st.floats(5.0, 30.0), st.floats(0.0, 100.0)), min_size=7, max_size=40))
def test_property_savings_sign_follows_baseline_minus_metered(mv_present, days):
    # SPEC §10 savings line: sign(sum saving) = sign(sum of (5 + 0.01 kg + 0.5 heat) - metered), computed here from the formula.
    # UPDATED (D43): min_size 1 -> 7, because a reporting window under 7 valid days is "insufficient_data" with no figure.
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


def test_interval_exact_width(mv_present, one_day_reporting_minimum):
    # Was a SPEC GAP skip. The module docstring (A4) now states the formula, so the exact width is pinned here from a hand case
    # (full arithmetic in section 11, `test_interval_pinned_half_width_hand_computed`). Short form: 3.8864 = 1.9432 x 2.
    fit = _pinned_fit(*_PINNED_HELD_4)
    report = verify(fit, _PINNED_REPORT_KG, _PINNED_HEAT_5, _PINNED_METERED)
    half = num(field(report, REPORT, "high")) - num(field(report, REPORT, "total"))
    assert half == pytest.approx(3.8864, rel=1e-3)


# =====================================================================================================================
# 11. EXACT CV(RMSE), PINNED 90 % INTERVAL, STUDENT-t QUANTILES, STATUS WORDS  (reviewer's gaps; hand arithmetic in comments)
# =====================================================================================================================
# ASSUMPTION recorded here (main-session decision, replaces the n - p convention of module assumption A1): CV(RMSE) on
# HELD-OUT days is computed with divisor n_heldout, because those days are out-of-sample (the coefficients were not fitted on
# them):    CV = sqrt( sum(residual^2) / n_heldout ) / mean(held-out metered fuel) x 100.
# So fit.cv_rmse_pct and the bare cv_rmse_pct(actual, predicted) must agree on the same held-out days, and at least ONE valid
# held-out day is needed (no p + 1 rule). Tests that depend on this fail until mv.py is changed to match.
def held_const(e_gj, mean_actual_gj):
    """(fit days, held-out days) where every held-out day is metered = predicted + e_gj and the metered mean is mean_actual_gj.
    Fit days are exact (a0 + 0.01 kg + 0.5 heat). Hand: the held-out model mean at a = 0 is (15+17+17+19)/4 = 17, so
    a0 + 17 + e = mean_actual -> a0 = mean_actual - e - 17."""
    a0 = mean_actual_gj - e_gj - 17.0
    fit_days = clean_days(16, a=a0)
    held = (HELD_KG, HELD_HEAT, tuple(model(k, h, a=a0) + e_gj for k, h in zip(HELD_KG, HELD_HEAT)))
    return fit_days, held


def test_cv_hand_computed_four_errors_on_mean_22(mv_present):
    # sqrt(sum(res^2) / n_heldout) = sqrt((1+1+1+1)/4) = sqrt(1) = 1.0; mean(21, 21, 23, 23) = 22.0 -> 1/22 x 100 = 4.5455 %.
    fit = fit_baseline(*clean_days(16), held=held_out(1.0))
    assert num(field(fit, FIT, "cv")) == pytest.approx(4.5455, abs=1e-4)
    assert cv_rmse_pct((21.0, 21.0, 23.0, 23.0), (20.0, 22.0, 22.0, 24.0)) == pytest.approx(4.5455, abs=1e-4)


def test_cv_constant_error_10_on_mean_50_is_exactly_20_percent(mv_present):
    # Constant error 10 on mean 50: sqrt(4 x 100 / 4) = 10 -> 10 / 50 x 100 = 20.0 %, the SPEC §10 boundary.
    assert cv_rmse_pct([48.0, 50.0, 50.0, 52.0], [38.0, 40.0, 40.0, 42.0]) == pytest.approx(20.0, abs=1e-9)
    fit_days, held = held_const(10.0, 50.0)
    fit = fit_baseline(*fit_days, held=held)
    # the status at the exact boundary is not asserted: OLS float noise of 1e-13 could land either side of 20.0
    assert num(field(fit, FIT, "cv")) == pytest.approx(20.0, abs=1e-6)


def test_cv_just_inside_and_just_outside_the_limit_through_the_fit(mv_present):
    # Constant error e on mean 50: CV = e / 50 x 100. e = 9.9 -> 19.8 % (ok); e = 10.1 -> 20.2 % (too_noisy).
    fit_days, held = held_const(9.9, 50.0)
    ok_fit = fit_baseline(*fit_days, held=held)
    assert num(field(ok_fit, FIT, "cv")) == pytest.approx(19.8, abs=1e-6)
    assert field(ok_fit, FIT, "status") == "ok"
    fit_days, held = held_const(10.1, 50.0)
    bad_fit = fit_baseline(*fit_days, held=held)
    assert num(field(bad_fit, FIT, "cv")) == pytest.approx(20.2, abs=1e-6)
    assert field(bad_fit, FIT, "status") == "too_noisy"


def test_fit_cv_equals_the_bare_primitive_on_the_same_held_out_days(mv_present):
    # The reviewer's mismatch trap: fit.cv_rmse_pct and cv_rmse_pct(actual, predicted) must be the same number.
    # Case 1: two regressors kept (p = 3), errors +1,-1,+1,-1. Case 2: heat constant, so p = 2, uneven errors
    # +1, -2, +0.5, -0.5 on fuel = 10 + 0.01 kg: sum(res^2) = 1+4+0.25+0.25 = 5.5 -> sqrt(5.5/4) = sqrt(1.375) = 1.17260;
    # held metered = 21, 18, 22.5, 21.5 -> mean 83/4 = 20.75; CV = 1.17260 / 20.75 x 100 = 5.6511 %.
    f1 = fit_baseline(*clean_days(16), held=held_out(1.0))
    hk, hh, hf = held_out(1.0)
    assert num(field(f1, FIT, "cv")) == pytest.approx(cv_rmse_pct(hf, predict(f1, hk, hh)), abs=1e-9)

    kg = [(1000.0, 1100.0, 1200.0, 1300.0)[i % 4] for i in range(16)]
    heat = [10.0] * 16
    fuel = [10.0 + 0.01 * k for k in kg]
    held_fuel = (10.0 + 10.0 + 1.0, 10.0 + 10.0 - 2.0, 10.0 + 12.0 + 0.5, 10.0 + 12.0 - 0.5)
    f2 = fit_baseline(kg, heat, fuel, held=(HELD_KG, (10.0,) * 4, held_fuel))
    assert tuple(field(f2, FIT, "regressors")) == ("kg_fabric",)
    assert num(field(f2, FIT, "cv")) == pytest.approx(5.6511, abs=1e-3)
    assert num(field(f2, FIT, "cv")) == pytest.approx(cv_rmse_pct(held_fuel, predict(f2, HELD_KG, (10.0,) * 4)), abs=1e-9)

    # Case 3: three held-out days, noisy fit days (coefficients still exact), errors 2, -1, 1.5 against predictions 20, 22, 22:
    # sum(res^2) = 4+1+2.25 = 7.25, sqrt(7.25/3) = 1.55456; metered = 22, 21, 23.5 -> mean 22.1667; CV = 7.0131 %.
    f3 = fit_baseline(*noisy_days(0.1), held=(HELD_KG[:3], HELD_HEAT[:3], (22.0, 21.0, 23.5)))
    assert num(field(f3, FIT, "cv")) == pytest.approx(7.0131, abs=1e-3)
    assert num(field(f3, FIT, "cv")) == pytest.approx(
        cv_rmse_pct((22.0, 21.0, 23.5), predict(f3, HELD_KG[:3], HELD_HEAT[:3])), abs=1e-9)


def test_zero_held_out_days_is_refused_with_a_reason(mv_present):
    # No held-out day -> no CV(RMSE) -> no claim. status "refused", the reason names the held-out days.
    fit = fit_baseline(*clean_days(16), held=((), (), ()))
    assert field(fit, FIT, "status") == "refused"
    assert "held" in str(field(fit, FIT, "reason")).lower()


def test_one_held_out_day_is_accepted_when_the_cv_is_finite(mv_present):
    # One held-out day (no p + 1 rule): kg 1000, heat 10 -> predicted 20.0; metered 21.0; sqrt(1 / 1) = 1; CV = 1/21 x 100 = 4.7619 %.
    fit = fit_baseline(*clean_days(16), held=((1000.0,), (10.0,), (21.0,)))
    assert field(fit, FIT, "status") == "ok"
    assert num(field(fit, FIT, "cv")) == pytest.approx(4.7619, abs=1e-4)
    assert cv_rmse_pct([21.0], [20.0]) == pytest.approx(4.7619, abs=1e-4)


# ---- pinned 90 % interval (assumption A4): one-regressor hand case --------------------------------------------------------
# Fit days kg = x = 0, 1, 2, 3 (4 days, so the explicit limits lower the 14-day minimum to 4); heat constant 5.0 -> dropped as
# "no variation", leaving p = 2 (intercept + kg). Truth a = 20, b = 0.5 plus fit errors delta x (+1, -1, -1, +1): that pattern
# sums to 0 and is orthogonal to x ((1,-1,-1,1).(0,1,2,3) = 0-1-2+3 = 0), so OLS recovers (20, 0.5) EXACTLY and SSR_fit = 4.
#   fit fuel = 21.0, 19.5, 20.0, 22.5
# X'X = [[4, 6], [6, 14]], det = 56 - 36 = 20, (X'X)^-1 = [[14, -6], [-6, 4]] / 20 = [[0.70, -0.30], [-0.30, 0.20]].
# Reporting days x = 1, 2 (N = 2): g = (N, sum x) = (2, 3):  g'(X'X)^-1 g = 0.70 x 4 + 2 x (-0.30) x 2 x 3 + 0.20 x 9
#   = 2.8 - 3.6 + 1.8 = 1.0.   var = s^2 N + s^2 x 1.0 = 3 s^2.
# Held-out days x = 0, 1, 2, 3 with errors +1, -1, +1, -1 (SSR_ho = 4, n_ho = 4):  dof = (n_fit - p) + n_ho = (4 - 2) + 4 = 6,
#   s^2 = (4 + 4) / 6 = 4/3, var = 3 x 4/3 = 4, sqrt(var) = 2.  half-width = t(0.95, 6) x 2 = 1.9432 x 2 = 3.8864.
# DERIVED FROM THE MODULE DOCSTRING (A4, not SPEC §10): the pooled s^2 over fit + held-out residuals, dof = (n_fit - p) + n_ho,
# C = s^2 (X'X)^-1 with g = (N, sum kg, sum heat) (the heat row and column are zero here because heat is dropped).
# UPDATED (D43): config.load_mv_limits now has five keys, so an explicit mapping carries all five; only the 4-day minimum differs.
_PINNED_LIMITS = dict(config.load_mv_limits(), min_baseline_days=Valued(4, "days", "assumption"))
_PINNED_FIT_KG = (0.0, 1.0, 2.0, 3.0)
_PINNED_FIT_HEAT = (5.0,) * 4
_PINNED_FIT_FUEL = (21.0, 19.5, 20.0, 22.5)
_PINNED_HELD_4 = ((0.0, 1.0, 2.0, 3.0), (1.0, -1.0, 1.0, -1.0))          # (x, error): metered = 20 + 0.5 x + error
_PINNED_REPORT_KG = (1.0, 2.0)
_PINNED_HEAT_5 = (5.0, 5.0)
_PINNED_METERED = (19.5, 20.0)        # baseline predicts 20.5, 21.0 -> savings 1.0, 1.0, sum 2.0


def _pinned_fit(xs, errors):
    held = (tuple(xs), (5.0,) * len(xs), tuple(20.0 + 0.5 * x + e for x, e in zip(xs, errors)))
    return fit_baseline(_PINNED_FIT_KG, _PINNED_FIT_HEAT, _PINNED_FIT_FUEL, held=held, limits=_PINNED_LIMITS)


def test_interval_pinned_premises_of_the_hand_case(mv_present):
    # A failure here means the FIT side is wrong; a failure in the half-width test below with this one green is the INTERVAL side.
    fit = _pinned_fit(*_PINNED_HELD_4)
    assert field(fit, FIT, "status") == "ok"
    assert tuple(field(fit, FIT, "regressors")) == ("kg_fabric",)
    assert "no variation" in str(field(fit, FIT, "note")).lower()
    assert num(field(fit, FIT, "intercept")) == pytest.approx(20.0, **TOL)
    assert num(field(fit, FIT, "kg_coef")) == pytest.approx(0.5, **TOL)
    assert num(field(fit, FIT, "heat_coef")) == 0.0
    assert field(fit, FIT, "n_days") == 4
    assert field(fit, FIT, "n_heldout") == 4
    assert field(fit, FIT, "dof") == 6                                              # (4 - 2) + 4
    assert field(fit, FIT, "sd") == pytest.approx(math.sqrt(4.0 / 3.0), rel=1e-9)     # s^2 = 8 / 6
    # C = s^2 [[0.70, -0.30], [-0.30, 0.20]] = [[0.93333, -0.4], [-0.4, 0.26667]] (intercept, kg); the heat row/column are zero.
    expected = ((0.7 * 4.0 / 3.0, -0.3 * 4.0 / 3.0, 0.0), (-0.3 * 4.0 / 3.0, 0.2 * 4.0 / 3.0, 0.0), (0.0, 0.0, 0.0))
    for row, expected_row in zip(field(fit, FIT, "cov"), expected):
        assert row == pytest.approx(expected_row, abs=1e-9)


def test_interval_pinned_case_cv_uses_the_held_out_divisor(mv_present):
    # Same data. Held-out errors +1,-1,+1,-1 on metered 21, 19.5, 22, 20.5 (mean 83/4 = 20.75): sqrt(4/4) = 1 -> 1 / 20.75 x 100 = 4.8193 %.
    # Kept apart from the premises test so a divisor failure does not mask the fit/covariance checks above.
    assert num(field(_pinned_fit(*_PINNED_HELD_4), FIT, "cv")) == pytest.approx(4.8193, abs=1e-4)


def test_interval_pinned_half_width_hand_computed(mv_present, one_day_reporting_minimum):
    fit = _pinned_fit(*_PINNED_HELD_4)
    report = verify(fit, _PINNED_REPORT_KG, _PINNED_HEAT_5, _PINNED_METERED)
    assert field(report, REPORT, "status") == "ok"
    assert list(field(report, REPORT, "per_day")) == pytest.approx([1.0, 1.0], **TOL)
    assert num(field(report, REPORT, "total")) == pytest.approx(2.0, **TOL)
    assert num(field(report, REPORT, "baseline_total")) == pytest.approx(41.5, **TOL)    # 20.5 + 21.0
    half = 1.9432 * 2.0                                                                  # t(0.95, 6) x sqrt(var) = 3.8864
    assert num(field(report, REPORT, "low")) == pytest.approx(2.0 - half, rel=1e-3)
    assert num(field(report, REPORT, "high")) == pytest.approx(2.0 + half, rel=1e-3)
    assert (num(field(report, REPORT, "high")) - num(field(report, REPORT, "low"))) / 2.0 == pytest.approx(half, rel=1e-3)


@pytest.mark.parametrize("xs, errors, dof, var, t_95", [
    # 4 held-out days: SSR_ho = 4, dof 6, s^2 = 8/6, var = 3 s^2 = 4.0, t(0.95, 6) = 1.9432
    ((0.0, 1.0, 2.0, 3.0), (1.0, -1.0, 1.0, -1.0), 6, 4.0, 1.9432),
    # 8 held-out days (x = 0..3 twice, errors alternate +1/-1): SSR_ho = 8, dof = 2 + 8 = 10, s^2 = 12/10 = 1.2, var = 3.6, t = 1.8125
    ((0.0, 1.0, 2.0, 3.0, 0.0, 1.0, 2.0, 3.0), (1.0, -1.0) * 4, 10, 3.6, 1.8125),
    # 1 held-out day (x = 1, error +1): SSR_ho = 1, dof = 2 + 1 = 3, s^2 = 5/3, var = 5.0, t(0.95, 3) = 2.3534
    ((1.0,), (1.0,), 3, 5.0, 2.3534),
], ids=["dof6", "dof10", "dof3_one_heldout_day"])
def test_interval_half_width_follows_the_pooled_dof_and_the_student_t(mv_present, one_day_reporting_minimum, xs, errors, dof, var, t_95):
    # Same fit and reporting days; only the held-out days change, so the dof and pooled s^2 move and so must t.
    fit = _pinned_fit(xs, errors)
    assert field(fit, FIT, "dof") == dof
    report = verify(fit, _PINNED_REPORT_KG, _PINNED_HEAT_5, _PINNED_METERED)
    half = num(field(report, REPORT, "high")) - num(field(report, REPORT, "total"))
    assert half == pytest.approx(t_95 * math.sqrt(var), rel=1e-3)
    assert num(field(report, REPORT, "total")) - num(field(report, REPORT, "low")) == pytest.approx(half, rel=1e-9)


def test_interval_level_and_quantile_are_pinned_not_just_structural(mv_present, one_day_reporting_minimum):
    # Mutation guards on the pinned case (true half-width 3.8864, sqrt(var) = 2): each wrong choice below gives a different
    # width by far more than the 1e-3 tolerance, so none of them can pass test_interval_pinned_half_width_hand_computed.
    fit = _pinned_fit(*_PINNED_HELD_4)
    report = verify(fit, _PINNED_REPORT_KG, _PINNED_HEAT_5, _PINNED_METERED)
    half = num(field(report, REPORT, "high")) - num(field(report, REPORT, "total"))
    wrong = {
        "normal quantile 1.645": 1.645 * 2.0,                    # 3.2900
        "80 % level, t(0.90, 6) = 1.4398": 1.4398 * 2.0,         # 2.8796
        "95 % level, t(0.975, 6) = 2.4469": 2.4469 * 2.0,        # 4.8938
        "fit-only dof 2, unpooled s^2 = 4/2 = 2": 2.9200 * math.sqrt(3 * 2.0),   # 7.1528
        "no shared parameter-error term, var = s^2 N = 8/3": 1.9432 * math.sqrt(8.0 / 3.0),   # 3.1731
        "parameter term only, var = s^2 x 1.0 = 4/3": 1.9432 * math.sqrt(4.0 / 3.0),          # 2.2437
    }
    for what, width in wrong.items():
        assert abs(half - width) > 0.1, f"the interval width is indistinguishable from: {what}"


# ---- Student-t quantiles ----------------------------------------------------------------------------------------------------
def _t_two_sided_quantile():
    f = getattr(_mv, "_t_two_sided_quantile", None) if _mv is not None else None
    if f is None:
        pytest.fail("missing: ushma.mv._t_two_sided_quantile (a PRIVATE name; if it was renamed update these two tests)")
    return f


@pytest.mark.parametrize("dof, t_95", [(1, 6.3138), (2, 2.9200), (3, 2.3534), (5, 2.0150), (6, 1.9432), (10, 1.8125), (30, 1.6973)])
def test_student_t_quantile_table_values(mv_present, dof, t_95):
    # NUMERICAL ORACLE through a PRIVATE name (the quantile function is not public): ushma.mv._t_two_sided_quantile(level, dof)
    # returns t with P(|T| <= t) = level (its docstring), so the ONE-sided t(0.95, dof) of a standard table is level = 0.90.
    # The same numbers are exercised through the public interval in test_interval_half_width_follows_the_pooled_dof_...
    assert _t_two_sided_quantile()(0.90, dof) == pytest.approx(t_95, abs=5e-4)


def test_student_t_quantile_is_two_sided_in_its_level(mv_present):
    # Table: t(0.975, 10) = 2.2281 (two-sided 95 %), t(0.90, 10) = 1.3722 (two-sided 80 %). Private name, as above.
    assert _t_two_sided_quantile()(0.95, 10) == pytest.approx(2.2281, abs=5e-4)
    assert _t_two_sided_quantile()(0.80, 10) == pytest.approx(1.3722, abs=5e-4)


# ---- exact status words and counts ------------------------------------------------------------------------------------------
def test_thirteen_valid_fit_days_are_refused_and_the_reason_says_14_and_13(mv_present):
    # PLAN 6f: < 14 baseline days -> refuses. 13 fit days: status "refused", reason names the minimum 14 and the count 13.
    fit = fit_baseline(*clean_days(13))
    assert field(fit, FIT, "status") == "refused"
    reason = str(field(fit, FIT, "reason"))
    assert "14" in reason and "13" in reason


def test_fourteen_valid_days_among_fifteen_rows_are_accepted(mv_present):
    # 15 rows with one NaN fuel = 14 valid days = the minimum (A2: NaN days are dropped and do not count): accepted, coefficients exact.
    kg, heat, fuel = clean_days(15)
    fuel[6] = math.nan
    fit = fit_baseline(kg, heat, fuel)
    assert field(fit, FIT, "status") == "ok"
    assert field(fit, FIT, "n_days") == 14
    assert num(field(fit, FIT, "intercept")) == pytest.approx(5.0, **TOL)
    assert num(field(fit, FIT, "kg_coef")) == pytest.approx(0.01, **TOL)
    assert num(field(fit, FIT, "heat_coef")) == pytest.approx(0.5, **TOL)


def test_fourteen_rows_with_one_nan_are_refused(mv_present):
    # 14 rows, one NaN = 13 valid days: refused, reason names 14 and 13.
    kg, heat, fuel = clean_days(14)
    heat[2] = math.nan
    fit = fit_baseline(kg, heat, fuel)
    assert field(fit, FIT, "status") == "refused"
    reason = str(field(fit, FIT, "reason"))
    assert "14" in reason and "13" in reason


def test_a_nan_in_any_one_of_the_three_series_drops_the_day(mv_present):
    # A2: a day with NaN in kg, heat OR fuel is dropped. 16 rows with one NaN in each series on three different days = 13 valid.
    kg, heat, fuel = clean_days(16)
    kg[1], heat[5], fuel[9] = math.nan, math.nan, math.nan
    fit = fit_baseline(kg, heat, fuel)
    assert field(fit, FIT, "status") == "refused"
    assert "13" in str(field(fit, FIT, "reason"))


def test_ten_fit_days_plus_four_held_out_do_not_reach_the_minimum(mv_present):
    # A2: the 14-day minimum counts FIT days only; held-out days are extra. 10 + 4 = 14 total -> refused.
    fit = fit_baseline(*clean_days(10), held=held_out(0.0))
    assert field(fit, FIT, "status") == "refused"
    assert "14" in str(field(fit, FIT, "reason"))


def test_too_noisy_status_word_is_exactly_too_noisy_with_coefficients_filled(mv_present):
    # Held-out errors +/-10 on metered 30, 12, 32, 14 (mean 22): sqrt(400/4) = 10 -> CV = 10 / 22 x 100 = 45.4545 % > 20 %.
    fit = fit_baseline(*clean_days(16), held=held_out(10.0))
    assert field(fit, FIT, "status") == "too_noisy"
    assert "too noisy" in str(field(fit, FIT, "reason")).lower()
    assert num(field(fit, FIT, "cv")) == pytest.approx(100.0 * 10.0 / 22.0, abs=1e-4)
    assert num(field(fit, FIT, "intercept")) == pytest.approx(5.0, **TOL)
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0))
    assert field(report, REPORT, "status") != STATUS_OK
    assert field(report, REPORT, "total") is None
    assert tuple(field(report, REPORT, "per_day")) == ()


def test_a_refused_fit_gives_no_savings_figure_and_cannot_predict(mv_present):
    fit = fit_baseline(*clean_days(13))
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0))
    assert field(report, REPORT, "status") != STATUS_OK
    assert field(report, REPORT, "total") is None
    assert field(report, REPORT, "low") is None and field(report, REPORT, "high") is None
    with pytest.raises(ValueError):
        predict(fit, [1000.0], [10.0])


def test_zero_mean_held_out_fuel_alone_is_refused(mv_present):
    # CV divides by the mean held-out metered fuel. Fit days are fine; the held-out days burn 0.0 GJ -> no CV -> "refused".
    fit = fit_baseline(*clean_days(16), held=(HELD_KG, HELD_HEAT, (0.0,) * 4))
    assert field(fit, FIT, "status") == "refused"
    assert str(field(fit, FIT, "reason")).strip()


def test_one_constant_regressor_is_dropped_with_a_no_variation_note(mv_present):
    # A3: heat identical on every fit day -> dropped; coefficient 0.0; kg kept. fuel = 5 + 0.01 kg + 0.5 x 10 = 10 + 0.01 kg.
    kg = [(1000.0, 1100.0, 1200.0, 1300.0)[i % 4] for i in range(16)]
    fit = fit_baseline(kg, [10.0] * 16, [10.0 + 0.01 * k for k in kg],
                       held=(HELD_KG, (10.0,) * 4, tuple(10.0 + 0.01 * k for k in HELD_KG)))
    assert field(fit, FIT, "status") == "ok"
    assert tuple(field(fit, FIT, "regressors")) == ("kg_fabric",)
    assert num(field(fit, FIT, "heat_coef")) == 0.0
    assert "no variation" in str(field(fit, FIT, "note")).lower()
    assert predict(fit, [1500.0], [10.0]) == pytest.approx((25.0,), **TOL)        # 10 + 0.01 x 1500


def test_constant_kg_drops_kg_and_keeps_heat(mv_present):
    # A3 (mirror): kg identical every day -> dropped; fuel = 5 + 0.01 x 1000 + 0.5 heat = 15 + 0.5 heat; heat 16 -> 23.0.
    heat = [(10.0, 12.0, 14.0)[i % 3] for i in range(16)]
    fit = fit_baseline([1000.0] * 16, heat, [15.0 + 0.5 * h for h in heat],
                       held=((1000.0,) * 4, HELD_HEAT, tuple(15.0 + 0.5 * h for h in HELD_HEAT)))
    assert field(fit, FIT, "status") == "ok"
    assert tuple(field(fit, FIT, "regressors")) == ("compiled_heat_gj",)
    assert num(field(fit, FIT, "kg_coef")) == 0.0
    assert "no variation" in str(field(fit, FIT, "note")).lower()
    assert predict(fit, [1000.0], [16.0]) == pytest.approx((23.0,), **TOL)


# =====================================================================================================================
# 12. D43 (user, 24 Nov), RULE 1: COLLINEARITY  |Pearson r(kg_fabric, compiled_heat)| over the fit days ABOVE 0.98 -> heat only
# =====================================================================================================================
# Designed data with an EXACT, hand-derivable r. Fit days cycle through u = (-1.5, -0.5, 0.5, 1.5) and w = (+1, -1, -1, +1):
#     kg = 1150 + 100 u        heat = 20 + k u + s w        (k = +1 or -1 sets the sign of r)
# Per 4-day cycle: sum u = 0, sum w = 0, sum u w = 0 (-1.5 + 0.5 - 0.5 + 1.5), sum u^2 = 2.25 + 0.25 + 0.25 + 2.25 = 5, sum w^2 = 4.
# Over 16 days (4 whole cycles) the means are kg = 1150, heat = 20, and
#     r = k sqrt(5) / sqrt(5 k^2 + 4 s^2)   ->   s = sqrt(5 (1/r^2 - 1) / 4)  for k = +/-1.
# Fuel = 5 + 0.01 kg + 0.5 heat exactly, so the mean fuel is 5 + 11.5 + 10 = 26.5 GJ/day, and the heat-only OLS line passes through
# (mean heat, mean fuel): its prediction at heat = 20 GJ/day is 26.5 for ANY kg (OLS identity, no slope needed).
# A held-out day with kg = 1500, heat = 20 has true fuel 5 + 15 + 10 = 30.0: the full fit predicts 30.0, the heat-only fit 26.5.
_CYCLE_U = (-1.5, -0.5, 0.5, 1.5)
_CYCLE_W = (1.0, -1.0, -1.0, 1.0)
MEAN_FUEL_GJ = 26.5
FREE_KG_DAY = ((1500.0,), (20.0,), (30.0,))                 # (kg, heat, true fuel): kg moves, heat stays at its mean


def pearson(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return sxy / math.sqrt(sxx * syy)


def correlated_days(r, n=16):
    """n fit days (kg, heat, fuel) whose Pearson r(kg, heat) is r (see the derivation above); fuel is exactly the SPEC model."""
    k = 1.0 if r > 0 else -1.0
    s = math.sqrt(5.0 * (1.0 / (r * r) - 1.0) / 4.0)
    kg = [1150.0 + 100.0 * _CYCLE_U[i % 4] for i in range(n)]
    heat = [20.0 + k * _CYCLE_U[i % 4] + s * _CYCLE_W[i % 4] for i in range(n)]
    return kg, heat, [model(a, b) for a, b in zip(kg, heat)]


def correlated_held(r, extra=None):
    """Four held-out days on the same four cells as the fit days (exact fuel), plus optional (kg, heat, fuel) tuples in `extra`."""
    kg, heat, fuel = (c[:4] for c in correlated_days(r, 4))
    if extra is not None:
        kg, heat, fuel = kg + list(extra[0]), heat + list(extra[1]), fuel + list(extra[2])
    return tuple(kg), tuple(heat), tuple(fuel)


def test_designed_data_has_the_stated_correlation():
    # Guard on the test data itself (no engine code): the construction above gives r to 1e-12.
    for r in (0.97, 0.9799, 0.9801, 0.99, -0.99, 0.5):
        kg, heat, _ = correlated_days(r)
        assert pearson(kg, heat) == pytest.approx(r, abs=1e-12)
        assert sum(heat) / 16 == pytest.approx(20.0, abs=1e-12)


@pytest.mark.parametrize("r", [0.99, -0.99, 0.9801, 0.9999], ids=["r+0.99", "r-0.99 (negative also triggers)", "r+0.9801 just above", "r+0.9999"])
def test_collinearity_above_the_limit_falls_back_to_compiled_heat_only(mv_present, r):
    # D43 rule 1: |r| > 0.98 -> compiled heat only: kg coefficient exactly 0.0, regressors say so, flag True, r reported, status not
    # refused (here ok: the held-out cells are close to the heat-only line), the note says so in plain words.
    fit = fit_baseline(*correlated_days(r), held=correlated_held(r))
    assert field(fit, FIT, "status") == "ok"
    assert field(fit, FIT, "fallback") is True
    assert field(fit, FIT, "corr") == pytest.approx(r, abs=1e-9)
    assert tuple(field(fit, FIT, "regressors")) == ("compiled_heat_gj",)
    assert num(field(fit, FIT, "kg_coef")) == 0.0
    note = str(field(fit, FIT, "note")).lower()
    assert "collinear" in note or "correlat" in note, f"the note must say in plain words that kg and heat are collinear: {note!r}"
    assert "heat" in note
    # the heat-only line passes through (mean heat 20, mean fuel 26.5): any kg gives 26.5 at heat 20
    assert predict(fit, [1500.0, 1000.0, 1300.0], [20.0, 20.0, 20.0]) == pytest.approx((MEAN_FUEL_GJ,) * 3, **TOL)


@pytest.mark.parametrize("r", [0.97, -0.97, 0.9799, 0.5], ids=["r+0.97", "r-0.97", "r+0.9799 just below", "r+0.5"])
def test_correlation_below_the_limit_changes_nothing(mv_present, r):
    # D43 rule 1 (converse): |r| <= 0.98 -> both regressors, exact SPEC-model coefficients, no flag, no note, r still reported.
    fit = fit_baseline(*correlated_days(r), held=correlated_held(r))
    assert field(fit, FIT, "status") == "ok"
    assert field(fit, FIT, "fallback") is False
    assert field(fit, FIT, "corr") == pytest.approx(r, abs=1e-9)
    assert tuple(field(fit, FIT, "regressors")) == ("kg_fabric", "compiled_heat_gj")
    assert num(field(fit, FIT, "intercept")) == pytest.approx(5.0, abs=1e-6)
    assert num(field(fit, FIT, "kg_coef")) == pytest.approx(0.01, abs=1e-8)
    assert num(field(fit, FIT, "heat_coef")) == pytest.approx(0.5, abs=1e-7)
    assert not field(fit, FIT, "note")
    assert predict(fit, [1500.0], [20.0]) == pytest.approx((30.0,), abs=1e-5)


def test_fallback_and_full_fit_predict_differently_on_a_held_out_day_where_kg_moves_alone(mv_present):
    # D43 rule 1: same model, kg moves independently on a held-out day (kg 1500, heat at its mean 20, true fuel 30.0).
    # Full fit (r = 0.97): 30.0. Fallback (r = 0.99): 26.5, error 3.5 GJ, which the CV on that day alone would show as
    # 3.5 / 30 x 100 = 11.6667 %. Both fits stay status ok.
    full = fit_baseline(*correlated_days(0.97), held=correlated_held(0.97, FREE_KG_DAY))
    fallback = fit_baseline(*correlated_days(0.99), held=correlated_held(0.99, FREE_KG_DAY))
    p_full = predict(full, [1500.0], [20.0])[0]
    p_fallback = predict(fallback, [1500.0], [20.0])[0]
    assert p_full == pytest.approx(30.0, abs=1e-5)
    assert p_fallback == pytest.approx(26.5, abs=1e-6)
    assert p_full - p_fallback == pytest.approx(3.5, abs=1e-4)
    assert field(full, FIT, "fallback") is False and field(fallback, FIT, "fallback") is True
    assert cv_rmse_pct([30.0], [26.5]) == pytest.approx(100.0 * 3.5 / 30.0, abs=1e-9)
    assert num(field(full, FIT, "cv")) < 1.0
    assert num(field(fallback, FIT, "cv")) > num(field(full, FIT, "cv"))
    assert field(fallback, FIT, "status") == "ok" and field(full, FIT, "status") == "ok"


def test_collinear_fallback_still_goes_through_the_cv_gate_and_is_not_refused(mv_present):
    # D43 rule 1: status is "ok or too_noisy by the usual CV rule", never "refused" because of collinearity.
    # One held-out day kg 1900, heat 20: true fuel 5 + 19 + 10 = 34.0; heat-only prediction 26.5; error 7.5;
    # CV = 7.5 / 34 x 100 = 22.0588 % > 20 % -> too_noisy, with the coefficients, the flag and r still filled in.
    fit = fit_baseline(*correlated_days(0.99), held=((1900.0,), (20.0,), (34.0,)))
    assert field(fit, FIT, "status") == "too_noisy"
    assert num(field(fit, FIT, "cv")) == pytest.approx(100.0 * 7.5 / 34.0, abs=1e-3)
    assert field(fit, FIT, "fallback") is True
    assert field(fit, FIT, "corr") == pytest.approx(0.99, abs=1e-9)
    assert tuple(field(fit, FIT, "regressors")) == ("compiled_heat_gj",)
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0))
    assert field(report, REPORT, "status") == "too_noisy"
    assert field(report, REPORT, "total") is None
    # the same free-kg day on the full fit (r = 0.97) predicts 34.0 and passes
    ok_fit = fit_baseline(*correlated_days(0.97), held=((1900.0,), (20.0,), (34.0,)))
    assert field(ok_fit, FIT, "status") == "ok"
    assert num(field(ok_fit, FIT, "cv")) == pytest.approx(0.0, abs=1e-6)


def test_predictions_and_savings_work_with_the_fallback_fit(mv_present):
    # D43 rule 1: "Predictions and savings must work with the fallback". 10 reporting days at heat 20 and varying kg: the heat-only
    # model predicts 26.5 GJ/day whatever the kg; metered 24.0 -> 2.5 GJ/day, sum 25.0, baseline sum 265.0.
    fit = fit_baseline(*correlated_days(0.99), held=correlated_held(0.99))
    assert field(fit, FIT, "fallback") is True
    kg = [1000.0, 1100.0, 1200.0, 1300.0, 1400.0, 1500.0, 1000.0, 1100.0, 1200.0, 1300.0]
    heat = [20.0] * 10
    report = verify(fit, kg, heat, [24.0] * 10)
    assert field(report, REPORT, "status") == "ok"
    assert list(field(report, REPORT, "per_day")) == pytest.approx([2.5] * 10, abs=1e-6)
    assert num(field(report, REPORT, "total")) == pytest.approx(25.0, abs=1e-5)
    assert num(field(report, REPORT, "baseline_total")) == pytest.approx(265.0, abs=1e-5)
    low, total, high = (num(field(report, REPORT, k)) for k in ("low", "total", "high"))
    assert all(math.isfinite(v) for v in (low, total, high)) and low <= total <= high


def test_exact_duplicate_regressors_are_still_handled(mv_present):
    # D43 rule 1 + "the exact-duplicate drop still works": heat = 0.01 kg exactly (r = +1, above 0.98). No singular-matrix failure:
    # status ok, ONE regressor, a collinearity note, the flag set (r = 1 is above the limit), predictions exact on the line
    # fuel = 5 + 0.015 kg = 5 + 1.5 heat: kg 1500 / heat 15 -> 27.5; kg 1000 / heat 10 -> 20.0.
    kg = [(1000.0, 1100.0, 1200.0, 1300.0)[i % 4] for i in range(16)]
    heat = [0.01 * k for k in kg]
    held_kg = (1000.0, 1100.0, 1200.0, 1300.0)
    fit = fit_baseline(kg, heat, [model(k, h) for k, h in zip(kg, heat)],
                       held=(held_kg, tuple(0.01 * k for k in held_kg), tuple(model(k, 0.01 * k) for k in held_kg)))
    assert field(fit, FIT, "status") == "ok"
    assert len(field(fit, FIT, "regressors")) == 1
    assert field(fit, FIT, "fallback") is True
    assert field(fit, FIT, "corr") == pytest.approx(1.0, abs=1e-9)
    assert "collinear" in str(field(fit, FIT, "note")).lower()
    assert predict(fit, [1500.0, 1000.0], [15.0, 10.0]) == pytest.approx((27.5, 20.0), **TOL)
    # D43 says compiled heat only above the limit: kg coefficient 0.0, heat coefficient 1.5, intercept 5.0
    assert tuple(field(fit, FIT, "regressors")) == ("compiled_heat_gj",)
    assert num(field(fit, FIT, "kg_coef")) == 0.0
    assert num(field(fit, FIT, "heat_coef")) == pytest.approx(1.5, abs=1e-6)
    assert num(field(fit, FIT, "intercept")) == pytest.approx(5.0, abs=1e-6)


def test_constant_regressors_leave_the_correlation_undefined_and_no_fallback(mv_present):
    # D43 rule 1: r undefined (a regressor with no variation) -> kg_heat_correlation None, no fallback flag, usual "no variation" note.
    kg = [(1000.0, 1100.0, 1200.0, 1300.0)[i % 4] for i in range(16)]
    heat_vary = [(10.0, 12.0, 14.0)[i % 3] for i in range(16)]
    cases = {
        "heat constant": (kg, [10.0] * 16, [10.0 + 0.01 * k for k in kg], ("kg_fabric",)),
        "kg constant": ([1000.0] * 16, heat_vary, [15.0 + 0.5 * h for h in heat_vary], ("compiled_heat_gj",)),
        "both constant": ([1000.0] * 16, [10.0] * 16, [21.0, 23.0] * 8, ()),
    }
    for name, (k, h, f, regressors) in cases.items():
        held = ((k[0],) * 4, (h[0],) * 4, tuple(f[:4]))
        fit = fit_baseline(k, h, f, held=held)
        assert field(fit, FIT, "status") == "ok", name
        assert field(fit, FIT, "corr") is None, name
        assert field(fit, FIT, "fallback") is False, name
        assert tuple(field(fit, FIT, "regressors")) == regressors, name
        assert "no variation" in str(field(fit, FIT, "note")).lower(), name


def test_nan_days_do_not_enter_the_correlation(mv_present):
    # D43 rule 1: r is taken over the VALID fit days. Two NaN-fuel rows carry kg 5000 / heat 1 (they would wreck r if counted); the
    # reported r is still the designed 0.97 and n_baseline_days is 16.
    kg, heat, fuel = correlated_days(0.97)
    fit = fit_baseline(kg + [5000.0, 5000.0], heat + [1.0, 1.0], fuel + [math.nan, math.nan], held=correlated_held(0.97))
    assert field(fit, FIT, "n_days") == 16
    assert field(fit, FIT, "corr") == pytest.approx(0.97, abs=1e-9)
    assert field(fit, FIT, "fallback") is False


def test_correlation_is_taken_over_the_fit_days_not_the_held_out_days(mv_present):
    # D43 rule 1: the held-out days (here kg moving alone, so r over fit + held-out would differ) do not change the reported r.
    fit = fit_baseline(*correlated_days(0.97), held=correlated_held(0.97, FREE_KG_DAY))
    assert field(fit, FIT, "corr") == pytest.approx(0.97, abs=1e-9)


# ---- the limit is config (invariant 7): explicit mapping, config file, boundary --------------------------------------------------
def test_explicit_correlation_limit_moves_the_trigger(mv_present):
    # config key max_abs_kg_heat_correlation: r = 0.99 is not above 0.995 (no fallback); r = 0.95 is above 0.9 (fallback).
    high = fit_baseline(*correlated_days(0.99), held=correlated_held(0.99), limits=limits_with(max_abs_kg_heat_correlation=0.995))
    assert field(high, FIT, "fallback") is False
    assert tuple(field(high, FIT, "regressors")) == ("kg_fabric", "compiled_heat_gj")
    low = fit_baseline(*correlated_days(0.95), held=correlated_held(0.95), limits=limits_with(max_abs_kg_heat_correlation=0.9))
    assert field(low, FIT, "fallback") is True
    assert tuple(field(low, FIT, "regressors")) == ("compiled_heat_gj",)


def test_correlation_limit_is_read_from_the_config_file(mv_present, tmp_path, monkeypatch):
    # invariant 7: with no explicit limits the trigger comes from config/mv.yaml. Control first: r = 0.9 is below the shipped 0.98.
    days, held = correlated_days(0.9), correlated_held(0.9)
    assert field(fit_baseline(*days, held=held), FIT, "fallback") is False
    use_config_copy(tmp_path, monkeypatch, {"collinearity.max_abs_r": 0.5})
    assert field(fit_baseline(*days, held=held), FIT, "fallback") is True


def test_a_correlation_equal_to_the_limit_does_not_trigger_the_fallback(mv_present):
    # D43: "above 0.98; equal to 0.98 does not trigger". Exact-integer data so r is exactly 0.6 in floating point:
    # kg = 1100 + 100 u, heat = 20 + 3 u + 4 w, u = (-1,-1,1,1), w = (1,-1,1,-1) (sum u w = 0): sxx = 16 x 100^2 = 160000,
    # syy = 16 x (9 + 16) = 400, sxy = 16 x 300 = 4800, r = 4800 / sqrt(160000 x 400) = 4800 / 8000 = 0.6.
    u, w = (-1, -1, 1, 1), (1, -1, 1, -1)
    kg = [1100.0 + 100.0 * u[i % 4] for i in range(16)]
    heat = [20.0 + 3.0 * u[i % 4] + 4.0 * w[i % 4] for i in range(16)]
    fuel = [model(a, b) for a, b in zip(kg, heat)]
    held = (tuple(kg[:4]), tuple(heat[:4]), tuple(fuel[:4]))
    assert pearson(kg, heat) == 0.6
    at_limit = fit_baseline(kg, heat, fuel, held=held, limits=limits_with(max_abs_kg_heat_correlation=0.6))
    assert field(at_limit, FIT, "corr") == pytest.approx(0.6, abs=1e-12)
    assert field(at_limit, FIT, "fallback") is False
    assert tuple(field(at_limit, FIT, "regressors")) == ("kg_fabric", "compiled_heat_gj")
    just_under = fit_baseline(kg, heat, fuel, held=held, limits=limits_with(max_abs_kg_heat_correlation=0.5999))
    assert field(just_under, FIT, "fallback") is True


def test_a_correlation_equal_to_its_own_reported_value_never_triggers(mv_present):
    # Boundary without float hand-arithmetic: read the reported r, make it the limit; "r > limit" is False. A limit a hair
    # below it triggers.
    r = 0.99
    reported = field(fit_baseline(*correlated_days(r), held=correlated_held(r)), FIT, "corr")
    equal = fit_baseline(*correlated_days(r), held=correlated_held(r), limits=limits_with(max_abs_kg_heat_correlation=reported))
    assert field(equal, FIT, "fallback") is False
    below = fit_baseline(*correlated_days(r), held=correlated_held(r),
                         limits=limits_with(max_abs_kg_heat_correlation=reported - 1e-6))
    assert field(below, FIT, "fallback") is True


@settings(deadline=10_000, max_examples=40, suppress_health_check=[HealthCheck.too_slow])
@given(st.floats(min_value=0.3, max_value=0.9999), st.sampled_from([1.0, -1.0]))
def test_property_fallback_flag_is_exactly_abs_r_above_the_limit(mv_present, r_abs, sign):
    # D43 rule 1 (property): away from the boundary the flag equals |r| > 0.98, the fit is never refused for it, the reported r is
    # the designed r, a fallback fit ignores kg (same prediction for any kg) and every prediction is finite.
    assume(abs(r_abs - COLLINEARITY_LIMIT) > 1e-4)
    r = sign * r_abs
    fit = fit_baseline(*correlated_days(r), held=correlated_held(r))
    assert field(fit, FIT, "status") in ("ok", "too_noisy")
    assert field(fit, FIT, "corr") == pytest.approx(r, abs=1e-9)
    assert field(fit, FIT, "fallback") is (r_abs > COLLINEARITY_LIMIT)
    p = predict(fit, [1000.0, 1500.0], [20.0, 20.0])
    assert all(math.isfinite(v) for v in p)
    if r_abs > COLLINEARITY_LIMIT:
        assert p[0] == pytest.approx(p[1], abs=1e-9)
        assert num(field(fit, FIT, "kg_coef")) == 0.0


# =====================================================================================================================
# 13. D43 RULE 2: REPORTING WINDOW  fewer than 7 VALID reporting days -> status "insufficient_data", no savings figure
# =====================================================================================================================
def _report_days(n_rows, nan_rows=()):
    """n_rows reporting days at a 3.0 GJ/day saving against the clean model; metered is NaN on the days in nan_rows."""
    kg, heat = reporting_days(n_rows)
    metered = metered_from_model(kg, heat, 3.0)
    for i in nan_rows:
        metered[i] = math.nan
    return kg, heat, metered


def _assert_no_savings_figure(report, n_valid):
    assert field(report, REPORT, "status") == "insufficient_data"
    assert field(report, REPORT, "total") is None
    assert field(report, REPORT, "low") is None and field(report, REPORT, "high") is None
    assert field(report, REPORT, "baseline_total") is None
    assert tuple(field(report, REPORT, "per_day")) == ()
    assert field(report, REPORT, "n_reporting") == n_valid
    assert field(report, REPORT, "provenance") in PROVENANCES


def test_six_valid_reporting_days_are_insufficient_data(mv_present):
    # D43 rule 2: 6 < 7 -> "insufficient_data", every fuel_saved_* field None/empty, n_reporting_days = 6, reason in plain words.
    kg, heat, metered = _report_days(6)
    report = verify(clean_fit_cached(), kg, heat, metered)
    _assert_no_savings_figure(report, 6)
    reason = str(field(report, REPORT, "reason"))
    assert reason.strip()
    assert "7" in reason and "6" in reason, f"the reason should name the minimum and the count, like the refusals do: {reason!r}"


def test_exactly_seven_valid_reporting_days_are_enough(mv_present):
    # D43 rule 2: 7 valid days -> ok, with the usual figure: 7 x 3.0 = 21.0 GJ.
    kg, heat, metered = _report_days(7)
    report = verify(clean_fit_cached(), kg, heat, metered)
    assert field(report, REPORT, "status") == "ok"
    assert field(report, REPORT, "n_reporting") == 7
    assert field(report, REPORT, "n_dropped") == 0
    assert num(field(report, REPORT, "total")) == pytest.approx(21.0, **TOL)
    assert len(field(report, REPORT, "per_day")) == 7


def test_six_valid_days_with_several_nan_days_are_insufficient_data(mv_present):
    # D43 rule 2: NaN days are dropped, not counted. 10 rows, 4 NaN -> 6 valid -> insufficient_data; n_reporting_days = 6 (the valid
    # count), n_days_dropped = 4.
    kg, heat, metered = _report_days(10, nan_rows=(1, 4, 5, 9))
    report = verify(clean_fit_cached(), kg, heat, metered)
    _assert_no_savings_figure(report, 6)
    assert field(report, REPORT, "n_dropped") == 4


def test_seven_valid_days_among_ten_rows_are_enough(mv_present):
    # D43 rule 2 (converse): 10 rows, 3 NaN -> 7 valid -> ok; total 7 x 3.0 = 21.0; per-day list has the 7 valid days.
    kg, heat, metered = _report_days(10, nan_rows=(0, 5, 6))
    report = verify(clean_fit_cached(), kg, heat, metered)
    assert field(report, REPORT, "status") == "ok"
    assert field(report, REPORT, "n_reporting") == 7
    assert field(report, REPORT, "n_dropped") == 3
    assert num(field(report, REPORT, "total")) == pytest.approx(21.0, **TOL)


def test_a_nan_in_kg_or_heat_also_drops_the_reporting_day(mv_present):
    # D43 rule 2 + A6: a NaN in kg or heat drops the day like a NaN metered value. 8 rows, one NaN kg, one NaN heat -> 6 valid.
    kg, heat, metered = _report_days(8)
    kg[2], heat[5] = math.nan, math.nan
    _assert_no_savings_figure(verify(clean_fit_cached(), kg, heat, metered), 6)


def test_every_reporting_day_nan_is_rejected_or_insufficient(mv_present):
    # D43 rule 2: zero valid days is "nothing to report" (ValueError per the module docstring) or insufficient_data; never a figure.
    kg, heat, _ = _report_days(10)
    out = attempt(lambda: verify(clean_fit_cached(), kg, heat, [math.nan] * 10), report=True)
    assert out.rejected
    if out.value is not None:
        assert field(out.value, REPORT, "status") == "insufficient_data"
        assert field(out.value, REPORT, "total") is None


def test_thirty_valid_days_report_the_full_count(mv_present):
    kg, heat, metered = _report_days(30)
    report = verify(clean_fit_cached(), kg, heat, metered)
    assert field(report, REPORT, "n_reporting") == 30
    assert field(report, REPORT, "n_dropped") == 0


@settings(deadline=10_000, max_examples=60, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(st.booleans(), min_size=1, max_size=20))
def test_property_reporting_status_is_ok_exactly_when_seven_days_are_valid(mv_present, is_nan):
    # D43 rule 2 (property): for any pattern of NaN days, status is "ok" iff the valid count is at least 7; the valid count is
    # n_reporting_days; nothing else changes the verdict; insufficient_data carries no figure.
    kg, heat, metered = _report_days(len(is_nan), nan_rows=[i for i, bad in enumerate(is_nan) if bad])
    n_valid = len(is_nan) - sum(is_nan)
    out = attempt(lambda: verify(clean_fit_cached(), kg, heat, metered), report=True)
    if n_valid == 0:
        assert out.rejected
        return
    if out.value is None:
        pytest.fail(f"verify_savings raised for {n_valid} valid days: {out.text}")
    report = out.value
    assert field(report, REPORT, "n_reporting") == n_valid
    if n_valid >= MIN_REPORTING_DAYS:
        assert field(report, REPORT, "status") == "ok"
        assert num(field(report, REPORT, "total")) == pytest.approx(3.0 * n_valid, abs=1e-6)
    else:
        _assert_no_savings_figure(report, n_valid)


def test_the_reporting_minimum_is_read_from_the_config_file(mv_present, tmp_path, monkeypatch):
    # invariant 7: verify_savings has no `limits=` argument (pydoc), so the override goes through a config copy.
    # Controls first (shipped file: 6 insufficient, 7 ok), then minimum 3 (2 insufficient, 3 ok) and 10 (9 insufficient, 10 ok).
    fit = clean_fit_cached()
    assert field(verify(fit, *_report_days(6)), REPORT, "status") == "insufficient_data"
    assert field(verify(fit, *_report_days(7)), REPORT, "status") == "ok"
    use_config_copy(tmp_path, monkeypatch, {"reporting.min_days": 3})
    assert field(verify(fit, *_report_days(2)), REPORT, "status") == "insufficient_data"
    assert field(verify(fit, *_report_days(3)), REPORT, "status") == "ok"
    assert field(verify(fit, *_report_days(6)), REPORT, "status") == "ok"           # was insufficient under the shipped 7
    use_config_copy(tmp_path, monkeypatch, {"reporting.min_days": 10})
    nine = verify(fit, *_report_days(9))
    assert field(nine, REPORT, "status") == "insufficient_data"
    assert "10" in str(field(nine, REPORT, "reason"))
    assert field(verify(fit, *_report_days(10)), REPORT, "status") == "ok"
    assert field(verify(fit, *_report_days(7)), REPORT, "status") == "insufficient_data"   # was ok under the shipped 7


def test_a_too_noisy_fit_claims_nothing_whatever_the_window_length(mv_present):
    # Combined guard: whichever refusal applies, no savings figure comes out. (Which status wins when BOTH apply is not specified.)
    fit = fit_baseline(*clean_days(16), held=held_out(10.0))
    for n in (3, 30):
        report = verify(fit, *_report_days(n))
        assert field(report, REPORT, "status") != "ok"
        assert field(report, REPORT, "total") is None


def test_a_fit_that_is_too_noisy_or_refused_keeps_its_status_over_a_short_window(mv_present):
    # A8: the baseline is the more basic failure. With 3 reporting days (below 7) the fit's own status must win.
    noisy = fit_baseline(*clean_days(16), held=held_out(10.0))
    assert field(noisy, FIT, "status") == "too_noisy"
    assert field(verify(noisy, *_report_days(3)), REPORT, "status") == "too_noisy"
    refused = fit_baseline(*clean_days(13))
    assert field(refused, FIT, "status") == "refused"
    assert field(verify(refused, *_report_days(3)), REPORT, "status") == "refused"


def test_interval_and_dof_under_the_collinear_fallback(mv_present):
    # Under the fallback the model is fuel = a + c x heat: p = 2, so dof = (16 - 2) + 4 = 18, the covariance has a zero kg row and
    # column, and the half-width follows from the heat-only normal equations. Everything below is computed here, independently
    # of ushma.mv; t(0.95, 18) = 1.7341 from a standard table.
    kg, heat, fuel = correlated_days(0.99)
    hk, hh, hf = correlated_held(0.99)
    fit = fit_baseline(kg, heat, fuel, held=(hk, hh, hf))
    assert field(fit, FIT, "fallback") is True and field(fit, FIT, "status") == "ok"
    n = len(heat)
    xbar, ybar = sum(heat) / n, sum(fuel) / n
    sxx = sum((x - xbar) ** 2 for x in heat)
    slope = sum((x - xbar) * (y - ybar) for x, y in zip(heat, fuel)) / sxx
    icpt = ybar - slope * xbar
    ssr = sum((y - icpt - slope * x) ** 2 for x, y in zip(heat, fuel))
    ssr_held = sum((y - icpt - slope * x) ** 2 for x, y in zip(hh, hf))
    dof = (n - 2) + len(hf)
    assert dof == 18
    s2 = (ssr + ssr_held) / dof
    c00, c02, c22 = s2 * (1.0 / n + xbar ** 2 / sxx), s2 * (-xbar / sxx), s2 / sxx
    assert field(fit, FIT, "dof") == dof
    expected_cov = ((c00, 0.0, c02), (0.0, 0.0, 0.0), (c02, 0.0, c22))
    for row, expected_row in zip(field(fit, FIT, "cov"), expected_cov):
        assert row == pytest.approx(expected_row, rel=1e-9, abs=1e-12)
    rep_kg, rep_heat = reporting_days(10)
    report = verify(fit, rep_kg, rep_heat, [24.0] * 10)
    g0, g2 = 10.0, sum(rep_heat)
    var = s2 * 10 + g0 * g0 * c00 + 2 * g0 * g2 * c02 + g2 * g2 * c22
    half = 1.7341 * math.sqrt(var)
    total = num(field(report, REPORT, "total"))
    assert half > 0.1
    assert num(field(report, REPORT, "high")) - total == pytest.approx(half, rel=1e-3)
    assert total - num(field(report, REPORT, "low")) == pytest.approx(half, rel=1e-3)


# =====================================================================================================================
# 14. D43 RULE 3: TAGGING  the counterfactual is `estimated` even when every input is `measured`
# =====================================================================================================================
@pytest.mark.parametrize("tags, expected", [
    (("measured", "measured", "measured"), "estimated"),         # D43: never `measured`
    (("measured",), "estimated"),
    (("measured", "simulated"), "simulated"),                    # derive_provenance: any simulated -> simulated
    (("simulated", "simulated", "simulated"), "simulated"),
    (("measured", "estimated"), "estimated"),
    (("measured", "assumption"), "estimated"),                   # an assumption among the sources rules out measured
    (("benchmark", "assumption"), "estimated"),                  # ... and benchmark
    (("benchmark", "benchmark", "benchmark"), "estimated"),      # user, 26 Nov: a modelled counterfactual is never `benchmark`
    (("benchmark", "measured"), "estimated"),
    (("simulated", "assumption"), "simulated"),
])
def test_baseline_fit_provenance_follows_d43(mv_present, tags, expected):
    fit = fit_baseline(*clean_days(16), prov=tags)
    assert field(fit, FIT, "provenance") == expected


@pytest.mark.parametrize("fit_tags, report_tags, expected", [
    (("measured",) * 3, ("measured", "measured"), "estimated"),
    (("measured",) * 3, ("simulated", "measured"), "simulated"),     # a simulated reporting input keeps it simulated
    (("simulated",) * 3, ("measured", "measured"), "simulated"),     # never upgraded by the reporting inputs
    (("measured", "assumption"), ("measured", "measured"), "estimated"),
    (("measured",) * 3, ("measured", "assumption"), "estimated"),
    (("benchmark",) * 3, ("benchmark", "benchmark"), "estimated"),
])
def test_savings_report_provenance_follows_d43(mv_present, fit_tags, report_tags, expected):
    fit = fit_baseline(*clean_days(16), prov=fit_tags)
    kg, heat = reporting_days(30)
    report = verify(fit, kg, heat, metered_from_model(kg, heat, 3.0), prov=report_tags)
    assert field(report, REPORT, "status") == "ok"
    assert field(report, REPORT, "provenance") == expected


def test_all_measured_provenance_holds_for_the_insufficient_and_fallback_paths_too(mv_present):
    # D43 rule 3: the tag is not decided by the happy path only. All-measured inputs: a collinear-fallback fit and an
    # insufficient_data report are `estimated` as well, never `measured`.
    fit = fit_baseline(*correlated_days(0.99), held=correlated_held(0.99), prov=("measured",) * 3)
    assert field(fit, FIT, "fallback") is True
    assert field(fit, FIT, "provenance") == "estimated"
    short = verify(fit, *_report_days(3), prov=("measured", "measured"))
    assert field(short, REPORT, "status") == "insufficient_data"
    assert field(short, REPORT, "provenance") == "estimated"
    for tag in ("measured", "benchmark"):                          # refused, too_noisy and insufficient paths alike
        refused = fit_baseline(*clean_days(13), prov=(tag,) * 3)
        assert field(refused, FIT, "provenance") == "estimated"
        noisy = fit_baseline(*clean_days(16), held=held_out(10.0), prov=(tag,) * 3)
        assert field(noisy, FIT, "status") == "too_noisy" and field(noisy, FIT, "provenance") == "estimated"
        report = verify(fit, *_report_days(3), prov=(tag, tag))
        assert field(report, REPORT, "provenance") == "estimated"


# =====================================================================================================================
# 15. D43 RULE 4: AUTOCORRELATION of the baseline-fit residuals, day order
# =====================================================================================================================
# Formula (stated by the user, 24 Nov), e_1..e_n the baseline-fit residuals (fit days, in the order given):
#     r1 = sum_{t=2..n} (e_t - m)(e_{t-1} - m) / sum_{t=1..n} (e_t - m)^2 ,   m = mean(e)   (m = 0 for OLS with an intercept)
# interval_may_be_narrow  <=>  r1 > 0.3 (strictly).  None and False when n < 3 residuals or the variance is zero.
#
# Designs whose OLS residuals are EXACTLY known: a data set whose error pattern is orthogonal to [1, kg, heat] leaves the
# coefficients at (5, 0.01, 0.5) and makes the in-sample residuals equal the planted errors (same trick as `noisy_days`).
#
# (A) noisy_days(d), n = 16: kg/heat cycle the 2x2 cells with period 4; errors +d,+d,+d,+d,-d,-d,-d,-d,+d,... (blocks of 4).
#     Adjacent products: 4 blocks x 3 same-sign pairs = +12 d^2, 3 block boundaries = -3 d^2 -> sum 9 d^2; sum e^2 = 16 d^2;
#     m = 0 (8 plus, 8 minus)   =>   r1 = 9/16 = 0.5625  (> 0.3: warn).
# (B) alternating design: kg cycle (1000,1200,1200,1000), heat cycle (10,10,14,14); kg dev (-,+,+,-) x 100 and heat dev (-,-,+,+) x 2
#     are orthogonal to each other and to the alternating sign (sum (-1)^t kgdev = -100 - 100 + 100 + 100 = 0 per cycle,
#     sum (-1)^t heatdev = -2 + 2 + 2 - 2 = 0), so errors e_t = (-1)^t d are the residuals. All 15 adjacent products are -d^2;
#     sum e^2 = 16 d^2   =>   r1 = -15/16 = -0.9375 (no warning).
# (C) the SAME 16 days of (B) re-ordered so the 8 days with e = +d come first (even t) and the 8 with -d last (odd t): OLS is
#     invariant to row order, so the residual sequence is 8 x (+d) then 8 x (-d): 7 + 7 same-sign pairs, 1 boundary:
#     r1 = (14 - 1) / 16 = 13/16 = 0.8125 (warn).
def alternating_days(delta, order=None):
    cell_kg, cell_heat = (1000.0, 1200.0, 1200.0, 1000.0), (10.0, 10.0, 14.0, 14.0)
    kg = [cell_kg[i % 4] for i in range(16)]
    heat = [cell_heat[i % 4] for i in range(16)]
    fuel = [model(k, h) + ((-1.0) ** i) * delta for i, (k, h) in enumerate(zip(kg, heat))]
    idx = list(range(16)) if order is None else list(order)
    return [kg[i] for i in idx], [heat[i] for i in idx], [fuel[i] for i in idx]


def block_signed_days(signs, delta):
    """noisy_days design (period-4 2x2 cells) with a +/-delta error constant on each aligned block of 4 days; len(signs) blocks.
    Balanced signs (sum 0) keep the errors orthogonal to the constant, so the residuals are exactly delta x sign."""
    cells = [(1000.0, 10.0), (1000.0, 14.0), (1200.0, 10.0), (1200.0, 14.0)]
    n = 4 * len(signs)
    kg = [cells[i % 4][0] for i in range(n)]
    heat = [cells[i % 4][1] for i in range(n)]
    return kg, heat, [model(k, h) + signs[i // 4] * delta for i, (k, h) in enumerate(zip(kg, heat))]


def _narrow_report(fit, n_days=30):
    kg, heat = reporting_days(n_days)
    return verify(fit, kg, heat, metered_from_model(kg, heat, 3.0))


def test_autocorrelation_of_blocked_residuals_is_nine_sixteenths_and_warns(mv_present):
    """D43 rule 4. Formula under test: r1 = sum_{t=2..n} (e_t - m)(e_{t-1} - m) / sum_{t=1..n} (e_t - m)^2, m = mean(e) (m = 0 for OLS with an intercept),
    e = the baseline-fit residuals in day order; interval_may_be_narrow  <=>  r1 > 0.3.
    Case (A): blocks of four equal errors, hand value r1 = 9/16 = 0.5625."""
    # Case (A): r1 = 9/16 = 0.5625 > 0.3.
    report = _narrow_report(fit_baseline(*noisy_days(0.4), held=held_out(0.5)))
    assert field(report, REPORT, "status") == "ok"
    assert field(report, REPORT, "lag1") == pytest.approx(0.5625, abs=1e-6)
    assert field(report, REPORT, "narrow") is True


def test_autocorrelation_of_alternating_residuals_is_strongly_negative_and_does_not_warn(mv_present):
    """D43 rule 4. Formula under test: r1 = sum_{t=2..n} (e_t - m)(e_{t-1} - m) / sum_{t=1..n} (e_t - m)^2, m = mean(e) (m = 0 for OLS with an intercept),
    e = the baseline-fit residuals in day order; interval_may_be_narrow  <=>  r1 > 0.3.
    Case (B): alternating errors, hand value r1 = -15/16 = -0.9375."""
    # Case (B): r1 = -15/16 = -0.9375; negative autocorrelation does not make the interval too narrow.
    fit = fit_baseline(*alternating_days(0.4), held=held_out(0.0))
    assert num(field(fit, FIT, "kg_coef")) == pytest.approx(0.01, abs=1e-8)        # premise: errors orthogonal to the design
    report = _narrow_report(fit)
    assert field(report, REPORT, "lag1") == pytest.approx(-0.9375, abs=1e-6)
    assert field(report, REPORT, "narrow") is False


def test_autocorrelation_is_taken_in_day_order(mv_present):
    """D43 rule 4. Formula under test: r1 = sum_{t=2..n} (e_t - m)(e_{t-1} - m) / sum_{t=1..n} (e_t - m)^2, m = mean(e) (m = 0 for OLS with an intercept),
    e = the baseline-fit residuals in day order; interval_may_be_narrow  <=>  r1 > 0.3.
    Case (C) vs (B): same days, different order, 13/16 vs -15/16."""
    # Case (C) vs (B): the same 16 days, re-ordered. Alternating order -0.9375 (no warning); even days first then odd days gives
    # 13/16 = 0.8125 (warning). OLS does not care about the order, the autocorrelation does.
    even_then_odd = list(range(0, 16, 2)) + list(range(1, 16, 2))
    alternating = _narrow_report(fit_baseline(*alternating_days(0.4), held=held_out(0.0)))
    drifting = _narrow_report(fit_baseline(*alternating_days(0.4, order=even_then_odd), held=held_out(0.0)))
    assert field(alternating, REPORT, "lag1") == pytest.approx(-0.9375, abs=1e-6)
    assert field(drifting, REPORT, "lag1") == pytest.approx(0.8125, abs=1e-6)
    assert field(alternating, REPORT, "narrow") is False
    assert field(drifting, REPORT, "narrow") is True


def test_the_autocorrelation_warning_is_in_the_note_in_plain_words(mv_present):
    # D43 rule 4: when interval_may_be_narrow is True the report's `note` says so; when False it does not.
    warned = _narrow_report(fit_baseline(*noisy_days(0.4), held=held_out(0.5)))
    assert field(warned, REPORT, "narrow") is True
    note = str(field(warned, REPORT, "note")).lower()
    assert "autocorrel" in note or "narrow" in note, f"the note must carry the warning in plain words: {note!r}"
    assert "interval" in note
    quiet = _narrow_report(fit_baseline(*alternating_days(0.4), held=held_out(0.0)))
    quiet_note = str(field(quiet, REPORT, "note") or "").lower()
    assert "autocorrel" not in quiet_note and "too narrow" not in quiet_note


def test_the_interval_is_unchanged_by_the_warning(mv_present):
    # D43 rule 4 is a warning only: the point value and the interval are what A4 gives (no widening). Same data and held-out
    # errors, two residual orders: the sum and the interval are identical, only lag1 and narrow differ.
    even_then_odd = list(range(0, 16, 2)) + list(range(1, 16, 2))
    a = _narrow_report(fit_baseline(*alternating_days(0.4), held=held_out(0.5)))
    b = _narrow_report(fit_baseline(*alternating_days(0.4, order=even_then_odd), held=held_out(0.5)))
    assert field(a, REPORT, "narrow") is False and field(b, REPORT, "narrow") is True
    for key in ("total", "low", "high"):
        assert num(field(a, REPORT, key)) == pytest.approx(num(field(b, REPORT, key)), abs=1e-9)


def test_three_residuals_are_enough_and_use_the_mean(mv_present):
    """D43 rule 4. Formula under test: r1 = sum_{t=2..n} (e_t - m)(e_{t-1} - m) / sum_{t=1..n} (e_t - m)^2, m = mean(e) (m = 0 for OLS with an intercept),
    e = the baseline-fit residuals in day order; interval_may_be_narrow  <=>  r1 > 0.3.
    Three residuals (-2, +2, 0): r1 = -4/8 = -0.5."""
    # Smallest computable case: 3 fit days, both regressors constant (dropped), so OLS = the mean and the residuals are
    # fuel - mean. Fuel (20, 24, 22): mean 22, e = (-2, +2, 0): sum_{t=2..3} e_t e_{t-1} = (2)(-2) + (0)(2) = -4; sum e^2 = 8;
    # r1 = -4 / 8 = -0.5 (no warning). Limits lowered to 3 fit days through an explicit mapping.
    limits = limits_with(min_baseline_days=3)
    fit = fit_baseline([1000.0] * 3, [10.0] * 3, [20.0, 24.0, 22.0], held=((1000.0,), (10.0,), (22.0,)), limits=limits)
    assert field(fit, FIT, "status") == "ok"
    report = _narrow_report(fit, 10)
    assert field(report, REPORT, "status") == "ok"
    assert field(report, REPORT, "lag1") == pytest.approx(-0.5, abs=1e-9)
    assert field(report, REPORT, "narrow") is False


def test_two_residuals_cannot_give_an_autocorrelation(mv_present):
    # D43 rule 4: fewer than 3 residuals -> None and False (not an exception, not a warning).
    fit = fit_baseline([1000.0] * 2, [10.0] * 2, [21.0, 23.0], held=((1000.0,), (10.0,), (22.0,)),
                       limits=limits_with(min_baseline_days=2))
    assert field(fit, FIT, "status") == "ok"
    report = _narrow_report(fit, 10)
    assert field(report, REPORT, "status") == "ok"
    assert field(report, REPORT, "lag1") is None
    assert field(report, REPORT, "narrow") is False


def test_zero_variance_residuals_give_none_and_no_warning(mv_present):
    # D43 rule 4: all residuals exactly zero (constant fuel 20.0, constant regressors dropped, mean = 20.0 exactly) -> variance 0
    # -> None and False; no division by zero, no NaN.
    fit = fit_baseline([1000.0] * 3, [10.0] * 3, [20.0] * 3, held=((1000.0,), (10.0,), (20.0,)),
                       limits=limits_with(min_baseline_days=3))
    assert field(fit, FIT, "status") == "ok"
    report = _narrow_report(fit, 10)
    assert field(report, REPORT, "lag1") is None
    assert field(report, REPORT, "narrow") is False


def test_a_noise_free_baseline_does_not_warn(mv_present):
    # D43 rule 4 and the user's decision of 26 Nov: a perfect fit has residuals of about 1e-15 (rounding), which is "no noise",
    # not an autocorrelated signal. Residual sd at or below 1e-9 x mean fit-day fuel (relative) gives lag1 None and no warning.
    fit = clean_fit_cached()
    assert fit.residual_autocorr_lag1 is None
    report = _narrow_report(fit)
    assert field(report, REPORT, "lag1") is None
    assert field(report, REPORT, "narrow") is False
    assert "autocorrel" not in str(field(report, REPORT, "note") or "").lower()


def test_rounding_noise_residuals_are_not_read_as_autocorrelation(mv_present):
    # The case that matters: uneven kg and heat so the noise-free OLS residuals are NOT exactly zero but about 1e-15 (rounding).
    kg = [1000.0 + 37.3 * ((7 * i) % 16) + 0.1 * i for i in range(16)]
    heat = [11.0 + 0.7 * ((5 * i) % 13) + 0.03 * i for i in range(16)]
    fuel = [model(k, h) for k, h in zip(kg, heat)]
    fit = fit_baseline(kg, heat, fuel)
    assert field(fit, FIT, "status") == "ok"
    residuals = [y - p for y, p in zip(fuel, predict(fit, kg, heat))]
    assert any(e != 0.0 for e in residuals) and max(abs(e) for e in residuals) < 1e-9     # the premise: rounding noise only
    assert fit.residual_autocorr_lag1 is None
    report = _narrow_report(fit)
    assert report.residual_autocorr_lag1 is None and report.interval_may_be_narrow is False


@pytest.mark.parametrize("delta_gj", [1e-4, 0.2], ids=["tiny-but-real", "about-1pct"])
def test_small_real_noise_still_gives_an_autocorrelation(mv_present, delta_gj):
    # The tolerance must only swallow rounding noise: the blocked design (r1 = 9/16) with a real error of 1e-4 GJ (about 5e-6
    # of the daily fuel) or 0.2 GJ (about 1 %) still reports r1 and warns.
    fit = fit_baseline(*block_signed_days((1, -1, 1, -1), delta_gj))
    assert fit.residual_autocorr_lag1 == pytest.approx(9.0 / 16.0, abs=1e-6)
    assert field(_narrow_report(fit), REPORT, "narrow") is True


@settings(deadline=10_000, max_examples=40, suppress_health_check=[HealthCheck.too_slow])
@given(st.integers(min_value=2, max_value=5).flatmap(lambda h: st.permutations([1.0] * h + [-1.0] * h)),
       st.floats(min_value=0.05, max_value=2.0))
def test_property_lag1_matches_the_stated_formula_and_is_scale_free(mv_present, signs, delta):
    """D43 rule 4. Formula under test: r1 = sum_{t=2..n} (e_t - m)(e_{t-1} - m) / sum_{t=1..n} (e_t - m)^2, m = mean(e) (m = 0 for OLS with an intercept),
    e = the baseline-fit residuals in day order; interval_may_be_narrow  <=>  r1 > 0.3.
    Property: balanced block signs, r1 = (3B + sum s_b s_{b+1}) / (4B), independent of the error size."""
    # D43 rule 4 (property): for any balanced +/-1 block pattern (h plus, h minus, 4 days per block, h >= 2 -> n >= 16 fit days),
    # the residuals are delta x sign repeated 4 times, m = 0, so by the stated formula
    #     r1 = (3 B + sum_b s_b s_{b+1}) / (4 B)       (B blocks: 3 same-block pairs per block + one pair per boundary)
    # independent of delta; the warning flag is r1 > 0.3.
    signs = list(signs)
    blocks = len(signs)
    expected = (3.0 * blocks + sum(a * b for a, b in zip(signs, signs[1:]))) / (4.0 * blocks)
    assume(abs(expected - AUTOCORR_WARN_LAG1) > 1e-6)
    fit = fit_baseline(*block_signed_days(signs, delta), held=held_out(0.5 * delta))
    report = _narrow_report(fit)
    assert field(report, REPORT, "lag1") == pytest.approx(expected, abs=1e-6)
    assert field(report, REPORT, "narrow") is (expected > AUTOCORR_WARN_LAG1)
    assert -1.0 <= field(report, REPORT, "lag1") <= 1.0


def test_the_warning_level_is_strict_and_read_from_the_config_file(mv_present, tmp_path, monkeypatch):
    """D43 rule 4. Formula under test: r1 = sum_{t=2..n} (e_t - m)(e_{t-1} - m) / sum_{t=1..n} (e_t - m)^2, m = mean(e) (m = 0 for OLS with an intercept),
    e = the baseline-fit residuals in day order; interval_may_be_narrow  <=>  r1 > 0.3.
    The level (config autocorrelation.warn_above_lag1) is strict: r1 equal to it does not warn."""
    # D43 rule 4: "equal does not warn" and the level is config (autocorrelation.warn_above_lag1). Read r1 (0.5625) from the
    # report, make it the level: r1 > r1 is False. A hair below warns; a hair above does not; the shipped 0.3 warns.
    fit = fit_baseline(*noisy_days(0.4), held=held_out(0.5))
    shipped = _narrow_report(fit)
    r1 = field(shipped, REPORT, "lag1")
    assert r1 == pytest.approx(0.5625, abs=1e-6) and field(shipped, REPORT, "narrow") is True
    use_config_copy(tmp_path, monkeypatch, {"autocorrelation.warn_above_lag1": r1})
    assert field(_narrow_report(fit), REPORT, "narrow") is False                      # equal: no warning
    use_config_copy(tmp_path, monkeypatch, {"autocorrelation.warn_above_lag1": r1 - 1e-6})
    assert field(_narrow_report(fit), REPORT, "narrow") is True
    use_config_copy(tmp_path, monkeypatch, {"autocorrelation.warn_above_lag1": 0.9})
    assert field(_narrow_report(fit), REPORT, "narrow") is False
