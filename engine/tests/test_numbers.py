"""docs/NUMBERS.md: every figure the deck and write-up may quote, generated from the engine (D47). The committed file must be
what the engine produces now, and every row must carry a provenance tag and a source."""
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
