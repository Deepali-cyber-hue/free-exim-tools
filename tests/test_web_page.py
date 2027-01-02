"""The browser page must give the same reports as the Python tool. Needs Node. Run: python3 tests/test_web_page.py"""
import csv
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import build_page  # noqa: E402
import company_report  # noqa: E402

FILES = 150
RUN = """
;(async () => {
  const fs = require('fs'), out = {};
  for (const path of JSON.parse(fs.readFileSync(0, 'utf8'))) {
    const name = path.split('/').pop();
    try {
      const file = readShipments(name, await openFile(name, new Uint8Array(fs.readFileSync(path))));
      const importers = has(file.found, 'importer') ? listImporters(file.rows) : [{key: null, company: ''}];
      out[path] = importers.map(x => [x.company, reportBody(analyse(file, x.key), false)]);
    } catch (e) { if (!(e instanceof Problem)) throw e; out[path] = {problem: e.message}; }
  }
  fs.writeSync(1, JSON.stringify(out));
})();
"""


def messy(path, seed):
    """A random file: odd headers, date styles, gaps, repeats, hidden names, several lines per bill, several units."""
    r = random.Random(seed)
    suppliers = [(n, r.choice(["China", "INDIA", "viet nam", "US", "", "Italy"])) for n in r.sample([
        "Alpha Foundry Co., Ltd", "ALPHA FOUNDRY LTD", "Alfa Foundry", "Béton & Fils S.A.", "N/A", "", "Ocean Freight Ltd", "宁波铸造",
        "To the order of Bank X", "Sunrise Castings Pvt Ltd", "Delta <b>Forge</b>", "O'Neil Metals"], r.randint(1, 8))]
    buyers = ["Acme Inc", "ACME, INC.", "Acme Tools LLC", "Zeta \"Z\" Corp", "", "Omega"][:r.randint(1, 6)]
    goods = [(r.choice(["7325.10", "732510", "84", "901.21", "", "7307.91, 8483.10"]), d) for d in
             ["CAST IRON COVERS", "Steel flanges, forged", "", "Pumps & parts"]]
    style = r.choice([str, lambda d: f"{d:%m/%d/%Y}", lambda d: f"{d:%d-%b-%y}", lambda d: f"{d:%d.%m.%Y}"])
    weight, unit = r.choice([("Weight (KG)", None), ("Gross Weight", ["kg", "LBS", "MT"]), ("Weight", None), ("Quantity", ["PCS", "KGS"]),
                             ("Gross Weight LB", None)])
    full, days = r.choice([1, 1, .95, .6]), r.choice([60, 300, 500, 760, 1100])
    head = ["Arrival Date", "BOL Number", "Master BOL Number", "Consignee Name", "Shipper", "Country of Origin", "HS Code", "Goods Description",
            weight, "Weight Unit" if weight != "Quantity" else "Unit", "Total Value USD" if seed % 2 else "Value", "Port of Lading",
            "Port of Unlading", "Carrier"]
    rows, end = [], date(2026, 11, 20)
    for i in range(r.choice([3, 30, 150, 400])):
        s, country = r.choice(suppliers)
        when, buyer = end - timedelta(days=int(days * r.random() ** r.choice([1, 2]))), r.choice(buyers)
        bill = r.choice([f"B{i}", f"B{i}", "", f"b-{i}"])
        for _ in range(r.choice([1, 1, 1, 3])):
            hs, product = r.choice(goods)
            amount = r.choice([r.randint(1, 30000), f"{r.randint(1000, 90000):,}", round(r.random() * 900, 2)]) if r.random() < full else ""
            rows.append([style(when), bill, f"B{i - 1}" if r.random() < .05 and i else "", buyer, s, country, hs, product, amount,
                         r.choice(unit) if unit else "", round(r.random() * 5000, 2) if r.random() < .8 else "",
                         r.choice(["Ningbo", "Mundra", ""]), r.choice(["Houston", "New York"]), r.choice(["LINE A", "LINE B", ""])])
        if r.random() < .1:
            rows.append(list(rows[-1]))
        if r.random() < .03:
            rows.append(["soon", *rows[-1][1:]])
    keep = [0, 4] + sorted(r.sample([1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13], r.randint(6, 12)))
    with open(path, "w", newline="", encoding=r.choice(["utf-8", "utf-8-sig", "utf-16"])) as f:
        w = csv.writer(f, delimiter=r.choice(",;\t"))
        if r.random() < .3:
            w.writerows([["Shipment export"], []])
        w.writerows([row[i] for i in keep] for row in [head, *rows])


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class SameAsPython(unittest.TestCase):
    def test_reports_match(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(company_report, "REPORTS", Path(d) / "r"), \
                mock.patch.object(company_report, "SAMPLE", Path(d) / "none"):
            files = [build_page.ROOT / "sample" / "shipments_sample.csv"]
            for seed in range(FILES):
                files.append(Path(d) / f"f{seed}.csv")
                messy(files[-1], seed)
            code = Path(d) / "run.js"
            code.write_text(build_page.script() + RUN, encoding="utf-8")
            run = subprocess.run(["node", str(code)], input=json.dumps([str(f) for f in files]), capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr[-2000:])
            web, compared, refused = json.loads(run.stdout), 0, 0
            for file in files:
                theirs = web[str(file)]
                try:
                    listed = company_report.report(str(file))
                except ValueError as e:
                    self.assertIn("problem", theirs, (file.name, str(e)))
                    refused += 1
                    continue
                names = [x["company"] for x in listed["importers"]] if "importers" in listed else [""]
                self.assertNotIn("problem", theirs, file.name)
                self.assertEqual([n for n, _ in theirs], names, file.name)
                for name, body in theirs:
                    answer = listed if "importers" not in listed else company_report.report(str(file), name)
                    page = Path(answer["report_page"]).read_text(encoding="utf-8")
                    mine = re.search(r"<main>(.*)</main>", page, re.S)[1]
                    # the same zero can be written -0.0 or 0.0 in a drawing path
                    tidy = lambda s: re.sub(r"-0\.0(?!\d)", "0.0", s)  # noqa: E731
                    a, b = tidy(mine), tidy(body)
                    at = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                    with self.subTest(file=file.name, company=name):
                        self.assertTrue(a == b, f"Python: {a[max(0, at - 60):at + 60]!r}\nPage:   {b[max(0, at - 60):at + 60]!r}")
                    compared += a == b
            print(f"{compared} reports identical, {refused} unreadable files refused by both")

    def test_page_is_up_to_date(self):
        self.assertEqual(build_page.OUT.read_text(encoding="utf-8"), build_page.build(), "Run python3 build_page.py")


if __name__ == "__main__":
    unittest.main()
