"""MVP: настройки экономики → симуляция игроков → результат в JSON."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from random import Random

from economy.audience import (
    MISTAKE_RATES,
    PROFILES,
    apply_preferences,
    choose_upgrade,
    profile_counts,
    regular_mistakes,
    sample_traits,
)
from economy.files import OUTPUT, SCENARIOS, read_json, save_json
from economy.metrics import summarize

MAX_PLAYER_DAYS = 1_000_000


def validate(config: dict) -> None:
    """Проверить настройки до запуска игроков."""
    if not isinstance(config, dict):
        raise ValueError("Конфигурация должна быть JSON-объектом.")
    for key in (
        "name",
        "days",
        "start_gold",
        "action_reward",
        "item",
        "upgrade",
        "goal",
        "profiles",
    ):
        if key not in config:
            raise ValueError(f"В конфигурации отсутствует поле {key}.")
    if not isinstance(config["name"], str) or not config["name"].strip():
        raise ValueError("name: требуется непустое название.")
    if type(config["days"]) is not int or config["days"] <= 0:
        raise ValueError("days: требуется целое число больше нуля.")
    for key in ("item", "upgrade", "goal"):
        if not isinstance(config[key], dict):
            raise ValueError(f"{key}: требуется JSON-объект.")
    for key in ("item", "upgrade"):
        name = config[key].get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{key}.name: требуется непустое название.")
    amounts = {
        "start_gold": config["start_gold"],
        "action_reward": config["action_reward"],
        "item.price": config["item"].get("price"),
        "upgrade.price": config["upgrade"].get("price"),
        "upgrade.reward_after": config["upgrade"].get("reward_after"),
    }
    for key, value in amounts.items():
        if type(value) is not int or value < 0:
            raise ValueError(f"{key}: требуется целое число не меньше нуля.")
    reward_probability = config.get("reward_probability", 1)
    if type(reward_probability) not in (int, float) or not 0 <= reward_probability <= 1:
        raise ValueError("reward_probability: требуется число от 0 до 1.")
    if "seed" in config and type(config["seed"]) is not int:
        raise ValueError("seed: требуется целое число.")
    if 0 < reward_probability < 1 and "seed" not in config:
        raise ValueError("seed: укажите начальное значение для случайных наград.")
    profiles = config["profiles"]
    if not isinstance(profiles, list) or not profiles or any(p not in PROFILES for p in profiles):
        raise ValueError(f"profiles: выберите профили из {', '.join(PROFILES)}.")
    if len(set(profiles)) != len(profiles):
        raise ValueError("profiles: профили не должны повторяться.")
    goal = config["goal"]
    if goal.get("type") != "own_item" or goal.get("item") != config["item"]["name"]:
        raise ValueError("goal: поддерживается own_item для предмета из item.name.")
    if type(goal.get("by_day")) is not int or not 1 <= goal["by_day"] <= config["days"]:
        raise ValueError("goal.by_day: срок должен быть от 1 до days включительно.")
    if config["days"] * sum(profile_counts(config).values()) > MAX_PLAYER_DAYS:
        if config["days"] > MAX_PLAYER_DAYS:
            raise ValueError(
                f"Лимит для одного игрока — {MAX_PLAYER_DAYS} дней. Сократите число дней."
            )
        raise ValueError(
            f"Лимит для такой длительности — {MAX_PLAYER_DAYS // config['days']} чел. "
            "Уменьшите аудиторию или число дней."
        )


def payouts_needed(missing_gold: int, reward: int) -> int | None:
    if missing_gold <= 0:
        return 0
    return (missing_gold + reward - 1) // reward if reward else None


def adaptive_upgrade_decision(config: dict, balance: int, day: int) -> dict:
    """Сравнить покупку доступного улучшения и прямое накопление."""
    missing_gold = config["item"]["price"] - balance
    without_upgrade = payouts_needed(missing_gold, config["action_reward"])
    with_upgrade = payouts_needed(
        missing_gold + config["upgrade"]["price"], config["upgrade"]["reward_after"]
    )
    days_left = max(0, config["goal"]["by_day"] - day)

    if without_upgrade == 0:
        reason = "goal_affordable"
    elif config.get("reward_probability", 1) == 0:
        reason = "no_payouts"
    elif with_upgrade is None or (without_upgrade is not None and with_upgrade >= without_upgrade):
        reason = "no_speedup"
    elif with_upgrade > days_left:
        reason = "deadline"
    else:
        reason = "faster"

    return {
        "buy": reason == "faster",
        "reason": reason,
        "days_left": days_left,
        "payouts_without_upgrade": without_upgrade,
        "payouts_with_upgrade": with_upgrade,
    }


def run_one(config: dict, profile: str, *, session: int = 1) -> dict:
    """Дни одного игрока. config уже проверен в run_batch."""
    if profile not in PROFILES:
        raise ValueError(f"Неизвестный профиль: {profile}.")
    reward_probability = config.get("reward_probability", 1)
    # Одинаковый seed и номер сессии дают одни и те же броски в A и B.
    rng = Random(f"{config['seed']}:{session}") if 0 < reward_probability < 1 else None
    ranges = config.get("audience", {}).get("traits", {}).get(profile)
    traits = None
    if ranges is not None:
        traits = sample_traits(ranges, config["seed"], profile, session)
    mistake_rate = MISTAKE_RATES[regular_mistakes(config)] if profile == "regular" else 0
    choices = None
    if traits is not None or mistake_rate:
        choices = Random(f"choices:{config['seed']}:{profile}:{session}")
    strict_investor = profile == "investor" and traits is None
    balance = config["start_gold"]
    upgraded = False
    item_owned = False
    goal_day = None
    history = []
    for day in range(1, config["days"] + 1):
        # Сохраняем один и тот же бросок для дня в A/B, даже если покупка ещё недоступна.
        if choices is not None:
            draw = choices.random()
        balance_before = balance
        earned = 0
        if reward_probability == 1 or (rng is not None and rng.random() < reward_probability):
            earned = config["upgrade"]["reward_after"] if upgraded else config["action_reward"]
        balance += earned
        spent = 0
        bought_upgrade = False
        bought_item = False
        actions = []

        can_upgrade = not upgraded and balance >= config["upgrade"]["price"]
        decision = None
        if can_upgrade and not item_owned:
            if choices is not None and balance < config["item"]["price"]:
                advice = adaptive_upgrade_decision(config, balance, day)
                if traits is not None:
                    decision = apply_preferences(advice, traits, draw)
                else:
                    chance = 1 - mistake_rate if advice["buy"] else mistake_rate
                    decision = choose_upgrade(advice, chance, draw)
            elif choices is None and profile in ("adaptive_investor", "regular"):
                decision = adaptive_upgrade_decision(config, balance, day)
        if can_upgrade and (strict_investor or (decision is not None and decision["buy"])):
            balance -= config["upgrade"]["price"]
            spent += config["upgrade"]["price"]
            upgraded = bought_upgrade = True
            actions.append(
                {
                    "type": "purchase",
                    "target": "upgrade",
                    "name": config["upgrade"]["name"],
                    "price": config["upgrade"]["price"],
                }
            )

        # Только обычный инвестор ждёт улучшения перед покупкой цели.
        if (
            not item_owned
            and balance >= config["item"]["price"]
            and (not strict_investor or upgraded)
        ):
            balance -= config["item"]["price"]
            spent += config["item"]["price"]
            item_owned = bought_item = True
            goal_day = day
            actions.append(
                {
                    "type": "purchase",
                    "target": "item",
                    "name": config["item"]["name"],
                    "price": config["item"]["price"],
                }
            )

        if not item_owned:
            target = "upgrade" if strict_investor and not upgraded else "item"
            actions.append(
                {
                    "type": "wait",
                    "target": target,
                    "name": config[target]["name"],
                    "missing_gold": config[target]["price"] - balance,
                }
            )
        step = {
            "day": day,
            "balance_before": balance_before,
            "earned": earned,
            "spent": spent,
            "balance": balance,
            "upgraded": upgraded,
            "item_owned": item_owned,
            "bought_upgrade": bought_upgrade,
            "bought_item": bought_item,
            "actions": actions,
        }
        if decision is not None:
            step["upgrade_decision"] = decision
        history.append(step)
    return {
        "profile": profile,
        **({"traits": traits} if traits is not None else {}),
        "goal_reached": goal_day is not None and goal_day <= config["goal"]["by_day"],
        "goal_day": goal_day,
        "end_gold": balance,
        "history": history,
        "total_earned": sum(day["earned"] for day in history),
        "total_spent": sum(day["spent"] for day in history),
    }


def run_batch(config: dict) -> list[dict]:
    """Запустить группы игроков в порядке профилей из конфигурации."""
    validate(config)
    players = []
    for profile, count in profile_counts(config).items():
        for number in range(1, count + 1):
            player = run_one(config, profile, session=number)
            player["session"] = number
            players.append(player)
    return players


def build_result(configs: list[dict]) -> dict:
    result = {"summary": [], "runs": []}
    for config in configs:
        batch = run_batch(config)
        result["runs"].append({"config": config, "players": batch})
        for profile in profile_counts(config):
            players = [p for p in batch if p["profile"] == profile]
            result["summary"].append(
                {
                    "economy": config["name"],
                    "profile": profile,
                    "players": len(players),
                    **summarize(players),
                }
            )
    return result


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Симулятор игровой экономики с результатами в JSON."
    )
    defaults = [SCENARIOS / f"config_{letter}.json" for letter in ("A", "B")]
    parser.add_argument("configs", nargs="*", type=Path, default=defaults)
    parser.add_argument("--output", type=Path, default=OUTPUT / "results.json")
    args = parser.parse_args()
    try:
        if any(path.resolve() == args.output.resolve() for path in args.configs):
            raise ValueError("Путь результата должен отличаться от входных конфигураций.")
        configs = [read_json(path) for path in args.configs]
        result = build_result(configs)
        save_json(args.output, result)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Сохранено: {args.output.resolve()}")
    print("summary — итоги; runs — настройки и история игроков по дням.")


if __name__ == "__main__":
    main()
