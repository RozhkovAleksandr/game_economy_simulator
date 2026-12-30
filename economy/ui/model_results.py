"""Отображение итогов стратегии отдельно от траектории первого игрока."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from economy.models.results import (
    comparison,
    diagnostics,
    display,
    metrics,
    numeric,
    parameter_value,
    summary_table,
    title,
)
from economy.ui.charts import LineChart
from economy.ui.style import COLORS, MINT, Selector, button, card, fill_table, label, table

PALETTE = (*COLORS.values(), "#f38cab", "#e7d776")


def choices(selector, keys, names=title, selected=None):
    current = selector.currentData() if selected is None else selected
    selector.blockSignals(True)
    selector.clear()
    for key in keys:
        selector.addItem(names(key), key)
    if selector.findData(current) >= 0:
        selector.setCurrentIndex(selector.findData(current))
    selector.blockSignals(False)


def update_table(grid, headers, rows, first=0):
    grid.clearContents()
    grid.setColumnCount(len(headers))
    grid.setHorizontalHeaderLabels(headers)
    if first:
        grid.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        grid.setColumnWidth(0, first)
    fill_table(grid, rows)
    grid.scrollToTop()


class Bars(QWidget):
    """Горизонтальная шкала с общим нулём и отдельной подписью значения."""

    def __init__(self):
        super().__init__()
        self.values = []

    def set_values(self, values, percent):
        self.values = values
        self.percent = percent
        self.setMinimumHeight(34 * len(values))
        self.update()

    def paintEvent(self, event):
        if not self.values:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        raw = [v for _, v in self.values if v is not None]
        low = min([0, *raw])
        high = 100 if self.percent else max([0, *raw])
        width = max(1, self.width() - 290)
        scale = width / (high - low or 1)
        origin = 174 - low * scale
        height = self.height() / len(self.values)
        align = Qt.AlignmentFlag.AlignVCenter
        for i, (key, value) in enumerate(self.values):
            y = i * height
            painter.setPen(QColor("#dce6f4"))
            text = painter.fontMetrics().elidedText(title(key), Qt.TextElideMode.ElideRight, 166)
            painter.drawText(QRectF(0, y, 166, height), align, text)
            color = QColor(PALETTE[i % len(PALETTE)])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#27394d"))
            top = y + (height - 10) / 2
            painter.drawRoundedRect(QRectF(174, top, width, 10), 5, 5)
            if value:
                painter.setBrush(color)
                length = value * scale
                painter.drawRoundedRect(
                    QRectF(min(origin, origin + length), top, abs(length), 10), 5, 5
                )
            painter.setPen(color)
            amount = display(value) + ("%" if self.percent and value is not None else "")
            painter.drawText(
                QRectF(174 + width, y, 116, height), align | Qt.AlignmentFlag.AlignRight, amount
            )
        painter.end()


class ModelOverview(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(12)
        frame = card()
        chart_panel = QVBoxLayout(frame)
        chart_panel.setContentsMargins(18, 12, 18, 10)
        row = QHBoxLayout()
        row.addWidget(label("Сравнение стратегий", "heading"), 1)
        self.indicator = Selector()
        self.indicator.setMaximumWidth(290)
        self.indicator.currentIndexChanged.connect(self.draw)
        row.addWidget(self.indicator)
        chart_panel.addLayout(row)
        self.bars = Bars()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;}"
        )
        scroll.setWidget(self.bars)
        scroll.setMinimumHeight(104)
        chart_panel.addWidget(scroll)
        layout.addWidget(frame, 2)

        self.caption = label("", "muted")
        self.caption.setWordWrap(True)
        layout.addWidget(self.caption)
        self.table = table(["Показатель"])
        self.table.horizontalHeader().setMinimumSectionSize(118)
        layout.addWidget(self.table, 4)
        self.diagnostics_panel = card()
        notes = QVBoxLayout(self.diagnostics_panel)
        notes.setContentsMargins(16, 12, 16, 14)
        notes.addWidget(label("Диагностика", "heading"))
        self.notes = label("", "muted")
        self.notes.setWordWrap(True)
        self.note_scroll = QScrollArea()
        self.note_scroll.setWidgetResizable(True)
        self.note_scroll.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;}"
        )
        self.note_scroll.setWidget(self.notes)
        notes.addWidget(self.note_scroll)
        layout.addWidget(self.diagnostics_panel)

    def show_result(self, result):
        self.result = result
        choices(self.indicator, metrics(result))
        self.draw()
        update_table(self.table, *summary_table(result), first=240)
        c = result["config"]
        caption = []
        if "players" in c:
            caption.append(f"Игроков на стратегию · {display(c['players'])}")
        if "deadline" in c:
            caption.append(f"Срок · ход {display(c['deadline'])}")
        if "steps" in c:
            caption.append(f"Всего ходов · {display(c['steps'])}")
        self.caption.setText("      ".join(caption) or "Показатели по стратегиям")
        notes = diagnostics(result)
        self.notes.setText("\n".join(notes))
        self.note_scroll.setFixedHeight(
            min(110, 24 * len(notes) + (15 if any(len(n) > 90 for n in notes) else 0))
        )
        self.note_scroll.verticalScrollBar().setValue(0)
        self.diagnostics_panel.setVisible(bool(notes))

    def draw(self):
        key = self.indicator.currentData()
        values = [(r["policy"], r.get(key)) for r in self.result["summary"]]
        self.bars.set_values(values, key == "goal_percent")


class ModelHistory(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(12)
        frame = card()
        panel = QVBoxLayout(frame)
        panel.setContentsMargins(16, 12, 16, 10)
        row = QHBoxLayout()
        row.addWidget(label("Первый игрок", "heading"), 1)
        self.policy = Selector()
        self.indicator = Selector()
        for selector in (self.policy, self.indicator):
            selector.setMaximumWidth(210)
            row.addWidget(selector)
        self.policy.currentIndexChanged.connect(self.show_player)
        self.indicator.currentIndexChanged.connect(self.draw)
        panel.addLayout(row)
        self.chart = LineChart()
        panel.addWidget(self.chart, 1)
        layout.addWidget(frame, 1)
        layout.addWidget(
            label("График и таблица показывают ходы одного игрока выбранной стратегии.", "muted")
        )
        self.table = table(["Ход"])
        layout.addWidget(self.table, 1)

    def show_result(self, result):
        self.result = result
        choices(self.policy, result["first_player"])
        self.show_player()

    def show_player(self):
        self.steps = self.result["first_player"][self.policy.currentData()]
        keys = list(dict.fromkeys(k for step in self.steps for k in step if k != "step"))
        fields = [k for k in keys if all(numeric(s.get(k)) for s in self.steps)]
        selected = self.indicator.currentData()
        if selected not in fields and "gold" in fields:
            selected = "gold"
        choices(self.indicator, fields, selected=selected)
        self.indicator.setVisible(bool(fields))
        self.chart.setVisible(bool(fields))
        self.draw()
        rows = [[str(i), *(display(s.get(k)) for k in keys)] for i, s in enumerate(self.steps, 1)]
        update_table(self.table, ["Ход", *map(title, keys)], rows)

    def draw(self):
        key = self.indicator.currentData()
        if key is None:
            return
        count = len(self.steps)
        deadline = self.result["config"].get("deadline")
        marker = deadline - 1 if type(deadline) is int and 1 <= deadline <= count else None
        self.chart.set_data(
            range(1, count + 1),
            {key: [s[key] for s in self.steps]},
            percent=False,
            deadline=marker,
            axis="Ход",
            names={key: title(key)},
            colors={key: MINT},
        )


class ModelComparison(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 16, 0, 0)
        layout.setSpacing(12)
        row = QHBoxLayout()
        self.heading = label("", "heading")
        row.addWidget(self.heading, 1)
        self.balance = button("Анализ баланса", "logo")
        row.addWidget(self.balance)
        layout.addLayout(row)
        self.selectors = QWidget()
        row = QHBoxLayout(self.selectors)
        row.setContentsMargins(0, 0, 0, 0)
        self.left, self.right = Selector(), Selector()
        for text, selector in (("Сначала", self.left), ("Затем", self.right)):
            row.addWidget(label(text, "muted"))
            selector.setMinimumWidth(90)
            selector.currentIndexChanged.connect(self.update_metrics)
            row.addWidget(selector, 1)
        layout.addWidget(self.selectors)
        self.diff = label("", "muted")
        self.diff.setWordWrap(True)
        layout.addWidget(self.diff)
        self.indicator = Selector()
        self.indicator.currentIndexChanged.connect(self.draw)
        layout.addWidget(self.indicator)
        self.table = table(["Стратегия", "До", "После", "Разница"])
        layout.addWidget(self.table, 1)
        self.note = label("", "muted")
        layout.addWidget(self.note)
        self.empty = QWidget()
        layout.addWidget(self.empty, 1)

    def show_variants(self, variants, current, reference):
        self.variants = variants
        multiple = len(variants) > 1
        self.heading.setText("Сравнить варианты" if multiple else "Текущий вариант")
        self.balance.setToolTip(f"Анализировать выбранный слева вариант «{current}»")
        for widget in (self.selectors, self.indicator, self.table, self.note):
            widget.setVisible(multiple)
        self.empty.setVisible(not multiple)
        if not multiple:
            self.diff.setText(
                "Подберите значение в анализе баланса или измените параметры слева и запустите "
                "симуляцию. Здесь появится сравнение с исходным вариантом."
            )
            return
        if reference is None:
            reference = next(iter(variants))
            if current == reference:
                current = next(key for key in variants if key != reference)
        choices(self.left, variants, str, reference)
        choices(self.right, variants, str, current)
        self.update_metrics()

    def update_metrics(self):
        self.a, self.b = (self.variants[c.currentData()] for c in (self.left, self.right))
        left, right = self.a["config"], self.b["config"]
        changes = [
            f"{title(k)}    {display(parameter_value(k, left.get(k)))} → "
            f"{display(parameter_value(k, right.get(k)))}"
            for k in dict.fromkeys([*left, *right])
            if left.get(k) != right.get(k)
        ]
        self.diff.setText("      ·      ".join(changes[:4]) or "Параметры одинаковые.")
        right_metrics = set(metrics(self.b))
        choices(self.indicator, [k for k in metrics(self.a) if k in right_metrics])
        self.draw()

    def draw(self):
        key = self.indicator.currentData()
        if not key:
            self.table.setRowCount(0)
            self.note.setText("У вариантов нет общих показателей.")
            return
        self.table.setHorizontalHeaderLabels(
            ["Стратегия", self.left.currentText(), self.right.currentText(), "Разница"]
        )
        fill_table(self.table, comparison(self.a, self.b, key))
        self.note.setText(
            "Разница долей указана в процентных пунктах."
            if key == "goal_percent"
            else "Разница между вторым и первым вариантом."
        )
