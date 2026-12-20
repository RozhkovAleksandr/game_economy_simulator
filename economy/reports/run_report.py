"""Собрать отчёт по готовым правилам симуляции, сравнения и диагностики."""

import argparse
import platform
import subprocess
import sys
from collections import defaultdict
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from economy.audience import NAMES
from economy.compare import compare
from economy.diagnostics import diagnose
from economy.files import OUTPUT, ROOT, SCENARIOS, read_json, save_json
from economy.metrics import distribution
from economy.reports.plot_results import plot_results
from economy.simulator import build_result

DEFAULT_CONFIGS = [SCENARIOS / f"stochastic_{tag}.json" for tag in ("A", "B")]
CONTROL_CONFIGS = (
    SCENARIOS / "control.json",
    SCENARIOS / "blocked.json",
    SCENARIOS / "scarce.json",
    SCENARIOS / "surplus.json",
    SCENARIOS / "leader.json",
    SCENARIOS / "expensive_item.json",
    SCENARIOS / "late_goal.json",
)
DECISION_LABELS = {
    "faster": "Купить улучшение, чтобы сократить число выплат",
    "no_speedup": "Копить дальше. Улучшение даёт равный или более долгий путь",
    "deadline": "Копить дальше. Выплаты с улучшением выходят за срок",
    "goal_affordable": "Купить цель сразу",
    "no_payouts": "Пропустить улучшение при нулевой вероятности выплаты",
}


def table_row(*values: object) -> str:
    cells = [str(value).replace("|", "\\|").replace("\n", " ") for value in values]
    return "| " + " | ".join(cells) + " |"


def number(value: int | float | None) -> str:
    return "—" if value is None else f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def warning_line(warning: dict) -> str:
    profile = warning["profile"]
    title = "Все игроки" if profile == "all" else NAMES[profile]
    return f"- {warning['severity']} / {warning['economy']} / {title}. {warning['message']}"


def render_report(result: dict, controls: dict, benchmark: dict | None) -> str:
    rows = {(row["economy"], row["profile"]): row for row in result["summary"]}
    report = [
        "# Отчёт о симуляции",
        "",
        "[График баланса и прогресса](progress.png) · [A/B по шести метрикам](comparison.json) · "
        "[Истории и параметры игроков](results.json)",
        "",
        "## Итоги по профилям",
        "",
        "| Экономика | Профиль | Игроков | Купили в срок, % | Купили за весь прогон, % | "
        "День покупки среди купивших | Остаток P10 | Медиана | P90 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    examples = []
    for run in result["runs"]:
        name = run["config"]["name"]
        balances = defaultdict(list)
        decisions = {}
        for player in run["players"]:
            balances[player["profile"]].append(player["end_gold"])
            for step in player["history"]:
                decision = step.get("upgrade_decision")
                if decision is not None:
                    key = (player["profile"], decision["reason"], decision["buy"])
                    decisions.setdefault(key, (player["session"], step, decision))
        for profile, amounts in balances.items():
            row = rows[name, profile]
            metrics = (
                row["goal_reached_percent"],
                row["item_owned_percent"],
                row["mean_goal_day"],
                *distribution(amounts),
            )
            report.append(
                table_row(name, NAMES[profile], len(amounts), *(number(v) for v in metrics))
            )
        for (profile, reason, buy), (session, step, decision) in decisions.items():
            outcome = "Купил" if buy else "Пропустил"
            if "buy_probability" in decision:
                outcome += f" (шанс покупки {number(100 * decision['buy_probability'])}%)"
            examples.append(
                table_row(
                    name,
                    NAMES[profile],
                    session,
                    step["day"],
                    step["balance_before"] + step["earned"],
                    decision["days_left"],
                    number(decision["payouts_without_upgrade"]),
                    number(decision["payouts_with_upgrade"]),
                    DECISION_LABELS[reason],
                    outcome,
                )
            )
    report.extend(["", "P10 и P90 показывают нижний и верхний пороги итогового золота по игрокам."])
    if examples:
        report.extend(
            [
                "",
                "## Решения о покупке улучшения",
                "",
                "По одному примеру каждой причины для экономики. Баланс указан после дневной награды.",
                "",
                "| Экономика | Профиль | Сессия | День | Золото | Дней до срока | Выплат без улучшения | "
                "Выплат с улучшением | Рекомендация | Фактическое решение |",
                "|---|---|---:|---:|---:|---:|---:|---:|---|---|",
                *examples,
            ]
        )
    report.extend(["", "## Диагностика прогона", ""])
    warnings = diagnose(result)
    if warnings:
        report.extend(warning_line(w) for w in warnings)
    else:
        report.append("Предупреждений нет.")
    report.extend(
        [
            "",
            "## Контрольные сценарии",
            "",
            "[Конфиги, истории и фактические сигналы](diagnostic-controls.json).",
            "",
            "| Экономика | Коды сработавших сигналов |",
            "|---|---|",
        ]
    )
    for run in controls["runs"]:
        name = run["config"]["name"]
        codes = sorted({w["code"] for w in controls["warnings"] if w["economy"] == name})
        report.append(table_row(name, ", ".join(codes) or "—"))
    if controls["warnings"]:
        report.append("")
        report.extend(warning_line(w) for w in controls["warnings"])
    if benchmark is not None:
        report.extend(
            [
                "",
                "## Замер производительности",
                "",
                f"{benchmark['players']} игроков × {benchmark['config']['days']} дней. "
                f"Симуляция с записью JSON заняла {number(benchmark['seconds'])} с "
                f"при лимите {benchmark['limit_seconds']} с. [Условия замера](benchmark.json).",
            ]
        )
    return "\n".join(report) + "\n"


def run_benchmark() -> dict:
    config = read_json(DEFAULT_CONFIGS[0])
    config.update(days=30, players_per_profile=ceil(10_000 / len(config["profiles"])))
    config["goal"]["by_day"] = config["days"]
    players = config["players_per_profile"] * len(config["profiles"])
    limit_seconds = 300
    with TemporaryDirectory() as directory:
        config_path = Path(directory) / "benchmark-config.json"
        result_path = Path(directory) / "benchmark-results.json"
        save_json(config_path, config)
        started = perf_counter()
        subprocess.run(
            [
                sys.executable,
                "-m",
                "economy.simulator",
                str(config_path),
                "--output",
                str(result_path),
            ],
            check=True,
            cwd=ROOT,
            capture_output=True,
            timeout=limit_seconds,
        )
        elapsed = perf_counter() - started
        result_size = result_path.stat().st_size
    return {
        "config": config,
        "players": players,
        "seconds": round(elapsed, 3),
        "limit_seconds": limit_seconds,
        "within_limit": elapsed <= limit_seconds,
        "json_size_bytes": result_size,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python": platform.python_version(),
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Отчёт по двум экономикам с графиком и проверками."
    )
    parser.add_argument("configs", nargs="*", type=Path, help="Два JSON для сравнения A/B.")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT / "acceptance")
    parser.add_argument(
        "--diagnostic-case",
        action="append",
        type=Path,
        help="Свой контрольный JSON вместо базового набора. Повторите для каждого сценария.",
    )
    parser.add_argument(
        "--benchmark", action="store_true", help="Замерить 10 002 игрока × 30 дней."
    )
    args = parser.parse_args()
    inputs = args.configs or DEFAULT_CONFIGS
    control_inputs = args.diagnostic_case or CONTROL_CONFIGS
    files = [
        "results.json",
        "comparison.json",
        "diagnostic-controls.json",
        "progress.png",
        "report.md",
    ]
    if args.benchmark:
        files.append("benchmark.json")
    outputs = {(args.output_dir / name).resolve() for name in files}
    try:
        if len(inputs) != 2:
            raise ValueError("Укажите два JSON для сравнения A/B.")
        if outputs.intersection(path.resolve() for path in (*inputs, *control_inputs)):
            raise ValueError("Папка отчёта содержит входную конфигурацию с именем файла отчёта.")

        configs = [read_json(path) for path in inputs]
        result = build_result(configs)
        comparison = compare(result, configs[0]["name"], configs[1]["name"])
        controls = build_result([read_json(path) for path in control_inputs])
        if len({run["config"]["name"] for run in controls["runs"]}) != len(controls["runs"]):
            raise ValueError("Задайте разные name для контрольных сценариев.")
        controls["warnings"] = diagnose(controls)
        benchmark = run_benchmark() if args.benchmark else None

        args.output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.output_dir) as directory:
            staging = Path(directory)
            save_json(staging / "results.json", result)
            save_json(staging / "comparison.json", comparison)
            save_json(staging / "diagnostic-controls.json", controls)
            plot_results(result, staging / "progress.png")
            (staging / "report.md").write_text(
                render_report(result, controls, benchmark), encoding="utf-8"
            )
            if benchmark is not None:
                save_json(staging / "benchmark.json", benchmark)
            for name in files:
                (staging / name).replace(args.output_dir / name)
    except ModuleNotFoundError:
        parser.error(
            "Для графика установите зависимости: python -m pip install -r requirements.txt"
        )
    except subprocess.TimeoutExpired:
        parser.error("Массовый прогон не уложился в 300 секунд.")
    except subprocess.CalledProcessError as error:
        parser.error(error.stderr.decode("utf-8", errors="replace").strip() or str(error))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"Отчёт сохранён — {(args.output_dir / 'report.md').resolve()}")


if __name__ == "__main__":
    main()
