import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QApplication, QFileDialog

from economy.files import SCENARIOS, read_json
from economy.reports.overview import comparison, html_report, simulate
from economy.simulator import run_batch
from economy.ui.editor import Editor, default_config
from economy.ui.window import Window


class AnalysisTests(unittest.TestCase):
    def test_overall_metrics_are_weighted_by_player(self):
        config = default_config()
        config["audience"]["players"] = 10
        del config["audience"]["traits"]
        config.update(reward_probability=1)
        config["goal"]["by_day"] = 4
        data = simulate(config)
        self.assertEqual(data.snapshot.rows["all"]["goal_reached_percent"], 60)
        self.assertEqual(data.charts["goal"]["saver"][4], 0)
        self.assertEqual(data.charts["goal"]["investor"][4], 100)
        self.assertEqual(data.charts["balance"]["investor"][2], 0)
        self.assertEqual(data.charts["upgrade"]["investor"][2], 100)

    def test_no_purchases_and_same_name_comparison(self):
        config = default_config()
        config["audience"]["players"] = 10
        config["name"] = "<test>"
        a = simulate(config).snapshot
        b = simulate(dict(config, action_reward=0)).snapshot
        report = html_report(b, a)
        self.assertNotIn("<test>", report)
        self.assertIn("&lt;test&gt;", report)
        rows = comparison(a, b, "all")
        self.assertEqual(len(rows), 7)
        self.assertIsNone(next(r for r in rows if r["metric"] == "mean_goal_day")["delta"])
        self.assertTrue(b.issues)


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        QLocale.setDefault(QLocale(QLocale.Language.Russian))
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def test_editor_round_trip(self):
        editor = Editor()
        self.assertEqual(editor.config(), default_config())
        editor.shares["saver"].setValue(0)
        with self.assertRaisesRegex(ValueError, "100%"):
            editor.config()
        for path in [SCENARIOS / "config_A.json", SCENARIOS / "stochastic_A.json"]:
            original = read_json(path)
            editor.load(original)
            self.assertEqual(run_batch(original), run_batch(editor.config()))
        editor.mode.setCurrentIndex(1)
        self.assertNotIn("traits", editor.config()["audience"])
        editor.mode.setCurrentIndex(0)
        self.assertIn("traits", editor.config()["audience"])
        editor.bounds["saver"]["rationality"][0].setValue(95)
        with self.assertRaisesRegex(ValueError, "rationality"):
            editor.config()

    def wait_for_result(self, window):
        self.assertTrue(window.worker.wait(20000))
        self.app.processEvents()
        self.assertIsNone(window.worker)
        self.assertTrue(window.editor.isEnabled())
        self.assertIsNotNone(window.data)
        self.assertFalse(window.grab().isNull())

    def test_interactive_workflow(self):
        w = Window()
        self.addCleanup(w.close)
        w.show()
        self.wait_for_result(w)
        w.overview.play.click()
        self.assertTrue(w.overview.timer.isActive())
        w.overview.tick()
        w.overview.play.click()
        self.assertEqual(w.overview.chart.end, 1)
        w.overview.metric.setCurrentIndex(1)
        self.assertFalse(w.overview.chart.percent)
        w.tabs.setCurrentWidget(w.players)
        w.players.profile.setCurrentIndex(1)
        w.players.session.setValue(2)
        self.assertEqual(w.players.history.steps, w.data.groups["investor"][1]["history"])

        w.tabs.setCurrentWidget(w.comparison)
        w.comparison.pin.click()
        w.editor.cost.setValue(21)
        self.assertFalse(w.comparison.pin.isEnabled())
        w.editor.run.click()
        self.wait_for_result(w)
        self.assertEqual(w.comparison.baseline.config["upgrade"]["price"], 20)
        self.assertEqual(w.comparison.current.config["upgrade"]["price"], 21)
        self.assertEqual(w.comparison.table.rowCount(), 7)
        w.tabs.setCurrentWidget(w.experiment)
        w.editor.total.setValue(15)
        w.experiment.low.setValue(20)
        w.experiment.high.setValue(21)
        w.experiment.run.click()
        self.wait_for_result(w)
        self.assertEqual(w.experiment.result["prices"], [20, 21])

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.json"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "*.json")):
                w.save_config()
            self.assertEqual(read_json(path), w.editor.config())
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "*.json")):
                w.open_config()
            self.wait_for_result(w)
            self.assertEqual(w.data.snapshot.rows["all"]["players"], 15)
            for suffix in ["html", "json"]:
                target = Path(folder) / f"output.{suffix}"
                with patch.object(
                    QFileDialog, "getSaveFileName", return_value=(str(target), f"*.{suffix}")
                ):
                    w.export_report()
                self.wait_for_result(w)
                self.assertTrue(target.is_file())
                if suffix == "json":
                    self.assertEqual(read_json(target), w.data.result)
