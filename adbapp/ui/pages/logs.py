from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea, QStackedLayout,
                               QVBoxLayout, QWidget)

from .. import icons
from .. import theme as T
from ..dialogs import alert_icon_pixmap
from .common import PageHeader
from ..widgets import PillButton


@dataclass
class LogEntry:
    ts: str
    kind: str
    title: str
    cmd: str
    output: str = ""


class LogCard(QWidget):
    def __init__(self, entry: LogEntry, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 12)
        lay.setSpacing(7)
        head = QHBoxLayout()
        head.setSpacing(8)
        ic = QLabel(self)
        dpr = self.devicePixelRatioF() or 1.0
        ic.setFixedSize(18, 18)
        ic.setPixmap(alert_icon_pixmap({"success": "success", "error": "error"}.get(entry.kind, "info"), dpr, 18))
        head.addWidget(ic, 0, Qt.AlignVCenter)
        title = QLabel(entry.title, self)
        title.setFont(T.font(13, 600))
        title.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        head.addWidget(title, 1)
        time_lbl = QLabel(entry.ts, self)
        time_lbl.setFont(T.font(11.5, 400))
        time_lbl.setStyleSheet(f"color: {T.TEXT3}; background: transparent;")
        head.addWidget(time_lbl, 0, Qt.AlignVCenter)
        lay.addLayout(head)
        if entry.cmd:
            cmd = QLabel(entry.cmd, self)
            cmd.setFont(T.font(11.5, 400, mono=True))
            cmd.setWordWrap(True)
            cmd.setTextInteractionFlags(Qt.TextSelectableByMouse)
            cmd.setStyleSheet(
                "background: #F2F2F5; border-radius: 7px; padding: 6px 9px; color: #3A3A3C;"
            )
            lay.addWidget(cmd)
        if entry.output and entry.output.strip():
            out = QLabel(entry.output.strip(), self)
            out.setFont(T.font(11.5, 400, mono=True))
            out.setWordWrap(True)
            out.setTextInteractionFlags(Qt.TextSelectableByMouse)
            out.setStyleSheet(
                "background: #F7F7F9; border-radius: 7px; padding: 6px 9px; color: #55555A;"
            )
            lay.addWidget(out)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QColor(T.CARD_BORDER))
        p.setBrush(QColor("#FCFCFD"))
        p.drawPath(T.rrect_path(r, 11))
        p.end()


class _EmptyView(QWidget):
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h * 0.40
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#EFEFF2"))
        p.drawEllipse(QPointF(cx, cy), 38, 38)
        pm = icons.pixmap("clock", 34, T.TEXT2, 1.6, self.devicePixelRatioF())
        p.drawPixmap(QPointF(cx - 17, cy - 17), pm)
        p.setFont(T.font(16, 600))
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(0, cy + 52, w, 26), Qt.AlignHCenter | Qt.AlignVCenter, "暂无操作记录")
        p.setFont(T.font(13, 400))
        p.setPen(QColor(T.TEXT2))
        p.drawText(QRectF(24, cy + 84, w - 48, 20), Qt.AlignHCenter | Qt.AlignVCenter,
                   "停用、卸载、安装等操作执行后，命令与结果会显示在这里")
        p.end()


class LogsPage(QWidget):
    copyRequested = Signal()
    clearRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries: list[LogEntry] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.header = PageHeader(self, "操作记录", "")
        self.btn_copy = PillButton(self, "复制全部", "tint", height=28, icon_name="copy", icon_size=13, pad_x=12)
        self.btn_clear = PillButton(self, "清空", "gray", height=28, icon_name="trash", icon_size=13, pad_x=12)
        self.btn_copy.clicked.connect(self.copyRequested.emit)
        self.btn_clear.clicked.connect(self.clearRequested.emit)
        self.header.add_right(self.btn_copy)
        self.header.add_right(self.btn_clear)
        lay.addWidget(self.header)

        holder = QWidget(self)
        self._stack = QStackedLayout(holder)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._empty = _EmptyView(holder)
        self._stack.addWidget(self._empty)
        self._scroll = QScrollArea(holder)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._list_host = QWidget()
        self._list_host.setStyleSheet("background: transparent;")
        self._list = QVBoxLayout(self._list_host)
        self._list.setContentsMargins(22, 14, 18, 20)
        self._list.setSpacing(10)
        self._list.addStretch(1)
        self._scroll.setWidget(self._list_host)
        self._stack.addWidget(self._scroll)
        lay.addWidget(holder, 1)
        self._refresh_controls()

    def _refresh_controls(self):
        n = len(self.entries)
        self.header.set_title("操作记录", f"共 {n} 条" if n else "")
        self.btn_copy.setEnabled(n > 0)
        self.btn_clear.setEnabled(n > 0)
        self.btn_copy.repaint()
        self.btn_clear.repaint()

    def add_entry(self, entry: LogEntry):
        self.entries.insert(0, entry)
        card = LogCard(entry)
        self._list.insertWidget(0, card)
        self._stack.setCurrentWidget(self._scroll)
        self._scroll.verticalScrollBar().setValue(0)
        self._refresh_controls()

    def clear(self):
        self.entries.clear()
        while self._list.count() > 1:
            item = self._list.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._stack.setCurrentWidget(self._empty)
        self._refresh_controls()

    def plain_text(self) -> str:
        blocks = []
        for e in reversed(self.entries):
            lines = [f"[{e.ts}] {e.title}"]
            if e.cmd:
                lines.append(f"$ {e.cmd}")
            if e.output.strip():
                lines.append(e.output.strip())
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)
