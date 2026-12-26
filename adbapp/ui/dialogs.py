from __future__ import annotations

import html

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout,
                               QWidget)

from . import icons
from . import theme as T
from .widgets import PillButton

_ICON_CACHE: dict = {}


def alert_icon_pixmap(kind: str, dpr: float = 1.0, size: int = 48) -> QPixmap:
    key = (kind, size, round(dpr, 2))
    pm = _ICON_CACHE.get(key)
    if pm is not None:
        return pm
    color, glyph = {
        "info": (T.ACCENT, "info"),
        "warn": (T.ORANGE, "alert"),
        "error": (T.RED, "xmark"),
        "success": (T.GREEN, "check"),
    }.get(kind, (T.ACCENT, "info"))
    pm = QPixmap(int(round(size * dpr)), int(round(size * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    rect = QRectF(0, 0, size, size)
    grad = QLinearGradient(0, 0, 0, size)
    c = QColor(color)
    grad.setColorAt(0.0, c.lighter(116))
    grad.setColorAt(1.0, c)
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawEllipse(rect.adjusted(1, 1, -1, -1))
    gs = int(size * 0.5)
    gp = icons.pixmap(glyph, gs, "#FFFFFF", 2.6, dpr)
    p.drawPixmap(QPointF((size - gs) / 2.0, (size - gs) / 2.0), gp)
    p.end()
    _ICON_CACHE[key] = pm
    return pm


class AlertDialog(QDialog):
    def __init__(self, parent, title: str, message: str = "", kind: str = "info", details_html: str = "",
                 ask: bool = False, confirm_text: str = "确定", cancel_text: str = "取消",
                 destructive: bool = False, icon_pixmap: QPixmap = None, width: int = 380):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.result_ok = False
        self._margin = 24
        self._width = width
        pad_x, pad_top, pad_bottom = 26, 24, 22
        lay = QVBoxLayout(self)
        lay.setContentsMargins(self._margin + pad_x, self._margin + pad_top,
                               self._margin + pad_x, self._margin + pad_bottom)
        lay.setSpacing(0)

        ic = QLabel(self)
        ic.setAlignment(Qt.AlignCenter)
        dpr = self.devicePixelRatioF() or 1.0
        if icon_pixmap is not None:
            ic.setPixmap(icon_pixmap)
        else:
            ic.setPixmap(alert_icon_pixmap(kind, dpr, 48))
        lay.addWidget(ic, 0, Qt.AlignHCenter)
        lay.addSpacing(12)

        if title:
            tl = QLabel(title, self)
            tl.setAlignment(Qt.AlignCenter)
            tl.setWordWrap(True)
            tl.setFont(T.font(15, 600))
            tl.setStyleSheet(f"color: {T.TEXT};")
            lay.addWidget(tl)
            lay.addSpacing(6)
        if message:
            ml = QLabel(message, self)
            ml.setAlignment(Qt.AlignCenter)
            ml.setWordWrap(True)
            ml.setFont(T.font(13, 400))
            ml.setStyleSheet(f"color: {T.TEXT2};")
            lay.addWidget(ml)
        if details_html:
            lay.addSpacing(12)
            scroll = QScrollArea(self)
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setStyleSheet(
                "QScrollArea { background: #F4F4F7; border-radius: 9px; }"
                "QScrollArea > QWidget > QWidget { background: transparent; }"
                "QLabel { background: transparent; color: #3A3A3C; font-size: 12px; }"
            )
            body = QWidget()
            bl = QVBoxLayout(body)
            bl.setContentsMargins(12, 9, 12, 9)
            dl = QLabel(details_html, body)
            dl.setTextFormat(Qt.RichText)
            dl.setWordWrap(True)
            dl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            bl.addWidget(dl)
            scroll.setWidget(body)
            lines = details_html.count("<div") + details_html.count("<br") + 1
            scroll.setFixedHeight(min(190, max(46, lines * 20 + 22)))
            lay.addWidget(scroll)

        lay.addSpacing(20)
        row = QHBoxLayout()
        row.setSpacing(10)
        if ask:
            row.addStretch(1)
            self.btn_cancel = PillButton(self, cancel_text, "gray", height=31, min_width=84, font_px=13)
            self.btn_cancel.clicked.connect(self.reject)
            row.addWidget(self.btn_cancel)
            self.btn_ok = PillButton(self, confirm_text, "redsolid" if destructive else "primary",
                                     height=31, min_width=84, font_px=13, weight=600)
            self.btn_ok.clicked.connect(self._accept)
            row.addWidget(self.btn_ok)
        else:
            self.btn_ok = PillButton(self, confirm_text, "primary", height=31, min_width=92, font_px=13, weight=600)
            self.btn_ok.clicked.connect(self._accept)
            row.addStretch(1)
            row.addWidget(self.btn_ok)
            row.addStretch(1)
        lay.addLayout(row)
        self.setFixedWidth(width + 2 * self._margin)

    def _accept(self):
        self.result_ok = True
        self.accept()

    def reject(self):
        self.result_ok = False
        super().reject()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            default = getattr(self, "btn_ok", None)
            if default is not None:
                default.click()
                return
        if e.key() == Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            win = parent.window()
            geo = win.frameGeometry()
            self.move(geo.center().x() - self.width() // 2, geo.center().y() - self.height() // 2)
        else:
            scr = self.screen().availableGeometry() if self.screen() else None
            if scr is not None:
                self.move(scr.center().x() - self.width() // 2, scr.center().y() - self.height() // 2)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        m = self._margin
        card = QRectF(m, m - 2, self.width() - 2 * m, self.height() - 2 * m + 2)
        T.draw_shadow(p, card, 14, spread=m - 3, strength=6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawPath(T.rrect_path(card, 14))
        p.setPen(QColor(0, 0, 0, 28))
        p.setBrush(Qt.NoBrush)
        p.drawPath(T.rrect_path(card.adjusted(0.5, 0.5, -0.5, -0.5), 13.5))
        p.end()


class ProgressDialog(QDialog):
    def __init__(self, parent, title: str, message: str = ""):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self._margin = 24
        lay = QVBoxLayout(self)
        lay.setContentsMargins(self._margin + 26, self._margin + 24, self._margin + 26, self._margin + 22)
        lay.setSpacing(8)
        self._title = QLabel(title, self)
        self._title.setAlignment(Qt.AlignCenter)
        self._title.setFont(T.font(15, 600))
        self._msg = QLabel(message, self)
        self._msg.setAlignment(Qt.AlignCenter)
        self._msg.setFont(T.font(13, 400))
        self._msg.setStyleSheet(f"color: {T.TEXT2};")
        self._msg.setWordWrap(True)
        lay.addWidget(self._title)
        lay.addWidget(self._msg)
        self.setFixedWidth(320 + 2 * self._margin)

    def set_message(self, text: str):
        self._msg.setText(text)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            return
        super().keyPressEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        m = self._margin
        card = QRectF(m, m - 2, self.width() - 2 * m, self.height() - 2 * m + 2)
        T.draw_shadow(p, card, 14, spread=m - 3, strength=6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawPath(T.rrect_path(card, 14))
        p.end()


def confirm(parent, title: str, message: str = "", confirm_text: str = "确定", cancel_text: str = "取消",
            destructive: bool = False, kind: str = "warn", details_html: str = "",
            icon_pixmap: QPixmap = None, width: int = 380) -> bool:
    dlg = AlertDialog(parent, title, message, kind=kind, details_html=details_html, ask=True,
                      confirm_text=confirm_text, cancel_text=cancel_text,
                      destructive=destructive, icon_pixmap=icon_pixmap, width=width)
    dlg.exec()
    return dlg.result_ok


def notify(parent, title: str, message: str = "", kind: str = "info", details_html: str = "",
           confirm_text: str = "好", width: int = 380) -> None:
    dlg = AlertDialog(parent, title, message, kind=kind, details_html=details_html, ask=False,
                      confirm_text=confirm_text, width=width)
    dlg.exec()


def esc(text: str) -> str:
    return html.escape(str(text), quote=False)


def bullets_html(items, max_show: int = 8, mono: bool = True) -> str:
    items = list(items)
    rows = []
    for item in items[:max_show]:
        label = f'<span style="font-family: Consolas, monospace; font-size: 11.5px;">{esc(item)}</span>' if mono else esc(item)
        rows.append(f'<div style="margin: 1px 0;">•&nbsp; {label}</div>')
    if len(items) > max_show:
        rows.append(f'<div style="margin: 1px 0; color: {T.TEXT2};">… 以及其余 {len(items) - max_show} 项</div>')
    return "".join(rows)


def results_html(results) -> str:
    rows = []
    for r in results:
        mark = (f'<span style="color: {T.GREEN_TEXT}; font-weight: 700;">✓</span>' if r.ok
                else f'<span style="color: {T.RED_TEXT}; font-weight: 700;">✕</span>')
        rows.append(
            f'<div style="margin: 2px 0;">{mark}&nbsp; <b>{esc(r.title)}</b>'
            f'<span style="color: {T.TEXT2};"> — {esc(r.message)}</span></div>'
        )
    return "".join(rows)
