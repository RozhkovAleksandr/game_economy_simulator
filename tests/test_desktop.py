import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, QLocale, Qt
from PySide6.QtWidgets import QApplication, QFileDialog

from economy.audience import MISTAKE_RATES, PROFILES, profile_counts
from economy.files import SCENARIOS, read_json
from economy.reports.overview import comparison, html_report, simulate
from economy.simulator import run_batch
from economy.ui.editor import Editor, default_config
from economy.ui.window import Window


class AnalysisTests(unittest.TestCase):
    def test_overall_metrics_are_weighted_by_player(self):
        config = default_config()
        config["audience"]["counts"] = dict(zip(PROFILES, [4, 3, 3, 0]))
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
        config["audience"]["counts"] = dict(zip(PROFILES, [4, 3, 3, 1]))
        config["name"] = "<test>"
        a = simulate(config).snapshot
        b = simulate(dict(config, action_reward=0)).snapshot
        report = html_report(b, a)
        self.assertNotIn("<test>", report)
        self.assertIn("&lt;test&gt;", report)
        self.assertIn("Умный игрок", report)
        self.assertIn("Обычный игрок", report)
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
        cls.app.setQuitOnLastWindowClosed(False)

    def close_window(self, window):
        window.close()
        window.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_editor_round_trip(self):
        editor = Editor()
        self.assertEqual(editor.config(), default_config())
        for name in ("config_A.json", "stochastic_A.json", "audience.json"):
            original = read_json(SCENARIOS / name)
            editor.load(original)
            self.assertEqual(run_batch(original), run_batch(editor.config()))

    def test_first_run_and_counts(self):
        editor = Editor()
        self.assertEqual(profile_counts(editor.config()), dict.fromkeys(PROFILES, 750))
        self.assertNotIn("traits", editor.config()["audience"])
        self.assertTrue(all(label.text() == "25%" for label in editor.shares.values()))
        for key, count in zip(PROFILES, (1, 5, 7, 0)):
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

    def test_single_slider_for_regular_players(self):
        editor = Editor()
        self.addCleanup(self.close_window, editor)
        editor.show()
        editor.tabs.setCurrentIndex(1)
        control = editor.mistakes
        self.assertTrue(control.isVisible())
        self.assertEqual(control.value(), "sometimes")
        self.assertIn("1 раз из 4", control.hint.text())
        self.assertEqual(control.slider.maximum(), 4)
        for index, level in enumerate(MISTAKE_RATES):
            control.slider.setValue(index)
            config = editor.config()
            self.assertNotIn("traits", config["audience"])
            self.assertEqual(config["audience"]["regular_mistakes"], level)
            editor.reset.click()
            self.assertEqual(editor.config(), default_config())
            editor.load(config)
            self.assertEqual(control.value(), level)
        self.assertEqual(control.level.text(), "Наугад")
        editor.counts["regular"].setValue(0)
        self.assertFalse(control.isVisible())
        self.assertNotIn("regular_mistakes", editor.config()["audience"])
        self.assertNotIn("regular", editor.config()["profiles"])
        editor.counts["regular"].setValue(5)
        self.assertEqual(control.value(), "random")
        self.assertTrue(control.isVisible())
        editor.load(read_json(SCENARIOS / "audience.json"))
        self.assertFalse(control.isVisible())
        self.assertIn("файле", editor.descriptions["saver"].text())
        editor.reset.click()
        self.assertEqual(editor.config(), default_config())

    def test_3000_players_for_100_days(self):
        editor = Editor()
        editor.days.setValue(100)
        self.assertTrue(editor.run.isEnabled())
        self.assertEqual(sum(profile_counts(editor.config()).values()), 3000)
        editor.days.setValue(400)
        self.assertFalse(editor.run.isEnabled())
        self.assertIn("2 500", editor.status.text())
        editor.counts["saver"].setValue(250)
        self.assertTrue(editor.run.isEnabled())

    def wait_for_result(self, window):
        self.assertTrue(window.worker.wait(20000))
        self.app.processEvents()
        self.assertIsNone(window.worker)
        self.assertTrue(window.editor.isEnabled())
        self.assertIsNotNone(window.data)
        self.assertFalse(window.grab().isNull())

    def test_regular_player_history_and_comparison(self):
        w = Window()
        self.addCleanup(self.close_window, w)
        w.show()
        self.wait_for_result(w)
        self.assertIn("Обычный игрок", w.overview.legend.items["regular"].text())
        self.assertEqual(w.players.summary.rowCount(), 4)
        self.assertEqual(w.players.profile.itemText(3), "Обычный игрок")
        w.players.profile.setCurrentIndex(3)
        self.assertFalse(w.players.history_view.isColumnHidden(5))
        self.assertFalse(w.players.history_view.isColumnHidden(6))
        session, day = next(
            (p["session"], step["day"])
            for p in w.data.groups["regular"]
            for step in p["history"]
            if (decision := step.get("upgrade_decision"))
            and decision["buy"] != decision["recommended_buy"]
        )
        w.players.session.setValue(session)
        index = w.players.history.index(day - 1, 5)
        self.assertIsNotNone(index.data(Qt.ItemDataRole.ForegroundRole))
        self.assertEqual(index.data(), "Ошибся")
        self.assertTrue(index.data(Qt.ItemDataRole.ToolTipRole))
        self.assertIn("Ошибок", w.players.details.text())

        w.comparison.pin.click()
        w.editor.mistakes.slider.setValue(0)
        self.assertFalse(w.comparison.pin.isEnabled())
        w.editor.run.click()
        self.wait_for_result(w)
        self.assertIn("частота ошибок", w.comparison.notes.text())
        self.assertEqual(w.comparison.selector.itemText(4), "Обычный игрок")
        w.comparison.selector.setCurrentIndex(4)
        self.assertEqual(w.comparison.table.rowCount(), 7)
        self.assertEqual(w.data.snapshot.rows["regular"], w.data.snapshot.rows["adaptive_investor"])
        w.players.profile.setCurrentIndex(3)
        self.assertTrue(w.players.history_view.isColumnHidden(5))

    def test_interactive_workflow(self):
        w = Window()
        self.addCleanup(self.close_window, w)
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
            self.assertEqual(w.data.snapshot.rows["all"]["players"], 20)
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
