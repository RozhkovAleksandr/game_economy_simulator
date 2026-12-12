"""Сопоставление готовых прогонов и исследование цены улучшения."""

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from economy.audience import profile_counts
from economy.reports.overview import METRICS, NAMES, comparison, number
from economy.reports.price_sweep import run_sweep
from economy.ui.charts import LineChart
from economy.ui.style import Selector, button, card, fill_table, label, spin, table
from economy.ui.views import Legend


def scenario_text(snapshot):
    c = snapshot.config
    return (
        f"{c['name']}  ·  {number(snapshot.rows['all']['players'])} игроков  ·  {c['days']} дн.\n"
        f"{c['item']['name']} — {c['item']['price']} к дню {c['goal']['by_day']}    "
        f"{c['upgrade']['name']} — {c['upgrade']['price']}    "
        f"Награда {c['action_reward']} → {c['upgrade']['reward_after']} ({number(100 * c.get('reward_probability', 1))}%)"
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
        header.addWidget(label("Сравнение вариантов", "heading"))
        header.addStretch()
        self.pin = button("Зафиксировать A", "pin")
        self.pin.clicked.connect(self.freeze)
        self.clear = button("Сбросить A", "reset")
        self.clear.clicked.connect(self.reset)
        self.clear.setEnabled(False)
        header.addWidget(self.pin)
        header.addWidget(self.clear)
        layout.addLayout(header)
        self.notes = label("", "muted")
        self.notes.setWordWrap(True)
        layout.addWidget(self.notes)
        variants = QHBoxLayout()
        self.captions = []
        for title in ("A   ·   БАЗОВЫЙ", "B   ·   ПОСЛЕДНИЙ ЗАПУСК"):
            frame = card()
            box = QVBoxLayout(frame)
            box.setContentsMargins(16, 12, 16, 12)
            box.addWidget(label(title, "section"))
            text = label()
            text.setWordWrap(True)
            box.addWidget(text)
            self.captions.append(text)
            variants.addWidget(frame, 1)
        layout.addLayout(variants)
        self.selector = Selector()
        self.selector.currentIndexChanged.connect(self.draw)
        layout.addWidget(self.selector)
        self.table = table(["Показатель", "A", "B", "B − A"])
        self.table.horizontalHeader().setMinimumSectionSize(135)
        layout.addWidget(self.table, 1)
        layout.addWidget(
            label(
                "Изменения долей указаны в процентных пунктах. День покупки — только среди купивших.",
                "muted",
            )
        )

    def freeze(self):
        self.baseline = self.current
        self.display(self.current)

    def reset(self):
        self.baseline = None
        self.display(self.current)

    def display(self, current):
        self.current = current
        base = self.baseline
        self.clear.setEnabled(base is not None)
        self.pin.setText("Заменить A текущим" if base else "Зафиксировать A")
        self.captions[0].setText(scenario_text(base) if base else "Вариант A пока не выбран")
        self.captions[1].setText(scenario_text(current))
        self.selector.clear()
        self.selector.setEnabled(base is not None)
        self.selector.addItem("Вся аудитория", "all")
        if not base:
            self.notes.setText(
                "Зафиксируйте результат текущего запуска как A. Измените параметры слева и снова запустите симуляцию для B."
            )
            self.table.setRowCount(0)
            return
        for key in NAMES:
            if key in base.rows and key in current.rows:
                self.selector.addItem(NAMES[key], key)
        if base is current:
            self.notes.setText(
                "Вариант A сохранён. Измените параметры слева и запустите симуляцию для B."
            )
        else:
            keys = ("seed", "profiles", "audience", "players_per_profile")
            paired = all(base.config.get(k) == current.config.get(k) for k in keys)
            self.notes.setText(
                "Одинаковые аудитория и seed в обоих вариантах."
                if paired
                else "Изменились аудитория или seed. Разница может зависеть от состава игроков и случайных событий."
            )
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


class Experiment(QWidget):
    def __init__(self):
        super().__init__()
        self.result = None
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(0, 16, 0, 0)
        layout.addWidget(label("Как цена улучшения влияет на игроков", "heading"))
        note = label(
            "Для каждой цены повторим симуляцию с настройками из редактора. Все остальные параметры сохранятся.",
            "muted",
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        controls = QHBoxLayout()
        self.low = spin()
        self.high = spin()
        self.step = spin(1)
        self.low.setValue(10)
        self.high.setValue(40)
        self.step.setValue(1)
        for text, widget in (("От", self.low), ("До", self.high), ("Шаг", self.step)):
            controls.addWidget(label(text))
            controls.addWidget(widget, 1)
        self.run = button("Проверить цены", "run", True)
        controls.addWidget(self.run)
        layout.addLayout(controls)
        self.details = label("Задайте диапазон и запустите эксперимент.", "muted")
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        self.charts = []
        self.legends = []
        for title in ("Купили улучшение, %", "Купили цель в срок, %"):
            panel = card()
            box = QVBoxLayout(panel)
            box.setContentsMargins(16, 12, 16, 10)
            header = QHBoxLayout()
            header.addWidget(label(title, "heading"))
            header.addStretch()
            header.addWidget(label("Цена улучшения →", "muted"))
            box.addLayout(header)
            legend = Legend()
            self.legends.append(legend)
            box.addWidget(legend)
            chart = LineChart()
            box.addWidget(chart, 1)
            self.charts.append(chart)
            layout.addWidget(panel, 1)
        for control in (self.low, self.high, self.step):
            control.valueChanged.connect(self.mark_dirty)

    def mark_dirty(self):
        if self.result:
            self.details.setText(
                "Показан предыдущий эксперимент. После изменений проверьте цены заново."
            )

    def task(self, config):
        prices = range(self.low.value(), self.high.value() + 1, self.step.value())
        if not 2 <= len(prices) <= 101:
            raise ValueError("Укажите диапазон и шаг, дающие от 2 до 101 цены.")
        if len(prices) * config["days"] * sum(profile_counts(config).values()) > 5_000_000:
            raise ValueError(
                "Для эксперимента свыше 5 млн дней игроков уменьшите выборку или число цен."
            )
        return lambda: run_sweep(config, list(prices))

    def display(self, result):
        self.result = result
        prices = result["prices"]
        name = result["base_config"]["name"]
        self.details.setText(
            f"{name}   ·   Цен проверено: {len(prices)}   ·   Доли в легенде при цене {prices[-1]}. Наведите курсор на график для других цен."
        )
        for chart, legend, key in zip(
            self.charts, self.legends, ("upgrade_bought_percent", "goal_reached_percent")
        ):
            series = {}
            for row in result["rows"]:
                series.setdefault(row["profile"], []).append(row[key])
            chart.set_data(prices, series, axis="Цена")
            legend.show_values(series, -1)
