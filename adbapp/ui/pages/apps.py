from __future__ import annotations

import re

from PySide6.QtCore import (QAbstractTableModel, QItemSelectionModel, QModelIndex, QPoint,
                            QPointF, QRect, QRectF, QSize, QSortFilterProxyModel, Qt, Signal)
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QScrollArea, QSizePolicy, QStyle, QStyledItemDelegate, QTableView,
                               QVBoxLayout, QWidget)

from .. import icons
from ...core import risk as R
from .. import theme as T
from ...core.adb import SCOPE_LABELS, AppInfo
from .common import PageHeader, StateOverlay
from ..widgets import (Badge, GroupCard, IconButton, InfoRow, PillButton, SearchField)

COLUMNS = ("应用", "版本", "类别", "状态")
AppRole = Qt.UserRole + 1
_RISK_RANK = {R.LEVEL_PROTECTED: 2, R.LEVEL_RISKY: 1, "": 0}


class AppTableModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[AppInfo] = []
        self._index: dict = {}

    def set_rows(self, rows: list[AppInfo]):
        self.beginResetModel()
        self._rows = list(rows)
        self._index = {app.package: i for i, app in enumerate(self._rows)}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLUMNS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        app = self._rows[index.row()]
        col = index.column()
        if role in (Qt.DisplayRole, Qt.AccessibleTextRole):
            if col == 0:
                return app.display_name
            if col == 1:
                return app.version_name or "—"
            if col == 2:
                return app.category
            return app.status
        if role == Qt.ToolTipRole:
            if col == 0:
                return f"{app.display_name}\n{app.package}" if app.name else app.package
            if col == 1:
                bits = []
                if app.version_name:
                    bits.append(f"版本名 {app.version_name}")
                if app.version_code:
                    bits.append(f"versionCode {app.version_code}")
                return " · ".join(bits) or "版本信息读取中"
            if col == 2:
                info = app.risk_info
                if info.level:
                    return f"{info.title}：{info.reason}"
                return ("系统" if app.system else "第三方") + f"应用\n{app.apk_path or '—'}"
            if col == 3:
                return "已启用" if app.enabled else "已停用（可通过下方「启用」恢复）"
            return None
        if role == AppRole:
            return app
        return None

    def app_at(self, row: int) -> AppInfo:
        return self._rows[row]

    def row_of(self, pkg: str) -> int:
        return self._index.get(pkg, -1)

    def refresh_row(self, pkg: str):
        row = self._index.get(pkg, -1)
        if row >= 0:
            self.dataChanged.emit(self.index(row, 0), self.index(row, len(COLUMNS) - 1))

    def refresh_packages(self, pkgs) -> None:
        rows = sorted({r for r in (self._index.get(p) for p in pkgs) if r is not None and r >= 0})
        if not rows:
            return
        start = prev = rows[0]
        last_col = len(COLUMNS) - 1
        for r in rows[1:]:
            if r - prev > 8:
                self.dataChanged.emit(self.index(start, 0), self.index(prev, last_col))
                start = r
            prev = r
        self.dataChanged.emit(self.index(start, 0), self.index(prev, last_col))


def _version_key(app: AppInfo):
    parts = tuple(int(n) for n in re.findall(r"\d+", app.version_name)) if app.version_name else ()
    return parts, app.version_code, app.package.lower()


class AppProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._tokens: list[str] = []
        self.setDynamicSortFilter(False)

    def tokens(self) -> list:
        return self._tokens

    def set_tokens(self, tokens: list):
        self._tokens = [t for t in tokens if t]
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row, source_parent):
        if not self._tokens:
            return True
        return self.sourceModel().app_at(source_row).matches(self._tokens)

    def lessThan(self, left, right):
        model = self.sourceModel()
        a = model.app_at(left.row())
        b = model.app_at(right.row())
        col = left.column()
        if col == 0:
            ka, kb = a.display_name.lower(), b.display_name.lower()
        elif col == 1:
            ka, kb = _version_key(a), _version_key(b)
        elif col == 2:
            ka = (_RISK_RANK.get(a.risk_level, 0), a.system, a.category)
            kb = (_RISK_RANK.get(b.risk_level, 0), b.system, b.category)
        else:
            ka, kb = (a.enabled, a.package.lower()), (b.enabled, b.package.lower())
        return ka < kb


class HeaderView(QHeaderView):
    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.setFixedHeight(T.HEADER_H)
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setSortIndicatorShown(False)
        self.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setCursor(Qt.PointingHandCursor)
        self._hover_col = -1
        self.setMouseTracking(True)

    def mouseMoveEvent(self, e):
        col = self.logicalIndexAt(e.position().toPoint())
        if col != self._hover_col:
            self._hover_col = col
            self.viewport().update()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        if self._hover_col != -1:
            self._hover_col = -1
            self.viewport().update()
        super().leaveEvent(e)

    def paintSection(self, painter, rect, logicalIndex):
        if not rect.isValid() or logicalIndex < 0 or logicalIndex >= len(COLUMNS):
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        f = T.font(12, 600)
        painter.setFont(f)
        x = rect.x() + (54 if logicalIndex == 0 else 12)
        label = COLUMNS[logicalIndex]
        hover = logicalIndex == self._hover_col
        painter.setPen(QColor(T.TEXT if hover else T.TEXT2))
        painter.drawText(QRectF(x, rect.y(), rect.width() - 16, rect.height()),
                         Qt.AlignVCenter | Qt.AlignLeft, label)
        if self.sortIndicatorSection() == logicalIndex:
            up = self.sortIndicatorOrder() == Qt.AscendingOrder
            pm = icons.pixmap("chevron-up" if up else "chevron-down", 10, T.ACCENT, 2.6,
                              self.devicePixelRatioF())
            tw = T.text_width(label, f)
            painter.drawPixmap(QPointF(x + tw + 3, rect.y() + (rect.height() - 10) / 2.0), pm)
        painter.restore()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.fillRect(0, self.height() - 1, self.width(), 1, QColor(T.SEP))
        p.end()


class AppDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self._view = view

    def sizeHint(self, option, index):
        return QSize(60, T.ROW_H)

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        view = self._view
        app: AppInfo = index.data(AppRole)
        if app is None:
            painter.restore()
            return
        rect = option.rect
        col = index.column()
        row = index.row()
        dpr = painter.device().devicePixelRatioF()
        full = QRect(0, rect.y(), view.viewport().width(), rect.height())
        row_selected = bool(option.state & QStyle.State_Selected)
        row_hovered = (not row_selected) and (row == getattr(view, "hover_row", -1))

        if col == 0 and not row_selected and not row_hovered:
            painter.setPen(QPen(QColor(T.SEP_SOFT), 1))
            painter.drawLine(QPointF(full.x() + 54, full.bottom() + 0.5),
                             QPointF(full.right() - 10, full.bottom() + 0.5))

        primary = QColor("#FFFFFF") if row_selected else QColor(T.TEXT)
        secondary = QColor(255, 255, 255, 216) if row_selected else QColor(T.TEXT2)
        tertiary = QColor(255, 255, 255, 160) if row_selected else QColor(T.TEXT3)

        cy = rect.center().y()
        if col == 0:
            pm = T.icon_pixmap(app.package, 34, dpr, app.icon_bytes)
            painter.drawPixmap(QPointF(rect.x() + 12, cy - 17 + 0.5), pm)
            tx = rect.x() + 54
            avail = rect.x() + rect.width() - tx - 10
            has_name = bool(app.name)
            title = app.display_name
            sub = app.package if has_name else ("正在读取软件名…" if app.name_pending else "")
            f1 = T.font(13, 600 if has_name else 500)
            if sub:
                painter.setFont(f1)
                painter.setPen(primary)
                painter.drawText(QRectF(tx, rect.y() + 6, avail, 21),
                                 Qt.AlignVCenter | Qt.AlignLeft, T.elide(title, f1, avail))
                f2 = T.font(11, 400)
                painter.setFont(f2)
                painter.setPen(tertiary if not has_name else secondary)
                painter.drawText(QRectF(tx, rect.y() + 26, avail, 18),
                                 Qt.AlignVCenter | Qt.AlignLeft, T.elide(sub, f2, avail))
            else:
                painter.setFont(f1)
                painter.setPen(primary)
                painter.drawText(QRectF(tx, rect.y(), avail, rect.height()),
                                 Qt.AlignVCenter | Qt.AlignLeft, T.elide(title, f1, avail))
        elif col == 1:
            f = T.font(12.5, 400)
            painter.setFont(f)
            avail = rect.width() - 20
            text = app.version_name
            if text:
                painter.setPen(secondary)
            else:
                text = "—"
                painter.setPen(tertiary)
            painter.drawText(QRectF(rect.x() + 12, rect.y(), avail, rect.height()),
                             Qt.AlignVCenter | Qt.AlignLeft, T.elide(text, f, avail))
        elif col == 2:
            lvl = app.risk_level
            f = T.font(12.5, 600 if lvl else 400)
            painter.setFont(f)
            if row_selected:
                color = secondary
            elif lvl == R.LEVEL_PROTECTED:
                color = QColor(T.RED_TEXT)
            elif lvl == R.LEVEL_RISKY:
                color = QColor(T.ORANGE_TEXT)
            elif app.system:
                color = QColor(T.ACCENT_TEXT)
            else:
                color = QColor(T.TEXT2)
            painter.setPen(color)
            painter.drawText(QRectF(rect.x() + 12, rect.y(), rect.width() - 16, rect.height()),
                             Qt.AlignVCenter | Qt.AlignLeft, app.category)
        elif col == 3:
            pw, ph = 56, 22
            pr = QRectF(rect.x() + 12, cy - ph / 2.0 + 0.5, pw, ph)
            if row_selected:
                bg, fg = QColor(255, 255, 255, 50), QColor("#FFFFFF")
            elif app.enabled:
                bg, fg = QColor(T.GREEN_TINT), QColor(T.GREEN_TEXT)
            else:
                bg, fg = QColor(T.ORANGE_TINT), QColor(T.ORANGE_TEXT)
            painter.setPen(Qt.NoPen)
            painter.setBrush(bg)
            painter.drawPath(T.rrect_path(pr, ph / 2.0))
            painter.setFont(T.font(11, 600))
            painter.setPen(fg)
            painter.drawText(pr, Qt.AlignCenter, app.status)
        painter.restore()


class AppTableView(QTableView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.hover_row = -1
        self.header = HeaderView(self)
        self.setHorizontalHeader(self.header)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(T.ROW_H)
        self.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.setShowGrid(False)
        self.setFrameShape(QFrame.NoFrame)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setStyleSheet("QTableView { background: transparent; border: none; outline: 0; }")

    def paintEvent(self, e):
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.viewport().width()
        sm = self.selectionModel()
        selected_rows = set()
        if sm is not None:
            for idx in sm.selectedRows():
                selected_rows.add(idx.row())
        if self.hover_row >= 0 and self.hover_row not in selected_rows:
            y = self.rowViewportPosition(self.hover_row)
            if y > -10000:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.ROW_HOVER))
                p.drawPath(T.rrect_path(QRectF(6, y + 1, w - 12, self.rowHeight(self.hover_row) - 2), 8))
        if selected_rows:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT))
            for r in sorted(selected_rows):
                y = self.rowViewportPosition(r)
                if y > -10000:
                    p.drawPath(T.rrect_path(QRectF(6, y + 1, w - 12, self.rowHeight(r) - 2), 8))
        p.end()
        super().paintEvent(e)

    def mouseMoveEvent(self, e):
        idx = self.indexAt(e.position().toPoint())
        row = idx.row() if idx.isValid() else -1
        if row != self.hover_row:
            old = self.hover_row
            self.hover_row = row
            self._update_row(old)
            self._update_row(row)
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        if self.hover_row != -1:
            old = self.hover_row
            self.hover_row = -1
            self._update_row(old)
        super().leaveEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_A and (e.modifiers() & Qt.ControlModifier):
            self.selectAll()
            return
        super().keyPressEvent(e)

    def _update_row(self, row: int):
        if row < 0:
            return
        y = self.rowViewportPosition(row)
        if y > -10000:
            self.viewport().update(QRect(0, max(0, y - 1), self.viewport().width(),
                                         self.rowHeight(row) + 2))


_INSTALLER_NAMES = {
    "com.android.vending": "Google Play",
    "com.huawei.appmarket": "华为应用市场",
    "com.hihonor.appmarket": "荣耀应用市场",
    "com.xiaomi.market": "小米应用商店",
    "com.heytap.market": "OPPO 软件商店",
    "com.oppo.market": "OPPO 软件商店",
    "com.bbk.appstore": "vivo 应用商店",
    "com.tencent.android.qqdownloader": "应用宝",
}


def _installer_display(detail) -> str:
    if not detail or not detail.installer:
        return "本地安装 / 未知"
    return _INSTALLER_NAMES.get(detail.installer, detail.installer)


def _short_time(value: str) -> str:
    if not value or value.startswith("1970-01-01"):
        return "—"
    return value[:16]


class InspectorPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(T.INSPECTOR_W)
        self._mode = "empty"
        self._app = None
        self._loading = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._scroll.viewport().setAutoFillBackground(False)
        self._body = QWidget()
        self._body.setStyleSheet("background: transparent;")
        self._bl = QVBoxLayout(self._body)
        self._bl.setContentsMargins(16, 14, 13, 16)
        self._bl.setSpacing(10)
        self._scroll.setWidget(self._body)
        outer.addWidget(self._scroll)
        self.show_empty()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.PANEL))
        p.fillRect(0, 0, 1, self.height(), QColor(T.SEP))
        p.end()

    def _clear(self):
        while self._bl.count():
            item = self._bl.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _circle_icon(self, icon_name, size, bg, fg, icon_size) -> QPixmap:
        dpr = self.devicePixelRatioF() or 1.0
        pm = QPixmap(int(round(size * dpr)), int(round(size * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(bg))
        p.drawEllipse(QRectF(0, 0, size, size))
        g = icons.pixmap(icon_name, icon_size, fg, 1.7, dpr)
        p.drawPixmap(QPointF((size - icon_size) / 2.0, (size - icon_size) / 2.0), g)
        p.end()
        return pm

    def _section(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setFont(T.font(11.5, 600))
        lbl.setStyleSheet(f"color: {T.TEXT3}; margin-left: 4px; margin-top: 2px; background: transparent;")
        return lbl

    def show_empty(self):
        self._mode = "empty"
        self._app = None
        self._clear()
        self._bl.setSpacing(8)
        self._bl.addStretch(3)
        ic = QLabel()
        ic.setAlignment(Qt.AlignCenter)
        ic.setPixmap(self._circle_icon("sidebar", 64, "#ECECF0", T.TEXT3, 26))
        self._bl.addWidget(ic)
        title = QLabel("未选择应用")
        title.setAlignment(Qt.AlignCenter)
        title.setFont(T.font(13.5, 600))
        title.setStyleSheet(f"color: {T.TEXT2}; margin-top: 6px;")
        self._bl.addWidget(title)
        desc = QLabel("在列表中选择一个应用\n查看版本、安装与路径信息")
        desc.setAlignment(Qt.AlignCenter)
        desc.setFont(T.font(12, 400))
        desc.setStyleSheet(f"color: {T.TEXT3}; line-height: 18px;")
        self._bl.addWidget(desc)
        self._bl.addStretch(4)
        self._scroll.verticalScrollBar().setValue(0)
        self.update()

    def show_app(self, app: AppInfo, loading: bool = False):
        self._mode = "app"
        self._app = app
        self._loading = loading
        self._clear()
        self._bl.setSpacing(10)
        dpr = self.devicePixelRatioF() or 1.0
        d = app.detail

        head = QWidget()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 2)
        hl.setSpacing(12)
        ic = QLabel()
        ic.setFixedSize(58, 58)
        ic.setPixmap(T.icon_pixmap(app.package, 58, dpr, app.icon_bytes))
        hl.addWidget(ic, 0, Qt.AlignTop)
        right = QVBoxLayout()
        right.setSpacing(7)
        info = app.risk_info
        name = QLabel(app.display_name.replace(".", ".\u200b"))
        name.setWordWrap(True)
        name.setFont(T.font(14, 600))
        name.setStyleSheet(f"color: {T.TEXT};")
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        name.setMinimumWidth(0)
        name.setTextInteractionFlags(Qt.TextSelectableByMouse)
        right.addWidget(name)
        if app.name:
            sub = QLabel(app.package.replace(".", ".\u200b"))
            sub.setWordWrap(True)
            sub.setFont(T.font(11, 400, mono=True))
            sub.setStyleSheet(f"color: {T.TEXT2};")
            sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            sub.setMinimumWidth(0)
            sub.setTextInteractionFlags(Qt.TextSelectableByMouse)
            right.addWidget(sub)
        badges = QHBoxLayout()
        badges.setSpacing(6)
        if app.enabled:
            badges.addWidget(Badge(self, "已启用", T.GREEN_TEXT, T.GREEN_TINT, dot=T.GREEN))
        else:
            badges.addWidget(Badge(self, "已停用", T.ORANGE_TEXT, T.ORANGE_TINT, dot=T.ORANGE))
        if info.level == R.LEVEL_PROTECTED:
            badges.addWidget(Badge(self, "受保护", T.RED_TEXT, T.RED_TINT, dot=T.RED))
        elif info.level == R.LEVEL_RISKY:
            badges.addWidget(Badge(self, "高风险", T.ORANGE_TEXT, T.ORANGE_TINT, dot=T.ORANGE))
        elif app.system:
            badges.addWidget(Badge(self, "系统应用", T.ACCENT_TEXT, T.ACCENT_TINT, dot=T.ACCENT))
        else:
            badges.addWidget(Badge(self, "第三方应用", T.TEXT2, "#EAEAEE", dot=T.TEXT3))
        badges.addStretch(1)
        right.addLayout(badges)
        right.addStretch(1)
        hl.addLayout(right, 1)
        self._bl.addWidget(head)

        if info.level:
            protected = info.level == R.LEVEL_PROTECTED
            fg = T.RED_TEXT if protected else T.ORANGE_TEXT
            bg = T.RED_TINT if protected else T.ORANGE_TINT
            tail = "已禁止停用、卸载与清除数据。" if protected else "停用后可能影响系统功能，请谨慎操作。"
            tip = QLabel(f"<b>{info.title}</b>　{info.reason}。{tail}")
            tip.setWordWrap(True)
            tip.setFont(T.font(12, 400))
            tip.setTextInteractionFlags(Qt.TextSelectableByMouse)
            tip.setStyleSheet(f"color: {fg}; background: {bg}; border-radius: 8px; padding: 8px 10px;")
            self._bl.addWidget(tip)

        self._bl.addWidget(self._section("版本"))
        ver = d.version_name if d and d.version_name else ("读取中…" if loading else "—")
        vc = str(app.version_code) if app.version_code else ("—")
        tsdk = str(d.target_sdk) if d and d.target_sdk else "—"
        msdk = str(d.min_sdk) if d and d.min_sdk else "—"
        card = GroupCard(self)
        rows = [("版本名称", ver), ("版本号 versionCode", vc),
                ("目标 SDK targetSdk", tsdk), ("最低 SDK minSdk", msdk)]
        for i, (k, v) in enumerate(rows):
            card.add(InfoRow(card, k, v, show_sep=(i < len(rows) - 1)))
        self._bl.addWidget(card)

        self._bl.addWidget(self._section("应用信息"))
        card2 = GroupCard(self)
        rows2 = [
            ("CPU 架构", d.abi if d and d.abi else "—"),
            ("签名方案", f"v{d.signing}" if d and d.signing else "—"),
            ("安装来源", _installer_display(d)),
            ("首次安装", _short_time(d.first_install) if d else "—"),
            ("最近更新", _short_time(d.last_update) if d else "—"),
            ("请求权限", f"{d.perm_count} 项" if d and d.perm_count else "—"),
        ]
        for i, (k, v) in enumerate(rows2):
            card2.add(InfoRow(card2, k, v, show_sep=(i < len(rows2) - 1)))
        self._bl.addWidget(card2)

        self._bl.addWidget(self._section("位置"))
        card3 = GroupCard(self)
        body = card3.body()
        for idx, (label, value) in enumerate((
            ("APK 路径", app.apk_path or "—"),
            ("代码目录", d.code_path if d and d.code_path else "—"),
        )):
            if idx > 0:
                sep = QWidget()
                sep.setFixedHeight(1)
                sep.setStyleSheet(f"background: {T.SEP_SOFT};")
                body.addSpacing(6)
                body.addWidget(sep)
                body.addSpacing(6)
            cap = QLabel(label)
            cap.setFont(T.font(11.5, 500))
            cap.setStyleSheet(f"color: {T.TEXT2};")
            val = QLabel(value)
            val.setFont(T.font(11.5, 400, mono=True))
            val.setStyleSheet(f"color: {T.TEXT};")
            val.setWordWrap(True)
            val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            val.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
            val.setMinimumWidth(0)
            body.addWidget(cap)
            body.addSpacing(2)
            body.addWidget(val)
        body.addSpacing(4)
        self._bl.addWidget(card3)
        self._bl.addStretch(1)
        self._scroll.verticalScrollBar().setValue(0)
        self.update()

    def show_multi(self, apps: list):
        self._mode = "multi"
        self._app = None
        self._clear()
        self._bl.setSpacing(10)
        self._bl.addSpacing(8)
        dpr = self.devicePixelRatioF() or 1.0
        stack = QPixmap(int(round(84 * dpr)), int(round(48 * dpr)))
        stack.setDevicePixelRatio(dpr)
        stack.fill(Qt.transparent)
        p = QPainter(stack)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        for i, app in enumerate(apps[:3]):
            p.drawPixmap(QPointF(i * 18, 0), T.icon_pixmap(app.package, 48, dpr, app.icon_bytes))
        p.end()
        ic = QLabel()
        ic.setAlignment(Qt.AlignCenter)
        ic.setPixmap(stack)
        self._bl.addWidget(ic)
        title = QLabel(f"已选择 {len(apps)} 个应用")
        title.setAlignment(Qt.AlignCenter)
        title.setFont(T.font(14, 600))
        title.setStyleSheet(f"color: {T.TEXT};")
        self._bl.addWidget(title)
        desc = QLabel("可在下方操作栏批量启用、停用或卸载")
        desc.setAlignment(Qt.AlignCenter)
        desc.setWordWrap(True)
        desc.setFont(T.font(12, 400))
        desc.setStyleSheet(f"color: {T.TEXT3};")
        self._bl.addWidget(desc)
        self._bl.addSpacing(4)
        card = GroupCard(self)
        for i, app in enumerate(apps[:7]):
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(6)
            pkg = QLabel(app.package)
            pkg.setFont(T.font(11.5, 400, mono=True))
            pkg.setStyleSheet(f"color: {T.TEXT};")
            pkg.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            pkg.setMinimumWidth(0)
            rl.addWidget(pkg, 1)
            st = QLabel(app.status)
            st.setFont(T.font(11, 500))
            st.setStyleSheet(f"color: {T.GREEN_TEXT if app.enabled else T.ORANGE_TEXT};")
            rl.addWidget(st, 0, Qt.AlignRight)
            card.body().addWidget(row)
            card.body().addSpacing(3)
            if i < min(len(apps), 7) - 1:
                card.body().addSpacing(4)
        self._bl.addWidget(card)
        if len(apps) > 7:
            more = QLabel(f"… 以及其余 {len(apps) - 7} 个应用")
            more.setAlignment(Qt.AlignCenter)
            more.setFont(T.font(12, 400))
            more.setStyleSheet(f"color: {T.TEXT3};")
            self._bl.addWidget(more)
        self._bl.addStretch(1)
        self._scroll.verticalScrollBar().setValue(0)
        self.update()

    def mode(self) -> str:
        return self._mode

    def current_package(self) -> str:
        return self._app.package if self._app is not None else ""


class BottomBar(QWidget):
    actionRequested = Signal(str)
    clearSelectionRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(T.ACTIONBAR_H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 0, 14, 0)
        lay.setSpacing(8)
        self.info = QLabel("未选择应用", self)
        self.info.setFont(T.font(13, 500))
        self.info.setStyleSheet(f"color: {T.TEXT3};")
        self.clear_btn = PillButton(self, "取消选择", "link", height=26, pad_x=4, font_px=13)
        self.clear_btn.clicked.connect(self.clearSelectionRequested.emit)
        self.clear_btn.hide()
        lay.addWidget(self.info)
        lay.addWidget(self.clear_btn)
        lay.addStretch(1)
        self.btn_enable = PillButton(self, "启用", "green", height=28, icon_name="play", icon_size=13, pad_x=12)
        self.btn_disable = PillButton(self, "停用", "orange", height=28, icon_name="pause", icon_size=13, pad_x=12)
        self.btn_uninstall = PillButton(self, "卸载", "red", height=28, icon_name="trash", icon_size=13, pad_x=12)
        self.btn_more = PillButton(self, "更多", "gray", height=28, icon_name="ellipsis", icon_size=14, pad_x=12)
        self.btn_enable.clicked.connect(lambda: self.actionRequested.emit("enable"))
        self.btn_disable.clicked.connect(lambda: self.actionRequested.emit("disable"))
        self.btn_uninstall.clicked.connect(lambda: self.actionRequested.emit("uninstall"))
        self.btn_more.clicked.connect(lambda: self.actionRequested.emit("more"))
        for btn in (self.btn_enable, self.btn_disable, self.btn_uninstall, self.btn_more):
            lay.addWidget(btn, 0, Qt.AlignVCenter)
        self.set_selection([])

    def set_selection(self, apps: list):
        self._last_apps = list(apps)
        n = len(apps)
        if n == 0:
            self.info.setText("未选择应用")
            self.info.setStyleSheet(f"color: {T.TEXT3};")
            self.clear_btn.hide()
        else:
            self.info.setText(f"已选择 {n} 个应用")
            self.info.setStyleSheet(f"color: {T.TEXT2};")
            self.clear_btn.show()
        protected = sum(1 for a in apps if a.risk_info.is_protected)
        has_enabled = any(a.enabled and not a.risk_info.is_protected for a in apps)
        has_disabled = any(not a.enabled for a in apps)
        self.btn_enable.setEnabled(n > 0 and has_disabled)
        self.btn_disable.setEnabled(n > 0 and has_enabled)
        self.btn_uninstall.setEnabled(n > 0 and protected < n)
        self.btn_more.setEnabled(True)

    def set_busy(self, busy: bool):
        if busy:
            for btn in (self.btn_enable, self.btn_disable, self.btn_uninstall, self.btn_more):
                btn.setEnabled(False)
                btn.repaint()
        else:
            self.set_selection(getattr(self, "_last_apps", []))

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.CONTENT))
        p.fillRect(0, 0, self.width(), 1, QColor(T.SEP))
        p.end()


class _TableBox(QWidget):
    overlay: StateOverlay = None

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.overlay is not None:
            self.overlay.setGeometry(self.rect())


class AppsPage(QWidget):
    actionRequested = Signal(str, list)
    requestRefresh = Signal()
    menuRequested = Signal(str, object)
    inspectorToggled = Signal(bool)
    selectionChanged = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scope = "third"
        self._base_state = "normal"
        self._loading_pkgs: set = set()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.header = PageHeader(self, SCOPE_LABELS["third"], "")
        self.search = SearchField(self, "搜索应用", width=226, height=30)
        self.btn_refresh = IconButton(self, "refresh", "刷新列表  (Ctrl+R)")
        self.btn_more = IconButton(self, "ellipsis-circle", "更多操作")
        self.btn_inspector = IconButton(self, "sidebar", "显示 / 隐藏详细信息  (Ctrl+I)", checkable=True)
        for w in (self.search, self.btn_refresh, self.btn_more, self.btn_inspector):
            self.header.add_right(w)
        lay.addWidget(self.header)

        self.body = QWidget(self)
        bl = QHBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        self.table_box = _TableBox(self.body)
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
        self._setup_columns()
        self.view.selectionModel().selectionChanged.connect(self._on_selection_changed)
        self.view.customContextMenuRequested.connect(self._on_context_menu)
        tl.addWidget(self.view, 1)
        self.bottom = BottomBar(self.table_box)
        self.bottom.actionRequested.connect(lambda k: self.actionRequested.emit(k, self.selected_apps()))
        self.bottom.clearSelectionRequested.connect(self.clear_selection)
        tl.addWidget(self.bottom)
        self.overlay = StateOverlay(self.table_box)
        self.table_box.overlay = self.overlay
        self.overlay.actionClicked.connect(self._on_overlay_action)
        bl.addWidget(self.table_box, 1)
        self.inspector = InspectorPanel(self.body)
        bl.addWidget(self.inspector)
        lay.addWidget(self.body, 1)

        self.search.textChanged.connect(self._on_search)
        self.btn_refresh.clicked.connect(self.requestRefresh.emit)
        self.btn_more.clicked.connect(self._on_more_clicked)
        self.btn_inspector.toggled.connect(self._on_inspector_toggled)
        self.overlay.show_state("loading")

    def _setup_columns(self):
        hdr = self.view.header
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for col, width in ((1, 104), (2, 92), (3, 92)):
            hdr.setSectionResizeMode(col, QHeaderView.Fixed)
            hdr.resizeSection(col, width)
        self.view.setColumnWidth(0, 360)

    def set_scope(self, scope: str):
        self._scope = scope
        self._update_subtitle()

    def _update_subtitle(self):
        total = self.model.rowCount()
        shown = self.proxy.rowCount()
        tokens = bool(self.proxy.tokens())
        if self._base_state != "normal":
            sub = ""
        elif total == 0:
            sub = "0 个应用"
        elif tokens:
            sub = f"{shown} / {total} 个应用"
        else:
            sub = f"{total} 个应用"
        self.header.set_title(SCOPE_LABELS.get(self._scope, "应用"), sub)

    def set_rows(self, rows: list):
        self.model.set_rows(rows)
        self._update_subtitle()
        self._refresh_overlay()
        self._on_selection_changed()

    def refresh_all(self):
        n = self.model.rowCount()
        if n:
            self.model.dataChanged.emit(self.model.index(0, 0),
                                        self.model.index(n - 1, len(COLUMNS) - 1))
        self._update_subtitle()
        self._refresh_overlay()
        self._update_inspector()

    def set_loading(self, on: bool):
        self.header.set_loading(on)
        self.btn_refresh.set_busy(on)

    def set_state(self, state: str, desc: str = ""):
        self._base_state = state
        if state == "normal":
            self._refresh_overlay()
        else:
            self.overlay.show_state(state, desc)
        self._update_subtitle()

    def _refresh_overlay(self):
        if self._base_state != "normal":
            self.overlay.show_state(self._base_state)
            return
        if self.proxy.rowCount() == 0:
            if self.proxy.tokens():
                self.overlay.show_state("empty")
            else:
                self.overlay.show_state("none")
        else:
            self.overlay.hide_state()

    def _on_overlay_action(self):
        state = self.overlay.state()
        if state == "empty":
            self.clear_search()
        else:
            self.requestRefresh.emit()

    def _on_search(self, text: str):
        self.proxy.set_tokens(text.lower().split())
        self._update_subtitle()
        if self._base_state == "normal":
            self._refresh_overlay()

    def clear_search(self):
        self.search.clear()

    def focus_search(self):
        if self.search.isVisible():
            self.search.focus()

    def selected_apps(self) -> list:
        sm = self.view.selectionModel()
        if sm is None:
            return []
        rows = sorted({self.proxy.mapToSource(i).row() for i in sm.selectedRows()})
        return [self.model.app_at(r) for r in rows if 0 <= r < self.model.rowCount()]

    def select_all(self):
        self.view.selectAll()

    def clear_selection(self):
        self.view.clearSelection()

    def _on_selection_changed(self, *_):
        apps = self.selected_apps()
        self.bottom.set_selection(apps)
        self._update_inspector(apps)
        self.selectionChanged.emit(apps)

    def _update_inspector(self, apps=None):
        if apps is None:
            apps = self.selected_apps()
        if not self.inspector.isVisible():
            return
        if len(apps) == 0:
            self.inspector.show_empty()
        elif len(apps) == 1:
            app = apps[0]
            loading = app.detail is None and app.package in self._loading_pkgs
            self.inspector.show_app(app, loading=loading)
        else:
            self.inspector.show_multi(apps)

    def set_detail_loading(self, pkg: str, on: bool):
        if on:
            self._loading_pkgs.add(pkg)
        else:
            self._loading_pkgs.discard(pkg)
        if self.inspector.mode() == "app" and self.inspector.current_package() == pkg:
            apps = self.selected_apps()
            if len(apps) == 1 and apps[0].package == pkg:
                self.inspector.show_app(apps[0], loading=(apps[0].detail is None and on))

    def apply_detail(self, pkg: str):
        self.model.refresh_row(pkg)
        if self.inspector.mode() == "app" and self.inspector.current_package() == pkg:
            apps = self.selected_apps()
            if len(apps) == 1 and apps[0].package == pkg:
                self.inspector.show_app(apps[0], loading=False)

    def refresh_rows(self, pkgs):
        dirty = set(pkgs)
        if not dirty:
            return
        self.model.refresh_packages(dirty)
        if self.inspector.isVisible() and self.inspector.mode() == "app":
            if self.inspector.current_package() in dirty:
                self._update_inspector()

    def apply_name(self, pkg: str):
        self.refresh_rows([pkg])

    def visible_packages(self) -> list:
        m = self.view.model()
        if m is None:
            return []
        out = []
        for r in range(m.rowCount()):
            src = self.proxy.mapToSource(m.index(r, 0)).row()
            if 0 <= src < self.model.rowCount():
                out.append(self.model.app_at(src).package)
        return out

    def set_inspector_visible(self, on: bool):
        self.btn_inspector.blockSignals(True)
        self.btn_inspector.setChecked(bool(on))
        self.btn_inspector.blockSignals(False)
        self.inspector.setVisible(bool(on))
        if on:
            self._update_inspector()

    def _on_inspector_toggled(self, on: bool):
        self.inspector.setVisible(bool(on))
        if on:
            self._update_inspector()
        self.inspectorToggled.emit(bool(on))

    def _on_more_clicked(self):
        pos = self.btn_more.mapToGlobal(QPoint(self.btn_more.width() - 190, self.btn_more.height() + 6))
        self.menuRequested.emit("more", pos)

    def _on_context_menu(self, pos):
        idx = self.view.indexAt(pos)
        if idx.isValid():
            sm = self.view.selectionModel()
            if not sm.isSelected(idx):
                sm.setCurrentIndex(idx, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
            self.menuRequested.emit("row", self.view.viewport().mapToGlobal(pos))
        else:
            self.menuRequested.emit("background", self.view.viewport().mapToGlobal(pos))
