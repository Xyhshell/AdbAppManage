from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget)

from .. import icons
from .. import theme as T
from ..widgets import GroupCard, HLine, InfoRow, PillButton
from .common import PageHeader


def _fmt_size(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "0 B"
    if n <= 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    while n >= 1024 and i < len(units) - 1:
        n /= 1024.0
        i += 1
    return f"{int(n)} B" if i == 0 else f"{n:.2f} {units[i]}"


class StoragePage(QWidget):
    refreshRequested = Signal()
    clearRequested = Signal()
    openRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stats: dict = {}
        self._busy = False
        self._root = ""
        self._cache_path = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.header = PageHeader(self, "存储与缓存", "缓存集中存放于独立目录，可随时安全清理")
        self.btn_open = PillButton(self, "打开缓存目录", "gray", height=30,
                                   icon_name="folder", icon_size=13, pad_x=11)
        self.btn_refresh = PillButton(self, "刷新", "gray", height=30,
                                      icon_name="refresh", icon_size=13, pad_x=11)
        self.header.add_right(self.btn_open)
        self.header.add_right(self.btn_refresh)
        lay.addWidget(self.header)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }"
                                  "QScrollArea > QWidget > QWidget { background: transparent; }")
        body = QWidget(self.scroll)
        body.setStyleSheet("background: transparent;")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(20, 14, 20, 22)
        bl.setSpacing(12)

        hero = GroupCard(body, radius=12)
        hb = hero.body()
        hb.setContentsMargins(16, 14, 16, 14)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        self.lbl_cache_title = QLabel("可清理缓存", hero)
        self.lbl_cache_title.setFont(T.font(12.5, 500))
        self.lbl_cache_title.setStyleSheet(f"color: {T.TEXT2}; background: transparent;")
        self.lbl_cache_value = QLabel("0 B", hero)
        self.lbl_cache_value.setFont(T.font(28, 700))
        self.lbl_cache_value.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        self.lbl_cache_files = QLabel("0 个文件", hero)
        self.lbl_cache_files.setFont(T.font(12.5, 400))
        self.lbl_cache_files.setStyleSheet(f"color: {T.TEXT3}; background: transparent;")
        left = QVBoxLayout()
        left.setSpacing(2)
        left.addWidget(self.lbl_cache_title)
        left.addWidget(self.lbl_cache_value)
        top.addLayout(left)
        top.addStretch(1)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(self.lbl_cache_files, 0, Qt.AlignRight)
        self.lbl_cache_safe = QLabel("安全清理，不影响设备档案与应用数据库", hero)
        self.lbl_cache_safe.setFont(T.font(12, 400))
        self.lbl_cache_safe.setStyleSheet(f"color: {T.GREEN}; background: transparent;")
        col.addWidget(self.lbl_cache_safe, 0, Qt.AlignRight)
        top.addLayout(col)
        hb.addLayout(top)
        hb.addSpacing(8)
        hb.addWidget(HLine(hero, T.SEP_SOFT))
        hb.addSpacing(8)
        self.lbl_parts = QLabel("详情缓存 0 B · 设备信息快照 0 B · 临时文件 0 B", hero)
        self.lbl_parts.setFont(T.font(12, 400))
        self.lbl_parts.setStyleSheet(f"color: {T.TEXT2}; background: transparent;")
        hb.addWidget(self.lbl_parts)
        hb.addSpacing(4)
        self.lbl_cache_path = QLabel("", hero)
        self.lbl_cache_path.setFont(T.font(11.5, 400, mono=True))
        self.lbl_cache_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_cache_path.setStyleSheet(f"color: {T.TEXT3}; background: transparent;")
        hb.addWidget(self.lbl_cache_path)
        bl.addWidget(hero)

        dir_card = GroupCard(body, radius=12)
        db = dir_card.body()
        db.setContentsMargins(16, 10, 16, 10)
        self._dir_rows = {}
        for key, label in (
            ("root", "数据根目录"),
            ("config", "配置文件"),
            ("cache", "缓存目录（可清理）"),
            ("devices", "设备应用数据库（持久）"),
            ("profiles", "设备软件档案（持久）"),
            ("exports", "默认导出目录"),
        ):
            row = InfoRow(dir_card, label, "—", show_sep=(key != "exports"))
            self._dir_rows[key] = row
            db.addWidget(row)
        bl.addWidget(dir_card)

        act_card = GroupCard(body, radius=12)
        ab = act_card.body()
        ab.setContentsMargins(16, 12, 16, 12)
        self.lbl_tip = QLabel(
            "缓存目录只保存可重新生成的临时数据：应用详情、设备/系统信息采集快照与临时文件。\n"
            "清理后再次连接设备会自动重新生成；设备档案、应用名称/图标数据库与导出文件均会保留。",
            act_card)
        self.lbl_tip.setWordWrap(True)
        self.lbl_tip.setFont(T.font(12.5, 400))
        self.lbl_tip.setStyleSheet(f"color: {T.TEXT2}; background: transparent;")
        ab.addWidget(self.lbl_tip)
        ab.addSpacing(10)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.btn_clear = PillButton(act_card, "清理缓存", "gray", height=30,
                                    icon_name="trash", icon_size=13, pad_x=12)
        self.btn_clear_dir = PillButton(act_card, "打开缓存目录", "gray", height=30,
                                        icon_name="folder", icon_size=13, pad_x=11)
        btns.addWidget(self.btn_clear)
        btns.addWidget(self.btn_clear_dir)
        btns.addStretch(1)
        ab.addLayout(btns)
        bl.addWidget(act_card)
        bl.addStretch(1)
        self.scroll.setWidget(body)
        lay.addWidget(self.scroll, 1)

        self.btn_refresh.clicked.connect(self.refreshRequested.emit)
        self.btn_open.clicked.connect(self.openRequested.emit)
        self.btn_clear_dir.clicked.connect(self.openRequested.emit)
        self.btn_clear.clicked.connect(self.clearRequested.emit)

    def set_paths(self, paths: dict):
        self._root = paths.get("root", "")
        self._cache_path = paths.get("cache", "")
        labels = {
            "root": paths.get("root", ""),
            "config": paths.get("config", ""),
            "cache": paths.get("cache", ""),
            "devices": paths.get("devices", ""),
            "profiles": paths.get("profiles", ""),
            "exports": paths.get("exports", ""),
        }
        for key, row in self._dir_rows.items():
            row.set_value(labels.get(key) or "—")
        self.lbl_cache_path.setText(self._cache_path)

    def set_stats(self, stats: dict):
        self._stats = dict(stats or {})
        parts = self._stats.get("parts") or {}
        self.lbl_cache_value.setText(_fmt_size(self._stats.get("bytes", 0)))
        self.lbl_cache_files.setText(f"{int(self._stats.get('files', 0))} 个文件")
        self.lbl_parts.setText(
            "详情缓存 {a} · 设备信息快照 {b} · 临时文件 {c}".format(
                a=_fmt_size((parts.get("details") or {}).get("bytes", 0)),
                b=_fmt_size((parts.get("info") or {}).get("bytes", 0)),
                c=_fmt_size((parts.get("tmp") or {}).get("bytes", 0)),
            ))
        self._sync_controls()

    def set_busy(self, on: bool):
        self._busy = bool(on)
        self._sync_controls()

    def _sync_controls(self):
        has_cache = int(self._stats.get("files", 0)) > 0
        self.btn_clear.setEnabled(has_cache and not self._busy)
        self.btn_refresh.setEnabled(not self._busy)
        self.btn_open.setEnabled(bool(self._cache_path) and not self._busy)
        self.btn_clear_dir.setEnabled(bool(self._cache_path) and not self._busy)
        if self._busy:
            self.header.set_loading(True)
        else:
            self.header.set_loading(False)
