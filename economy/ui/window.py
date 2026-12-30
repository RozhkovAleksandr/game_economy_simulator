"""Главное окно и фоновый запуск расчётов."""

from functools import partial
from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
)

from economy.balance.scenario import Scenario
from economy.files import read_json, save_json
from economy.models.results import html_report as model_report
from economy.models.runner import run_model
from economy.models.source import MAX_VARIANTS, load_model
from economy.reports.overview import html_report, simulate
from economy.ui.balance import BalanceDialog
from economy.ui.comparison import Comparison
from economy.ui.editor import Editor
from economy.ui.python_model import PythonModelPage
from economy.ui.style import MINT, STYLE, button, icon, label, page
from economy.ui.views import Overview, Players
from economy.ui.worker import Worker


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Симулятор игровой экономики")
        self.setWindowIcon(icon("logo", MINT))
        self.setMinimumSize(1020, 670)
        self.resize(1340, 850)
        self.worker = None
        self.stop_event = None
        self.closing = False
        self.data = None
        self.stale = False
        self.source = None
        container = page()
        self.setCentralWidget(container)
        root = QVBoxLayout(container)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("bar")
        header = QHBoxLayout(bar)
        header.setContentsMargins(18, 12, 22, 12)
        header.setSpacing(10)
        logo = label("", "logo")
        logo.setPixmap(self.windowIcon().pixmap(25, 25))
        header.addWidget(logo)
        header.addWidget(label(self.windowTitle(), "brand"))
        header.addStretch()
        self.state = label("", "muted")
        header.addWidget(self.state)
        self.open = button("Открыть", "open")
        self.open.setShortcut("Ctrl+O")
        self.open.setToolTip("Открыть сценарий JSON, модель Python или ZIP")
        self.open.clicked.connect(self.open_config)
        self.python = button("Модель Python", "code")
        self.python.setToolTip("Загрузить файл .py или архив ZIP с economy.py")
        self.python.clicked.connect(self.open_python)
        self.stop = button("Остановить")
        self.stop.clicked.connect(self.cancel_model)
        self.stop.hide()
        self.save = button("Сохранить", "save")
        self.save.setToolTip("Сохранить настройки сценария в JSON")
        self.save.setShortcut("Ctrl+S")
        self.save.clicked.connect(self.save_config)
        self.export = button("Экспорт", "export")
        self.export.setToolTip("Сохранить отчёт HTML или данные последнего расчёта в JSON")
        self.export.clicked.connect(self.export_report)
        header.addWidget(self.stop)
        header.addWidget(self.python)
        header.addWidget(self.open)
        header.addWidget(self.save)
        header.addWidget(self.export)
        root.addWidget(bar)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(3)
        self.progress.setRange(0, 1)
        self.progress.setTextVisible(False)
        root.addWidget(self.progress)

        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        self.builtin = page()
        self.pages.addWidget(self.builtin)
        self.models = PythonModelPage()
        self.pages.addWidget(self.models)
        self.models.back.clicked.connect(self.show_builtin)
        self.models.requested.connect(self.rerun_model)
        content = QHBoxLayout(self.builtin)
        content.setContentsMargins(0, 0, 0, 0)
        self.editor = Editor()
        content.addWidget(self.editor)
        panel = QVBoxLayout()
        content.addLayout(panel, 1)
        panel.setContentsMargins(16, 5, 22, 16)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        panel.addWidget(self.tabs)
        self.overview = Overview()
        self.players = Players()
        self.comparison = Comparison()
        self.balance_dialog = None
        self.comparison.balance.clicked.connect(self.open_balance)
        self.models.comparison.balance.clicked.connect(self.open_balance)
        for title, tab in (
            ("Обзор", self.overview),
            ("Игроки", self.players),
            ("Сравнение", self.comparison),
        ):
            self.tabs.addTab(tab, title)
        self.editor.run.clicked.connect(self.run_simulation)
        self.editor.changed.connect(self.mark_dirty)
        self.setStyleSheet(STYLE)
        self.run_simulation()

    def mark_dirty(self):
        if self.data and not self.worker:
            self.stale = True
            self.comparison.pin.setEnabled(False)
            self.comparison.balance.setEnabled(False)
            self.state.setText("Запустите симуляцию заново")
            self.state.setStyleSheet("color: #ffba71")

    def busy(self, active, message):
        self.state.setText(message)
        self.state.setStyleSheet("")
        self.progress.setRange(0, 0 if active else 1)
        for control in (self.pages, self.open, self.python, self.save, self.export):
            control.setEnabled(not active)
        self.stop.setVisible(active and self.stop_event is not None)
        if not active and self.pages.currentWidget() == self.builtin and not self.data:
            self.tabs.setEnabled(False)
            self.export.setEnabled(False)
        if not active and self.pages.currentWidget() == self.builtin and self.stale:
            self.state.setText("Обзор по предыдущему запуску")
            self.state.setStyleSheet("color: #ffba71")

    def start(self, message, task, callback):
        self.overview.pause()
        self.busy(True, message)
        self.worker = Worker(task)
        self.callback = callback
        self.worker.finished.connect(self.finish)
        self.worker.start()

    def finish(self):
        worker = self.worker
        self.worker = None
        worker.deleteLater()
        cancelled = self.stop_event is not None and self.stop_event.is_set()
        self.stop_event = None
        if self.closing:
            self.close()
            return
        if cancelled:
            self.busy(False, "Расчёт остановлен")
            return
        if worker.error is not None:
            self.busy(False, "")
            if worker.error:
                self.error(worker.error)
            return
        self.callback(worker.value)
        self.busy(False, self.state.text())

    def error(self, message):
        box = QMessageBox(self)
        box.setWindowTitle("Проверьте настройки")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(str(message))
        box.exec()

    def show_builtin(self):
        self.pages.setCurrentWidget(self.builtin)
        self.save.show()
        self.busy(False, "")

    def open_python(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Загрузить модель Python", "", "Модель Python (*.py *.zip)"
        )
        if path:
            self.load_python(Path(path))

    def confirm_model(self, source):
        box = QMessageBox(self)
        box.setWindowTitle("Запустить модель Python?")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"{source.path}\n\nБудет выполнен код из {source.entry}.")
        box.setInformativeText(
            "Запускайте только модели из доверенных источников. Код получит права вашей "
            "учётной записи, включая доступ к файлам и сети."
        )
        run = box.addButton("Запустить", QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() == run

    def load_python(self, path):
        try:
            source = load_model(path)
        except (OSError, ValueError) as exc:
            self.error(exc)
            return
        if self.confirm_model(source):
            self.start_model(source)

    def rerun_model(self, variants):
        self.start_model(self.models.run_data.source, variants)

    def start_model(self, source, variants=None):
        self.stop_event = Event()
        self.start(
            "Идёт расчёт модели…",
            partial(run_model, source, self.stop_event, variants),
            partial(self.display_model, variants),
        )

    def cancel_model(self):
        if self.stop_event is not None:
            self.stop_event.set()

    def display_model(self, variants, run):
        current = None
        if variants:
            current = next(iter(variants))
            run.results = {**self.models.run_data.results, **run.results}
        self.models.show_run(run, current)
        self.pages.setCurrentWidget(self.models)
        self.save.hide()
        self.state.setText("")

    def run_simulation(self):
        try:
            config = self.editor.config()
        except ValueError as error:
            self.error(error)
            return
        self.start("Идёт симуляция…", lambda: simulate(config), self.display)

    def display(self, data):
        self.stale = False
        self.comparison.pin.setEnabled(True)
        self.comparison.balance.setEnabled(True)
        self.tabs.setEnabled(True)
        self.data = data
        self.overview.display(data)
        self.players.display(data)
        self.comparison.display(data.snapshot)
        self.state.setText("")

    def open_balance(self):
        external = self.pages.currentWidget() == self.models
        if external:
            scenario = Scenario.external(self.models.run_data, self.models.variant.currentData())
            selected = None
        else:
            scenario = Scenario.builtin(self.data.snapshot)
            selected = self.comparison.selector.currentData()
        dialog = BalanceDialog(scenario, self, selected)
        if external and len(self.models.run_data.results) >= MAX_VARIANTS:
            dialog.apply.setEnabled(False)
            dialog.apply.setToolTip("Достигнут предел вариантов. Откройте модель заново.")
        self.balance_dialog = dialog
        dialog.finished.connect(self.finish_balance)
        dialog.open()

    def finish_balance(self, result):
        dialog = self.balance_dialog
        self.balance_dialog = None
        dialog.deleteLater()
        if self.closing:
            self.close()
        elif result and dialog.proposal is not None:
            config = dialog.proposal
            if dialog.scenario.source:
                self.models.run_config(config, dialog.indicator.currentData())
            else:
                self.start(
                    "Проверяем новый вариант…",
                    partial(simulate, config),
                    partial(self.apply_balance, dialog.policy.currentData()),
                )

    def apply_balance(self, policy, data):
        if not self.comparison.baseline:
            self.comparison.baseline = self.data.snapshot
        self.editor.load(data.snapshot.config)
        self.display(data)
        index = self.comparison.selector.findData(policy)
        if index >= 0:
            self.comparison.selector.setCurrentIndex(index)

    def open_config(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть экономику",
            "",
            "Сценарии и модели (*.json *.py *.zip);;Сценарий (*.json);;Модель Python (*.py *.zip)",
        )
        if not path:
            return
        if Path(path).suffix.lower() in (".py", ".zip"):
            self.load_python(Path(path))
            return
        try:
            self.editor.load(read_json(path))
        except (OSError, ValueError, TypeError) as error:
            self.error(error)
            return
        self.source = Path(path).resolve()
        self.show_builtin()
        self.run_simulation()

    def save_config(self):
        try:
            config = self.editor.config()
            path, _ = QFileDialog.getSaveFileName(
                self, "Сохранить сценарий", "scenario.json", "Сценарий (*.json)"
            )
            if path:
                save_json(path, config)
                self.source = Path(path).resolve()
        except (ValueError, OSError) as error:
            self.error(error)

    def export_report(self):
        model = self.models.run_data if self.pages.currentWidget() == self.models else None
        json_name = "Результаты всех вариантов" if model else "Истории игроков"
        formats = f"Отчёт HTML (*.html);;{json_name} (*.json)"
        path, selected = QFileDialog.getSaveFileName(
            self, "Экспорт последнего расчёта", "report", formats
        )
        if not path:
            return
        target = Path(path)
        expected_suffix = ".html" if "*.html" in selected else ".json"
        if target.suffix.lower() != expected_suffix:
            self.error(f"Выберите файл с расширением {expected_suffix}.")
            return
        if target.resolve() == self.source or (model and target.resolve() in model.source.inputs):
            self.error("Выберите другой путь, чтобы сохранить исходный сценарий.")
            return
        if "*.html" in selected:
            report = (
                model_report(model)
                if model
                else html_report(self.data.snapshot, self.comparison.baseline)
            )
            task = partial(target.write_text, report, encoding="utf-8")
        else:
            task = partial(save_json, target, model.results if model else self.data.result)
        self.start("Экспорт…", task, lambda _: self.state.setText("Файл сохранён"))

    def closeEvent(self, event):
        if self.balance_dialog is not None:
            event.ignore()
            self.closing = True
            self.balance_dialog.reject()
        elif self.worker:
            if self.stop_event is not None:
                self.closing = True
                self.cancel_model()
            self.state.setText("Дождитесь завершения операции")
            event.ignore()
        else:
            super().closeEvent(event)
