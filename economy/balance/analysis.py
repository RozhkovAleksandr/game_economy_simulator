"""Поиск по измеренным точкам без предположения о монотонности экономики."""

from dataclasses import dataclass
from decimal import Decimal
from statistics import mean
from threading import Event

from economy.balance.scenario import Parameter, Scenario
from economy.models.results import numeric
from economy.models.runner import Cancelled


@dataclass(frozen=True)
class Target:
    low: float | None
    high: float | None

    def __post_init__(self):
        if any(x is not None and not numeric(x) for x in (self.low, self.high)):
            raise ValueError("Граница результата должна быть числом.")
        if self.low is None and self.high is None:
            raise ValueError("Задайте хотя бы одну границу желаемого результата.")
        if self.low is not None and self.high is not None and self.low > self.high:
            raise ValueError("Нижняя граница результата больше верхней.")

    def distance(self, value):
        if self.low is not None and value < self.low:
            return self.low - value
        if self.high is not None and value > self.high:
            return value - self.high
        return 0


@dataclass(frozen=True)
class Grid:
    low: float
    high: float
    step: float

    def ticks(self, parameter):
        if not all(numeric(x) for x in (self.low, self.high, self.step)):
            raise ValueError("Проверьте числа в границах поиска.")
        if not parameter.minimum <= self.low < self.high <= parameter.maximum:
            raise ValueError(
                "Проверьте границы поиска. Нужно указать допустимый минимум и больший максимум."
            )
        if parameter.integer and any(int(x) != x for x in (self.low, self.high, self.step)):
            raise ValueError("Для этого параметра границы и шаг должны быть целыми.")
        start, end, step = (Decimal(str(x)) for x in (self.low, self.high, self.step))
        if step <= 0 or step > end - start or step < Decimal("1e-8"):
            raise ValueError("Шаг должен быть положительным и не больше диапазона поиска.")
        last = int((end - start) // step)

        def value(index):
            point = start + step * index
            return int(point) if parameter.integer else float(point)

        if value(0) == value(1) or value(last) == value(last - 1):
            raise ValueError("Для таких границ нужен более крупный шаг.")
        return last, value


@dataclass
class Stability:
    values: list[float]

    @property
    def average(self):
        return mean(self.values)

    def hits(self, target):
        return sum(target.distance(v) == 0 for v in self.values)


@dataclass
class Recommendation:
    value: int | float
    score: float
    matches: bool
    points: dict
    jump: tuple | None
    stability: Stability | None


class Analysis:
    def __init__(self, scenario: Scenario, policy, metric, cancel: Event, progress=None):
        self.scenario = scenario
        self.policy = policy
        self.metric = metric
        self.cancel = cancel
        self.progress = progress
        self.count = 0

    def _measure(self, configs, phase):
        scores = []
        batch = 4 if self.scenario.source else 1
        for i in range(0, len(configs), batch):
            if self.cancel.is_set():
                raise Cancelled()
            if self.progress:
                self.progress(phase, self.count)
            group = configs[i : i + batch]
            scores.extend(self.scenario.measure(group, self.policy, self.metric, self.cancel))
            self.count += len(group)
        if self.cancel.is_set():
            raise Cancelled()
        return scores

    def stability(self, config=None, *, repeats=10, initial=None):
        if not self.scenario.seeded:
            raise ValueError("Для повторов модель должна принимать целочисленный seed.")
        if config is None:
            config = self.scenario.config
        # У ряда моделей код игрока равен seed + его номеру. Не сдвигаем
        # последовательность всего на одного игрока между повторами.
        players = config.get("players")
        stride = max(1_000_003, players) if type(players) is int else 1_000_003
        values = [] if initial is None else [initial]
        configs = [
            {**config, "seed": config["seed"] + i * stride} for i in range(len(values), repeats)
        ]
        values += self._measure(configs, "Проверяем стабильность")
        if any(v is None for v in values):
            raise ValueError("В одном из повторов модель не вернула выбранный показатель.")
        return Stability(values)

    def search(self, parameter: Parameter, grid: Grid, target: Target):
        last, value = grid.ticks(parameter)
        scores = {}

        def sample(indices):
            new = sorted(set(indices) - scores.keys())
            configs = [parameter.update(self.scenario.config, value(i)) for i in new]
            scores.update(zip(new, self._measure(configs, "Подбираем значение")))

        def rank(i):
            score = scores[i]
            # Сохраняем текущую настройку, если она подходит. Иначе стремимся
            # к середине интервала, чтобы оставить запас при случайных событиях.
            distance = target.distance(score)
            offset = abs(value(i) - parameter.value)
            middle = 0
            if target.low is not None and target.high is not None:
                middle = abs(score - (target.low + target.high) / 2)
            return distance, offset != 0, middle, offset

        def best():
            available = [i for i, v in scores.items() if v is not None]
            if not available:
                raise ValueError(
                    "Модель не вернула этот показатель ни для одного проверенного значения."
                )
            return min(available, key=rank)

        current = round((parameter.value - grid.low) / grid.step)
        if last <= 24:
            sample(range(last + 1))
        else:
            # На большой сетке сначала покрываем весь диапазон, затем уточняем
            # перспективный участок. Всегда проверяем соседей исходного значения.
            sample(
                [round(last * i / 12) for i in range(13)]
                + [i for i in range(current - 1, current + 2) if 0 <= i <= last]
            )
            radius = last // 12
            for _ in range(3):
                if radius <= 6:
                    break
                center = best()
                radius = max(1, radius // 5)
                sample(
                    i
                    for i in range(center - 5 * radius, center + 5 * radius + 1, radius)
                    if 0 <= i <= last
                )
            center = best()
            sample(range(max(0, center - 6), min(last, center + 6) + 1))

        index = best()
        points = {value(i): scores[i] for i in sorted(scores)}
        # Между редкими пробами могут быть непроверенные значения. Скачок
        # показываем только тогда, когда действительно измерены оба соседних шага.
        adjacent = [
            (value(i), value(i + 1))
            for i, score in scores.items()
            if score is not None and scores.get(i + 1) is not None
        ]
        jump = max(adjacent, key=lambda pair: abs(points[pair[1]] - points[pair[0]]), default=None)
        selected, score = value(index), scores[index]
        stability = None
        if self.scenario.seeded:
            stability = self.stability(
                parameter.update(self.scenario.config, selected), repeats=5, initial=score
            )
        return Recommendation(selected, score, target.distance(score) == 0, points, jump, stability)
