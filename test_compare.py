import json
import unittest
from pathlib import Path

from compare import compare
from diagnostics import diagnose
from simulator import build_result


class ComparisonTests(unittest.TestCase):
    def load(self, name):
        return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))

    def test_compare(self):
        a = self.load("config_A.json")
        b = self.load("config_B.json")
        report = compare(build_result([a, b]), a["name"], b["name"])
        self.assertEqual(len(report["rows"]), 12)
        row = next(
            r
            for r in report["rows"]
            if r["profile"] == "investor" and r["metric"] == "mean_goal_day"
        )
        self.assertEqual(row["delta"], 1)

    def test_same_economy(self):
        with self.assertRaises(ValueError):
            compare({}, "A", "A")

    def test_scenarios(self):
        for filename, code in [("expensive_item", "no_purchases"), ("late_goal", "late_purchases")]:
            config = json.loads(
                (Path(__file__).parent / "scenarios" / (filename + ".json")).read_text(
                    encoding="utf-8"
                )
            )
            warnings = diagnose(build_result([config]))
            self.assertIn(code, [w["code"] for w in warnings])

    def test_missing_purchase_day(self):
        a = self.load("config_A.json")
        b = self.load("config_B.json")
        b["item"]["price"] = 1000
        report = compare(build_result([a, b]), a["name"], b["name"])
        for row in report["rows"]:
            if row["metric"] == "mean_goal_day":
                self.assertIsNone(row["delta"])


if __name__ == "__main__":
    unittest.main()
