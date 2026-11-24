"""M&V: production-normalised fuel baseline, verified savings and the CV(RMSE) gate (SPEC §10; PLAN row 6f).

SPEC §10 gives three lines and this module implements exactly them:

    baseline:  fuel_gj_per_day = a + b * kg_fabric + c * compiled_heat_gj + e          (>= 14 baseline days)
    savings_t = baseline_pred_t - metered_t ;  report sum(savings_t) with a 90 % prediction interval
    quality:   CV(RMSE) <= 20 % on held-out baseline days before claiming savings

The 20 % limit and the 14-day minimum are config (config/mv.yaml, ushma.config.load_mv_limits), both tagged `assumption`.
Pure Python: no numpy. Fuel only (GJ): SPEC §10 has no electricity or rupee rule, so none is computed (invariant 2).

Failure convention. Malformed input (unequal lengths, negative or infinite values, nothing to report) raises ValueError in
plain words. Input that is well formed but cannot support a claim returns status != "ok" with a reason: "refused" (too few
valid days, no held-out days, ...) or "too_noisy" (CV(RMSE) above the limit). A refused or too-noisy result carries no
savings figure. No function returns NaN or inf.

ASSUMPTIONS where SPEC §10 is silent (each is a convention of this module, not a citation):
  A1  CV(RMSE) = sqrt( sum(residual^2) / (n - p) ) / mean(metered fuel) * 100, on the held-out days, with p the number of
      fitted coefficients (3, or fewer after a regressor is dropped). The bare primitive `cv_rmse_pct` defaults to p = 0
      (divisor n). The divisor question is a SPEC GAP; the choice is made in one place (the `n_coefficients` argument).
  A2  The fit uses ordinary least squares on the valid baseline days. A day with NaN in any of the three series is dropped
      and does not count toward the minimum. The minimum counts FIT days only; the held-out days are extra (SPEC GAP).
  A3  A regressor with no variation across the fit days (constant, so collinear with the intercept) is dropped. If kg and
      compiled heat are collinear (|r| within 1e-9 of 1; a numerical guard, not a physical limit) only kg_fabric is kept.
      A dropped regressor has coefficient 0.0 and the fit carries a note ("collinear" or "no variation").
  A4  Prediction interval of the summed savings, N reporting days, at level 90 % (the SPEC §10 figure):
          var = s^2 * N  +  g' C g ,   g = (N, sum kg_t, sum heat_t),   half-width = t(0.95, dof) * sqrt(var)
      s^2 = (SSR_fit + SSR_heldout) / (dof)   pooled, dof = (n_fit - p) + n_heldout;   C = s^2 (X'X)^-1 is the parameter
      covariance. The first term is the metered-day noise, the second the baseline's parameter error, shared by all N days.
      Metered noise is assumed to have the same variance as the baseline noise. t is the Student-t quantile, computed here.
  A5  Provenance of every output = types.derive_provenance(input tags + the fit's tag): simulated inputs stay `simulated`.
  A6  For savings, a reporting day with NaN in kg, heat or metered fuel is dropped and counted in `n_days_dropped`.
"""
from __future__ import annotations

import math
from typing import Mapping, Sequence

from ushma import config
from ushma.types import BaselineFit, SavingsReport, Valued, derive_provenance

KG_NAME = "kg_fabric"
HEAT_NAME = "compiled_heat_gj"
_PI_LEVEL = 0.90                  # SPEC §10 "90% prediction interval"
_COLLINEAR_TOL = 1e-9             # numerical guard (A3): 1 - |r| below this means the two regressors are the same line
_FLAT_TOL = 1e-9                  # relative sd below which a regressor is constant (A3)


# ------------------------------------------------------------------------------------------------ input checks
def _clean(name: str, values: Sequence[float]) -> tuple[float, ...]:
    """Floats of `values`; ValueError on a non-number, an infinite value or a negative value. NaN is allowed (a gap)."""
    out: list[float] = []
    for i, v in enumerate(values):
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{name}[{i}] is not a number: {v!r}") from None
        if math.isinf(x):
            raise ValueError(f"{name}[{i}] is infinite; an infinite reading cannot enter a regression")
        if x < 0:
            raise ValueError(f"{name}[{i}] = {x} is negative; kg, GJ of heat and GJ of fuel cannot be below zero")
        out.append(x)
    return tuple(out)


def _same_length(**series: Sequence[float]) -> int:
    lengths = {k: len(v) for k, v in series.items()}
    if len(set(lengths.values())) > 1:
        raise ValueError("series must have one value per day, but the lengths differ: "
                         + ", ".join(f"{k} has {n}" for k, n in lengths.items()))
    return next(iter(lengths.values()))


def _drop_nan(*cols: tuple[float, ...]) -> tuple[list[float], ...]:
    keep = [i for i in range(len(cols[0])) if not any(math.isnan(c[i]) for c in cols)]
    return tuple([c[i] for i in keep] for c in cols)


def _limits(limits: Mapping[str, Valued] | None) -> tuple[float, int]:
    lim = config.load_mv_limits() if limits is None else limits
    return lim["cv_rmse_max_pct"].value, int(lim["min_baseline_days"].value)


# ------------------------------------------------------------------------------------------------ small linear algebra
def _mean(xs: Sequence[float]) -> float:
    return math.fsum(xs) / len(xs)


def _invert(m: list[list[float]]) -> list[list[float]]:
    """Gauss-Jordan inverse with partial pivoting for the tiny (<= 2x2) normal-equation blocks."""
    n = len(m)
    a = [list(row) + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(m)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(a[r][c]))
        if abs(a[p][c]) < 1e-12:
            raise ValueError("the regressors are linearly dependent")
        a[c], a[p] = a[p], a[c]
        piv = a[c][c]
        a[c] = [v / piv for v in a[c]]
        for r in range(n):
            if r != c:
                f = a[r][c]
                a[r] = [v - f * w for v, w in zip(a[r], a[c])]
    return [row[n:] for row in a[:n]]


# ------------------------------------------------------------------------------------------------ Student t quantile
def _betacf(a: float, b: float, x: float) -> float:
    tiny = 1e-300
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1.0)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 1000):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((a - 1.0 + m2) * (a + m2)), -(a + m) * (a + b + m) * x / ((a + m2) * (a + 1.0 + m2))):
            d = 1.0 + aa * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + aa / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1.0) < 1e-15:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta function I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _t_two_sided_quantile(level: float, dof: float) -> float:
    """t such that P(|T| <= t) = level for Student's t with `dof` degrees of freedom (bisection on the exact CDF)."""
    tail = 1.0 - level
    lo, hi = 0.0, 1.0
    while _betainc(dof / 2.0, 0.5, dof / (dof + hi * hi)) > tail:     # P(|T| > hi)
        hi *= 2.0
        if hi > 1e12:
            break
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if _betainc(dof / 2.0, 0.5, dof / (dof + mid * mid)) > tail:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# ------------------------------------------------------------------------------------------------ CV(RMSE) gate
def cv_rmse_pct(actual: Sequence[float], predicted: Sequence[float], n_coefficients: int = 0) -> float:
    """CV(RMSE) in percent (SPEC §10 quality line; assumption A1).

        CV(RMSE) = sqrt( sum_i (actual_i - predicted_i)^2 / (n - p) ) / mean(actual) * 100

    actual, predicted: metered and predicted fuel on the held-out days, GJ/day. p = n_coefficients (default 0, divisor n).
    Dimensionless, so GJ or MJ gives the same value. ValueError for empty or unequal input, non-finite values, n <= p, or a
    mean of the actual values that is not positive (the ratio has no meaning).
    """
    if len(actual) != len(predicted):
        raise ValueError(f"actual has {len(actual)} days but predicted has {len(predicted)}")
    n = len(actual)
    if n == 0:
        raise ValueError("no held-out days: CV(RMSE) needs at least one")
    a = [float(v) for v in actual]
    p = [float(v) for v in predicted]
    if not all(math.isfinite(v) for v in a + p):
        raise ValueError("held-out values must be finite numbers")
    if n_coefficients < 0 or n <= n_coefficients:
        raise ValueError(f"CV(RMSE) with {n_coefficients} fitted coefficients needs more than {n_coefficients} days, got {n}")
    mean_actual = _mean(a)
    if mean_actual <= 0:
        raise ValueError("the mean metered fuel is not positive, so CV(RMSE) has no meaning")
    rmse = math.sqrt(math.fsum((x - y) ** 2 for x, y in zip(a, p)) / (n - n_coefficients))
    return 100.0 * rmse / mean_actual


def baseline_quality_ok(cv_rmse_pct: float, limits: Mapping[str, Valued] | None = None) -> bool:
    """SPEC §10 quality line: True when CV(RMSE) <= the limit (config/mv.yaml, 20 %). Exactly at the limit passes.

    cv_rmse_pct: percent (dimensionless ratio x 100). A NaN is never ok.
    """
    limit_pct, _ = _limits(limits)
    return cv_rmse_pct <= limit_pct


# ------------------------------------------------------------------------------------------------ baseline
def _refused(n_days: int, reason: str, prov: str, n_held: int = 0) -> BaselineFit:
    return BaselineFit(status="refused", reason=reason, n_baseline_days=n_days, intercept_gj_per_day=None,
                       kg_coef_gj_per_kg=None, heat_coef_gj_per_gj=None, regressors=(), cv_rmse_pct=None, note=None,
                       provenance=prov, n_heldout_days=n_held)  # type: ignore[arg-type]


def _ols(kg: list[float], heat: list[float], fuel: list[float]):
    """OLS of fuel on [1, kg, heat] via centred and scaled regressors. Returns
    (intercept, kg coef, heat coef, kept names, note, unit covariance 3x3 in original units, n coefficients)."""
    n = len(fuel)
    ybar = _mean(fuel)
    stats = {}
    for name, col in ((KG_NAME, kg), (HEAT_NAME, heat)):
        m = _mean(col)
        sd = math.sqrt(_mean([(v - m) ** 2 for v in col]))
        stats[name] = (m, sd, col)
    kept: list[str] = []
    notes: list[str] = []
    for name in (KG_NAME, HEAT_NAME):
        m, sd, _ = stats[name]
        if sd <= _FLAT_TOL * abs(m):
            notes.append(f"{name} has no variation across the baseline days (constant, collinear with the intercept) "
                         f"and was dropped")
        else:
            kept.append(name)
    z = {name: [(v - stats[name][0]) / stats[name][1] for v in stats[name][2]] for name in kept}
    if len(kept) == 2:
        r = math.fsum(a * b for a, b in zip(z[KG_NAME], z[HEAT_NAME])) / n
        if 1.0 - abs(r) < _COLLINEAR_TOL:
            notes.append(f"{KG_NAME} and {HEAT_NAME} are collinear (|r| = {abs(r):.9f}); fitted on {KG_NAME} alone")
            kept = [KG_NAME]
    k = len(kept)
    r_inv = _invert([[math.fsum(a * b for a, b in zip(z[ni], z[nj])) for nj in kept] for ni in kept]) if k else []
    dy = [v - ybar for v in fuel]
    zy = [math.fsum(a * b for a, b in zip(z[name], dy)) for name in kept]
    gamma = [math.fsum(r_inv[i][j] * zy[j] for j in range(k)) for i in range(k)]
    slope = {name: gamma[i] / stats[name][1] for i, name in enumerate(kept)}
    intercept = ybar - math.fsum(slope[name] * stats[name][0] for name in kept)
    # covariance per unit residual variance: C_orig = T blockdiag(1/n, R^-1) T', T maps (gamma0, gamma_j) -> (a, b_j)
    t = [[0.0] * (k + 1) for _ in range(k + 1)]
    t[0][0] = 1.0
    for i, name in enumerate(kept):
        t[0][i + 1] = -stats[name][0] / stats[name][1]
        t[i + 1][i + 1] = 1.0 / stats[name][1]
    cz = [[0.0] * (k + 1) for _ in range(k + 1)]
    cz[0][0] = 1.0 / n
    for i in range(k):
        for j in range(k):
            cz[i + 1][j + 1] = r_inv[i][j]
    tc = [[math.fsum(t[i][m] * cz[m][j] for m in range(k + 1)) for j in range(k + 1)] for i in range(k + 1)]
    c_small = [[math.fsum(tc[i][m] * t[j][m] for m in range(k + 1)) for j in range(k + 1)] for i in range(k + 1)]
    index = {KG_NAME: 1, HEAT_NAME: 2}
    pos = [0] + [index[name] for name in kept]
    c_full = [[0.0] * 3 for _ in range(3)]
    for i, pi in enumerate(pos):
        for j, pj in enumerate(pos):
            c_full[pi][pj] = c_small[i][j]
    return (intercept, slope.get(KG_NAME, 0.0), slope.get(HEAT_NAME, 0.0), tuple(kept), "; ".join(notes) or None,
            c_full, k + 1)


def fit_baseline(kg_fabric: Sequence[float], compiled_heat_gj: Sequence[float], fuel_gj_per_day: Sequence[float], *,
                 heldout_kg_fabric: Sequence[float], heldout_compiled_heat_gj: Sequence[float],
                 heldout_fuel_gj_per_day: Sequence[float], input_provenances: Sequence[str],
                 limits: Mapping[str, Valued] | None = None) -> BaselineFit:
    """Fit the SPEC §10 baseline and gate it on CV(RMSE) (SPEC §10 lines 1 and 3; PLAN row 6f).

        fuel_gj_per_day = a + b * kg_fabric + c * compiled_heat_gj + e          (OLS on the fit days, assumptions A2, A3)
        CV(RMSE) = sqrt( sum(res^2) / (n_heldout - p) ) / mean(held-out fuel) * 100     (held-out days, assumption A1)

    Units: kg_fabric kg/day, compiled_heat_gj GJ/day, fuel GJ/day -> a in GJ/day, b in GJ/kg, c in GJ/GJ, CV in percent.
    The fit days and the held-out days are separate series. Valid fit days (no NaN) must reach the config minimum (14);
    fewer is a refusal whose reason states the number. CV(RMSE) above the config limit (20 %) gives status "too_noisy",
    reason "baseline too noisy to claim savings ...", with the coefficients and the CV still filled in.
    input_provenances: tags of the input series; the output tag is types.derive_provenance(...) (A5).
    Raises ValueError for unequal lengths, negative or infinite values, or no provenance tags.
    """
    prov = derive_provenance(input_provenances)
    _same_length(kg_fabric=kg_fabric, compiled_heat_gj=compiled_heat_gj, fuel_gj_per_day=fuel_gj_per_day)
    _same_length(heldout_kg_fabric=heldout_kg_fabric, heldout_compiled_heat_gj=heldout_compiled_heat_gj,
                 heldout_fuel_gj_per_day=heldout_fuel_gj_per_day)
    kg, heat, fuel = _drop_nan(_clean("kg_fabric", kg_fabric), _clean("compiled_heat_gj", compiled_heat_gj),
                               _clean("fuel_gj_per_day", fuel_gj_per_day))
    hkg, hheat, hfuel = _drop_nan(_clean("heldout_kg_fabric", heldout_kg_fabric),
                                  _clean("heldout_compiled_heat_gj", heldout_compiled_heat_gj),
                                  _clean("heldout_fuel_gj_per_day", heldout_fuel_gj_per_day))
    limit_pct, min_days = _limits(limits)
    n, n_held = len(fuel), len(hfuel)

    if n < min_days:
        return _refused(n, f"{n} valid baseline days; at least {min_days} are needed to fit the baseline "
                           f"(days with a missing value do not count)", prov, n_held)
    if n_held == 0:
        return _refused(n, "no valid held-out baseline days, so CV(RMSE) cannot be checked", prov, n_held)

    intercept, b_kg, b_heat, kept, note, c_unit, p = _ols(kg, heat, fuel)
    if n <= p:
        return _refused(n, f"{n} baseline days cannot fit {p} coefficients", prov, n_held)
    if n_held <= p:
        return _refused(n, f"{n_held} valid held-out days; more than {p} (the fitted coefficients) are needed "
                           f"to compute CV(RMSE)", prov, n_held)
    if _mean(hfuel) <= 0:
        return _refused(n, "the mean metered fuel on the held-out days is zero, so CV(RMSE) has no meaning", prov, n_held)

    def predict_one(k_: float, h_: float) -> float:
        return intercept + b_kg * k_ + b_heat * h_

    ssr_fit = math.fsum((y - predict_one(k_, h_)) ** 2 for k_, h_, y in zip(kg, heat, fuel))
    held_pred = [predict_one(k_, h_) for k_, h_ in zip(hkg, hheat)]
    ssr_held = math.fsum((y - q) ** 2 for y, q in zip(hfuel, held_pred))
    dof = (n - p) + n_held
    var = (ssr_fit + ssr_held) / dof
    cov = tuple(tuple(var * v for v in row) for row in c_unit)
    cv = cv_rmse_pct(hfuel, held_pred, n_coefficients=p)
    ok = baseline_quality_ok(cv, limits)
    return BaselineFit(
        status="ok" if ok else "too_noisy",
        reason=None if ok else (f"baseline too noisy to claim savings: CV(RMSE) {cv:.1f} % on held-out days is above "
                                f"the {limit_pct:g} % limit"),
        n_baseline_days=n, intercept_gj_per_day=intercept, kg_coef_gj_per_kg=b_kg, heat_coef_gj_per_gj=b_heat,
        regressors=kept, cv_rmse_pct=cv, note=note, provenance=prov, n_heldout_days=n_held,
        residual_sd_gj_per_day=math.sqrt(var), residual_dof=dof, coef_cov_gj2=cov)


def predict_baseline_gj_per_day(fit: BaselineFit, kg_fabric: Sequence[float],
                                compiled_heat_gj: Sequence[float]) -> tuple[float, ...]:
    """Baseline fuel per day (SPEC §10): baseline_pred_t = a + b * kg_fabric_t + c * compiled_heat_gj_t.

    Units: kg/day and GJ/day in, GJ/day out. A day with kg = 0 and heat = 0 predicts the intercept a.
    ValueError for a fit that was refused (no coefficients), unequal lengths, or negative / infinite / NaN inputs.
    """
    if fit.intercept_gj_per_day is None or fit.kg_coef_gj_per_kg is None or fit.heat_coef_gj_per_gj is None:
        raise ValueError(f"this baseline fit was refused and has no coefficients: {fit.reason}")
    _same_length(kg_fabric=kg_fabric, compiled_heat_gj=compiled_heat_gj)
    kg = _clean("kg_fabric", kg_fabric)
    heat = _clean("compiled_heat_gj", compiled_heat_gj)
    if any(math.isnan(v) for v in kg + heat):
        raise ValueError("kg_fabric and compiled_heat_gj must not contain NaN")
    return tuple(fit.intercept_gj_per_day + fit.kg_coef_gj_per_kg * k + fit.heat_coef_gj_per_gj * h
                 for k, h in zip(kg, heat))


# ------------------------------------------------------------------------------------------------ savings
def verify_savings(fit: BaselineFit, kg_fabric: Sequence[float], compiled_heat_gj: Sequence[float],
                   metered_fuel_gj_per_day: Sequence[float], *, input_provenances: Sequence[str]) -> SavingsReport:
    """Verified fuel savings over the reporting period (SPEC §10 line 2; assumption A4 for the interval).

        savings_t = baseline_pred_t - metered_t ,  baseline_pred_t = a + b * kg_fabric_t + c * compiled_heat_gj_t
        fuel_saved_gj = sum_t savings_t        interval = fuel_saved_gj +/- t(0.95, dof) * sqrt(s^2 N + g' C g)

    Units: GJ/day per day, GJ for the sum and the interval. Negative savings stay negative (never clamped).
    A fit that is refused or too noisy gives status != "ok" and no savings figure (PLAN row 6f). The tag is
    derive_provenance(input_provenances + the fit's tag) (A5); the interval is always returned with the point value.
    ValueError for unequal lengths, no reporting days, or negative / infinite values; NaN days are dropped (A6).
    """
    prov = derive_provenance([*input_provenances, fit.provenance])
    _same_length(kg_fabric=kg_fabric, compiled_heat_gj=compiled_heat_gj, metered_fuel_gj_per_day=metered_fuel_gj_per_day)
    if len(metered_fuel_gj_per_day) == 0:
        raise ValueError("no reporting days: there is nothing to sum")
    raw = (_clean("kg_fabric", kg_fabric), _clean("compiled_heat_gj", compiled_heat_gj),
           _clean("metered_fuel_gj_per_day", metered_fuel_gj_per_day))
    kg, heat, metered = _drop_nan(*raw)
    dropped = len(raw[0]) - len(kg)
    note = f"{dropped} reporting day(s) with a missing value were left out of the sum" if dropped else None

    def none_report(status, reason) -> SavingsReport:
        return SavingsReport(status=status, reason=reason, fuel_saved_gj=None, fuel_saved_gj_per_day=(),
                             fuel_saved_low_gj=None, fuel_saved_high_gj=None, baseline_gj=None, provenance=prov,
                             n_reporting_days=len(kg), n_days_dropped=dropped, note=note)

    if fit.status != "ok" or fit.intercept_gj_per_day is None:
        return none_report(fit.status if fit.status != "ok" else "refused", fit.reason or "the baseline fit was refused")
    if not kg:
        return none_report("refused", "every reporting day has a missing value, so there is nothing to sum")

    baseline = predict_baseline_gj_per_day(fit, kg, heat)
    per_day = tuple(b - m for b, m in zip(baseline, metered))
    total = math.fsum(per_day)
    n_days = len(per_day)
    g = (float(n_days), math.fsum(kg), math.fsum(heat))
    param_var = math.fsum(g[i] * fit.coef_cov_gj2[i][j] * g[j] for i in range(3) for j in range(3))
    sd = fit.residual_sd_gj_per_day or 0.0
    var = max(0.0, sd * sd * n_days + param_var)
    half = _t_two_sided_quantile(_PI_LEVEL, fit.residual_dof) * math.sqrt(var)
    return SavingsReport(status="ok", reason=None, fuel_saved_gj=total, fuel_saved_gj_per_day=per_day,
                         fuel_saved_low_gj=total - half, fuel_saved_high_gj=total + half,
                         baseline_gj=math.fsum(baseline), provenance=prov, n_reporting_days=n_days,
                         n_days_dropped=dropped, note=note)
