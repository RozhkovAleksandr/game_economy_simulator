"""Настройка решений обычного игрока в панели аудитории."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSlider, QVBoxLayout

from economy.audience import MISTAKE_RATES
from economy.ui.style import label

RULES = {
    "saver": "Копит на предмет и пропускает улучшение.",
    "investor": "Сначала покупает улучшение, затем предмет.",
    "adaptive_investor": "Покупает улучшение, если так быстрее достигнет цели в срок.",
}

LEVELS = {
    "never": ("Никогда", "Всегда выбирает так же, как «Умный игрок»."),
    "rarely": ("Редко", "В среднем 1 раз из 10 выбирает иначе, чем «Умный игрок»."),
    "sometimes": ("Иногда", "В среднем 1 раз из 4 выбирает иначе, чем «Умный игрок»."),
    "often": ("Часто", "В среднем 1 раз из 3 выбирает иначе, чем «Умный игрок»."),
    "random": ("Наугад", "С равным шансом покупает улучшение или продолжает копить."),
}


class MistakesControl(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(5)
        header = QHBoxLayout()
        title = label("Как часто ошибается?")
        header.addWidget(title, 1)
        self.level = label("", "badge")
        header.addWidget(self.level)
        layout.addLayout(header)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Как часто ошибается обычный игрок")
        self.slider.setRange(0, len(MISTAKE_RATES) - 1)
        self.slider.setPageStep(1)
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slider.setMinimumHeight(20)
        title.setBuddy(self.slider)
        layout.addWidget(self.slider)
        ends = QHBoxLayout()
        ends.addWidget(label("Никогда", "muted"))
        ends.addStretch()
        ends.addWidget(label("Наугад", "muted"))
        layout.addLayout(ends)
        self.hint = label("", "muted")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.slider.valueChanged.connect(self.refresh)
        self.refresh()

    def value(self):
        return tuple(MISTAKE_RATES)[self.slider.value()]

    def set_value(self, level):
        self.slider.setValue(tuple(MISTAKE_RATES).index(level))

    def refresh(self):
        name, hint = LEVELS[self.value()]
        self.level.setText(name)
        self.hint.setText(hint)
        self.slider.setAccessibleDescription(hint)
