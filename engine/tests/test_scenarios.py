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
    assert "30,013" in rows["dispatch"] and "33,674" in rows["no_heat_pump"] and "32,867" in rows["run_on_demand"]
    assert "peak 0.0 GJ" in out                                 # never in the evening peak (D26)
    assert "Heat pump at full capacity (645 kW_th) in 59 slots" in out
    assert "saved" in out and "kWh saved" not in out            # invariant 2: rupees, never kWh from shifting


def test_dispatch_command_with_a_delay(capsys):
    code, out = run(capsys, "dispatch", "--delay", "B01,B02,B03", "--by", "180")
    assert code == 0 and "After delaying B01, B02, B03 by 180 min:" in out
    assert "changed slots:" in out and "cost +" in out


def test_dispatch_command_refuses_an_impossible_delay(capsys):
    code, out = run(capsys, "dispatch", "--delay", "B01", "--by", "420")
    assert code == 1 and "Cannot apply that delay" in out and "overlap on machine 'H2'" in out


def test_dispatch_command_unknown_batch(capsys):
    code, out = run(capsys, "dispatch", "--delay", "B99")
    assert code == 1 and "unknown batch ids ['B99']" in out


def test_dispatch_command_coal_and_month(capsys):
    _, cheap = run(capsys, "dispatch", "--coal", "8")
    assert "coal Rs 8/kg" in cheap and "normal 0.0 GJ, solar 18.6 GJ, peak 0.0 GJ" in cheap
    _, winter = run(capsys, "dispatch", "--month", "11")
    assert "(oct_mar)" in winter


def test_bad_arguments_exit_cleanly(capsys):
    with pytest.raises(SystemExit) as e:
        scenarios.main(["dispatch", "--by", "soon"])
    assert e.value.code == 2
