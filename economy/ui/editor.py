"""Редактирование экономики и параметров аудитории."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from economy.audience import NAMES, PROFILES, profile_counts
from economy.files import SCENARIOS, read_json
from economy.reports.overview import number
from economy.simulator import MAX_PLAYER_DAYS, validate
from economy.ui.behavior import RULES, BehaviorDialog
from economy.ui.style import COLORS, Percent, button, label, spin


def default_config():
    return read_json(SCENARIOS / "default.json")


def form_tab(tabs, title):
    container = QWidget()
    container.setObjectName("sidebar")
    layout = QVBoxLayout(container)
    layout.setContentsMargins(18, 12, 14, 14)
    layout.setSpacing(9)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(container)
    tabs.addTab(scroll, title)
    return layout


def field(layout, title, widget):
    row = QHBoxLayout()
    text = label(title)
    text.setBuddy(widget)
    widget.caption = text
    row.addWidget(text, 1)
    widget.setFixedWidth(124)
    row.addWidget(widget)
    layout.addLayout(row)
    return widget


def section(layout, text):
    layout.addSpacing(6)
    layout.addWidget(label(text, "section"))


class Editor(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(350)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        layout.addWidget(self.tabs)
        self.traits = {}
        self.economy_tab()
        self.audience_tab()

        footer = QVBoxLayout()
        footer.setContentsMargins(18, 0, 18, 16)
        self.status = label("", "muted")
        self.status.setWordWrap(True)
        footer.addWidget(self.status)
        self.run = button("Запустить симуляцию", "run", True)
        self.run.setShortcut("Ctrl+Return")
        self.run.setToolTip("Ctrl + Enter")
        footer.addWidget(self.run)
        layout.addLayout(footer)

        for widget in self.findChildren(QAbstractSpinBox):
            widget.valueChanged.connect(self.refresh)
        for widget in (self.name, self.item, self.upgrade, self.seed):
            widget.textChanged.connect(self.refresh)
        self.load(default_config())

    def economy_tab(self):
        form = form_tab(self.tabs, "Экономика")
        section(form, "СЦЕНАРИЙ")
        self.name = QLineEdit()
        self.name.setPlaceholderText("Название сценария")
        form.addWidget(self.name)
        self.days = field(form, "Дней симуляции", spin(1, MAX_PLAYER_DAYS))
        self.seed = field(form, "Код повтора (Seed)", QLineEdit())
        self.seed.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.seed.setToolTip(
            "Оставьте этот код, чтобы повторить расчёт с теми же случайными числами."
        )
        self.seed.caption.setToolTip(self.seed.toolTip())
        section(form, "ДОХОД")
        self.start = field(form, "Стартовое золото", spin())
        self.reward = field(form, "Награда за день", spin())
        self.probability = field(form, "Шанс награды", Percent())
        section(form, "ЦЕЛЬ")
        self.item = field(form, "Предмет", QLineEdit())
        self.price = field(form, "Цена предмета", spin())
        self.deadline = field(form, "Купить к дню", spin(1, MAX_PLAYER_DAYS))
        section(form, "УЛУЧШЕНИЕ")
        self.upgrade = field(form, "Название", QLineEdit())
        self.cost = field(form, "Цена улучшения", spin())
        self.after = field(form, "Награда после покупки", spin())
        self.after.setToolTip("Полный размер награды со следующего дня после покупки улучшения.")
        form.addStretch()

    def audience_tab(self):
        form = form_tab(self.tabs, "Аудитория")
        section(form, "СОСТАВ АУДИТОРИИ")
        hint = label(
            "Введите число игроков для каждой группы. Укажите 0, чтобы исключить группу.", "muted"
        )
        hint.setWordWrap(True)
        form.addWidget(hint)
        self.counts = {}
        self.shares = {}
        self.descriptions = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(0, 1)
        for col, caption in enumerate(("Группа", "Игроков", "Доля")):
            align = Qt.AlignmentFlag.AlignLeft if col == 0 else Qt.AlignmentFlag.AlignRight
            grid.addWidget(label(caption, "muted"), 0, col, align)
        for i, key in enumerate(PROFILES):
            row = 1 + i * 3
            title = label(NAMES[key])
            title.setStyleSheet(f"color:{COLORS[key]}; font-weight:600")
            grid.addWidget(title, row, 0)
            self.counts[key] = spin(0, MAX_PLAYER_DAYS)
            self.counts[key].setFixedWidth(100)
            self.counts[key].setAccessibleName(f"Число игроков в группе «{NAMES[key]}»")
            title.setBuddy(self.counts[key])
            grid.addWidget(self.counts[key], row, 1)
            self.shares[key] = label("", "muted")
            self.shares[key].setMinimumWidth(54)
            self.shares[key].setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            grid.addWidget(self.shares[key], row, 2)
            self.descriptions[key] = label("", "muted")
            self.descriptions[key].setWordWrap(True)
            grid.addWidget(self.descriptions[key], row + 1, 0, 1, 3)
            grid.setRowMinimumHeight(row + 2, 4)
        form.addLayout(grid)
        self.total = label("", "heading")
        form.addWidget(self.total)
        form.addSpacing(8)
        self.customize = button("Настроить поведение")
        self.customize.clicked.connect(self.customize_behavior)
        form.addWidget(self.customize)
        reset = button("Сбросить аудиторию", "reset")
        reset.clicked.connect(lambda: self.load_audience(default_config()))
        form.addWidget(reset)
        form.addStretch()

    def customize_behavior(self):
        dialog = BehaviorDialog(self.traits, self)
        if dialog.exec():
            settings = dialog.settings()
            if settings != self.traits:
                self.traits = settings
                self.refresh()
        dialog.deleteLater()

    def load_audience(self, config):
        counts = profile_counts(config)
        self.traits = config.get("audience", {}).get("traits", {})
        self.profile_order = list(dict.fromkeys([*config["profiles"], *PROFILES]))
        for key, control in self.counts.items():
            control.setValue(counts.get(key, 0))
        self.refresh()

    def load(self, config):
        validate(config)
        values = [
            (self.days, config["days"]),
            (self.start, config["start_gold"]),
            (self.reward, config["action_reward"]),
            (self.price, config["item"]["price"]),
            (self.deadline, config["goal"]["by_day"]),
            (self.cost, config["upgrade"]["price"]),
            (self.after, config["upgrade"]["reward_after"]),
        ]
        if any(value > control.maximum() for control, value in values):
            raise ValueError("Редактор поддерживает цены и награды до 1 000 000 000.")
        self.name.setText(config["name"])
        self.seed.setText(str(config.get("seed", 20261113)))
        self.item.setText(config["item"]["name"])
        self.upgrade.setText(config["upgrade"]["name"])
        self.probability.setValue(100 * config.get("reward_probability", 1))
        for control, value in values:
            control.setValue(value)
        self.load_audience(config)

    def refresh(self):
        total = sum(control.value() for control in self.counts.values())
        self.total.setText(f"Всего игроков   {number(total)}")
        for key in PROFILES:
            count = self.counts[key].value()
            share = 100 * count / total if total else 0
            self.shares[key].setText(f"{number(share)}%" if total else "—")
            description = RULES[key]
            if key in self.traits:
                lo, hi = self.traits[key]["rationality"]
                chance = number(lo * 100) if lo == hi else f"{number(lo * 100)}–{number(hi * 100)}"
                description = f"Рассчитывает выгоду в {chance}% случаев."
            self.descriptions[key].setText(description)
        self.problem = ""
        if not total:
            self.problem = "В «Аудитории» добавьте хотя бы одного игрока."
        elif self.deadline.value() > self.days.value():
            self.problem = "Срок покупки выходит за пределы симуляции. Увеличьте число дней или сократите срок."
        elif total * self.days.value() > MAX_PLAYER_DAYS:
            limit = MAX_PLAYER_DAYS // self.days.value()
            self.problem = f"Для выбранной длительности уменьшите аудиторию до {number(limit)} чел."
        self.status.setText(
            self.problem or f"Игроков  {number(total)}     ·     Дней  {number(self.days.value())}"
        )
        self.status.setStyleSheet("color: #ffba71" if self.problem else "")
        self.run.setEnabled(not self.problem)
        self.changed.emit()

    def config(self):
        if self.problem:
            raise ValueError(self.problem)
        for field, name in (
            (self.name, "сценария"),
            (self.item, "предмета"),
            (self.upgrade, "улучшения"),
        ):
            if not field.text().strip():
                raise ValueError(f"Введите название {name}.")
        try:
            seed = int(self.seed.text())
        except ValueError as error:
            raise ValueError("Введите целое число в поле «Код повтора (Seed)».") from error
        item = self.item.text().strip()
        config = {
            "name": self.name.text().strip(),
            "days": self.days.value(),
            "start_gold": self.start.value(),
            "action_reward": self.reward.value(),
            "reward_probability": self.probability.probability(),
            "seed": seed,
            "item": {"name": item, "price": self.price.value()},
            "upgrade": {
                "name": self.upgrade.text().strip(),
                "price": self.cost.value(),
                "reward_after": self.after.value(),
            },
            "goal": {"type": "own_item", "item": item, "by_day": self.deadline.value()},
        }
        counts = {
            key: self.counts[key].value() for key in self.profile_order if self.counts[key].value()
        }
        config["profiles"] = list(counts)
        config["audience"] = {"counts": counts}
        traits = {key: self.traits[key] for key in counts if key in self.traits}
        if traits:
            config["audience"]["traits"] = traits
        validate(config)
        return config
