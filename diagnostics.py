import argparse
import json
from pathlib import Path


def best_balance(config, days):
    start = config["start_gold"]
    if config.get("reward_probability", 1) == 0:
        return start
    reward = config["action_reward"]
    cost = config["upgrade"]["price"]
    after = config["upgrade"]["reward_after"]
    direct = start + days * reward
    if after <= reward or direct < cost:
        return direct
    day = 1
    if start < cost:
        day = (cost - start + reward - 1) // reward
    return max(direct, start + day * reward - cost + (days - day) * after)


def diagnose(result: dict, min_success_percent: float = 50) -> list[dict]:
    if not 0 <= min_success_percent <= 100:
        raise ValueError("Порог должен быть от 0 до 100.")
    warnings = []

    def add(name, profile, code, message, severity="warning"):
        warnings.append(
            dict(economy=name, profile=profile, code=code, message=message, severity=severity)
        )

    groups = {}
    for row in result["summary"]:
        name = row["economy"]
        groups.setdefault(name, []).append(row)
        profile = row["profile"]
        success = row["goal_reached_percent"]
        owned = row["item_owned_percent"]
        if owned == 0:
            add(name, profile, "no_purchases", "За весь период цель купили 0% игроков.")
        elif success < min_success_percent:
            add(
                name,
                profile,
                "low_success",
                f"Успели {success:g}% при пороге {min_success_percent:g}%.",
            )
        if owned > success:
            add(
                name,
                profile,
                "late_purchases",
                f"После срока купили {owned - success:g}% всех игроков.",
            )

    for run in result.get("runs", []):
        config = run["config"]
        name = config["name"]
        price = config["item"]["price"]
        start = config["start_gold"]
        upgrade = config["upgrade"]
        income = config["action_reward"] > 0 or (
            start >= upgrade["price"] and upgrade["reward_after"] > 0
        )
        if start < price and (not income or config.get("reward_probability", 1) == 0):
            add(
                name,
                "all",
                "unreachable_goal",
                f"Максимум {start} золота при цене {price}. Рост баланса невозможен.",
                "critical",
            )
        else:
            for days, code in [
                (config["days"], "too_expensive"),
                (config["goal"]["by_day"], "deadline"),
            ]:
                limit = best_balance(config, days)
                if limit < price:
                    add(name, "all", code, f"К шагу {days} максимум {limit} при цене {price}.")
                    break

        for profile in config["profiles"]:
            players = [p for p in run["players"] if p["profile"] == profile]
            if not players or not price:
                continue
            buyers = [p for p in players if p["goal_day"] is not None]
            missing = sum(p["goal_day"] is None and p["end_gold"] < price for p in players)
            if 2 * missing >= len(players):
                add(
                    name,
                    profile,
                    "resource_deficit",
                    f"Не купили и накопили меньше {price} золота к концу прогона: {missing}/{len(players)}.",
                )
            rich = sum(p["end_gold"] >= price for p in buyers)
            if buyers and 2 * rich >= len(buyers):
                add(
                    name,
                    profile,
                    "resource_surplus",
                    f"Остаток не меньше цены {price} у {rich}/{len(buyers)} покупателей.",
                )

    for name, rows in groups.items():
        if len(rows) < 2:
            continue
        ranked = sorted(rows, key=lambda row: row["goal_reached_percent"], reverse=True)
        leader = ranked[0]
        best = leader["goal_reached_percent"]
        second = ranked[1]["goal_reached_percent"]
        if best - second >= 20:
            add(
                name,
                leader["profile"],
                "dominant_strategy",
                f"Успели {best:g}% против {second:g}% у второго профиля. Разрыв {best - second:g} п.п.",
            )
    return warnings


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверка результатов игровой экономики.")
    parser.add_argument("result", type=Path, help="JSON с результатами симуляции")
    parser.add_argument("--min-success", type=float, default=50)
    args = parser.parse_args()
    if not 0 <= args.min_success <= 100:
        parser.error("--min-success должен быть от 0 до 100")
    try:
        result = json.loads(args.result.read_text(encoding="utf-8"))
        warnings = diagnose(result, args.min_success)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(f"Не удалось прочитать результаты: {error}")
    if not warnings:
        print("Предупреждений нет.")
    for warning in warnings:
        print(
            f"{warning['severity']} [{warning['economy']} / {warning['profile']}] {warning['message']}"
        )


if __name__ == "__main__":
    main()
