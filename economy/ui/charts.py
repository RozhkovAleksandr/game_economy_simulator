"""Интерактивный график по уже рассчитанным рядам. Перемотка не запускает модель."""

from math import ceil, log10

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from economy.audience import NAMES
from economy.reports.overview import number
from economy.ui.style import COLORS


class LineChart(QWidget):
    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumHeight(145)
        self.series = {}
        self.index = None

    def set_data(
        self, xs, series, *, percent=True, deadline=None, axis="День", names=None, colors=None
    ):
        self.xs = xs
        self.series = series
        self.names = names or NAMES
        self.colors = colors or COLORS
        self.percent = percent
        self.axis = axis
        self.deadline = deadline
        self.index = None
        self.end = len(xs) - 1
        self.minimum, self.maximum = 0, 100
        if not percent:
            peak = max([0, *(max(ys) for ys in series.values())])
            bottom = min([0, *(min(ys) for ys in series.values())])
            unit = 10 ** max(-6, ceil(log10(peak - bottom or 1)) - 2)
            self.minimum = -ceil(-bottom / (unit * 4)) * unit * 4
            self.maximum = ceil(peak / (unit * 4)) * unit * 4
            if self.minimum == self.maximum:
                self.maximum = 1
        self.update()

    def set_end(self, index):
        self.end = index
        self.index = None
        self.update()

    def point(self, index, value):
        x = index / (len(self.xs) - 1) if len(self.xs) > 1 else 0.5
        return QPointF(
            self.area.left() + self.area.width() * x,
            self.area.bottom()
            - self.area.height() * (value - self.minimum) / (self.maximum - self.minimum),
        )

    def mouseMoveEvent(self, event):
        if not self.series or not hasattr(self, "area") or not self.area.contains(event.position()):
            self.leaveEvent(event)
            return
        ratio = (event.position().x() - self.area.left()) / self.area.width()
        self.index = min(self.end, max(0, round(ratio * (len(self.xs) - 1))))
        lines = [f"{self.axis} {self.xs[self.index]}"]
        for key, data in self.series.items():
            value = number(data[self.index]) + ("%" if self.percent else "")
            lines.append(f"{self.names[key]}   {value}")
        QToolTip.showText(event.globalPosition().toPoint(), "\n".join(lines), self)
        self.update()

    def leaveEvent(self, event):
        self.index = None
        QToolTip.hideText()
        self.update()

    def paintEvent(self, event):
        if not self.series:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = painter.font()
        font.setPixelSize(12)
        painter.setFont(font)
        suffix = "%" if self.percent else ""
        left = (
            max(
                painter.fontMetrics().horizontalAdvance(number(v) + suffix)
                for v in (self.minimum, self.maximum)
            )
            + 15
        )
        self.area = QRectF(left, 15, max(1, self.width() - left - 26), self.height() - 45)
        center = Qt.AlignmentFlag.AlignCenter
        for i in range(5):
            value = self.minimum + (self.maximum - self.minimum) * i / 4
            y = self.point(0, value).y()
            painter.setPen(QPen(QColor("#2a394e"), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(left, y), QPointF(self.area.right(), y))
            painter.setPen(QColor("#9aacbe"))
            painter.drawText(
                QRectF(0, y - 10, left - 10, 20),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                number(value) + suffix,
            )
        last = len(self.xs) - 1
        count = max(1, min(last, int(self.area.width() / 58)))
        for index in sorted({round(i * last / count) for i in range(count + 1)}):
            x = self.point(index, 0).x()
            painter.drawText(
                QRectF(x - 38, self.area.bottom() + 6, 76, 20), center, str(self.xs[index])
            )
        if self.deadline is not None:
            x = self.point(self.deadline, 0).x()
            painter.setPen(QPen(QColor("#97a8c4"), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x, self.area.top()), QPointF(x, self.area.bottom()))
            painter.drawText(
                QPointF(x + (6 if x < self.area.right() - 85 else -70), 11),
                f"Срок · {self.xs[self.deadline]}",
            )

        for key, data in self.series.items():
            color = QColor(self.colors[key])
            path = QPainterPath(self.point(0, data[0]))
            # Ограничиваем отрисовку длинных историй разрешением экрана.
            step = max(1, self.end // max(1, self.width() * 2))
            for i in range(step, self.end, step):
                path.lineTo(self.point(i, data[i]))
            path.lineTo(self.point(self.end, data[self.end]))
            fill = QPainterPath(path)
            fill.lineTo(self.point(self.end, 0))
            fill.lineTo(self.point(0, 0))
            gradient = QLinearGradient(self.area.topLeft(), self.area.bottomLeft())
            tint = QColor(color)
            tint.setAlpha(33)
            gradient.setColorAt(0, tint)
            tint.setAlpha(0)
            gradient.setColorAt(1, tint)
            painter.fillPath(fill, gradient)
            painter.strokePath(
                path,
                QPen(
                    color,
                    2.5,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                ),
            )
            painter.setBrush(color)
            painter.setPen(QPen(QColor("#141f2e"), 1.5))
            if last <= 20:
                for i in range(self.end + 1):
                    painter.drawEllipse(self.point(i, data[i]), 4, 4)
            else:
                painter.drawEllipse(self.point(self.end, data[self.end]), 4, 4)
        if self.index is not None:
            painter.setPen(QPen(QColor("#8095ae"), 1))
            painter.drawLine(
                self.point(self.index, self.minimum), self.point(self.index, self.maximum)
            )
            for key, data in self.series.items():
                painter.setBrush(QColor(self.colors[key]))
                painter.setPen(QPen(QColor("#ffffff"), 2))
                painter.drawEllipse(self.point(self.index, data[self.index]), 5, 5)
        painter.end()
