from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from .. import icons
from .. import theme as T
from ..dialogs import alert_icon_pixmap
from .common import PageHeader
from ..widgets import GroupCard, PillButton, Spinner, Switch


def human_size(num: int) -> str:
    if num <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB")
    value = float(num)
    idx = 0
    while value >= 1024 and idx < len(units) - 1:
        value /= 1024.0
        idx += 1
    return f"{value:.1f} {units[idx]}" if idx > 0 else f"{int(value)} {units[idx]}"


class DropCard(QWidget):
    browseRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(178)
        self.setCursor(Qt.PointingHandCursor)
        self._file: str = ""
        self._hover = False
        self._drag = False
        self._btn = PillButton(self, "选择 APK…", "tint", height=32, icon_name="folder", icon_size=14, pad_x=16)
        self._btn.clicked.connect(self.browseRequested.emit)

    def file_path(self) -> str:
        return self._file

    def set_file(self, path: str):
        self._file = path or ""
        self._btn.setText("更换…" if self._file else "选择 APK…")
        self._btn.set_icon("folder" if not self._file else None)
        self._btn.set_style("gray" if self._file else "tint")
        self.setFixedHeight(92 if self._file else 178)
        self._place_button()
        self.update()

    def set_drag_active(self, on: bool):
        if on != self._drag:
            self._drag = on
            self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self._drag = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and not self._file:
            self.browseRequested.emit()
        super().mouseReleaseEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_button()

    def _place_button(self):
        w, h = self.width(), self.height()
        bw = self._btn.width()
        if self._file:
            self._btn.move(w - bw - 22, (h - self._btn.height()) // 2)
        else:
            self._btn.move((w - bw) // 2, int(h * 0.62) + 26)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        rect = QRectF(1, 1, w - 2, h - 2)
        if self._drag:
            p.setPen(QPen(QColor(T.ACCENT), 2))
            p.setBrush(QColor("#F1F7FF"))
        elif self._hover and not self._file:
            p.setPen(QPen(QColor(10, 124, 255, 130), 1.4))
            p.setBrush(QColor("#F8FAFE"))
        else:
            p.setPen(QPen(QColor(T.CARD_BORDER), 1))
            p.setBrush(QColor("#F8F8FB"))
        p.drawPath(T.rrect_path(rect, 13))
        dpr = self.devicePixelRatioF()
        if not self._file:
            cx = w / 2.0
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT_TINT))
            p.drawEllipse(QPointF(cx, 52), 27, 27)
            pm = icons.pixmap("download", 26, T.ACCENT, 1.8, dpr)
            p.drawPixmap(QPointF(cx - 13, 39), pm)
            p.setFont(T.font(14.5, 600))
            p.setPen(QColor(T.TEXT))
            p.drawText(QRectF(0, 88, w, 22), Qt.AlignHCenter | Qt.AlignVCenter, "拖放 APK 文件到此处")
            p.setFont(T.font(12.5, 400))
            p.setPen(QColor(T.TEXT2))
            p.drawText(QRectF(0, 112, w, 18), Qt.AlignHCenter | Qt.AlignVCenter, "或点击下方按钮从电脑中选择安装包")
        else:
            ir = QRectF(22, (h - 46) / 2.0, 46, 46)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#E8E8EE"))
            p.drawPath(T.rrect_path(ir, 11))
            pm = icons.pixmap("file", 22, T.TEXT2, 1.8, dpr)
            p.drawPixmap(QPointF(ir.x() + 12, ir.y() + 12), pm)
            name = os.path.basename(self._file)
            size_text = ""
            try:
                size_text = human_size(os.path.getsize(self._file))
            except OSError:
                size_text = "文件不可读"
            tx = 82
            avail = w - tx - self._btn.width() - 40
            f1 = T.font(14.5, 600)
            p.setFont(f1)
            p.setPen(QColor(T.TEXT))
            p.drawText(QRectF(tx, h / 2.0 - 22, avail, 22), Qt.AlignVCenter | Qt.AlignLeft,
                       T.elide(name, f1, avail))
            f2 = T.font(12.5, 400)
            p.setFont(f2)
            p.setPen(QColor(T.TEXT2))
            sub = f"{size_text}  ·  {self._file}"
            p.drawText(QRectF(tx, h / 2.0 + 2, avail, 18), Qt.AlignVCenter | Qt.AlignLeft,
                       T.elide(sub, f2, avail))
        p.end()


class OptionRow(QWidget):
    def __init__(self, parent=None, title="", subtitle="", checked=True, show_sep=True):
        super().__init__(parent)
        self._title = title
        self._subtitle = subtitle
        self._sep = show_sep
        self.switch = Switch(self, checked)
        self.setFixedHeight(60)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.switch.move(self.width() - self.switch.width() - 2,
                         (self.height() - self.switch.height()) // 2)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = self.width(), self.height()
        p.setFont(T.font(13.5, 500))
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(0, 10, w - 54, 20), Qt.AlignVCenter | Qt.AlignLeft, self._title)
        p.setFont(T.font(12, 400))
        p.setPen(QColor(T.TEXT2))
        p.drawText(QRectF(0, 31, w - 54, 18), Qt.AlignVCenter | Qt.AlignLeft, self._subtitle)
        if self._sep:
            p.setPen(QPen(QColor(T.SEP_SOFT), 1))
            p.drawLine(QPointF(0, h - 0.5), QPointF(w, h - 0.5))
        p.end()


class ResultCard(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._ok = True
        self.setVisible(False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(10)
        self._icon = QLabel(self)
        self._icon.setFixedSize(30, 30)
        head.addWidget(self._icon, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        self._title = QLabel(self)
        self._title.setFont(T.font(13.5, 600))
        self._reason = QLabel(self)
        self._reason.setFont(T.font(12.5, 400))
        self._reason.setWordWrap(True)
        self._reason.setStyleSheet(f"color: {T.TEXT2}; background: transparent;")
        col.addWidget(self._title)
        col.addWidget(self._reason)
        head.addLayout(col, 1)
        lay.addLayout(head)
        self._output = QLabel(self)
        self._output.setFont(T.font(11.5, 400, mono=True))
        self._output.setWordWrap(True)
        self._output.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._output.setStyleSheet(
            "background: rgba(255,255,255,0.78); border-radius: 8px; padding: 8px 10px; color: #3A3A3C;"
        )
        lay.addWidget(self._output)

    def show_result(self, ok: bool, message: str, output: str):
        self._ok = ok
        dpr = self.devicePixelRatioF() or 1.0
        self._icon.setPixmap(alert_icon_pixmap("success" if ok else "error", dpr, 30))
        self._title.setText("安装成功" if ok else "安装失败")
        self._title.setStyleSheet(f"color: {T.GREEN_TEXT if ok else T.RED_TEXT}; background: transparent;")
        self._reason.setText(message if not ok else "APK 已安装到设备，可在应用列表中查看")
        text = (output or "").strip() or "（无输出）"
        self._output.setText(text)
        self._output.setVisible(bool(output and output.strip()))
        self.setVisible(True)
        self.updateGeometry()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        if self._ok:
            p.setPen(QPen(QColor("#C9EBD3"), 1))
            p.setBrush(QColor("#F2FAF4"))
        else:
            p.setPen(QPen(QColor("#FFD3CE"), 1))
            p.setBrush(QColor("#FFF4F3"))
        p.drawPath(T.rrect_path(rect, 12))
        p.end()


class InstallPage(QWidget):
    browseRequested = Signal()
    installRequested = Signal(str, bool, bool)
    fileChanged = Signal(str)
    optionChanged = Signal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._connected = False
        self._busy = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.header = PageHeader(self, "安装应用", "把本地 APK 安装到已连接的设备")
        lay.addWidget(self.header)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        lay.addWidget(scroll, 1)

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        cl = QHBoxLayout(content)
        cl.setContentsMargins(24, 20, 24, 24)
        cl.setSpacing(0)
        cl.addStretch(1)
        col = QWidget(content)
        col.setFixedWidth(620)
        col.setStyleSheet("background: transparent;")
        vl = QVBoxLayout(col)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(14)

        self.drop = DropCard(col)
        self.drop.browseRequested.connect(self._on_browse)
        vl.addWidget(self.drop)

        self.options = GroupCard(col)
        self.row_reinstall = OptionRow(self.options, "保留数据与缓存",
                                       "覆盖安装并保留应用数据（adb install -r）", True, True)
        self.row_downgrade = OptionRow(self.options, "允许降级安装",
                                       "设备上的版本更高时仍尝试安装（adb install -d）", True, False)
        self.options.add(self.row_reinstall)
        self.options.add(self.row_downgrade)
        self.row_reinstall.switch.toggled.connect(lambda v: self.optionChanged.emit("reinstall", bool(v)))
        self.row_downgrade.switch.toggled.connect(lambda v: self.optionChanged.emit("downgrade", bool(v)))
        vl.addWidget(self.options)

        action = QWidget(col)
        al = QHBoxLayout(action)
        al.setContentsMargins(0, 2, 0, 0)
        al.setSpacing(12)
        self.btn_install = PillButton(action, "开始安装", "primary", height=34, icon_name="download",
                                      icon_size=15, pad_x=20, weight=600)
        self.btn_install.clicked.connect(self._on_install)
        al.addWidget(self.btn_install)
        self.spinner = Spinner(action, size=18, color=T.ACCENT, width=2.2)
        al.addWidget(self.spinner)
        self.status = QLabel(action)
        self.status.setFont(T.font(12.5, 400))
        self.status.setStyleSheet(f"color: {T.TEXT3};")
        al.addWidget(self.status, 1)
        vl.addWidget(action)

        self.result = ResultCard(col)
        vl.addWidget(self.result)
        vl.addStretch(1)
        cl.addWidget(col, 0)
        cl.addStretch(1)
        scroll.setWidget(content)
        self._refresh_state()

    def set_options(self, reinstall: bool, downgrade: bool):
        for sw, val in ((self.row_reinstall.switch, reinstall), (self.row_downgrade.switch, downgrade)):
            sw.blockSignals(True)
            sw.setChecked(bool(val))
            sw.blockSignals(False)

    def options(self):
        return bool(self.row_reinstall.switch.isChecked()), bool(self.row_downgrade.switch.isChecked())

    def set_device_connected(self, connected: bool):
        self._connected = bool(connected)
        self._refresh_state()

    def set_file(self, path: str):
        self.drop.set_file(path)
        self.result.setVisible(False)
        self._refresh_state()
        self.fileChanged.emit(path)

    def set_busy(self, busy: bool):
        self._busy = bool(busy)
        if busy:
            self.spinner.start()
        else:
            self.spinner.stop()
        self.row_reinstall.switch.setEnabled(not busy)
        self.row_downgrade.switch.setEnabled(not busy)
        self._refresh_state()

    def show_result(self, ok: bool, message: str, output: str):
        self.set_busy(False)
        self.result.show_result(ok, message, output)
        self.status.setText("安装成功" if ok else "安装失败")
        self.status.setStyleSheet(f"color: {T.GREEN_TEXT if ok else T.RED_TEXT};")

    def _on_browse(self):
        if self._busy:
            return
        self.browseRequested.emit()

    def _on_install(self):
        path = self.drop.file_path()
        if not path or self._busy or not self._connected:
            return
        reinstall, downgrade = self.options()
        self.result.setVisible(False)
        self.set_busy(True)
        self.status.setText("正在安装，请勿断开数据线…")
        self.status.setStyleSheet(f"color: {T.TEXT2};")
        self.installRequested.emit(path, reinstall, downgrade)

    def _refresh_state(self):
        path = self.drop.file_path()
        can = bool(path) and self._connected and not self._busy
        self.btn_install.setEnabled(can)
        self.btn_install.repaint()
        self.drop.setEnabled(not self._busy)
        if self._busy:
            return
        if not self._connected:
            self.status.setText("等待连接设备…")
            self.status.setStyleSheet(f"color: {T.TEXT3};")
        elif not path:
            self.status.setText("请选择一个 .apk 文件")
            self.status.setStyleSheet(f"color: {T.TEXT3};")
        else:
            self.status.setText("准备就绪")
            self.status.setStyleSheet(f"color: {T.TEXT2};")
