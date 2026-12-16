"""Общие цвета, значки и элементы управления."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

MINT = "#4ce1bd"
COLORS = {"saver": "#4ce1bd", "investor": "#ac98ff", "adaptive_investor": "#ffba71"}
ICONS = {
    "open": "M3 18V5h7l2 3h9v3 M3 19l3-8h16l-3 8z",
    "save": "M4 3h13l4 4v14H4z M8 3v6h8V3 M8 21v-8h9v8",
    "export": "M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5",
    "run": "M6 4v16l13-8z",
    "pause": "M8 5v14M16 5v14",
    "warn": "M12 3 1.5 21h21z M12 9v5 M12 17v.1",
    "pin": "M9 4h10l-3 3v5l3 3H5l3-3V7L5 4z M12 15v6",
    "logo": "M4 18v-5m7 5V9m7 9V6M3 8l7-4 4 1 6-3",
    "check": "M4 12l6 6L20 6",
    "reset": "M4 11a8 8 0 1 1 1 6M4 5v6h6",
}


def icon(key, color="#cbd7e9"):
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 24 24">'
        f'<path d="{ICONS[key]}" stroke="{color}" stroke-width="1.85" stroke-linejoin="round" '
        f'stroke-linecap="round" fill="none"/></svg>'
    )
    pixmap = QPixmap()
    pixmap.loadFromData(svg.encode(), "SVG")
    return QIcon(pixmap)


def label(text="", role=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        widget.setObjectName(role)
    return widget


def button(text, glyph=None, primary=False):
    widget = QPushButton(text)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if glyph:
        widget.setIcon(icon(glyph, "#092520" if primary else "#cbd7e9"))
    if primary:
        widget.setObjectName("primary")
    return widget


class Selector(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#aecee0"), 1.6))
        x, y = self.width() - 15, self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)
        painter.end()


class Percent(QDoubleSpinBox):
    def __init__(self):
        super().__init__()
        self.setRange(0, 100)
        self.setDecimals(6)
        self.setSuffix(" %")
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)

    def textFromValue(self, value):
        return (
            self.locale().toString(value, "f", 6).rstrip("0").rstrip(self.locale().decimalPoint())
        )

    def probability(self):
        return round(self.value() / 100, 8)


def spin(low=0, high=1_000_000_000, suffix=""):
    widget = QSpinBox()
    widget.setRange(low, high)
    widget.setSuffix(suffix)
    widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    widget.setAlignment(Qt.AlignmentFlag.AlignRight)
    widget.setGroupSeparatorShown(True)
    return widget


def card():
    frame = QFrame()
    frame.setObjectName("card")
    return frame


def format_table(widget):
    widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    widget.verticalHeader().hide()
    widget.verticalHeader().setDefaultSectionSize(36)
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    widget.setShowGrid(False)
    widget.setAlternatingRowColors(True)
    widget.setWordWrap(False)
    widget.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)


def table(headers):
    widget = QTableWidget(0, len(headers))
    widget.setHorizontalHeaderLabels(headers)
    format_table(widget)
    widget.horizontalHeader().setMinimumSectionSize(85)
    return widget


def fill_table(widget, rows):
    widget.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            item = QTableWidgetItem(str(value))
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            widget.setItem(i, j, item)


def clear_layout(layout):
    while layout.count():
        child = layout.takeAt(0).widget()
        if child:
            child.deleteLater()


def page():
    widget = QWidget()
    widget.setObjectName("page")
    return widget


STYLE = """
* {font-family: "Segoe UI"; font-size: 14px; color: #eaf0fa;}
QMainWindow, QDialog#behavior, QWidget#page, QScrollArea, QStackedWidget {background: #0c121d; border: none;}
QWidget#sidebar, QFrame#bar {background: #111a28;}
QFrame#card {background: #141f2e; border: 1px solid #243347; border-radius: 12px;}
QLabel {background: transparent; border: none;}
QLabel#brand {font-size: 19px; font-weight: 700;}
QLabel#heading {font-size: 17px; font-weight: 600;}
QLabel#metric {font-size: 27px; font-weight: 650; color: #f4f8ff;}
QLabel#muted {font-size: 13px; color: #a3b3c8;}
QLabel#section {font-size: 12px; font-weight: 700; letter-spacing: 1px; color: #7ddfc9;}
QLabel#warning {color: #ffca87; font-size: 13px;}
QLabel#badge {color: #85ecd8; background: #173b39; font-size: 13px; padding: 5px 10px; border-radius: 7px;}
QLabel#logo {background: #174039; border-radius: 10px; padding: 6px;}
QDialog#behavior QCheckBox {spacing: 9px; padding: 6px 0; font-weight: 600;}
QDialog#behavior QCheckBox::indicator {width: 16px; height: 16px; border: 1px solid #7d97b5; border-radius: 4px;}
QDialog#behavior QCheckBox::indicator:checked {background: #4ce1bd; border: 3px double #12312f; width: 12px; height: 12px;}
QPushButton {background: #1b293b; border: 1px solid #2d3e53; border-radius: 7px; font-weight: 600;
 padding: 7px 12px; min-height: 18px;}
QPushButton:hover {background: #253750; border-color: #45607c;}
QPushButton:pressed {background: #314861;}
QPushButton#primary {background: #4ce1bd; border: none; color: #0a2c29; padding: 11px 16px; font-weight: 700;}
QPushButton#primary:hover {background: #72efd0;}
QPushButton#primary:pressed {background: #3fc7aa;}
QPushButton:disabled, QPushButton#primary:disabled {background: #1b2838; color: #78869e; border-color: #202d3e;}
QLineEdit, QAbstractSpinBox, QComboBox {background: #0e1623; border: 1px solid #304055; padding: 6px 8px;
 border-radius: 6px; selection-background-color: #247868; min-height: 18px;}
QLineEdit:focus, QAbstractSpinBox:focus, QComboBox:focus {border-color: #4ce1bd;}
QLabel:disabled, QLineEdit:disabled, QAbstractSpinBox:disabled {color: #75869d;}
QComboBox QAbstractItemView, QMenu, QToolTip {color: #edf3fa; background: #1c283b; padding: 6px;
 border: 1px solid #3a4b61; selection-background-color: #246557;}
QComboBox {padding-right: 20px;}
QComboBox::drop-down {border: none; width: 22px;}
QComboBox::down-arrow {image:none;}
QTabWidget::pane {border: 0; padding: 0; background: transparent;}
QTabBar::tab {padding: 12px 14px; color: #a6b6cd; border-bottom: 2px solid transparent; font-weight: 600;}
QTabBar::tab:hover {color: #dfe9f9;}
QTabBar::tab:selected {color: #67e8c8; border-bottom: 2px solid #4ce1bd;}
QScrollBar:vertical {background: transparent; width: 8px;}
QScrollBar:horizontal {background: transparent; height: 8px;}
QScrollBar::handle {background: #394c65; border-radius: 4px; min-height: 20px; min-width: 20px;}
QScrollBar::add-line, QScrollBar::sub-line {width:0; height:0;}
QScrollBar::add-page, QScrollBar::sub-page {background:transparent;}
QSlider::groove:horizontal {background:#293c51; height:4px; border-radius:2px;}
QSlider::sub-page:horizontal {background:#4ce1bd; border-radius:2px;}
QSlider::handle:horizontal {background:#4ce1bd; width:12px; margin:-4px 0; border-radius:6px;}
QTableView {background:#141f2e; alternate-background-color:#182536; border:1px solid #25394f;
 border-radius:8px; selection-background-color:#215950; selection-color:white;}
QHeaderView::section {color:#b9cbe0; background:#1b2c40; border:0; padding:8px 3px; font-size:13px; font-weight:600;}
QMessageBox, QFileDialog {background:#172334;}
QProgressBar {border:none;background:#213146;}
QProgressBar::chunk {background:#4ce1bd;}
"""
