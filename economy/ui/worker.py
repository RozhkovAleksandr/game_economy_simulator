"""Фоновый расчёт без доступа к элементам интерфейса."""

from PySide6.QtCore import QThread

from economy.models.runner import Cancelled


class Worker(QThread):
    def __init__(self, task):
        super().__init__()
        self.task = task
        self.value = None
        self.error = None

    def run(self):
        try:
            self.value = self.task()
        except Cancelled:
            self.error = ""
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
