import argparse
import json
from pathlib import Path

METRICS = (
    "goal_reached_percent",
    "item_owned_percent",
    "mean_goal_day",
    "mean_earned",
    "mean_spent",
    "mean_end_gold",
)


def compare(result, a, b):
    if a == b:
        raise ValueError("Выберите две разные экономики.")
    first = {}
    second = {}
    for row in result["summary"]:
        if row["economy"] == a:
            first[row["profile"]] = row
        if row["economy"] == b:
            second[row["profile"]] = row
    if not first or not second or first.keys() != second.keys():
        raise ValueError("Нужны две экономики с одинаковыми профилями.")

    rows = []
    for profile in first:
        for metric in METRICS:
            x = first[profile][metric]
            y = second[profile][metric]
            delta = None if x is None or y is None else y - x
            rows.append({"profile": profile, "metric": metric, "a": x, "b": y, "delta": delta})
    return {"economy_a": a, "economy_b": b, "rows": rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("result", type=Path)
    parser.add_argument("--output", type=Path, default=Path("comparison.json"))
    args = parser.parse_args()
    try:
        result = json.loads(args.result.read_text(encoding="utf-8"))
        names = list(dict.fromkeys(row["economy"] for row in result["summary"]))
        if len(names) != 2:
            raise ValueError("В файле должны быть ровно две экономики с разными именами.")
        if args.result.resolve() == args.output.resolve():
            raise ValueError("Нельзя перезаписывать входной файл.")
        report = compare(result, names[0], names[1])
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    for row in report["rows"]:
        print(f"{row['profile']} | {row['metric']} | {row['a']} -> {row['b']} | {row['delta']}")
    print(f"Сохранено: {args.output}")


if __name__ == "__main__":
    main()
