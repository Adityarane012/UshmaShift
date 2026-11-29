"""Engine results → tagged JSON (invariant 5, D31). Uses the reference payload built once per session."""
import json
import math
from pathlib import Path

import pytest
import yaml

from ushma import config, payloads
from ushma.types import Valued

CONFIG = Path(__file__).resolve().parents[2] / "config"


@pytest.fixture(scope="module")
def built(plant, tariff, recipe_book, ref_plan):
    spec = config.load_scenario_config()
    tag = config.recipes_provenance()
    out = {sid: payloads.scenario_payload(sid, s, plant, tariff, recipe_book, tag, ref_plan)
           for sid, s in spec["scenarios"].items()}
    out["planner_grid"] = payloads.planner_grid_payload(spec["planner_grid"], plant, tariff, tag)
    return out


@pytest.fixture(scope="module")
def ref(built):
    return built["reference_day"]


def walk_tagged(obj, path="$"):
    """Yield (path, tagged dict) for every Valued / ValuedSeries in a payload."""
    if isinstance(obj, dict):
        if {"unit", "provenance", "source"} <= set(obj) and ("value" in obj or "values" in obj):
            yield path, obj
            return
        for k, v in obj.items():
            yield from walk_tagged(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_tagged(v, f"{path}[{i}]")


# ---------------------------------------------------------------- numbers
def test_num_rounds_and_cleans():
    assert payloads.num(1 / 3) == 0.333333333
    assert payloads.num(18916595.012897678) == 18916595.0
    assert payloads.num(-0.0) == 0.0 and math.copysign(1, payloads.num(-1e-30)) == -1   # tiny stays tiny
    assert payloads.num(-0.0000000000) == 0 and str(payloads.num(-0.0)) == "0.0"
    for bad in (float("nan"), float("inf"), -float("inf")):
        with pytest.raises(ValueError, match="non-finite"):
            payloads.num(bad)


def test_every_number_is_tagged(built):
    for name, payload in built.items():
        assert payloads.untagged_numbers(payload) == [], name


def test_untagged_checker_catches_bare_numbers():
    tagged = {"value": 1.0, "unit": "x", "provenance": "estimated", "source": "s"}
    assert payloads.untagged_numbers({"a": tagged, "slot": 4, "start_min": 30.5, "changed_slots": [1, 2]}) == []
    assert payloads.untagged_numbers({"a": 1.5, "b": [tagged, 2], "c": {"value": 1}, "ok": True}) == \
        ["$.a", "$.b[1]", "$.c.value"]
    assert payloads.untagged_numbers({"changed_slots": [1.5]}) == ["$.changed_slots[0]"]


# ---------------------------------------------------------------- which tag lands where
def test_day_based_outputs_are_simulated(ref):
    d = ref["dispatch"]
    assert d["plan"]["totals"]["cost_rs_per_day"]["provenance"] == "simulated"
    assert d["plan"]["slots"]["hp_kw_th"]["provenance"] == "simulated"
    assert all(p["totals"]["fuel_gj_per_day"]["provenance"] == "simulated" for p in d["baselines"].values())
    assert d["comparison"]["vs_run_on_demand"]["saving_rs_per_day"]["provenance"] == "simulated"
    assert ref["demand"]["eligible_kw_th"]["provenance"] == "simulated"
    assert ref["batches"][0]["kg_fabric"]["provenance"] == "simulated"
    assert ref["batches"][0]["heat_kwh_th"]["provenance"] == "simulated"


def test_planner_and_prices_are_estimated(ref):
    p = ref["planner"]
    shown_as_is = {"$.payback_target_years", "$.demand.contract_demand_kva"}          # raw config values keep their tag
    tagged = {path: t for path, t in walk_tagged(p) if path not in shown_as_is}
    assert tagged and {t["provenance"] for t in tagged.values()} == {"estimated"}   # run hours too (D33)
    assert ref["dispatch"]["plan"]["slots"]["price_rs_per_kwh"]["provenance"] == "estimated"
    assert ref["tariff"]["windows"][0]["price_rs_per_kwh"]["provenance"] == "estimated"
    assert ref["dispatch"]["plan"]["slots"]["demand_non_recipe_kw_th"]["provenance"] == "estimated"


def test_raw_config_keeps_its_own_tag(plant, ref):
    by_field = {i["field"]: i for i in ref["plant"]["inputs"]}
    assert set(by_field) == set(plant.inputs)
    for field, v in plant.inputs.items():
        out = by_field[field]["value"]
        assert (out["provenance"], out["source"], out["unit"]) == (v.provenance, v.source, v.unit)
    assert by_field["grid_ef_t_per_mwh"]["value"]["provenance"] == "benchmark"
    assert ref["planner"]["payback_target_years"]["provenance"] == "assumption"
    step = ref["batches"][0]["steps"][0]
    assert step["target_temp_c"]["provenance"] == config.recipes_provenance()


def test_overrides_carry_their_own_tag(built):
    k = {i["field"]: i for i in built["kva_tight"]["plant"]["inputs"]}["contract_kva"]
    assert k["key"] == "scenarios.kva_tight.overrides.contract_kva"
    assert k["value"]["value"] == 200 and k["value"]["provenance"] == "assumption"
    src = built["kva_tight"]["dispatch"]["plan"]["totals"]["cost_rs_per_day"]["source"]
    assert "scenarios.kva_tight.overrides.contract_kva" in src and "plant.electricity.contract_kva" not in src


def _resolves(key: str, recipe_book, ref_plan) -> bool:
    """True if a source key names something that exists in config/."""
    if key.startswith("plant."):
        node = yaml.safe_load((CONFIG / "plant_reference.yaml").read_text(encoding="utf-8"))
        parts = key.split(".")[1:]
    elif key.startswith("scenarios."):
        node = yaml.safe_load((CONFIG / "scenarios.yaml").read_text(encoding="utf-8"))
        parts = key.split(".")[1:]
        if parts[0] in node["scenarios"]:
            node = node["scenarios"]
    elif key.startswith("tariffs/"):
        name, *parts = key.split(".")
        if not (CONFIG / f"{name}.yaml").exists():
            return False
        node = yaml.safe_load((CONFIG / f"{name}.yaml").read_text(encoding="utf-8"))
    elif key == "health.cleaning_cost_rs":
        return "cleaning_cost_rs" in yaml.safe_load((CONFIG / "health.yaml").read_text(encoding="utf-8"))
    elif key == "detectors.fouling.min_history_days":
        return "min_history_days" in yaml.safe_load((CONFIG / "detectors.yaml").read_text(encoding="utf-8"))["fouling"]
    elif key.startswith("pinch."):
        return key.split(".")[1] in yaml.safe_load((CONFIG / "pinch.yaml").read_text(encoding="utf-8"))
    elif key == "recipes":
        return (CONFIG / "recipes.yaml").exists()
    elif key.startswith("recipes."):
        _, rid, step, field = key.split(".")
        return rid in recipe_book and any(s.name == step for s in recipe_book[rid].steps) and field.endswith("_c")
    elif key == ref_plan.id:
        return (CONFIG / f"{key}.yaml").exists()
    else:
        return False
    for part in parts:
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def test_benchmark_inputs_cite_a_source(ref):
    """A benchmark chip shows its source on hover (UI_BRIEF §4), so every benchmark input needs one."""
    for i in ref["plant"]["inputs"]:
        if i["value"]["provenance"] == "benchmark":
            assert i["value"]["source"], i["field"]


@pytest.fixture(scope="module")
def outputs(built, plant, tariff):
    """Every derived (not raw) tagged number: scenario files, planner grid and request payloads."""
    requests = {
        "plan_solar": payloads.plan_request_payload(plant, tariff, "assumption", coal_rs_per_kg=9,
                                                    payback_target_years=4, run_window="solar", quote_rs=3e6),
        "plan_pv": payloads.plan_request_payload(plant, tariff, "assumption", coal_rs_per_kg=12,
                                                 payback_target_years=6, run_window="pv", month=11),
        # paths the verdict adds: never pays back (payback null), and a quote above breakeven (gap_rs set)
        "plan_peak_quote": payloads.plan_request_payload(plant, tariff, "assumption", coal_rs_per_kg=9,
                                                         payback_target_years=4, run_window="peak", quote_rs=3e6),
        "plan_solar_dear_quote": payloads.plan_request_payload(plant, tariff, "assumption", coal_rs_per_kg=9,
                                                               payback_target_years=4, run_window="solar", quote_rs=9e6),
    }
    everything = {**built, **requests}
    raw = {id(i["value"]) for p in built.values() for i in p.get("plant", {}).get("inputs", [])}
    raw |= {id(g[k]) for g in built["planner_grid"]["points"] for k in ("coal_rs_per_kg", "payback_target_years")}
    raw |= {id(p["planner"]["payback_target_years"]) for p in everything.values() if "planner" in p}
    raw |= {id(p["planner"]["demand"]["contract_demand_kva"]) for p in everything.values() if "planner" in p}
    # the tariff's wheeling and demand values are shown as config states them (D47)
    for p in built.values():
        if "tariff" in p:
            raw.add(id(p["tariff"]["wheeling_rs_per_kvah"]))
            raw |= {id(p["tariff"]["demand"][k])
                    for k in ("rs_per_kva_month", "billing_floor_frac", "billing_days_per_month")}
    # Health: two config values shown as they are
    raw |= {id(p[k]) for p in built.values() if "forecasts" in p for k in ("cleaning_cost", "min_history_days")}
    # Recipe & Pinch: config values shown as they are (config/pinch.yaml and two plant inputs)
    with_pinch = [p["pinch"] for p in built.values() if "pinch" in p]
    raw |= {id(s[k]) for s in with_pinch for k in ("dt_min_k", "effluent_target_temp_c")}
    raw |= {id(s["intensity"][k]) for s in with_pinch for k in ("low_mj_per_kg", "high_mj_per_kg")}
    raw |= {id(s["placement"][k]) for s in with_pinch if s["placement"] for k in ("source_inlet_c", "sink_temp_c")}
    raw |= {id(r["decision"]["quote_rs"]) for r in requests.values() if r["decision"]["quote_rs"]}
    raw |= {id(c["margin"]) for p in built.values() if "dispatch" in p
            for plan in [p["dispatch"]["plan"], *p["dispatch"]["baselines"].values()]
            for c in plan["checks"] if c["id"] == "hp_temperature"}      # the config limit itself
    return [(name, path, t) for name, payload in everything.items() for path, t in walk_tagged(payload)
            if id(t) not in raw and not (t["source"] or "").startswith("recipes.")]


@pytest.fixture(scope="module")
def key_tags(plant, tariff, ref_plan):
    """The tag behind every source key a derived number may name."""
    tags = {config.config_key(f): v.provenance for f, v in plant.inputs.items() if f != "fuel_ef_t_per_gj"}
    tags[f"plant.emission_factors.{plant.fuel_type}_t_per_gj"] = plant.inputs["fuel_ef_t_per_gj"].provenance
    tags["pinch.effluent_target_temp_c"] = config.load_pinch_settings()["effluent_target_temp_c"].provenance
    tags["plant.stage3_heat_pump.run_window"] = plant.hp_run_window_provenance
    tags["plant.machines"] = plant.machines_provenance
    tags["plant.electricity.base_load_shape"] = plant.base_load_shape_provenance
    tags[f"tariffs/{tariff.id}"] = tariff.provenance
    tags[f"tariffs/{tariff.id}.wheeling_rs_per_kvah"] = tariff.inputs["wheeling_rs_per_kvah"].provenance
    tags[f"tariffs/{tariff.id}.billing_demand"] = tariff.inputs["billing_floor_frac"].provenance
    tags["recipes"] = config.recipes_provenance()
    tags[ref_plan.id] = ref_plan.provenance
    scenario_tag = yaml.safe_load((CONFIG / "scenarios.yaml").read_text(encoding="utf-8"))["provenance"]

    def lookup(key: str) -> str:
        if key.startswith("scenarios."):
            return scenario_tag
        if key.startswith("request."):
            return "assumption"                      # typed by the user
        return tags[key]
    return lookup


def test_every_source_names_real_config_keys(outputs, recipe_book, ref_plan):
    """D31: each derived number says which config keys it depends on, and those keys exist.
    Raw config values carry their citation instead (possibly none), and are not checked here."""
    checked = set()
    for name, path, t in outputs:
        assert t["source"], f"{name}{path} has no source"
        for k in t["source"].split(", "):
            if k not in checked and not k.startswith("request."):
                assert _resolves(k, recipe_book, ref_plan), f"{name}{path}: {k!r} is not a config key"
                checked.add(k)
    assert "plant.emission_factors.coal_indian_t_per_gj" in checked
    assert "batch_plan_reference" in checked and "tariffs/msedcl_ht1" in checked


def test_an_assumption_in_the_sources_rules_out_measured_and_benchmark(outputs, key_tags):
    """D33: if any listed input is an assumption, the number cannot be measured or benchmark."""
    for name, path, t in outputs:
        if any(key_tags(k) == "assumption" for k in t["source"].split(", ")):
            assert t["provenance"] not in ("measured", "benchmark"), f"{name}{path}"


def test_every_tag_follows_from_its_listed_sources(outputs, key_tags):
    """The tag and the source list cannot disagree: recompute the tag from the listed keys."""
    from ushma.types import derive_provenance
    for name, path, t in outputs:
        expected = derive_provenance(key_tags(k) for k in t["source"].split(", "))
        assert t["provenance"] == expected, f"{name}{path}: tagged {t['provenance']}, sources say {expected}"


# A computed number can only be measured or benchmark if every input is, which almost never happens here.
# A missing input makes a tag look stronger, so any such result must be listed and justified by hand.
STRONG_DERIVED_ALLOWED: set[str] = set()


def test_no_computed_number_is_measured_or_benchmark_unless_listed(outputs):
    """Catches a missing input, which the two tests above cannot see (D33: heat-pump run hours were
    tagged benchmark because the run-window key was left out of their source list)."""
    strong = {path for _, path, t in outputs if t["provenance"] in ("measured", "benchmark")}
    assert strong <= STRONG_DERIVED_ALLOWED, f"justify or fix: {sorted(strong - STRONG_DERIVED_ALLOWED)[:5]}"


def test_run_hours_depend_on_the_chosen_window(ref, plant, tariff):
    s = ref["planner"]["sizing"]["hp_run_h"]
    assert s["provenance"] == "estimated" and "plant.stage3_heat_pump.run_window" in s["source"]
    for field in ("hp_kw_th", "hp_kw_e", "tank_m3"):
        assert "plant.stage3_heat_pump.run_window" in ref["planner"]["sizing"][field]["source"]
    d = payloads.plan_request_payload(plant, tariff, "assumption", coal_rs_per_kg=9, payback_target_years=4,
                                      run_window="normal")
    assert "request.run_window" in d["planner"]["sizing"]["hp_run_h"]["source"]
    assert "request.run_window" in d["decision"]["net_rs_per_year"]["source"]


def test_tagger_refuses_unknown_inputs(plant, tariff):
    t = payloads.Tagger(plant, tariff, recipes_provenance="assumption")
    with pytest.raises(KeyError, match="unknown inputs"):
        t.derived(1.0, "x", ("no_such_input",))
    with pytest.raises(KeyError, match="unknown inputs"):           # no batch plan given → day outputs refused
        t.derived(1.0, "x", payloads.BATCH)
    with pytest.raises(KeyError, match="cannot override"):
        payloads.Tagger(plant, tariff, recipes_provenance="assumption",
                        overrides={"ghost": (Valued(1.0, "x", "assumption"), "k")})


# ---------------------------------------------------------------- content
def test_reference_numbers_flow_through(ref, plan):
    totals = ref["dispatch"]["plan"]["totals"]
    assert totals["cost_rs_per_day"]["value"] == pytest.approx(46666, abs=1)
    assert totals["demand_charge_rs_per_day"]["value"] == pytest.approx(4007, abs=1)
    assert totals["billed_kva"]["value"] == pytest.approx(187.5)
    none = ref["dispatch"]["baselines"]["no_heat_pump"]["totals"]
    assert none["cost_rs_per_day"]["value"] == pytest.approx(48001, abs=1)
    flip = {c["id"]: c["rs_per_gj_useful"]["value"] for c in ref["planner"]["clock_flip"]}
    assert flip == pytest.approx({"coal_today": 865, "coal_after_fixes": 737, "heat_pump_normal": 796,
                                  "heat_pump_solar": 651, "heat_pump_peak": 941}, abs=1)       # with wheeling (D47)
    assert ref["planner"]["breakeven_capex_rs"]["solar"]["value"] / 1e5 == pytest.approx(14.75, abs=0.05)
    assert ref["planner"]["fuel_gj_per_day"]["s3"]["value"] == pytest.approx(plan.fuel_s3_gj_per_day)


def test_the_energy_only_reference_is_published_beside_it(ref):
    """The SPEC §9 golden view, labelled: no wheeling, no demand charge."""
    r = ref["planner"]["energy_only_reference"]
    costs = {w: v["value"] for w, v in r["window_cost_rs_per_gj"].items()}
    assert costs == pytest.approx({"normal": 726, "solar": 581, "peak": 872}, abs=1)
    assert r["breakeven_capex_rs"]["solar"]["value"] / 1e5 == pytest.approx(38.3, abs=0.2)
    assert r["s3_net_rs_per_year"]["solar"]["value"] / 1e5 == pytest.approx(9.6, abs=0.1)
    assert "wheeling" not in r["window_cost_rs_per_gj"]["solar"]["source"]


def test_free_demand_headroom_is_published(ref):
    d = ref["planner"]["demand"]
    assert d["contract_demand_kva"]["value"] == 250 and d["billing_floor_kva"]["value"] == pytest.approx(187.5)
    assert d["free_headroom_kva"]["value"] == pytest.approx(134.87, abs=0.01)
    assert d["fits_hp_kw_th"]["value"] == pytest.approx(448.4, abs=0.1)
    assert d["billing_floor_kva"]["provenance"] == "estimated"
    assert "tariffs/msedcl_ht1.billing_demand" in d["fits_hp_kw_th"]["source"]
    assert d["headroom_charge_rs_per_year"]["value"] / 1e5 == pytest.approx(10.52, abs=0.01)


def test_comparison_keeps_three_separate_figures(ref):
    """Invariant 2: rupees saved, fuel saved, electricity added. Never 'energy saved'."""
    c = ref["dispatch"]["comparison"]["vs_run_on_demand"]
    assert set(c) == {"saving_rs_per_day", "fuel_saved_gj_per_day", "electricity_added_kwh_per_day",
                      "demand_charge_saved_rs_per_day"}
    assert c["saving_rs_per_day"]["value"] == pytest.approx(3670, abs=1)
    assert c["demand_charge_saved_rs_per_day"]["value"] == pytest.approx(1263, abs=1)   # part of the rupees, not extra
    assert c["electricity_added_kwh_per_day"]["value"] < 0          # the plan buys less electricity than running on demand


def test_heat_pump_heat_by_window(ref):
    w = {k: v["value"] for k, v in ref["dispatch"]["hp_heat_gj_by_window"].items()}
    assert w["peak"] == 0 and w["normal"] == 0 and w["solar"] == pytest.approx(12.9, abs=0.1)   # 448 kW_th x 8 h
    assert sum(w.values()) == pytest.approx(ref["dispatch"]["plan"]["totals"]["hp_heat_gj_per_day"]["value"], rel=1e-6)


def test_overview_ranks_actions_by_net_rupees(ref):
    actions = ref["overview"]["actions"]
    assert [a["rank"] for a in actions] == [1, 2, 3]
    values = [a["net_rs_per_year"]["value"] for a in actions]
    assert values == sorted(values, reverse=True)
    assert [a["id"] for a in actions] == ["boiler_fixes", "effluent_recovery", "heat_pump_and_tank"]


def test_series_have_one_value_per_slot(ref):
    for name, s in ref["dispatch"]["plan"]["slots"].items():
        assert len(s["values"]) == 96, name
    assert len(ref["demand"]["eligible_kw_th"]["values"]) == 96 and ref["demand"]["slot_minutes"] == 15


def test_scenarios_differ_where_they_should(built, ref):
    (group,) = built["delay_3h"]["disruption"]["delays"]
    assert group["batch_ids"] == ["B01", "B02", "B03"]
    assert (group["delay_min"]["value"], group["delay_min"]["unit"], group["delay_min"]["provenance"]) == (180, "min", "simulated")
    assert len(built["delay_3h"]["disruption"]["diff"]["changed_slots"]) > 0
    assert ref["disruption"] is None
    assert any("Billed demand (150 kVA) limits the heat pump" in b          # 0.75 x 200
               for b in built["kva_tight"]["dispatch"]["plan"]["binding"])
    assert built["kva_tight"]["dispatch"]["plan"]["totals"]["peak_kva"]["value"] <= 200 + 1e-6


def test_planner_grid_covers_the_sliders(built, ref):
    g = built["planner_grid"]
    assert len(g["points"]) == 11 * 5 and g["windows"] == ["normal", "solar", "peak", "pv"]
    at_ref = [p for p in g["points"] if p["coal_rs_per_kg"]["value"] == 9 and p["payback_target_years"]["value"] == 4]
    assert len(at_ref) == 1
    assert at_ref[0]["breakeven_capex_rs"]["solar"]["value"] == pytest.approx(
        ref["planner"]["breakeven_capex_rs"]["solar"]["value"])
    cheapest = [p for p in g["points"] if p["coal_rs_per_kg"]["value"] == 7]
    assert all(p["breakeven_capex_rs"]["solar"]["value"] < 0 for p in cheapest)      # "not yet" at ₹7 coal


# ---------------------------------------------------------------- request payloads
def test_plan_request_payback(plant, tariff):
    out = payloads.plan_request_payload(plant, tariff, "assumption", coal_rs_per_kg=9, payback_target_years=4,
                                        run_window="solar", quote_rs=3_000_000)
    d = out["decision"]
    assert d["payback_years"]["value"] == pytest.approx(3_000_000 / d["net_rs_per_year"]["value"])
    assert d["quote_rs"]["provenance"] == "assumption" and "request.quote_rs" in d["payback_years"]["source"]
    assert d["payback_note"] is None


def test_plan_request_never_pays_back(plant, tariff):
    d = payloads.plan_request_payload(plant, tariff, "assumption", coal_rs_per_kg=9, payback_target_years=4,
                                      run_window="peak", quote_rs=3_000_000)["decision"]
    assert d["net_rs_per_year"]["value"] < 0
    assert d["payback_years"] is None and "Never pays back" in d["payback_note"]


def test_plan_request_without_quote_and_pv(plant, tariff):
    d = payloads.plan_request_payload(plant, tariff, "assumption", coal_rs_per_kg=9, payback_target_years=4,
                                      run_window="pv")["decision"]
    assert d["quote_rs"] is None and d["payback_years"] is None and d["payback_note"] is None
    assert d["breakeven_capex_rs"]["value"] / 1e7 == pytest.approx(1.01, abs=0.02)           # SPEC §9 PV case


def test_plan_request_rejects_unknown_window(plant, tariff):
    with pytest.raises(ValueError, match="run_window must be one of"):
        payloads.plan_request_payload(plant, tariff, "assumption", coal_rs_per_kg=9, payback_target_years=4,
                                      run_window="midnight")


# ---------------------------------------------------------------- Phase 4 contract additions (D34)
def _plans(payload):
    d = payload["dispatch"]
    return [d["plan"], d["baselines"]["no_heat_pump"], d["baselines"]["run_on_demand"]]


def test_supply_meets_demand_total_in_every_slot(built):
    """The UI stacks hp→process + tank→process + boiler and draws demand_total over it; they must meet."""
    for name, payload in built.items():
        if name == "planner_grid":
            continue
        for plan in _plans(payload):
            if plan["slots"] is None:
                continue
            s = plan["slots"]
            for i in range(96):
                supply = (s["hp_to_process_kw_th"]["values"][i] + s["tank_to_process_kw_th"]["values"][i]
                          + s["boiler_kw_th"]["values"][i])
                assert supply == pytest.approx(s["demand_total_kw_th"]["values"][i], abs=1e-3), (name, plan["strategy"], i)


def test_demand_total_is_the_same_for_every_strategy(ref):
    totals = [p["slots"]["demand_total_kw_th"]["values"] for p in _plans(ref)]
    assert totals[1] == pytest.approx(totals[0]) and totals[2] == pytest.approx(totals[0])


def test_checks_cover_the_invariants(ref, built):
    checks = {c["id"]: c for c in ref["dispatch"]["plan"]["checks"]}
    ids = ("demand_met", "throughput", "hp_temperature", "within_contract", "contract_headroom")
    assert set(ids) <= set(checks)
    assert all(checks[k]["status"] == "ok" for k in ids)
    for payload in built.values():
        for plan in (_plans(payload) if "dispatch" in payload else []):
            if plan["slots"] is not None:                                  # maximum demand never exceeds the contract
                contract = {i["field"]: i for i in payload["plant"]["inputs"]}["contract_kva"]["value"]["value"]
                assert max(plan["slots"]["plant_kva"]["values"]) <= contract * (1 + 1e-9)
    assert checks["throughput"]["margin"]["value"] == 8000 and checks["throughput"]["margin"]["provenance"] == "simulated"
    assert checks["contract_headroom"]["margin"]["unit"] == "%"
    assert checks["contract_headroom"]["margin"]["value"] == pytest.approx(
        (250 - ref["dispatch"]["plan"]["totals"]["peak_kva"]["value"]) / 2.5, abs=1e-6)
    plan = ref["dispatch"]["plan"]
    assert [c["message"] for c in plan["checks"] if c["id"].startswith("binding_")] == plan["binding"]
    assert [c["message"] for c in plan["checks"] if c["id"].startswith("warning_")] == plan["warnings"]
    tight = {c["id"]: c for c in built["kva_tight"]["dispatch"]["plan"]["checks"]}
    assert tight["within_contract"]["status"] == "ok" and tight["within_contract"]["margin"]["value"] <= 200


def test_infeasible_scenario_has_one_failing_check(built):
    d = built["contract_too_small"]["dispatch"]
    assert d["plan"]["status"] == "infeasible" and d["plan"]["slots"] is None
    assert d["plan"]["checks"] == [{"id": "feasible", "status": "fail", "message": d["plan"]["message"], "margin": None}]
    assert "Contract demand" in d["plan"]["message"]
    # Decision of 24 Nov: a baseline that breaks the contract demand is a bug, so (a) is infeasible here too, like (b).
    for strategy in ("no_heat_pump", "run_on_demand"):
        baseline = d["baselines"][strategy]
        assert baseline["status"] == "infeasible" and baseline["slots"] is None and baseline["totals"] is None
        assert "Contract demand" in baseline["message"]


def test_tank_capacity_is_published(ref, plant):
    from ushma import storage
    cap = ref["dispatch"]["tank_capacity_kwh_th"]
    assert cap["value"] == pytest.approx(storage.capacity_kwh_th(plant.tank_m3, plant.tank_delta_t_k))
    assert cap["provenance"] == "estimated" and cap["unit"] == "kWh_th"

# ---------------------------------------------------------------- Phase 5: verdict, window costs, grid parity (D36)
WINDOWS = ["normal", "solar", "peak", "pv"]


def _plan(plant, tariff, **kw):
    base = dict(coal_rs_per_kg=9, payback_target_years=4, run_window="solar")
    return payloads.plan_request_payload(plant, tariff, "assumption", **{**base, **kw})


def _values(obj):
    """Values, units and tags of a (nested) tagged payload, without the source lists."""
    if isinstance(obj, dict) and "value" in obj:
        return (obj["value"], obj["unit"], obj["provenance"])
    if isinstance(obj, dict):
        return {k: _values(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_values(v) for v in obj]
    return obj


def test_decision_carries_verdict_parts_and_flip(plant, tariff):
    d = _plan(plant, tariff)["decision"]
    assert d["verdict"] == {"state": "go_if_at_most", "gap_rs": None, "reasons": []}
    assert d["size_limit"] == "demand_charge"                              # yes up to 448 kW_th; beyond that, not yet
    assert d["hp_kw_th"]["value"] == pytest.approx(448.4, abs=0.1)
    assert d["planned_hp_kw_th"]["value"] == pytest.approx(644.6, abs=0.1)
    assert d["breakeven_capex_rs"]["value"] / 1e5 == pytest.approx(14.75, abs=0.05)
    assert d["fuel_saved_gj_per_day"]["value"] == pytest.approx(19.93, abs=0.01)
    assert d["electricity_added_kwh_per_day"]["value"] == pytest.approx(1055.8, abs=0.2)
    assert d["demand_charge_rs_per_year"]["value"] == pytest.approx(0, abs=1e-6)
    assert d["planned_demand_charge_rs_per_year"]["value"] == pytest.approx(58.99 * 650 * 12, rel=1e-3)
    assert d["fuel_saved_rs_per_year"]["value"] - d["electricity_cost_rs_per_year"]["value"] - d[
        "demand_charge_rs_per_year"]["value"] == pytest.approx(d["net_rs_per_year"]["value"], abs=1)       # invariant 2
    assert d["flip_coal_rs_per_kg"]["value"] == pytest.approx(7.94, abs=0.01)
    assert d["flip_direction"] == "below"                                                  # coal below ₹7.94 flips it
    assert d["full_size_coal_rs_per_kg"]["value"] == pytest.approx(10.96, abs=0.01)


def test_decision_states_over_coal_and_windows(plant, tariff):
    assert _plan(plant, tariff, coal_rs_per_kg=7.5)["decision"]["verdict"]["state"] == "not_yet"
    d12 = _plan(plant, tariff, coal_rs_per_kg=12)["decision"]
    assert d12["verdict"]["state"] == "go_if_at_most" and d12["size_limit"] is None          # the whole size pays
    assert d12["hp_kw_th"]["value"] == pytest.approx(644.6, abs=0.1) and d12["demand_charge_rs_per_year"]["value"] > 0
    assert d12["breakeven_capex_rs"]["value"] > _plan(plant, tariff)["decision"]["breakeven_capex_rs"]["value"]
    peak = _plan(plant, tariff, run_window="peak", quote_rs=3e6)["decision"]
    assert peak["verdict"]["state"] == "not_yet" and peak["verdict"]["reasons"] == ["window_dearer_than_coal"]
    assert peak["payback_years"] is None and "Never pays back" in peak["payback_note"] and peak["size_limit"] is None
    assert peak["flip_direction"] == "above" and peak["flip_coal_rs_per_kg"]["value"] == pytest.approx(11.49, abs=0.01)
    go = _plan(plant, tariff, quote_rs=1e6)["decision"]
    assert go["verdict"]["state"] == "go" and go["verdict"]["gap_rs"] is None and go["payback_years"]["value"] < 4


def test_quote_above_breakeven_gives_the_gap_in_rupees(plant, tariff):
    d = _plan(plant, tariff, quote_rs=9e6)["decision"]
    gap = d["verdict"]["gap_rs"]
    assert d["verdict"]["state"] == "go_if_at_most"
    assert gap["value"] == pytest.approx(9e6 - d["breakeven_capex_rs"]["value"], abs=1)
    assert gap["unit"] == "₹" and gap["provenance"] == "estimated"
    assert "request.quote_rs" in gap["source"] and "request.coal_rs_per_kg" in gap["source"]


def test_window_costs_are_the_clock_flip_costs(ref):
    p = ref["planner"]
    flip = {c["id"].removeprefix("heat_pump_"): c["rs_per_gj_useful"] for c in p["clock_flip"] if c["id"].startswith("heat_pump_")}
    assert set(p["window_cost_rs_per_gj"]) == set(WINDOWS) and set(flip) == {"normal", "solar", "peak"}
    for w, v in flip.items():
        assert p["window_cost_rs_per_gj"][w]["value"] == v["value"]
        assert p["window_cost_rs_per_gj"][w]["source"] == v["source"]          # one function, same number, same sources
    assert p["window_cost_rs_per_gj"]["pv"]["value"] == pytest.approx(327.0, abs=0.5)
    assert "plant.stage3_heat_pump.pv_rs_per_kwh" in p["window_cost_rs_per_gj"]["pv"]["source"]
    assert "tariffs/msedcl_ht1" not in p["window_cost_rs_per_gj"]["pv"]["source"]


def test_assumption_keys_are_sorted_assumption_inputs(ref, plant, tariff):
    keys = ref["planner"]["assumption_keys"]
    assert keys == sorted(keys) and len(keys) == len(set(keys)) and len(keys) >= 15
    inputs = {i["key"]: i["value"]["provenance"] for i in ref["plant"]["inputs"]}
    for k in keys:
        if k in inputs:                                  # run_window and the machine fleet are tagged outside the register
            assert inputs[k] == "assumption", k
    assert "plant.fuel.price_rs_per_kg" in keys and "plant.stage3_heat_pump.run_window" in keys
    assert "plant.emission_factors.coal_indian_t_per_gj" not in keys       # a benchmark, not an assumption
    typed = _plan(plant, tariff)["planner"]["assumption_keys"]
    assert "request.coal_rs_per_kg" in typed and "request.run_window" in typed


def test_overview_heat_pump_action_has_its_verdict(built, ref):
    acts = {a["id"]: a for a in ref["overview"]["actions"]}
    assert acts["heat_pump_and_tank"]["verdict"] == "go_if_at_most"
    assert acts["boiler_fixes"]["verdict"] is None and acts["effluent_recovery"]["verdict"] is None


def test_grid_equals_the_request_for_every_point_and_window(built, plant, tariff):
    """Offline mode trusts the grid, so each point must say what the live engine would (values and states)."""
    grid = built["planner_grid"]
    assert grid["windows"] == WINDOWS
    for pt in grid["points"]:
        coal, years = pt["coal_rs_per_kg"]["value"], pt["payback_target_years"]["value"]
        for w in WINDOWS:
            d = _plan(plant, tariff, coal_rs_per_kg=coal, payback_target_years=years, run_window=w)["decision"]
            assert pt["s3_net_rs_per_year"][w]["value"] == pytest.approx(d["net_rs_per_year"]["value"], rel=1e-9)
            assert pt["breakeven_capex_rs"][w]["value"] == pytest.approx(d["breakeven_capex_rs"]["value"], rel=1e-9)
            for key in ("hp_kw_th", "fuel_saved_gj_per_day", "fuel_saved_rs_per_year", "electricity_added_kwh_per_day",
                        "electricity_cost_rs_per_year", "demand_charge_rs_per_year", "planned_net_rs_per_year"):
                assert pt[key][w]["value"] == pytest.approx(d[key]["value"], rel=1e-9, abs=1e-6), (key, coal, w)
            assert pt["size_limit"][w] == d["size_limit"]
            assert pt["verdict_state"][w] == d["verdict"]["state"]
            assert pt["flip_direction"][w] == d["flip_direction"]
            assert grid["flip_coal_rs_per_kg"][w]["value"] == pytest.approx(d["flip_coal_rs_per_kg"]["value"], rel=1e-12)
            assert grid["planned_hp_kw_th"][w]["value"] == pytest.approx(d["planned_hp_kw_th"]["value"], rel=1e-9)
            full = grid["full_size_coal_rs_per_kg"].get(w)
            assert (full is None) == (d["full_size_coal_rs_per_kg"] is None)
            assert full is None or full["value"] == pytest.approx(d["full_size_coal_rs_per_kg"]["value"], rel=1e-9)


def test_coal_independent_fields_are_identical_at_any_coal_price(plant, tariff):
    """Offline composes the grid (₹ items) with reference_day (everything else): that is only sound if
    nothing else moves with the coal price."""
    lo, hi = _plan(plant, tariff, coal_rs_per_kg=7)["planner"], _plan(plant, tariff, coal_rs_per_kg=12)["planner"]
    for key in ("fuel_gj_per_day", "sizing", "window_cost_rs_per_gj", "demand", "recovered_gj_per_day",
                "hp_heat_gj_per_day", "useful_gj_per_day"):
        assert _values(lo[key]) == _values(hi[key]), key
    # SEC and CO2 at the recommended size do move with the coal price (D47); the staged ones do not
    for key in ("sec_mj_per_kg", "co2_kg_per_kg_fabric"):
        moving = "s3_recommended" if key == "sec_mj_per_kg" else "s3_grid_recommended"
        assert _values({k: v for k, v in lo[key].items() if k != moving}) == _values(
            {k: v for k, v in hi[key].items() if k != moving}), key
    assert lo["saving_rs_per_year"]["s1"]["value"] != hi["saving_rs_per_year"]["s1"]["value"]     # ₹ items do move


def test_grid_flip_markers_sit_where_the_verdict_changes(built):
    """Along the coal axis the state changes at the flip price: below it not_yet, above it go_if_at_most."""
    grid = built["planner_grid"]
    for w in WINDOWS:
        flip = grid["flip_coal_rs_per_kg"][w]["value"]
        for pt in grid["points"]:
            coal = pt["coal_rs_per_kg"]["value"]
            expected = "go_if_at_most" if coal > flip else "not_yet"
            assert pt["verdict_state"][w] == expected, (w, coal, flip)


def test_offline_planner_view_matches_live_for_every_window(built, ref, plant, tariff):
    """PlannerScreen offline = reference_day's planner section + one grid point. Everything it shows from the planner
    section must equal what /plan returns for the same inputs. Sizing is the exception: the heat pump is resized to the
    chosen window's run hours, so only the plant's own window and own PV (which keeps the plant's window) can be shown."""
    own = ref["planner"]["run_window"]
    for pt in built["planner_grid"]["points"]:
        coal, years = pt["coal_rs_per_kg"]["value"], pt["payback_target_years"]["value"]
        for w in WINDOWS:
            live = _plan(plant, tariff, coal_rs_per_kg=coal, payback_target_years=years, run_window=w)["planner"]
            for key in ("fuel_gj_per_day", "window_cost_rs_per_gj"):
                assert _values(ref["planner"][key]) == _values(live[key]), (key, w)
            assert len(ref["planner"]["assumption_keys"]) == len(live["assumption_keys"]), w
            if w in (own, "pv"):
                assert _values(ref["planner"]["sizing"]) == _values(live["sizing"]), w
            else:
                assert _values(ref["planner"]["sizing"]) != _values(live["sizing"]), w     # why it cannot be shown offline


# ---------------------------------------------------------------- review of D47
def test_sec_and_co2_at_the_recommended_size(ref):
    """448 of 645 kW_th: between the Stages 1-2 figure and the full design (docs/NUMBERS.md section 5)."""
    p = ref["planner"]
    assert p["sec_mj_per_kg"]["s3_recommended"]["value"] == pytest.approx(10.03, abs=0.01)
    assert p["co2_t_per_year"]["s3_grid_recommended"]["value"] == pytest.approx(2660, abs=1)
    assert p["co2_kg_per_kg_fabric"]["s3_grid_recommended"]["value"] == pytest.approx(1.007, abs=0.002)


def test_a_contract_with_no_room_is_not_blamed_on_the_coal_price(built):
    action = next(a for a in built["contract_too_small"]["overview"]["actions"] if a["id"] == "heat_pump_and_tank")
    assert action["verdict"] == "not_yet" and action["size_limit"] == "contract_demand"


def test_the_size_and_the_demand_lists_name_what_decides_them(ref, plant, tariff):
    """The paid price, wheeling included, decides whether the part or the whole is recommended; the billing rule decides which
    slots count for the plant's own demand."""
    d = _plan(plant, tariff)["decision"]
    for field in ("hp_kw_th", "fuel_saved_gj_per_day", "electricity_added_kwh_per_day"):
        assert "tariffs/msedcl_ht1.wheeling_rs_per_kvah" in d[field]["source"], field
    for field in ("base_md_kva", "contract_allows_hp_kw_th"):
        assert "tariffs/msedcl_ht1.billing_demand" in ref["planner"]["demand"][field]["source"], field
