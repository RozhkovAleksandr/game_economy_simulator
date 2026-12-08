import copy
import json
import unittest
from collections import Counter
from pathlib import Path

from audience import apply_preferences, profile_counts
from simulator import build_result, run_batch, run_one, validate


class AudienceTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads(
            (Path(__file__).parent / "scenarios" / "audience.json").read_text(encoding="utf-8")
        )
        self.audience = self.config["audience"]
        self.audience["players"] = 100

    def test_counts_and_empty_groups(self):
        self.audience["players"] = 7
        players = run_batch(self.config)
        self.assertEqual(
            Counter(p["profile"] for p in players),
            {"saver": 3, "investor": 2, "adaptive_investor": 2},
        )
        self.audience["players"] = 1
        result = build_result([self.config])
        self.assertEqual([row["profile"] for row in result["summary"]], ["saver"])
        self.audience["shares"].update(saver=0, investor=70)
        self.assertEqual(profile_counts(self.config), {"investor": 1})

    def test_invalid_audience(self):
        for key, value in [
            ("players", 0),
            ("players", True),
            ("players", 100001),
            ("shares", {}),
            ("shares", dict(self.audience["shares"], investor=-10, saver=80)),
            ("shares", dict(self.audience["shares"], saver=41)),
            ("traits", None),
            ("traits", {}),
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate(dict(self.config, audience=dict(self.audience, **{key: value})))
        for bounds in ([True, 1], [0.5], [1, 0], [-0.1, 0.5], [0, 1.1], [0, float("nan")]):
            config = copy.deepcopy(self.config)
            config["audience"]["traits"]["saver"]["investment"] = bounds
            with self.assertRaisesRegex(ValueError, "investment"):
                validate(config)
        with self.assertRaisesRegex(ValueError, "players_per_profile"):
            validate(dict(self.config, players_per_profile=1))
        del self.config["seed"]
        with self.assertRaisesRegex(ValueError, "seed"):
            validate(dict(self.config, reward_probability=1))

    def test_preference_probability(self):
        traits = {"rationality": 0.8, "investment": 0.6}
        for recommended, expected in [(True, 0.92), (False, 0.12)]:
            for draw in (expected - 0.01, expected + 0.01):
                decision = apply_preferences({"buy": recommended}, traits, draw)
                self.assertAlmostEqual(decision["buy_probability"], expected)
                self.assertEqual(decision["recommended_buy"], recommended)
                self.assertEqual(decision["buy"], draw < expected)

    def test_individual_choices_with_guaranteed_rewards(self):
        self.audience["players"] = 1000
        self.config["reward_probability"] = 1
        batch = run_batch(self.config)
        self.assertEqual(batch, run_batch(self.config))
        self.assertNotEqual(batch, run_batch(dict(self.config, seed=1)))
        for profile, bounds in self.audience["traits"].items():
            group = [p for p in batch if p["profile"] == profile]
            self.assertEqual({p["history"][1]["bought_upgrade"] for p in group}, {True, False})
            for key, (low, high) in bounds.items():
                values = {p["traits"][key] for p in group}
                self.assertGreater(len(values), 1)
                self.assertTrue(all(low <= value <= high for value in values))

    def test_paired_days_despite_different_opportunities(self):
        other = copy.deepcopy(self.config)
        other["upgrade"]["price"] = 30
        for ranges in self.audience["traits"].values():
            ranges.update(rationality=[0, 0], investment=[0, 0])
        other["audience"] = self.audience
        pairs = 0
        for a, b in zip(run_batch(self.config), run_batch(other)):
            self.assertEqual(a["traits"], b["traits"])
            for left, right in zip(a["history"], b["history"]):
                self.assertEqual(left["earned"], right["earned"])
                if "upgrade_decision" in right:
                    pairs += 1
                    self.assertEqual(
                        left["upgrade_decision"]["draw"], right["upgrade_decision"]["draw"]
                    )
        self.assertGreater(pairs, 0)

    def test_extremes_and_goal_priority(self):
        self.config["reward_probability"] = 1
        for profile, ranges in self.audience["traits"].items():
            for r, i, day in [(0, 0, 5), (1, 0, 4), (0, 1, 4)]:
                ranges.update(rationality=[r, r], investment=[i, i])
                player = run_one(self.config, profile)
                self.assertEqual(player["goal_day"], day)
            rich = run_one(dict(self.config, start_gold=100), profile)
            self.assertEqual(rich["goal_day"], 1)
            self.assertEqual(rich["total_spent"], self.config["item"]["price"])

    def test_reference_profiles_with_custom_shares(self):
        del self.audience["traits"]
        for player in run_batch(self.config):
            legacy = dict(self.config, players_per_profile=1)
            del legacy["audience"]
            expected = run_one(legacy, player["profile"], session=player["session"])
            self.assertEqual(player, dict(expected, session=player["session"]))
