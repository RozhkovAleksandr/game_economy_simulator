"""Результаты подбора и повторов. На графике показаны только измеренные значения."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QToolTip, QVBoxLayout, QWidget

from economy.models.results import display
from economy.ui.style import MINT, button, card, fill_table, label, table


def amount(value, percent=False):
    if value is None:
        return "—"
    text = display(value)
    if 0 < abs(value) < 0.01:
        text = f"{value:.4g}".replace(".", ",")
    return text + ("%" if percent else "")


def setting(value):
    return str(value).removesuffix(".0").replace(".", ",")


class Measurements(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(130)
        self.setMouseTracking(True)
        self.points = {}
        self.locations = {}

    def paintEvent(self, event):
        if not self.points:
            return
        xs = list(self.points)
        scores = [v for v in self.points.values() if v is not None]
        if self.target:
            scores.extend(x for x in (self.target.low, self.target.high) if x is not None)
        low, high = min(scores), max(scores)
        pad = (high - low) * 0.12 or max(abs(high) * 0.05, 1)
        low, high = low - pad, high + pad
        if self.percent:
            low, high = max(0, low), min(100, high)

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = p.font()
        font.setPixelSize(12)
        p.setFont(font)
        inset = (
            max(p.fontMetrics().horizontalAdvance(amount(v, self.percent)) for v in (low, high))
            + 16
        )
        rect = QRectF(inset, 13, max(1, self.width() - inset - 26), self.height() - 43)

        def x(position):
            return rect.left() + rect.width() * (position - xs[0]) / (xs[-1] - xs[0] or 1)

        def y(score):
            return rect.bottom() - rect.height() * (score - low) / (high - low or 1)

        if self.target:
            top = y(self.target.high if self.target.high is not None else high)
            bottom = y(self.target.low if self.target.low is not None else low)
            p.fillRect(
                QRectF(rect.left(), top, rect.width(), max(2, bottom - top)), QColor("#1d4543")
            )

        for i in range(3):
            value = low + i * (high - low) / 2
            p.setPen(QPen(QColor("#385064"), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(rect.left(), y(value)), QPointF(rect.right(), y(value)))
            p.setPen(QColor("#a3b3c8"))
            p.drawText(
                QRectF(0, y(value) - 10, inset - 9, 20),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                amount(value, self.percent),
            )

        for value in (xs[0], xs[-1]):
            width = p.fontMetrics().horizontalAdvance(setting(value)) + 6
            left = max(0, min(x(value) - width / 2, self.width() - width))
            p.drawText(
                QRectF(left, rect.bottom() + 6, width, 22),
                Qt.AlignmentFlag.AlignCenter,
                setting(value),
            )
        self.locations = {}
        for key, value in self.points.items():
            if value is None:
                continue
            pos = QPointF(x(key), y(value))
            self.locations[key] = pos
            color = MINT if self.target and not self.target.distance(value) else "#82b5ff"
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawEllipse(pos, 4, 4)
        if self.selected in self.locations:
            p.setPen(QPen(QColor("#f4f8ff"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(self.locations[self.selected], 7, 7)
        p.end()

    def mouseMoveEvent(self, event):
        if self.locations:
            key = min(
                self.locations,
                key=lambda k: (event.position() - self.locations[k]).manhattanLength(),
            )
            point = self.locations[key]
            if (event.position() - point).manhattanLength() < 12:
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    f"{setting(key)}   →   {amount(self.points[key], self.percent)}",
                    self,
                )
                return
        QToolTip.hideText()


class BalanceResults(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(11)
        frame = card()
        box = QVBoxLayout(frame)
        box.setContentsMargins(18, 13, 18, 13)
        self.heading = label("", "section")
        self.outcome = label("", "metric")
        self.detail = label("", "muted")
        self.detail.setWordWrap(True)
        for widget in (self.heading, self.outcome, self.detail):
            box.addWidget(widget)
        layout.addWidget(frame)
        controls = QHBoxLayout()
        self.caption = label("", "muted")
        self.caption.setWordWrap(True)
        controls.addWidget(self.caption, 1)
        self.switch = button("Таблица")
        self.switch.clicked.connect(self.toggle)
        controls.addWidget(self.switch)
        layout.addLayout(controls)
        self.stack = QStackedWidget()
        self.plot = Measurements()
        self.grid = table(["Параметр", "Результат"])
        self.stack.addWidget(self.plot)
        self.stack.addWidget(self.grid)
        layout.addWidget(self.stack, 1)
        self.warning = label("", "warning")
        self.warning.setWordWrap(True)
        self.stability = label()
        self.stability.setWordWrap(True)
        layout.addWidget(self.warning)
        layout.addWidget(self.stability)

    def toggle(self):
        self.stack.setCurrentIndex(1 - self.stack.currentIndex())
        self.switch.setText("График" if self.stack.currentIndex() else "Таблица")

    def display(self, result, parameter, target, percent, metric, current):
        self.stack.setCurrentIndex(0)
        self.switch.setText("Таблица")
        plot = self.plot
        plot.percent = percent
        plot.target = target
        plot.selected = None
        warning = ""
        if parameter is None:
            stability = result
            plot.points = dict(enumerate(result.values, 1))
            field = "Номер запуска"
            self.heading.setText("СРЕДНЕЕ ЗА 10 ЗАПУСКОВ")
            self.outcome.setText(amount(stability.average, percent))
            self.detail.setText(f"{metric}   ·   В исходном запуске {amount(current, percent)}")
            caption = "Каждая точка — отдельный запуск."
        else:
            field = parameter.label
            plot.points = result.points
            plot.selected = result.value
            stability = result.stability
            changed = result.value != parameter.value
            heading = "ПОДХОДЯЩЕЕ ЗНАЧЕНИЕ" if changed else "ТЕКУЩЕЕ ЗНАЧЕНИЕ ПОДХОДИТ"
            if not result.matches:
                heading = "ЦЕЛЬ НЕ ДОСТИГНУТА · БЛИЖАЙШИЙ РЕЗУЛЬТАТ"
            self.heading.setText(heading)
            self.outcome.setText(
                f"{setting(parameter.value)}  →  {setting(result.value)}"
                if changed
                else setting(result.value)
            )
            self.detail.setText(
                f"{field}   ·   {metric}    {amount(current, percent)} → {amount(result.score, percent)}"
            )
            caption = f"Проверено значений — {len(plot.points)}."
            if len(set(plot.points.values())) == 1:
                warning = "Показатель одинаков при всех проверенных значениях. Попробуйте другой параметр или стратегию."
            elif result.jump:
                a, b = result.jump
                before, after = plot.points[a], plot.points[b]
                delta = abs(after - before)
                if delta and (delta >= 10 if percent else delta >= 0.1 * abs(before)):
                    unit = " п. п." if percent else ""
                    movement = "растёт" if after > before else "падает"
                    warning = (
                        f"При {setting(a)} → {setting(b)} результат {movement} "
                        f"на {amount(delta)}{unit} за один шаг "
                        f"({amount(before, percent)} → {amount(after, percent)})."
                    )
        if target:
            low, high = amount(target.low, percent), amount(target.high, percent)
            bounds = f"{low} – {high}"
            if target.low is None:
                bounds = f"до {high}"
            if target.high is None:
                bounds = f"от {low}"
            caption += f" Зелёная зона — цель {bounds}."
        self.caption.setText(caption)
        self.warning.setVisible(bool(warning))
        self.warning.setText(warning)
        if stability:
            values = stability.values
            summary = f"Разброс от {amount(min(values), percent)} до {amount(max(values), percent)}"
            if parameter is not None:
                summary = f"Среднее {amount(stability.average, percent)}   ·   " + summary
            if target:
                summary += (
                    f"\nВ пределах цели — {stability.hits(target)} из {len(values)} запусков."
                )
            else:
                summary += "\nСравниваются одни и те же настройки при разных случайных событиях."
            self.stability.setText(summary)
        else:
            self.stability.setText(
                "Модель без seed. Результат получен при одном запуске каждого варианта."
            )
        plot.update()
        self.grid.setHorizontalHeaderLabels([field, metric])
        fill_table(self.grid, [[setting(k), amount(v, percent)] for k, v in plot.points.items()])
        self.grid.clearSelection()
        self.grid.scrollToTop()
        if plot.selected is not None:
            self.grid.selectRow(list(plot.points).index(plot.selected))
