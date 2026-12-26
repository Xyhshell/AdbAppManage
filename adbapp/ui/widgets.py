from __future__ import annotations

from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPoint, QPointF, QRect, QRectF,
                            QSize, Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QCursor, QFontMetricsF, QLinearGradient, QPainter,
                           QPalette, QPen)
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QLineEdit,
                               QSizePolicy, QVBoxLayout, QWidget)

from . import icons
from . import theme as T

_BTN_STYLES = {
    "primary": dict(bg=T.ACCENT, hover=T.ACCENT_HOVER, press=T.ACCENT_PRESS, fg="#FFFFFF", border=None),
    "tint": dict(bg=T.ACCENT_TINT, hover=T.ACCENT_TINT_HOVER, press=T.ACCENT_TINT_PRESS, fg=T.ACCENT_TEXT, border=None),
    "gray": dict(bg=T.GRAY_TINT, hover=T.GRAY_TINT_HOVER, press=T.GRAY_TINT_PRESS, fg=T.GRAY_TEXT, border=None),
    "green": dict(bg=T.GREEN_TINT, hover=T.GREEN_TINT_HOVER, press=T.GREEN_TINT_PRESS, fg=T.GREEN_TEXT, border=None),
    "orange": dict(bg=T.ORANGE_TINT, hover=T.ORANGE_TINT_HOVER, press=T.ORANGE_TINT_PRESS, fg=T.ORANGE_TEXT, border=None),
    "red": dict(bg=T.RED_TINT, hover=T.RED_TINT_HOVER, press=T.RED_TINT_PRESS, fg=T.RED_TEXT, border=None),
    "redsolid": dict(bg=T.RED, hover="#FF5148", press="#E2332A", fg="#FFFFFF", border=None),
    "white": dict(bg="#FFFFFF", hover="#F6F6F8", press="#ECECEF", fg=T.TEXT, border="#D3D3D9"),
    "link": dict(bg=None, hover=None, press=None, fg=T.ACCENT_TEXT, border=None),
}


class PillButton(QAbstractButton):
    def __init__(self, parent, text, style="gray", height=28, icon_name=None, icon_size=14,
                 min_width=0, pad_x=14, radius=7, font_px=13, weight=500):
        super().__init__(parent)
        super().setText(text)
        self._style = style
        self._h = height
        self._pad_x = pad_x
        self._radius = radius
        self._icon_name = icon_name
        self._icon_size = icon_size
        self._min_w = min_width
        self._font = T.font(font_px, weight)
        self._hover = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self._recalc()

    def _recalc(self):
        tw = T.text_width(self.text(), self._font)
        iw = (self._icon_size + 6) if self._icon_name else 0
        self._w = max(self._min_w, int(round(tw + iw + 2 * self._pad_x)))
        self.setFixedSize(self._w, self._h)

    def sizeHint(self) -> QSize:
        return QSize(self._w, self._h)

    def setText(self, text):
        super().setText(text)
        self._recalc()
        self.update()

    def set_style(self, style: str):
        if style != self._style:
            self._style = style
            self.update()

    def set_icon(self, name):
        self._icon_name = name
        self._recalc()
        self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        st = _BTN_STYLES.get(self._style, _BTN_STYLES["gray"])
        enabled = self.isEnabled()
        pressed = self.isDown() and self._hover
        w, h = self.width(), self.height()
        if not enabled:
            bg = None if self._style == "link" else "#F1F1F4"
            fg = T.TEXT_DISABLED
        else:
            fg = st["fg"]
            bg = st["bg"]
            if self._style == "link":
                if self._hover or pressed:
                    fg = T.ACCENT_PRESS if pressed else T.ACCENT
            elif pressed:
                bg = st["press"]
            elif self._hover:
                bg = st["hover"]
        rect = QRectF(0, 0, w, h)
        if bg is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(bg))
            p.drawPath(T.rrect_path(rect, self._radius))
            if st["border"] and enabled:
                p.setPen(QPen(QColor(st["border"]), 1))
                p.setBrush(Qt.NoBrush)
                p.drawPath(T.rrect_path(rect.adjusted(0.5, 0.5, -0.5, -0.5), self._radius - 0.5))
        fm = QFontMetricsF(self._font)
        tw = fm.horizontalAdvance(self.text())
        iw = (self._icon_size + 6) if self._icon_name else 0
        x = (w - (tw + iw)) / 2.0
        if self._icon_name:
            pm = icons.pixmap(self._icon_name, self._icon_size, fg, 1.9, self.devicePixelRatioF())
            p.drawPixmap(QPointF(x, (h - self._icon_size) / 2.0), pm)
            x += iw
        p.setFont(self._font)
        p.setPen(QColor(fg))
        p.drawText(QRectF(x, 0, tw + 2, h), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()


class IconButton(QAbstractButton):
    def __init__(self, parent, icon_name, tooltip="", size=30, icon_size=16,
                 color=T.TEXT2, checkable=False):
        super().__init__(parent)
        self._icon_name = icon_name
        self._size = size
        self._icon_size = icon_size
        self._color = color
        self._checkable = checkable
        self._hover = False
        self._busy = False
        self._angle = 0
        self.setFixedSize(size, size)
        self.setCheckable(checkable)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        if tooltip:
            self.setToolTip(tooltip)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def _tick(self):
        self._angle = (self._angle + 9) % 360
        self.update()

    def set_busy(self, on: bool):
        on = bool(on)
        if on == self._busy:
            return
        self._busy = on
        if on:
            self._timer.start()
        else:
            self._timer.stop()
            self._angle = 0
        self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        enabled = self.isEnabled()
        checked = self.isChecked() and self._checkable
        rect = QRectF(0, 0, w, h)
        if checked:
            bg = QColor(T.ACCENT_TINT_HOVER if (self._hover or self.isDown()) else T.ACCENT_TINT)
        elif self._hover and enabled:
            bg = QColor(0, 0, 0, 26 if self.isDown() else 14)
        else:
            bg = None
        if bg is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawPath(T.rrect_path(rect, 7))
        if not enabled:
            color = T.TEXT_DISABLED
        elif checked:
            color = T.ACCENT_TEXT
        elif self._hover:
            color = T.TEXT
        else:
            color = self._color
        pm = icons.pixmap(self._icon_name, self._icon_size, color, 1.8, self.devicePixelRatioF())
        cx, cy = w / 2.0, h / 2.0
        if self._busy:
            p.translate(cx, cy)
            p.rotate(self._angle)
            p.drawPixmap(QPointF(-self._icon_size / 2.0, -self._icon_size / 2.0), pm)
        else:
            p.drawPixmap(round(cx - self._icon_size / 2.0), round(cy - self._icon_size / 2.0), pm)
        p.end()


class TrafficLights(QWidget):
    def __init__(self, parent, on_close, on_min, on_zoom):
        super().__init__(parent)
        self._handlers = (on_close, on_min, on_zoom)
        self._hover = False
        self._hover_idx = -1
        self._pressed_idx = -1
        self._colors = [("#FF5F57", "#E0443E"), ("#FEBC2E", "#DEA123"), ("#28C840", "#1DAD2B")]
        self.setFixedSize(66, 22)
        self.setMouseTracking(True)
        self.setCursor(Qt.ArrowCursor)
        self.setToolTip("关闭 / 最小化 / 缩放")

    def _index_at(self, pos) -> int:
        y = pos.y()
        if y < 0 or y > self.height():
            return -1
        for i in range(3):
            cx = 11 + i * 20
            if abs(pos.x() - cx) <= 10:
                return i
        return -1

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self._hover_idx = -1
        self._pressed_idx = -1
        self.update()

    def mouseMoveEvent(self, e):
        idx = self._index_at(e.position())
        if idx != self._hover_idx:
            self._hover_idx = idx
            self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            idx = self._index_at(e.position())
            if idx >= 0:
                self._hover = True
                self._hover_idx = idx
                self._pressed_idx = idx
                self.update()
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            idx = self._index_at(e.position())
            pressed = self._pressed_idx
            self._pressed_idx = -1
            self.update()
            if idx >= 0 and idx == pressed and self._handlers[idx]:
                handler = self._handlers[idx]
                QTimer.singleShot(0, handler)
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        active = self.window().isActiveWindow()
        cy = 11.0
        for i, (fill, edge) in enumerate(self._colors):
            cx = 11 + i * 20
            r = 6.2
            pressed = (active and self._pressed_idx == i)
            hovered = (active and self._hover and self._hover_idx == i)
            if not active:
                fill, edge = "#D6D6DA", "#C6C6CB"
            if pressed:
                fill = edge
                r = 6.0
            elif hovered:
                r = 6.5
            p.setPen(QPen(QColor(edge), 0.8))
            p.setBrush(QColor(fill))
            p.drawEllipse(QPointF(cx, cy), r, r)
            if active and (self._hover or pressed):
                pen = QPen(QColor(0, 0, 0, 150 if pressed else 130), 1.25)
                pen.setCapStyle(Qt.RoundCap)
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                if i == 0:
                    p.drawLine(QPointF(cx - 2.4, cy - 2.4), QPointF(cx + 2.4, cy + 2.4))
                    p.drawLine(QPointF(cx - 2.4, cy + 2.4), QPointF(cx + 2.4, cy - 2.4))
                elif i == 1:
                    p.drawLine(QPointF(cx - 2.8, cy), QPointF(cx + 2.8, cy))
                else:
                    p.drawLine(QPointF(cx - 2.3, cy + 2.3), QPointF(cx + 2.3, cy - 2.3))
                    p.drawLine(QPointF(cx + 2.3, cy - 2.3), QPointF(cx + 0.5, cy - 2.3))
                    p.drawLine(QPointF(cx + 2.3, cy - 2.3), QPointF(cx + 2.3, cy - 0.5))
                    p.drawLine(QPointF(cx - 2.3, cy + 2.3), QPointF(cx - 2.3, cy + 0.5))
                    p.drawLine(QPointF(cx - 2.3, cy + 2.3), QPointF(cx - 0.5, cy + 2.3))
        p.end()


class Switch(QAbstractButton):
    def __init__(self, parent=None, checked=False):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(40, 24)
        self._pos = 1.0 if checked else 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _on_anim(self, value):
        self._pos = float(value)
        self.update()

    def setChecked(self, on):
        super().setChecked(on)
        if hasattr(self, "_anim") and not self._anim.state() == QVariantAnimation.Running:
            self._pos = 1.0 if on else 0.0
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        pos = self._pos
        off, on = QColor("#E3E3E8"), QColor(T.GREEN)
        track = QColor(
            int(off.red() + (on.red() - off.red()) * pos),
            int(off.green() + (on.green() - off.green()) * pos),
            int(off.blue() + (on.blue() - off.blue()) * pos),
        )
        if not self.isEnabled():
            track.setAlpha(110)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawPath(T.rrect_path(QRectF(0.5, 1.5, w - 1, h - 3), (h - 3) / 2.0))
        knob = h - 4
        kx = 2.5 + pos * (w - knob - 5)
        p.setBrush(QColor(0, 0, 0, 28))
        p.drawEllipse(QRectF(kx, 2.8, knob, knob))
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(QColor(0, 0, 0, 20), 0.8))
        p.drawEllipse(QRectF(kx, 1.6, knob, knob - 0.4))
        p.end()


class SidebarItem(QAbstractButton):
    def __init__(self, parent, icon_name, text):
        super().__init__(parent)
        self._icon_name = icon_name
        super().setText(text)
        self._selected = False
        self._hover = False
        self._count = ""
        self.setFixedHeight(32)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.NoFocus)

    def set_selected(self, on: bool):
        on = bool(on)
        if on != self._selected:
            self._selected = on
            self.update()

    def set_count(self, text: str):
        text = str(text)
        if text != self._count:
            self._count = text
            self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = self.width(), self.height()
        rect = QRectF(0, 1, w, h - 2)
        if self._selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawPath(T.rrect_path(rect, 8))
        elif self._hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 15))
            p.drawPath(T.rrect_path(rect, 8))
        icon_color = "#FFFFFF" if self._selected else T.ACCENT
        pm = icons.pixmap(self._icon_name, 16, icon_color, 1.8, self.devicePixelRatioF())
        p.drawPixmap(11, round((h - 16) / 2.0), pm)
        f = T.font(13, 600 if self._selected else 500)
        p.setFont(f)
        p.setPen(QColor("#FFFFFF" if self._selected else T.TEXT))
        count_w = 0.0
        if self._count:
            cf = T.font(11.5, 500)
            p.setFont(cf)
            count_w = QFontMetricsF(cf).horizontalAdvance(self._count)
            p.setPen(QColor(255, 255, 255, 205) if self._selected else QColor(T.TEXT3))
            p.drawText(QRectF(w - 10 - count_w - 2, 0, count_w + 2, h), Qt.AlignVCenter | Qt.AlignRight, self._count)
            p.setFont(f)
            p.setPen(QColor("#FFFFFF" if self._selected else T.TEXT))
        avail = w - 34 - count_w - (16 if self._count else 0) - 6
        text = T.elide(self.text(), f, avail)
        p.drawText(QRectF(34, 0, avail + 2, h), Qt.AlignVCenter | Qt.AlignLeft, text)
        p.end()


def fit_device_title(title: str, avail: float):
    for size in (13, 12, 11):
        f = T.font(size, 600)
        if T.text_width(title, f) <= avail:
            return f, title
    f = T.font(11, 600)
    return f, T.elide(title, f, avail)


class DeviceCard(QAbstractButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = "none"
        self._title = "未连接设备"
        self._subtitle = "请连接手机并开启 USB 调试"
        self._hover = False
        self.setFixedHeight(62)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip("点击查看设备列表或重新检测")

    def set_state(self, state: str, title: str, subtitle: str):
        self._state, self._title, self._subtitle = state, title, subtitle
        self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        rect = QRectF(0, 0, w, h - 0.5)
        p.setPen(QPen(QColor(0, 0, 0, 20), 1))
        p.setBrush(QColor(255, 255, 255, 235 if self._hover else 185))
        p.drawPath(T.rrect_path(rect.adjusted(0.5, 0.5, -0.5, -0.5), 10))
        icon_rect = QRectF(10, (h - 34) / 2.0, 34, 34)
        if self._state == "connected":
            grad = QLinearGradient(icon_rect.topLeft(), icon_rect.bottomRight())
            grad.setColorAt(0, QColor("#4CA8FF"))
            grad.setColorAt(1, QColor("#0A66E8"))
            p.setPen(Qt.NoPen)
            p.setBrush(grad)
            p.drawPath(T.rrect_path(icon_rect, 9))
            pm = icons.pixmap("smartphone", 19, "#FFFFFF", 1.8, self.devicePixelRatioF())
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#E3E3E8"))
            p.drawPath(T.rrect_path(icon_rect, 9))
            pm = icons.pixmap("smartphone", 19, T.TEXT2, 1.8, self.devicePixelRatioF())
        p.drawPixmap(QPointF(icon_rect.x() + (34 - 19) / 2.0, icon_rect.y() + (34 - 19) / 2.0), pm)
        x = 52
        f2 = T.font(11, 400)
        avail = w - x - 20
        f1, shown_title = fit_device_title(self._title, avail)
        p.setFont(f1)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(x, 9, avail, 19), Qt.AlignVCenter | Qt.AlignLeft, shown_title)
        p.setFont(f2)
        p.setPen(QColor(T.TEXT2))
        p.drawText(QRectF(x, 29, avail, 16), Qt.AlignVCenter | Qt.AlignLeft, T.elide(self._subtitle, f2, avail))
        dot_color = {"connected": T.GREEN, "unauthorized": T.ORANGE, "offline": T.ORANGE}.get(self._state, "#B8B8BE")
        p.setPen(QPen(QColor("#FFFFFF"), 1.2))
        p.setBrush(QColor(dot_color))
        p.drawEllipse(QPointF(w - 12, 14), 4.2, 4.2)
        p.end()


class SearchField(QWidget):
    textChanged = Signal(str)

    def __init__(self, parent=None, placeholder="搜索", width=240, height=30):
        super().__init__(parent)
        self.setFixedSize(width, height)
        self._placeholder = placeholder
        self._hover = False
        self._focus = False
        self._has_text = False
        self._clear_hover = False
        self.edit = QLineEdit(self)
        self.edit.setFrame(False)
        self.edit.setStyleSheet("QLineEdit { background: transparent; border: none; padding: 0; color: %s; "
                                "selection-background-color: %s; selection-color: #FFFFFF; }" % (T.TEXT, T.ACCENT))
        self.edit.setFont(T.font(13, 400))
        pal = self.edit.palette()
        pal.setColor(QPalette.PlaceholderText, QColor(T.TEXT3))
        self.edit.setPalette(pal)
        self.edit.setPlaceholderText(placeholder)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(29, 0, 27, 0)
        lay.setSpacing(0)
        lay.addWidget(self.edit)
        self.edit.textChanged.connect(self._on_text)
        self.edit.installEventFilter(self)
        self.setCursor(Qt.IBeamCursor)

    def _on_text(self, text):
        has = bool(text)
        if has != self._has_text:
            self._has_text = has
            self.update()
        self.textChanged.emit(text)

    def text(self) -> str:
        return self.edit.text()

    def set_text(self, text: str):
        self.edit.setText(text)

    def clear(self):
        if self.edit.text():
            self.edit.clear()

    def focus(self):
        self.edit.setFocus(Qt.ShortcutFocusReason)
        self.edit.selectAll()

    def set_placeholder(self, text: str):
        self._placeholder = text
        self.edit.setPlaceholderText(text)

    def eventFilter(self, obj, event):
        if obj is self.edit:
            if event.type() == QEvent.FocusIn:
                self._focus = True
                self.update()
            elif event.type() == QEvent.FocusOut:
                self._focus = False
                self.update()
            elif event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                if self.edit.text():
                    self.edit.clear()
                else:
                    self.edit.clearFocus()
                return True
        return super().eventFilter(obj, event)

    def _clear_rect(self) -> QRectF:
        return QRectF(self.width() - 25, (self.height() - 16) / 2.0, 16, 16)

    def mousePressEvent(self, e):
        if self._has_text and self._clear_rect().contains(e.position()):
            self.clear()
            self.edit.setFocus()
            return
        self.edit.setFocus()
        e.accept()

    def mouseMoveEvent(self, e):
        over = self._has_text and self._clear_rect().contains(e.position())
        if over != self._clear_hover:
            self._clear_hover = over
            self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self._clear_hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        rect = QRectF(0.5, 0.5, w - 1, h - 1)
        if self._focus:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255))
            p.drawPath(T.rrect_path(rect, 8))
            p.setPen(QPen(QColor(10, 124, 255, 70), 3.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(T.rrect_path(rect.adjusted(1.2, 1.2, -1.2, -1.2), 7))
            p.setPen(QPen(QColor(T.ACCENT), 1.5))
            p.drawPath(T.rrect_path(rect, 8))
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.FIELD_HOVER if self._hover else T.FIELD_BG))
            p.drawPath(T.rrect_path(rect, 8))
        icon_color = T.TEXT2 if self._focus else T.TEXT3
        pm = icons.pixmap("search", 14, icon_color, 2.0, self.devicePixelRatioF())
        p.drawPixmap(QPointF(9, (h - 14) / 2.0), pm)
        if self._has_text:
            cr = self._clear_rect()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#8E8E93" if self._clear_hover else "#C2C2C7"))
            p.drawEllipse(cr)
            xpm = icons.pixmap("xmark", 8, "#FFFFFF", 3.0, self.devicePixelRatioF())
            p.drawPixmap(QPointF(cr.x() + 4, cr.y() + 4), xpm)
        p.end()


class Badge(QWidget):
    def __init__(self, parent=None, text="", fg=T.TEXT2, bg=T.PANEL, dot=None,
                 height=22, font_px=11, weight=600, pad_x=9):
        super().__init__(parent)
        self._fg, self._bg, self._dot = fg, bg, dot
        self._h = height
        self._font = T.font(font_px, weight)
        self._pad = pad_x
        self._text = text
        self._recalc()

    def _recalc(self):
        tw = T.text_width(self._text, self._font)
        extra = 11 if self._dot else 0
        self.setFixedSize(max(self._h, int(round(tw + 2 * self._pad + extra))), self._h)

    def set(self, text=None, fg=None, bg=None, dot=None):
        changed = False
        if text is not None and text != self._text:
            self._text = text
            changed = True
        if fg is not None and fg != self._fg:
            self._fg = fg
            changed = True
        if bg is not None and bg != self._bg:
            self._bg = bg
            changed = True
        if dot is not None and dot != self._dot:
            self._dot = dot
            changed = True
        if changed:
            self._recalc()
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._bg))
        p.drawPath(T.rrect_path(QRectF(0, 0, w, h), h / 2.0))
        x = self._pad
        if self._dot:
            p.setBrush(QColor(self._dot))
            p.drawEllipse(QPointF(x + 3, h / 2.0), 3, 3)
            x += 11
        p.setFont(self._font)
        p.setPen(QColor(self._fg))
        p.drawText(QRectF(x, 0, w - x - self._pad + 2, h), Qt.AlignVCenter | Qt.AlignLeft, self._text)
        p.end()


class InfoRow(QWidget):
    def __init__(self, parent=None, label="", value="—", show_sep=True):
        super().__init__(parent)
        self._label = label
        self._value = value or "—"
        self._sep = show_sep
        self._lf = T.font(12.5, 400)
        self._vf = T.font(12.5, 500)
        self.setFixedHeight(31)
        self.setToolTip("")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_value(self, value):
        value = value or "—"
        if value != self._value:
            self._value = value
            self.setToolTip("" if value == "—" else value)
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = self.width(), self.height()
        p.setFont(self._lf)
        p.setPen(QColor(T.TEXT2))
        p.drawText(QRectF(0, 0, w, h), Qt.AlignVCenter | Qt.AlignLeft, self._label)
        lw = QFontMetricsF(self._lf).horizontalAdvance(self._label)
        avail = w - lw - 14
        p.setFont(self._vf)
        p.setPen(QColor(T.TEXT))
        text = T.elide(self._value, self._vf, avail)
        p.drawText(QRectF(lw + 10, 0, avail, h), Qt.AlignVCenter | Qt.AlignRight, text)
        if self._sep:
            p.setPen(QPen(QColor(T.SEP_SOFT), 1))
            p.drawLine(QPointF(0, h - 0.5), QPointF(w, h - 0.5))
        p.end()


class GroupCard(QWidget):
    def __init__(self, parent=None, radius=10):
        super().__init__(parent)
        self._radius = radius
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 4, 12, 4)
        self._layout.setSpacing(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def body(self) -> QVBoxLayout:
        return self._layout

    def add(self, widget: QWidget):
        self._layout.addWidget(widget)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(T.CARD_BORDER), 1))
        p.setBrush(QColor(T.CARD_BG))
        p.drawPath(T.rrect_path(r, self._radius))
        p.end()


class HLine(QWidget):
    def __init__(self, parent=None, color=T.SEP):
        super().__init__(parent)
        self._color = color
        self.setFixedHeight(1)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self._color))
        p.end()


class Spinner(QWidget):
    def __init__(self, parent=None, size=18, color=T.ACCENT, width=2.2):
        super().__init__(parent)
        self._size = size
        self._color = color
        self._width = width
        self._angle = 0
        self._running = False
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def _tick(self):
        self._angle = (self._angle + 9) % 360
        self.update()

    def start(self):
        if not self._running:
            self._running = True
            self._timer.start()
            self.update()

    def stop(self):
        self._running = False
        self._timer.stop()
        self.update()

    def paintEvent(self, e):
        if not self._running:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        s = self._size
        pen = QPen(QColor(self._color), self._width)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        inset = self._width / 2.0 + 0.6
        p.translate(s / 2.0, s / 2.0)
        p.rotate(self._angle)
        r = s / 2.0 - inset
        p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), 0, 250 * 16)
        p.end()


class IndeterminateBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._phase = 0.0
        self._running = False
        self.setFixedHeight(2)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def _tick(self):
        self._phase = (self._phase + 0.011) % 1.0
        self.update()

    def start(self):
        if not self._running:
            self._running = True
            self._phase = 0.0
            self.show()
            self._timer.start()

    def stop(self):
        self._running = False
        self._timer.stop()
        self.hide()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        seg = max(90.0, w * 0.28)
        x = -seg + self._phase * (w + seg)
        grad = QLinearGradient(x, 0, x + seg, 0)
        grad.setColorAt(0.0, QColor(10, 124, 255, 0))
        grad.setColorAt(0.5, QColor(T.ACCENT))
        grad.setColorAt(1.0, QColor(10, 124, 255, 0))
        p.fillRect(QRectF(x, 0, seg, h), grad)
        p.end()


class Toast(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.hide()
        self._text = ""
        self._kind = "success"
        self._alpha = 1.0
        self._font = T.font(13, 500)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.valueChanged.connect(self._on_anim)
        self._anim.finished.connect(self._on_fade_done)

    def _on_anim(self, value):
        self._alpha = float(value)
        self.update()

    def _on_fade_done(self):
        if self._alpha <= 0.01:
            self.hide()

    def _fade_out(self):
        self._anim.stop()
        self._anim.setStartValue(self._alpha)
        self._anim.setEndValue(0.0)
        self._anim.start()

    def show_message(self, text: str, kind: str = "success", duration: int = 2300):
        self._anim.stop()
        self._text = text
        self._kind = kind
        self._alpha = 1.0
        tw = T.text_width(text, self._font)
        w = int(round(tw + 22 + 18 + 12 + 20))
        parent = self.parentWidget()
        max_w = max(120, (parent.width() if parent is not None else w) - 72)
        self.resize(min(max(w, 120), max_w), 38)
        self.reposition()
        self.show()
        self.raise_()
        self.update()
        self._timer.start(duration)

    def reposition(self):
        parent = self.parentWidget()
        if parent is None:
            return
        x = (parent.width() - self.width()) // 2
        y = parent.height() - T.SHADOW - 96
        self.move(max(0, x), max(0, y))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        a = max(0.0, min(1.0, self._alpha))
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(29, 29, 31, int(238 * a)))
        p.drawPath(T.rrect_path(QRectF(0, 0, w, h), h / 2.0))
        c1, glyph = {"success": (T.GREEN, "check"), "error": (T.RED, "xmark"),
                     "info": (T.ACCENT, "info")}.get(self._kind, (T.ACCENT, "info"))
        p.setBrush(QColor(c1))
        p.drawEllipse(QPointF(22, h / 2.0), 8.5, 8.5)
        pm = icons.pixmap(glyph, 11, "#FFFFFF", 2.8, self.devicePixelRatioF())
        p.drawPixmap(QPointF(22 - 5.5, h / 2.0 - 5.5), pm)
        p.setFont(self._font)
        p.setPen(QColor(255, 255, 255, int(255 * a)))
        avail = max(1.0, w - 40 - 16)
        p.drawText(QRectF(40, 0, avail, h), Qt.AlignVCenter | Qt.AlignLeft,
                   T.elide(self._text, self._font, avail))
        p.end()


class BusyHUD(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.hide()
        self._text = ""
        self._angle = 0
        self._font = T.font(12.5, 500)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def _tick(self):
        self._angle = (self._angle + 10) % 360
        self.update()

    def start(self, text: str):
        self.set_text(text)
        self.show()
        self.raise_()
        self._timer.start()

    def set_text(self, text: str):
        self._text = text
        tw = T.text_width(text, self._font)
        parent = self.parentWidget()
        max_w = max(120, (parent.width() if parent is not None else tw + 80) - 72)
        self.resize(min(int(round(tw + 40 + 14 + 18)), max_w), 36)
        self.reposition()
        self.update()

    def stop(self):
        self._timer.stop()
        self.hide()

    def reposition(self):
        parent = self.parentWidget()
        if parent is None:
            return
        x = (parent.width() - self.width()) // 2
        y = T.SHADOW + T.TOOLBAR_H + 12
        self.move(max(0, x), max(0, y))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(29, 29, 31, 236))
        p.drawPath(T.rrect_path(QRectF(0, 0, w, h), h / 2.0))
        pen = QPen(QColor("#FFFFFF"), 2.0)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.save()
        p.translate(20, h / 2.0)
        p.rotate(self._angle)
        p.drawArc(QRectF(-6, -6, 12, 12), 0, 260 * 16)
        p.restore()
        p.setFont(self._font)
        p.setPen(QColor("#FFFFFF"))
        avail = max(1.0, w - 36 - 12)
        p.drawText(QRectF(36, 0, avail, h), Qt.AlignVCenter | Qt.AlignLeft,
                   T.elide(self._text, self._font, avail))
        p.end()


class ToolTipPopup(QWidget):
    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint |
                         Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self._lines: list = []
        self._font = T.font(12, 400)
        self._margin = 8
        self._pad_x = 11
        self._pad_y = 8
        self._line_h = 0.0
        self.hide()

    @staticmethod
    def _wrap(text: str, fm: QFontMetricsF, max_w: float) -> list:
        lines = []
        for raw in (text or "").splitlines() or [""]:
            if fm.horizontalAdvance(raw) <= max_w:
                lines.append(raw)
                continue
            cur = ""
            for ch in raw:
                if cur and fm.horizontalAdvance(cur + ch) > max_w:
                    lines.append(cur)
                    cur = ch
                else:
                    cur += ch
            if cur:
                lines.append(cur)
        return lines or [""]

    def show_text(self, text: str, at: QPoint):
        fm = QFontMetricsF(self._font)
        self._line_h = max(16.0, fm.height() + 1.0)
        self._lines = self._wrap(text, fm, 300.0)
        tw = max((fm.horizontalAdvance(line) for line in self._lines), default=0.0)
        w = int(round(max(64.0, tw) + 2 * self._pad_x + 2 * self._margin))
        h = int(round(len(self._lines) * self._line_h + 2 * self._pad_y + 2 * self._margin))
        self.resize(w, h)
        scr = QApplication.screenAt(at) or QApplication.primaryScreen()
        avail = scr.availableGeometry() if scr is not None else QRect(0, 0, 1280, 800)
        x = at.x() + 14
        y = at.y() + 22
        if x + w > avail.right():
            x = at.x() - w - 8
        if y + h > avail.bottom():
            y = at.y() - h - 10
        self.move(max(avail.left(), x), max(avail.top(), y))
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        m = self._margin
        card = QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)
        for i in range(m, 0, -1):
            alpha = max(2, 14 - i * 2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawPath(T.rrect_path(card.adjusted(-i, -i + 2, i, i + 3), 9 + i * 0.5))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawPath(T.rrect_path(card, 9))
        p.setPen(QPen(QColor(0, 0, 0, 34), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(T.rrect_path(card.adjusted(0.5, 0.5, -0.5, -0.5), 8.5))
        p.setFont(self._font)
        p.setPen(QColor(T.TEXT))
        y = card.top() + self._pad_y
        for line in self._lines:
            p.drawText(QRectF(card.left() + self._pad_x, y, card.width() - 2 * self._pad_x,
                              self._line_h), Qt.AlignVCenter | Qt.AlignLeft, line)
            y += self._line_h
        p.end()


class _ToolTipController(QObject):
    def __init__(self, app: QApplication):
        super().__init__(app)
        self._popup = ToolTipPopup()
        self._owner = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(9000)
        self._timer.timeout.connect(self._hide)
        self._poll = QTimer(self)
        self._poll.setInterval(90)
        self._poll.timeout.connect(self._check_cursor)

    def _hide(self):
        self._timer.stop()
        self._poll.stop()
        self._owner = None
        self._popup.hide()

    def _check_cursor(self):
        owner = self._owner
        if owner is None or not self._popup.isVisible():
            self._hide()
            return
        try:
            if not owner.isVisible():
                self._hide()
                return
            rect = QRect(owner.mapToGlobal(QPoint(0, 0)), owner.size()).adjusted(-8, -8, 8, 8)
        except RuntimeError:
            self._hide()
            return
        if not rect.contains(QCursor.pos()):
            self._hide()

    @staticmethod
    def _tip_text(obj, event) -> str:
        text = ""
        if hasattr(event, "toolTip"):
            try:
                text = str(event.toolTip() or "")
            except Exception:  # noqa: BLE001
                text = ""
        if not text and isinstance(obj, QWidget):
            text = obj.toolTip() or ""
            if not text:
                parent = obj.parentWidget()
                if isinstance(parent, QAbstractItemView) and hasattr(event, "pos"):
                    idx = parent.indexAt(event.pos())
                    if idx.isValid():
                        model = parent.model()
                        if model is not None:
                            text = str(model.data(idx, Qt.ToolTipRole) or "")
        return text

    def eventFilter(self, obj, event):
        et = event.type()
        if et == QEvent.ToolTip:
            text = self._tip_text(obj, event)
            if not text.strip():
                self._hide()
            else:
                self._owner = obj
                self._popup.show_text(text, QCursor.pos())
                self._timer.start()
                self._poll.start()
            return True
        if et in (QEvent.MouseButtonPress, QEvent.KeyPress, QEvent.Wheel,
                  QEvent.WindowDeactivate, QEvent.ApplicationDeactivate):
            if self._popup.isVisible():
                self._hide()
        return False


_TOOLTIP_CONTROLLER = None


def install_custom_tooltips(app=None) -> None:
    global _TOOLTIP_CONTROLLER
    app = app or QApplication.instance()
    if app is None:
        return
    if _TOOLTIP_CONTROLLER is not None and _TOOLTIP_CONTROLLER.parent() is not app:
        _TOOLTIP_CONTROLLER = None
    if _TOOLTIP_CONTROLLER is not None:
        return
    _TOOLTIP_CONTROLLER = _ToolTipController(app)
    app.installEventFilter(_TOOLTIP_CONTROLLER)
