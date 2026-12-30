"""Откройте этот файл через «Модель Python». Всё для расчёта задано здесь."""

from random import Random

GOALS = {
    "goal_percent": {"min": 50, "max": 70, "description": "Успели в срок"},
}

DEFAULT_CONFIG = {
    "players": 500,
    "seed": 42,
    "steps": 15,
    "deadline": 10,
    "target": 105,
    "Оплата дальней доставки": 18,
}


def simulate(config):
    summary = []
    samples = {}
    count = config["players"]
    for policy in ("По району", "Через весь город"):
        on_time = total_gold = 0
        samples[policy] = []
        for player in range(count):
            rng = Random(config["seed"] + player)
            gold = 0
            for step in range(1, config["steps"] + 1):
                if policy == "По району":
                    pay = rng.randint(7, 13)
                else:
                    # В 40% дальних поездок курьер опаздывает и теряет оплату.
                    pay = config["Оплата дальней доставки"] if rng.random() < 0.6 else 0
                gold += pay
                if step == config["deadline"] and gold >= config["target"]:
                    on_time += 1
                if player == 0:
                    samples[policy].append({"step": step, "Оплата": pay, "gold": gold})
            total_gold += gold
        summary.append(
            {
                "policy": policy,
                "goal_percent": 100 * on_time / count,
                "mean_gold": total_gold / count,
            }
        )
    return {"summary": summary, "first_player": samples}
