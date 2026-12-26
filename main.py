import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from adbapp import (APP_AUTHOR, APP_COPYRIGHT, APP_DESCRIPTION, APP_EXE,  # noqa: E402
                   APP_NAME, __version__)


def _set_windows_app_id():
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            f"{APP_AUTHOR}.{APP_EXE}.{__version__}")
    except Exception:
        pass


def _ensure_standard_streams():
    import io
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, io.StringIO())
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--version" in argv or "--selftest" in argv:
        _ensure_standard_streams()
    if "--version" in argv:
        lines = [
            f"{APP_NAME} {__version__} - {APP_DESCRIPTION}",
            f"作者：{APP_AUTHOR}",
            APP_COPYRIGHT,
        ]
        print("\n".join(lines))
        return 0
    if "--selftest" in argv:
        try:
            import selftest
        except Exception as exc:
            print(f"自检模块不可用：{exc}", file=sys.stderr)
            return 1
        try:
            return selftest.run()
        except Exception as exc:
            print(f"自检执行失败：{exc}", file=sys.stderr)
            return 1

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from adbapp.ui import theme as T
    from adbapp.ui.window import MainWindow

    _set_windows_app_id()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_AUTHOR)
    app.setStyleSheet(T.global_qss())
    win = MainWindow()
    win.show()
    win.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
