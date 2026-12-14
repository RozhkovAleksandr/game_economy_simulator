"""Проверить, как цена улучшения влияет на решения игроков и успех к сроку."""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from simulator import run_batch

DEFAULT_CONFIG = Path(__file__).with_name("scenarios") / "stochastic_A.json"


def run_sweep(base: dict, prices: list[int]) -> dict:
    if not prices or any(type(price) is not int or price < 0 for price in prices):
        raise ValueError("Цены должны быть целыми числами не меньше нуля.")
    prices = sorted(set(prices))
    rows = []
    for price in prices:
        config = {**base, "upgrade": {**base["upgrade"], "price": price}}
        groups = defaultdict(list)
        for player in run_batch(config):
            groups[player["profile"]].append(player)
        for profile, players in groups.items():
            bought_upgrade = sum(
                any(day["bought_upgrade"] for day in player["history"]) for player in players
            )
            reached_goal = sum(player["goal_reached"] for player in players)
            rows.append(
                {
                    "price": price,
                    "profile": profile,
                    "players": len(players),
                    "upgrade_bought_percent": 100 * bought_upgrade / len(players),
                    "goal_reached_percent": 100 * reached_goal / len(players),
                }
            )
    return {"base_config": base, "prices": prices, "rows": rows}


def plot_sweep(result: dict, output: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    groups = defaultdict(list)
    for row in result["rows"]:
        groups[row["profile"]].append(row)
    adaptive = groups.get("adaptive_investor", [])
    first_zero = next(
        (
            right["price"]
            for left, right in zip(adaptive, adaptive[1:])
            if right["price"] == left["price"] + 1
            and left["upgrade_bought_percent"] > 0
            and right["upgrade_bought_percent"] == 0
        ),
        None,
    )

    figure, axes = plt.subplots(1, 2, figsize=(12, 4.5), sharey=True, layout="constrained")
    try:
        figure.suptitle("Как цена улучшения меняет поведение игроков")
        for ax, metric, title in zip(
            axes,
            ("upgrade_bought_percent", "goal_reached_percent"),
            ("Купили улучшение", "Купили цель в срок"),
        ):
            for index, (profile, rows) in enumerate(groups.items()):
                ax.plot(
                    [row["price"] for row in rows],
                    [row[metric] for row in rows],
                    label=profile,
                    linestyle=("-", "--", ":")[index],
                    marker=("o", "s", "^")[index],
                    markersize=3,
                )
            ax.set_title(title)
            ax.set_xlabel("Цена улучшения, золото")
            ax.set_ylim(-3, 103)
            ax.xaxis.set_major_locator(MaxNLocator(integer=True))
            ax.grid(alpha=0.25)
            ax.spines[["top", "right"]].set_visible(False)
            if first_zero is not None:
                ax.axvline(first_zero, color="0.5", linestyle="--", linewidth=1, zorder=1)
        if first_zero is not None:
            axes[0].annotate(
                f"При цене {first_zero} — 0%",
                xy=(first_zero, 0),
                xytext=(10, 23),
                textcoords="offset points",
                arrowprops={"arrowstyle": "->", "color": "0.4"},
            )
        axes[0].set_ylabel("Доля игроков, %")
        handles, labels = axes[0].get_legend_handles_labels()
        figure.legend(handles, labels, loc="outside lower center", ncol=len(labels))
        figure.savefig(output, dpi=160)
    finally:
        plt.close(figure)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Эксперимент по цене улучшения.")
    parser.add_argument("config", nargs="?", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--prices", nargs="+", type=int, default=list(range(10, 41)))
    parser.add_argument("--output-dir", type=Path, default=Path("output/price-sweep"))
    args = parser.parse_args()
    table_path = args.output_dir / "results.json"
    plot_path = args.output_dir / "prices.png"

    try:
        if args.config.resolve() in (table_path.resolve(), plot_path.resolve()):
            raise ValueError("Входной конфиг и файлы эксперимента должны иметь разные пути.")
        base = json.loads(args.config.read_text(encoding="utf-8-sig"))
        result = run_sweep(base, args.prices)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.output_dir) as directory:
            staging = Path(directory)
            (staging / table_path.name).write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            plot_sweep(result, staging / plot_path.name)
            (staging / table_path.name).replace(table_path)
            (staging / plot_path.name).replace(plot_path)
    except ModuleNotFoundError:
        parser.error(
            "Для графика установите зависимости: python -m pip install -r requirements.txt"
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"Результаты — {table_path.resolve()}")
    print(f"График — {plot_path.resolve()}")


if __name__ == "__main__":
    main()
