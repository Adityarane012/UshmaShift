"""End to end on the committed files: YAML → plant, recipes, batch plan → compiled day → report.

The pinned numbers are regression pins for config/batch_plan_reference.yaml, not golden values:
if a model change moves them on purpose, update them in the same commit and say why.
"""
import pytest

from ushma import config, recipes, scenarios, simulate
from ushma.units import KWH_PER_GJ


def test_committed_plan_is_the_seeded_plan(plant, recipe_book, ref_plan):
    """D22: the file is generated, never hand-edited. Regenerating from its seed gives the same batches."""
    assert ref_plan.seed is not None
    regenerated = simulate.generate_batch_plan(plant, recipe_book, ref_plan.seed, plan_id=ref_plan.id)
    assert regenerated == ref_plan


def test_plan_file_round_trips(ref_plan, tmp_path, monkeypatch):
    (tmp_path / "copy.yaml").write_text(config.dump_batch_plan(ref_plan, "a header\nsecond line"), encoding="utf-8")
    monkeypatch.setenv("USHMA_CONFIG_DIR", str(tmp_path))
    assert config.load_batch_plan("copy") == ref_plan


def test_throughput_and_fibre_mix_match_the_plant(plant, recipe_book, ref_day):
    assert ref_day.kg_fabric == plant.fabric_t_per_day * 1000
    polyester = sum(b.kg_fabric for b in ref_day.batches if recipe_book[b.recipe_id].fibre == "polyester")
    assert polyester == pytest.approx(plant.fibre_mix["polyester"] * 8000)


def test_day_shape(ref_day):
    assert len(ref_day.slots) == 96
    assert [s.slot for s in ref_day.slots] == list(range(96))
    assert len(ref_day.effluent) == sum(len(b.steps) for b in ref_day.batches)
    assert not any(b.wraps_midnight for b in ref_day.batches)
    evening = sum(s.total_kwh_th for s in ref_day.slots[68:])          # 17:00–24:00
    night = sum(s.total_kwh_th for s in ref_day.slots[:36])            # 00:00–09:00
    assert evening > 0 and night > 0      # the "heat has a clock" story needs demand outside solar hours


def test_compiled_heat_sits_inside_the_published_range(plant, plan, ref_day):
    """Benchmark (PROJECT §2, Vasudha 2025): dyeing & finishing uses 10–23 MJ fuel per kg.
    Bath heat alone, at today's efficiency, should land inside it and below the plant's whole heat use."""
    useful_gj = ref_day.total_kwh_th / KWH_PER_GJ
    fuel_mj_per_kg = useful_gj * 1000 / ref_day.kg_fabric / plant.eff_base
    assert 10 <= fuel_mj_per_kg <= 23
    assert fuel_mj_per_kg < plant.fuel_mj_per_kg_fabric
    assert useful_gj < plan.useful_gj_per_day
    # D30: the non-recipe load was fixed from this day, so bath + non-recipe ≈ the planner's useful heat
    assert useful_gj + plant.non_recipe_heat_gj_per_day == pytest.approx(plan.useful_gj_per_day, abs=0.1)


def test_reference_day_pins(ref_day):
    total, eligible = ref_day.total_kwh_th / KWH_PER_GJ, ref_day.eligible_kwh_th / KWH_PER_GJ
    assert total == pytest.approx(52.3, abs=0.1)
    assert eligible == pytest.approx(42.4, abs=0.1)                    # 47.8 before the 80 °C preheat cap (D26)
    assert eligible / total == pytest.approx(0.81, abs=0.01)
    assert len(ref_day.batches) == 14


def test_effluent_volume_is_all_the_liquor(plant, ref_day):
    machines = {m.id: m for m in plant.machines}
    expected = sum(recipes.liquor_t(b.kg_fabric, machines[b.machine_id].liquor_ratio) * len(b.steps)
                   for b in ref_day.batches)
    assert sum(e.volume_m3 for e in ref_day.effluent) == pytest.approx(expected)


def test_report_renders(plant, ref_plan, ref_day):
    text = scenarios.day_report(plant, ref_plan, ref_day)
    assert "8000 kg fabric" in text and "heat-pump eligible" in text
    assert text.count("\nB") == len(ref_plan.batches)
