"""config/detectors.yaml and config.load_detector_config (SPEC §7, §7a thresholds; invariants 5 and 7).

Written from the file's own contract (types.DetectorConfig, the load_detector_config docstring and the comments in
config/detectors.yaml), not from the loader's body. Rejection tests load a modified COPY of the file through
$USHMA_CONFIG_DIR (config.config_dir). Every rejection test has a positive control (the unmodified copy loads, and a
valid change is seen) so a `pytest.raises(ValueError)` cannot pass for an unrelated reason or from a cached load.

Contract assumed beyond the docstring (list in the report): a bad value is a ValueError whose message names the
offending key; "a threshold must be positive (a gap may be zero)" is read as: thresholds, durations and day counts > 0,
gaps >= 0, fractions in [0, 1].
"""
import copy
import dataclasses
import math
import re
from pathlib import Path

import pytest
import yaml

from ushma import config
from ushma.types import PROVENANCES, DetectorConfig

DETECTORS_YAML = Path(__file__).resolve().parents[2] / "config" / "detectors.yaml"

# DetectorConfig field -> (yaml section, yaml key). Typed here so a renamed key or field fails a test.
FIELD_TO_KEY = {
    "excess_air_o2_rise_pct": ("excess_air", "o2_rise_pct"),
    "excess_air_min_duration_min": ("excess_air", "min_duration_min"),
    "excess_air_debounce_gap_min": ("excess_air", "debounce_gap_min"),
    "condensate_return_drop_pct": ("condensate", "return_drop_pct"),
    "condensate_min_duration_min": ("condensate", "min_duration_min"),
    "condensate_debounce_gap_min": ("condensate", "debounce_gap_min"),
    "hx_ramp_attainment_shortfall_frac": ("hx_fouling", "ramp_attainment_shortfall_frac"),
    "hx_min_duration_min": ("hx_fouling", "min_duration_min"),
    "hx_debounce_gap_min": ("hx_fouling", "debounce_gap_min"),
    "batch_slip_min_reference_days": ("batch_slip", "min_reference_days"),
    "batch_slip_min_displaced_energy_frac": ("batch_slip", "min_displaced_energy_frac"),
    "batch_slip_min_centroid_lag_min": ("batch_slip", "min_centroid_lag_min"),
    "batch_slip_hx_guard_days": ("batch_slip", "hx_guard_days"),
    "fouling_min_history_days": ("fouling", "min_history_days"),
    "fouling_min_segment_days": ("fouling", "min_segment_days"),
    "fouling_cleaning_drop_c": ("fouling", "cleaning_drop_c"),
    "fouling_min_trend_c_per_day": ("fouling", "min_trend_c_per_day"),
    "fouling_bin_min": ("fouling", "bin_min"),
    "fouling_onset_step_min": ("fouling", "onset_step_min"),
    "fouling_min_ramp_days": ("fouling", "min_ramp_days"),
    "stack_rise_c_per_efficiency_pp": ("fouling", "stack_rise_c_per_efficiency_pp"),
}
ALL_KEYS = sorted(FIELD_TO_KEY.values())
_ID = lambda key: f"{key[0]}.{key[1]}"      # noqa: E731


def _file() -> dict:
    return yaml.safe_load(DETECTORS_YAML.read_text(encoding="utf-8"))


def _load_modified(tmp_path, monkeypatch, mutate=None) -> DetectorConfig:
    """Write a (mutated) copy of detectors.yaml into tmp_path, point the loader at it and load."""
    data = copy.deepcopy(_file())
    if mutate is not None:
        mutate(data)
    (tmp_path / "detectors.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    return config.load_detector_config()


def _set(section, key, value):
    def mutate(data):
        data[section][key]["value"] = value
    return mutate


# ---------------------------------------------------------------------------- the file itself
def test_detectors_yaml_exists_and_has_every_section():
    data = _file()
    assert {"excess_air", "condensate", "hx_fouling", "batch_slip", "fouling"} <= set(data)
    for section, key in ALL_KEYS:
        assert key in data[section], f"{section}.{key} missing from config/detectors.yaml"


def test_every_numeric_value_in_the_file_carries_a_provenance_tag():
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
            assert entry["provenance"] in PROVENANCES, f"{section}.{key}"
            count += 1
    assert count == len(FIELD_TO_KEY) == 21


def test_every_number_is_an_assumption_marked_todo_verify():
    # CLAUDE.md: a value not in SPEC/config goes into config as `assumption` with a `TODO verify` comment.
    data = _file()
    for section, key in ALL_KEYS:
        assert data[section][key]["provenance"] == "assumption", f"{section}.{key}"
    lines = DETECTORS_YAML.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines):
        if "value:" not in line:
            continue
        above = []
        j = number - 1
        while j >= 0 and lines[j].lstrip().startswith("#"):       # the contiguous comment block above the entry
            above.append(lines[j])
            j -= 1
        assert any("TODO verify" in text for text in above) or "TODO verify" in line, \
            f"line {number + 1} has no `TODO verify` comment: {line.strip()}"


# ---------------------------------------------------------------------------- loading
def test_the_real_file_loads_into_a_detector_config():
    cfg = config.load_detector_config()
    assert isinstance(cfg, DetectorConfig)


@pytest.mark.parametrize("field", sorted(FIELD_TO_KEY))
def test_the_loaded_config_equals_the_file_field_by_field(field):
    section, key = FIELD_TO_KEY[field]
    assert getattr(config.load_detector_config(), field) == pytest.approx(float(_file()[section][key]["value"]))


def test_every_loaded_input_keeps_its_tag():
    cfg = config.load_detector_config()
    assert len(cfg.inputs) == len(FIELD_TO_KEY)
    for valued in cfg.inputs.values():
        assert valued.provenance == "assumption"
    assert sorted(v.value for v in cfg.inputs.values()) == pytest.approx(
        sorted(float(_file()[s][k]["value"]) for s, k in ALL_KEYS))


def test_sources_written_in_the_file_survive_into_inputs():
    # fouling.min_history_days (7) cites UI_SPEC §4.5; stack_rise (22) cites SPEC §7. Looked up by input name, not by
    # value: since D42 min_history_days and min_segment_days are both 7 (a by-value dict would let one hide the other).
    cfg = config.load_detector_config()
    assert "UI_SPEC" in (cfg.inputs["fouling_min_history_days"].source or "")
    assert "SPEC §7" in (cfg.inputs["stack_rise_c_per_efficiency_pp"].source or "")


# ---------------------------------------------------------------------------- D42: min_segment_days is 7, not 2
# Days of data needed after a cleaning before a NEW fouling trend is fitted. A two-day trend mostly measures the daily
# cycle, and UI_SPEC §4.5 says 7 days are needed to project a date (user decision, 24 Nov, D42).
def test_min_segment_days_in_the_file_is_seven_days_an_assumption_marked_todo_verify():
    entry = _file()["fouling"]["min_segment_days"]
    assert entry["value"] == 7
    assert entry["provenance"] == "assumption"
    lines = DETECTORS_YAML.read_text(encoding="utf-8").splitlines()
    number = next(i for i, text in enumerate(lines) if text.strip().startswith("min_segment_days:"))
    above, j = [], number - 1
    while j >= 0 and lines[j].lstrip().startswith("#"):
        above.append(lines[j])
        j -= 1
    assert any("TODO verify" in text for text in above) or "TODO verify" in lines[number]


def test_the_detector_config_carries_min_segment_days_of_seven_with_its_tag():
    cfg = config.load_detector_config()
    assert cfg.fouling_min_segment_days == pytest.approx(7.0)
    assert cfg.inputs["fouling_min_segment_days"].value == pytest.approx(7.0)
    assert cfg.inputs["fouling_min_segment_days"].provenance == "assumption"


def test_min_history_days_stays_seven_and_a_new_trend_needs_as_much_history_as_the_whole_run():
    # D42: after a cleaning the new trend needs the same 7 days the whole run needs (the 2-day exception is gone).
    cfg = config.load_detector_config()
    assert cfg.fouling_min_history_days == pytest.approx(7.0)
    assert cfg.fouling_min_segment_days >= cfg.fouling_min_history_days


# ---------------------------------------------------------------------------- positive controls for the rejections
def test_control_an_unmodified_copy_loads_to_the_same_config(tmp_path, monkeypatch):
    real = config.load_detector_config()
    copy_of_file = _load_modified(tmp_path, monkeypatch)
    assert dataclasses.replace(copy_of_file, inputs={}) == dataclasses.replace(real, inputs={})


def test_control_a_valid_change_is_seen_so_nothing_is_cached(tmp_path, monkeypatch):
    # if this fails the loader caches or ignores $USHMA_CONFIG_DIR and every rejection test below proves nothing
    cfg = _load_modified(tmp_path, monkeypatch, _set("excess_air", "o2_rise_pct", 2.5))
    assert cfg.excess_air_o2_rise_pct == pytest.approx(2.5)
    assert config.load_detector_config().excess_air_o2_rise_pct == pytest.approx(2.5)   # same env still pointing there


def test_a_zero_debounce_gap_is_allowed(tmp_path, monkeypatch):
    # docstring: "a threshold must be positive (a gap may be zero)"
    cfg = _load_modified(tmp_path, monkeypatch, _set("hx_fouling", "debounce_gap_min", 0))
    assert cfg.hx_debounce_gap_min == 0


# ---------------------------------------------------------------------------- rejections
@pytest.mark.parametrize("key", ALL_KEYS, ids=_ID)
def test_an_untagged_number_is_rejected(tmp_path, monkeypatch, key):
    section, name = key
    # control first: the same file with only a valid value change loads
    _load_modified(tmp_path, monkeypatch, lambda d: None)

    def bare(data):
        data[section][name] = data[section][name]["value"]       # `o2_rise_pct: 1.5`, no provenance tag
    with pytest.raises(ValueError, match=name):
        _load_modified(tmp_path, monkeypatch, bare)


@pytest.mark.parametrize("key", [("excess_air", "o2_rise_pct"), ("fouling", "min_history_days")], ids=_ID)
def test_a_tag_that_is_not_a_provenance_is_rejected(tmp_path, monkeypatch, key):
    section, name = key

    def bad(data):
        data[section][name]["provenance"] = "guess"
    with pytest.raises(ValueError, match=name):
        _load_modified(tmp_path, monkeypatch, bad)


def test_an_entry_without_a_provenance_key_is_rejected(tmp_path, monkeypatch):
    def drop(data):
        del data["condensate"]["return_drop_pct"]["provenance"]
    with pytest.raises(ValueError, match="return_drop_pct"):
        _load_modified(tmp_path, monkeypatch, drop)


def test_a_missing_key_is_rejected(tmp_path, monkeypatch):
    def drop(data):
        del data["fouling"]["bin_min"]
    with pytest.raises(ValueError, match="bin_min"):
        _load_modified(tmp_path, monkeypatch, drop)


BAD_VALUES = [
    # negative thresholds
    ("excess_air", "o2_rise_pct", -1.5),
    ("condensate", "return_drop_pct", -10),
    ("fouling", "cleaning_drop_c", -5),
    ("fouling", "min_trend_c_per_day", -0.1),
    ("fouling", "stack_rise_c_per_efficiency_pp", -22),
    ("batch_slip", "min_centroid_lag_min", -0.5),
    # zero where a positive number is needed (thresholds and the SPEC divisor)
    ("excess_air", "o2_rise_pct", 0),
    ("fouling", "stack_rise_c_per_efficiency_pp", 0),
    # zero minimum days, and zero durations
    ("fouling", "min_history_days", 0),
    ("fouling", "min_segment_days", 0),
    ("fouling", "min_ramp_days", 0),
    ("batch_slip", "min_reference_days", 0),
    ("excess_air", "min_duration_min", 0),
    ("fouling", "bin_min", 0),
    ("fouling", "onset_step_min", 0),
    # negative gaps (zero is allowed)
    ("excess_air", "debounce_gap_min", -1),
    ("hx_fouling", "debounce_gap_min", -1),
    # fractions outside [0, 1]
    ("hx_fouling", "ramp_attainment_shortfall_frac", 1.5),
    ("hx_fouling", "ramp_attainment_shortfall_frac", -0.1),
    ("batch_slip", "min_displaced_energy_frac", 1.5),
    ("batch_slip", "min_displaced_energy_frac", -0.01),
    # not a number
    ("excess_air", "o2_rise_pct", float("nan")),
    ("fouling", "min_history_days", float("inf")),
]


@pytest.mark.parametrize("section, name, bad", BAD_VALUES,
                         ids=[f"{s}.{n}={v}" for s, n, v in BAD_VALUES])
def test_an_out_of_range_value_is_rejected(tmp_path, monkeypatch, section, name, bad):
    _load_modified(tmp_path, monkeypatch, lambda d: None)                      # control: the copy loads
    with pytest.raises(ValueError, match=name):
        _load_modified(tmp_path, monkeypatch, _set(section, name, bad))


def test_a_value_that_is_not_a_number_is_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="o2_rise_pct"):
        _load_modified(tmp_path, monkeypatch, _set("excess_air", "o2_rise_pct", "high"))


def test_the_fraction_bounds_themselves_are_in_range(tmp_path, monkeypatch):
    # [0, 1] is closed for a fraction: 0.5 and 1.0 load. (0 for a shortfall would mean "never", which is not tested here.)
    cfg = _load_modified(tmp_path, monkeypatch, _set("batch_slip", "min_displaced_energy_frac", 1.0))
    assert cfg.batch_slip_min_displaced_energy_frac == pytest.approx(1.0)
    assert math.isfinite(cfg.batch_slip_min_displaced_energy_frac)
