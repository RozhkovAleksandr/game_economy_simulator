"""Редактирование экономики и параметров аудитории."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from economy.audience import PROFILES, TRAITS
from economy.files import SCENARIOS, read_json
from economy.reports.overview import NAMES, number
from economy.simulator import MAX_PLAYER_DAYS, validate
from economy.ui.style import COLORS, Selector, button, label, spin


def default_config():
    return read_json(SCENARIOS / "audience.json")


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
        self.mode.currentIndexChanged.connect(self.refresh)
        self.load(default_config())

    def economy_tab(self):
        form = form_tab(self.tabs, "Экономика")
        section(form, "СЦЕНАРИЙ")
        self.name = QLineEdit()
        form.addWidget(self.name)
        self.days = field(form, "Дней симуляции", spin(1, MAX_PLAYER_DAYS))
        self.seed = field(form, "Seed", QLineEdit())
        self.seed.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.seed.setToolTip(
            "Одинаковый seed повторяет случайные события в сравниваемых сценариях."
        )
        section(form, "ДОХОД")
        self.start = field(form, "Стартовое золото", spin())
        self.reward = field(form, "Награда за день", spin())
        self.probability = field(form, "Шанс награды", Percent())
        section(form, "ЦЕЛЬ")
        self.item = field(form, "Предмет", QLineEdit())
        self.price = field(form, "Цена предмета", spin())
        self.deadline = field(form, "Успеть к дню", spin(1, MAX_PLAYER_DAYS))
        section(form, "УЛУЧШЕНИЕ")
        self.upgrade = field(form, "Название", QLineEdit())
        self.cost = field(form, "Цена улучшения", spin())
        self.after = field(form, "Новая награда", spin())
        self.after.setToolTip("Полный размер награды со следующего дня после покупки улучшения.")
        form.addStretch()

    def audience_tab(self):
        form = form_tab(self.tabs, "Аудитория")
        section(form, "ПОВЕДЕНИЕ")
        self.mode = Selector()
        self.mode.addItems(
            ["Индивидуальные предпочтения", "Эталонные стратегии", "Эталонные · равные группы"]
        )
        form.addWidget(self.mode)
        self.total = field(form, "Всего игроков", spin(1, MAX_PLAYER_DAYS))
        self.per_group = field(form, "В каждом профиле", spin(1, MAX_PLAYER_DAYS))
        self.per_group.setValue(1000)
        self.shares = {}
        self.selected = {}
        self.bounds = {}
        self.hint = label("", "muted")
        self.hint.setWordWrap(True)
        form.addWidget(self.hint)
        for key in PROFILES:
            grid = QGridLayout()
            grid.setContentsMargins(0, 8, 0, 4)
            grid.setSpacing(6)
            title = label(NAMES[key])
            title.setStyleSheet(f"color:{COLORS[key]}; font-weight:600")
            grid.addWidget(title, 0, 0, 1, 2)
            self.shares[key] = spin(0, 100, " %")
            self.shares[key].setFixedWidth(72)
            grid.addWidget(self.shares[key], 0, 2)
            self.selected[key] = QCheckBox("Вкл.")
            self.selected[key].toggled.connect(self.refresh)
            grid.addWidget(self.selected[key], 0, 2)
            self.bounds[key] = {}
            for row, (trait, caption) in enumerate(
                zip(TRAITS, ("Рациональность", "Инвестиции")), 1
            ):
                grid.addWidget(label(caption, "muted"), row, 0)
                pair = [Percent(), Percent()]
                for column, control in enumerate(pair, 1):
                    control.setFixedWidth(72)
                    control.setToolTip("Минимум" if column == 1 else "Максимум")
                    grid.addWidget(control, row, column)
                self.bounds[key][trait] = pair
            grid.setColumnStretch(0, 1)
            form.addLayout(grid)
        reset = button("Сбросить аудиторию", "reset")
        reset.clicked.connect(lambda: self.load_audience(default_config()))
        form.addWidget(reset)
        form.addStretch()

    def load_audience(self, config):
        defaults = default_config()["audience"]
        audience = config.get("audience", {})
        self.profile_order = list(config["profiles"])
        self.mode.setCurrentIndex(0 if "traits" in audience else 1 if audience else 2)
        count = len(self.profile_order)
        self.per_group.setValue(
            config.get("players_per_profile", max(1, audience.get("players", 1) // count))
        )
        self.total.setValue(audience.get("players", self.per_group.value() * count))
        for key in PROFILES:
            chosen = key in self.profile_order
            self.selected[key].setChecked(chosen)
            share = 0
            if chosen:
                share = 100 // count + (self.profile_order.index(key) < 100 % count)
            self.shares[key].setValue(audience.get("shares", {}).get(key, share))
            ranges = audience.get("traits", {}).get(key, defaults["traits"][key])
            for trait, pair in self.bounds[key].items():
                for control, value in zip(pair, ranges[trait]):
                    control.setValue(value * 100)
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
        mode = self.mode.currentIndex()
        equal = mode == 2
        for control, visible in ((self.total, not equal), (self.per_group, equal)):
            control.setVisible(visible)
            control.caption.setVisible(visible)
        for key in PROFILES:
            self.shares[key].setVisible(not equal)
            self.selected[key].setVisible(equal)
            for pair in self.bounds[key].values():
                for control in pair:
                    control.setEnabled(mode == 0 and self.shares[key].value() > 0)
        total = self.total.value()
        if equal:
            total = self.per_group.value() * sum(c.isChecked() for c in self.selected.values())
        shares = sum(s.value() for s in self.shares.values())
        self.hint.setText(
            "Диапазоны от минимума до максимума. Рациональность — шанс следовать расчёту. Инвестиции — шанс покупки в остальных случаях."
            if mode == 0
            else "Накопитель копит на цель. Инвестор сначала покупает улучшение. Адаптивный сравнивает число выплат до цели."
        )
        status = f"{number(total)} игроков   ·   {self.days.value()} дн."
        if not equal:
            status += f"   ·   Доли {shares}%"
        self.status.setText(status)
        self.status.setStyleSheet("color: #ffba71" if not equal and shares != 100 else "")
        self.changed.emit()

    def config(self):
        try:
            seed = int(self.seed.text())
        except ValueError as error:
            raise ValueError("Введите целое число в поле Seed.") from error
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
        order = list(dict.fromkeys([*self.profile_order, *PROFILES]))
        if self.mode.currentIndex() == 2:
            config["profiles"] = [key for key in order if self.selected[key].isChecked()]
            config["players_per_profile"] = self.per_group.value()
        else:
            profiles = [key for key in order if self.shares[key].value()]
            config["profiles"] = profiles
            audience = {
                "players": self.total.value(),
                "shares": {key: self.shares[key].value() for key in profiles},
            }
            if self.mode.currentIndex() == 0:
                audience["traits"] = {
                    key: {
                        trait: [c.probability() for c in pair]
                        for trait, pair in self.bounds[key].items()
                    }
                    for key in profiles
                }
            config["audience"] = audience
        validate(config)
        return config
