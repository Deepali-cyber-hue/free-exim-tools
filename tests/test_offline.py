"""No internet needed. Run: python3 tests/test_offline.py"""
import json
import os
import sqlite3
import struct
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import importers  # noqa: E402
import trade_tools as t  # noqa: E402


def record(kind, body):
    head = bytes([kind]) if kind < 128 else bytes([kind & 0xFF, kind >> 8])
    size, out = len(body), b""
    while True:
        out += bytes([(size & 0x7F) | (0x80 if size > 0x7F else 0)])
        size >>= 7
        if not size:
            return head + out + body


def workbook(path, rows, extra=b""):
    sheet = b""
    for r in rows:
        sheet += record(0, b"\0" * 17)
        for col, value in enumerate(r):
            cell = struct.pack("<II", col, 0)
            if isinstance(value, str):
                sheet += record(62, cell + b"\0" + struct.pack("<I", len(value)) + value.encode("utf-16-le"))
            elif value is not None:
                sheet += record(5, cell + struct.pack("<d", value))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/worksheets/sheet1.bin", sheet + extra)


HEADER = importers.COLUMNS + ["DATA_YEAR"]
ROWS = [["732510", "ACME CASTINGS INC.", "India", "Inde", "Ontario", "Ontario", "Maple", "L6A 4P5", 2024.0],
        ["732599", "ACME CASTINGS INC.", "India", "Inde", "Ontario", "Ontario", "Maple", "L6A 4P5", 2024.0],
        ["732599", "BÉTON 100% LTÉE", "China", "Chine", "Quebec", "Québec", "Lévis", None, 2024.0],
        ["848180", "TEXAS VALVES", "India", "Inde", "Texas", "Texas", "Houston", None, 2024.0]]


class ImporterFile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file, self.db = Path(folder.name) / "a.xls", Path(folder.name) / "a.sqlite"

    def search(self, **query):
        with mock.patch.object(importers, "connect", lambda: sqlite3.connect(self.db)):
            return t.call_tool("canadian_importers", query)

    def test_search(self):
        workbook(self.file, [HEADER, *ROWS])
        self.assertEqual(importers.build(self.file, self.db), 4)
        found = self.search(hs_code="73.25", country="india")
        self.assertEqual(found["total_companies"], 1)
        self.assertEqual(found["companies"][0]["hs_codes"], ["732510", "732599"])
        self.assertFalse(self.search(company="texas")["companies"][0]["based_in_canada"])
        self.assertEqual(self.search(company="100%")["companies"][0]["city"], "Lévis")
        self.assertEqual(self.search(company="%")["total_companies"], 1)  # a literal %, not "everything"
        self.assertEqual(self.search(hs_code="7325999000")["total_companies"], 2)
        self.assertIn("India", self.search(hs_code="7325", country="Indai")["error"])
        self.assertFalse(self.search(country="India")["ok"])

    def test_bad_file_keeps_old_lookup(self):
        workbook(self.file, [HEADER, *ROWS])
        importers.build(self.file, self.db)
        good = self.db.read_bytes()
        for rows, extra in [([["wrong"], *ROWS], b""), ([HEADER, ["73", "X", "India"]], b""),
                            ([HEADER, *ROWS], record(7, b"\0" * 12))]:
            workbook(self.file, rows, extra)
            with self.assertRaises(ValueError):
                importers.build(self.file, self.db)
            self.assertEqual(self.db.read_bytes(), good)
        self.assertEqual(sorted(p.name for p in self.db.parent.iterdir()), ["a.sqlite", "a.xls"])

    def test_missing_file_says_what_to_run(self):
        with self.assertRaisesRegex(FileNotFoundError, "python3 importers.py"):
            importers.build(self.file, self.db)


class Duty(unittest.TestCase):
    LINES = [{"htsno": "7325", "indent": "0", "description": "Cast articles:"},
             {"htsno": "7325.10.00", "indent": "1", "description": "Of iron", "general": "Free", "other": "10%",
              "footnotes": [{"columns": ["general"], "value": "See 9903.01.01. "}]},
             {"htsno": "7325.10.00.10", "indent": "2", "description": "Manhole covers", "general": ""},
             {"htsno": "", "indent": "1", "description": "Other:"},
             {"htsno": "7325.99.50.00", "indent": "2", "description": "Steel", "general": "2.9%"},
             *({"htsno": f"7303.00.{i}0", "indent": "0", "description": "Pipes of cast iron", "general": "5%"}
               for i in range(1, 9)),
             {"htsno": "9903.01.01", "indent": "0", "description": "Manhole surcharge", "general": "25%"}]
    PAGE = b'href="/x/hts_2025_revision_32_json.json" href="/x/hts_2026_basic_edition_json.json" ' \
           b'href="/x/hts_2026_revision_9_json.json" href="/x/hts_2026_revision_10_json.json"'

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.saved = Path(folder.name) / "us_tariff_schedule.json"
        for change in (mock.patch.object(t, "CACHE", Path(folder.name)), mock.patch.object(t, "TARIFF_MIN_ROWS", 5)):
            change.start()
            self.addCleanup(change.stop)
        self.asked = []

    def site(self, url, **_):
        self.asked.append(url.rsplit("/", 1)[-1])
        return self.PAGE if url == t.TARIFF_EDITIONS else json.dumps(self.LINES).encode()

    def duty(self, query):
        with mock.patch.object(t, "_download", side_effect=self.site):
            return t.call_tool("us_duty", {"query": query})

    def test_rate_and_description_are_inherited(self):
        line = self.duty("7325.10.00.10")["lines"][0]
        self.assertEqual((line["normal_rate"], line["tariff_footnotes"]), ("Free", ["See 9903.01.01."]))
        self.assertEqual(line["description"], "Cast articles > Of iron > Manhole covers")
        line = self.duty("73259950")["lines"][0]
        self.assertEqual((line["description"], line["normal_rate"]), ("Cast articles > Other > Steel", "2.9%"))

    def test_unknown_code_and_warning(self):
        answer = self.duty("7325.10.00.99")
        self.assertIn("showing 73251000 instead", answer["notes"][0])
        self.assertTrue(any("NOT included" in n for n in answer["notes"]))
        self.assertFalse(self.duty("73251")["ok"])


    def test_word_search_favours_the_telling_word(self):
        answer = self.duty("cast iron manhole gizmo")
        self.assertEqual(answer["lines"][0]["hts_code"], "7325.10.00.10")
        self.assertTrue(any("No tariff line mentions: gizmo" in n for n in answer["notes"]))
        self.assertFalse(self.duty("gizmo")["found"])
        self.assertFalse(self.duty("surcharge")["found"])  # chapter 99 is not a product

    def test_newest_edition_is_downloaded_once(self):
        self.assertEqual(self.duty("7325")["tariff_edition"], "2026 revision 10")
        self.duty("7325")
        os.utime(self.saved, (1, 1))  # a day later: check the list, but do not download the same edition again
        self.duty("7325")
        self.assertEqual(self.asked, ["list", "hts_2026_revision_10_json.json", "list"])

    def test_site_down(self):
        down = mock.patch.object(t, "_download", side_effect=t.TradeDataError("site is down"))
        with down:
            self.assertFalse(t.call_tool("us_duty", {"query": "7325"})["ok"])
        self.duty("7325")
        os.utime(self.saved, (1, 1))
        with down:
            answer = t.call_tool("us_duty", {"query": "7325.10"})
        self.assertTrue(answer["found"])
        self.assertIn("the saved one was used", answer["notes"][0])


class Screening(unittest.TestCase):
    def score(self, a, b):
        pair = [(frozenset(w), frozenset(t._trigrams(w))) for w in (t._name_tokens(a), t._name_tokens(b))]
        return t._name_score(*pair)

    def test_scores(self):
        self.assertEqual(self.score("Bank of Kunlun Co. Ltd", "BANK OF KUNLUN CO LTD"), 100)
        for a, b in [("Bank of Kunlin", "Bank of Kunlun"), ("Huawei Technologies India", "Huawei Technologies Co"),
                     ("Huawei", "Huawei Technologies")]:
            self.assertGreaterEqual(self.score(a, b), 75, (a, b))
        self.assertLess(self.score("Ontario Utility Castings", "Ontario Holdings"), 75)

    def test_no_list_is_an_error_not_a_pass(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(t, "CACHE", Path(d)):
            for failure in ({"side_effect": t.TradeDataError("offline")}, {"return_value": b"name\nonly one\n"}):
                with mock.patch.object(t, "_download", **failure):
                    answer = t.call_tool("screen_party", {"name": "Anyone"})
                self.assertFalse(answer["ok"])
                self.assertIn("No screening was done", answer["error"])


class SavedCopies(unittest.TestCase):
    def test_nothing_was_checked_is_said_only_when_true(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        cache = Path(folder.name)
        for change in (mock.patch.object(t, "CACHE", cache), mock.patch.object(t, "SCREENING_MIN_ROWS", 1),
                       mock.patch.object(t.time, "sleep"),
                       mock.patch.object(t.urllib.request, "urlopen", side_effect=urllib.error.URLError("timed out"))):
            change.start()
            self.addCleanup(change.stop)
        duty, screen = ("us_duty", {"query": "7325"}), ("screen_party", {"name": "Acme Castings"})

        self.assertIn("Nothing was checked", t.call_tool(*duty)["error"])
        self.assertIn("No screening was done", t.call_tool(*screen)["error"])

        (cache / "us_tariff_schedule.json").write_text(json.dumps({"edition": "old", "rows": Duty.LINES}))
        (cache / "consolidated_screening_list.csv").write_text(
            "name,alt_names,source,programs,type,addresses,source_list_url\nACME CASTINGS,,Test list,,,,\n")
        for file in cache.iterdir():
            os.utime(file, (1, 1))
        for tool, words in ((duty, "the saved one was used"), (screen, "an older copy was used")):
            answer = t.call_tool(*tool)
            self.assertTrue(answer["ok"], answer)
            self.assertIn(words, answer["notes"][0])
            self.assertIn("timed out", answer["notes"][0])
            self.assertNotIn("Nothing was checked", json.dumps(answer))


class Agent(unittest.TestCase):
    def test_bad_input_is_explained(self):
        for name, args, words in [("nope", {}, "Unknown tool"), ("us_duty", {}, "missing input: query"),
                                  ("us_duty", {"query": "x", "y": 1}, "unknown input: y"),
                                  ("market_size", {"hs_code": "abc"}, "not an HS code"),
                                  ("market_size", {"hs_code": "7325", "year": "soon"}, "whole number")]:
            answer = t.call_tool(name, args)
            self.assertFalse(answer["ok"])
            self.assertIn(words, answer["error"])

    def test_mcp_conversation(self):
        send = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
                {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
                {"id": 3, "method": "tools/call", "params": {"name": "us_duty", "arguments": {}}},
                {"id": 4, "method": "nope"}]
        text = "\n".join(json.dumps({"jsonrpc": "2.0", **m}) for m in send) + "\nnot json\n"
        run = subprocess.run([sys.executable, str(ROOT / "mcp_server.py")], input=text, capture_output=True,
                             text=True, timeout=30, cwd="/")
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4, None])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual({x["name"] for x in replies[1]["result"]["tools"]}, {x["name"] for x in t.TOOLS})
        self.assertTrue(replies[2]["result"]["isError"])
        self.assertEqual((replies[3]["error"]["code"], replies[4]["error"]["code"]), (-32601, -32700))


if __name__ == "__main__":
    unittest.main()
