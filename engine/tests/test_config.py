import dataclasses

import pytest

from ushma import config
from ushma.types import PROVENANCES, Valued


def test_plant_loads(plant):
    assert plant.id == "plant-t"
    assert plant.provenance in PROVENANCES
    assert len(plant.machines) == 10
    assert plant.fuel_ef_t_per_gj == 0.0906           # picked by fuel type coal_indian
    assert plant.hp_max_delivery_temp_c <= 90          # invariant 4


def test_config_sizes_track_planner(plant, plan):
    """D17: dispatcher sizes in config stay within 2% of what the planner derives."""
    assert plant.hp_kw_th_max == pytest.approx(plan.hp_kw_th, rel=0.02)
    assert plant.tank_m3 == pytest.approx(plan.tank_m3, rel=0.02)


def test_tariff_loads(tariff, flat_tariff):
    assert [w.name for w in tariff.windows] == ["normal", "solar", "peak"]
    assert (tariff.windows[1].start_min, tariff.windows[1].end_min) == (540, 1020)
    assert tariff.verified is False
    assert tariff.demand_rs_per_kva_month is None
    assert set(tariff.multipliers) == {"annual_average", "apr_sep", "oct_mar"}
    assert [w.name for w in flat_tariff.windows] == ["flat"]


def test_recipes_load(plant):
    rs = config.load_recipes()
    assert set(rs) == {"cotton_reactive_medium", "cotton_reactive_light", "polyester_disperse_ht"}
    step = rs["polyester_disperse_ht"].steps[1]
    assert (step.name, step.target_temp_c) == ("dye_htht", 130)
    assert all(s.target_temp_c >= s.fill_temp_c for r in rs.values() for s in r.steps)


def _plant_with(tmp_path, monkeypatch, old: str, new: str):
    src = (config.config_dir() / "plant_reference.yaml").read_text(encoding="utf-8")
    assert src.count(old) == 1
    (tmp_path / "plant_reference.yaml").write_text(src.replace(old, new), encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    return config.load_plant("plant_reference")


def test_heat_pump_above_90_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="D5"):
        _plant_with(tmp_path, monkeypatch, "max_delivery_temp_c: {value: 90,", "max_delivery_temp_c: {value: 95,")


def test_every_plant_number_is_tagged(plant):
    """Invariant 5: each numeric Plant field has a Valued with the same value, a unit and a provenance."""
    numeric = {f.name for f in dataclasses.fields(plant)
               if isinstance(getattr(plant, f.name), (int, float)) and not isinstance(getattr(plant, f.name), bool)}
    assert numeric == set(plant.inputs)
    for name, v in plant.inputs.items():
        assert v.value == getattr(plant, name)
        assert v.unit and v.provenance in PROVENANCES
    assert plant.inputs["grid_ef_t_per_mwh"].provenance == "benchmark"
    assert "CEA" in plant.inputs["fuel_ef_t_per_gj"].source
    assert plant.inputs["coal_rs_per_kg"] == Valued(9.0, "₹/kg", "assumption",
                                                    "sensitivity 7–12; a 2022 Tiruppur audit paid 11 (imported)")


def test_untagged_number_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="untagged"):
        _plant_with(tmp_path, monkeypatch, "pf: {value: 0.95, provenance: assumption}", "pf: 0.95")


def test_old_provenance_word_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="unknown provenance"):
        _plant_with(tmp_path, monkeypatch, "pf: {value: 0.95, provenance: assumption}",
                    "pf: {value: 0.95, provenance: sourced}")


def test_tariff_with_gap_rejected(tmp_path, monkeypatch):
    (tmp_path / "tariffs").mkdir()
    (tmp_path / "tariffs" / "gap.yaml").write_text(
        "id: gap\nbilling_basis: kvah\nenergy_rs_per_kvah: 8\n"
        "windows: [{name: a, start: '00:00', end: '09:00'}, {name: b, start: '10:00', end: '24:00'}]\n"
        "multipliers: {annual_average: {a: 1.0, b: 1.0}}\nprovenance: assumption\nverified: false\n",
        encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="tile"):
        config.load_tariff("gap")


def test_valued_rejects_unknown_provenance():
    Valued(1.0, "GJ/day", "estimated")
    with pytest.raises(ValueError):
        Valued(1.0, "GJ/day", "sourced")
