from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

_alive: set = set()


class _TaskSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class Task(QRunnable):
    def __init__(self, fn, args=(), kwargs=None):
        super().__init__()
        self.setAutoDelete(True)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs or {}
        self.signals = _TaskSignals()

    @Slot()
    def run(self):
        try:
            result = self._fn(*self._args, **self._kwargs)
        except Exception as exc:  # noqa: BLE001 - 统一转成失败信号
            self.signals.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.signals.finished.emit(result)


def submit(pool, fn, on_done=None, on_error=None, *args, **kwargs):
    task = Task(fn, args, kwargs)
    _alive.add(task)
    if on_done is not None:
        task.signals.finished.connect(on_done)
    if on_error is not None:
        task.signals.failed.connect(on_error)
    task.signals.finished.connect(lambda _r, t=task: _alive.discard(t))
    task.signals.failed.connect(lambda _e, t=task: _alive.discard(t))
    pool.start(task)
    return task
