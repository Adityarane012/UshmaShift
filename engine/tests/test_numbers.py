"""docs/NUMBERS.md: every figure the deck and write-up may quote, generated from the engine (D47). The committed file must be
what the engine produces now, and every row must carry a provenance tag and a source."""
import json
import re
from pathlib import Path

import pytest

from ushma import config, numbers, scenarios
from ushma.types import PROVENANCES

DOC = Path(__file__).resolve().parents[2] / "docs" / "NUMBERS.md"


@pytest.fixture(scope="module")
def text():
    return scenarios.numbers_text()


def _rows(text):
    """Table rows as cell lists, header and separator rows left out."""
    out = []
    for line in text.splitlines():
        if line.startswith("|") and not re.match(r"^\|[-| :]+\|$", line):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if "Tag" not in cells:
                out.append(cells)
    return out


def test_the_committed_file_is_what_the_engine_produces_now(text):
    committed = DOC.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert committed == text, "run: python -m ushma.scenarios numbers"


def test_every_row_has_a_value_a_tag_and_a_source(text):
    rows = _rows(text)
    assert len(rows) > 60
    for cells in rows:
        assert len(cells) == 4, cells
        name, value, tag, source = cells
        assert name and value and source, cells
        assert tag in PROVENANCES, cells


def test_the_headline_figures_are_the_engines(text):
    for figure in ("₹651", "₹796", "₹941", "₹737", "134.9 kVA", "448 kW_th", "₹14.7 lakh", "₹10.5 lakh", "187.5 kVA",
                   "₹0.81", "p.100", "pp.76-77", "Reg. 3.2"):
        assert figure in text, figure


def test_the_energy_only_golden_figures_are_labelled_as_such(text):
    block = text[text.index("Energy-only reference"):]
    for figure in ("₹581", "₹726", "₹872", "₹38.3 lakh"):
        assert figure in block, figure


def test_the_sensitivity_covers_the_four_cases(text):
    for label in ("150 kVA", "250 kVA", "350 kVA", "no floor"):
        assert label in text, label


def test_a_missing_evaluation_report_is_refused_rather_than_left_blank():
    with pytest.raises(ValueError, match="evaluation"):
        numbers.numbers_markdown(scenarios.build_payloads(), {"250": None}, config.load_tariff("msedcl_ht1"),
                                 config.load_plant())


def test_the_health_section_gives_the_early_forecast_and_the_latest_one(text):
    """Both, so the early estimate's miss stays visible beside the one the demo shows."""
    block = text[text.index("## 9. Equipment health"):]
    assert "First day on which a cleaning date can be given" in block
    assert "Latest day with a cleaning date" in block and "as forecast on the latest such day" in block


# ---------------------------------------------------------------- section 10: what the write-up quotes
def _find(text, name):
    rows = [c for c in _rows(text) if c[0] == name]
    assert len(rows) == 1, (name, rows)
    return rows[0]


def test_a_change_and_a_yearly_figure_are_plain_arithmetic():
    assert numbers.change_frac(20.0, 15.0) == pytest.approx(-0.25)
    assert numbers.change_frac(10.0, 11.0) == pytest.approx(0.10)
    assert numbers.per_year(1000.0, 330) == pytest.approx(330_000.0)
    assert numbers.per_year(-5.0, 330) == pytest.approx(-1650.0)


@pytest.mark.parametrize("before, after", [(0.0, 1.0), (-1.0, 1.0), (float("nan"), 1.0), (float("inf"), 1.0),
                                           (1.0, float("nan")), (1.0, float("inf"))])
def test_a_change_from_nothing_is_refused(before, after):
    with pytest.raises(ValueError):
        numbers.change_frac(before, after)


@pytest.mark.parametrize("per_day, days", [(1.0, 0), (1.0, -3), (1.0, 367), (float("nan"), 330)])
def test_an_impossible_year_is_refused(per_day, days):
    with pytest.raises(ValueError):
        numbers.per_year(per_day, days)


def _planner():
    path = DOC.parents[1] / "data" / "scenarios" / "reference_day.json"
    return json.loads(path.read_text(encoding="utf-8"))["planner"]


@pytest.mark.parametrize("name, series, key", [
    ("Energy per kg of fabric, change after fixes and recovery", "sec_mj_per_kg", "s12"),
    ("Energy per kg of fabric, change with the recommended heat pump", "sec_mj_per_kg", "s3_recommended"),
    ("Energy per kg of fabric, change with the full design", "sec_mj_per_kg", "s3"),
    ("CO₂ a year, change after fixes and recovery", "co2_t_per_year", "s12"),
    ("CO₂ a year, change with the recommended heat pump", "co2_t_per_year", "s3_grid_recommended"),
    ("CO₂ a year, change with the full design", "co2_t_per_year", "s3_grid"),
    ("CO₂ a year, change with the full design on own solar", "co2_t_per_year", "s3_pv"),
])
def test_each_change_is_against_the_plant_as_it_runs_today(text, name, series, key):
    values = _planner()[series]
    expected = (values[key]["value"] - values["base"]["value"]) / values["base"]["value"] * 100
    cells = _find(text, name)
    assert cells[1] == f"{expected:.0f} %" and cells[2] == "estimated"
    assert "against today" in cells[3]


def test_the_yearly_savings_follow_from_the_engines_figures(text):
    planner, plant, report = _planner(), config.load_plant(), config.load_evaluation_report()
    days = plant.operating_days_per_year
    coal = _find(text, "Coal saving a year, Stages 1 and 2 together")
    assert coal[1] == f"₹{planner['saving_rs_per_year']['s12']['value'] / 1e5:.1f} lakh a year"
    fuel = planner["fuel_gj_per_day"]
    not_burnt = _find(text, "Coal fuel not burnt a year, Stages 1 and 2 together")
    assert float(not_burnt[1].split()[0].replace(",", "")) == pytest.approx(
        (fuel["base"]["value"] - fuel["s12"]["value"]) * days, abs=1)
    for metric, against in (("vs_no_hp", "no heat pump"), ("vs_run_on_demand", "a heat pump run on demand")):
        median = report["metrics"][f"{metric}.cost_saved_rs.daily_median"]["median"]
        cells = _find(text, f"Dispatch saving a year against {against}: median day × operating days")
        assert cells[1] == f"₹{median * days / 1e5:.1f} lakh a year"
        assert cells[2] == "simulated"                      # a simulated day times an assumed count stays simulated
        assert f"{days} operating days" in cells[3]


def test_the_kit_cost_is_an_unquoted_assumption_from_config(text):
    costs = config.load_costs()
    assert sorted(costs) == ["sensing_kit_installed_high_rs", "sensing_kit_installed_low_rs"]
    for name, label in (("sensing_kit_installed_low_rs", "Sensing kit installed, low estimate"),
                        ("sensing_kit_installed_high_rs", "Sensing kit installed, high estimate")):
        assert costs[name].provenance == "assumption" and "quote" in costs[name].source
        cells = _find(text, label)
        assert cells[1] == f"₹{costs[name].value / 1e5:.1f} lakh" and cells[2] == "assumption"
        assert "quote" in cells[3]
    block = text[text.index("## 10."):]
    assert "no payback" in block and "Stages 1 and 2" in block    # their equipment cost is not modelled: said so


def test_missing_costs_are_refused_rather_than_left_blank():
    with pytest.raises(ValueError, match="costs"):
        numbers.numbers_markdown(scenarios.build_payloads(), config.load_evaluation_sensitivity(),
                                 config.load_tariff("msedcl_ht1"), config.load_plant(), decision={"x": 1})


def test_the_compiled_bath_heat_is_listed_apart_from_the_planners_low_temperature_share(text):
    """Demo step 1 quotes the Recipes screen. Its share is of bath heat only, so it must not read like the planner's input."""
    path = DOC.parents[1] / "data" / "scenarios" / "reference_day.json"
    totals = json.loads(path.read_text(encoding="utf-8"))["demand"]["totals"]
    for name, key in (("Bath heat in the compiled day", "bath_heat_gj_per_day"),
                      ("of which a heat pump may serve, preheat included", "eligible_gj_per_day")):
        cells = _find(text, name)
        assert cells[1] == f"{totals[key]['value']:.1f} GJ/day" and cells[2] == totals[key]["provenance"]
    share = _find(text, "Share of the compiled bath heat a heat pump may serve")
    assert share[1] == f"{totals['eligible_share']['value'] * 100:.0f} %" and share[2] == "simulated"
    preheat = config.load_plant().max_preheat_temp_c
    assert f"up to {preheat:.0f} °C" in share[3] and "not the planner's" in share[3]
