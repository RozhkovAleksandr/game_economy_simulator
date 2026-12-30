"""Подбор одного параметра и отдельная проверка стабильности текущего варианта."""

from functools import partial
from threading import Event

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QProgressBar,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from economy.balance.analysis import Analysis, Grid, Target
from economy.models.results import numeric
from economy.ui.balance_results import BalanceResults, amount, setting
from economy.ui.model_results import choices
from economy.ui.style import Selector, button, icon, label
from economy.ui.worker import Worker


def entry(name):
    field = QLineEdit()
    field.setAccessibleName(name)
    field.setAlignment(Qt.AlignmentFlag.AlignRight)
    return field


def write_number(field, value):
    field.setText("" if value is None else setting(value))


def read_number(field, optional=False):
    text = field.text().strip().replace(",", ".")
    if optional and not text:
        return None
    try:
        value = float(text)
        if not numeric(value):
            raise ValueError
        return value
    except ValueError:
        raise ValueError(f"Введите число в поле «{field.accessibleName()}».") from None


class BalanceDialog(QDialog):
    progress = Signal(str, int)

    def __init__(self, scenario, parent, selected=None):
        super().__init__(parent)
        self.scenario = scenario
        self.worker = None
        self.closing = False
        self.proposal = None
        self.setObjectName("balance")
        self.setWindowTitle("Анализ баланса")
        self.setMinimumWidth(560)
        self.resize(660, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 19, 24, 20)
        layout.setSpacing(13)
        self.heading = label(scenario.name, "heading")
        self.heading.setWordWrap(True)
        layout.addWidget(self.heading)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        form = QWidget()
        self.stack.addWidget(form)
        self.report = BalanceResults()
        self.stack.addWidget(self.report)
        box = QVBoxLayout(form)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(14)
        self.mode = QTabBar()
        self.mode.setDrawBase(False)
        self.mode.setExpanding(False)
        self.mode.addTab("Подбор параметра")
        self.mode.addTab("Стабильность")
        self.mode.setTabVisible(0, bool(scenario.parameters))
        self.mode.setTabVisible(1, scenario.seeded)
        self.mode.setCurrentIndex(0 if scenario.parameters else 1)
        box.addWidget(self.mode)
        fields = QGridLayout()
        fields.setVerticalSpacing(12)
        fields.setHorizontalSpacing(22)
        fields.setColumnStretch(1, 1)
        box.addLayout(fields)
        self.parameter, self.policy, self.indicator = Selector(), Selector(), Selector()
        for i, (caption, selector) in enumerate(
            (
                ("Что изменить", self.parameter),
                ("Стратегия", self.policy),
                ("Показатель", self.indicator),
            )
        ):
            selector.setAccessibleName(caption)
            selector.caption = label(caption)
            selector.caption.setBuddy(selector)
            fields.addWidget(selector.caption, i, 0)
            fields.addWidget(selector, i, 1)
        for param in scenario.parameters:
            self.parameter.addItem(param.label, param.key)
        choices(self.policy, scenario.policies, scenario.policies.get, selected)
        self.target_label = label("Желаемый результат")
        fields.addWidget(self.target_label, 3, 0)
        self.interval = QWidget()
        pair = QHBoxLayout(self.interval)
        pair.setContentsMargins(0, 0, 0, 0)
        self.low, self.high = entry("Результат от"), entry("Результат до")
        for name, control in (("от", self.low), ("до", self.high)):
            pair.addWidget(label(name, "muted"))
            pair.addWidget(control, 1)
        fields.addWidget(self.interval, 3, 1)
        self.now = label("", "muted")
        self.now.setWordWrap(True)
        box.addWidget(self.now)

        self.more = button("Границы поиска")
        self.more.setCheckable(True)
        box.addWidget(self.more, 0, Qt.AlignmentFlag.AlignLeft)
        self.limits = QWidget()
        line = QHBoxLayout(self.limits)
        line.setContentsMargins(0, 0, 0, 0)
        self.start = entry("Поиск от")
        self.end = entry("Поиск до")
        self.step = entry("Шаг")
        for name, field in (("От", self.start), ("До", self.end), ("Шаг", self.step)):
            line.addWidget(label(name, "muted"))
            line.addWidget(field, 1)
        box.addWidget(self.limits)
        self.hint = label("", "muted")
        self.hint.setWordWrap(True)
        box.addWidget(self.hint)
        box.addStretch()
        self.message = label("", "warning")
        self.message.setWordWrap(True)
        self.message.hide()
        layout.addWidget(self.message)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setFixedHeight(4)
        self.bar.setTextVisible(False)
        self.bar.hide()
        layout.addWidget(self.bar)
        actions = QHBoxLayout()
        self.back = button("Назад")
        self.close_button = button("Закрыть")
        self.go = button("Подобрать значение", "run", True)
        self.apply = button("Применить и сравнить", "check", True)
        actions.addWidget(self.back)
        actions.addStretch()
        for widget in (self.close_button, self.go, self.apply):
            actions.addWidget(widget)
        layout.addLayout(actions)
        for btn in (self.back, self.close_button, self.go, self.apply, self.more):
            btn.setAutoDefault(False)

        self.parameter.currentIndexChanged.connect(self.set_parameter)
        self.policy.currentIndexChanged.connect(self.set_policy)
        self.indicator.currentIndexChanged.connect(self.set_metric)
        self.mode.currentChanged.connect(self.refresh)
        self.more.toggled.connect(self.refresh)
        self.go.clicked.connect(self.calculate)
        self.back.clicked.connect(self.setup)
        self.apply.clicked.connect(self.accept)
        self.close_button.clicked.connect(self.stop_or_close)
        self.progress.connect(self.update_progress)
        self.set_parameter()
        self.set_policy()
        self.setup()

    @property
    def tuning(self):
        return self.mode.currentIndex() == 0

    @property
    def selected(self):
        return self.scenario.parameters[self.parameter.currentIndex()]

    @property
    def current(self):
        return self.scenario.rows[self.policy.currentData()][self.indicator.currentData()]

    def set_parameter(self):
        if self.scenario.parameters:
            for field, value in zip((self.start, self.end, self.step), self.selected.bounds()):
                write_number(field, value)
        if self.indicator.count():
            self.refresh()

    def set_policy(self):
        row = self.scenario.rows[self.policy.currentData()]
        options = [k for k in self.scenario.indicators if numeric(row.get(k))]
        choices(self.indicator, options, self.scenario.indicators.get)
        self.set_metric()

    def set_metric(self):
        metric = self.indicator.currentData()
        rule = self.scenario.goals.get(metric, {})
        if "min" in rule or "max" in rule:
            low, high = rule.get("min"), rule.get("max")
        elif self.scenario.percent(metric):
            low, high = 60, 70
        else:
            width = abs(self.current) * 0.1 or 1
            low, high = round(self.current - width, 8), round(self.current + width, 8)
        write_number(self.low, low)
        write_number(self.high, high)
        self.refresh()

    def refresh(self):
        metric = self.indicator.currentData()
        percent = self.scenario.percent(metric)
        for widget in (
            self.parameter,
            self.parameter.caption,
            self.target_label,
            self.interval,
            self.more,
        ):
            widget.setVisible(self.tuning)
        self.target_label.setText("Желаемый результат" + (", %" if percent else ""))
        self.more.setIcon(icon("up" if self.more.isChecked() else "down"))
        self.limits.setVisible(self.tuning and self.more.isChecked())
        self.go.setText("Подобрать значение" if self.tuning else "Проверить стабильность")
        current = amount(self.current, percent)
        if self.tuning:
            self.now.setText(
                f"Сейчас   ·   {self.selected.label} — {setting(self.selected.value)}     →     {current}"
            )
            seeded = "Проверим рекомендацию на 5 запусках с разными кодами повтора."
            self.hint.setText(
                "Если значений больше 25, поиск будет выборочным. "
                + (seeded if self.scenario.seeded else "Модель без seed. Повторы недоступны.")
            )
        else:
            self.now.setText(f"В исходном запуске   ·   {current}")
            self.hint.setText(
                "Выполним 10 запусков с разными кодами повтора. Остальные параметры останутся прежними."
            )
        self.message.hide()

    def setup(self):
        self.stack.setCurrentIndex(0)
        self.heading.setText(self.scenario.name)
        self.back.hide()
        self.apply.hide()
        self.go.show()
        self.close_button.setText("Закрыть")
        self.proposal = None
        self.refresh()

    def calculate(self):
        self.cancel = Event()
        job = Analysis(
            self.scenario,
            self.policy.currentData(),
            self.indicator.currentData(),
            self.cancel,
            self.progress.emit,
        )
        self.target = None
        try:
            if self.tuning:
                self.target = Target(read_number(self.low, True), read_number(self.high, True))
                if self.scenario.percent(job.metric) and any(
                    v is not None and not 0 <= v <= 100 for v in (self.target.low, self.target.high)
                ):
                    raise ValueError("Задайте процент от 0 до 100.")
                grid = Grid(read_number(self.start), read_number(self.end), read_number(self.step))
                grid.ticks(self.selected)
                task = partial(job.search, self.selected, grid, self.target)
            else:
                rule = self.scenario.goals.get(job.metric, {})
                if "min" in rule or "max" in rule:
                    self.target = Target(rule.get("min"), rule.get("max"))
                task = job.stability
        except ValueError as error:
            self.message.setText(str(error))
            self.message.show()
            return
        self.stack.setEnabled(False)
        self.message.hide()
        self.go.hide()
        self.close_button.setText("Остановить")
        self.bar.show()
        self.worker = Worker(task)
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def update_progress(self, phase, count):
        if self.worker is not None:
            self.message.setText(
                f"{phase}…   ·   Готово запусков — {count}" if count else f"{phase}…"
            )
            self.message.show()

    def complete(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        if self.closing:
            self.reject()
            return
        self.stack.setEnabled(True)
        self.bar.hide()
        self.setup()
        if self.cancel.is_set() or worker.error is not None:
            error = worker.error or "Расчёт остановлен. Настройки не изменены."
            self.message.setToolTip(error)
            self.message.setText(error if len(error) <= 240 else error[:240] + "…")
            self.message.show()
            return
        result = worker.value
        self.heading.setText(f"{self.policy.currentText()}   ·   {self.indicator.currentText()}")
        self.report.display(
            result,
            self.selected if self.tuning else None,
            self.target,
            self.scenario.percent(self.indicator.currentData()),
            self.indicator.currentText(),
            self.current,
        )
        self.stack.setCurrentIndex(1)
        self.back.show()
        self.go.hide()
        if self.tuning and result.value != self.selected.value:
            self.proposal = self.selected.update(self.scenario.config, result.value)
            self.apply.setText("Применить и сравнить" if result.matches else "Применить ближайшее")
            self.apply.show()

    def stop_or_close(self):
        if self.worker:
            self.cancel.set()
        else:
            self.reject()

    def reject(self):
        if self.worker:
            self.closing = True
            self.cancel.set()
        else:
            super().reject()
