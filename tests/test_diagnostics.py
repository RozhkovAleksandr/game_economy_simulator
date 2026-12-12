import unittest

from economy.diagnostics import diagnose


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
                    "message": "Некоторые игроки купили предмет позже установленного срока.",
                }
            ],
        )
        codes = [w["code"] for w in diagnose(self.row(75, 100), min_success_percent=80)]
        self.assertEqual(codes, ["low_success", "late_purchases"])


if __name__ == "__main__":
    unittest.main()
