from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QVBoxLayout, QWidget

from .. import icons
from ...core import profile as P
from ...core import risk as R
from .. import theme as T
from ...core.adb import AppInfo
from .apps import AppDelegate, AppProxy, AppTableModel, AppTableView, BottomBar
from .common import PageHeader, StateOverlay
from ..widgets import PillButton

CATEGORIES = (
    ("disabled", "已停用"),
    ("enabled", "已启用"),
    ("third", "第三方"),
    ("system", "系统"),
    ("risky", "风险应用"),
    ("all", "全部"),
)
_KNOWN_STATES = ("loading", "no_device", "no_adb", "unauthorized", "offline", "error")


def _matches(app: AppInfo, key: str) -> bool:
    if key == "disabled":
        return not app.enabled
    if key == "enabled":
        return app.enabled
    if key == "third":
        return not app.system
    if key == "system":
        return app.system
    if key == "risky":
        return bool(app.risk_level)
    return True


def _live_counts(apps: list) -> dict:
    c = {"total": 0, "third": 0, "system": 0, "enabled": 0, "disabled": 0, "protected": 0, "risky": 0}
    for a in apps:
        c["total"] += 1
        c["system" if a.system else "third"] += 1
        c["enabled" if a.enabled else "disabled"] += 1
        lv = a.risk_level
        if lv == R.LEVEL_PROTECTED:
            c["protected"] += 1
        elif lv == R.LEVEL_RISKY:
            c["risky"] += 1
    return c


class SegmentedControl(QWidget):
    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(32)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self._items: list = []
        self._current = ""
        self._hover = -1

    def set_items(self, items: list, current: str = ""):
        self._items = list(items)
        if current:
            self._current = current
        self.update()

    def current(self) -> str:
        return self._current

    def _seg_width(self) -> float:
        return (self.width() - 6.0) / max(1, len(self._items))

    def _index_at(self, pos) -> int:
        if not self._items or not (0 <= pos.y() <= self.height()):
            return -1
        i = int((pos.x() - 3.0) // self._seg_width())
        return i if 0 <= i < len(self._items) else -1

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            i = self._index_at(e.position())
            if i >= 0 and self._items[i][0] != self._current:
                self._current = self._items[i][0]
                self.update()
                self.changed.emit(self._current)

    def mouseMoveEvent(self, e):
        i = self._index_at(e.position())
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, e):
        if self._hover != -1:
            self._hover = -1
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.GRAY_TINT))
        p.drawPath(T.rrect_path(QRectF(0, 0, w, h), 8))
        n = len(self._items)
        if n:
            sw = self._seg_width()
            for i, (key, label, count) in enumerate(self._items):
                r = QRectF(3 + i * sw, 3, sw, h - 6)
                active = key == self._current
                if active:
                    p.setPen(QPen(QColor(0, 0, 0, 20), 1))
                    p.setBrush(QColor("#FFFFFF"))
                    p.drawPath(T.rrect_path(r.adjusted(0.5, 0.5, -0.5, -0.5), 6.5))
                f = T.font(12, 600 if active else 500)
                p.setFont(f)
                p.setPen(QColor(T.TEXT if (active or i == self._hover) else T.TEXT2))
                text = f"{label} {count}" if count is not None else label
                p.drawText(r, Qt.AlignCenter, text)
        p.end()


class ProfileHero(QWidget):
    STATS = (
        ("total", "全部应用", T.TEXT),
        ("third", "第三方", T.TEXT),
        ("system", "系统", T.ACCENT_TEXT),
        ("enabled", "已启用", T.GREEN_TEXT),
        ("disabled", "已停用", T.ORANGE_TEXT),
        ("protected", "受保护", T.RED_TEXT),
        ("risky", "高风险", T.ORANGE_TEXT),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(112)
        self._device = None
        self._counts: dict = {}
        self._saved_at = ""
        self._dirty = False

    def set_data(self, device, counts: dict, saved_at: str = "", dirty: bool = False):
        self._device = device
        self._counts = counts or {}
        self._saved_at = saved_at or ""
        self._dirty = bool(dirty)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.PANEL))
        p.drawPath(T.rrect_path(QRectF(0, 0, w, h), 12))
        dpr = self.devicePixelRatioF() or 1.0
        d = self._device
        serial = getattr(d, "serial", "") if d is not None else ""
        p.drawPixmap(QPointF(18, 16), T.squircle_pixmap(serial or "device", 44, dpr))
        name = (d.display_name if d is not None else "") or "未连接设备"
        sub_bits = []
        if d is not None:
            if d.model and d.model.replace("_", " ").lower() not in name.lower():
                sub_bits.append(d.model.replace("_", " "))
            if d.brand:
                sub_bits.append(d.brand.title())
            if d.android:
                sub_bits.append(f"Android {d.android}")
            if d.sdk:
                sub_bits.append(f"SDK {d.sdk}")
            if d.serial:
                sub_bits.append(d.serial)
        sub = " · ".join(sub_bits) if sub_bits else "连接 Android 设备后可保存这台手机专属的配置档案"
        p.setFont(T.font(15, 600))
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(74, 16, w - 74 - 250, 22), Qt.AlignVCenter | Qt.AlignLeft,
                   T.elide(name, T.font(15, 600), w - 74 - 250))
        p.setFont(T.font(11.5, 400))
        p.setPen(QColor(T.TEXT2))
        p.drawText(QRectF(74, 38, w - 74 - 250, 18), Qt.AlignVCenter | Qt.AlignLeft,
                   T.elide(sub, T.font(11.5, 400), w - 74 - 250))
        if self._saved_at:
            text = ("档案已保存 · 当前有变化" if self._dirty else f"档案已保存 · {self._saved_at}")
            bg, fg, dot = (T.ORANGE_TINT, T.ORANGE_TEXT, T.ORANGE) if self._dirty else (T.GREEN_TINT, T.GREEN_TEXT, T.GREEN)
        else:
            text, bg, fg, dot = "尚未保存档案", T.GRAY_TINT, T.TEXT2, T.TEXT3
        f = T.font(11.5, 600)
        tw = QFontMetricsF(f).horizontalAdvance(text)
        pw = tw + 34
        pr = QRectF(w - pw - 18, 22, pw, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(bg))
        p.drawPath(T.rrect_path(pr, 12))
        p.setBrush(QColor(dot))
        p.drawEllipse(QPointF(pr.x() + 12, pr.center().y()), 3.2, 3.2)
        p.setFont(f)
        p.setPen(QColor(fg))
        p.drawText(pr.adjusted(20, 0, -6, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
        n = len(self.STATS)
        col_w = (w - 36.0) / n
        for i, (key, label, color) in enumerate(self.STATS):
            x = 18 + i * col_w
            val = self._counts.get(key, None)
            text_val = "—" if val is None else str(val)
            p.setFont(T.font(17, 700))
            p.setPen(QColor(color if val is not None else T.TEXT3))
            p.drawText(QRectF(x, 64, col_w - 8, 24), Qt.AlignVCenter | Qt.AlignLeft, text_val)
            p.setFont(T.font(11, 400))
            p.setPen(QColor(T.TEXT3))
            p.drawText(QRectF(x, 87, col_w - 8, 16), Qt.AlignVCenter | Qt.AlignLeft, label)
        p.end()


class _TableBox(QWidget):
    overlay: StateOverlay = None

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.overlay is not None:
            self.overlay.setGeometry(self.rect())


class ProfilePage(QWidget):
    saveRequested = Signal()
    exportRequested = Signal()
    importRequested = Signal()
    actionRequested = Signal(str, list)
    refreshRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._device = None
        self._online = False
        self._apps: list = []
        self._profile: dict = None
        self._category = "disabled"
        self._base_state = "loading"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.header = PageHeader(self, "设备档案", "这台手机专属的软件配置")
        self.btn_save = PillButton(self, "保存当前配置", "tint", height=30, icon_name="check", icon_size=13, pad_x=12)
        self.btn_export = PillButton(self, "导出禁用名单", "gray", height=30, icon_name="download", icon_size=13, pad_x=11)
        self.btn_import = PillButton(self, "导入名单并禁用", "gray", height=30, icon_name="folder", icon_size=13, pad_x=11)
        for w in (self.btn_save, self.btn_export, self.btn_import):
            self.header.add_right(w)
        lay.addWidget(self.header)

        body = QWidget(self)
        bl = QVBoxLayout(body)
        bl.setContentsMargins(20, 14, 20, 0)
        bl.setSpacing(12)
        self.hero = ProfileHero(body)
        bl.addWidget(self.hero)
        self.seg = SegmentedControl(body)
        bl.addWidget(self.seg)

        self.table_box = _TableBox(body)
        tl = QVBoxLayout(self.table_box)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        self.view = AppTableView(self.table_box)
        self.model = AppTableModel(self)
        self.proxy = AppProxy(self)
        self.proxy.setSourceModel(self.model)
        self.view.setModel(self.proxy)
        self.delegate = AppDelegate(self.view)
        self.view.setItemDelegate(self.delegate)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(0, Qt.AscendingOrder)
        hdr = self.view.header
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for col, width in ((1, 104), (2, 92), (3, 92)):
            hdr.setSectionResizeMode(col, QHeaderView.Fixed)
            hdr.resizeSection(col, width)
        self.view.selectionModel().selectionChanged.connect(self._on_selection_changed)
        tl.addWidget(self.view, 1)
        self.bottom = BottomBar(self.table_box)
        self.bottom.actionRequested.connect(lambda k: self.actionRequested.emit(k, self.selected_apps()))
        self.bottom.clearSelectionRequested.connect(self.clear_selection)
        tl.addWidget(self.bottom)
        self.overlay = StateOverlay(self.table_box)
        self.table_box.overlay = self.overlay
        self.overlay.actionClicked.connect(self.refreshRequested.emit)
        bl.addWidget(self.table_box, 1)
        lay.addWidget(body, 1)

        self.seg.changed.connect(self._on_category)
        self.btn_save.clicked.connect(self.saveRequested.emit)
        self.btn_export.clicked.connect(self.exportRequested.emit)
        self.btn_import.clicked.connect(self.importRequested.emit)
        self._sync_controls()

    def set_device(self, device, online: bool):
        self._device = device
        self._online = bool(online)

    def set_apps(self, apps: list, profile: dict = None, loading: bool = False, state: str = "normal"):
        self._apps = list(apps or [])
        self._profile = profile
        self._base_state = state if state in _KNOWN_STATES else "normal"
        counts = _live_counts(self._apps) if self._base_state == "normal" else {}
        saved_at = ""
        dirty = False
        if profile:
            saved_at = profile.get("saved_at", "")
            live = P.build_snapshot("", None, self._apps, saved_at=saved_at) if self._base_state == "normal" else None
            if live is not None:
                sg = profile.get("groups") or {}
                lgr = live["groups"]
                for key in ("disabled", "enabled", "third", "system", "protected", "risky"):
                    if set(sg.get(key) or []) != set(lgr.get(key) or []):
                        dirty = True
                        break
        self.hero.set_data(self._device, counts, saved_at, dirty)
        self._refresh_seg()
        self._apply_category()
        self._sync_controls(loading)

    def refresh(self):
        self._refresh_seg()
        self._apply_category()
        self._sync_controls()

    def _refresh_seg(self):
        counts = _live_counts(self._apps) if self._base_state == "normal" else {}
        items = []
        for key, label in CATEGORIES:
            if key == "risky":
                n = counts.get("protected", 0) + counts.get("risky", 0) if counts else None
            else:
                n = counts.get(key) if counts else None
            items.append((key, label, n))
        self.seg.set_items(items, self._category)

    def _sync_controls(self, loading: bool = False):
        has_device = self._online and self._device is not None
        ready = has_device and not loading and self._base_state == "normal"
        self.btn_save.setEnabled(ready and bool(self._apps))
        self.btn_export.setEnabled(ready and any(not a.enabled for a in self._apps))
        self.btn_import.setEnabled(ready and bool(self._apps))
        self.seg.setEnabled(self._base_state == "normal")
        if hasattr(self, "bottom"):
            self.bottom.set_selection(self.selected_apps() if ready else [])

    def _on_category(self, key: str):
        self._category = key
        self._apply_category()

    def _apply_category(self):
        if self._base_state != "normal":
            rows = []
        else:
            rows = [a for a in self._apps if _matches(a, self._category)]
        self.model.set_rows(rows)
        self._on_selection_changed()
        self._refresh_overlay()

    def _refresh_overlay(self):
        if self._base_state != "normal":
            self.overlay.show_state(self._base_state)
            return
        if self.model.rowCount() == 0:
            self.overlay.show_state("none")
        else:
            self.overlay.hide_state()

    def _on_selection_changed(self, *_):
        self.bottom.set_selection(self.selected_apps())

    def selected_apps(self) -> list:
        sm = self.view.selectionModel()
        if sm is None:
            return []
        rows = sorted({self.proxy.mapToSource(i).row() for i in sm.selectedRows()})
        return [self.model.app_at(r) for r in rows if 0 <= r < self.model.rowCount()]

    def clear_selection(self):
        self.view.clearSelection()

    def select_all(self):
        self.view.selectAll()

    def refresh_rows(self, pkgs):
        self.model.refresh_packages(pkgs)

    def apply_name(self, pkg: str):
        self.model.refresh_row(pkg)

    def apply_detail(self, pkg: str):
        self.model.refresh_row(pkg)

    def set_busy(self, busy: bool):
        self.bottom.set_busy(busy)
        if busy:
            for b in (self.btn_save, self.btn_export, self.btn_import):
                b.setEnabled(False)
