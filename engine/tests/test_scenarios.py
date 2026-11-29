"""The command line, end to end: committed config → compiled day → dispatch → printed report."""
import pytest

from ushma import scenarios


def run(capsys, *argv):
    code = scenarios.main(list(argv))
    return code, capsys.readouterr().out


def test_report_command(capsys):
    code, out = run(capsys, "report")
    assert code == 0 and "14 batches, 8000 kg fabric" in out and "heat-pump eligible: 42.4 GJ (81%)" in out


def test_dispatch_command_reference_day(capsys):
    code, out = run(capsys, "dispatch")
    assert code == 0
    rows = {line.split()[0]: line for line in out.splitlines() if line.split() and line.split()[0] in
            ("dispatch", "no_heat_pump", "run_on_demand")}
    assert set(rows) == {"dispatch", "no_heat_pump", "run_on_demand"}
    # coal + electricity with wheeling + demand charge (D47); running on demand now costs more than no heat pump
    assert "46,666" in rows["dispatch"] and "48,001" in rows["no_heat_pump"] and "50,336" in rows["run_on_demand"]
    assert "4,007" in rows["dispatch"] and "5,270" in rows["run_on_demand"]            # the demand charge, its own column
    assert "+1,335 Rs/day saved" in out and "+3,670 Rs/day saved" in out
    assert "peak 0.0 GJ" in out                                 # never in the evening peak (D26)
    assert "Billed demand (188 kVA) limits the heat pump in 32 slots" in out
    assert "saved" in out and "kWh saved" not in out            # invariant 2: rupees, never kWh from shifting


def test_dispatch_command_with_a_delay(capsys):
    code, out = run(capsys, "dispatch", "--delay", "B01,B02,B03", "--by", "180")
    assert code == 0 and "After delaying B01, B02, B03 by 180 min:" in out
    assert "changed slots: 48" in out and "cost -11 Rs" in out      # the later day is slightly cheaper under D47


def test_dispatch_command_refuses_an_impossible_delay(capsys):
    code, out = run(capsys, "dispatch", "--delay", "B01", "--by", "420")
    assert code == 1 and "Cannot apply that delay" in out and "overlap on machine 'H2'" in out


def test_dispatch_command_unknown_batch(capsys):
    code, out = run(capsys, "dispatch", "--delay", "B99")
    assert code == 1 and "unknown batch ids ['B99']" in out


def test_dispatch_command_coal_and_month(capsys):
    _, cheap = run(capsys, "dispatch", "--coal", "8")
    assert "coal Rs 8/kg" in cheap and "normal 0.0 GJ, solar 12.9 GJ, peak 0.0 GJ" in cheap
    _, winter = run(capsys, "dispatch", "--month", "11")
    assert "(oct_mar)" in winter


def test_bad_arguments_exit_cleanly(capsys):
    with pytest.raises(SystemExit) as e:
        scenarios.main(["dispatch", "--by", "soon"])
    assert e.value.code == 2


# ------------------------------------------------------------------ generated scenario files (PLAN phase 3)
def test_build_is_deterministic():
    first = {name: scenarios.dump_json(p) for name, p in scenarios.build_payloads().items()}
    second = {name: scenarios.dump_json(p) for name, p in scenarios.build_payloads().items()}
    assert first == second
    assert set(first) == {"reference_day.json", "delay_3h.json", "kva_tight.json", "contract_too_small.json",
                          "planner_grid.json", "evidence.json", "health.json"}


def test_committed_files_are_fresh():
    """data/scenarios/ must equal a fresh build. If this fails: python -m ushma.scenarios build, then commit."""
    import json
    for name, payload in scenarios.build_payloads().items():
        path = scenarios.data_dir() / name
        assert path.exists(), f"{name} is missing from data/scenarios/"
        assert json.loads(path.read_text(encoding="utf-8")) == json.loads(scenarios.dump_json(payload)), \
            f"{name} is stale; run python -m ushma.scenarios build"


def test_build_command_writes_lf_utf8(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("USHMA_DATA_DIR", str(tmp_path))
    code, out = run(capsys, "build")
    assert code == 0 and "reference_day.json" in out
    raw = (tmp_path / "reference_day.json").read_bytes()
    assert b"\r\n" not in raw and raw.endswith(b"\n")
    assert "₹/day".encode("utf-8") in raw                       # symbols kept, not escaped


def test_dump_json_refuses_nan():
    with pytest.raises(ValueError):
        scenarios.dump_json({"x": float("nan")})
