import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QLocale, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from economy.audience import PROFILES, profile_counts
from economy.files import SCENARIOS, read_json
from economy.reports.overview import comparison, html_report, simulate
from economy.simulator import run_batch
from economy.ui.behavior import BehaviorDialog
from economy.ui.editor import Editor, default_config
from economy.ui.window import Window


class AnalysisTests(unittest.TestCase):
    def test_overall_metrics_are_weighted_by_player(self):
        config = default_config()
        config["audience"]["counts"] = dict(zip(PROFILES, [4, 3, 3]))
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
        config["audience"]["counts"] = dict(zip(PROFILES, [4, 3, 3]))
        config["name"] = "<test>"
        a = simulate(config).snapshot
        b = simulate(dict(config, action_reward=0)).snapshot
        report = html_report(b, a)
        self.assertNotIn("<test>", report)
        self.assertIn("&lt;test&gt;", report)
        self.assertIn("Умный игрок", report)
        self.assertNotIn("Эксперимент", report)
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
        for name in ("config_A.json", "stochastic_A.json", "audience.json"):
            original = read_json(SCENARIOS / name)
            editor.load(original)
            self.assertEqual(run_batch(original), run_batch(editor.config()))

    def test_first_run_and_counts(self):
        editor = Editor()
        self.assertEqual(profile_counts(editor.config()), dict.fromkeys(PROFILES, 1000))
        self.assertNotIn("traits", editor.config()["audience"])
        self.assertTrue(all(label.text() == "33,3%" for label in editor.shares.values()))
        for key, count in zip(PROFILES, (1, 5, 7)):
            editor.counts[key].setValue(count)
        self.assertIn("13", editor.total.text())
        self.assertEqual(editor.shares["saver"].text(), "7,7%")
        saved = editor.config()
        editor.load(saved)
        self.assertEqual(list(profile_counts(editor.config()).values()), [1, 5, 7])
        editor.counts["saver"].setValue(0)
        self.assertNotIn("saver", editor.config()["profiles"])
        for control in editor.counts.values():
            control.setValue(0)
        self.assertFalse(editor.run.isEnabled())
        with self.assertRaisesRegex(ValueError, "одного игрока"):
            editor.config()
        editor.counts["investor"].setValue(123)
        self.assertTrue(editor.run.isEnabled())
        self.assertEqual(editor.shares["investor"].text(), "100%")

    def test_behavior_changes_only_selected_group(self):
        editor = Editor()
        self.addCleanup(editor.close)
        editor.show()
        editor.tabs.setCurrentIndex(1)
        key = "adaptive_investor"

        def change_one_group():
            dialog = self.app.activeModalWidget()
            dialog.tabs.setCurrentIndex(2)
            dialog.custom[key].click()
            for name, value in (("rationality", 80), ("investment", 60)):
                for control in dialog.bounds[key][name]:
                    control.setValue(value)
            dialog.apply.click()

        QTimer.singleShot(0, change_one_group)
        editor.customize.click()
        config = editor.config()
        expected = {key: {"rationality": [0.8, 0.8], "investment": [0.6, 0.6]}}
        self.assertEqual(config["audience"]["traits"], expected)
        editor.load(config)
        self.assertEqual(editor.config(), config)
        dialog = BehaviorDialog(editor.traits, editor)
        self.assertTrue(dialog.custom[key].isChecked())
        dialog.bounds[key]["rationality"][0].setValue(90)
        self.assertFalse(dialog.apply.isEnabled())
        self.assertIn("Рациональность", dialog.error.text())
        dialog.custom[key].click()
        self.assertTrue(dialog.apply.isEnabled())
        self.assertEqual(dialog.settings(), {})
        dialog.reject()
        self.assertEqual(editor.config(), config)
        editor.load_audience(default_config())
        self.assertNotIn("traits", editor.config()["audience"])

    def test_3000_players_for_100_days(self):
        editor = Editor()
        editor.days.setValue(100)
        self.assertTrue(editor.run.isEnabled())
        self.assertEqual(sum(profile_counts(editor.config()).values()), 3000)
        editor.days.setValue(400)
        self.assertFalse(editor.run.isEnabled())
        self.assertIn("2 500", editor.status.text())
        editor.counts["saver"].setValue(500)
        self.assertTrue(editor.run.isEnabled())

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
        self.assertEqual(
            [w.tabs.tabText(i) for i in range(w.tabs.count())], ["Обзор", "Игроки", "Сравнение"]
        )
        self.assertIn("Умный игрок", w.overview.legend.items["adaptive_investor"].text())
        self.assertEqual(w.players.profile.itemText(2), "Умный игрок")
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
        self.assertFalse(w.comparison.table.isVisible())
        w.comparison.pin.click()
        self.assertFalse(w.comparison.table.isVisible())
        w.editor.cost.setValue(21)
        self.assertFalse(w.comparison.pin.isEnabled())
        w.editor.run.click()
        self.wait_for_result(w)
        self.assertEqual(w.comparison.baseline.config["upgrade"]["price"], 20)
        self.assertEqual(w.comparison.current.config["upgrade"]["price"], 21)
        self.assertEqual(w.comparison.table.rowCount(), 7)
        self.assertTrue(w.comparison.table.isVisible())
        self.assertEqual(w.comparison.selector.itemText(3), "Умный игрок")
        for control in w.editor.counts.values():
            control.setValue(5)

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
