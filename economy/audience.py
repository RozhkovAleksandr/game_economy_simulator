"""Состав аудитории и выбор улучшения с учётом предпочтений игрока."""

from random import Random

PROFILES = ("saver", "investor", "adaptive_investor")
TRAITS = ("rationality", "investment")


def profile_counts(config: dict) -> dict[str, int]:
    """Распределить целых игроков по наибольшим остаткам, сохраняя размер выборки."""
    profiles = config["profiles"]
    if "audience" not in config:
        count = config.get("players_per_profile")
        if type(count) is not int or count <= 0:
            raise ValueError("players_per_profile: требуется целое число больше нуля.")
        return dict.fromkeys(profiles, count)

    if "players_per_profile" in config:
        raise ValueError("Укажите либо audience, либо players_per_profile.")
    audience = config["audience"]
    if not isinstance(audience, dict):
        raise ValueError("audience: требуется объект.")
    total = audience.get("players")
    if type(total) is not int or total <= 0:
        raise ValueError("audience.players: требуется целое число больше нуля.")
    shares = audience.get("shares")
    if (
        not isinstance(shares, dict)
        or shares.keys() != set(profiles)
        or any(type(s) is not int or s < 0 for s in shares.values())
        or sum(shares.values()) != 100
    ):
        raise ValueError("audience.shares: укажите целые доли профилей в сумме 100%.")

    # Отсутствие traits оставляет эталонные стратегии даже при разных размерах групп.
    if "traits" in audience:
        if "seed" not in config:
            raise ValueError("seed: укажите начальное значение для решений игроков.")
        traits = audience["traits"]
        if not isinstance(traits, dict) or traits.keys() != set(profiles):
            raise ValueError("audience.traits: укажите характеристики всех профилей.")
        for profile, ranges in traits.items():
            if not isinstance(ranges, dict) or ranges.keys() != set(TRAITS):
                raise ValueError(f"audience.traits.{profile}: нужны rationality и investment.")
            for key, bounds in ranges.items():
                if (
                    not isinstance(bounds, list)
                    or len(bounds) != 2
                    or any(type(n) not in (int, float) for n in bounds)
                    or not 0 <= bounds[0] <= bounds[1] <= 1
                ):
                    raise ValueError(f"{profile}.{key}: нужен диапазон 0 ≤ минимум ≤ максимум ≤ 1.")

    counts = {p: total * shares[p] // 100 for p in profiles}
    order = sorted(profiles, key=lambda p: total * shares[p] % 100, reverse=True)
    for profile in order[: total - sum(counts.values())]:
        counts[profile] += 1
    return {p: n for p, n in counts.items() if n}


def sample_traits(ranges: dict, seed: int, profile: str, session: int) -> dict:
    rng = Random(f"traits:{seed}:{profile}:{session}")
    return {key: rng.uniform(*ranges[key]) for key in TRAITS}


def apply_preferences(decision: dict, traits: dict, draw: float) -> dict:
    """С вероятностью r следовать расчёту, иначе выбирать по склонности к инвестициям."""
    recommended = decision["buy"]
    r = traits["rationality"]
    probability = r * recommended + (1 - r) * traits["investment"]
    return {
        **decision,
        "recommended_buy": recommended,
        "buy_probability": probability,
        "draw": draw,
        "buy": draw < probability,
    }
