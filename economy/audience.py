"""Состав аудитории и выбор улучшения с учётом предпочтений игрока."""

from random import Random

NAMES = {
    "saver": "Накопитель",
    "investor": "Инвестор",
    "adaptive_investor": "Умный игрок",
    "regular": "Обычный игрок",
}
PROFILES = tuple(NAMES)
TRAITS = ("rationality", "investment")
MISTAKE_RATES = {"never": 0, "rarely": 0.1, "sometimes": 0.25, "often": 1 / 3, "random": 0.5}
DEFAULT_MISTAKES = "sometimes"


def regular_mistakes(config: dict) -> str:
    return config.get("audience", {}).get("regular_mistakes", DEFAULT_MISTAKES)


def profile_counts(config: dict) -> dict[str, int]:
    """Прочитать количество игроков, в том числе из старых сценариев с процентами."""
    profiles = config["profiles"]
    audience = config.get("audience", {})
    if not isinstance(audience, dict):
        raise ValueError("audience: требуется объект.")
    if "audience" not in config:
        count = config.get("players_per_profile")
        if type(count) is not int or count <= 0:
            raise ValueError("players_per_profile: требуется целое число больше нуля.")
        counts = dict.fromkeys(profiles, count)
    elif "players_per_profile" in config:
        raise ValueError("Укажите либо audience, либо players_per_profile.")
    elif "counts" in audience:
        if "players" in audience or "shares" in audience:
            raise ValueError("audience.counts нельзя совмещать с players и shares.")
        counts = audience["counts"]
        if (
            not isinstance(counts, dict)
            or counts.keys() != set(profiles)
            or any(type(n) is not int or n < 0 for n in counts.values())
            or not any(counts.values())
        ):
            raise ValueError(
                "audience.counts: укажите число игроков каждой группы и хотя бы одного игрока."
            )
    else:
        counts = counts_from_shares(profiles, audience)

    if "traits" in audience:
        validate_traits(audience["traits"], profiles, config.get("seed"))
    if "regular_mistakes" in audience or counts.get("regular"):
        level = regular_mistakes(config)
        if "regular" not in profiles:
            raise ValueError("Для regular_mistakes добавьте профиль «Обычный игрок».")
        if not isinstance(level, str) or level not in MISTAKE_RATES:
            raise ValueError(
                f"regular_mistakes: выберите один из вариантов {', '.join(MISTAKE_RATES)}."
            )
        if counts["regular"] and MISTAKE_RATES[level] and "seed" not in config:
            raise ValueError("seed: укажите начальное значение для решений обычного игрока.")
    return {p: counts[p] for p in profiles if counts[p]}


def counts_from_shares(profiles, audience):
    """Распределить остатки после округления, сохраняя общий размер выборки."""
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

    counts = {p: total * shares[p] // 100 for p in profiles}
    order = sorted(profiles, key=lambda p: total * shares[p] % 100, reverse=True)
    for profile in order[: total - sum(counts.values())]:
        counts[profile] += 1
    return counts


def validate_traits(traits, profiles, seed):
    """Группы без индивидуальных настроек сохраняют собственные строгие правила."""
    if seed is None:
        raise ValueError("seed: укажите начальное значение для решений игроков.")
    if not isinstance(traits, dict) or not traits or not traits.keys() <= set(profiles):
        raise ValueError("audience.traits: укажите характеристики выбранных профилей.")
    if "regular" in traits:
        raise ValueError("Для обычного игрока задайте regular_mistakes вместо traits.")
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


def sample_traits(ranges: dict, seed: int, profile: str, session: int) -> dict:
    rng = Random(f"traits:{seed}:{profile}:{session}")
    return {key: rng.uniform(*ranges[key]) for key in TRAITS}


def apply_preferences(decision: dict, traits: dict, draw: float) -> dict:
    """С вероятностью r выбрать по расчёту, иначе купить улучшение с шансом investment."""
    recommended = decision["buy"]
    r = traits["rationality"]
    probability = r * recommended + (1 - r) * traits["investment"]
    return choose_upgrade(decision, probability, draw)


def choose_upgrade(decision: dict, probability: float, draw: float) -> dict:
    """Сохранить рекомендацию отдельно от фактического решения игрока."""
    return {
        **decision,
        "recommended_buy": decision["buy"],
        "buy_probability": probability,
        "draw": draw,
        "buy": draw < probability,
    }
