from __future__ import annotations

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import theme as T

_ICON_PATHS = {
    "search": '<circle cx="11" cy="11" r="7.5"/><line x1="20.5" y1="20.5" x2="16.2" y2="16.2"/>',
    "xmark": '<line x1="17.5" y1="6.5" x2="6.5" y2="17.5"/><line x1="6.5" y1="6.5" x2="17.5" y2="17.5"/>',
    "refresh": '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    "ellipsis": ('<circle cx="5" cy="12" r="1.7" fill="@{c}" stroke="none"/>'
                 '<circle cx="12" cy="12" r="1.7" fill="@{c}" stroke="none"/>'
                 '<circle cx="19" cy="12" r="1.7" fill="@{c}" stroke="none"/>'),
    "ellipsis-circle": ('<circle cx="12" cy="12" r="9.5"/>'
                        '<circle cx="8" cy="12" r="1.15" fill="@{c}" stroke="none"/>'
                        '<circle cx="12" cy="12" r="1.15" fill="@{c}" stroke="none"/>'
                        '<circle cx="16" cy="12" r="1.15" fill="@{c}" stroke="none"/>'),
    "chevron-down": '<polyline points="6 9 12 15 18 9"/>',
    "chevron-up": '<polyline points="18 15 12 9 6 15"/>',
    "chevron-right": '<polyline points="9 18 15 12 9 6"/>',
    "chevron-left": '<polyline points="15 18 9 12 15 6"/>',
    "check": '<polyline points="20 6.5 9 17.5 4 12.5"/>',
    "info": '<circle cx="12" cy="12" r="9.5"/><line x1="12" y1="16.5" x2="12" y2="11"/><line x1="12" y1="7.8" x2="12.01" y2="7.8"/>',
    "alert": '<circle cx="12" cy="12" r="9.5"/><line x1="12" y1="7.5" x2="12" y2="13"/><line x1="12" y1="16.5" x2="12.01" y2="16.5"/>',
    "alert-triangle": ('<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>'
                       '<line x1="12" y1="9" x2="12" y2="13.5"/><line x1="12" y1="17" x2="12.01" y2="17"/>'),
    "smartphone": '<rect x="6.5" y="2.5" width="11" height="19" rx="2.4"/><line x1="10.5" y1="18.2" x2="13.5" y2="18.2"/>',
    "package": ('<line x1="16.5" y1="9.4" x2="7.5" y2="4.21"/>'
                '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/>'
                '<polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/>'),
    "gear": ('<circle cx="12" cy="12" r="3.1"/>'
             '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/>'),
    "check-circle": '<path d="M21.5 11.08V12a9.5 9.5 0 1 1-5.63-8.68"/><polyline points="21.5 4.5 12 14.01 9 11.01"/>',
    "slash-circle": '<circle cx="12" cy="12" r="9.5"/><line x1="5.3" y1="5.3" x2="18.7" y2="18.7"/>',
    "layers": ('<polygon points="12 2.5 2.5 7.2 12 11.9 21.5 7.2 12 2.5"/>'
               '<polyline points="2.5 16.8 12 21.5 21.5 16.8"/><polyline points="2.5 12 12 16.7 21.5 12"/>'),
    "download": ('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
                 '<polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>'),
    "clock": '<circle cx="12" cy="12" r="9.5"/><polyline points="12 7 12 12 15.5 14"/>',
    "trash": ('<polyline points="3.5 6.5 5.5 6.5 20.5 6.5"/><path d="M18.5 6.5v13a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-13"/>'
              '<path d="M8.5 6.5V4.5a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v2"/><line x1="10" y1="11" x2="10" y2="16.5"/><line x1="14" y1="11" x2="14" y2="16.5"/>'),
    "play": '<polygon points="6.5 4.2 19.5 12 6.5 19.8 6.5 4.2"/>',
    "pause": '<line x1="9" y1="5" x2="9" y2="19"/><line x1="15" y1="5" x2="15" y2="19"/>',
    "octagon": '<polygon points="7.86 3 16.14 3 21 7.86 21 16.14 16.14 21 7.86 21 3 16.14 3 7.86 7.86 3"/>',
    "eraser": ('<path d="M17.8 13.9L10.9 7a1.8 1.8 0 0 0-2.55 0L4 11.35a1.8 1.8 0 0 0 0 2.55l3.9 3.9h6.4l3.5-3.5a1.7 1.7 0 0 0 0-2.4z"/>'
               '<line x1="20.5" y1="17.8" x2="10" y2="17.8"/><line x1="8.7" y1="8.6" x2="14.5" y2="14.4"/>'),
    "arrow-up-right": '<line x1="7" y1="17" x2="17" y2="7"/><polyline points="8 7 17 7 17 16"/>',
    "copy": '<rect x="9" y="9" width="12" height="12" rx="2.2"/><path d="M5 15h-1a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "share": ('<path d="M4 12.5V19a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-6.5"/>'
              '<polyline points="16 6.5 12 2.5 8 6.5"/><line x1="12" y1="2.5" x2="12" y2="15.5"/>'),
    "sidebar": '<rect x="3" y="4.5" width="18" height="15" rx="2.6"/><line x1="14.6" y1="4.5" x2="14.6" y2="19.5"/>',
    "shield": '<path d="M12 21.5s7.8-3.9 7.8-9.7V5.4L12 2.5 4.2 5.4v6.4c0 5.8 7.8 9.7 7.8 9.7z"/>',
    "file": '<path d="M13.5 2.5H6.5a2 2 0 0 0-2 2v15a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V8.5z"/><polyline points="13.5 2.5 13.5 8.5 19.5 8.5"/>',
    "terminal": '<polyline points="4.5 17 10.5 11 4.5 5"/><line x1="12.5" y1="19" x2="20" y2="19"/>',
    "cpu": ('<rect x="5" y="5" width="14" height="14" rx="2.2"/><rect x="9.2" y="9.2" width="5.6" height="5.6"/>'
            '<line x1="9.5" y1="1.8" x2="9.5" y2="5"/><line x1="14.5" y1="1.8" x2="14.5" y2="5"/>'
            '<line x1="9.5" y1="19" x2="9.5" y2="22.2"/><line x1="14.5" y1="19" x2="14.5" y2="22.2"/>'
            '<line x1="1.8" y1="9.5" x2="5" y2="9.5"/><line x1="1.8" y1="14.5" x2="5" y2="14.5"/>'
            '<line x1="19" y1="9.5" x2="22.2" y2="9.5"/><line x1="19" y1="14.5" x2="22.2" y2="14.5"/>'),
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2.4"/><line x1="16" y1="2.5" x2="16" y2="6.5"/><line x1="8" y1="2.5" x2="8" y2="6.5"/><line x1="3" y1="10.2" x2="21" y2="10.2"/>',
    "activity": '<polyline points="22 12 18 12 15 20 9 4 6 12 2 12"/>',
    "inbox": ('<polyline points="21.5 12.5 16 12.5 14 15.5 10 15.5 8 12.5 2.5 12.5"/>'
              '<path d="M5.7 5.2L2.5 12.5V18a2 2 0 0 0 2 2h15a2 2 0 0 0 2-2v-5.5l-3.2-7.3A2 2 0 0 0 16.5 4h-9a2 2 0 0 0-1.8 1.2z"/>'),
    "folder": '<path d="M21 18.5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5.5a2 2 0 0 1 2-2h4.2l2 2.4H19a2 2 0 0 1 2 2z"/>',
    "lock": '<rect x="4.5" y="10.5" width="15" height="10.5" rx="2.2"/><path d="M8 10.5V7.2a4 4 0 0 1 8 0v3.3"/>',
    "link": '<path d="M10 13.5a4.5 4.5 0 0 0 6.4.4l3-3a4.5 4.5 0 0 0-6.4-6.4l-1.7 1.7"/><path d="M14 10.5a4.5 4.5 0 0 0-6.4-.4l-3 3a4.5 4.5 0 0 0 6.4 6.4l1.7-1.7"/>',
}

_SVG_TMPL = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
             'stroke="{color}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')

_pix_cache: dict = {}


def pixmap(name: str, size: int = 16, color: str = T.TEXT2, stroke: float = 1.8, dpr: float = 1.0) -> QPixmap:
    key = (name, size, color, stroke, round(dpr, 2))
    pm = _pix_cache.get(key)
    if pm is None:
        body = _ICON_PATHS.get(name, _ICON_PATHS["info"]).replace("@{c}", color)
        svg = _SVG_TMPL.format(color=color, w=stroke, body=body)
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        px = max(1, int(round(size * dpr)))
        pm = QPixmap(px, px)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        renderer.render(p, QRectF(0, 0, size, size))
        p.end()
        if len(_pix_cache) > 800:
            _pix_cache.clear()
        _pix_cache[key] = pm
    return pm


def icon(name: str, size: int = 16, color: str = T.TEXT2, stroke: float = 1.8,
         active_color: str = "#FFFFFF") -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, size, color, stroke), QIcon.Normal, QIcon.Off)
    ic.addPixmap(pixmap(name, size, active_color, stroke), QIcon.Active, QIcon.Off)
    ic.addPixmap(pixmap(name, size, active_color, stroke), QIcon.Selected, QIcon.Off)
    ic.addPixmap(pixmap(name, size, T.TEXT_DISABLED, stroke), QIcon.Disabled, QIcon.Off)
    return ic


_app_pix_cache: dict = {}


def app_pixmap(size: int, dpr: float = 1.0) -> QPixmap:
    key = (size, round(dpr, 2))
    pm = _app_pix_cache.get(key)
    if pm is not None:
        return pm
    pm = QPixmap(max(1, int(round(size * dpr))), max(1, int(round(size * dpr))))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    rect = QRectF(0, 0.02 * size, size, 0.96 * size)
    grad = QLinearGradient(0, 0, 0, size)
    grad.setColorAt(0.0, QColor("#3FA6FF"))
    grad.setColorAt(1.0, QColor("#0A56DE"))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawPath(T.rrect_path(rect, size * 0.235))
    hi = QLinearGradient(0, 0, 0, size * 0.5)
    hi.setColorAt(0.0, QColor(255, 255, 255, 70))
    hi.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(hi)
    p.drawPath(T.rrect_path(rect.adjusted(0.5, 0.5, -0.5, -0.5), size * 0.23))
    gsize = max(6, int(round(size * 0.54)))
    glyph = pixmap("smartphone", gsize, "#FFFFFF", 1.9, dpr)
    p.drawPixmap(QPointF((size - gsize) / 2.0, (size - gsize) / 2.0 - size * 0.01), glyph)
    dot = size * 0.19
    dx, dy = size * 0.655, size * 0.635
    p.setPen(QPen(QColor("#FFFFFF"), max(1.0, size * 0.045)))
    p.setBrush(QColor("#34C759"))
    p.drawEllipse(QRectF(dx, dy, dot, dot))
    p.end()
    _app_pix_cache[key] = pm
    return pm


def app_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        ic.addPixmap(app_pixmap(s, 1.0))
    return ic
