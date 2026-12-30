import sys


def main():
    from PySide6.QtCore import QLocale, QTimer
    from PySide6.QtWidgets import QApplication

    from economy.ui.window import Window

    QLocale.setDefault(QLocale(QLocale.Language.Russian))
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = Window()
    screen = app.primaryScreen().availableGeometry()
    window.resize(min(1340, screen.width()), min(850, screen.height() - 40))
    window.show()
    if "--smoke-test" in sys.argv:
        from pathlib import Path

        from economy.models.source import Model

        window.error = lambda _: app.exit(1)

        def check():
            if window.worker is not None:
                QTimer.singleShot(50, check)
                return
            if window.models.run_data is not None:
                table = window.models.overview.table
                ok = table.item(0, 1).text() == "42" and not window.grab().isNull()
                window.models.tabs.setCurrentWidget(window.models.comparison)
                window.models.comparison.balance.click()
                dialog = window.balance_dialog
                ok = ok and dialog.low.text() == "40" and not dialog.grab().isNull()
                dialog.reject()
                app.exit(0 if ok else 1)
                return
            window.editor.tabs.setCurrentIndex(1)
            ok = (
                window.data is not None
                and "regular" in window.data.groups
                and window.editor.mistakes.isVisible()
                and not window.grab().isNull()
            )
            if not ok:
                app.exit(1)
                return
            # Проверяем, что собранный exe может запустить свою копию для расчёта.
            code = (
                b"from random import Random\n"
                b"GOALS = {'score': {'min': 40}}\n"
                b"def simulate(config):\n"
                b"    return {'summary': [{'score': config['x'] + 1}]}\n"
            )
            window.start_model(Model(Path("test.py"), "test.py", code, {"A": {"x": 41}}, ()))
            QTimer.singleShot(50, check)

        QTimer.singleShot(0, check)
        QTimer.singleShot(30000, lambda: app.exit(2))
    sys.exit(app.exec())


if __name__ == "__main__":
    if sys.argv[1:] == ["--model-worker"]:
        from economy.models.worker import main as run_worker

        run_worker()
    else:
        main()
