import argparse
import json
from pathlib import Path


def diagnose(result: dict, min_success_percent: float = 50) -> list[dict]:
    warnings = []
    for row in result["summary"]:
        economy = row["economy"]
        profile = row["profile"]
        success = row["goal_reached_percent"]
        owned = row["item_owned_percent"]

        if owned == 0:
            warnings.append(
                {
                    "economy": economy,
                    "profile": profile,
                    "code": "no_purchases",
                    "message": "Никто не купил целевой предмет за период симуляции.",
                }
            )
        elif success < min_success_percent:
            warnings.append(
                {
                    "economy": economy,
                    "profile": profile,
                    "code": "low_success",
                    "message": f"Цель в срок достигли только {success:g}% игроков.",
                }
            )

        if owned > success:
            warnings.append(
                {
                    "economy": economy,
                    "profile": profile,
                    "code": "late_purchases",
                    "message": "Некоторые игроки купили предмет позже установленного срока.",
                }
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
        print(f"[{warning['economy']} / {warning['profile']}] {warning['message']}")


if __name__ == "__main__":
    main()
