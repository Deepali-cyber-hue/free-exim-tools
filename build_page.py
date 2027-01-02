"""Puts web/ and the sample into one file, company-report.html, that opens without installing anything.

Run after changing web/, shipment_file.py or report_page.py: python3 build_page.py
"""
import json
import re
from pathlib import Path

import report_page
import shipment_file

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "company-report.html"


def script():
    """web/report.js with the column names and styles shared with the Python version filled in."""
    code = (ROOT / "web" / "report.js").read_text(encoding="utf-8")
    for name, value in (("COLUMNS", shipment_file.COLUMNS), ("STYLE", report_page.STYLE), ("TIPS", report_page.SCRIPT)):
        code, n = re.subn(rf"/\*{name}\*/.*?/\*END\*/", lambda _, v=value: json.dumps(v), code)
        assert n == 1, name
    return code


def build():
    page = (ROOT / "web" / "page.html").read_text(encoding="utf-8")
    parts = {"{{STYLE}}": report_page.STYLE, "{{REPORT}}": script(),
             "{{APP}}": (ROOT / "web" / "app.js").read_text(encoding="utf-8"),
             "{{SAMPLE}}": (ROOT / "sample" / "shipments_sample.csv").read_text(encoding="utf-8")}
    for mark, text in parts.items():
        assert page.count(mark) == 1, mark
        page = page.replace(mark, text)
    return page


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"Saved {OUT}")
