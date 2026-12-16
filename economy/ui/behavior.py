"""Выбор между правилом группы и индивидуальными решениями."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QDialog, QGridLayout, QHBoxLayout, QTabWidget, QVBoxLayout

from economy.audience import NAMES, PROFILES, TRAITS
from economy.files import SCENARIOS, read_json
from economy.ui.style import Percent, button, label, page

RULES = {
    "saver": "Копит на предмет и пропускает улучшение.",
    "investor": "Сначала покупает улучшение, затем предмет.",
    "adaptive_investor": "Покупает улучшение, если так быстрее достигнет цели в срок.",
}

FIELDS = {
    "rationality": (
        "Рациональность",
        "Как часто игрок сравнивает оба пути и покупает улучшение, только если так быстрее достигнет цели в срок.",
    ),
    "investment": (
        "Шанс купить улучшение без расчёта",
        "Если игрок не оценивает выгоду, то при 60% он купит улучшение в среднем в 6 случаях из 10. В остальных продолжит копить.",
    ),
}


class BehaviorDialog(QDialog):
    def __init__(self, traits, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Поведение игроков")
        self.setObjectName("behavior")
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 20)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        layout.addWidget(self.tabs)
        self.custom = {}
        self.bounds = {}
        self.rules = {}
        presets = read_json(SCENARIOS / "audience.json")["audience"]["traits"]
        for key in PROFILES:
            self.add_group(key, key in traits, traits.get(key, presets[key]))
        self.tabs.currentChanged.connect(self.refresh)

        self.error = label("", "warning")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = button("Отмена")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.apply = button("Применить", "check", True)
        self.apply.clicked.connect(self.accept)
        buttons.addWidget(self.apply)
        layout.addLayout(buttons)
        self.refresh()

    def add_group(self, key, custom, ranges):
        tab = page()
        self.tabs.addTab(tab, NAMES[key])
        box = QVBoxLayout(tab)
        box.setContentsMargins(0, 16, 0, 0)
        box.setSpacing(12)
        rule = label(RULES[key])
        self.rules[key] = rule
        rule.setWordWrap(True)
        box.addWidget(rule)
        enabled = QCheckBox("Задать вероятности для этой группы")
        enabled.setChecked(custom)
        self.custom[key] = enabled
        box.addWidget(enabled)

        fields = page()
        grid = QGridLayout(fields)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(10)
        for col, text in enumerate(("От", "До"), 1):
            grid.addWidget(label(text, "muted"), 0, col, Qt.AlignmentFlag.AlignCenter)
        self.bounds[key] = {}
        for i, trait in enumerate(TRAITS):
            title, hint = FIELDS[trait]
            row = 2 * i + 1
            grid.addWidget(label(title), row, 0)
            pair = [Percent(), Percent()]
            self.bounds[key][trait] = pair
            for col, (control, value) in enumerate(zip(pair, ranges[trait]), 1):
                control.setFixedWidth(90)
                control.setValue(100 * value)
                control.valueChanged.connect(self.refresh)
                grid.addWidget(control, row, col)
            note = label(hint, "muted")
            note.setWordWrap(True)
            grid.addWidget(note, row + 1, 0, 1, 3)
        grid.setColumnStretch(0, 1)
        box.addWidget(fields)
        info = label(
            "У каждого игрока свои значения в заданных пределах. Для одинакового шанса укажите одно число в обоих полях.",
            "muted",
        )
        info.setWordWrap(True)
        box.addWidget(info)
        box.addStretch()
        tab.fields = (fields, info)
        enabled.toggled.connect(self.refresh)

    def refresh(self):
        problem = ""
        resize = False
        for index, (key, ranges) in enumerate(self.bounds.items()):
            custom = self.custom[key].isChecked()
            visible = custom and index == self.tabs.currentIndex()
            for widget in self.tabs.widget(index).fields:
                if widget.isHidden() == visible:
                    widget.setVisible(visible)
                    resize = True
            self.rules[key].setText(
                "Пока на предмет не хватает золота, игрок решает, купить ли доступное улучшение."
                if custom
                else RULES[key]
            )
            if custom and not problem:
                for trait, (low, high) in ranges.items():
                    if low.value() > high.value():
                        problem = (
                            f"{NAMES[key]} · {FIELDS[trait][0]}. «От» должно быть не больше «До»."
                        )
                        break
        self.apply.setEnabled(not problem)
        resize |= bool(problem) != bool(self.error.text())
        self.error.setText(problem)
        self.error.setVisible(bool(problem))
        if resize and self.isVisible():
            QTimer.singleShot(0, self.fit_dialog)

    def fit_dialog(self):
        if not self.isVisible():
            return
        center = self.frameGeometry().center()
        self.tabs.updateGeometry()
        self.adjustSize()
        rect = self.frameGeometry()
        rect.moveCenter(center)
        screen = self.screen().availableGeometry()
        if rect.bottom() > screen.bottom():
            rect.moveBottom(screen.bottom())
        if rect.top() < screen.top():
            rect.moveTop(screen.top())
        self.move(rect.topLeft())

    def settings(self):
        return {
            key: {trait: [c.probability() for c in controls] for trait, controls in ranges.items()}
            for key, ranges in self.bounds.items()
            if self.custom[key].isChecked()
        }
