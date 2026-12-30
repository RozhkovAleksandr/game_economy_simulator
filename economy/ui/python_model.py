"""Панель параметров и результатов загруженной Python-модели."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QScrollArea, QTabWidget, QVBoxLayout, QWidget

from economy.balance.scenario import model_parameters
from economy.models.results import PROBABILITIES, display, numeric, parameter_value, title
from economy.models.source import MAX_VARIANTS
from economy.ui.editor import field
from economy.ui.model_results import ModelComparison, ModelHistory, ModelOverview, choices
from economy.ui.style import Selector, button, label


def parse_number(key, text, original):
    text = text.strip().replace(",", ".")
    if key in PROBABILITIES:
        value = float(text) / 100
        if not 0 <= value <= 1:
            raise ValueError
        return original if float(text) == parameter_value(key, original) else value
    value = type(original)(text)
    if not numeric(value):
        raise ValueError
    return value


class PythonModelPage(QWidget):
    requested = Signal(object)

    def __init__(self):
        super().__init__()
        self.run_data = None
        self.pending_metric = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(350)
        layout.addWidget(sidebar)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(18, 18, 14, 16)
        side.setSpacing(9)
        side.addWidget(label("МОДЕЛЬ PYTHON", "section"))
        self.name = label("", "heading")
        self.name.setWordWrap(True)
        side.addWidget(self.name)
        self.variant = Selector()
        self.variant.setAccessibleName("Вариант экономики")
        self.variant.currentIndexChanged.connect(self.show_variant)
        side.addWidget(self.variant)
        side.addWidget(label("ПАРАМЕТРЫ", "section"))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        side.addWidget(self.scroll, 1)
        self.status = label("", "muted")
        self.status.setWordWrap(True)
        side.addWidget(self.status)
        self.run = button("Запустить симуляцию", "run", True)
        self.run.setShortcut("Ctrl+Return")
        self.run.clicked.connect(self.run_variant)
        side.addWidget(self.run)
        self.back = button("К встроенной экономике", "reset")
        side.addWidget(self.back)

        panel = QVBoxLayout()
        panel.setContentsMargins(16, 5, 22, 16)
        layout.addLayout(panel, 1)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        panel.addWidget(self.tabs)
        self.overview = ModelOverview()
        self.history = ModelHistory()
        self.comparison = ModelComparison()
        self.tabs.addTab(self.overview, "Обзор")
        self.tabs.addTab(self.history, "История игрока")
        self.tabs.addTab(self.comparison, "Сравнение")

    def show_run(self, run, current=None):
        self.run_data = run
        if current is None:
            self.pending_metric = None
            self.references = {}
            self.tabs.setCurrentIndex(0)
            current = next(iter(run.results))
        elif current != self.variant.currentData():
            self.references[current] = self.variant.currentData()
        self.name.setText(run.source.title)
        self.name.setToolTip(str(run.source.path))
        choices(self.variant, run.results, lambda name: f"Вариант · {name}", current)
        self.show_variant()
        if self.pending_metric and self.tabs.isTabVisible(2):
            index = self.comparison.indicator.findData(self.pending_metric)
            if index >= 0:
                self.comparison.indicator.setCurrentIndex(index)
        self.pending_metric = None

    def show_variant(self):
        current = self.variant.currentData()
        variants = self.run_data.results
        result = variants[current]
        self.config = result["config"]
        form = QWidget()
        form.setObjectName("sidebar")
        rows = QVBoxLayout(form)
        rows.setContentsMargins(0, 4, 6, 4)
        rows.setSpacing(6)
        self.fields = {}
        for key, value in self.config.items():
            if self.run_data.editable and numeric(value):
                edit = QLineEdit(
                    str(parameter_value(key, value)).removesuffix(".0").replace(".", ",")
                )
                edit.setAlignment(Qt.AlignmentFlag.AlignRight)
                edit.setAccessibleName(title(key))
                edit.setToolTip(key)
                edit.textChanged.connect(self.refresh)
                field(rows, title(key), edit).caption.setWordWrap(True)
                self.fields[key] = edit
            else:
                note = label(f"{title(key)}    {display(parameter_value(key, value))}", "muted")
                note.setWordWrap(True)
                rows.addWidget(note)
        if not self.config:
            rows.addWidget(label("Параметры заданы в самой модели.", "muted"))
        rows.addStretch()
        self.scroll.setWidget(form)
        self.refresh()
        self.overview.show_result(result)
        history = bool(result.get("first_player"))
        self.tabs.setTabVisible(1, history)
        if history:
            self.history.show_result(result)
        analysis = self.run_data.editable and (
            type(self.config.get("seed")) is int or any(model_parameters(self.config))
        )
        self.tabs.setTabVisible(2, len(variants) > 1 or analysis)
        self.comparison.balance.setVisible(analysis)
        if len(variants) > 1 or analysis:
            self.comparison.show_variants(variants, current, self.references.get(current))

    def refresh(self):
        self.edited = dict(self.config)
        self.run.setEnabled(False)
        self.comparison.balance.setEnabled(False)
        self.status.setStyleSheet("color: #ffba71")
        for key, widget in self.fields.items():
            try:
                self.edited[key] = parse_number(key, widget.text(), self.config[key])
            except ValueError:
                kind = "целое число" if type(self.config[key]) is int else "число"
                if key in PROBABILITIES:
                    kind = "процент от 0 до 100"
                self.status.setText(f"«{title(key)}» — введите {kind}.")
                return
            if key in {"players", "steps", "recipe", "deadline"} and self.edited[key] <= 0:
                self.status.setText(f"«{title(key)}» — введите число больше нуля.")
                return
        if numeric(self.edited.get("steps")) and numeric(self.edited.get("deadline")):
            if self.edited["deadline"] > self.edited["steps"]:
                self.status.setText("Срок не может быть больше числа ходов.")
                return
        changed = self.edited != self.config
        if changed and len(self.run_data.results) >= MAX_VARIANTS:
            self.status.setText(
                f"Достигнут предел в {MAX_VARIANTS} варианта. Откройте модель заново."
            )
            return
        self.run.setEnabled(True)
        self.comparison.balance.setEnabled(not changed)
        if changed:
            self.status.setText(
                "После запуска появится новый вариант. Пока показаны прежние результаты."
            )
        else:
            self.status.setStyleSheet("")
            self.status.setText(
                "Измените параметры и запустите расчёт для сравнения." if self.fields else ""
            )

    def run_variant(self):
        self.run_config(self.edited)

    def run_config(self, config, metric=None):
        name = self.variant.currentData()
        if config != self.config:
            if len(self.run_data.results) >= MAX_VARIANTS:
                self.status.setText("Достигнут предел вариантов. Откройте модель заново.")
                return
            index = 1
            while f"Тест {index}" in self.run_data.results:
                index += 1
            name = f"Тест {index}"
        self.pending_metric = metric
        self.requested.emit({name: config if self.run_data.editable else {}})
