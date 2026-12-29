import os
import tempfile
import unittest
from pathlib import Path
from threading import Event
from zipfile import ZipFile

from economy.files import ROOT
from economy.models.results import comparison, diagnostics, html_report, validate_result
from economy.models.runner import Cancelled, run_model
from economy.models.source import MAX_SOURCE, load_model

MODEL = """
import os

DEFAULT_CONFIG = {"price": 9}

def simulate(config):
    profit = config["price"] - 5
    return {
        "summary": [{"policy": "<shop>", "profit": profit, "pid": os.getpid()}],
        "first_player": {"<shop>": [{"step": 1, "gold": profit}]},
    }
"""


class ModelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / "economy.py"
        self.path.write_text(MODEL, encoding="utf-8")

    def test_standalone_python_uses_snapshot_and_separate_process(self):
        source = load_model(self.path)
        self.path.write_text("raise RuntimeError()", encoding="utf-8")
        run = run_model(source, Event())
        result = run.results["Основной"]
        self.assertEqual(result["config"], {"price": 9})
        self.assertEqual(result["summary"][0]["profit"], 4)
        self.assertNotEqual(result["summary"][0]["pid"], os.getpid())
        report = html_report(run)
        self.assertIn("&lt;shop&gt;", report)
        self.assertNotIn("<shop>", report)

    def test_zip_recalculates_models_and_ignores_other_scripts_and_expected_output(self):
        path = self.folder / "пример.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("examples/shop/economy.py", MODEL)
            archive.writestr("examples/shop/run.py", "raise RuntimeError()")
            archive.writestr("examples/shop/model/B.json", '{"price": 7}')
            archive.writestr("examples/shop/model/A.json", '{"price": 4}')
            archive.writestr("examples/shop/configs/unused.json", "[]")
            archive.writestr("expected/economy.json", "not a result")
        source = load_model(path)
        self.assertEqual(source.entry, "examples/shop/economy.py")
        self.assertEqual(list(source.variants), ["A", "B"])
        results = run_model(source, Event()).results
        self.assertEqual(
            comparison(results["A"], results["B"], "profit"), [["<shop>", "-1", "2", "+3"]]
        )
        self.assertFalse((self.folder / "examples").exists())

    def test_adjacent_parameters_and_model_folder(self):
        self.path.with_suffix(".json").write_text('{"price": 15}', encoding="utf-8-sig")
        self.assertEqual(load_model(self.path).variants, {"economy": {"price": 15}})
        configs = self.folder / "model"
        configs.mkdir()
        path = configs / "A.json"
        path.write_text('{"price": 20}', encoding="utf-8")
        source = load_model(self.path)
        self.assertEqual(source.inputs, (self.path.resolve(), path.resolve()))
        self.assertEqual(run_model(source, Event()).results["A"]["summary"][0]["profit"], 15)
        path.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "A.json"):
            load_model(self.path)

    def test_script_without_parameters(self):
        self.path.write_text(
            "def simulate(): return {'summary': [{'score':1}]}",
            encoding="utf-8",
        )
        run = run_model(load_model(self.path), Event())
        self.assertFalse(run.editable)
        result = run.results["Основной"]
        self.assertEqual(result["config"], {})
        self.assertEqual(result["summary"], [{"policy": "Основная стратегия", "score": 1}])
        self.assertEqual(diagnostics(result), [])
        self.assertNotIn("goal_percent", html_report(run))

    def test_readme_template_and_partial_variants(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        code = readme.split("```python\n", 1)[1].split("```", 1)[0]
        self.path.write_text(code, encoding="utf-8")
        original = run_model(load_model(self.path), Event()).results["Основной"]
        self.assertAlmostEqual(original["summary"][0]["goal_percent"], 100 * 2 / 3)
        self.assertEqual(original["summary"][0]["mean_gold"], 108)

        folder = self.folder / "model"
        folder.mkdir()
        (folder / "A.json").write_text("{}", encoding="utf-8")
        (folder / "B.json").write_text('{"Оплата за заказ": 17}', encoding="utf-8")
        results = run_model(load_model(self.path), Event()).results
        self.assertEqual(results["A"], original)
        self.assertEqual(results["B"]["config"], {"target": 105, "Оплата за заказ": 17})
        self.assertAlmostEqual(results["B"]["summary"][0]["goal_percent"], 100 / 3)
        self.assertEqual(comparison(original, results["B"], "mean_gold")[0][-1], "-6")

    def test_variants_have_independent_defaults_and_accept_zero(self):
        self.path.write_text(
            "DEFAULT_CONFIG = {'income': 8, 'bonus': [2]}\n"
            "def simulate(c):\n"
            "    return {'summary': [{'score': c['income'] + c['bonus'].pop()}]}\n",
            encoding="utf-8",
        )
        variants = {"A": {"income": 0}, "B": {}}
        results = run_model(load_model(self.path), Event(), variants).results
        self.assertEqual(results["A"]["summary"][0]["score"], 2)
        self.assertEqual(results["B"]["summary"][0]["score"], 10)
        self.assertEqual(results["A"]["config"], {"income": 0, "bonus": [2]})

    def test_unnamed_strategy_with_history_and_optional_goal(self):
        row = {"profit": 0, "goal_percent": None}
        result = {"summary": [row], "first_player": {"Курьер": [{"gold": 0}]}}
        validate_result(result)
        self.assertEqual(row["policy"], "Курьер")
        self.assertEqual(diagnostics(result), [])
        row["goal_percent"] = 0
        self.assertIn("Никто", diagnostics(result)[0])
        result["summary"].append({"policy": "Почтальон", "profit": 20})
        self.assertEqual(diagnostics(result), [])

    def test_example_is_repeatable_and_has_editable_parameters(self):
        source = load_model(ROOT / "examples" / "courier.py")
        result = run_model(source, Event()).results["Основной"]
        config = result["config"]
        self.assertEqual(len(result["summary"]), 2)
        self.assertEqual(len(result["first_player"]["По району"]), config["steps"])
        self.assertEqual(run_model(source, Event(), {"test": config}).results["test"], result)
        harder = dict(config, target=100000)
        result = run_model(source, Event(), {"test": harder}).results["test"]
        self.assertIn("Никто", diagnostics(result)[0])

    def test_invalid_zip_and_large_source(self):
        path = self.folder / "test.zip"
        for names in (["run.py"], ["shop/economy.py", "port/economy.py"]):
            with ZipFile(path, "w") as archive:
                for name in names:
                    archive.writestr(name, MODEL)
            with self.assertRaisesRegex(ValueError, "один файл economy.py"):
                load_model(path)
        path.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "ZIP"):
            load_model(path)
        self.path.write_bytes(b"x" * (MAX_SOURCE + 1))
        with self.assertRaisesRegex(ValueError, "Размер"):
            load_model(self.path)

    def test_model_errors_have_context(self):
        for text, expected in [
            ("def simulate(: pass", "Строка 1"),
            ("pass", "simulate"),
            ("def simulate(a,b): pass", "simulate"),
            ("DEFAULT_CONFIG = []\ndef simulate(c): pass", "DEFAULT_CONFIG"),
            ("def simulate(c): return c['price']", "price"),
            ("def simulate(c): return 1/0", "Строка 1"),
            ("def simulate(c): return {}", "summary"),
        ]:
            with self.subTest(text=text):
                self.path.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, expected):
                    run_model(load_model(self.path), Event())

    def test_timeout_and_cancellation(self):
        self.path.write_text("import time\ntime.sleep(10)", encoding="utf-8")
        source = load_model(self.path)
        with self.assertRaisesRegex(ValueError, "больше"):
            run_model(source, Event(), timeout=0.15)
        cancel = Event()
        cancel.set()
        with self.assertRaises(Cancelled):
            run_model(source, cancel)

    def test_validate_result_before_rendering(self):
        row = {"policy": "p", "goal_percent": 50, "mean_goal_step": None}
        valid = {"config": {}, "summary": [row]}
        validate_result(valid)
        for changes in (
            {"summary": [row, row]},
            {"summary": [row, {"score": 1}]},
            {"summary": [{"policy": "p"}]},
            {"summary": [{"score": None}]},
            {"summary": [dict(row, goal_percent=101)]},
            {"summary": [dict(row, score=True)]},
            {"summary": [dict(row, score=float("inf"))]},
            {"first_player": {"other": [{"step": 1}]}},
            {"first_player": {"p": [{"step": 5}]}},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    validate_result({**valid, **changes})
