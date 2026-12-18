"""Обзор прогона и разбор истории отдельного игрока."""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QScrollArea,
    QSlider,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from economy.audience import NAMES, regular_mistakes
from economy.reports.overview import CHARTS, number
from economy.ui.charts import LineChart
from economy.ui.style import (
    COLORS,
    Selector,
    button,
    card,
    clear_layout,
    fill_table,
    format_table,
    icon,
    label,
    spin,
    table,
)

REASONS = {
    "goal_affordable": "Золота уже хватает на предмет.",
    "no_payouts": "Наград больше не будет.",
    "no_speedup": "Улучшение не ускорит покупку предмета.",
    "deadline": "После покупки улучшения не хватит времени накопить на предмет к сроку.",
    "faster": "С улучшением игрок быстрее накопит на предмет.",
}


class Legend(QWidget):
    def __init__(self):
        super().__init__()
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(14)
        self.items = {}
        for key, name in NAMES.items():
            text = label()
            text.setStyleSheet(f"color: {COLORS[key]};font-size:13px;font-weight:600")
            self.row.addWidget(text)
            self.items[key] = text
        self.row.addStretch()

    def show_values(self, series, index, percent=True):
        for key, text in self.items.items():
            text.setVisible(key in series)
            if key in series:
                value = number(series[key][index])
                text.setText(f"●  {NAMES[key]}   {value}" + ("%" if percent else ""))


class Overview(QWidget):
    def __init__(self):
        super().__init__()
        self.data = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 14, 0, 0)
        layout.setSpacing(14)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.kpis = []
        for title, detail in [
            ("Купили в срок", ""),
            ("Средний день покупки", "Среди купивших"),
            ("Купили улучшение", "За весь период"),
            ("Остаток золота", "В среднем на игрока"),
        ]:
            frame = card()
            box = QVBoxLayout(frame)
            box.setContentsMargins(14, 11, 12, 12)
            box.addWidget(label(title, "muted"))
            value = label("—", "metric")
            box.addWidget(value)
            note = label(detail, "muted")
            if not detail:
                self.goal_note = note
            box.addWidget(note)
            self.kpis.append(value)
            top.addWidget(frame, 1)
        self.kpis[0].setStyleSheet("color:#64e7c9")
        layout.addLayout(top)

        frame = card()
        graph = QVBoxLayout(frame)
        graph.setContentsMargins(18, 14, 18, 10)
        header = QHBoxLayout()
        header.addWidget(label("Динамика по дням", "heading"))
        header.addStretch()
        self.metric = Selector()
        self.metric.addItems(CHARTS.values())
        self.metric.currentIndexChanged.connect(self.draw_chart)
        header.addWidget(self.metric)
        graph.addLayout(header)
        self.legend = Legend()
        graph.addWidget(self.legend)
        self.chart = LineChart()
        graph.addWidget(self.chart, 1)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.valueChanged.connect(self.seek)
        self.slider.sliderPressed.connect(self.pause)
        self.day = label("", "muted")
        self.play = button("", "run")
        self.play.setToolTip("Воспроизвести по дням или приостановить")
        self.play.clicked.connect(self.toggle)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.speed = Selector()
        self.speed.addItems(["1×", "2×", "5×"])
        self.speed.currentIndexChanged.connect(self.set_speed)
        controls = QHBoxLayout()
        controls.addWidget(self.play)
        controls.addWidget(self.day)
        controls.addWidget(self.slider, 1)
        controls.addWidget(self.speed)
        graph.addLayout(controls)
        layout.addWidget(frame, 3)

        panel = card()
        bottom = QVBoxLayout(panel)
        bottom.setContentsMargins(18, 12, 12, 10)
        self.issues_title = label("Диагностика", "heading")
        bottom.addWidget(self.issues_title)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(58)
        holder = QWidget()
        self.messages = QVBoxLayout(holder)
        self.messages.setContentsMargins(0, 0, 0, 0)
        self.messages.setSpacing(7)
        scroll.setWidget(holder)
        scroll.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget {background: transparent;}"
        )
        bottom.addWidget(scroll)
        layout.addWidget(panel, 1)

    def display(self, data):
        self.pause()
        self.data = data
        self.days = data.snapshot.config["days"]
        deadline = data.snapshot.config["goal"]["by_day"]
        item = data.snapshot.config["item"]["name"]
        goal = f"«{item}» к {deadline}-му дню"
        self.goal_note.setToolTip(goal)
        self.goal_note.setText(
            goal
            if self.goal_note.fontMetrics().horizontalAdvance(goal) < 125
            else f"К {deadline}-му дню"
        )
        row = data.snapshot.rows["all"]
        for text, key in zip(
            self.kpis,
            ("goal_reached_percent", "mean_goal_day", "upgrade_bought_percent", "mean_end_gold"),
        ):
            value = number(row[key]) + ("%" if key.endswith("percent") else "")
            text.setText(value)
            text.setStyleSheet(
                ("color:#64e7c9;" if text is self.kpis[0] else "")
                + ("font-size:18px;" if len(value) > 9 else "")
            )
        self.draw_chart()
        self.slider.setRange(0, self.days)
        self.slider.setValue(self.days)
        self.seek(self.days)
        issues = data.snapshot.issues
        self.issues_title.setText(f"Диагностика  ·  {len(issues)}")
        clear_layout(self.messages)
        for issue in issues or ["Предупреждений нет."]:
            line = QWidget()
            box = QHBoxLayout(line)
            box.setContentsMargins(0, 0, 0, 0)
            glyph = label()
            glyph.setPixmap(
                (icon("warn", "#ffba71") if issues else icon("check", "#4ce1bd")).pixmap(17, 17)
            )
            box.addWidget(glyph)
            message = label(issue, "muted")
            message.setWordWrap(True)
            box.addWidget(message, 1)
            self.messages.addWidget(line)
        self.messages.addStretch()

    def draw_chart(self):
        if not self.data:
            return
        key = list(CHARTS)[self.metric.currentIndex()]
        self.chart.set_data(
            range(self.days + 1),
            self.data.charts[key],
            percent=key != "balance",
            deadline=self.data.snapshot.config["goal"]["by_day"],
        )
        self.seek(min(self.slider.value(), self.days))

    def seek(self, day):
        if not self.data:
            return
        self.day.setText(f"День {day} из {self.days}")
        self.chart.set_end(day)
        self.legend.show_values(self.chart.series, day, self.chart.percent)
        if day == self.days:
            self.pause()

    def pause(self):
        self.timer.stop()
        self.play.setIcon(icon("run"))

    def set_speed(self):
        self.timer.setInterval(
            max(20, min(600, 20000 // self.days) // [1, 2, 5][self.speed.currentIndex()])
        )

    def toggle(self):
        if self.timer.isActive():
            self.pause()
        else:
            if self.slider.value() == self.days:
                self.slider.setValue(0)
            self.play.setIcon(icon("pause"))
            self.set_speed()
            self.timer.start()

    def tick(self):
        self.slider.setValue(min(self.days, self.slider.value() + max(1, self.days // 1000)))


class History(QAbstractTableModel):
    headers = ["День", "Доход", "Траты", "Остаток", "Покупка", "Выбор", "Что выгоднее"]

    def __init__(self, parent):
        super().__init__(parent)
        self.steps = []

    def rowCount(self, parent=QModelIndex()):
        return len(self.steps)

    def columnCount(self, parent=QModelIndex()):
        return len(self.headers)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.headers[section]

    def data(self, index, role):
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignCenter
        if role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ToolTipRole,
            Qt.ItemDataRole.ForegroundRole,
        ):
            return
        step = self.steps[index.row()]
        decision = step.get("upgrade_decision", {})
        recommended = decision.get("recommended_buy")
        mistake = recommended is not None and decision["buy"] != recommended
        if role == Qt.ItemDataRole.ForegroundRole:
            if index.column() == 5 and mistake:
                return QColor("#ffba71")
            return
        advice = choice = "—"
        if decision:
            if decision["reason"] == "goal_affordable":
                advice = "Купить предмет"
            else:
                advice = "Купить улучшение" if decision["reason"] == "faster" else "Копить дальше"
            if recommended is not None:
                choice = "Ошибся" if mistake else "По расчёту"
            if role == Qt.ItemDataRole.ToolTipRole and index.column() in (5, 6):
                return REASONS[decision["reason"]]
        purchases = [a["name"] for a in step["actions"] if a["type"] == "purchase"]
        return [
            step["day"],
            number(step["earned"]),
            number(step["spent"]),
            number(step["balance"]),
            ", ".join(purchases) or "—",
            choice,
            advice,
        ][index.column()]


class Players(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 16, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(label("Результаты по группам", "heading"))
        self.summary = table(
            [
                "Группа",
                "Игроков",
                "В срок",
                "Купили предмет",
                "Улучшение",
                "День покупки",
                "Остаток",
            ]
        )
        self.summary.horizontalHeader().setMinimumSectionSize(114)
        layout.addWidget(self.summary)
        self.distribution = label("", "muted")
        self.distribution.setWordWrap(True)
        layout.addWidget(self.distribution)
        controls = QHBoxLayout()
        controls.addWidget(label("История игрока", "heading"))
        controls.addStretch()
        self.profile = Selector()
        self.profile.currentIndexChanged.connect(self.select_profile)
        controls.addWidget(self.profile)
        controls.addWidget(label("  №"))
        self.session = spin(1)
        self.session.setMinimumWidth(88)
        self.session.valueChanged.connect(self.select_player)
        controls.addWidget(self.session)
        layout.addLayout(controls)
        self.details = label("", "muted")
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        view = self.history_view = QTableView()
        self.history = History(view)
        view.setModel(self.history)
        format_table(view)
        header = view.horizontalHeader()
        header.setMinimumSectionSize(70)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(6, 172)
        layout.addWidget(view, 1)

    def display(self, data):
        self.groups = data.groups
        self.mistakes = regular_mistakes(data.snapshot.config)
        rows = data.snapshot.rows
        fill_table(
            self.summary,
            [
                [
                    NAMES[key],
                    number(row["players"]),
                    number(row["goal_reached_percent"]) + "%",
                    number(row["item_owned_percent"]) + "%",
                    number(row["upgrade_bought_percent"]) + "%",
                    number(row["mean_goal_day"]),
                    number(row["mean_end_gold"]),
                ]
                for key, row in rows.items()
                if key != "all"
            ],
        )
        self.summary.setFixedHeight(56 + 36 * len(self.groups))
        row = rows["all"]
        self.distribution.setText(
            f"В конце симуляции у половины игроков осталось не меньше {number(row['p50'])} золота."
        )
        self.distribution.setToolTip(
            f"Итоговое золото     P10   {number(row['p10'])}      Медиана   {number(row['p50'])}      P90   {number(row['p90'])}"
        )
        self.profile.clear()
        self.session.setValue(1)
        for key in self.groups:
            self.profile.addItem(NAMES[key], key)

    def select_profile(self):
        key = self.profile.currentData()
        if key:
            self.session.setMaximum(len(self.groups[key]))
            self.select_player()

    def select_player(self):
        key = self.profile.currentData()
        if not key:
            return
        player = self.groups[key][self.session.value() - 1]
        has_choices = "traits" in player or (key == "regular" and self.mistakes != "never")
        self.history_view.setColumnHidden(5, not has_choices)
        self.history_view.setColumnHidden(
            6, not has_choices and key not in ("adaptive_investor", "regular")
        )
        description = "Строгие правила"
        if "traits" in player:
            description = "Поведение из файла сценария"
        elif has_choices:
            decisions = mistakes = 0
            for step in player["history"]:
                if decision := step.get("upgrade_decision"):
                    decisions += 1
                    mistakes += decision["buy"] != decision["recommended_buy"]
            description = (
                f"Ошибок при выборе улучшения — {mistakes} из {decisions}"
                if decisions
                else "Выбирать между улучшением и накоплением не пришлось"
            )
        elif key == "regular":
            description = "Всегда следует расчёту"
        day = player["goal_day"]
        outcome = f"Купил предмет в день {day}" if day else "Не купил предмет"
        self.details.setText(f"{description}    ·    {outcome}")
        self.history.beginResetModel()
        self.history.steps = player["history"]
        self.history.endResetModel()
