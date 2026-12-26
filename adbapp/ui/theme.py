from __future__ import annotations

import zlib

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QLinearGradient, QPainter,
                           QPainterPath, QPixmap)

ACCENT = "#0A7CFF"
ACCENT_HOVER = "#248AFF"
ACCENT_PRESS = "#0068DC"
ACCENT_TINT = "#E7F1FF"
ACCENT_TINT_HOVER = "#D8E9FF"
ACCENT_TINT_PRESS = "#C8DEFF"
ACCENT_TEXT = "#0066E0"

GREEN = "#34C759"
GREEN_TINT = "#E3F7E8"
GREEN_TINT_HOVER = "#D4F1DC"
GREEN_TINT_PRESS = "#C4EBD0"
GREEN_TEXT = "#1E8A3C"

ORANGE = "#FF9500"
ORANGE_TINT = "#FFF0DD"
ORANGE_TINT_HOVER = "#FFE6C9"
ORANGE_TINT_PRESS = "#FFDAB0"
ORANGE_TEXT = "#A65B00"

RED = "#FF3B30"
RED_TINT = "#FFE9E7"
RED_TINT_HOVER = "#FFDBD8"
RED_TINT_PRESS = "#FFCCC8"
RED_TEXT = "#D62B20"

GRAY_TINT = "#ECECF0"
GRAY_TINT_HOVER = "#E2E2E7"
GRAY_TINT_PRESS = "#D6D6DC"
GRAY_TEXT = "#3A3A3C"

TEXT = "#1D1D1F"
TEXT2 = "#6E6E73"
TEXT3 = "#98989D"
TEXT_DISABLED = "#B4B4B9"

SEP = "#E5E5EA"
SEP_SOFT = "#EFEFF2"
BORDER = "#D8D8DE"

SIDEBAR_TOP = "#F4F4F7"
SIDEBAR_BOTTOM = "#EBEBF0"
CONTENT = "#FFFFFF"
PANEL = "#F6F6F8"
CARD_BG = "#FFFFFF"
CARD_BORDER = "#E7E7EB"
FIELD_BG = "#EFEFF2"
FIELD_HOVER = "#E8E8EC"
ROW_HOVER = "#F3F3F6"
HUD_BG = "#1D1D1F"

FONT_LATIN = "Segoe UI Variable Text"
FONT_FALLBACK = "Microsoft YaHei UI"
FONT_MONO = "Cascadia Mono"

WINDOW_RADIUS = 12
SHADOW = 18
SIDEBAR_W = 226
TOOLBAR_H = 54
ACTIONBAR_H = 58
INSPECTOR_W = 292
ROW_H = 52
HEADER_H = 30

_font_cache: dict = {}


def qc(hex_color: str, alpha: int = 255) -> QColor:
    c = QColor(hex_color)
    c.setAlpha(alpha)
    return c


def font(px: int = 13, weight: int = 400, mono: bool = False) -> QFont:
    key = (px, weight, mono)
    f = _font_cache.get(key)
    if f is None:
        f = QFont()
        if mono:
            f.setFamilies([FONT_MONO, "Consolas", FONT_FALLBACK])
        else:
            f.setFamilies(["SF Pro Text", FONT_LATIN, "Segoe UI", FONT_FALLBACK])
        f.setPixelSize(px)
        f.setWeight(QFont.Weight(weight))
        f.setHintingPreference(QFont.PreferNoHinting)
        _font_cache[key] = f
    return f


def text_width(text: str, f: QFont) -> float:
    return QFontMetricsF(f).horizontalAdvance(text)


def elide(text: str, f: QFont, width: float, mode=Qt.ElideRight) -> str:
    if width <= 0:
        return ""
    return QFontMetricsF(f).elidedText(text, mode, width)


def rrect_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    r = max(0.0, min(float(radius), rect.width() / 2.0, rect.height() / 2.0))
    path.addRoundedRect(rect, r, r)
    return path


def fill_rrect(painter: QPainter, rect: QRectF, radius: float, color, pen=None) -> None:
    painter.setPen(pen if pen is not None else Qt.NoPen)
    if isinstance(color, str):
        color = QColor(color)
    painter.setBrush(color)
    painter.drawPath(rrect_path(rect, radius))


def draw_shadow(painter: QPainter, rect: QRectF, radius: float, spread: int = SHADOW, strength: int = 5) -> None:
    painter.save()
    painter.setPen(Qt.NoPen)
    for i in range(spread, 0, -1):
        t = 1.0 - (i - 1) / float(spread)
        alpha = max(1, int(round(strength * (0.35 + 0.65 * t))))
        painter.setBrush(QColor(0, 0, 0, alpha))
        r = rect.adjusted(-i, -i + 2, i, i + 4)
        painter.drawPath(rrect_path(r, radius + i * 0.6))
    painter.restore()


_APP_PALETTES = [
    ("#5AC8FA", "#007AFF"), ("#65D97A", "#28A745"), ("#7D7AFF", "#5856D6"),
    ("#FFB340", "#FF8A00"), ("#FF7BA6", "#E8326B"), ("#C77DFF", "#9B4DE0"),
    ("#FF7A72", "#E0342C"), ("#5AD8E6", "#1EA7BD"), ("#FFD44D", "#F5A600"),
    ("#66E0C2", "#00B386"), ("#4FC3F7", "#0288D1"), ("#C08E6A", "#8B5E3C"),
]
_squircle_cache: dict = {}


def _app_letter(pkg: str) -> str:
    tail = pkg.rsplit(".", 1)[-1]
    for ch in tail:
        if ch.isalpha():
            return ch.upper()
    for ch in pkg:
        if ch.isalpha():
            return ch.upper()
    return "#"


def squircle_pixmap(pkg: str, size: int, dpr: float = 1.0) -> QPixmap:
    key = (pkg, size, round(dpr, 2))
    pm = _squircle_cache.get(key)
    if pm is not None:
        return pm
    px = max(1, int(round(size * dpr)))
    pm = QPixmap(px, px)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)
    rect = QRectF(0, 0, size, size)
    radius = size * 0.3
    c1, c2 = _APP_PALETTES[zlib.crc32(pkg.encode("utf-8")) % len(_APP_PALETTES)]
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor(c1))
    grad.setColorAt(1.0, QColor(c2))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawPath(rrect_path(rect, radius))
    hi = QLinearGradient(0, 0, 0, size * 0.55)
    hi.setColorAt(0.0, QColor(255, 255, 255, 60))
    hi.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(hi)
    p.drawPath(rrect_path(rect.adjusted(0.6, 0.6, -0.6, -0.6), radius - 0.6))
    letter = _app_letter(pkg)
    f = QFont()
    f.setFamilies(["SF Pro Display", FONT_LATIN, "Segoe UI", FONT_FALLBACK])
    f.setPixelSize(max(6, int(round(size * 0.52))))
    f.setWeight(QFont.Weight(700))
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 242))
    p.drawText(rect.adjusted(0, -size * 0.015, 0, 0), Qt.AlignCenter, letter)
    p.end()
    if len(_squircle_cache) > 600:
        _squircle_cache.clear()
    _squircle_cache[key] = pm
    return pm


_icon_cache: dict = {}


def icon_pixmap(pkg: str, size: int, dpr: float = 1.0, icon_bytes: bytes = b"") -> QPixmap:
    if not icon_bytes:
        return squircle_pixmap(pkg, size, dpr)
    dpr = max(0.5, float(dpr or 1.0))
    key = (pkg, id(icon_bytes), len(icon_bytes), int(size), round(dpr, 2))
    hit = _icon_cache.get(key)
    if hit is not None and hit[0] is icon_bytes:
        return hit[1]
    src = QPixmap()
    try:
        loaded = src.loadFromData(icon_bytes)
    except Exception:  # noqa: BLE001
        loaded = False
    if not loaded or src.isNull():
        return squircle_pixmap(pkg, size, dpr)
    src.setDevicePixelRatio(1.0)
    px = max(1, int(round(size * dpr)))
    pm = QPixmap(px, px)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    rect = QRectF(0, 0, size, size)
    p.setClipPath(rrect_path(rect, size * 0.225))
    scaled = src.scaled(px, px, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    scaled.setDevicePixelRatio(dpr)
    sw, sh = scaled.width() / dpr, scaled.height() / dpr
    p.drawPixmap(QPointF((size - sw) / 2.0, (size - sh) / 2.0), scaled)
    p.end()
    if len(_icon_cache) > 900:
        _icon_cache.clear()
    _icon_cache[key] = (icon_bytes, pm)
    return pm


def global_qss() -> str:
    return f"""
    QWidget {{ color: {TEXT}; }}
    QToolTip {{
        background-color: #FFFFFF; color: {TEXT}; border: 1px solid rgba(0,0,0,0.14);
        border-radius: 8px; padding: 6px 9px; font-size: 12px;
    }}
    QTableView {{
        background: transparent; border: none; outline: 0;
        selection-background-color: transparent; selection-color: {TEXT};
    }}
    QTableView::item {{ border: none; padding: 0; }}
    QScrollArea {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px 1px 2px 0; }}
    QScrollBar::handle:vertical {{ background: rgba(0,0,0,0.20); border-radius: 3px; min-height: 36px; margin: 0 3px; }}
    QScrollBar::handle:vertical:hover {{ background: rgba(0,0,0,0.34); }}
    QScrollBar::handle:vertical:pressed {{ background: rgba(0,0,0,0.46); }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; background: transparent; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 0 2px 1px 2px; }}
    QScrollBar::handle:horizontal {{ background: rgba(0,0,0,0.20); border-radius: 3px; min-width: 36px; margin: 3px 0; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; background: transparent; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
    QMenu {{
        background-color: #FFFFFF; border: 1px solid rgba(0,0,0,0.12);
        border-radius: 10px; padding: 6px;
    }}
    QMenu::item {{
        padding: 5px 30px 5px 8px; border-radius: 5px; background: transparent;
        color: {TEXT}; font-size: 13px;
    }}
    QMenu::item:selected {{ background-color: {ACCENT}; color: #FFFFFF; }}
    QMenu::item:disabled {{ color: {TEXT_DISABLED}; }}
    QMenu::icon {{ padding-left: 8px; }}
    QMenu::separator {{ height: 1px; background: {SEP}; margin: 5px 8px; }}
    """
