import unittest

from scripts.pilot import summarize


class Pilot(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {
                "case": code,
                "stage": stage,
                "consumer_seconds": seconds,
                "owner_seconds": seconds,
                "review_seconds": seconds,
                "expected_links": 5,
                "found_links": 4 if stage == "before" else 5,
                "false_links": 1 if stage == "before" else 0,
                "cards": 3,
                "current_cards": 2,
            }
            for code, t in (("T1", 60), ("T2", 90), ("T3", 240))
            for stage, seconds in (("before", t), ("after", t // 2))
        ]

    def test_metrics(self):
        report = summarize(self.rows)
        self.assertEqual(report["before"]["median_seconds"]["consumer_seconds"], 90)
        self.assertEqual(report["after"]["median_seconds"]["consumer_seconds"], 45)
        self.assertEqual(report["before"]["link_coverage_pct"], 80)
        self.assertEqual(report["before"]["false_matches_pct"], 20)
        self.assertEqual(report["after"]["current_cards_pct"], 66.67)

    def test_incomplete_pairs(self):
        with self.assertRaises(ValueError):
            summarize(self.rows[:-1])
        with self.assertRaises(ValueError):
            summarize(self.rows + self.rows[:1])
        self.rows[0]["expected_links"] = 8
        with self.assertRaises(ValueError):
            summarize(self.rows)

    def test_unknown_denominator(self):
        for r in self.rows:
            r.update(found_links=0, false_links=0)
        self.assertIsNone(summarize(self.rows)["after"]["false_matches_pct"])
