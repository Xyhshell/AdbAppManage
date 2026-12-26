from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QLinearGradient, QPainter, QPen, QRegion
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from .. import APP_NAME, __version__
from . import theme as T
from .widgets import DeviceCard, SidebarItem, TrafficLights

SIDEBAR_MIN_W = T.SIDEBAR_W
SIDEBAR_MAX_W = 380
SIDEBAR_HANDLE_W = 8


class ChromeFrame(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.zoomed = False
        self.sidebar_width = T.SIDEBAR_W
        self.layout_ = QHBoxLayout(self)
        self.layout_.setSpacing(0)
        self.layout_.setContentsMargins(T.SHADOW, T.SHADOW, T.SHADOW, T.SHADOW)
        self._apply_shape()

    def set_zoomed(self, on: bool):
        self.zoomed = bool(on)
        self._apply_shape()
        self.update()

    def set_sidebar_width(self, width: int):
        width = int(width)
        if width != self.sidebar_width:
            self.sidebar_width = width
            self.update()

    def _margin(self) -> int:
        return 0 if self.zoomed else T.SHADOW

    def _radius(self) -> int:
        return 0 if self.zoomed else T.WINDOW_RADIUS

    def _card_rect(self) -> QRectF:
        m = self._margin()
        return QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)

    def _apply_shape(self):
        m = self._margin()
        self.layout_.setContentsMargins(m, m, m, m)
        radius = self._radius()
        if radius <= 0:
            self.clearMask()
            return
        path = T.rrect_path(self._card_rect(), radius)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply_shape()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        m = self._margin()
        radius = self._radius()
        card = self._card_rect()
        if m > 0:
            T.draw_shadow(p, card, radius, spread=m, strength=5)
        p.save()
        p.setClipPath(T.rrect_path(card, radius))
        p.fillRect(card, QColor(T.CONTENT))
        grad = QLinearGradient(0, card.top(), 0, card.bottom())
        grad.setColorAt(0.0, QColor(T.SIDEBAR_TOP))
        grad.setColorAt(1.0, QColor(T.SIDEBAR_BOTTOM))
        p.fillRect(QRectF(card.left(), card.top(), self.sidebar_width, card.height()), grad)
        p.restore()
        p.setPen(QPen(QColor(0, 0, 0, 26), 1))
        x = card.left() + self.sidebar_width + 0.5
        p.drawLine(QPointF(x, card.top()), QPointF(x, card.bottom()))
        if radius > 0:
            p.setPen(QPen(QColor(0, 0, 0, 46), 1))
            p.setBrush(Qt.NoBrush)
            p.drawPath(T.rrect_path(card.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5))
        p.end()


class Sidebar(QWidget):
    SCOPE_SPECS = (
        ("third", "package", "第三方应用"),
        ("system", "gear", "系统应用"),
        ("enabled", "check-circle", "已启用应用"),
        ("disabled", "slash-circle", "已停用应用"),
        ("protected", "shield", "风险应用"),
        ("all", "layers", "全部应用"),
    )
    INFO_SPECS = (
        ("device_info", "smartphone", "设备详情"),
        ("system_info", "gear", "系统详情"),
    )
    TOOL_SPECS = (
        ("install", "download", "安装应用"),
        ("profile", "file", "设备档案"),
        ("storage", "folder", "存储与缓存"),
        ("logs", "clock", "操作记录"),
        ("about", "info", "关于 AdbAppManage"),
    )

    widthChanged = Signal(int)
    widthCommitted = Signal(int)

    def __init__(self, parent, win):
        super().__init__(parent)
        self._win = win
        self._adb_text = ""
        self._width = SIDEBAR_MIN_W
        self._item_ys: list = []
        self._hover_handle = False
        self._drag = False
        self._start_gx = 0.0
        self._start_w = SIDEBAR_MIN_W
        self.setFixedWidth(self._width)
        self.setMouseTracking(True)
        self.lights = TrafficLights(self, win.close, win.showMinimized, win.toggle_zoom)
        self.lights.move(14, 13)

        self._lbl_device = self._section_label("设备", 52)
        self.device_card = DeviceCard(self)
        self.device_card.setGeometry(10, 74, self._width - 20, 62)
        self.device_card.clicked.connect(win.on_device_card_clicked)

        self._lbl_info = self._section_label("设备信息", 144)
        self.items: dict = {}
        y = 160
        for key, icon_name, label in self.INFO_SPECS:
            self._add_item(key, icon_name, label, y)
            y += 32
        self._lbl_apps = self._section_label("应用", y + 8)
        y += 26
        for key, icon_name, label in self.SCOPE_SPECS:
            self._add_item(key, icon_name, label, y)
            y += 32
        self._lbl_tools = self._section_label("工具", y + 8)
        y += 26
        for key, icon_name, label in self.TOOL_SPECS:
            self._add_item(key, icon_name, label, y)
            y += 32

        self._layout_children()

    def _section_label(self, text: str, y: int) -> QLabel:
        lbl = QLabel(text, self)
        lbl.setFont(T.font(11.5, 600))
        lbl.setStyleSheet(f"color: {T.TEXT3}; background: transparent;")
        lbl.move(20, y)
        lbl.adjustSize()
        return lbl

    def _add_item(self, key, icon_name, label, y):
        it = SidebarItem(self, icon_name, label)
        it.setGeometry(10, y, self._width - 20, 32)
        it.clicked.connect(lambda checked=False, k=key: self._win.navigate(k))
        self.items[key] = it
        self._item_ys.append((it, y))

    def _layout_children(self):
        w = self._width
        self.device_card.setGeometry(10, 74, max(0, w - 20), 62)
        for it, y in self._item_ys:
            it.setGeometry(10, y, max(0, w - 20), 32)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_children()

    def _in_handle(self, x: float) -> bool:
        return x >= self.width() - SIDEBAR_HANDLE_W

    def _set_handle_hover(self, on: bool):
        on = bool(on) and not self._drag
        if on == self._hover_handle:
            return
        self._hover_handle = on
        if on:
            self.setCursor(Qt.SizeHorCursor)
            self.setToolTip("拖动调整侧栏宽度（双击恢复默认）")
        else:
            self.unsetCursor()
            self.setToolTip("")
        self.update()

    def enterEvent(self, e):
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self._drag:
            self._set_handle_hover(False)
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self._in_handle(e.position().x()):
            self._drag = True
            self._hover_handle = False
            self._start_gx = float(e.globalPosition().x())
            self._start_w = self.width()
            self.setCursor(Qt.SizeHorCursor)
            self.update()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag:
            delta = float(e.globalPosition().x()) - self._start_gx
            self.request_width(int(round(self._start_w + delta)))
            e.accept()
            return
        self._set_handle_hover(self._in_handle(e.position().x()))
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag and e.button() == Qt.LeftButton:
            self._drag = False
            self.commit_width()
            self._set_handle_hover(self._in_handle(e.position().x()))
            self.update()
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton and self._in_handle(e.position().x()):
            self.reset_width()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)
    def request_width(self, width: int):
        width = max(SIDEBAR_MIN_W, min(SIDEBAR_MAX_W, int(width)))
        if width == self._width:
            return
        self._width = width
        self.setFixedWidth(width)
        self._layout_children()
        self.widthChanged.emit(width)

    def commit_width(self):
        self.widthCommitted.emit(self._width)

    def reset_width(self):
        self.request_width(SIDEBAR_MIN_W)
        self.commit_width()

    def set_count(self, key: str, count: int):
        if key in self.items:
            self.items[key].set_count(str(count))

    def set_adb_text(self, text: str):
        self._adb_text = text
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = self.width(), self.height()
        fy = h - 34
        p.setPen(QPen(QColor(0, 0, 0, 20), 1))
        p.drawLine(QPointF(14, fy + 0.5), QPointF(w - 14, fy + 0.5))
        f = T.font(11, 500)
        p.setFont(f)
        p.setPen(QColor(T.TEXT3))
        app_text = f"{APP_NAME} v{__version__}"
        tw = QFontMetricsF(f).horizontalAdvance(app_text)
        p.drawText(QRectF(18, fy + 1, tw + 4, 30), Qt.AlignVCenter | Qt.AlignLeft, app_text)
        if self._adb_text:
            ax = 18 + tw + 10
            avail = w - 18 - ax
            if avail > 24:
                p.drawText(QRectF(ax, fy + 1, avail, 30), Qt.AlignVCenter | Qt.AlignRight,
                           T.elide(self._adb_text, f, avail))
        if self._hover_handle or self._drag:
            color = QColor(T.ACCENT)
            color.setAlpha(255 if self._drag else 150)
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            top = min(56.0, h * 0.08)
            p.drawRoundedRect(QRectF(w - SIDEBAR_HANDLE_W / 2.0 - 1.0, top, 2.0,
                                     max(0.0, h - top * 2.0)), 1.0, 1.0)
        p.end()
