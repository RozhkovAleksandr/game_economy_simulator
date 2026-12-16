"""Сборка автономного приложения. Запуск из корня: python -m scripts.build_windows."""

import os
import subprocess
import sys

from PySide6.QtWidgets import QApplication

from economy.files import ROOT, SCENARIOS
from economy.ui.style import MINT, icon


def main():
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    staging = build / "staging"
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
            "--distpath",
            str(staging),
            "--icon",
            str(logo),
            "--paths",
            str(ROOT),
            "--exclude-module",
            "matplotlib",
            "--add-data",
            f"{SCENARIOS / 'default.json'};scenarios",
            "--add-data",
            f"{SCENARIOS / 'audience.json'};scenarios",
            str(ROOT / "economy" / "__main__.py"),
        ],
        cwd=ROOT,
        check=True,
    )
    executable = staging / "EconomySimulator.exe"
    subprocess.run(
        [str(executable), "--smoke-test"],
        cwd=build,
        check=True,
        timeout=90,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    destination = ROOT / "dist" / executable.name
    destination.parent.mkdir(exist_ok=True)
    try:
        executable.replace(destination)
    except PermissionError:
        # Windows блокирует замену работающего приложения. Не прерываем открытый сеанс.
        destination = destination.with_name("EconomySimulator-new.exe")
        executable.replace(destination)
    print(f"Приложение собрано и проверено: {destination}")


if __name__ == "__main__":
    main()
