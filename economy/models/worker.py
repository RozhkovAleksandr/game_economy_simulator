"""Точка входа дочернего процесса. Использует только стандартную библиотеку."""

import inspect
import json
import runpy
import sys
import traceback
from copy import deepcopy
from pathlib import Path


def simulate_variants(module, variants):
    simulate = module.get("simulate")
    if not callable(simulate):
        raise ValueError("В модели нужна функция simulate(config), которая возвращает результаты.")
    defaults = module.get("DEFAULT_CONFIG", {})
    if not isinstance(defaults, dict):
        raise ValueError("DEFAULT_CONFIG должен быть словарём с параметрами модели.")
    signature = inspect.signature(simulate)
    takes_config = bool(signature.parameters)
    if takes_config:
        try:
            signature.bind({})
        except TypeError as exc:
            raise ValueError(
                "Ожидается функция simulate(config) с одним словарём параметров."
            ) from exc
    if not takes_config and (defaults or any(variants.values())):
        raise ValueError("Для работы с параметрами функция simulate должна принимать словарь.")
    results = {}
    for name, overrides in (variants or {"Основной": {}}).items():
        if not isinstance(overrides, dict):
            raise ValueError("Параметры модели должны быть словарём.")
        config = {**defaults, **overrides}
        try:
            # Модель может менять списки и словари. Для повтора сохраняем исходные настройки.
            result = simulate(deepcopy(config)) if takes_config else simulate()
            if not isinstance(result, dict):
                raise ValueError("Функция simulate должна вернуть словарь с полем summary.")
            results[name] = {"config": config, **result}
            if "GOALS" in module:
                results[name]["goals"] = module["GOALS"]
        except KeyError as exc:
            raise ValueError(
                f"Вариант «{name}». Не найден ключ {exc}. Проверьте DEFAULT_CONFIG и параметры варианта."
            ) from exc
        except Exception as exc:
            raise ValueError(f"Вариант «{name}». {type(exc).__name__} — {exc}") from exc
    return {"results": results, "editable": takes_config}


def main():
    folder = Path.cwd()
    try:
        variants = json.loads((folder / "variants.json").read_text(encoding="utf-8"))
        module = runpy.run_path(str(folder / "model.py"))
        payload = simulate_variants(module, variants)
        text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    except BaseException as exc:
        frames = traceback.extract_tb((exc.__cause__ or exc).__traceback__)
        line = getattr(exc, "lineno", None) or next(
            (f.lineno for f in reversed(frames) if Path(f.filename).name == "model.py"), None
        )
        detail = f"Строка {line}. " if line else ""
        text = json.dumps({"error": f"{detail}{type(exc).__name__} — {exc}"[:1500]})
    (folder / "result.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
