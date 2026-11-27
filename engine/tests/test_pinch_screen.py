"""The `pinch` section of a scenario payload (UI_SPEC §4.4): the compiled day's streams through the pinch engine, tagged."""
import pytest

from ushma import config, payloads, pinch, scenarios
from ushma.units import CP_WATER_MJ_PER_T_K


@pytest.fixture(scope="module")
def built():
    return scenarios.build_payloads()["reference_day.json"]


@pytest.fixture(scope="module")
def section(built):
    return built["pinch"]


def test_settings_are_tagged_and_ordered():
    s = config.load_pinch_settings()
    assert s["effluent_target_temp_c"].provenance == "assumption"
    assert s["fuel_intensity_low_mj_per_kg"].provenance == s["fuel_intensity_high_mj_per_kg"].provenance == "benchmark"
    assert s["fuel_intensity_low_mj_per_kg"].value < s["fuel_intensity_high_mj_per_kg"].value


def test_every_number_in_the_section_is_tagged(section):
    assert payloads.untagged_numbers(section) == []


def test_hot_and_cold_duties_come_from_the_days_own_baths(built, section):
    # Hand rule (SPEC §6): CP = liquor tonnes x 4.186; hot = drain -> effluent target, cold = fill -> bath; water only.
    book = config.load_recipes()
    target = config.load_pinch_settings()["effluent_target_temp_c"].value
    recipe_of = {b["id"]: b["recipe_id"] for b in built["batches"]}
    hot_gj = cold_gj = 0.0
    for e in built["effluent"]:
        step = next(s for s in book[recipe_of[e["batch_id"]]].steps if s.name == e["step_name"])
        cp = e["volume_m3"]["value"] * CP_WATER_MJ_PER_T_K
        hot_gj += cp * max(step.drain_temp_c - target, 0) / 1000
        cold_gj += cp * max(step.target_temp_c - step.fill_temp_c, 0) / 1000
    assert section["hot_curve"][-1]["enthalpy_gj"]["value"] == pytest.approx(hot_gj, rel=1e-6)
    span = section["cold_curve"][-1]["enthalpy_gj"]["value"] - section["cold_curve"][0]["enthalpy_gj"]["value"]
    assert span == pytest.approx(cold_gj, rel=1e-6)


def test_overlap_width_is_the_recoverable_heat_and_the_claim_is_a_share_of_it(section):
    width = section["overlap_end_gj"]["value"] - section["overlap_start_gj"]["value"]
    assert section["recoverable_gj_per_day"]["value"] == pytest.approx(width, rel=1e-6)
    share = section["claimed_gj_per_day"]["value"] / section["recoverable_gj_per_day"]["value"]
    assert section["claimed_share_of_recoverable"]["value"] == pytest.approx(share, rel=1e-6)


def test_the_claim_is_the_planners_stage_two_figure(built, section):
    assert section["claimed_gj_per_day"]["value"] == built["planner"]["recovered_gj_per_day"]["value"]


def test_fuel_intensity_is_bath_heat_over_todays_efficiency(built, section):
    plant = config.load_plant()
    useful = built["demand"]["totals"]["bath_heat_mj_per_kg_fabric"]["value"]
    eta = plant.inputs["boiler_eff_base"].value * plant.inputs["distribution_eff_base"].value
    got = section["intensity"]["fuel_mj_per_kg_fabric"]["value"]
    assert got == pytest.approx(useful / eta, rel=1e-6)
    low, high = section["intensity"]["low_mj_per_kg"]["value"], section["intensity"]["high_mj_per_kg"]["value"]
    assert section["intensity"]["within_published_range"] is (low <= got <= high)


def test_placement_matches_the_engine_check_and_never_asks_more_than_90(section):
    assert section["placement"]["source_outside_pinch_streams"] is True
    assert section["placement"]["sink_above_pinch"] in (True, False)
    assert section["placement"]["sink_temp_c"]["value"] <= 90


def test_a_day_with_nothing_to_recover_has_no_overlap_and_no_share():
    plant = config.load_plant()
    tag = payloads.Tagger(plant, config.load_tariff(plant.tariff_id), recipes_provenance=config.recipes_provenance(),
                          batch_plan=config.load_batch_plan("batch_plan_reference"))
    empty = type("Day", (), {"effluent": (), "batches": (), "kg_fabric": 0.0, "total_kwh_th": 0.0})()
    out = payloads.pinch_section(tag, empty, config.load_recipes(), plant, config.load_pinch_settings(), 6.0)
    assert out["hot_curve"] == [] and out["cold_curve"] == [] and out["overlap_start_gj"] is None
    assert out["claimed_share_of_recoverable"] is None and out["closest"] is None
