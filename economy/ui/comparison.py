"""Сравнение двух запусков симулятора."""

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from economy.audience import NAMES, profile_counts, regular_mistakes
from economy.reports.overview import METRICS, comparison, number
from economy.ui.behavior import LEVELS
from economy.ui.style import Selector, button, card, fill_table, label, table


def scenario_text(snapshot):
    c = snapshot.config
    mistakes = ""
    if "regular" in snapshot.rows:
        level = regular_mistakes(c)
        if level == "random":
            mistakes = "\nОбычный игрок выбирает наугад"
        elif level == "never":
            mistakes = "\nОбычный игрок всегда следует расчёту"
        else:
            mistakes = f"\nОбычный игрок {LEVELS[level][0].lower()} ошибается"
    return (
        f"{c['name']}  ·  {number(snapshot.rows['all']['players'])} игроков  ·  {c['days']} дн.\n"
        f"Цель — «{c['item']['name']}» за {c['item']['price']} золота к {c['goal']['by_day']}-му дню\n"
        f"Улучшение — «{c['upgrade']['name']}» за {c['upgrade']['price']} золота\n"
        f"Награда за день — {c['action_reward']}, после улучшения — {c['upgrade']['reward_after']}"
        f"{mistakes}"
    )


class Comparison(QWidget):
    def __init__(self):
        super().__init__()
        self.baseline = None
        self.current = None
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(0, 16, 0, 0)
        header = QHBoxLayout()
        header.addWidget(label("Сравнить два запуска", "heading"))
        header.addStretch()
        self.pin = button("Запомнить результат", "pin", True)
        self.pin.clicked.connect(self.freeze)
        self.clear = button("Сбросить", "reset")
        self.clear.clicked.connect(self.reset)
        self.balance = button("Анализ баланса", "logo")
        header.addWidget(self.pin)
        header.addWidget(self.clear)
        header.addWidget(self.balance)
        layout.addLayout(header)
        self.notes = label("", "muted")
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)
        variants = QHBoxLayout()
        self.captions = []
        self.cards = []
        self.titles = []
        for title in ("A   ·   ДО ИЗМЕНЕНИЙ", "B   ·   ПОСЛЕ ИЗМЕНЕНИЙ"):
            frame = card()
            self.cards.append(frame)
            box = QVBoxLayout(frame)
            box.setContentsMargins(16, 12, 16, 12)
            self.titles.append(label(title, "section"))
            box.addWidget(self.titles[-1])
            text = label()
            text.setWordWrap(True)
            box.addWidget(text)
            self.captions.append(text)
            variants.addWidget(frame, 1)
        layout.addLayout(variants)
        self.selector = Selector()
        self.selector.currentIndexChanged.connect(self.draw)
        layout.addWidget(self.selector)
        self.table = table(["Показатель", "До", "После", "Разница"])
        self.table.horizontalHeader().setMinimumSectionSize(135)
        layout.addWidget(self.table, 1)
        self.units = label("Для процентов разница показана в процентных пунктах.", "muted")
        layout.addWidget(self.units)
        self.spacer = QWidget()
        layout.addWidget(self.spacer, 1)

    def freeze(self):
        self.baseline = self.current
        self.display(self.current)

    def reset(self):
        self.baseline = None
        self.display(self.current)

    def display(self, current):
        self.current = current
        base = self.baseline
        ready = base is not None and base is not current
        self.clear.setVisible(base is not None)
        self.pin.setVisible(base is not current)
        self.pin.setText("Заменить A" if base else "Запомнить результат")
        self.pin.setToolTip("Использовать текущий запуск как вариант A")
        self.titles[0].setText("A   ·   ДО ИЗМЕНЕНИЙ" if base else "ТЕКУЩИЙ ЗАПУСК")
        self.cards[1].setVisible(ready)
        self.captions[0].setText(scenario_text(base or current))
        self.captions[1].setText(scenario_text(current))
        for widget in (self.table, self.selector, self.units):
            widget.setVisible(ready)
        self.spacer.setVisible(not ready)
        self.selector.clear()
        if not ready:
            self.notes.setText(
                "Сначала запомните текущий результат. Затем измените цену или награду и снова запустите симуляцию."
                if not base
                else "Результат сохранён. Измените цену или награду слева и нажмите «Запустить симуляцию»."
            )
            self.table.setRowCount(0)
            return
        self.selector.addItem("Все игроки", "all")
        for key in NAMES:
            if key in base.rows and key in current.rows:
                self.selector.addItem(NAMES[key], key)
        if profile_counts(base.config) != profile_counts(current.config):
            self.notes.setText("Изменилось число игроков в группах. Это тоже влияет на результат.")
        elif base.config.get("seed") != current.config.get("seed"):
            self.notes.setText("Код повтора изменился. В двух запусках разные случайные события.")
        elif "regular" in current.rows and regular_mistakes(base.config) != regular_mistakes(
            current.config
        ):
            self.notes.setText("Изменилась частота ошибок обычного игрока.")
        elif base.config.get("audience", {}).get("traits") != current.config.get(
            "audience", {}
        ).get("traits"):
            self.notes.setText("Состав аудитории прежний, но изменились правила поведения игроков.")
        else:
            self.notes.setText("Состав аудитории, правила поведения и код повтора не менялись.")
        self.draw()

    def draw(self):
        profile = self.selector.currentData()
        if not profile or not self.baseline:
            return
        rows = []
        for row in comparison(self.baseline, self.current, profile):
            delta = row["delta"]
            sign = "+" if delta is not None and delta > 0 else ""
            rows.append(
                [METRICS[row["metric"]], number(row["a"]), number(row["b"]), sign + number(delta)]
            )
        fill_table(self.table, rows)
