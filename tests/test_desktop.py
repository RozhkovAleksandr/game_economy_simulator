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

    def wait_for_balance(self, dialog):
        self.assertTrue(dialog.worker.wait(20000))
        self.app.processEvents()
        self.assertIsNone(dialog.worker)
        self.assertFalse(dialog.message.isVisible(), dialog.message.text())
        self.assertIs(dialog.stack.currentWidget(), dialog.report)
        self.assertFalse(dialog.grab().isNull())

    def test_balance_stability_cancel_and_apply_builtin(self):
        w = Window()
        self.addCleanup(self.close_window, w)
        w.show()
        self.wait_for_result(w)
        w.tabs.setCurrentWidget(w.comparison)
        for control in w.editor.counts.values():
            control.setValue(12)
        self.assertFalse(w.comparison.balance.isEnabled())
        w.editor.run.click()
        self.wait_for_result(w)
        before = w.data.snapshot
        w.comparison.balance.click()
        self.app.processEvents()
        dialog = w.balance_dialog
        self.assertFalse(dialog.grab().isNull())
        dialog.go.click()
        dialog.close_button.click()
        self.assertTrue(dialog.worker.wait(20000))
        self.app.processEvents()
        self.assertIn("остановлен", dialog.message.text())
        self.assertIs(w.data.snapshot, before)
        dialog.mode.setCurrentIndex(1)
        dialog.go.click()
        self.wait_for_balance(dialog)
        self.assertEqual(dialog.report.grid.rowCount(), 10)
        self.assertFalse(dialog.apply.isVisible())
        dialog.back.click()
        dialog.mode.setCurrentIndex(0)
        dialog.more.click()
        dialog.start.setText("23")
        dialog.end.setText("22")
        dialog.go.click()
        self.assertIsNone(dialog.worker)
        self.assertTrue(dialog.message.isVisible())
        dialog.start.setText("21")
        dialog.low.setText("0")
        dialog.high.setText("100")
        dialog.go.click()
        self.wait_for_balance(dialog)
        self.assertEqual(w.editor.cost.value(), 20)
        dialog.apply.click()
        self.wait_for_result(w)
        self.assertEqual(w.editor.cost.value(), 21)
        self.assertIs(w.comparison.baseline, before)
        self.assertEqual(w.comparison.baseline.config["upgrade"]["price"], 20)

    def test_balance_single_python_variant_custom_goals(self):
        w = Window()
        self.addCleanup(self.close_window, w)
        w.show()
        self.wait_for_result(w)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(w, "confirm_model", return_value=True),
        ):
            source = Path(folder) / "economy.py"
            source.write_text(
                "DEFAULT_CONFIG = {'pay':3}\n"
                "GOALS={'profit':{'min':8,'max':8,'description':'Выручка'}}\n"
                "def simulate(c): return {'summary':[{'profit':2*c['pay']}]}\n",
                encoding="utf-8",
            )
            w.load_python(source)
            self.wait_for_result(w)
            page = w.models
            self.assertTrue(page.tabs.isTabVisible(2))
            self.assertIn("Ниже минимума", page.overview.notes.text())
            page.tabs.setCurrentIndex(2)
            page.fields["pay"].setText("4")
            self.assertFalse(page.comparison.balance.isEnabled())
            page.fields["pay"].setText("3")
            page.comparison.balance.click()
            d = w.balance_dialog
            self.assertFalse(d.mode.isTabVisible(1))
            self.assertEqual(d.indicator.currentText(), "Выручка")
            self.assertEqual((d.low.text(), d.high.text()), ("8", "8"))
            d.go.click()
            self.wait_for_balance(d)
            d.report.switch.click()
            self.assertTrue(d.report.grid.isVisible())
            self.assertEqual(d.proposal, {"pay": 4})
            self.assertEqual(page.variant.count(), 1)
            d.apply.click()
            self.wait_for_result(w)
            self.assertEqual(page.variant.count(), 2)
            self.assertEqual(page.run_data.results["Основной"]["config"], {"pay": 3})
            self.assertEqual(page.run_data.results["Тест 1"]["config"], {"pay": 4})
            self.assertIn("Цель выполнена", page.overview.notes.text())
            self.assertEqual(page.comparison.table.item(0, 3).text(), "+2")

    def test_open_rerun_compare_and_export_python_model(self):
        w = Window()
        self.addCleanup(self.close_window, w)
        w.show()
        self.wait_for_result(w)
        builtin = w.data
        with tempfile.TemporaryDirectory() as folder, patch.object(w, "error") as error:
            root = Path(folder)
            source = root / "economy.py"
            source.write_text(
                "def simulate(c):\n"
                "    row = {'policy':'shop', 'goal_percent': c['accept_low'] * 100}\n"
                "    steps = [{'gold':-2}, {'gold':1.5}]\n"
                "    return {'summary':[row], 'first_player':{'shop':steps}}\n",
                encoding="utf-8",
            )
            (root / "model").mkdir()
            for name, value in (("A", 0.6), ("B", 0.95)):
                (root / "model" / f"{name}.json").write_text(
                    '{"accept_low": ' + str(value) + "}", encoding="utf-8"
                )
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "*.py")):
                with patch.object(w, "confirm_model", return_value=False) as confirm:
                    w.python.click()
                    confirm.assert_called_once()
                    self.assertIsNone(w.worker)
                    self.assertIsNone(w.models.run_data)
                with patch.object(w, "confirm_model", return_value=True):
                    w.open.click()
                    self.wait_for_result(w)
            error.assert_not_called()
            m = w.models
            self.assertIs(w.pages.currentWidget(), m)
            self.assertTrue(m.overview.diagnostics_panel.isVisible())
            self.assertFalse(w.save.isVisible())
            self.assertEqual(m.comparison.left.currentData(), "A")
            self.assertEqual(m.comparison.right.currentData(), "B")
            self.assertEqual(m.comparison.table.item(0, 3).text(), "+35")
            m.variant.setCurrentIndex(1)
            m.tabs.setCurrentIndex(1)
            self.app.processEvents()
            self.assertEqual(m.history.table.rowCount(), 2)
            self.assertLess(m.history.chart.minimum, 0)
            self.assertFalse(w.grab().isNull())
            edit = m.fields["accept_low"]
            self.assertEqual(edit.text(), "95")
            edit.setText("120")
            self.assertFalse(m.run.isEnabled())
            edit.setText("75,5")
            m.run.click()
            self.wait_for_result(w)
            self.assertEqual(list(m.run_data.results), ["A", "B", "Тест 1"])
            self.assertEqual(m.comparison.left.currentData(), "B")
            self.assertEqual(m.comparison.right.currentData(), "Тест 1")
            self.assertEqual(m.comparison.table.item(0, 3).text(), "-19,5")
            self.assertEqual(m.run_data.results["B"]["config"]["accept_low"], 0.95)
            for suffix in ("json", "html"):
                target = root / f"report.{suffix}"
                with patch.object(
                    QFileDialog, "getSaveFileName", return_value=(str(target), f"*.{suffix}")
                ):
                    w.export.click()
                    self.wait_for_result(w)
                if suffix == "json":
                    self.assertEqual(read_json(target), m.run_data.results)
                else:
                    self.assertIn("Тест 1", target.read_text(encoding="utf-8"))
            error.assert_not_called()
            original = root / "model" / "B.json"
            with patch.object(
                QFileDialog, "getSaveFileName", return_value=(str(original), "*.json")
            ):
                w.export.click()
            error.assert_called_once()
            self.assertEqual(read_json(original), {"accept_low": 0.95})
            m.back.click()
            self.assertIs(w.pages.currentWidget(), w.builtin)
            self.assertIs(w.data, builtin)
            self.assertTrue(w.save.isVisible())

    def test_stop_or_failed_python_run_keeps_last_result(self):
        w = Window()
        self.addCleanup(self.close_window, w)
        w.show()
        self.wait_for_result(w)
        with tempfile.TemporaryDirectory() as folder, patch.object(w, "error") as error:
            source = Path(folder) / "test.py"
            source.write_text("def simulate(): return {'summary':[{'score':1}]}")
            with patch.object(w, "confirm_model", return_value=True):
                w.load_python(source)
                self.wait_for_result(w)
                self.assertFalse(w.models.overview.diagnostics_panel.isVisible())
                self.assertEqual(w.models.overview.table.item(0, 1).text(), "1")
                self.assertFalse(w.models.tabs.isTabVisible(1))
                self.assertFalse(w.models.tabs.isTabVisible(2))
                result = w.models.run_data
                source.write_text("import time\ntime.sleep(10)")
                w.load_python(source)
                self.assertTrue(w.stop.isVisible())
                self.assertFalse(w.models.run.isEnabled())
                w.stop.click()
                self.wait_for_result(w)
                self.assertIs(w.models.run_data, result)
                self.assertFalse(w.stop.isVisible())
                self.assertTrue(w.models.run.isEnabled())
                error.assert_not_called()
                source.write_text("pass")
                w.load_python(source)
                self.wait_for_result(w)
                self.assertIs(w.models.run_data, result)
                error.assert_called_once()
                self.assertIn("simulate", error.call_args.args[0])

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
