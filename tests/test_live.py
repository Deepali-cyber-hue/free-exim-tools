"""Asks the real sources, skipping saved replies. Run: python3 tests/test_live.py"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import trade_tools as t  # noqa: E402


class Live(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(t, "CACHE", Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)

    def ask(self, tool, **arguments):
        answer = t.call_tool(tool, arguments)
        self.assertTrue(answer["ok"], answer)
        return answer

    def test_market_size(self):
        answer = self.ask("market_size", hs_code="7325", partner="India", year=2024)
        self.assertAlmostEqual(answer["partner"]["value_usd"] / 1e6, 260.4, delta=15)
        self.assertGreater(answer["total_value_usd"], answer["partner"]["value_usd"])

    def test_us_duty_code(self):
        line = self.ask("us_duty", query="7325.10.00.10")["lines"][0]
        self.assertIn("Manhole covers", line["description"])
        self.assertTrue(line["normal_rate"])

    def test_us_duty_words(self):
        lines = self.ask("us_duty", query="cast iron manhole cover")["lines"]
        self.assertTrue(any(x["hts_code"].startswith("7325.10") for x in lines), lines)

    def test_tariff_notices(self):
        self.assertTrue(self.ask("tariff_notices", query="section 232 steel derivative")["found"])

    def test_screen_party(self):
        answer = self.ask("screen_party", name="Huawei Technologies")
        self.assertEqual(answer["status"], "possible_match")
        self.assertGreater(answer["names_checked"], 20_000)
        self.assertEqual(self.ask("screen_party", name="Zzyqx Brambleworth Pottery")["status"], "no_match_found")

    def test_canadian_importers(self):
        answer = self.ask("canadian_importers", hs_code="7325", country="India")
        self.assertIn("ONTARIO UTILITY CASTINGS INC.", {c["company"] for c in answer["companies"]})


if __name__ == "__main__":
    unittest.main()
