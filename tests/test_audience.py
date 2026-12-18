import copy
import unittest
from collections import Counter

from economy.audience import apply_preferences, profile_counts
from economy.files import SCENARIOS, read_json
from economy.simulator import build_result, run_batch, run_one, validate


class AudienceTests(unittest.TestCase):
    def setUp(self):
        self.config = read_json(SCENARIOS / "audience.json")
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

    def test_direct_counts_do_not_round_small_groups(self):
        counts = {"saver": 1, "investor": 0, "adaptive_investor": 1001}
        self.config["audience"] = {"counts": counts}
        self.assertEqual(profile_counts(self.config), {"saver": 1, "adaptive_investor": 1001})
        for invalid in (
            {},
            "1000",
            dict(counts, saver=1.2),
            dict(counts, saver=True),
            dict(counts, investor=-1),
            dict.fromkeys(counts, 0),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate(dict(self.config, audience={"counts": invalid}))
        with self.assertRaises(ValueError):
            validate(dict(self.config, audience={"counts": counts, "players": 1002}))

    def test_mixed_rules_keep_strict_profiles_unchanged(self):
        self.config["reward_probability"] = 1
        self.config["audience"] = {"counts": dict.fromkeys(self.config["profiles"], 2)}
        baseline = run_batch(self.config)
        self.config["audience"]["traits"] = {
            "adaptive_investor": {"rationality": [0, 0], "investment": [0, 0]}
        }
        players = run_batch(self.config)
        self.assertEqual(players[:4], baseline[:4])
        self.assertFalse(players[0]["history"][1]["bought_upgrade"])
        self.assertTrue(players[2]["history"][1]["bought_upgrade"])
        self.assertTrue(baseline[-1]["history"][1]["bought_upgrade"])
        self.assertFalse(players[-1]["history"][1]["bought_upgrade"])
        self.assertEqual(run_batch(self.config), players)
        self.config["audience"]["traits"]["unknown"] = self.config["audience"]["traits"][
            "adaptive_investor"
        ]
        with self.assertRaisesRegex(ValueError, "traits"):
            validate(self.config)


class RegularPlayerTests(unittest.TestCase):
    def setUp(self):
        self.config = read_json(SCENARIOS / "default.json")
        self.audience = self.config["audience"]
        self.audience["counts"] = dict.fromkeys(self.config["profiles"], 12)

    def test_mistake_chance_in_both_directions(self):
        self.config["reward_probability"] = 1
        for level, rate in (
            ("rarely", 0.1),
            ("sometimes", 0.25),
            ("often", 1 / 3),
            ("random", 0.5),
        ):
            self.audience["regular_mistakes"] = level
            for reward, recommended in ((25, True), (10, False)):
                with self.subTest(level=level, reward=reward):
                    self.config["upgrade"]["reward_after"] = reward
                    player = run_one(self.config, "regular")
                    first, second = player["history"][:2]
                    self.assertNotIn("upgrade_decision", first)
                    decision = second["upgrade_decision"]
                    self.assertEqual(decision["recommended_buy"], recommended)
                    chance = 1 - rate if recommended else rate
                    self.assertAlmostEqual(decision["buy_probability"], chance)
                    self.assertEqual(second["bought_upgrade"], decision["draw"] < chance)

    def test_never_matches_smart_player_and_other_profiles_are_unchanged(self):
        original = run_batch(self.config)
        self.assertEqual(original, run_batch(self.config))
        self.audience["regular_mistakes"] = "never"
        strict = run_batch(self.config)
        self.assertEqual(
            [p for p in original if p["profile"] != "regular"],
            [p for p in strict if p["profile"] != "regular"],
        )
        smart = [p["history"] for p in strict if p["profile"] == "adaptive_investor"]
        self.assertEqual([p["history"] for p in strict if p["profile"] == "regular"], smart)

    def test_affordable_goal_takes_priority_even_when_random(self):
        self.config["start_gold"] = 100
        self.audience["regular_mistakes"] = "random"
        player = run_one(self.config, "regular")
        self.assertEqual(player["goal_day"], 1)
        self.assertEqual(player["total_spent"], self.config["item"]["price"])
        self.assertFalse(any("upgrade_decision" in step for step in player["history"]))

    def test_mistake_settings_and_seed(self):
        for value in ("", "sometimes!", 0, None, []):
            self.audience["regular_mistakes"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "regular_mistakes"):
                validate(self.config)
        del self.audience["regular_mistakes"]
        self.audience["traits"] = {"regular": {"rationality": [1, 1], "investment": [0, 0]}}
        with self.assertRaisesRegex(ValueError, "regular_mistakes"):
            validate(self.config)
        del self.audience["traits"]
        self.config["reward_probability"] = 1
        self.assertEqual(
            run_one(self.config, "regular")["history"][1]["upgrade_decision"]["buy_probability"],
            0.75,
        )
        del self.config["seed"]
        with self.assertRaisesRegex(ValueError, "seed"):
            validate(self.config)
        self.audience["regular_mistakes"] = "never"
        self.assertEqual(len(run_batch(self.config)), 48)
