"""Run: python -m unittest -v"""

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from economy.files import ROOT, SCENARIOS, read_json
from economy.metrics import distribution, goal_progress, summarize
from economy.reports.price_sweep import run_sweep
from economy.simulator import build_result, run_batch, run_one, validate


class EconomyTests(unittest.TestCase):
    def setUp(self):
        self.a = read_json(SCENARIOS / "config_A.json")
        self.b = read_json(SCENARIOS / "config_B.json")

    def test_manual_example_a(self):
        saver = run_one(self.a, "saver")
        investor = run_one(self.a, "investor")
        self.assertEqual([10, 20, 30, 40, 0], [d["balance"] for d in saver["history"]])
        self.assertEqual([10, 0, 25, 0, 25], [d["balance"] for d in investor["history"]])
        self.assertEqual((saver["goal_day"], investor["goal_day"]), (5, 4))

    def test_price_change_b(self):
        investor = run_one(self.b, "investor")
        self.assertEqual([10, 20, 0, 25, 0], [d["balance"] for d in investor["history"]])
        self.assertEqual(investor["goal_day"], 5)

    def test_adaptive_investor_buys_upgrade_that_speeds_up_goal(self):
        self.a["goal"]["by_day"] = 4
        player = run_one(self.a, "adaptive_investor")
        self.assertEqual(player["goal_day"], 4)
        self.assertTrue(player["goal_reached"])
        self.assertTrue(player["history"][1]["bought_upgrade"])
        self.assertEqual(
            player["history"][1]["upgrade_decision"],
            {
                "buy": True,
                "reason": "faster",
                "days_left": 2,
                "payouts_without_upgrade": 3,
                "payouts_with_upgrade": 2,
            },
        )
        self.assertEqual([step["earned"] for step in player["history"]], [10, 10, 25, 25, 25])

    def test_adaptive_investor_saves_when_upgrade_ties_or_would_miss_deadline(self):
        self.a["goal"]["by_day"] = 3
        for config, reaches_goal in ((self.a, False), (self.b, True)):
            with self.subTest(economy=config["name"], deadline=config["goal"]["by_day"]):
                player = run_one(config, "adaptive_investor")
                self.assertFalse(any(step["bought_upgrade"] for step in player["history"]))
                self.assertEqual(player["goal_day"], 5)
                self.assertEqual(player["goal_reached"], reaches_goal)
                decision = next(
                    step["upgrade_decision"]
                    for step in player["history"]
                    if "upgrade_decision" in step
                )
                self.assertEqual(decision["reason"], "no_speedup" if reaches_goal else "deadline")
                self.assertFalse(decision["buy"])

    def test_adaptive_investor_buys_affordable_goal_and_stops_shopping(self):
        self.a["start_gold"] = 50
        player = run_one(self.a, "adaptive_investor")
        self.assertEqual(player["goal_day"], 1)
        self.assertEqual(player["total_spent"], 50)
        self.assertFalse(any(step["bought_upgrade"] for step in player["history"]))

    def test_adaptive_investor_handles_zero_rewards(self):
        self.a.update(start_gold=20, action_reward=0)
        player = run_one(self.a, "adaptive_investor")
        self.assertTrue(player["history"][0]["bought_upgrade"])
        self.assertEqual(player["goal_day"], 3)

        without_payouts = {**self.a, "reward_probability": 0}
        without_increase = {**self.a, "upgrade": {**self.a["upgrade"], "reward_after": 0}}
        for config in (without_payouts, without_increase):
            with self.subTest(config=config):
                player = run_one(config, "adaptive_investor")
                self.assertEqual(player["total_spent"], 0)
                self.assertIsNone(player["goal_day"])

    def test_batch_count_and_reproducibility(self):
        self.a["players_per_profile"] = 3
        batch = run_batch(self.a)
        self.assertEqual(batch, run_batch(self.a))
        self.assertEqual(len(batch), 6)
        self.assertEqual([p["session"] for p in batch], [1, 2, 3, 1, 2, 3])

    def test_report_distributions_and_progress_include_missed_goals(self):
        self.assertEqual(distribution([15]), (15, 15, 15))
        self.assertEqual(distribution(list(range(10))), (0, 4.5, 8))
        players = [{"goal_day": day} for day in (1, 3, None, None)]
        self.assertEqual(goal_progress(players, 4), [0, 25, 25, 50, 50])

    def test_price_sweep_finds_change_in_adaptive_investor_purchase_decision(self):
        self.a.update(
            profiles=["saver", "investor", "adaptive_investor"],
            players_per_profile=20,
            reward_probability=0.8,
            seed=20261113,
        )
        original = copy.deepcopy(self.a)
        result = run_sweep(self.a, [21, 20])
        self.assertEqual(self.a, original)
        self.assertEqual(result, run_sweep(original, [20, 21]))
        self.assertEqual(result["prices"], [20, 21])

        rows = {(row["price"], row["profile"]): row for row in result["rows"]}
        self.assertGreater(rows[20, "adaptive_investor"]["upgrade_bought_percent"], 0)
        self.assertEqual(rows[21, "adaptive_investor"]["upgrade_bought_percent"], 0)
        self.assertGreater(rows[21, "investor"]["upgrade_bought_percent"], 0)
        self.assertEqual(
            rows[21, "adaptive_investor"]["goal_reached_percent"],
            rows[21, "saver"]["goal_reached_percent"],
        )

    def test_random_rewards_vary_by_session_and_pair_across_economies(self):
        self.a.update(reward_probability=0.8, seed=20261113, players_per_profile=12)
        self.b.update(reward_probability=0.8, seed=20261113, players_per_profile=12)

        def reward_days(players):
            return {
                (player["profile"], player["session"]): tuple(
                    day["earned"] > 0 for day in player["history"]
                )
                for player in players
            }

        batch_a = run_batch(self.a)
        batch_b = run_batch(self.b)
        self.assertEqual(batch_a, run_batch(self.a))
        self.assertEqual(reward_days(batch_a), reward_days(batch_b))
        saver_days = [
            days for (profile, _), days in reward_days(batch_a).items() if profile == "saver"
        ]
        self.assertGreater(len(set(saver_days)), 1)
        self.assertNotEqual(reward_days(batch_a), reward_days(run_batch({**self.a, "seed": 7})))

    def test_probability_edges_and_seed_requirement(self):
        self.assertEqual(run_batch(self.a), run_batch({**self.a, "reward_probability": 1}))
        player = run_batch({**self.a, "reward_probability": 0, "start_gold": 50})[0]
        self.assertEqual(player["total_earned"], 0)
        self.assertEqual(player["goal_day"], 1)

        with self.assertRaisesRegex(ValueError, "seed"):
            run_batch({**self.a, "reward_probability": 0.8})

    def test_money_is_conserved(self):
        for config in (self.a, self.b):
            for player in run_batch(config):
                previous = config["start_gold"]
                for day in player["history"]:
                    self.assertEqual(day["balance_before"], previous)
                    self.assertEqual(day["balance"], previous + day["earned"] - day["spent"])
                    self.assertGreaterEqual(day["balance"], 0)
                    previous = day["balance"]
                self.assertEqual(
                    player["end_gold"],
                    config["start_gold"] + player["total_earned"] - player["total_spent"],
                )

    def test_upgrade_starts_tomorrow_and_goal_does_not_stop_income(self):
        result = run_one(self.a, "investor")
        self.assertEqual([10, 10, 25, 25, 25], [d["earned"] for d in result["history"]])
        self.assertEqual(
            (result["total_earned"], result["total_spent"], result["end_gold"]), (95, 70, 25)
        )

    def test_two_purchases_in_one_day(self):
        self.a["start_gold"] = 60
        result = run_one(self.a, "investor")
        first = result["history"][0]
        self.assertTrue(first["bought_upgrade"] and first["bought_item"])
        self.assertEqual((first["earned"], first["spent"], first["balance"]), (10, 70, 0))
        self.assertEqual(result["goal_day"], 1)

    def test_investor_waits_for_upgrade_even_if_item_is_affordable(self):
        self.a["upgrade"]["price"] = 100
        self.a["item"]["price"] = 20
        self.assertIsNone(run_one(self.a, "investor")["goal_day"])
        self.assertEqual(run_one(self.a, "saver")["goal_day"], 2)

    def test_late_purchase_and_no_purchase(self):
        self.a["goal"]["by_day"] = 3
        late = run_one(self.a, "investor")
        self.assertFalse(late["goal_reached"])
        self.assertEqual(late["goal_day"], 4)
        self.assertEqual(summarize([late])["item_owned_percent"], 100)
        self.assertEqual(summarize([late])["goal_reached_percent"], 0)
        self.a["item"]["price"] = 500
        missing = run_one(self.a, "investor")
        self.assertIsNone(missing["goal_day"])
        self.assertIsNone(summarize([missing])["mean_goal_day"])

    def test_purchase_time_only_counts_buyers(self):
        buyer = run_one(self.a, "saver")
        self.a["item"]["price"] = 500
        stats = summarize([buyer, run_one(self.a, "saver")])
        self.assertEqual(
            (stats["goal_reached_percent"], stats["item_owned_percent"], stats["mean_goal_day"]),
            (50, 50, 5),
        )

    def test_zero_reward_and_free_purchases(self):
        self.a["action_reward"] = 0
        self.a["upgrade"]["price"] = 0
        self.a["item"]["price"] = 0
        result = run_one(self.a, "investor")
        self.assertEqual(result["goal_day"], 1)
        self.assertEqual(result["history"][0]["balance"], 0)

    def test_invalid_settings(self):
        cases = [
            ("days", True),
            ("days", 0),
            ("players_per_profile", -1),
            ("players_per_profile", True),
            ("start_gold", -1),
            ("item", []),
            ("profiles", {"saver": {"players": 3}}),
            ("profiles", []),
            ("profiles", ["unknown"]),
            ("profiles", ["saver", "saver"]),
            ("name", ""),
            ("reward_probability", True),
            ("reward_probability", -0.1),
            ("reward_probability", 1.1),
            ("reward_probability", float("nan")),
            ("seed", True),
            ("seed", "20261113"),
        ]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                config = copy.deepcopy(self.a)
                config[key] = value
                with self.assertRaises(ValueError):
                    validate(config)
        del self.a["upgrade"]["price"]
        with self.assertRaisesRegex(ValueError, "upgrade.price"):
            validate(self.a)

    def test_player_day_limit(self):
        self.a["players_per_profile"] = 1_000_000
        with self.assertRaisesRegex(ValueError, "Лимит"):
            run_batch(self.a)

    def test_recorded_actions_use_config_names(self):
        self.a["upgrade"]["name"] = "инструмент"
        self.a["item"]["name"] = self.a["goal"]["item"] = "щит"
        result = run_one(self.a, "investor")
        self.assertEqual(
            result["history"][1]["actions"],
            [
                {"type": "purchase", "target": "upgrade", "name": "инструмент", "price": 20},
                {"type": "wait", "target": "item", "name": "щит", "missing_gold": 50},
            ],
        )
        self.assertEqual(
            result["history"][3]["actions"],
            [
                {"type": "purchase", "target": "item", "name": "щит", "price": 50},
            ],
        )
        self.assertEqual(result["history"][4]["actions"], [])

    def test_unknown_profile(self):
        with self.assertRaisesRegex(ValueError, "Неизвестный профиль"):
            run_one(self.a, "unknown")

    def test_json_contains_summary_settings_and_histories(self):
        result = build_result([self.a, self.b])
        self.assertEqual(result, json.loads(json.dumps(result, ensure_ascii=False)))
        self.assertEqual(len(result["summary"]), 4)
        self.assertEqual(result["summary"][1]["mean_goal_day"], 4)
        self.assertEqual(result["summary"][1]["mean_end_gold"], 25)
        for run, config in zip(result["runs"], (self.a, self.b)):
            self.assertEqual(run["config"], config)
            self.assertEqual(len(run["players"]), 2 * config["players_per_profile"])
            self.assertTrue(all(len(p["history"]) == 5 for p in run["players"]))

    def test_default_scenarios_from_another_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run(
                [sys.executable, "-m", "economy.simulator"],
                check=True,
                capture_output=True,
                cwd=directory,
                env={**os.environ, "PYTHONPATH": str(ROOT)},
            )
            self.assertEqual(
                read_json(Path(directory) / "output" / "results.json"),
                read_json(ROOT / "docs" / "example-results.json"),
            )

    def test_cli_does_not_overwrite_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "economy.json"
            original = json.dumps(self.a, ensure_ascii=False)
            path.write_text(original, encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, "-m", "economy.simulator", str(path), "--output", str(path)],
                capture_output=True,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertNotIn(b"Traceback", completed.stderr)
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_cli_writes_json_in_windows_encoding_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "economy.json"
            self.a["goal"]["by_day"] = 3
            path.write_text(json.dumps(self.a, ensure_ascii=False), encoding="utf-8")
            output = Path(directory) / "output" / "A.json"
            completed = subprocess.run(
                [sys.executable, "-m", "economy.simulator", str(path), "--output", str(output)],
                cwd=directory,
                capture_output=True,
                env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "cp1251"},
            )
            self.assertEqual(completed.returncode, 0, completed.stderr.decode("utf-8"))
            self.assertIn("Сохранено:", completed.stdout.decode("utf-8"))
            result = json.loads(output.read_text(encoding="utf-8"))
            investor = result["runs"][0]["players"][1]
            self.assertFalse(investor["goal_reached"])
            self.assertEqual(investor["goal_day"], 4)


if __name__ == "__main__":
    unittest.main()
