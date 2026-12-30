"""Проверка, сравнение и экспорт сводок из simulate(config)."""

import json
from html import escape

LABELS = {
    "raw": "Продажа зерна",
    "bake": "Одна печь",
    "expand": "Две печи",
    "low": "Низкая цена",
    "high": "Высокая цена",
    "clearance": "Распродажа",
    "goal_percent": "Успели в срок, %",
    "mean_goal_step": "Средний ход достижения цели",
    "mean_gold": "Средний баланс",
    "mean_bread": "Продано буханок",
    "mean_raw_sold": "Продано зерна",
    "mean_spent": "Потрачено монет",
    "mean_lost": "Потеряно предметов",
    "mean_stock": "Остаток на складе",
    "mean_low_sales": "Продано по низкой цене",
    "mean_high_sales": "Продано по высокой цене",
    "gold": "Баланс",
    "stock": "Запас",
    "pending": "В печи",
    "ovens_next": "Печей к след. ходу",
    "step": "Ход",
    "harvest": "Урожай",
    "loot": "Добыча",
    "lost_total": "Потери за всё время",
    "price": "Цена",
    "target": "Цель, монет",
    "steps": "Ходов",
    "players": "Игроков на стратегию",
    "seed": "Код повтора",
    "deadline": "Успеть к ходу",
    "grain_price": "Цена зерна",
    "bread_price": "Цена хлеба",
    "oven_cost": "Цена второй печи",
    "recipe": "Зерна на буханку",
    "capacity": "Вместимость склада",
    "visitors": "Покупателей за ход",
    "accept_high": "Шанс покупки по высокой цене, %",
    "accept_low": "Шанс покупки по низкой цене, %",
}

PROBABILITIES = {"accept_high", "accept_low"}


def title(key):
    return LABELS.get(key, key.replace("_", " "))


def numeric(value):
    return type(value) in (int, float) and -1e15 <= value <= 1e15


def display(value):
    if value is None:
        return "—"
    if numeric(value):
        return f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")
    if isinstance(value, str):
        return title(value)
    return json.dumps(value, ensure_ascii=False)


def parameter_value(key, value):
    if key in PROBABILITIES and numeric(value):
        return float(f"{value * 100:.14g}")
    return value


def metrics(result):
    return list(dict.fromkeys(k for row in result["summary"] for k in row if k != "policy"))


def validate_goals(goals, fields):
    if not isinstance(goals, dict):
        raise ValueError("GOALS должен быть словарём с целями по показателям summary.")
    for key, rule in goals.items():
        if key not in fields:
            raise ValueError(f"Показатель «{key}» из GOALS отсутствует в summary.")
        if not isinstance(rule, dict) or not ({"min", "max", "direction"} & rule.keys()):
            raise ValueError(f"В GOALS для «{key}» задайте min, max или direction.")
        if "description" in rule and not isinstance(rule["description"], str):
            raise ValueError(f"В GOALS для «{key}» укажите текстовое описание.")
        for bound in ("min", "max", "tolerance"):
            if bound in rule and not numeric(rule[bound]):
                raise ValueError(f"В GOALS для «{key}» поле {bound} должно быть числом.")
        if rule.get("min", -1e15) > rule.get("max", 1e15):
            raise ValueError(f"В GOALS для «{key}» минимум больше максимума.")
        if key == "goal_percent" and any(
            k in rule and not 0 <= rule[k] <= 100 for k in ("min", "max")
        ):
            raise ValueError("В GOALS границы goal_percent должны быть от 0 до 100.")
        if "direction" in rule and rule["direction"] not in ("higher", "lower"):
            raise ValueError(f"В GOALS для «{key}» укажите направление higher или lower.")
        if rule.get("tolerance", 0) < 0 or ("tolerance" in rule and "direction" not in rule):
            raise ValueError(f"Для «{key}» задайте direction и неотрицательный допуск tolerance.")


def validate_result(data):
    """Заполняет пропущенные поля и проверяет результат до передачи в интерфейс."""
    if not isinstance(data, dict):
        raise ValueError("Модель должна вернуть словарь с полем summary.")
    if not isinstance(data.setdefault("config", {}), dict):
        raise ValueError("Поле config должно быть словарём.")
    if len(data["config"]) > 200:
        raise ValueError("В config можно передать до 200 параметров.")
    rows = data.get("summary")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError("Поле summary должно содержать от 1 до 100 стратегий.")
    samples = data.get("first_player", {})
    if not isinstance(samples, dict):
        raise ValueError("В first_player ожидается словарь историй по стратегиям.")
    if len(rows) == 1 and isinstance(rows[0], dict):
        rows[0].setdefault("policy", next(iter(samples), "Основная стратегия"))
    policies = set()
    for row in rows:
        name = row.get("policy") if isinstance(row, dict) else None
        if not isinstance(name, str) or not name.strip() or name in policies:
            raise ValueError("У каждой стратегии должно быть уникальное название в поле policy.")
        policies.add(name)
        for key, value in row.items():
            if key != "policy" and value is not None and not numeric(value):
                raise ValueError(f"Ожидалось число или null в поле {key} стратегии «{name}».")
        if not any(numeric(value) for value in row.values()):
            raise ValueError(f"Для стратегии «{name}» нужен хотя бы один числовой показатель.")
        if row.get("goal_percent") is not None and not 0 <= row["goal_percent"] <= 100:
            raise ValueError("Укажите goal_percent в диапазоне от 0 до 100.")
    if len(metrics(data)) > 100:
        raise ValueError("В summary можно передать до 100 показателей помимо policy.")
    validate_goals(data.get("goals", {}), metrics(data))
    if not samples.keys() <= policies:
        raise ValueError("В first_player ожидаются истории по названиям стратегий из summary.")
    for policy, steps in samples.items():
        if not isinstance(steps, list) or not 1 <= len(steps) <= 10000:
            raise ValueError(f"Для «{policy}» нужна история из 1–10 000 ходов.")
        columns = set()
        for i, step in enumerate(steps, 1):
            if not isinstance(step, dict) or step.get("step", i) != i:
                raise ValueError("Ходы в first_player должны идти по порядку начиная с 1.")
            columns.update(step)
        if len(columns) > 100 or len(columns) * len(steps) > 100000:
            raise ValueError("Слишком много столбцов или ячеек в истории игрока.")


def summary_table(result):
    rows = result["summary"]
    headers = ["Показатель", *(title(row["policy"]) for row in rows)]
    body = [[title(k), *(display(row.get(k)) for row in rows)] for k in metrics(result)]
    return headers, body


def strategy_notes(rows, goals):
    """Сопоставляем только те показатели, для которых автор задал направление."""
    rules = {k: v for k, v in goals.items() if "direction" in v}
    if len(rules) < 2:
        return
    complete = [row for row in rows if all(row.get(k) is not None for k in rules)]
    for other in complete:
        for candidate in complete:
            better = []
            for key, rule in rules.items():
                delta = candidate[key] - other[key]
                if rule["direction"] == "lower":
                    delta = -delta
                tolerance = rule.get("tolerance", 0)
                if delta < -tolerance:
                    break
                if delta > tolerance:
                    better.append(key)
            else:
                if better:
                    key = better[0]
                    metric = rules[key].get("description") or title(key)
                    yield (
                        f"«{title(candidate['policy'])}» выгоднее «{title(other['policy'])}» "
                        f"по заданным критериям. {metric} — {display(candidate[key])} "
                        f"против {display(other[key])}. Остальные показатели не хуже с учётом допуска."
                    )
                    break


def goal_notes(rows, goals):
    for key, rule in goals.items():
        low, high = rule.get("min"), rule.get("max")
        if low is None and high is None:
            continue
        metric = rule.get("description") or title(key)
        suffix = "%" if key == "goal_percent" else ""
        unit = " п. п" if suffix else ""
        for row in rows:
            value = row.get(key)
            prefix = f"{title(row['policy'])} · {metric}"
            if value is None:
                yield f"{prefix} — нет данных для проверки."
                continue
            if low is not None and value < low:
                message = f"Ниже минимума {display(low)}{suffix} на {display(low - value)}{unit}"
                if key == "goal_percent" and value == 0:
                    message = f"Никто не успел в срок. Минимум — {display(low)}%"
            elif high is not None and value > high:
                message = f"Выше максимума {display(high)}{suffix} на {display(value - high)}{unit}"
            else:
                message = "Цель выполнена"
            yield f"{prefix} — {display(value)}{suffix}. {message}."


def diagnostics(result):
    rows = result["summary"]
    goals = result.get("goals", {})
    notes = [*goal_notes(rows, goals), *strategy_notes(rows, goals)]
    if "min" in goals.get("goal_percent", {}) or "max" in goals.get("goal_percent", {}):
        return notes
    return notes + deadline_notes(rows)


def deadline_notes(rows):
    if any(row.get("goal_percent") is None for row in rows):
        return []
    ranked = sorted(rows, key=lambda r: -r["goal_percent"])
    best = ranked[0]
    if best["goal_percent"] == 0:
        return ["Никто не достиг цели в срок. Проверьте размер цели и число ходов."]
    notes = []
    if best["goal_percent"] < 50:
        notes.append("Во всех стратегиях меньше половины игроков успели в срок.")
    if len(ranked) > 1:
        margin = best["goal_percent"] - ranked[1]["goal_percent"]
        if margin >= 20:
            notes.append(
                f"«{title(best['policy'])}» опережает вторую стратегию на {display(margin)} п. п."
            )
        elif margin < 1:
            notes.append(
                "Разрыв между лидерами меньше 1 п. п. Проверьте результат с другим кодом повтора."
            )
    failed = [title(row["policy"]) for row in ranked if not row["goal_percent"]]
    if failed:
        notes.append(f"Никто не успел в срок в группе «{'», «'.join(failed)}».")
    return notes or ["По доле успевших в срок предупреждений нет."]


def comparison(a, b, metric):
    left = {r["policy"]: r.get(metric) for r in a["summary"]}
    right = {r["policy"]: r.get(metric) for r in b["summary"]}
    rows = []
    for key in dict.fromkeys([*left, *right]):
        x, y = left.get(key), right.get(key)
        change = "—"
        if x is not None and y is not None:
            change = ("+" if y > x else "") + display(y - x)
        rows.append([title(key), display(x), display(y), change])
    return rows


def html_report(run):
    parts = [
        '<!doctype html><html lang="ru"><meta charset="utf-8"><title>Отчёт о модели</title>',
        "<style>body{max-width:1000px;margin:3em auto;font:16px Segoe UI,sans-serif;color:#18293a}"
        "table{border-collapse:collapse;width:100%}th,td{padding:9px;border-bottom:1px solid #d4dae4;"
        "text-align:right}th{background:#e3f6f0}td:first-child{text-align:left}</style><body>",
        f"<h1>{escape(run.source.title)}</h1>",
    ]
    for variant, result in run.results.items():
        headers, rows = summary_table(result)
        parts += [f"<h2>Вариант · {escape(variant)}</h2>", "<table><tr>"]
        parts.extend(f"<th>{escape(h)}</th>" for h in headers)
        parts.append("</tr>")
        for row in rows:
            parts.append("<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>")
        parts.append("</table>")
        parts.extend(f"<p>{escape(note)}</p>" for note in diagnostics(result))
        if result["config"]:
            config = json.dumps(result["config"], ensure_ascii=False, indent=2)
            parts.append(
                f"<details><summary>Параметры</summary><pre>{escape(config)}</pre></details>"
            )
    return "\n".join([*parts, "</body></html>"])
