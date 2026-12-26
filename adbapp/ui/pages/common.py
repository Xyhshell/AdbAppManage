from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import icons
from .. import theme as T
from ..widgets import IndeterminateBar, PillButton, Spinner


class PageHeader(QWidget):
    def __init__(self, parent, title: str, subtitle: str = ""):
        super().__init__(parent)
        self.setFixedHeight(T.TOOLBAR_H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(22, 0, 14, 0)
        lay.setSpacing(8)
        self.title_label = QLabel(title, self)
        self.title_label.setFont(T.font(16, 600))
        self.title_label.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        self.sub_label = QLabel(subtitle, self)
        self.sub_label.setFont(T.font(12.5, 400))
        self.sub_label.setStyleSheet(f"color: {T.TEXT3}; background: transparent;")
        lay.addWidget(self.title_label, 0, Qt.AlignVCenter)
        lay.addWidget(self.sub_label, 0, Qt.AlignVCenter)
        lay.addStretch(1)
        self._right = QHBoxLayout()
        self._right.setSpacing(6)
        lay.addLayout(self._right)
        self._bar = IndeterminateBar(self)

    def add_right(self, widget: QWidget):
        self._right.addWidget(widget, 0, Qt.AlignVCenter)

    def set_title(self, title: str, subtitle: str = None):
        if title != self.title_label.text():
            self.title_label.setText(title)
        if subtitle is not None and subtitle != self.sub_label.text():
            self.sub_label.setText(subtitle)

    def set_loading(self, on: bool):
        if on:
            self._bar.start()
        else:
            self._bar.stop()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._bar.setGeometry(0, self.height() - 2, self.width(), 2)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(0, self.height() - 1, self.width(), 1, QColor(T.SEP))
        p.end()


class StateOverlay(QWidget):
    actionClicked = Signal()

    STATES = {
        "loading": dict(icon=None, tint="#E7F1FF", color=T.ACCENT, title="正在读取应用列表…",
                        desc="首次读取通常只需要几秒钟", action=""),
        "no_device": dict(icon="smartphone", tint="#EFEFF2", color=T.TEXT2, title="未连接 Android 设备",
                          desc="1. 在手机上开启「开发者选项」与「USB 调试」\n2. 使用数据线连接电脑，并在手机上允许调试",
                          action="重新检测"),
        "no_adb": dict(icon="alert-triangle", tint=T.ORANGE_TINT, color=T.ORANGE_TEXT, title="未找到 adb",
                       desc="请安装 Android SDK Platform-Tools，并把 adb 所在目录加入系统 PATH，\n或设置环境变量 ADBAPP_ADB_PATH 后重新启动",
                       action=""),
        "unauthorized": dict(icon="lock", tint=T.ORANGE_TINT, color=T.ORANGE_TEXT, title="设备尚未授权",
                             desc="请解锁手机，在「允许 USB 调试吗？」弹窗中点击允许，连接会自动恢复", action=""),
        "offline": dict(icon="smartphone", tint=T.ORANGE_TINT, color=T.ORANGE_TEXT, title="设备已离线",
                        desc="请重新插拔数据线，或检查无线调试连接是否仍然有效", action="重新检测"),
        "empty": dict(icon="search", tint="#EFEFF2", color=T.TEXT2, title="没有匹配的应用",
                      desc="试试其他关键字，或清空搜索条件", action="清空搜索"),
        "none": dict(icon="check-circle", tint=T.GREEN_TINT, color=T.GREEN_TEXT, title="这里空空如也",
                     desc="当前分类下没有应用", action=""),
        "error": dict(icon="alert-triangle", tint=T.RED_TINT, color=T.RED_TEXT, title="读取应用列表失败",
                      desc="", action="重试"),
        "info_loading": dict(icon=None, tint="#E7F1FF", color=T.ACCENT, title="正在读取信息…",
                             desc="正在只读采集设备与系统参数，通常只需几秒钟", action=""),
        "info_error": dict(icon="alert-triangle", tint=T.RED_TINT, color=T.RED_TEXT, title="读取设备信息失败",
                           desc="", action="重试"),
    }

    def __init__(self, parent):
        super().__init__(parent)
        self._state = ""
        self._desc_override = ""
        self._button = PillButton(self, "重新检测", "tint", height=30, pad_x=16)
        self._button.clicked.connect(self.actionClicked.emit)
        self._button.hide()
        self._spinner = Spinner(self, size=26, color=T.ACCENT, width=2.6)
        self._spinner.hide()
        self.hide()

    def show_state(self, state: str, desc: str = ""):
        self._state = state
        self._desc_override = desc
        self._button.hide()
        self._spinner.stop()
        self._spinner.hide()
        action = self.STATES.get(state, {}).get("action", "")
        if action:
            self._button.setText(action)
            self._button.show()
        if state == "loading":
            self._spinner.show()
            self._spinner.start()
        self.show()
        self.raise_()
        self.updateGeometry()
        self._layout_children()
        self.update()

    def hide_state(self):
        self._spinner.stop()
        self.hide()

    def state(self) -> str:
        return self._state

    def _icon_center(self):
        return self.width() / 2.0, self.height() * 0.40

    def _desc(self) -> str:
        if self._desc_override:
            return self._desc_override
        return self.STATES.get(self._state, {}).get("desc", "")

    def _layout_children(self):
        cx, cy = self._icon_center()
        self._spinner.move(int(cx - 13), int(cy - 13))
        bw = self._button.width()
        self._button.move(int(cx - bw / 2.0), int(cy + 132))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_children()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.fillRect(self.rect(), QColor(T.CONTENT))
        info = self.STATES.get(self._state)
        if not info:
            return
        w, h = self.width(), self.height()
        cx, cy = self._icon_center()
        if info["icon"]:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(info["tint"]))
            p.drawEllipse(QPointF(cx, cy), 38, 38)
            pm = icons.pixmap(info["icon"], 34, info["color"], 1.6, self.devicePixelRatioF())
            p.drawPixmap(QPointF(cx - 17, cy - 17), pm)
        f_title = T.font(16, 600)
        p.setFont(f_title)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(0, cy + 52, w, 26), Qt.AlignHCenter | Qt.AlignVCenter, info["title"])
        desc = self._desc()
        if desc:
            f_desc = T.font(13, 400)
            p.setFont(f_desc)
            p.setPen(QColor(T.TEXT2))
            lines = desc.split("\n")
            y = cy + 84
            for line in lines:
                p.drawText(QRectF(24, y, w - 48, 20), Qt.AlignHCenter | Qt.AlignVCenter, line)
                y += 20
        p.end()
