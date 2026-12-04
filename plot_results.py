"""Построить PNG по сохранённой истории JSON. Симуляция здесь не запускается."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from itertools import accumulate
from pathlib import Path
from statistics import mean


def goal_progress(players: list[dict], days: int) -> list[float]:
    purchases = Counter(player["goal_day"] for player in players)
    totals = accumulate(purchases[day] for day in range(days + 1))
    return [100 * total / len(players) for total in totals]


def plot_results(result: dict, output: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")  # Сохранение картинки без окна и графического интерфейса.
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    if (
        not isinstance(result, dict)
        or not isinstance(result.get("runs"), list)
        or not result["runs"]
    ):
        raise ValueError("В JSON нужен непустой список runs, созданный simulator.py.")
    runs = result["runs"]
    profiles = list(dict.fromkeys(p["profile"] for run in runs for p in run["players"]))
    colors = {profile: f"C{index % 10}" for index, profile in enumerate(profiles)}
    styles = dict(zip(profiles, ("-", "--", ":")))
    fig, axes = plt.subplots(
        len(runs), 2, figsize=(13, 3.5 * len(runs)), squeeze=False, layout="constrained"
    )
    try:
        fig.suptitle("Баланс и покупка цели по дням", fontsize=17, fontweight="bold")
        for (balance_ax, progress_ax), run in zip(axes, runs):
            config = run["config"]
            groups = defaultdict(list)
            for player in run["players"]:
                groups[player["profile"]].append(player)
            if not groups:
                raise ValueError("В runs нет игроков для построения графика.")
            for profile, players in groups.items():
                balances = defaultdict(list)
                balances[0] = [config["start_gold"]] * len(players)
                for player in players:
                    for day in player["history"]:
                        balances[day["day"]].append(day["balance"])
                days = sorted(balances)
                balance_ax.plot(
                    days,
                    [mean(balances[day]) for day in days],
                    marker="o",
                    markersize=4,
                    linewidth=2,
                    color=colors[profile],
                    linestyle=styles.get(profile, "-"),
                    label=f"{profile} · игроков: {len(players)}",
                )
                progress_ax.step(
                    range(config["days"] + 1),
                    goal_progress(players, config["days"]),
                    where="post",
                    color=colors[profile],
                    linestyle=styles.get(profile, "-"),
                    marker="o",
                    markersize=3,
                    linewidth=2,
                )
            balance_ax.set_title(config["name"], loc="left", fontsize=12)
            balance_ax.set_ylabel("Золото после покупок\nв среднем на игрока")
            balance_ax.legend()
            progress_ax.axvline(
                config["goal"]["by_day"], color="0.5", linestyle="--", zorder=1, label="Срок цели"
            )
            progress_ax.set_ylim(-2, 102)
            progress_ax.set_ylabel("Купили цель, % игроков")
            progress_ax.legend()
            for ax in (balance_ax, progress_ax):
                ax.set_xlabel("Игровой день (0 — старт)")
                ax.xaxis.set_major_locator(MaxNLocator(integer=True))
                ax.grid(alpha=0.25)
                ax.spines[["top", "right"]].set_visible(False)
        output.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output, dpi=160, format="png")
    finally:
        plt.close(fig)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="График баланса и прогресса из results.json в PNG."
    )
    parser.add_argument("input", nargs="?", type=Path, default=Path("results.json"))
    parser.add_argument("--output", type=Path, default=Path("results.png"))
    args = parser.parse_args()
    try:
        if args.input.resolve() == args.output.resolve():
            raise ValueError("Путь картинки должен отличаться от входного JSON.")
        if args.output.suffix.lower() != ".png":
            raise ValueError("Укажите выходной файл с расширением .png.")
        result = json.loads(args.input.read_text(encoding="utf-8-sig"))
        plot_results(result, args.output)
    except ModuleNotFoundError:
        parser.error("Для графика установите библиотеку: python -m pip install -r requirements.txt")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(f"Не удалось построить график: {error}")
    print(f"График сохранён: {args.output.resolve()}")


if __name__ == "__main__":
    main()
