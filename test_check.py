"""Run with python3 -B -m unittest -v in the project directory."""

import unittest
from pathlib import Path

from check import audit, report


ROOT = Path(__file__).resolve().parent
DAY = "2099-03-02"
SESSIONS = "date,state\n" + DAY + ",open\n"
HEADER = "date,source,open,high,low,close,volume\n"
BASE = "12,14,10,13,80"
OTHER = "12,14,10,13,81"


def quotes(*pairs):
    return HEADER + "".join(f"{DAY},{source},{bar}\n" for source, bar in pairs)


class QuoteTests(unittest.TestCase):
    def test_fixture(self):
        days = (ROOT / "sessions.csv").read_text(encoding="utf-8")
        prices = (ROOT / "quotes.csv").read_text(encoding="utf-8")
        expected = [
            ("02", "ok"), ("03", "review"), ("04", "review"),
            ("05", "review"), ("06", "review"), ("09", "ok"),
            ("10", "blocked"), ("11", "blocked"), ("12", "blocked"),
            ("13", "halted"), ("16", "blocked"), ("17", "ok"),
        ]
        result = audit(days, prices)
        self.assertEqual([(r["date"], r["status"]) for r in result],
                         [("2099-03-" + d, s) for d, s in expected])
        for r in result:
            self.assertIsInstance(r["rows"], dict)
            self.assertIsInstance(r["agree"], list)
            if r["status"] in ("review", "blocked"):
                self.assertTrue(r["issues"])
        for i, sources in enumerate(["ABC", "AB", "AC", "AB", "BC", "ABC"]):
            self.assertCountEqual(result[i]["agree"], list(sources))

    def test_full_row_consensus_only(self):
        # Each field has a majority, but no two sources agree on a full bar.
        prices = quotes(("A", "11,14,10,13,80"),
                        ("B", "12,14,10,12,80"),
                        ("C", "12,14,10,13,81"))
        self.assertEqual(audit(SESSIONS, prices)[0]["status"], "blocked")

    def test_decimal_comparison(self):
        prices = quotes(("A", "12.00,14,10,13.00,80"), ("B", BASE), ("C", BASE))
        self.assertEqual(audit(SESSIONS, prices)[0]["status"], "ok")
        different = "12,14,10,13.00000000000000001,80"
        result = audit(SESSIONS, quotes(("C", different), ("B", BASE), ("A", BASE)))[0]
        self.assertEqual(result["status"], "review")
        self.assertCountEqual(result["agree"], ["A", "B"])

    def test_duplicate_source_is_excluded(self):
        for other in [BASE, OTHER]:
            with self.subTest(other=other):
                prices = quotes(("A", BASE), ("B", BASE), ("A", other), ("C", BASE))
                result = audit(SESSIONS, prices)[0]
                self.assertEqual(result["status"], "review")
                self.assertCountEqual(result["agree"], ["B", "C"])
                self.assertTrue(result["issues"])
        prices = quotes(("A", BASE), ("A", BASE), ("B", BASE))
        self.assertEqual(audit(SESSIONS, prices)[0]["status"], "blocked")

    def test_invalid_values_are_not_votes(self):
        for invalid in ["0,14,10,13,80", "12,14,-1,13,80", "15,14,10,13,80",
                        "12,14,10,9,80", "12,10,14,13,80", "12,14,10,,80",
                        "12,14,10,NaN,80", "12,Infinity,10,13,80",
                        "12,14,10,13,8.5", "12,14,10,13,-1"]:
            with self.subTest(invalid=invalid):
                prices = quotes(("A", BASE), ("B", invalid), ("C", BASE))
                row = audit(SESSIONS, prices)[0]
                self.assertEqual(row["status"], "review")
                self.assertTrue(row["issues"])
                self.assertCountEqual(row["agree"], ["A", "C"])
                prices = quotes(("A", invalid), ("B", invalid), ("C", BASE))
                self.assertEqual(audit(SESSIONS, prices)[0]["status"], "blocked")

    def test_two_sources(self):
        flat = "11,11,11,11,0"
        for pairs, expected in [
            ([("A", flat), ("B", flat)], "ok"),
            ([("A", BASE), ("B", OTHER)], "blocked"),
            ([("B", BASE)], "blocked"),
        ]:
            with self.subTest(pairs=pairs):
                row = audit(SESSIONS, quotes(*pairs), sources=("A", "B"))[0]
                self.assertEqual(row["status"], expected)

    def test_four_sources_require_three_matching_bars(self):
        for values, expected in [
            ([BASE] * 4, "ok"),
            ([BASE, BASE, OTHER, BASE], "review"),
            ([BASE, BASE, BASE], "review"),
            ([BASE, BASE, OTHER, OTHER], "blocked"),
            ([BASE, BASE, OTHER], "blocked"),
            ([BASE, BASE], "blocked"),
        ]:
            with self.subTest(values=values):
                pairs = zip("ABCD", values)
                row = audit(SESSIONS, quotes(*pairs), sources=tuple("ABCD"))[0]
                self.assertEqual(row["status"], expected)

    def test_structural_errors(self):
        valid = quotes(("A", BASE))
        for days, prices in [
            ("date,state\n", HEADER),
            (SESSIONS + DAY + ",open\n", valid),
            (SESSIONS.replace("state", "flag"), valid),
            (SESSIONS.replace("open", "closed"), valid),
            (SESSIONS.replace(DAY, "2099-02-30"), HEADER),
            (SESSIONS, valid.replace("volume", "amount")),
            (SESSIONS, valid.replace(DAY, "2099-03-03")),
            (SESSIONS, valid.replace(DAY, "2099-02-30")),
            (SESSIONS, quotes(("D", BASE))),
            (SESSIONS, quotes(("A", "12,14,10,13"))),
        ]:
            with self.subTest(days=days, prices=prices), self.assertRaises(ValueError):
                audit(days, prices)
        for sources in [("A", "A", "B"), ("A",), ()]:
            with self.subTest(sources=sources), self.assertRaises(ValueError):
                audit(SESSIONS, valid, sources=sources)


    def test_report_is_reproducible(self):
        days = (ROOT / "sessions.csv").read_text(encoding="utf-8")
        prices = (ROOT / "quotes.csv").read_text(encoding="utf-8")
        page = report(audit(days, prices), sample=True)
        self.assertEqual(page, (ROOT / "demo.html").read_text(encoding="utf-8"))
        self.assertEqual(page.count("<details "), 12)
        self.assertIn("C 收盘价不同", page)

    def test_report_escapes_source_names_and_bad_values(self):
        prices = quotes(("<X>", "12,14,10,<b>,80"), ("B", BASE))
        page = report(audit(SESSIONS, prices, ("<X>", "B")))
        self.assertNotIn("<X>", page)
        self.assertIn("&lt;X&gt;", page)
        self.assertIn("&lt;b&gt;", page)
        self.assertNotIn("虚构样本", page)

    def test_calendar_and_halt_conflict(self):
        halt = SESSIONS.replace("open", "halted")
        self.assertEqual(audit(halt, HEADER)[0]["status"], "halted")
        result = audit(halt, quotes(("A", BASE), ("B", BASE), ("C", BASE)))[0]
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["agree"], [])
        self.assertEqual(audit(SESSIONS, HEADER)[0]["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
