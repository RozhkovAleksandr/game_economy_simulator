"""Сборка автономного приложения. Запуск из корня: python -m scripts.build_windows."""

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from desktop.style import MINT, icon

ROOT = Path(__file__).resolve().parents[1]


def main():
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    app = QApplication(["build", "-platform", "offscreen"])
    logo = build / "simulator.ico"
    if not icon("logo", MINT).pixmap(48, 48).save(str(logo)):
        raise RuntimeError("Не удалось создать значок приложения.")
    app.quit()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--onefile",
            "--windowed",
            "--name",
            "EconomySimulator",
            "--specpath",
            str(build),
            "--icon",
            str(logo),
            "--paths",
            str(ROOT),
            "--exclude-module",
            "matplotlib",
            "--add-data",
            f"{ROOT / 'scenarios' / 'audience.json'};scenarios",
            str(ROOT / "desktop" / "__main__.py"),
        ],
        cwd=ROOT,
        check=True,
    )
    executable = ROOT / "dist" / "EconomySimulator.exe"
    subprocess.run(
        [str(executable), "--smoke-test"],
        cwd=build,
        check=True,
        timeout=90,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    print(f"Приложение собрано и проверено: {executable}")


if __name__ == "__main__":
    main()
