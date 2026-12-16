"""Главное окно и фоновый запуск расчётов."""

from functools import partial
from pathlib import Path

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QTabWidget,
    QVBoxLayout,
)

from economy.files import read_json, save_json
from economy.reports.overview import html_report, simulate
from economy.ui.comparison import Comparison
from economy.ui.editor import Editor
from economy.ui.style import MINT, STYLE, button, icon, label, page
from economy.ui.views import Overview, Players


class Worker(QThread):
    def __init__(self, task):
        super().__init__()
        self.task = task
        self.value = None
        self.error = None

    def run(self):
        try:
            self.value = self.task()
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Симулятор игровой экономики")
        self.setWindowIcon(icon("logo", MINT))
        self.setMinimumSize(1020, 670)
        self.resize(1340, 850)
        self.worker = None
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
        self.open.clicked.connect(self.open_config)
        self.save = button("Сохранить", "save")
        self.save.setToolTip("Сохранить настройки сценария в JSON")
        self.save.setShortcut("Ctrl+S")
        self.save.clicked.connect(self.save_config)
        self.export = button("Экспорт", "export")
        self.export.setToolTip("Сохранить отчёт HTML или данные последнего расчёта в JSON")
        self.export.clicked.connect(self.export_report)
        header.addWidget(self.open)
        header.addWidget(self.save)
        header.addWidget(self.export)
        root.addWidget(bar)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(3)
        self.progress.setRange(0, 1)
        self.progress.setTextVisible(False)
        root.addWidget(self.progress)

        content = QHBoxLayout()
        root.addLayout(content, 1)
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
            self.state.setText("Запустите симуляцию заново")
            self.state.setStyleSheet("color: #ffba71")

    def busy(self, active, message):
        self.state.setText(message)
        self.state.setStyleSheet("")
        self.progress.setRange(0, 0 if active else 1)
        for control in (self.editor, self.open, self.save, self.export, self.tabs):
            control.setEnabled(not active)
        if not active and not self.data:
            self.tabs.setEnabled(False)
            self.export.setEnabled(False)
        if not active and self.stale:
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
        if worker.error:
            self.busy(False, "Ошибка")
            self.error(worker.error)
            return
        self.callback(worker.value)
        self.busy(False, self.state.text())

    def error(self, message):
        QMessageBox.warning(self, "Проверьте настройки", str(message))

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
        self.data = data
        self.overview.display(data)
        self.players.display(data)
        self.comparison.display(data.snapshot)
        self.state.setText("")

    def open_config(self):
        path, _ = QFileDialog.getOpenFileName(self, "Открыть сценарий", "", "Сценарий (*.json)")
        if not path:
            return
        try:
            self.editor.load(read_json(path))
        except (OSError, ValueError, TypeError) as error:
            self.error(error)
            return
        self.source = Path(path).resolve()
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
        formats = "Отчёт HTML (*.html);;Истории игроков (*.json)"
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
        if target.resolve() == self.source:
            self.error("Выберите другой путь, чтобы сохранить исходный сценарий.")
            return
        if "*.html" in selected:
            report = html_report(self.data.snapshot, self.comparison.baseline)
            task = partial(target.write_text, report, encoding="utf-8")
        else:
            task = partial(save_json, target, self.data.result)
        self.start("Экспорт…", task, lambda _: self.state.setText("Файл сохранён"))

    def closeEvent(self, event):
        if self.worker:
            self.state.setText("Дождитесь завершения операции")
            event.ignore()
        else:
            super().closeEvent(event)
