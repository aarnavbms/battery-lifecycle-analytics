"""Windows battery report import: a real laptop battery through the same assessment."""
import pytest

from batterylife.config import ROOT, RESULTS_DIR
from batterylife.service import analysis, battery_report

SAMPLE = ROOT / "data" / "samples" / "sample_laptop_battery_report.html"


def report(rows, design="50,000 mWh", full="40,000 mWh", cycles="300"):
    hist = "".join(f'<tr><td><span class="date">{d}</span><span class="date"> - {d}</span></td>'
                   f"<td>{f} mWh</td><td>50,000 mWh</td></tr>" for d, f in rows)
    return (f"<html><body><table><tr><td>NAME</td><td>TEST PACK</td></tr>"
            f"<tr><td>DESIGN CAPACITY</td><td>{design}</td></tr><tr><td>FULL CHARGE CAPACITY</td><td>{full}</td></tr>"
            f"<tr><td>CYCLE COUNT</td><td>{cycles}</td></tr></table>"
            f"<table><thead><tr><td>PERIOD</td><td>FULL CHARGE CAPACITY</td><td>DESIGN CAPACITY</td></tr></thead>{hist}</table>"
            f"<table><thead><tr><td>PERIOD</td><td>AT FULL CHARGE</td><td>AT DESIGN CAPACITY</td></tr></thead>"
            f"<tr><td>2026-01-01</td><td>3:00:00</td><td>4:00:00</td></tr></table></body></html>").encode()


def test_parse_sample():
    rep = battery_report.parse(SAMPLE.read_bytes())
    assert rep["name"] == "DELL 5YHR496" and rep["cycle_count"] == 412
    assert rep["design_mwh"] == 54000 and rep["full_mwh"] == 44212
    assert len(rep["history"]) == 12                       # life-estimate table is not mistaken for history
    assert "serial" not in " ".join(rep).lower()


def test_cycle_axis_and_units():
    rep = battery_report.parse(report([("2025-01-01", "50,000"), ("2025-07-01", "45,000"), ("2026-01-01", "40,000")]))
    df, rated, notes = battery_report.to_frame(rep, voltage=10.0)
    assert rated == pytest.approx(5.0)
    assert list(df["cycle"]) == [0.0, 149.0, 300.0]       # 300 x 181/365 = 148.8; spread over the 300 reported cycles by time
    assert df["capacity_ah"].iloc[-1] / rated == pytest.approx(0.8)


def test_no_cycle_count_grades_on_health_only():
    raw = report([("2025-01-01", "48,000"), ("2026-01-01", "36,000")], full="36,000 mWh", cycles="-")
    s = battery_report.summary(battery_report.parse(raw))
    assert s["soh"] == pytest.approx(0.72) and s["cycles_to_60"] is None
    assert s["grade"] == "B"


def test_not_a_report():
    with pytest.raises(battery_report.ReportError):
        battery_report.parse(b"<html><body><table><tr><td>hello</td></tr></table></body></html>")
    assert not battery_report.looks_like_report(b"cycle,capacity_ah\n1,2.0\n")


@pytest.mark.skipif(not (RESULTS_DIR / "summary.json").exists(), reason="run `python -m batterylife run` first")
def test_report_through_upload_path():
    out = analysis.analyse_only(SAMPLE.read_bytes(), "battery-report.html", 0.0)
    r = out["results"][0]
    assert out["battery_report"]["cycle_count"] == 412
    assert r["soh"] == pytest.approx(44212 / 54000, abs=1e-4)    # latest reading, not a smoothed one
    assert r["soh_hi"] - r["soh_lo"] == pytest.approx(0.06, abs=1e-3)
    assert r["grade"] in "AB" and r["source"] == "Windows battery report"
