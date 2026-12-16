import sys

from PySide6.QtCore import QLocale, QTimer
from PySide6.QtWidgets import QApplication

from economy.ui.behavior import BehaviorDialog
from economy.ui.window import Window


def main():
    QLocale.setDefault(QLocale(QLocale.Language.Russian))
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = Window()
    screen = app.primaryScreen().availableGeometry()
    window.resize(min(1340, screen.width()), min(850, screen.height() - 40))
    window.show()
    if "--smoke-test" in sys.argv:

        def check():
            if window.worker is not None:
                QTimer.singleShot(50, check)
                return
            dialog = BehaviorDialog(window.editor.traits, window)
            ok = (
                window.data is not None
                and not window.grab().isNull()
                and not dialog.grab().isNull()
            )
            app.exit(0 if ok else 1)

        QTimer.singleShot(0, check)
        QTimer.singleShot(30000, lambda: app.exit(2))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
