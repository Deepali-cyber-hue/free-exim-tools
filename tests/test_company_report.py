"""No internet needed. Run: python3 tests/test_company_report.py"""
import csv
import sys
import tempfile
import unittest
import zipfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import company_report  # noqa: E402
import shipment_file  # noqa: E402
import trade_tools as t  # noqa: E402

SAMPLE = ROOT / "sample" / "shipments_sample.csv"
HEAD = ["Arrival Date", "Importer", "Supplier", "Supplier Country", "Weight (KG)"]


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        patch = mock.patch.object(company_report, "REPORTS", self.dir / "reports")
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, rows, name="a.csv", encoding="utf-8", delimiter=","):
        with open(self.dir / name, "w", newline="", encoding=encoding) as f:
            csv.writer(f, delimiter=delimiter).writerows(rows)
        return str(self.dir / name)

    def ask(self, file, **options):
        answer = t.call_tool("company_report", {"file": str(file), **options})
        self.assertTrue(answer["ok"], answer)
        return answer

    def error(self, file, **options):
        answer = t.call_tool("company_report", {"file": str(file), **options})
        self.assertFalse(answer["ok"])
        return answer["error"]


class Sample(Base):
    def test_shares_match_a_separate_count(self):
        answer = self.ask(SAMPLE, company="Demo Pumps")
        with open(SAMPLE) as f:
            bills = {r["Bill of Lading Number"]: r for r in csv.DictReader(f) if r["Importer"] == "DEMO PUMPS INC"}
        end, kilos = date(2026, 12, 15), (Counter(), Counter())
        for r in bills.values():
            age = (end - date.fromisoformat(r["Arrival Date"])).days
            if age < 730:
                kilos[age >= 365][r["Supplier Country"]] += int(r["Weight (KG)"])
        for c in answer["countries"]:
            for share, by in ((c["share_now"], kilos[0]), (c["share_before"], kilos[1])):
                self.assertAlmostEqual(share, 100 * by[c["country"]] / sum(by.values()), delta=0.06)
        self.assertEqual(answer["total_now"], sum(kilos[0].values()))

    def test_findings_tell_the_planted_story(self):
        answer = self.ask(SAMPLE, company="Demo Pumps")
        status = {s["supplier"].split()[1]: s["status"] for s in answer["suppliers"]}
        self.assertEqual((status["NINGBO"], status["RAJKOT"], status["COIMBATORE"]), ("Stopped?", "New", "New"))
        self.assertIn("from China to India", answer["findings"][0]["finding"])
        self.assertEqual([p["supplier"] for p in answer["possible_partners"]], ["DEMO PUNE FORGINGS LTD"])
        self.assertIn("Made-up sample data", Path(answer["report_page"]).read_text())

    def test_list_importers(self):
        self.assertEqual(self.ask(SAMPLE)["importers"][0]["company"], "DEMO PUMPS INC")
        self.assertIn("several companies", self.error(SAMPLE, company="Demo"))
        self.assertIn("not an importer", self.error(SAMPLE, company="Zebra"))


class MessyFiles(Base):
    END = date(2026, 6, 30)

    def rows(self, when=str, supplier="Alpha Foundry Ltd", buyer="Acme Inc", every=30, weight=1000, start=720, stop=0):
        return [[when(self.END - timedelta(days=d)), buyer, supplier, "India", weight] for d in range(start, stop - 1, -every)]

    def test_date_styles_agree(self):
        styles = {"iso": str, "us": lambda d: f"{d:%m/%d/%Y}", "eu": lambda d: f"{d:%d-%m-%Y}", "words": lambda d: f"{d:%d-%b-%Y}",
                  "month first": lambda d: f"{d:%b %d, %Y}", "time": lambda d: f"{d} 00:00:00", "packed": lambda d: f"{d:%Y%m%d}"}
        for name, style in styles.items():
            rows, _ = shipment_file.read(self.write([HEAD, *self.rows(style)]))
            self.assertEqual(rows[-1]["date"], self.END, name)
            self.assertEqual(rows[0]["date"], self.END - timedelta(days=720), name)

    def test_unclear_dates_are_not_guessed(self):
        file = self.write([HEAD, ["03/04/2026", "Acme", "Alpha", "India", 5]])
        self.assertIn("day_first", self.error(file, company="Acme"))
        self.assertEqual(self.ask(file, company="Acme", day_first="yes")["report_date"], "2026-04-03")
        self.assertEqual(self.ask(file, company="Acme", day_first="no")["report_date"], "2026-03-04")
        mixed = self.write([HEAD, ["13/04/2026", "Acme", "Alpha", "India", 5], ["04/13/2026", "Acme", "Alpha", "India", 5]])
        self.assertIn("mixes", self.error(mixed, company="Acme"))

    def test_title_rows_other_names_and_encodings(self):
        body = [["My export"], [], ["ETA", "Buyer", "Who Ships", "Gross Weight"], ["2026-06-01", "Acmé", "Béton", "1,000 KG"]]
        file = self.write(body, encoding="cp1252", delimiter=";")
        self.assertIn("Who Ships", self.error(file, company="Acme"))
        answer = self.ask(file, company="Acme", columns="supplier=Who Ships")
        self.assertEqual((answer["suppliers"][0]["supplier"], answer["total_now"]), ("Béton", 1000))
        self.assertIn("Column not in the file", self.error(file, columns="supplier=Nope"))

    def test_repeats_master_bills_and_spellings(self):
        head = ["Date", "BOL Number", "Master BOL Number", "Consignee", "Shipper", "Weight", "Weight Unit"]
        file = self.write([head, ["2026-01-02", "H1", "M1", "ACME INC.", "Alpha Co., Ltd", 1, "MT"],
                           ["2026-01-02", "H1", "M1", "ACME INC.", "Alpha Co., Ltd", 1, "MT"],
                           ["2026-01-02", "M1", "", "ACME INC.", "Some Freight Ltd", 1, "MT"],
                           ["2026-02-02", "H2", "", "Acme, Inc", "ALPHA CO LTD", 1000, "kg"]])
        answer = self.ask(file, company="acme")
        self.assertEqual((answer["shipments_now"], answer["total_now"], len(answer["suppliers"])), (2, 2000, 1))

    def test_hidden_names_are_not_a_supplier(self):
        rows = self.rows(supplier="Not Available") + self.rows(supplier="", start=700)
        answer = self.ask(self.write([HEAD, *rows]), company="Acme")
        self.assertEqual([s["supplier"] for s in answer["suppliers"]], ["(name hidden)"])
        self.assertFalse(any("rely" in f["finding"] for f in answer["findings"]))

    def test_pieces_are_not_weight(self):
        file = self.write([["Date", "Importer", "Supplier", "Quantity", "Unit"], ["2026-01-02", "Acme", "Alpha", 500, "PCS"]])
        self.assertEqual(self.ask(file, company="Acme")["shares_measured_by"], "shipments")
        file = self.write([["Date", "Importer", "Supplier", "Gross Weight KG", "Quantity", "Unit"],
                           ["2026-01-02", "Acme", "Alpha", 70, 500, "PCS"], ["2026-01-03", "Acme", "Alpha", 30, 2, "MT"]])
        self.assertEqual(self.ask(file, company="Acme")["total_now"], 100)

    def test_short_or_thin_files_do_not_claim_changes(self):
        short = self.ask(self.write([HEAD, *self.rows(every=10, start=90)]), company="Acme")
        self.assertIsNone(short["compared_with"])
        thin = self.ask(self.write([HEAD, *self.rows(every=300)]), company="Acme")
        self.assertTrue(any("too few" in n for n in thin["notes"]))
        for answer in (short, thin):
            self.assertEqual({s["status"] for s in answer["suppliers"]}, {None})

    def test_renamed_supplier_is_flagged(self):
        rows = self.rows(supplier="Alpha Foundry Ltd", stop=200) + self.rows(supplier="Alfa Foundry Ltd", start=190)
        self.assertTrue(any("may be one supplier" in n for n in self.ask(self.write([HEAD, *rows]), company="Acme")["notes"]))

    def test_price_needs_one_currency(self):
        head = HEAD + ["Value", "Currency"]
        one = self.ask(self.write([head, ["2026-01-02", "Acme", "Alpha", "India", 100, 250, "USD"]]), company="Acme")
        self.assertEqual(one["suppliers"][0]["value_per_weight_unit"], 2.5)
        two = self.write([head, ["2026-01-02", "Acme", "Alpha", "India", 100, 250, "USD"],
                          ["2026-01-03", "Acme", "Alpha", "India", 100, 9000, "INR"]])
        self.assertIsNone(self.ask(two, company="Acme")["suppliers"][0]["value_per_weight_unit"])
        self.assertIn("several currencies", self.error(two, company="Acme", measure="value"))

    def test_unnamed_product_is_not_a_finding(self):
        rows = [[*r, ""] for r in self.rows(weight=100, stop=366) + self.rows(weight=900, start=360)]
        answer = self.ask(self.write([HEAD + ["Product Description"], *rows]), company="Acme")
        self.assertGreater(answer["products"][0]["growth_percent"], 100)
        self.assertFalse(any("buying more" in f["finding"] for f in answer["findings"]))

    def test_page_escapes_file_contents(self):
        bad = '<script>alert(1)</script>"><img src=x>'
        html = Path(self.ask(self.write([HEAD, ["2026-01-02", bad, bad, bad, 5]]), company="script alert 1 script img src x")
                    ["report_page"]).read_text()
        self.assertNotIn("<img", html)
        self.assertEqual(html.count("<script>"), 1)

    def test_unusable_files_are_explained(self):
        (self.dir / "a.xls").write_bytes(b"x")
        (self.dir / "a.xlsx").write_bytes(b"x")
        for name, words in (("a.xls", "save it as"), ("a.xlsx", "password"), ("none.csv", "No file")):
            self.assertIn(words, self.error(self.dir / name))
        self.assertIn("readable date", self.error(self.write([HEAD, ["soon", "Acme", "Alpha", "India", 5]])))
        self.assertIn("Columns seen", self.error(self.write([["a", "b"], ["1", "2"]])))
        self.assertIn("Columns seen: none", self.error(self.write([])))

    def test_excel(self):
        cells = [["A1", "Arrival Date"], ["B1", "Consignee Name"], ["D1", "Shipper Name"], ["E1", "HS Code"]], \
                [["A2", 46174], ["B2", "Acme & Co"], ["D2", "Alpha"], ["E2", 90121]]
        sheet = "".join("<row>" + "".join(
            f'<c r="{r}"><v>{v}</v></c>' if isinstance(v, int) else f'<c r="{r}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
            for r, v in row) + "</row>" for row in cells)
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        with zipfile.ZipFile(self.dir / "a.xlsx", "w") as z:
            z.writestr("xl/workbook.xml", f"<workbook {ns}/>")
            z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{sheet}</sheetData></worksheet>")
        rows, _ = shipment_file.read(self.dir / "a.xlsx")
        self.assertEqual((rows[0]["date"], rows[0]["importer"], rows[0]["supplier"], rows[0]["hs"]),
                         (date(2026, 6, 1), "Acme & Co", "Alpha", "090121"))


if __name__ == "__main__":
    unittest.main()
