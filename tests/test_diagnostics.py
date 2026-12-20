import unittest

from economy.diagnostics import best_balance, diagnose
from economy.files import SCENARIOS, read_json
from economy.reports.overview import html_report, simulate
from economy.reports.run_report import CONTROL_CONFIGS, render_report
from economy.simulator import build_result


class DiagnosticsTests(unittest.TestCase):
    def row(self, reached, owned):
        return {
            "summary": [
                {
                    "economy": "test",
                    "profile": "saver",
                    "goal_reached_percent": reached,
                    "item_owned_percent": owned,
                }
            ]
        }

    def test_all_reach_goal_on_time(self):
        self.assertEqual(diagnose(self.row(100, 100)), [])

    def test_nobody_buys_item(self):
        codes = [w["code"] for w in diagnose(self.row(0, 0))]
        self.assertEqual(codes, ["no_purchases"])

    def test_some_buy_late(self):
        codes = [w["code"] for w in diagnose(self.row(25, 100))]
        self.assertEqual(codes, ["low_success", "late_purchases"])

    def test_threshold_is_configurable(self):
        self.assertEqual(
            diagnose(self.row(75, 100), min_success_percent=50),
            [
                {
                    "economy": "test",
                    "profile": "saver",
                    "code": "late_purchases",
                    "severity": "warning",
                    "message": "После срока купили 25% всех игроков.",
                }
            ],
        )
        codes = [w["code"] for w in diagnose(self.row(75, 100), min_success_percent=80)]
        self.assertEqual(codes, ["low_success", "late_purchases"])

    def load(self, name):
        return read_json(SCENARIOS / (name + ".json"))

    def test_six_cases(self):
        cases = {
            "expensive_item": "too_expensive",
            "late_goal": "late_purchases",
            "blocked": "unreachable_goal",
            "scarce": "resource_deficit",
            "surplus": "resource_surplus",
            "leader": "dominant_strategy",
        }
        for file, code in cases.items():
            with self.subTest(file=file):
                signals = diagnose(build_result([self.load(file)]))
                self.assertIn(code, [w["code"] for w in signals])
                self.assertEqual(
                    any(w["severity"] == "critical" for w in signals), file == "blocked"
                )
                if file == "scarce":
                    self.assertIn("low_success", [w["code"] for w in signals])

    def test_control(self):
        result = build_result([self.load("control")])
        self.assertEqual(diagnose(result), [])
        self.assertEqual(diagnose(result, 0), [])

    def test_economy_wide_warnings_in_overview_and_reports(self):
        controls = build_result([read_json(path) for path in CONTROL_CONFIGS])
        controls["warnings"] = diagnose(controls)
        data = simulate(self.load("blocked"))
        critical = next(w for w in diagnose(data.result) if w["severity"] == "critical")
        self.assertEqual(data.snapshot.issues[0], critical["message"])
        self.assertIn(critical["message"], html_report(data.snapshot))
        report = render_report(data.result, controls, None)
        self.assertIn("critical", report)
        self.assertIn("Все игроки", report)
        for warning in controls["warnings"]:
            self.assertIn(warning["message"], report)

    def test_upgrade(self):
        c = self.load("blocked")
        c["upgrade"]["price"] = 0
        self.assertEqual(best_balance(c, 5), 0)
        c.update(action_reward=0, reward_probability=1)
        self.assertEqual(best_balance(c, 5), 100)
        self.assertFalse(any(w["severity"] == "critical" for w in diagnose(build_result([c]))))

    def test_tied_leaders(self):
        c = self.load("leader")
        c["profiles"].append("adaptive_investor")
        self.assertNotIn("dominant_strategy", [w["code"] for w in diagnose(build_result([c]))])

    def test_free_goal(self):
        c = self.load("blocked")
        c["item"]["price"] = 0
        codes = [w["code"] for w in diagnose(build_result([c]))]
        self.assertNotIn("resource_surplus", codes)
        self.assertNotIn("unreachable_goal", codes)


if __name__ == "__main__":
    unittest.main()
