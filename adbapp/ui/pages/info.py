from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from .. import icons
from .. import theme as T
from .common import PageHeader, StateOverlay
from ..widgets import PillButton, SearchField


class InfoHero(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(158)
        self._kind = "device"
        self._info: dict = {}
        self._device = None
        self._cached = False

    def set_data(self, kind: str, info: dict, device=None, cached: bool = False):
        self._kind = kind
        self._info = info or {}
        self._device = device
        self._cached = bool(cached)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        card = QRectF(0.5, 0.5, w - 1, h - 1)
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, QColor("#EEF6FF"))
        grad.setColorAt(0.55, QColor("#F5F8FD"))
        grad.setColorAt(1.0, QColor("#F3F4F8"))
        p.setPen(QPen(QColor("#DCE7F7"), 1))
        p.setBrush(grad)
        p.drawPath(T.rrect_path(card, 14))
        info = self._info
        device = self._device
        name = info.get("name") or ""
        model = info.get("model") or ""
        if not name and device is not None:
            name = getattr(device, "display_name", "") or ""
            model = (getattr(device, "model", "") or "").replace("_", " ")
        if not name:
            name = "未连接设备"
        subtitle = info.get("subtitle") or ""
        if not subtitle and device is not None:
            bits = [getattr(device, "brand", "").title(), model, getattr(device, "serial", "")]
            subtitle = " · ".join(x for x in bits if x)
        dpr = self.devicePixelRatioF() or 1.0
        ax, ay, asz = 20, 18, 54
        if self._kind == "device":
            p.drawPixmap(QPointF(ax, ay), T.squircle_pixmap(info.get("serial") or getattr(device, "serial", "") or "device", asz, dpr))
        else:
            r = QRectF(ax, ay, asz, asz)
            g2 = QLinearGradient(r.topLeft(), r.bottomRight())
            g2.setColorAt(0.0, QColor("#4CA8FF"))
            g2.setColorAt(1.0, QColor("#0A66E8"))
            p.setPen(Qt.NoPen)
            p.setBrush(g2)
            p.drawPath(T.rrect_path(r, 13))
            pm = icons.pixmap("gear", 28, "#FFFFFF", 1.8, dpr)
            p.drawPixmap(QPointF(ax + (asz - 28) / 2.0, ay + (asz - 28) / 2.0), pm)
        badge = info.get("badge") or ""
        f_title = T.font(20, 700)
        f_sub = T.font(12.5, 400)
        right_pad = 20
        badge_w = 0.0
        if badge:
            f_b = T.font(11.5, 600)
            tw = QFontMetricsF(f_b).horizontalAdvance(badge)
            badge_w = tw + 24
            br = QRectF(w - badge_w - right_pad, 20, badge_w, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 190))
            p.drawPath(T.rrect_path(br, 12))
            p.setFont(f_b)
            p.setPen(QColor(T.ACCENT_TEXT))
            p.drawText(br, Qt.AlignCenter, badge)
        tx = ax + asz + 14
        avail = max(40.0, w - tx - right_pad - (badge_w + 12 if badge else 0))
        p.setFont(f_title)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(tx, 16, avail, 28), Qt.AlignVCenter | Qt.AlignLeft, T.elide(name, f_title, avail))
        sub_avail = w - tx - right_pad
        p.setFont(f_sub)
        p.setPen(QColor(T.TEXT2))
        p.drawText(QRectF(tx, 44, sub_avail, 20), Qt.AlignVCenter | Qt.AlignLeft, T.elide(subtitle, f_sub, sub_avail))
        cache_txt = ""
        if self._cached:
            cache_txt = "缓存"
        if cache_txt:
            p.setFont(T.font(10.5, 600))
            p.setPen(QColor(T.TEXT3))
            p.setBrush(QColor(T.TEXT3))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(tx + 3, 69), 2.6, 2.6)
            p.setPen(QColor(T.TEXT3))
            p.drawText(QRectF(tx + 10, 60, 80, 18), Qt.AlignVCenter | Qt.AlignLeft, "显示上次读取结果")
        metrics = info.get("metrics_device" if self._kind == "device" else "metrics_system") or []
        if not metrics:
            metrics = [{"label": "内存", "value": "—"}, {"label": "存储", "value": "—"},
                       {"label": "电池", "value": "—"}, {"label": "屏幕", "value": "—"}]
        n = 4
        left, top = 20.0, 82.0
        col_w = (w - left * 2) / n
        for i in range(n):
            m = metrics[i] if i < len(metrics) else {}
            x = left + i * col_w
            p.setFont(T.font(11, 500))
            p.setPen(QColor(T.TEXT3))
            p.drawText(QRectF(x, top, col_w - 10, 15), Qt.AlignVCenter | Qt.AlignLeft, str(m.get("label", "")))
            f_val = T.font(17, 700)
            p.setFont(f_val)
            p.setPen(QColor(T.TEXT))
            val = str(m.get("value") or "—")
            p.drawText(QRectF(x, top + 15, col_w - 10, 24), Qt.AlignVCenter | Qt.AlignLeft,
                       T.elide(val, f_val, col_w - 12))
            f_s = T.font(11, 400)
            p.setFont(f_s)
            p.setPen(QColor(T.TEXT2))
            sub = str(m.get("sub") or "")
            if sub:
                p.drawText(QRectF(x, top + 39, col_w - 10, 15), Qt.AlignVCenter | Qt.AlignLeft,
                           T.elide(sub, f_s, col_w - 12))
            ratio = m.get("ratio")
            if ratio is not None:
                try:
                    ratio = max(0.0, min(1.0, float(ratio)))
                except (TypeError, ValueError):
                    ratio = None
            if ratio is not None:
                by = h - 15.0
                bw = col_w - 16
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 18))
                p.drawPath(T.rrect_path(QRectF(x, by, bw, 4), 2))
                p.setBrush(QColor(m.get("color") or T.ACCENT))
                p.drawPath(T.rrect_path(QRectF(x, by, max(4.0, bw * ratio), 4), 2))
        p.end()


class InfoCard(QWidget):
    def __init__(self, title: str, icon_name: str, rows: list, parent=None, note: str = ""):
        super().__init__(parent)
        self._title = title
        self._icon = icon_name
        self._note = note
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(7)
        ic = QLabel(self)
        ic.setPixmap(icons.pixmap(icon_name, 15, T.ACCENT, 1.9, self.devicePixelRatioF() or 1.0))
        ic.setFixedSize(16, 18)
        ic.setStyleSheet("background: transparent;")
        head.addWidget(ic, 0, Qt.AlignVCenter)
        tl = QLabel(title, self)
        tl.setFont(T.font(13.5, 600))
        tl.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        head.addWidget(tl, 0, Qt.AlignVCenter)
        head.addStretch(1)
        if note:
            nl = QLabel(note, self)
            nl.setFont(T.font(11.5, 400))
            nl.setStyleSheet(f"color: {T.TEXT3}; background: transparent;")
            head.addWidget(nl, 0, Qt.AlignVCenter)
        lay.addLayout(head)
        if rows:
            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(0)
            grid.setColumnMinimumWidth(0, 108)
            grid.setColumnStretch(1, 1)
            for i, row in enumerate(rows):
                label, value = row[0], row[1]
                mono = row[2] if len(row) > 2 else False
                kl = QLabel(label, self)
                kl.setFont(T.font(12.5, 500))
                kl.setStyleSheet(f"color: {T.TEXT2}; background: transparent;")
                kl.setAlignment(Qt.AlignLeft | Qt.AlignTop)
                kl.setFixedWidth(108)
                vl = QLabel(value, self)
                if mono:
                    vl.setFont(T.font(12, 400, mono=True))
                    vl.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
                else:
                    vl.setFont(T.font(12.5, 500))
                    vl.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
                vl.setWordWrap(True)
                vl.setTextFormat(Qt.PlainText)
                vl.setTextInteractionFlags(Qt.TextSelectableByMouse)
                vl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
                r = i * 2
                grid.addWidget(kl, r, 0)
                grid.addWidget(vl, r, 1)
                if i < len(rows) - 1:
                    sep = QFrame(self)
                    sep.setFixedHeight(1)
                    sep.setStyleSheet(f"background: {T.SEP_SOFT};")
                    grid.addWidget(sep, r + 1, 0, 1, 2)
                    grid.setRowMinimumHeight(r + 1, 15)
                    grid.setRowStretch(r + 1, 0)
            lay.addLayout(grid)
        self._extra_layout = QVBoxLayout()
        self._extra_layout.setContentsMargins(0, 2, 0, 0)
        self._extra_layout.setSpacing(8)
        lay.addLayout(self._extra_layout)

    def add_extra(self, widget: QWidget):
        self._extra_layout.addWidget(widget)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(0, 0, 0, 14), 1))
        p.setBrush(QColor(T.PANEL))
        p.drawPath(T.rrect_path(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 12))
        p.end()


class ToggleListCard(QWidget):
    def __init__(self, title: str, icon_name: str, lines: list, preview: int = 6, mono: bool = False, parent=None):
        super().__init__(parent)
        self._title = title
        self._icon = icon_name
        self._lines = list(lines or [])
        self._preview = preview
        self._expanded = False
        self._mono = mono
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(7)
        ic = QLabel(self)
        ic.setPixmap(icons.pixmap(icon_name, 15, T.ACCENT, 1.9, self.devicePixelRatioF() or 1.0))
        ic.setFixedSize(16, 18)
        ic.setStyleSheet("background: transparent;")
        head.addWidget(ic, 0, Qt.AlignVCenter)
        tl = QLabel(title, self)
        tl.setFont(T.font(13.5, 600))
        tl.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        head.addWidget(tl, 0, Qt.AlignVCenter)
        head.addStretch(1)
        nl = QLabel(f"{len(self._lines)} 项", self)
        nl.setFont(T.font(11.5, 400))
        nl.setStyleSheet(f"color: {T.TEXT3}; background: transparent;")
        head.addWidget(nl, 0, Qt.AlignVCenter)
        lay.addLayout(head)
        self.label = QLabel(self)
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.PlainText)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.label.setFont(T.font(12, 400, mono=mono))
        self.label.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        self.label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay.addWidget(self.label)
        self.btn = PillButton(self, "", "gray", height=28, pad_x=12, font_px=12)
        self.btn.clicked.connect(self._toggle)
        lay.addWidget(self.btn, 0, Qt.AlignLeft)
        self._refresh()

    def _toggle(self):
        self._expanded = not self._expanded
        self._refresh()

    def _refresh(self):
        lines = self._lines
        if not lines:
            self.label.setText("未读取到相关条目")
            self.btn.hide()
            return
        if self._expanded or len(lines) <= self._preview:
            shown = lines
            self.btn.setText("收起")
            self.btn.setVisible(len(lines) > self._preview)
        else:
            shown = lines[:self._preview]
            self.btn.setText(f"展开全部 {len(lines)} 项")
            self.btn.show()
        self.label.setText("\n".join(shown))
        self.updateGeometry()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(0, 0, 0, 14), 1))
        p.setBrush(QColor(T.PANEL))
        p.drawPath(T.rrect_path(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 12))
        p.end()


class PropsCard(QWidget):
    INITIAL_LIMIT = 40
    FILTER_LIMIT = 200

    def __init__(self, props: dict, parent=None):
        super().__init__(parent)
        self._props = dict(props or {})
        self._expanded = False
        self._query = ""
        self._grid_widget = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(7)
        ic = QLabel(self)
        ic.setPixmap(icons.pixmap("terminal", 15, T.ACCENT, 1.9, self.devicePixelRatioF() or 1.0))
        ic.setFixedSize(16, 18)
        ic.setStyleSheet("background: transparent;")
        head.addWidget(ic, 0, Qt.AlignVCenter)
        tl = QLabel("全部系统属性", self)
        tl.setFont(T.font(13.5, 600))
        tl.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        head.addWidget(tl, 0, Qt.AlignVCenter)
        self.count_label = QLabel(f"{len(self._props)} 项", self)
        self.count_label.setFont(T.font(11.5, 400))
        self.count_label.setStyleSheet(f"color: {T.TEXT3}; background: transparent;")
        head.addWidget(self.count_label, 0, Qt.AlignVCenter)
        head.addStretch(1)
        self.search = SearchField(self, placeholder="筛选属性名或值", width=210, height=28)
        self.search.textChanged.connect(self._on_search)
        head.addWidget(self.search, 0, Qt.AlignVCenter)
        lay.addLayout(head)
        self._body_host = QWidget(self)
        self._body_host.setStyleSheet("background: transparent;")
        self._body_lay = QVBoxLayout(self._body_host)
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        self._body_lay.setSpacing(8)
        lay.addWidget(self._body_host)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(140)
        self._search_timer.timeout.connect(self._rebuild)
        self._expand_btn = PillButton(self, "", "gray", height=28, pad_x=12, font_px=12)
        self._expand_btn.clicked.connect(self._toggle)
        self._rebuild()

    def _on_search(self, text: str):
        self._query = (text or "").strip().lower()
        self._search_timer.start()

    def _rebuild(self):
        if self._grid_widget is not None:
            self._body_lay.removeWidget(self._grid_widget)
            self._grid_widget.hide()
            self._grid_widget.setParent(None)
            self._grid_widget.deleteLater()
            self._grid_widget = None
        if self._expand_btn.parent() is self._body_host:
            self._body_lay.removeWidget(self._expand_btn)
        host = QWidget(self._body_host)
        host.setStyleSheet("background: transparent;")
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(7)
        grid.setColumnMinimumWidth(0, 250)
        grid.setColumnStretch(1, 1)
        items = list(self._props.items())
        total = len(items)
        matched = total
        if self._query:
            items = [(k, v) for k, v in items if self._query in k.lower() or self._query in str(v).lower()]
            matched = len(items)
            items = items[:self.FILTER_LIMIT]
        elif not self._expanded:
            items = items[:self.INITIAL_LIMIT]
        for r, (k, v) in enumerate(items):
            kl = QLabel(str(k), host)
            kl.setFont(T.font(11.5, 500, mono=True))
            kl.setStyleSheet(f"color: {T.TEXT2}; background: transparent;")
            kl.setWordWrap(True)
            kl.setTextFormat(Qt.PlainText)
            kl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            kl.setFixedWidth(250)
            kl.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            vl = QLabel(str(v), host)
            vl.setFont(T.font(12, 400, mono=True))
            vl.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
            vl.setWordWrap(True)
            vl.setTextFormat(Qt.PlainText)
            vl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            vl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            grid.addWidget(kl, r, 0)
            grid.addWidget(vl, r, 1)
        self._grid_widget = host
        self._body_lay.addWidget(host)
        if self._query:
            shown = len(items)
            self.count_label.setText(f"匹配 {matched} 项" + (f"（显示前 {shown} 项）" if matched > shown else ""))
        else:
            self.count_label.setText(f"{total} 项")
        show_btn = (not self._query) and total > self.INITIAL_LIMIT
        self._expand_btn.setText("收起" if self._expanded else f"展开全部 {total} 项")
        self._expand_btn.setVisible(show_btn)
        self._body_lay.addWidget(self._expand_btn, 0, Qt.AlignLeft)
        self._body_lay.activate()
        self.layout().activate()
        self._body_host.adjustSize()
        self.updateGeometry()
        self.adjustSize()

    def _toggle(self):
        self._expanded = not self._expanded
        self._rebuild()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(0, 0, 0, 14), 1))
        p.setBrush(QColor(T.PANEL))
        p.drawPath(T.rrect_path(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 12))
        p.end()


class _ScrollBody(QWidget):
    overlay: StateOverlay = None

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.overlay is not None:
            self.overlay.setGeometry(self.rect())


class InfoPage(QWidget):
    refreshRequested = Signal()
    copyRequested = Signal()
    exportRequested = Signal()

    def __init__(self, parent=None, kind: str = "device"):
        super().__init__(parent)
        self.kind = kind
        self._info: dict = None
        self._device = None
        self._online = False
        self._loading = False
        self._cached = False
        self._state = "no_device"
        self._fallback_state = "no_device"
        self._props_card = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        if kind == "device":
            self.header = PageHeader(self, "设备详情", "这台手机可读取到的全部硬件与身份信息")
        else:
            self.header = PageHeader(self, "系统详情", "系统版本、运行时与完整的系统属性")
        self.btn_refresh = PillButton(self, "刷新", "tint", height=30, icon_name="refresh", icon_size=13, pad_x=11)
        self.btn_copy = PillButton(self, "复制", "gray", height=30, icon_name="copy", icon_size=13, pad_x=11)
        self.btn_export = PillButton(self, "导出 JSON", "gray", height=30, icon_name="download", icon_size=13, pad_x=11)
        for w in (self.btn_refresh, self.btn_copy, self.btn_export):
            self.header.add_right(w)
        lay.addWidget(self.header)

        body = _ScrollBody(self)
        bl = QVBoxLayout(body)
        bl.setContentsMargins(20, 14, 20, 0)
        bl.setSpacing(12)
        self.hero = InfoHero(body)
        bl.addWidget(self.hero)

        self.scroll = QScrollArea(body)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.inner = QWidget()
        self.inner.setStyleSheet("background: transparent;")
        self.inner_lay = QVBoxLayout(self.inner)
        self.inner_lay.setContentsMargins(0, 0, 8, 20)
        self.inner_lay.setSpacing(12)
        self.inner_lay.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.inner)
        bl.addWidget(self.scroll, 1)

        self.overlay = StateOverlay(body)
        body.overlay = self.overlay
        self.overlay.actionClicked.connect(self.refreshRequested.emit)
        bl.addWidget(body, 1)
        lay.addWidget(body, 1)

        self.btn_refresh.clicked.connect(self.refreshRequested.emit)
        self.btn_copy.clicked.connect(self.copyRequested.emit)
        self.btn_export.clicked.connect(self.exportRequested.emit)
        self._set_buttons(False)
        self._apply_empty()

    def set_device(self, device, online: bool):
        self._device = device
        self._online = bool(online)
        self.hero.set_data(self.kind, self._info, self._device, self._cached)
        self._set_buttons(bool(self._info))
        if not self._online and not self._info:
            self.set_state("no_device" if device is None else
                           ("unauthorized" if getattr(device, "state", "") == "unauthorized" else "offline"))

    def set_loading(self, loading: bool):
        self._loading = bool(loading)
        self.header.set_loading(self._loading)
        if self._loading and not self._info:
            self._state = "info_loading"
            self.overlay.show_state("info_loading", self._loading_desc())
        elif not self._loading and self.overlay.state() == "info_loading":
            if self._info:
                self.overlay.hide_state()
            else:
                self.set_state(self._fallback_state)
        self._update_subtitle()
        if self._info and self._loading:
            self.hero.set_data(self.kind, self._info, self._device, True)

    def set_state(self, state: str, desc: str = ""):
        self._state = state
        if state != "info_loading":
            self._fallback_state = state
            self._loading = False
        self._set_buttons(self._info is not None and state == "normal")
        self.header.set_loading(state == "info_loading")
        if state == "info_loading":
            self.overlay.show_state("info_loading", desc or self._loading_desc())
        elif state == "info_error":
            self.overlay.show_state("info_error", desc)
        else:
            self.overlay.show_state(state, desc)

    def set_info(self, info: dict, cached: bool = False):
        if not info:
            return
        first = self._info is None or (self._info.get("serial") != info.get("serial"))
        self._info = info
        self._cached = bool(cached)
        self._loading = False
        self._state = "normal"
        self.header.set_loading(False)
        self.overlay.hide_state()
        self._set_buttons(True)
        self.hero.set_data(self.kind, info, self._device, self._cached)
        self._render(info)
        self._update_subtitle()
        if first:
            self.scroll.verticalScrollBar().setValue(0)

    def clear(self):
        self._info = None
        self._cached = False
        self._clear_cards()
        self.hero.set_data(self.kind, {}, self._device, False)
        self._set_buttons(False)

    def _loading_desc(self) -> str:
        return ("正在只读读取设备与系统参数，通常只需几秒钟…" if self.kind == "device"
                else "正在读取系统构建、运行时与全部系统属性…")

    def _update_subtitle(self):
        if self.kind == "device":
            base = "这台手机可读取到的全部硬件与身份信息"
        else:
            base = "系统版本、运行时与完整的系统属性"
        info = self._info
        if info and info.get("fetched_at"):
            if self._loading:
                self.header.set_title(self.header.title_label.text(), f"正在刷新… · 上次读取 {info['fetched_at']}")
            elif self._cached:
                self.header.set_title(self.header.title_label.text(), f"上次读取于 {info['fetched_at']} · 正在后台刷新")
            else:
                self.header.set_title(self.header.title_label.text(), f"{base} · 更新于 {info['fetched_at']}")
        else:
            self.header.set_title(self.header.title_label.text(), base)

    def _set_buttons(self, has_data: bool):
        connected = bool(self._online and self._device is not None)
        self.btn_refresh.setEnabled(connected and not self._loading)
        self.btn_copy.setEnabled(bool(has_data))
        self.btn_export.setEnabled(bool(has_data))

    def _apply_empty(self):
        self.hero.set_data(self.kind, {}, self._device, False)
        self._clear_cards()
        self.set_state("no_device")

    def _clear_cards(self):
        while self.inner_lay.count():
            item = self.inner_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _render(self, info: dict):
        self._clear_cards()
        self._props_card = None
        sections = info.get("device_sections" if self.kind == "device" else "system_sections") or []
        for sec in sections:
            rows = sec.get("rows") or []
            if not rows:
                continue
            self.inner_lay.addWidget(InfoCard(sec.get("title", ""), sec.get("icon", "info"),
                                              rows, self.inner))
        if self.kind == "system":
            feats = info.get("features") or []
            if feats:
                self.inner_lay.addWidget(ToggleListCard("全部系统特性", "layers", feats, preview=8,
                                                        mono=True, parent=self.inner))
            props = info.get("props") or {}
            if props:
                self._props_card = PropsCard(props, self.inner)
                self.inner_lay.addWidget(self._props_card)
        self.inner_lay.addStretch(1)
