from __future__ import annotations

import struct

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter

ICON_SIZE = 144
ICON_MIN_FRESH = 120


def png_size(data: bytes) -> tuple:
    if not data or len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return 0, 0
    try:
        w, h = struct.unpack(">II", data[16:24])
    except struct.error:
        return 0, 0
    return int(w), int(h)


def _decode(data: bytes) -> QImage:
    if not data:
        return QImage()
    img = QImage()
    try:
        img.loadFromData(QByteArray(data))
    except Exception:  # noqa: BLE001
        return QImage()
    return img if not img.isNull() else QImage()


def _encode_png(img: QImage) -> bytes:
    if img.isNull():
        return b""
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def _square(img: QImage, size: int) -> QImage:
    if img.isNull():
        return QImage()
    if img.width() == size and img.height() == size:
        return img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    scaled = img.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    canvas = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    canvas.fill(Qt.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.drawImage((size - scaled.width()) // 2, (size - scaled.height()) // 2, scaled)
    p.end()
    return canvas


def normalize_png(data: bytes, size: int = ICON_SIZE) -> bytes:
    img = _decode(data)
    if img.isNull():
        return b""
    return _encode_png(_square(img, size))


def compose_adaptive(bg_bytes: bytes, bg_color, fg_bytes: bytes, size: int = ICON_SIZE) -> bytes:
    fg = _decode(fg_bytes)
    if fg.isNull():
        return b""
    bg = _decode(bg_bytes)
    canvas_size = max(192, fg.width(), fg.height(), bg.width() if not bg.isNull() else 0,
                      bg.height() if not bg.isNull() else 0)
    canvas = QImage(canvas_size, canvas_size, QImage.Format_ARGB32_Premultiplied)
    color = QColor.fromRgba(int(bg_color) & 0xFFFFFFFF) if bg_color is not None else QColor(0, 0, 0, 0)
    canvas.fill(color)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.setRenderHint(QPainter.Antialiasing, True)
    if not bg.isNull():
        p.drawImage(QRect(0, 0, canvas_size, canvas_size), bg)
    p.drawImage(QRect(0, 0, canvas_size, canvas_size), fg)
    p.end()
    margin = canvas_size // 6
    crop = canvas.copy(QRect(margin, margin, canvas_size - 2 * margin, canvas_size - 2 * margin))
    out = crop.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return _encode_png(out.convertToFormat(QImage.Format_ARGB32_Premultiplied))


def build_icon_png(info: dict, arsc_bytes: bytes, read_entry, size: int = ICON_SIZE) -> bytes:
    if not info:
        return b""
    if not info.get("icon") and not info.get("round_icon") and info.get("icon_path"):
        return normalize_png(read_entry(info["icon_path"]), size)
    res_id = info.get("icon") or info.get("round_icon") or 0
    if not res_id or not arsc_bytes:
        return b""
    from . import apkname

    table = apkname.ArscTable(arsc_bytes)
    if not table.valid:
        return b""
    plan = apkname.plan_icon(table, res_id)
    png = _render_plan(plan, table, read_entry, size)
    if png:
        return png
    if info.get("round_icon") and info.get("round_icon") != info.get("icon"):
        plan = apkname.plan_icon(table, info["round_icon"])
        return _render_plan(plan, table, read_entry, size)
    return b""


def _first_png(read_entry, paths: list, size: int) -> bytes:
    for path in paths or []:
        data = read_entry(path)
        if not data:
            continue
        png = normalize_png(data, size)
        if png:
            return png
    return b""


def _render_plan(plan: dict, table, read_entry, size: int, depth: int = 0) -> bytes:
    if not plan or depth > 2:
        return b""
    mode = plan.get("mode")
    if mode == "raster":
        return _first_png(read_entry, plan.get("paths") or [], size)
    if mode == "adaptive":
        bg = plan.get("bg") or {}
        fg = plan.get("fg") or {}
        fg_paths = fg.get("paths") or []
        if not fg_paths:
            return b""
        fg_bytes = b""
        for path in fg_paths:
            data = read_entry(path)
            if data and not _decode(data).isNull():
                fg_bytes = data
                break
        if not fg_bytes:
            return b""
        bg_bytes = b""
        for path in bg.get("paths") or []:
            data = read_entry(path)
            if data and not _decode(data).isNull():
                bg_bytes = data
                break
        bg_color = None
        if not bg_bytes:
            colors = bg.get("colors") or []
            if colors:
                bg_color = colors[0]
        return compose_adaptive(bg_bytes, bg_color, fg_bytes, size)
    if mode == "xml":
        from . import apkname
        for path in plan.get("paths") or []:
            xml = read_entry(path)
            if not xml:
                continue
            sub = apkname.parse_icon_xml(xml, table)
            png = _render_plan(sub, table, read_entry, size, depth + 1)
            if png:
                return png
    return b""
