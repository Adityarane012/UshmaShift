"""config/mv.yaml, config.load_mv_limits and their use by ushma.mv (SPEC §10 limits; invariants 5 and 7).

Written from the loader's docstring, the comments in config/mv.yaml and the ushma.mv docstrings, not from any function body.
Rejection tests load a modified COPY of the file through $USHMA_CONFIG_DIR (config.config_dir), the pattern of
test_detector_config.py. Every rejection test has a positive control (the unmodified copy loads, a valid change is seen) so
`pytest.raises(ValueError)` cannot pass for an unrelated reason or from a cached load.

Contract assumed beyond the docstrings (listed in the report):
  * load_mv_limits() returns five Valued (D43, 24 Nov): cv_rmse_max_pct, min_baseline_days, max_abs_kg_heat_correlation,
    min_reporting_days, autocorr_warn_above_lag1; a bad value is a ValueError whose message names the offending key (YAML name
    such as `max_abs_r` / `min_days` / `warn_above_lag1` or the dict name, so the match accepts either).
  * ushma.mv reads config/mv.yaml on every call that gets no `limits=` (no caching), so a changed $USHMA_CONFIG_DIR is seen.
  * fit_baseline(..., limits=Mapping[str, Valued]) overrides the file; baseline_quality_ok(cv, limits=...) likewise.
Tests marked "divisor" depend on the main-session decision that held-out CV(RMSE) uses divisor n_heldout (not n - p).
"""
import copy
import math
from pathlib import Path

import pytest
import yaml

from ushma import config, mv
from ushma.types import PROVENANCES, Valued

MV_YAML = Path(__file__).resolve().parents[2] / "config" / "mv.yaml"

# (yaml section, yaml key, loader dict key, regex that the error message must match)
CV_KEY = ("cv_rmse", "max_pct", "cv_rmse_max_pct", "max_pct")
DAYS_KEY = ("baseline", "min_days", "min_baseline_days", "min_days|min_baseline_days")
REPORTING_KEY = ("reporting", "min_days", "min_reporting_days", "min_days|min_reporting_days")
CORR_KEY = ("collinearity", "max_abs_r", "max_abs_kg_heat_correlation", "max_abs_r|max_abs_kg_heat_correlation")
AUTOCORR_KEY = ("autocorrelation", "warn_above_lag1", "autocorr_warn_above_lag1", "warn_above_lag1|autocorr_warn_above_lag1")
ALL_KEYS = [CV_KEY, DAYS_KEY, REPORTING_KEY, CORR_KEY, AUTOCORR_KEY]
_ID = lambda k: f"{k[0]}.{k[1]}"      # noqa: E731


def _file() -> dict:
    return yaml.safe_load(MV_YAML.read_text(encoding="utf-8"))


def _write(tmp_path, monkeypatch, mutate=None) -> None:
    data = copy.deepcopy(_file())
    if mutate is not None:
        mutate(data)
    (tmp_path / "mv.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))


def _load_modified(tmp_path, monkeypatch, mutate=None):
    _write(tmp_path, monkeypatch, mutate)
    return config.load_mv_limits()


def _set(key, value):
    section, name = key[0], key[1]

    def mutate(data):
        data[section][name]["value"] = value
    return mutate


# ---------------------------------------------------------------------------------------------------- test data (inputs only)
KG_HEAT_PERIOD = ((1000.0, 1100.0, 1200.0, 1300.0), (10.0, 12.0, 14.0))
HELD_KG = (1000.0, 1000.0, 1200.0, 1200.0)
HELD_HEAT = (10.0, 14.0, 10.0, 14.0)


def _model(kg, heat):
    """Synthetic test data, hand check: kg 1000, heat 10 -> 5 + 10 + 5 = 20.0 GJ."""
    return 5.0 + 0.01 * kg + 0.5 * heat


def _days(n):
    kg = [KG_HEAT_PERIOD[0][i % 4] for i in range(n)]
    heat = [KG_HEAT_PERIOD[1][i % 3] for i in range(n)]
    return kg, heat, [_model(k, h) for k, h in zip(kg, heat)]


def _held(e_gj):
    """Four held-out days: model + e, -e, +e, -e. Metered mean 22.0, so CV is |e| / 22 x 100 with divisor n_heldout."""
    sign = (1.0, -1.0, 1.0, -1.0)
    return HELD_KG, HELD_HEAT, tuple(_model(k, h) + s * e_gj for k, h, s in zip(HELD_KG, HELD_HEAT, sign))


def _fit(n_fit_days, e_gj=0.0, **kw):
    kg, heat, fuel = _days(n_fit_days)
    hk, hh, hf = _held(e_gj)
    return mv.fit_baseline(kg, heat, fuel, heldout_kg_fabric=hk, heldout_compiled_heat_gj=hh, heldout_fuel_gj_per_day=hf,
                           input_provenances=("simulated",), **kw)


_SHIPPED_LIMITS = config.load_mv_limits()      # read once, before any test points $USHMA_CONFIG_DIR elsewhere


def _limits(cv_pct, days):
    """All five limits (D43): the two under test replaced, the other three as shipped. A mapping with only two keys is not a
    complete limits mapping any more (load_mv_limits returns five)."""
    return dict(_SHIPPED_LIMITS, cv_rmse_max_pct=Valued(cv_pct, "%", "assumption"),
                min_baseline_days=Valued(days, "days", "assumption"))


# ---------------------------------------------------------------------------- the file itself
def test_mv_yaml_has_both_limits_with_the_spec_values():
    # SPEC §10: "CV(RMSE) <= 20 %" and ">= 14 baseline days".
    data = _file()
    assert data["cv_rmse"]["max_pct"]["value"] == 20
    assert data["baseline"]["min_days"]["value"] == 14


def test_mv_yaml_has_the_three_d43_limits_with_the_user_values():
    # D43 (user, 24 Nov): 7 valid reporting days, |r| 0.98 for the collinearity fall-back, lag-1 autocorrelation 0.3 for the warning.
    data = _file()
    assert data["reporting"]["min_days"]["value"] == 7
    assert data["collinearity"]["max_abs_r"]["value"] == 0.98
    assert data["autocorrelation"]["warn_above_lag1"]["value"] == 0.3


def test_every_number_in_mv_yaml_is_tagged_assumption():
    # invariant 5; the file's top-level `provenance: assumption` is a default, each number is tagged on its own
    data = _file()
    assert data["provenance"] in PROVENANCES
    count = 0
    for section, body in data.items():
        if section == "provenance":
            continue
        for key, entry in body.items():
            assert isinstance(entry, dict), f"{section}.{key} is a bare value, not a tagged one"
            assert isinstance(entry["value"], (int, float)) and not isinstance(entry["value"], bool)
            assert entry["provenance"] == "assumption", f"{section}.{key}"
            count += 1
    assert count == 5      # D43: the two SPEC section 10 limits plus the three of 24 Nov


def test_every_number_carries_a_todo_verify_marker():
    # CLAUDE.md: a value not in SPEC/config goes into config as `assumption` with a `TODO verify` comment (SPEC §10 itself says
    # "verify threshold"). The marker is in the contiguous comment block above each `value:` entry.
    lines = MV_YAML.read_text(encoding="utf-8").splitlines()
    seen = 0
    for number, line in enumerate(lines):
        if "value:" not in line:
            continue
        seen += 1
        above, j = [], number - 1
        while j >= 0 and lines[j].lstrip().startswith("#"):
            above.append(lines[j])
            j -= 1
        assert any("TODO verify" in text for text in above) or "TODO verify" in line, \
            f"line {number + 1} has no `TODO verify` comment: {line.strip()}"
    assert seen == 5       # D43: the two SPEC section 10 limits plus the three of 24 Nov


# ---------------------------------------------------------------------------- loading
def test_load_mv_limits_returns_the_five_tagged_numbers():
    limits = config.load_mv_limits()
    assert set(limits) == {"cv_rmse_max_pct", "min_baseline_days", "max_abs_kg_heat_correlation", "min_reporting_days",
                           "autocorr_warn_above_lag1"}
    assert all(isinstance(v, Valued) for v in limits.values())
    assert limits["cv_rmse_max_pct"].value == 20
    assert limits["min_baseline_days"].value == 14
    assert limits["min_reporting_days"].value == 7
    assert limits["max_abs_kg_heat_correlation"].value == 0.98
    assert limits["autocorr_warn_above_lag1"].value == 0.3
    assert all(v.provenance == "assumption" for v in limits.values())


def test_control_an_unmodified_copy_loads_to_the_same_limits(tmp_path, monkeypatch):
    real = config.load_mv_limits()
    copy_of_file = _load_modified(tmp_path, monkeypatch)
    assert {k: v.value for k, v in copy_of_file.items()} == {k: v.value for k, v in real.items()}


def test_control_a_valid_change_is_seen_so_nothing_is_cached(tmp_path, monkeypatch):
    # if this fails the loader caches or ignores $USHMA_CONFIG_DIR and every test below proves nothing
    limits = _load_modified(tmp_path, monkeypatch, _set(CV_KEY, 15))
    assert limits["cv_rmse_max_pct"].value == 15
    assert config.load_mv_limits()["cv_rmse_max_pct"].value == 15      # same env still pointing at the copy
    limits = _load_modified(tmp_path, monkeypatch, _set(DAYS_KEY, 10))
    assert limits["min_baseline_days"].value == 10
    assert _load_modified(tmp_path, monkeypatch, _set(REPORTING_KEY, 3))["min_reporting_days"].value == 3
    assert _load_modified(tmp_path, monkeypatch, _set(CORR_KEY, 0.9))["max_abs_kg_heat_correlation"].value == 0.9
    assert _load_modified(tmp_path, monkeypatch, _set(AUTOCORR_KEY, 0.5))["autocorr_warn_above_lag1"].value == 0.5


# ---------------------------------------------------------------------------- the limits drive ushma.mv
def test_baseline_quality_ok_follows_the_config_limit(tmp_path, monkeypatch):
    # control: the shipped file gives 20.0 ok, 20.001 not ok (SPEC §10 "<= 20 %")
    assert mv.baseline_quality_ok(20.0) is True
    assert mv.baseline_quality_ok(20.001) is False
    _write(tmp_path, monkeypatch, _set(CV_KEY, 15))
    assert mv.baseline_quality_ok(15.0) is True            # exactly at the new limit passes
    assert mv.baseline_quality_ok(15.001) is False
    assert mv.baseline_quality_ok(17.0) is False           # was ok under 20 %
    _write(tmp_path, monkeypatch, _set(CV_KEY, 25))
    assert mv.baseline_quality_ok(24.999) is True
    assert mv.baseline_quality_ok(25.001) is False


def test_min_baseline_days_follows_the_config_value(tmp_path, monkeypatch):
    # shipped 14: 10 fit days are refused and the reason names 14.
    kg_ten = _fit(10)
    assert kg_ten.status == "refused" and "14" in (kg_ten.reason or "")
    _write(tmp_path, monkeypatch, _set(DAYS_KEY, 10))
    assert _fit(10).status == "ok"                          # exactly at the new minimum
    nine = _fit(9)
    assert nine.status == "refused"
    assert "10" in (nine.reason or "") and "9" in (nine.reason or "")
    _write(tmp_path, monkeypatch, _set(DAYS_KEY, 20))
    sixteen = _fit(16)                                      # was fine under 14
    assert sixteen.status == "refused" and "20" in (sixteen.reason or "")


def test_the_cv_limit_changes_the_fit_verdict_at_the_new_boundary(tmp_path, monkeypatch):
    # divisor decision: held-out errors +/-1 on mean 22.0 -> CV = sqrt(4/4) / 22 x 100 = 4.5455 %.
    assert _fit(16, 1.0).status == "ok"                     # under the shipped 20 %
    _write(tmp_path, monkeypatch, _set(CV_KEY, 4.6))
    assert _fit(16, 1.0).status == "ok"                     # 4.5455 <= 4.6
    _write(tmp_path, monkeypatch, _set(CV_KEY, 4.5))
    noisy = _fit(16, 1.0)
    assert noisy.status == "too_noisy"                      # 4.5455 > 4.5
    assert noisy.cv_rmse_pct == pytest.approx(4.5455, abs=1e-4)


def test_explicit_limits_override_the_config_file(tmp_path, monkeypatch):
    # The file says 4.0 % and 20 days, which would refuse the 16-day fit; explicit limits (20 %, 14 days) win.
    _write(tmp_path, monkeypatch, lambda d: (_set(CV_KEY, 4.0)(d), _set(DAYS_KEY, 20)(d)))
    assert _fit(16, 1.0).status == "refused"                # the file's 20-day minimum
    explicit = _fit(16, 1.0, limits=_limits(20.0, 14))
    assert explicit.status == "ok"
    assert mv.baseline_quality_ok(10.0) is False            # the file's 4 %
    assert mv.baseline_quality_ok(10.0, limits=_limits(20.0, 14)) is True


def test_explicit_limits_work_without_any_config_file(tmp_path, monkeypatch):
    # An empty config dir: nothing to read, so only `limits=` can supply the numbers. (If the implementation reads the file even when
    # limits are given, this fails; the docstring says `limits` replaces the config.)
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    assert mv.baseline_quality_ok(10.0, limits=_limits(20.0, 14)) is True
    assert _fit(14, 0.0, limits=_limits(20.0, 14)).status == "ok"
    assert _fit(10, 0.0, limits=_limits(20.0, 10)).status == "ok"      # a lower minimum through limits


def test_explicit_day_minimum_boundary(tmp_path, monkeypatch):
    # limits=(20 %, 10 days): 10 fit days accepted, 9 refused with the number 10 in the reason.
    assert _fit(10, 0.0, limits=_limits(20.0, 10)).status == "ok"
    nine = _fit(9, 0.0, limits=_limits(20.0, 10))
    assert nine.status == "refused" and "10" in (nine.reason or "")


# ---------------------------------------------------------------------------- rejections
@pytest.mark.parametrize("key", ALL_KEYS, ids=_ID)
def test_an_untagged_number_is_rejected(tmp_path, monkeypatch, key):
    section, name, _, pattern = key
    _load_modified(tmp_path, monkeypatch)                    # control: the unmodified copy loads

    def bare(data):
        data[section][name] = data[section][name]["value"]       # `max_pct: 20`, no provenance tag
    with pytest.raises(ValueError, match=pattern):
        _load_modified(tmp_path, monkeypatch, bare)


@pytest.mark.parametrize("key", ALL_KEYS, ids=_ID)
def test_an_entry_without_a_provenance_key_is_rejected(tmp_path, monkeypatch, key):
    section, name, _, pattern = key
    _load_modified(tmp_path, monkeypatch)

    def drop(data):
        del data[section][name]["provenance"]
    with pytest.raises(ValueError, match=pattern):
        _load_modified(tmp_path, monkeypatch, drop)


@pytest.mark.parametrize("key", ALL_KEYS, ids=_ID)
def test_a_tag_that_is_not_a_provenance_is_rejected(tmp_path, monkeypatch, key):
    section, name, _, pattern = key
    _load_modified(tmp_path, monkeypatch)

    def bad(data):
        data[section][name]["provenance"] = "guess"
    with pytest.raises(ValueError, match=pattern):
        _load_modified(tmp_path, monkeypatch, bad)


@pytest.mark.parametrize("key", ALL_KEYS, ids=_ID)
def test_a_missing_number_is_rejected(tmp_path, monkeypatch, key):
    section, name, _, pattern = key
    _load_modified(tmp_path, monkeypatch)

    def drop(data):
        del data[section][name]
    with pytest.raises(ValueError, match=pattern):
        _load_modified(tmp_path, monkeypatch, drop)


@pytest.mark.parametrize("key", ALL_KEYS, ids=_ID)
def test_an_entry_without_a_value_is_rejected(tmp_path, monkeypatch, key):
    section, name, _, pattern = key
    _load_modified(tmp_path, monkeypatch)

    def drop(data):
        del data[section][name]["value"]
    with pytest.raises(ValueError, match=pattern):
        _load_modified(tmp_path, monkeypatch, drop)


@pytest.mark.parametrize("key", ALL_KEYS, ids=_ID)
def test_a_missing_section_is_rejected(tmp_path, monkeypatch, key):
    section = key[0]
    _load_modified(tmp_path, monkeypatch)

    def drop(data):
        del data[section]
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, drop)


@pytest.mark.parametrize("bad", [0, -5, -0.001, math.inf, -math.inf, math.nan], ids=repr)
def test_a_non_positive_or_non_finite_cv_limit_is_rejected(tmp_path, monkeypatch, bad):
    # loader docstring: "the CV(RMSE) limit must be positive and finite"
    _load_modified(tmp_path, monkeypatch, _set(CV_KEY, 15))      # control: a valid change loads
    with pytest.raises(ValueError, match=CV_KEY[3]):
        _load_modified(tmp_path, monkeypatch, _set(CV_KEY, bad))


@pytest.mark.parametrize("bad", [0, -1, -14, 14.5, 0.5, 13.999, math.inf, math.nan], ids=repr)
def test_a_bad_day_count_is_rejected(tmp_path, monkeypatch, bad):
    # loader docstring: "the day count a whole number >= 1": zero, negative, fractional and non-finite are all refused
    _load_modified(tmp_path, monkeypatch, _set(DAYS_KEY, 10))     # control: a valid change loads
    with pytest.raises(ValueError, match=DAYS_KEY[3]):
        _load_modified(tmp_path, monkeypatch, _set(DAYS_KEY, bad))


def test_a_day_count_of_one_is_the_smallest_accepted(tmp_path, monkeypatch):
    # "a whole number >= 1": the boundary itself loads.
    assert _load_modified(tmp_path, monkeypatch, _set(DAYS_KEY, 1))["min_baseline_days"].value == 1


@pytest.mark.parametrize("key", ALL_KEYS, ids=_ID)
@pytest.mark.parametrize("bad", ["20", None, True], ids=repr)
def test_a_value_that_is_not_a_number_is_rejected(tmp_path, monkeypatch, key, bad):
    # YAML `max_pct: {value: "20"}` (a string), null or a bool is not a number (a bool would pass as 1 for the day counts and
    # for max_abs_r, so it needs its own rejection). Extended to all five keys (D43).
    _load_modified(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match=key[3]):
        _load_modified(tmp_path, monkeypatch, _set(key, bad))


# ---- the three D43 keys: their own ranges ------------------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [0, -1, -7, 7.5, 0.5, 6.999, math.inf, math.nan], ids=repr)
def test_a_bad_reporting_day_count_is_rejected(tmp_path, monkeypatch, bad):
    # loader docstring: "the day counts whole numbers >= 1" (reporting.min_days)
    _load_modified(tmp_path, monkeypatch, _set(REPORTING_KEY, 10))        # control: a valid change loads
    with pytest.raises(ValueError, match=REPORTING_KEY[3]):
        _load_modified(tmp_path, monkeypatch, _set(REPORTING_KEY, bad))


@pytest.mark.parametrize("good", [1, 7, 30, 7.0], ids=repr)
def test_whole_reporting_day_counts_are_accepted(tmp_path, monkeypatch, good):
    assert _load_modified(tmp_path, monkeypatch, _set(REPORTING_KEY, good))["min_reporting_days"].value == good


@pytest.mark.parametrize("bad", [0, 0.0, -0.5, -1, 1.0001, 1.5, 2, math.inf, -math.inf, math.nan], ids=repr)
def test_a_correlation_limit_outside_zero_to_one_is_rejected(tmp_path, monkeypatch, bad):
    # loader docstring: "the correlation limit in (0, 1]": zero and below, above one, and non-finite are refused.
    _load_modified(tmp_path, monkeypatch, _set(CORR_KEY, 0.9))            # control: a valid change loads
    with pytest.raises(ValueError, match=CORR_KEY[3]):
        _load_modified(tmp_path, monkeypatch, _set(CORR_KEY, bad))


@pytest.mark.parametrize("good", [1, 1.0, 0.98, 0.5, 0.0001], ids=repr)
def test_a_correlation_limit_in_zero_exclusive_to_one_inclusive_is_accepted(tmp_path, monkeypatch, good):
    # (0, 1]: one itself is allowed (nothing is ever above 1, so the fall-back is off), the tiny positive too.
    assert _load_modified(tmp_path, monkeypatch, _set(CORR_KEY, good))["max_abs_kg_heat_correlation"].value == good


@pytest.mark.parametrize("bad", [-0.001, -1, 1, 1.0, 1.0001, 1.5, 2, math.inf, -math.inf, math.nan], ids=repr)
def test_an_autocorrelation_level_outside_zero_inclusive_to_one_exclusive_is_rejected(tmp_path, monkeypatch, bad):
    # loader docstring: "the autocorrelation warning level in [0, 1)": negative, one or above, and non-finite are refused.
    _load_modified(tmp_path, monkeypatch, _set(AUTOCORR_KEY, 0.5))        # control: a valid change loads
    with pytest.raises(ValueError, match=AUTOCORR_KEY[3]):
        _load_modified(tmp_path, monkeypatch, _set(AUTOCORR_KEY, bad))


@pytest.mark.parametrize("good", [0, 0.0, 0.3, 0.5, 0.9999], ids=repr)
def test_an_autocorrelation_level_in_zero_inclusive_to_one_exclusive_is_accepted(tmp_path, monkeypatch, good):
    # [0, 1): zero itself is allowed (warn on any positive autocorrelation).
    assert _load_modified(tmp_path, monkeypatch, _set(AUTOCORR_KEY, good))["autocorr_warn_above_lag1"].value == good


def test_the_boundary_values_of_the_three_ranges_differ_as_documented(tmp_path, monkeypatch):
    # The three ranges side by side, so a swapped bound is caught: 1 is valid for the correlation limit and the day counts,
    # invalid for the autocorrelation level; 0 is valid only for the autocorrelation level.
    assert _load_modified(tmp_path, monkeypatch, _set(CORR_KEY, 1))["max_abs_kg_heat_correlation"].value == 1
    assert _load_modified(tmp_path, monkeypatch, _set(REPORTING_KEY, 1))["min_reporting_days"].value == 1
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, _set(AUTOCORR_KEY, 1))
    assert _load_modified(tmp_path, monkeypatch, _set(AUTOCORR_KEY, 0))["autocorr_warn_above_lag1"].value == 0
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, _set(CORR_KEY, 0))
    with pytest.raises(ValueError):
        _load_modified(tmp_path, monkeypatch, _set(REPORTING_KEY, 0))
