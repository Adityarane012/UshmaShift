"""The provenance rule (D31) and the tagged number types."""
import itertools

import pytest

from ushma.types import PROVENANCES, Valued, ValuedSeries, derive_provenance

STRENGTH = {"measured": 4, "benchmark": 3, "simulated": 2, "estimated": 1, "assumption": 0}


@pytest.mark.parametrize("tags, expected", [
    (["measured"], "measured"),
    (["measured", "measured"], "measured"),
    (["benchmark"], "benchmark"),                    # a unit conversion of a published factor
    (["benchmark", "assumption"], "estimated"),      # the planner's case
    (["measured", "benchmark"], "estimated"),
    (["simulated"], "simulated"),
    (["simulated", "assumption", "benchmark"], "simulated"),   # the dispatcher's case
    (["measured", "simulated"], "simulated"),
    (["assumption"], "estimated"),                   # derived from an assumption is an estimate
    (["estimated", "assumption"], "estimated"),
])
def test_rule(tags, expected):
    assert derive_provenance(tags) == expected


def test_nothing_is_ever_upgraded_to_measured_or_benchmark():
    """Over every combination of input tags: measured needs all-measured, benchmark needs all-benchmark."""
    for r in range(1, 4):
        for combo in itertools.combinations_with_replacement(PROVENANCES, r):
            out = derive_provenance(combo)
            if out == "measured":
                assert set(combo) == {"measured"}
            if out == "benchmark":
                assert set(combo) == {"benchmark"}
            assert out != "assumption"                # an output is never itself an assumption
            if out != "simulated":
                assert STRENGTH[out] <= min(STRENGTH[t] for t in combo) or out == "estimated"


def test_bad_input():
    with pytest.raises(ValueError, match="at least one input"):
        derive_provenance([])
    with pytest.raises(ValueError, match="unknown provenance"):
        derive_provenance(["sourced"])


def test_tagged_types_reject_unknown_tags():
    ValuedSeries((1.0, 2.0), "kW_th", "simulated")
    with pytest.raises(ValueError):
        ValuedSeries((1.0,), "kW_th", "derived")
    with pytest.raises(ValueError):
        Valued(1.0, "kW_th", "guess")
