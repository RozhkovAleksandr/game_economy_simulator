"""Подготовка данных для экрана, сравнения и экспорта без зависимости от Qt."""

import json
from collections import defaultdict
from dataclasses import dataclass
from html import escape

from economy.audience import NAMES
from economy.compare import compare
from economy.diagnostics import diagnose
from economy.metrics import distribution, goal_progress, summarize
from economy.simulator import build_result

METRICS = {
    "goal_reached_percent": "В срок, %",
    "item_owned_percent": "За весь период, %",
    "upgrade_bought_percent": "Улучшение, %",
    "mean_goal_day": "День покупки",
    "mean_earned": "Доход",
    "mean_spent": "Расходы",
    "mean_end_gold": "Остаток",
}
CHARTS = {
    "goal": "Купили предмет, %",
    "balance": "Средний остаток золота",
    "upgrade": "Купили улучшение, %",
}


def number(value, digits=1):
    if value is None:
        return "—"
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",").removesuffix(",0")


def metrics(players):
    return {
        **summarize(players),
        "players": len(players),
        "upgrade_bought_percent": 100
        * sum(p["history"][-1]["upgraded"] for p in players)
        / len(players),
    }


@dataclass
class Snapshot:
    config: dict
    rows: dict
    issues: list[str]


@dataclass
class Simulation:
    result: dict
    snapshot: Snapshot
    groups: dict
    charts: dict


def inspect_result(result, rows, config):
    issues = []
    late = rows["all"]["item_owned_percent"] - rows["all"]["goal_reached_percent"]
    if late > 1e-9:
        issues.append(
            f"Ещё {number(late)}% игроков купили предмет после срока. Попробуйте дать им больше времени."
        )
    for warning in diagnose(result):
        key = warning["profile"]
        if key == "all":
            issues.insert(0, warning["message"])
            continue
        row = rows[key]
        title = NAMES[key]
        if warning["code"] == "no_purchases":
            issues.append(f"{title} · Никто не купил предмет. Проверьте цену и дневную награду.")
        elif warning["code"] == "low_success":
            reached = number(row["goal_reached_percent"])
            issues.append(
                f"{title} · Только {reached}% успели в срок. Попробуйте снизить цену предмета."
            )
    for key, row in rows.items():
        if (
            key in ("investor", "adaptive_investor", "regular")
            and row["upgrade_bought_percent"] == 0
        ):
            issues.append(f"{NAMES[key]} · Никто не купил улучшение. Попробуйте снизить его цену.")
    rates = [r["goal_reached_percent"] for p, r in rows.items() if p != "all"]
    gap = max(rates) - min(rates)
    if gap >= 20:
        issues.append(
            f"Разница между профилями — {number(gap)} п. п. Проверьте зависимость успеха от стратегии."
        )
    if config["item"]["price"] and rows["all"]["p50"] >= 2 * config["item"]["price"]:
        issues.append(
            "Как минимум у половины игроков осталось золота ещё на две покупки. Проверьте, на что его можно потратить."
        )
    return issues


def simulate(config):
    result = build_result([config])
    players = result["runs"][0]["players"]
    groups = defaultdict(list)
    for player in players:
        groups[player["profile"]].append(player)
    charts = {key: {} for key in CHARTS}
    rows = {}
    for key, group in {"all": players, **groups}.items():
        row = metrics(group)
        row["p10"], row["p50"], row["p90"] = distribution([p["end_gold"] for p in group])
        rows[key] = row
        if key == "all":
            continue
        charts["goal"][key] = goal_progress(group, config["days"])
        balances = [config["start_gold"] * len(group)] + [0] * config["days"]
        upgrades = [0] * (config["days"] + 1)
        for player in group:
            for step in player["history"]:
                balances[step["day"]] += step["balance"]
                upgrades[step["day"]] += step["upgraded"]
        charts["balance"][key] = [v / len(group) for v in balances]
        charts["upgrade"][key] = [100 * v / len(group) for v in upgrades]
    issues = inspect_result(result, rows, config)
    return Simulation(result, Snapshot(config, rows, issues), dict(groups), charts)


def comparison(a, b, profile):
    # Имена сценариев могут совпадать, поэтому используем отдельные метки вариантов.
    summary = [
        {**snapshot.rows[profile], "profile": profile, "economy": label}
        for label, snapshot in (("A", a), ("B", b))
    ]
    data = compare({"summary": summary}, "A", "B")["rows"]
    key = "upgrade_bought_percent"
    x, y = (s.rows[profile][key] for s in (a, b))
    data.insert(2, {"metric": key, "a": x, "b": y, "delta": y - x})
    return data


def html_report(current, baseline=None):
    """Автономный отчёт с параметрами, сводкой и сравнением всей аудитории."""

    def table(headers, rows):
        cells = "".join(f"<th>{escape(h)}</th>" for h in headers)
        body = "".join(
            "<tr>" + "".join(f"<td>{escape(v)}</td>" for v in row) + "</tr>" for row in rows
        )
        return f"<table><tr>{cells}</tr>{body}</table>"

    parts = [
        '<!doctype html><html lang="ru"><meta charset="utf-8"><title>Отчёт о симуляции</title>',
        "<style>body{max-width:1100px;margin:4em auto;font:16px Segoe UI,sans-serif;color:#152438}"
        "table{border-collapse:collapse}th,td{padding:10px;border-bottom:1px solid #d4dae4;text-align:right}"
        "th{background:#e3f6f0}pre{white-space:pre-wrap}h2{margin-top:2em}</style><body>",
        f"<h1>{escape(current.config['name'])}</h1>",
        "<p>День покупки усреднён среди купивших. Все показатели получены в модели.</p>",
    ]
    if baseline:
        parts += [
            "<h2>Сравнение всей аудитории</h2>",
            table(
                ["Показатель", "A", "B", "B − A"],
                [
                    [METRICS[r["metric"]], *(number(r[k]) for k in ("a", "b", "delta"))]
                    for r in comparison(baseline, current, "all")
                ],
            ),
        ]
    for label, snapshot in [("A", baseline), ("B", current)] if baseline else [("Итоги", current)]:
        parts.append(f"<h2>{label} · {escape(snapshot.config['name'])}</h2>")
        parts.append(
            table(
                ["Профиль", "Игроков", *METRICS.values()],
                [
                    [NAMES.get(p, "Все"), number(r["players"]), *(number(r[m]) for m in METRICS)]
                    for p, r in snapshot.rows.items()
                ],
            )
        )
        parts.append("<h3>Итоговое золото</h3>")
        parts.append(
            table(
                ["Профиль", "P10", "Медиана", "P90"],
                [
                    [NAMES.get(p, "Все"), *(number(r[m]) for m in ("p10", "p50", "p90"))]
                    for p, r in snapshot.rows.items()
                ],
            )
        )
        parts.append("<h3>Диагностика</h3>")
        parts.extend(
            f"<p>{escape(issue)}</p>" for issue in snapshot.issues or ["Предупреждений нет."]
        )
        config = escape(json.dumps(snapshot.config, ensure_ascii=False, indent=2))
        parts.append(f"<details><summary>Параметры запуска</summary><pre>{config}</pre></details>")
    return "\n".join([*parts, "</body></html>"])
