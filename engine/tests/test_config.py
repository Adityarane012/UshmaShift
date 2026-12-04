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
    assert tariff.demand_rs_per_kva_month == 650.0   # MERC order p.100 (D39)
    assert tariff.wheeling_rs_per_kvah == 0.81       # MERC order p.100 (D47)
    wheeling = tariff.inputs["wheeling_rs_per_kvah"]
    assert wheeling.provenance == "benchmark" and "p.100" in wheeling.source
    # the billing-demand rule (D47) is an assumption, from Circular 347
    assert (tariff.md_start_min, tariff.md_end_min, tariff.billing_floor_frac) == (360, 1320, 0.75)
    assert tariff.billing_days_per_month == pytest.approx(365 / 12, rel=1e-6)
    for name in ("billing_floor_frac", "billing_days_per_month", "md_window"):
        assert tariff.inputs[name].provenance == "assumption", name
    assert "347" in tariff.inputs["billing_floor_frac"].source
    assert flat_tariff.demand_rs_per_kva_month is None and flat_tariff.billing_floor_frac == 0
    assert set(tariff.multipliers) == {"annual_average", "apr_sep", "oct_mar"}
    assert [w.name for w in flat_tariff.windows] == ["flat"]


def test_contract_demand_is_the_smallest_round_value_over_the_heat_pump_peak(plant):
    """250 kVA (D47): at or above the 246.6 kVA peak with the full heat pump, and above the 200 kVA LT limit
    (Supply Code 2021, Reg. 3.2(b)), so HT supply."""
    assert plant.contract_kva == 250
    assert plant.inputs["contract_kva"].provenance == "assumption"
    assert config.config_key("contract_kva") == "plant.electricity.contract_demand_kva"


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
    assert numeric <= set(plant.inputs)
    for name in numeric:
        assert plant.inputs[name].value == getattr(plant, name)
    for v in plant.inputs.values():
        assert v.unit and v.provenance in PROVENANCES
    # numbers held in mappings and on machines are tagged too
    assert {f"fibre_mix.{f}" for f in plant.fibre_mix} <= set(plant.inputs)
    assert {f"ua_kw_per_k.{m.type}" for m in plant.machines} <= set(plant.inputs)
    assert all(m.ua_kw_per_k == plant.inputs[f"ua_kw_per_k.{m.type}"].value for m in plant.machines)
    assert plant.inputs["grid_ef_t_per_mwh"].provenance == "benchmark"
    assert "CEA" in plant.inputs["fuel_ef_t_per_gj"].source
    assert plant.inputs["coal_rs_per_kg"] == Valued(9.0, "₹/kg", "assumption",
                                                    "sensitivity 7–12; a 2022 Tiruppur audit paid 11 (imported)")


def test_preheat_cap_above_delivery_limit_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="max_preheat_temp_c is above"):
        _plant_with(tmp_path, monkeypatch, "max_preheat_temp_c: {value: 80,", "max_preheat_temp_c: {value: 95,")


def test_base_load_shape(plant, tmp_path, monkeypatch):
    assert len(plant.base_load_shape) == 24 and sum(plant.base_load_shape) == pytest.approx(1.0)
    with pytest.raises(ValueError, match="24 non-negative"):
        _plant_with(tmp_path, monkeypatch, "hourly_weights: [1, 1, 1,", "hourly_weights: [1, 1,")


def test_machine_types_reach_the_machines(plant):
    by_id = {m.id: m for m in plant.machines}
    assert by_id["H1"].recipe_ids == ("polyester_disperse_ht",)
    assert "polyester_disperse_ht" not in by_id["J1"].recipe_ids
    assert by_id["W1"].ua_kw_per_k > by_id["J1"].ua_kw_per_k          # open winch loses more than a closed vessel
    assert sum(plant.fibre_mix.values()) == pytest.approx(1.0)


def test_fibre_mix_must_sum_to_one(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="fibre_mix sums to"):
        _plant_with(tmp_path, monkeypatch, "polyester: {value: 0.2, provenance: assumption}",
                    "polyester: {value: 0.3, provenance: assumption}")


def test_machine_with_unknown_type_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="W2.*no machine_types entry"):
        _plant_with(tmp_path, monkeypatch, "{id: W2, type: winch,", "{id: W2, type: paddle,")


def test_duplicate_machine_id_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="duplicate machine id 'W1'"):
        _plant_with(tmp_path, monkeypatch, "{id: W2, type: winch,", "{id: W1, type: winch,")


def test_batch_plan_loads(ref_plan):
    assert ref_plan.id == "batch_plan_reference" and ref_plan.provenance == "simulated"
    assert all(0 <= b.planned_start_min < 1440 for b in ref_plan.batches)
    assert len({b.id for b in ref_plan.batches}) == len(ref_plan.batches)


@pytest.mark.parametrize("body, message", [
    ("  - {id: B1, machine_id: J1, recipe_id: r, kg_fabric: 100, planned_start: '06:00'}\n"
     "  - {id: B1, machine_id: J2, recipe_id: r, kg_fabric: 100, planned_start: '07:00'}\n", "duplicate batch id"),
    ("  - {id: B1, machine_id: J1, recipe_id: r, kg_fabric: 100, planned_start: '24:00'}\n", "starts at 24:00"),
    ("  - {id: B1, machine_id: J1, recipe_id: r, kg_fabric: 100, planned_start: '25:10'}\n", "out of range"),
])
def test_bad_batch_plan_rejected(tmp_path, monkeypatch, body, message):
    (tmp_path / "bad.yaml").write_text(f"id: bad\nprovenance: simulated\nseed: null\nbatches:\n{body}", encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    with pytest.raises(ValueError, match=message):
        config.load_batch_plan("bad")


def test_empty_batch_plan_is_allowed(tmp_path, monkeypatch):
    (tmp_path / "holiday.yaml").write_text("id: holiday\nprovenance: simulated\nseed: null\nbatches: []\n", encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    assert config.load_batch_plan("holiday").batches == ()


def test_untagged_number_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="untagged"):
        _plant_with(tmp_path, monkeypatch, "pf: {value: 0.95, provenance: assumption}", "pf: 0.95")


def test_old_provenance_word_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="unknown provenance"):
        _plant_with(tmp_path, monkeypatch, "pf: {value: 0.95, provenance: assumption}",
                    "pf: {value: 0.95, provenance: sourced}")


def test_demand_rate_without_a_billing_rule_is_refused(tmp_path, monkeypatch):
    (tmp_path / "tariffs").mkdir()
    (tmp_path / "tariffs" / "bare.yaml").write_text(
        "id: bare\nbilling_basis: kvah\nenergy_rs_per_kvah: 8\ndemand_rs_per_kva_month: 600\n"
        "windows: [{name: a, start: '00:00', end: '24:00'}]\nmultipliers: {annual_average: {a: 1.0}}\n"
        "provenance: assumption\nverified: false\n", encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="billing_demand"):
        config.load_tariff("bare")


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


_TARIFF = ("id: t\nbilling_basis: kvah\nenergy_rs_per_kvah: 8\ndemand_rs_per_kva_month: {rate}\n"
           "wheeling_rs_per_kvah: {{value: {wheeling}, provenance: assumption}}\n"
           "billing_demand:\n  md_window: {{from: '{start}', to: '{end}', provenance: assumption}}\n"
           "  floor_frac_of_contract: {{value: {frac}, provenance: assumption}}\n"
           "  days_per_month: {{value: {days}, provenance: assumption}}\n"
           "windows: [{{name: a, start: '00:00', end: '24:00'}}]\nmultipliers: {{annual_average: {{a: 1.0}}}}\n"
           "provenance: assumption\nverified: false\n")
_GOOD = dict(rate=600, wheeling=0.8, start="06:00", end="22:00", frac=0.75, days=30)


@pytest.mark.parametrize("change, message", [
    ({}, None), (dict(rate=-1), "demand_rs_per_kva_month"), (dict(wheeling=-0.1), "wheeling"), (dict(frac=1.5), "floor_frac"),
    (dict(days=20), "days_per_month"), (dict(start="22:00", end="06:00"), "md_window"),
])
def test_tariff_demand_and_wheeling_values_are_checked(tmp_path, monkeypatch, change, message):
    (tmp_path / "tariffs").mkdir()
    (tmp_path / "tariffs" / "t.yaml").write_text(_TARIFF.format(**{**_GOOD, **change}), encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    if message is None:
        assert config.load_tariff("t").billing_floor_frac == 0.75
    else:
        with pytest.raises(ValueError, match=message):
            config.load_tariff("t")


# ---------------------------------------------------------------- config/costs.yaml (write-up only)
def _costs_with(tmp_path, monkeypatch, body: str):
    (tmp_path / "costs.yaml").write_text(body, encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    return config.load_costs()


def _kit(low: str, high: str) -> str:
    return f"provenance: assumption\nsensing_kit_installed_low_rs: {low}\nsensing_kit_installed_high_rs: {high}\n"


def test_costs_load_as_tagged_rupees():
    costs = config.load_costs()
    low, high = costs["sensing_kit_installed_low_rs"], costs["sensing_kit_installed_high_rs"]
    assert (low.value, high.value, low.unit) == (200_000.0, 500_000.0, "₹")
    assert low.provenance == high.provenance == "assumption"


@pytest.mark.parametrize("low, high", [
    ("200000", "{value: 500000, provenance: assumption}"),                                      # untagged
    ("{value: 0, provenance: assumption}", "{value: 500000, provenance: assumption}"),
    ("{value: 600000, provenance: assumption}", "{value: 500000, provenance: assumption}"),     # out of order
    ("{value: 200000, provenance: assumption}", "{value: .inf, provenance: assumption}"),
])
def test_costs_that_make_no_sense_are_refused(tmp_path, monkeypatch, low, high):
    with pytest.raises(ValueError):
        _costs_with(tmp_path, monkeypatch, _kit(low, high))


def test_a_missing_cost_is_refused(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="missing"):
        _costs_with(tmp_path, monkeypatch, "provenance: assumption\n")
