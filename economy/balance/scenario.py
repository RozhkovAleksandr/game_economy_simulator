"""Единый выбор параметров и показателей. Расчёты остаются в исходных моделях."""

from dataclasses import dataclass
from decimal import Decimal
from threading import Event

from economy.audience import NAMES, profile_counts
from economy.models.results import PROBABILITIES, metrics, numeric, title
from economy.models.runner import Cancelled, run_model
from economy.models.source import Model
from economy.reports.overview import METRICS
from economy.simulator import run_one, validate


@dataclass(frozen=True)
class Parameter:
    key: str
    label: str
    value: int | float
    minimum: int | float = 0
    maximum: int | float = 10**15
    probability: bool = False

    @property
    def integer(self):
        return type(self.value) is int and not self.probability

    def bounds(self):
        """Начальный диапазон в единицах, которые видит пользователь."""
        v = self.value
        if self.probability:
            return 0, 100, 1
        if self.integer:
            step = 1
        else:
            decimals = -Decimal(str(v)).normalize().as_tuple().exponent
            step = 10 ** -min(8, max(2, decimals))
        span = max(abs(v), 10 * step)
        return max(self.minimum, v - span), min(self.maximum, v + span), step

    def update(self, config, value):
        if not self.minimum <= value <= self.maximum or (self.integer and int(value) != value):
            raise ValueError(f"Недопустимое значение параметра «{self.label}».")
        if self.probability:
            value = round(value / 100, 10)
        elif self.integer:
            value = int(value)
        else:
            value = float(value)
        if "." not in self.key or self.key in config:
            return {**config, self.key: value}
        parent, child = self.key.split(".")
        return {**config, parent: {**config[parent], child: value}}


def builtin_parameters(c):
    fields = [
        Parameter("upgrade.price", "Цена улучшения", c["upgrade"]["price"], 0, 10**9),
        Parameter("item.price", "Цена предмета", c["item"]["price"], 0, 10**9),
        Parameter("action_reward", "Награда за день", c["action_reward"], 0, 10**9),
        Parameter(
            "upgrade.reward_after", "Награда после покупки", c["upgrade"]["reward_after"], 0, 10**9
        ),
        Parameter("start_gold", "Стартовое золото", c["start_gold"], 0, 10**9),
        Parameter(
            "reward_probability",
            "Шанс награды, %",
            round(c.get("reward_probability", 1) * 100, 6),
            0,
            100,
            True,
        ),
    ]
    if c["days"] > 1:
        fields.append(Parameter("goal.by_day", "Купить к дню", c["goal"]["by_day"], 1, c["days"]))
    return fields


def model_parameters(config):
    # Сначала цены, выплаты и ресурсы. Длительность и цель обычно оставляют прежними.
    for key in sorted(config, key=lambda k: k in {"steps", "deadline", "target"}):
        value = config[key]
        if not numeric(value) or key in {"seed", "players"}:
            continue
        if key in PROBABILITIES:
            yield Parameter(key, title(key), round(value * 100, 8), 0, 100, True)
            continue
        low, high = (0 if value >= 0 else -(10**15)), 10**15
        if key in {"recipe", "steps", "deadline", "capacity", "visitors"}:
            low = 1
        if key == "steps" and numeric(config.get("deadline")):
            low = max(1, config["deadline"])
        if key == "deadline" and numeric(config.get("steps")):
            high = config["steps"]
        if low < high and low <= value <= high:
            yield Parameter(key, title(key), value, low, high)


def builtin_measure(config, policy, metric, cancel):
    """Накапливаем только нужный показатель, без хранения всех историй в памяти."""
    validate(config)
    total = count = 0
    if metric == "goal_reached_percent":
        # После срока успех уже не изменится.
        config = {**config, "days": config["goal"]["by_day"]}
    for profile, size in profile_counts(config).items():
        if policy not in ("all", profile):
            continue
        for session in range(1, size + 1):
            if cancel.is_set():
                raise Cancelled()
            player = run_one(config, profile, session=session)
            if metric == "goal_reached_percent":
                value = 100 * player["goal_reached"]
            elif metric == "item_owned_percent":
                value = 100 * (player["goal_day"] is not None)
            elif metric == "upgrade_bought_percent":
                value = 100 * player["history"][-1]["upgraded"]
            elif metric == "mean_goal_day":
                value = player["goal_day"]
            elif metric == "mean_earned":
                value = player["total_earned"]
            elif metric == "mean_spent":
                value = player["total_spent"]
            elif metric == "mean_end_gold":
                value = player["end_gold"]
            else:
                raise ValueError("Неизвестный показатель встроенной экономики.")
            if value is not None:
                count += 1
                total += value
    return total / count if count else None


@dataclass
class Scenario:
    name: str
    config: dict
    parameters: list[Parameter]
    policies: dict[str, str]
    indicators: dict[str, str]
    rows: dict[str, dict]
    goals: dict
    source: Model | None = None

    @classmethod
    def builtin(cls, snapshot):
        config = snapshot.config
        return cls(
            config["name"],
            config,
            builtin_parameters(config),
            {p: NAMES.get(p, "Все игроки") for p in snapshot.rows},
            METRICS,
            snapshot.rows,
            {},
        )

    @classmethod
    def external(cls, run, variant):
        result = run.results[variant]
        config = result["config"]
        goals = result.get("goals", {})
        fields = metrics(result)
        fields.sort(
            key=lambda k: (not ({"min", "max"} & goals.get(k, {}).keys()), k != "goal_percent")
        )
        rows = {r["policy"]: r for r in result["summary"]}
        return cls(
            f"{run.source.title} · {variant}",
            config,
            list(model_parameters(config)),
            {p: title(p) for p in rows},
            {k: goals.get(k, {}).get("description") or title(k) for k in fields},
            rows,
            goals,
            run.source,
        )

    @property
    def seeded(self):
        return type(self.config.get("seed")) is int

    def percent(self, metric):
        return metric == "goal_percent" if self.source else metric.endswith("_percent")

    def measure(self, configs, policy: str, metric: str, cancel: Event):
        if cancel.is_set():
            raise Cancelled()
        if self.source is None:
            return [builtin_measure(c, policy, metric, cancel) for c in configs]
        # Используем подтверждённый при открытии снимок и тот же отдельный процесс.
        variants = {str(i): c for i, c in enumerate(configs)}
        run = run_model(self.source, cancel, variants)
        values = []
        for name in variants:
            result = run.results[name]
            row = next((row for row in result["summary"] if row["policy"] == policy), None)
            values.append(row.get(metric) if row else None)
        return values
