"""Общие метрики прогонов и истории покупок."""

from collections import Counter
from itertools import accumulate
from math import ceil
from statistics import mean, median


def distribution(balances: list[int]) -> tuple[int, float, int]:
    """P10 и P90 по ближайшему рангу, P50 — обычная медиана."""
    ordered = sorted(balances)
    return (
        ordered[ceil(len(ordered) / 10) - 1],
        median(ordered),
        ordered[ceil(len(ordered) * 0.9) - 1],
    )


def goal_progress(players: list[dict], days: int) -> list[float]:
    purchases = Counter(player["goal_day"] for player in players)
    totals = accumulate(purchases[day] for day in range(days + 1))
    return [100 * total / len(players) for total in totals]


def summarize(players: list[dict]) -> dict:
    """День покупки усредняется только среди купивших."""
    days = [p["goal_day"] for p in players if p["goal_day"] is not None]
    return {
        "goal_reached_percent": 100 * mean(p["goal_reached"] for p in players),
        "item_owned_percent": 100 * len(days) / len(players),
        "mean_goal_day": mean(days) if days else None,
        "mean_earned": mean(p["total_earned"] for p in players),
        "mean_spent": mean(p["total_spent"] for p in players),
        "mean_end_gold": mean(p["end_gold"] for p in players),
    }
