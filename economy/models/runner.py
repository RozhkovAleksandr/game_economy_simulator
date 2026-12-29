"""Запуск доверенной модели в отдельном процессе, без импорта в Qt."""

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from economy.models.results import validate_result
from economy.models.source import Model, read_limited

MAX_RESULT = 16 * 1024 * 1024


@dataclass
class ModelRun:
    source: Model
    results: dict[str, dict]
    editable: bool


class Cancelled(Exception):
    pass


def worker_command():
    if getattr(sys, "frozen", False):
        return [sys.executable, "--model-worker"]
    return [sys.executable, "-I", "-B", str(Path(__file__).with_name("worker.py"))]


def run_model(source: Model, cancel: Event, variants=None, *, timeout=60) -> ModelRun:
    """Используем именно те байты, которые были выбраны при открытии модели."""
    with TemporaryDirectory(prefix="economy-") as directory:
        folder = Path(directory)
        (folder / "model.py").write_bytes(source.code)
        params = source.variants if variants is None else variants
        (folder / "variants.json").write_text(json.dumps(params, allow_nan=False), encoding="utf-8")
        if cancel.is_set():
            raise Cancelled()
        with subprocess.Popen(
            worker_command(),
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            end = time.monotonic() + timeout
            while process.poll() is None:
                if cancel.wait(0.05) or time.monotonic() >= end:
                    process.kill()
                    if cancel.is_set():
                        raise Cancelled()
                    raise ValueError(f"Расчёт занял больше {timeout} с. Уменьшите объём симуляции.")
        if cancel.is_set():
            raise Cancelled()
        output = folder / "result.json"
        if process.returncode or not output.is_file():
            raise ValueError(f"Процесс модели завершился без результата. Код {process.returncode}.")
        with output.open("rb") as stream:
            payload = json.loads(read_limited(stream, MAX_RESULT))
    if "error" in payload:
        raise ValueError(payload["error"])
    results = payload["results"]
    if not isinstance(results, dict) or not results:
        raise ValueError("Модель не вернула варианты расчёта.")
    for name, result in results.items():
        try:
            validate_result(result)
        except ValueError as exc:
            raise ValueError(f"Вариант «{name}». {exc}") from exc
    return ModelRun(source, results, payload["editable"])
