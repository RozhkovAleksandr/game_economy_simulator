import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from threading import Event

from economy.audience import PROFILES
from economy.balance.analysis import Analysis, Grid, Target
from economy.balance.scenario import Parameter, Scenario
from economy.files import ROOT, SCENARIOS, read_json
from economy.models.results import diagnostics, html_report, validate_result
from economy.models.runner import Cancelled, run_model
from economy.models.source import load_model
from economy.reports.overview import simulate


class GoalsTests(unittest.TestCase):
    def test_goals_from_model_are_used_for_diagnosis_and_export(self):
        source = load_model(ROOT / "examples" / "courier.py")
        run = run_model(source, Event(), {"A": {}, "B": {"Оплата дальней доставки": 17}})
        a, b = run.results.values()
        self.assertEqual(a["goals"]["goal_percent"]["min"], 50)
        self.assertIn("Цель выполнена", diagnostics(a)[1])
        self.assertIn("на 14 п. п.", diagnostics(b)[1])
        self.assertIn("на 14 п. п.", html_report(run))

    def test_custom_goals_allow_missing_measurements_and_one_bound(self):
        result = {
            "goals": {"loss": {"max": 1, "description": "Потери"}},
            "summary": [
                {"policy": "A", "loss": 3},
                {"policy": "B", "loss": 1},
                {"policy": "C", "score": 0},
            ],
        }
        validate_result(result)
        notes = diagnostics(result)
        self.assertIn("Потери", notes[0])
        self.assertIn("Выше максимума 1 на 2", notes[0])
        self.assertIn("Цель выполнена", notes[1])
        self.assertIn("нет данных", notes[2])

    def test_strategy_comparison_requires_explicit_directions_and_tolerance(self):
        result = {
            "goals": {"goal_percent": {"direction": "higher"}, "mean_lost": {"direction": "lower"}},
            "summary": [
                {"policy": "high", "goal_percent": 62.05, "mean_lost": 7.11},
                {"policy": "clearance", "goal_percent": 61.85, "mean_lost": 0.26},
            ],
        }
        validate_result(result)
        self.assertNotIn("выгоднее", str(diagnostics(result)))
        result["goals"]["goal_percent"]["tolerance"] = 1
        self.assertIn("«Распродажа» выгоднее «Высокая цена»", str(diagnostics(result)))
        result["summary"][1]["mean_lost"] = None
        self.assertNotIn("выгоднее", str(diagnostics(result)))

    def test_invalid_goals_are_rejected_before_display(self):
        for goals in [
            [],
            {"other": {"min": 1}},
            {"goal_percent": {"min": -1}},
            {"goal_percent": {"min": 70, "max": 60}},
            {"goal_percent": {"max": "80"}},
            {"goal_percent": {"min": True}},
            {"goal_percent": {"direction": "wrong"}},
            {"goal_percent": {"direction": "higher", "tolerance": -2}},
        ]:
            with self.subTest(goals=goals), self.assertRaisesRegex(ValueError, "GOALS|tolerance"):
                validate_result({"goals": goals, "summary": [{"goal_percent": 50}]})


class BalanceTests(unittest.TestCase):
    def setUp(self):
        config = read_json(SCENARIOS / "default.json")
        config["audience"]["counts"] = dict(zip(PROFILES, [7, 3, 13, 2]))
        self.base = Scenario.builtin(simulate(config).snapshot)

    def test_analysis_matches_full_simulation_for_every_profile_and_indicator(self):
        for policy, row in self.base.rows.items():
            for key in self.base.indicators:
                with self.subTest(policy=policy, metric=key):
                    (score,) = self.base.measure([self.base.config], policy, key, Event())
                    self.assertAlmostEqual(score, row[key])

    def test_search_uses_same_seed_and_preserves_initial_settings(self):
        param = self.base.parameters[0]
        original = deepcopy(self.base.config)
        job = Analysis(self.base, "all", "goal_reached_percent", Event())
        result = job.search(param, Grid(19, 22, 1), Target(0, 100))
        self.assertTrue(result.matches)
        self.assertEqual(result.value, 20)
        self.assertEqual(result.stability.hits(Target(0, 100)), 5)
        self.assertEqual(result.jump, (20, 21))
        for price, score in result.points.items():
            snapshot = simulate(param.update(original, price)).snapshot
            self.assertAlmostEqual(snapshot.rows["all"]["goal_reached_percent"], score)
        self.assertEqual(self.base.config, original)

    def test_repeats_reproducible_and_cancelled(self):
        event = Event()
        job = Analysis(self.base, "all", "goal_reached_percent", event)
        result = job.stability()
        self.assertEqual(len(result.values), 10)
        self.assertGreater(len(set(result.values)), 1)
        self.assertEqual(result, job.stability())
        event.set()
        with self.assertRaises(Cancelled):
            job.stability()

    def test_invalid_inputs(self):
        for limits in [(4, 3), (None, None), (float("inf"), None)]:
            with self.assertRaises(ValueError):
                Target(*limits)
        param = self.base.parameters[0]
        for bounds in [(3, 2, 1), (0, 9, 0), (0, 9, 1.2), (0, 1, 3), (-1, 1, 1)]:
            with self.assertRaises(ValueError):
                Grid(*bounds).ticks(param)

    def test_exact_decimal_grid_and_percent_conversion(self):
        p = Parameter("accept_low", "Шанс", 90, 0, 100, True)
        last, value = Grid(91.1, 91.4, 0.1).ticks(p)
        self.assertEqual([value(i) for i in range(last + 1)], [91.1, 91.2, 91.3, 91.4])
        self.assertEqual(p.update({"accept_low": 0.9}, value(1)), {"accept_low": 0.912})

    def test_search_generic_metric_and_unreachable_goal_without_seed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.py"
            path.write_text(
                "DEFAULT_CONFIG={'pay':2}\n"
                "def simulate(c): return {'summary':[{'money':c['pay']*2}]}\n",
                encoding="utf-8",
            )
            run = run_model(load_model(path), Event())
            scenario = Scenario.external(run, "Основной")
            job = Analysis(scenario, "Основная стратегия", "money", Event())
            parameter = scenario.parameters[0]
            result = job.search(parameter, Grid(1, 6, 1), Target(10, 10))
            self.assertTrue(result.matches)
            self.assertEqual(result.value, 5)
            self.assertIsNone(result.stability)
            with self.assertRaisesRegex(ValueError, "seed"):
                job.stability()
            miss = job.search(parameter, Grid(1, 6, 1), Target(100, None))
            self.assertFalse(miss.matches)
            self.assertEqual(miss.value, 6)
            self.assertEqual(scenario.config, {"pay": 2})

    def test_sparse_search_only_reports_measured_adjacent_changes(self):
        class Curve:
            config = {}
            source = None
            seeded = False

            @staticmethod
            def measure(configs, policy, metric, cancel):
                return [66 if 35 <= c["x"] <= 44 else 53 if c["x"] <= 50 else 0 for c in configs]

        job = Analysis(Curve(), "p", "x", Event())
        result = job.search(Parameter("x", "Цена", 120), Grid(0, 240, 1), Target(60, 70))
        self.assertLess(len(result.points), 60)
        self.assertTrue(result.matches)
        self.assertIn(result.value, result.points)
        self.assertEqual(result.jump[1] - result.jump[0], 1)
        self.assertIn(45, result.points)
