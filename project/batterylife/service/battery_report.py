"""Read a Windows battery report, so a real laptop battery can be assessed.

On any Windows laptop, this command writes the report (no admin rights needed):

    powercfg /batteryreport /output "%USERPROFILE%\\battery-report.html"

The report lists the battery's design capacity, its full-charge capacity now,
its cycle count and a capacity history (full-charge capacity per week or
period). Those are exactly the numbers the assessment needs: health is
full-charge capacity over design capacity, and the history gives the trend.

The report gives energy (mWh), not charge. It is converted to amp-hours with
a nominal pack voltage (11.4 V by default, a common 3-cell laptop pack). Health
and grade do not depend on that voltage, because both capacities use it.

If the report gives a cycle count, each history period is placed on a cycle
axis in proportion to elapsed time (an approximation: it assumes even use).
If not, there is no cycle axis, so no cycles-left forecast is made and the
grade uses health only. The serial number in the report is never read.
"""
from __future__ import annotations

import io
import re
from datetime import date
from html.parser import HTMLParser

import pandas as pd

DEFAULT_VOLTAGE = 11.4
LABELS = {"NAME": "name", "MANUFACTURER": "manufacturer", "CHEMISTRY": "chemistry",
          "DESIGN CAPACITY": "design_mwh", "FULL CHARGE CAPACITY": "full_mwh", "CYCLE COUNT": "cycle_count"}


class ReportError(ValueError):
    """The file is not a readable battery report; the message is safe to show."""


class _Tables(HTMLParser):
    """Collects every table as a list of rows of cell text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self._row, self._cell, self._depth = [], None, None, 0

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([]); self._depth += 1
        elif tag == "tr" and self._depth:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.tables[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _mwh(text: str) -> float | None:
    m = re.search(r"([\d][\d,.\s]*)\s*mWh", text or "", re.I)
    if not m:
        return None
    digits = re.sub(r"[^\d]", "", m.group(1))
    return float(digits) if digits else None


def _int(text: str) -> int | None:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def _dates(text: str) -> list[date]:
    return [date.fromisoformat(d) for d in re.findall(r"\d{4}-\d{2}-\d{2}", text or "")]


def looks_like_report(raw: bytes) -> bool:
    head = raw[:4000].decode("utf-8", "ignore").lower()
    return "<html" in head or "<!doctype" in head or ("battery" in head and "<table" in head)


def parse(raw: bytes) -> dict:
    text = raw.decode("utf-8", "ignore")
    if "FULL CHARGE CAPACITY" not in text.upper() or "DESIGN CAPACITY" not in text.upper():
        raise ReportError("This HTML file is not a Windows battery report. Create one with: "
                          "powercfg /batteryreport /output battery-report.html")
    p = _Tables()
    p.feed(text)

    info: dict = {}
    for table in p.tables:                    # installed batteries: label / value rows (first battery only)
        for row in table:
            if len(row) >= 2 and row[0].strip().upper() in LABELS and LABELS[row[0].strip().upper()] not in info:
                info[LABELS[row[0].strip().upper()]] = row[1]
    design = _mwh(info.get("design_mwh", ""))
    full = _mwh(info.get("full_mwh", ""))
    cycles = _int(info.get("cycle_count", ""))

    history = []
    for table in p.tables:                    # capacity history: PERIOD | FULL CHARGE CAPACITY | DESIGN CAPACITY
        if not table:
            continue
        head = [c.upper() for c in table[0]]
        if len(head) >= 3 and head[0].startswith("PERIOD") and "FULL CHARGE CAPACITY" in head[1] \
                and "DESIGN CAPACITY" in head[2] and "AT" not in head[1].split():
            for row in table[1:]:
                if len(row) < 3:
                    continue
                d, f, dc = _dates(row[0]), _mwh(row[1]), _mwh(row[2])
                if d and f and dc:
                    history.append({"start": d[0], "end": d[-1], "full_mwh": f, "design_mwh": dc})
            break
    if design is None and history:
        design = history[-1]["design_mwh"]
    if full is None and history:
        full = history[-1]["full_mwh"]
    if not design or not full:
        raise ReportError("The report has no design capacity or full-charge capacity. "
                          "Some laptops do not report them; the battery cannot be assessed from this file.")
    if not history:                           # no history table: the current reading is the only point
        today = date.today()
        history = [{"start": today, "end": today, "full_mwh": full, "design_mwh": design}]
    elif history[-1]["full_mwh"] != full:     # the installed-battery figure is newer than the last history period
        last = history[-1]["end"]
        history.append({"start": last, "end": last, "full_mwh": full, "design_mwh": design})
    return {"name": info.get("name") or "Laptop battery", "manufacturer": info.get("manufacturer"),
            "chemistry": info.get("chemistry"), "design_mwh": design, "full_mwh": full,
            "cycle_count": cycles, "history": history}


def to_frame(rep: dict, voltage: float | None = None) -> tuple[pd.DataFrame, float, list[str]]:
    """Rows in the upload format, the rated capacity in Ah, and notes for the result."""
    v = voltage or DEFAULT_VOLTAGE
    h = rep["history"]
    t0 = h[0]["end"]
    days = [(x["end"] - t0).days for x in h]
    span = max(days[-1], 1)
    notes = [f"Read from a Windows battery report: design capacity {rep['design_mwh']:,.0f} mWh, "
             f"full-charge capacity now {rep['full_mwh']:,.0f} mWh, {len(h)} history period(s).",
             f"Energy was converted to charge at {v} V nominal; health and grade do not depend on this value."]
    cyc = rep["cycle_count"]
    if cyc:
        x = [cyc * d / span for d in days] if days[-1] > 0 else [float(cyc)] * len(h)
        notes.append(f"The battery reports {cyc} charge cycles; history periods are spread over them in proportion "
                     "to elapsed time, assuming even use.")
    else:
        x = list(range(1, len(h) + 1))
        notes.append("This laptop does not report a cycle count, so no cycles-left forecast is made and the grade "
                     "uses health only.")
    rows = []
    last = -1.0
    for xi, rec in zip(x, h):
        xi = float(max(round(xi), last + 1))  # strictly increasing whole-number cycle axis
        last = xi
        rows.append({"cell_id": rep["name"], "cycle": xi, "capacity_ah": rec["full_mwh"] / 1000 / v})
    return pd.DataFrame(rows), rep["design_mwh"] / 1000 / v, notes


def to_csv(rep: dict, voltage: float | None = None) -> tuple[bytes, float, list[str]]:
    df, rated, notes = to_frame(rep, voltage)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode(), rated, notes


def summary(rep: dict, voltage: float | None = None) -> dict:
    """Health and grade for the command line (same path as an upload, nothing stored)."""
    from .analysis import _apply_report, analyse_cell
    df, rated, notes = to_frame(rep, voltage)
    res = analyse_cell(df, rated, "other", 1)
    res.pop("_frame")
    _apply_report([res], {"notes": notes, "cycle_count": rep["cycle_count"]})
    return {"battery": rep["name"], "manufacturer": rep["manufacturer"], "chemistry": rep["chemistry"],
            "design_mwh": rep["design_mwh"], "full_charge_mwh": rep["full_mwh"], "cycle_count": rep["cycle_count"],
            "soh": res["soh"], "soh_range": [res["soh_lo"], res["soh_hi"]], "stage": res["stage"],
            "grade": res["grade"], "application": res["application"], "confidence": res["confidence"],
            "recommendation": res["recommendation"],
            "cycles_to_80": (res["rul"].get("to_80") or {}).get("cycles"),
            "cycles_to_60": (res["rul"].get("to_60") or {}).get("cycles"),
            "notes": res["notes"]}
