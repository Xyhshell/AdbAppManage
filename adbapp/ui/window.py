from __future__ import annotations

import html
import os
from dataclasses import replace
from datetime import datetime

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QMenu, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import (APP_AUTHOR, APP_COPYRIGHT, APP_DESCRIPTION, APP_NAME, APP_TITLE,
               __version__)
from ..core import devinfo as DI
from . import icons
from ..core import profile as P
from ..core import risk as R
from ..core import appicon
from . import theme as T
from ..core.adb import (SCOPE_LABELS, AdbClient, AdbError, AdbService, AppInfo,
                        Device, OpResult, find_adb, in_scope)
from .dialogs import bullets_html, confirm, notify, results_html
from .pages.apps import AppsPage
from .pages.info import InfoPage
from .pages.install import InstallPage
from .pages.logs import LogEntry, LogsPage
from .pages.profile import ProfilePage
from .pages.storage import StoragePage
from ..core.store import Store, safe_filename
from ..core.tasks import submit
from .shell import ChromeFrame, Sidebar, SIDEBAR_MIN_W, SIDEBAR_MAX_W
from .widgets import BusyHUD, Toast, install_custom_tooltips


class MainWindow(QWidget):
    progress = Signal(int, int)
    appMetaReady = Signal(int, str, str, int, str, object, str)

    def __init__(self, store: Store = None):
        super().__init__()
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle(f"{APP_NAME} {__version__} - 设备与应用管理")
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(1080, 720)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        install_custom_tooltips()

        self.store = store or Store()
        self.poll_pool = QThreadPool(self)
        self.poll_pool.setMaxThreadCount(1)
        self.control_pool = QThreadPool(self)
        self.control_pool.setMaxThreadCount(5)
        self.meta_pool = QThreadPool(self)
        self.meta_pool.setMaxThreadCount(4)
        self.io_pool = QThreadPool(self)
        self.io_pool.setMaxThreadCount(2)
        self.pool = self.control_pool

        self.client: AdbClient | None = None
        self.service: AdbService | None = None
        self.sid = 0
        self.devices: list = []
        self.active: Device | None = None
        self.apps: list = []
        self.scope = "third"
        self._preferred_serial = ""
        self._polling = False
        self._loading_list = False
        self._busy = False
        self._busy_verb = ""
        self._destroyed = False
        self._zoomed = False
        self._normal_geo: QRect | None = None
        self._detail_fetching: set = set()
        self._poll_timer: QTimer | None = None
        self._meta_write_buf: list = []
        self._meta_write_timer: QTimer | None = None
        self._meta_ui_dirty: set = set()
        self._meta_ui_timer: QTimer | None = None
        self._meta_queue: list = []
        self._meta_active = 0
        self._meta_gen = 0
        self._data_req = 0
        self._apps_by_pkg: dict = {}
        self._info: dict | None = None
        self._info_serial = ""
        self._info_cached = False
        self._info_loading = False
        self._info_req = 0

        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self._outer.setSpacing(0)
        self.frame = ChromeFrame(self)
        self._outer.addWidget(self.frame)
        fl = self.frame.layout_
        self.sidebar = Sidebar(self.frame, self)
        self.sidebar.widthChanged.connect(self._on_sidebar_width_changed)
        self.sidebar.widthCommitted.connect(self._on_sidebar_width_committed)
        fl.addWidget(self.sidebar)
        self.content = QWidget(self.frame)
        self.content.setStyleSheet("background: transparent;")
        cl = QVBoxLayout(self.content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.stack = QStackedWidget(self.content)
        self.stack.setStyleSheet("background: transparent;")
        self.apps_page = AppsPage(self.stack)
        self.install_page = InstallPage(self.stack)
        self.profile_page = ProfilePage(self.stack)
        self.logs_page = LogsPage(self.stack)
        self.device_info_page = InfoPage(self.stack, "device")
        self.system_info_page = InfoPage(self.stack, "system")
        self.storage_page = StoragePage(self.stack)
        self.stack.addWidget(self.apps_page)
        self.stack.addWidget(self.install_page)
        self.stack.addWidget(self.profile_page)
        self.stack.addWidget(self.storage_page)
        self.stack.addWidget(self.logs_page)
        self.stack.addWidget(self.device_info_page)
        self.stack.addWidget(self.system_info_page)
        cl.addWidget(self.stack)
        fl.addWidget(self.content, 1)

        self.toast = Toast(self)
        self.busy_hud = BusyHUD(self)
        self.progress.connect(self._on_progress)
        self.appMetaReady.connect(self._on_app_meta)

        self.apps_page.requestRefresh.connect(self.reload_packages)
        self.apps_page.actionRequested.connect(self._on_page_action)
        self.apps_page.menuRequested.connect(self._show_menu)
        self.apps_page.inspectorToggled.connect(self._on_inspector_toggled)
        self.apps_page.selectionChanged.connect(self._on_selection_changed)
        self.profile_page.saveRequested.connect(self._save_profile)
        self.profile_page.exportRequested.connect(self._export_disabled)
        self.profile_page.importRequested.connect(self._import_disabled)
        self.profile_page.actionRequested.connect(self._on_profile_action)
        self.profile_page.refreshRequested.connect(self._recheck)
        self.install_page.browseRequested.connect(self._choose_apk)
        self.install_page.installRequested.connect(self._start_install)
        self.install_page.fileChanged.connect(self._on_apk_changed)
        self.install_page.optionChanged.connect(lambda k, v: self.store.set(k, v))
        self.logs_page.copyRequested.connect(self._copy_logs)
        self.logs_page.clearRequested.connect(self._clear_logs)
        self.device_info_page.refreshRequested.connect(lambda: self._load_device_info(force=True))
        self.device_info_page.copyRequested.connect(lambda: self._copy_info("device"))
        self.device_info_page.exportRequested.connect(lambda: self._export_info("device"))
        self.system_info_page.refreshRequested.connect(lambda: self._load_device_info(force=True))
        self.system_info_page.copyRequested.connect(lambda: self._copy_info("system"))
        self.system_info_page.exportRequested.connect(lambda: self._export_info("system"))
        self.storage_page.refreshRequested.connect(self._refresh_storage_page)
        self.storage_page.clearRequested.connect(self._clear_cache)
        self.storage_page.openRequested.connect(self._open_cache_dir)

        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.reload_packages)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self._toggle_inspector)

        scope = self.store.get("scope", "third")
        if scope not in SCOPE_LABELS:
            scope = "third"
        self.apps_page.set_inspector_visible(bool(self.store.get("inspector", True)))
        self.install_page.set_options(bool(self.store.get("reinstall", True)), bool(self.store.get("downgrade", True)))
        self._restore_geometry()
        self._restore_sidebar_width()
        self._refresh_storage_page()
        self.navigate(scope)

    def _restore_geometry(self):
        bounds = self.store.get("bounds")
        scr = QApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else QRect(100, 100, 1440, 900)
        if isinstance(bounds, list) and len(bounds) == 4:
            x, y, w, h = (int(v) for v in bounds)
            w, h = max(1080, w), max(720, h)
            rect = QRect(x, y, w, h)
            visible = any(rect.intersects(s.availableGeometry().adjusted(-80, -80, -80, -80))
                          for s in QApplication.screens())
            if visible:
                self.setGeometry(rect)
                return
        w = min(1260, max(1080, avail.width() - 80))
        h = min(820, max(720, avail.height() - 80))
        self.setGeometry(avail.x() + (avail.width() - w) // 2, avail.y() + (avail.height() - h) // 2, w, h)

    def _restore_sidebar_width(self):
        try:
            width = int(self.store.get("sidebar_w", SIDEBAR_MIN_W))
        except (TypeError, ValueError):
            width = SIDEBAR_MIN_W
        width = max(SIDEBAR_MIN_W, min(SIDEBAR_MAX_W, width))
        self.sidebar.request_width(width)
        self.frame.set_sidebar_width(self.sidebar.width())

    def _on_sidebar_width_changed(self, width: int):
        self.frame.set_sidebar_width(width)

    def _on_sidebar_width_committed(self, width: int):
        self.store.set("sidebar_w", int(width))
        self.store.save()

    def start(self):
        self._resolve_adb()
        if self._poll_timer is None:
            self._poll_timer = QTimer(self)
            self._poll_timer.setInterval(2400)
            self._poll_timer.timeout.connect(self._poll_devices)
        self._poll_timer.start()
        self._poll_devices()
        self.apps_page.view.setFocus()

    def _resolve_adb(self):
        path = find_adb(self.store.get("adb_path", ""))
        if path:
            self.client = AdbClient(path)
            self.service = AdbService(self.client)
            submit(self.control_pool, self._adb_version_text, self._on_adb_version, lambda _e: None)
        else:
            self.client = None
            self.service = None
            self.apps_page.set_loading(False)
            self.apps_page.set_state("no_adb")
            self.sidebar.device_card.set_state("none", "未找到 adb", "请安装 Platform-Tools")
        return path

    def _adb_version_text(self) -> str:
        r = self.client.run(["version"], timeout=10)
        for line in (r.out or "").splitlines():
            if "version" in line.lower():
                ver = line.strip().split()[-1]
                return f"ADB {ver}"
        return "ADB"

    def _on_adb_version(self, text: str):
        if not self._destroyed:
            self.sidebar.set_adb_text(text or "")

    def toggle_zoom(self):
        if self._zoomed:
            self._zoomed = False
            geo = self._normal_geo
            if geo is not None:
                self.setGeometry(geo)
            self.frame.set_zoomed(False)
        else:
            self._normal_geo = self.geometry()
            scr = self.screen() or QApplication.primaryScreen()
            self._zoomed = True
            self.frame.set_zoomed(True)
            if scr is not None:
                self.setGeometry(scr.availableGeometry())
        self.toast.reposition()
        self.busy_hud.reposition()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.toast.reposition()
        self.busy_hud.reposition()

    def _edges_at(self, pos: QPoint):
        if self._zoomed:
            return Qt.Edges()
        m = T.SHADOW
        band = 5
        w, h = self.width(), self.height()
        edges = Qt.Edges()
        if pos.x() <= m + band:
            edges |= Qt.LeftEdge
        elif pos.x() >= w - m - band:
            edges |= Qt.RightEdge
        if pos.y() <= m + band:
            edges |= Qt.TopEdge
        elif pos.y() >= h - m - band:
            edges |= Qt.BottomEdge
        return edges

    def _in_titlebar(self, pos: QPoint) -> bool:
        m = 0 if self._zoomed else T.SHADOW
        return pos.y() <= m + 46

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            pos = e.position().toPoint()
            edges = self._edges_at(pos)
            if edges:
                self.windowHandle().startSystemResize(edges)
                return
            if self._in_titlebar(pos) and self.windowHandle().startSystemMove():
                return
            self._press_pos = pos
            self._press_geo = self.geometry()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        edges = self._edges_at(e.position().toPoint())
        if edges:
            if (edges & Qt.LeftEdge and edges & Qt.TopEdge) or (edges & Qt.RightEdge and edges & Qt.BottomEdge):
                self.setCursor(Qt.SizeFDiagCursor)
            elif (edges & Qt.RightEdge and edges & Qt.TopEdge) or (edges & Qt.LeftEdge and edges & Qt.BottomEdge):
                self.setCursor(Qt.SizeBDiagCursor)
            elif edges & (Qt.LeftEdge | Qt.RightEdge):
                self.setCursor(Qt.SizeHorCursor)
            else:
                self.setCursor(Qt.SizeVerCursor)
        elif not self.cursor().shape() == Qt.ArrowCursor and not self._zoomed:
            self.unsetCursor()
        super().mouseMoveEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton and self._in_titlebar(e.position().toPoint()) and not self._edges_at(e.position().toPoint()):
            self.toggle_zoom()
            return
        super().mouseDoubleClickEvent(e)

    def navigate(self, key: str):
        if key in SCOPE_LABELS:
            self.stack.setCurrentWidget(self.apps_page)
            self.scope = key
            self.apps_page.set_scope(key)
            self.store.set("scope", key)
            self._apply_scope_rows()
        elif key == "install":
            self.stack.setCurrentWidget(self.install_page)
        elif key == "profile":
            self.stack.setCurrentWidget(self.profile_page)
            self._refresh_profile_page()
        elif key == "storage":
            self.stack.setCurrentWidget(self.storage_page)
            self._refresh_storage_page()
        elif key == "logs":
            self.stack.setCurrentWidget(self.logs_page)
        elif key in ("device_info", "system_info"):
            self.stack.setCurrentWidget(self.device_info_page if key == "device_info" else self.system_info_page)
            self._sync_info_pages()
            if self._info is None and not self._info_loading:
                self._load_device_info()
        elif key == "about":
            self._show_about()
            return
        for k, it in self.sidebar.items.items():
            it.set_selected(k == key)
        self.install_page.set_device_connected(bool(self.active and self.active.online))

    def _build_about_dialog(self):
        rows = [
            ("软件名称", APP_NAME),
            ("软件说明", APP_DESCRIPTION),
            ("版本信息", f"v{__version__}"),
            ("作者", APP_AUTHOR),
            ("版权", APP_COPYRIGHT),
            ("数据目录", self.store.base_dir),
        ]
        details = "".join(
            f"<div style='margin:3px 0'><b>{html.escape(k)}：</b>{html.escape(v)}</div>"
            for k, v in rows
        )
        dpr = self.devicePixelRatioF() or 1.0
        from .dialogs import AlertDialog
        return AlertDialog(self, f"{APP_NAME} v{__version__}", APP_TITLE, kind="info",
                           details_html=details, icon_pixmap=icons.app_pixmap(48, dpr), width=420)

    def _show_about(self):
        self._build_about_dialog().exec()

    @staticmethod
    def _in_scope(app: AppInfo, scope: str) -> bool:
        return in_scope(app, scope)

    def _apply_scope_rows(self):
        rows = [a for a in self.apps if self._in_scope(a, self.scope)]
        self.apps_page.set_rows(rows)

    def _update_sidebar_counts(self):
        counts = {k: 0 for k in SCOPE_LABELS}
        for a in self.apps:
            counts["all"] += 1
            counts["system" if a.system else "third"] += 1
            counts["enabled" if a.enabled else "disabled"] += 1
            if a.risk_level:
                counts["protected"] += 1
        for k, n in counts.items():
            self.sidebar.set_count(k, n)

    def _poll_devices(self):
        if self._destroyed or self.service is None or self._polling:
            return
        self._polling = True
        submit(self.poll_pool, self.service.list_devices, self._on_devices, self._on_devices_error)

    def _on_devices_error(self, err: str):
        self._polling = False
        if self._destroyed:
            return
        if self.active is None:
            self.apps_page.set_loading(False)
            self.apps_page.set_state("error", err)
            self.sidebar.device_card.set_state("none", "adb 服务异常", err[:26])
            self._refresh_profile_page()

    def _on_devices(self, devices: list):
        self._polling = False
        if self._destroyed:
            return
        self.devices = devices
        online = [d for d in devices if d.online]
        active = None
        if self._preferred_serial:
            active = next((d for d in online if d.serial == self._preferred_serial), None)
            if active is None and online:
                self._preferred_serial = ""
        if active is None and self.active is not None and self.active.online:
            active = next((d for d in online if d.serial == self.active.serial), None)
        if active is None and online:
            active = online[0]
        if active is None:
            if not devices:
                self._drop_active("no_device")
                self.sidebar.device_card.set_state("none", "未连接设备", "请连接手机并开启 USB 调试")
            else:
                d0 = devices[0]
                if d0.state == "unauthorized":
                    self._drop_active("unauthorized")
                    self.sidebar.device_card.set_state("unauthorized", d0.display_name, "请在手机上允许 USB 调试")
                elif d0.state in ("offline", "authorizing", "connecting"):
                    self._drop_active("offline")
                    self.sidebar.device_card.set_state("offline", d0.display_name, "设备离线 · 请检查连接")
                else:
                    self._drop_active("offline")
                    self.sidebar.device_card.set_state("offline", d0.display_name, f"状态：{d0.state}")
            return
        changed = self.active is None or self.active.serial != active.serial or not self.active.online
        if changed:
            self.active = active
            self.sid += 1
            self._update_device_card(active)
            self._begin_session(active, self.sid)

    def _drop_active(self, state: str):
        was = self.active is not None or bool(self.apps)
        self.active = None
        self.sid += 1
        self._flush_meta_writes()
        self._reset_meta_ui()
        self._meta_queue.clear()
        self._meta_active = 0
        self._meta_gen += 1
        self._data_req += 1
        self.apps = []
        self._apps_by_pkg = {}
        self._loading_list = False
        self._detail_fetching.clear()
        self._info = None
        self._info_serial = ""
        self._info_cached = False
        self._info_loading = False
        self._info_req += 1
        for page in self._info_pages():
            page.clear()
            page.set_device(None, False)
            page.set_state(state if state in ("unauthorized", "offline") else "no_device")
        self.apps_page.set_loading(False)
        if was or self.apps_page.model.rowCount():
            self.apps_page.set_rows([])
            self._update_sidebar_counts()
        if self.apps_page._base_state != state:
            self.apps_page.set_state(state)
        self.install_page.set_device_connected(False)
        self._refresh_profile_page()

    def on_device_card_clicked(self):
        menu = self._make_menu()
        for d in self.devices:
            label = f"{d.display_name}  ·  {d.serial}"
            if d.state != "device":
                label += f"  ({d.state})"
            act = menu.addAction(icons.icon("check" if (self.active and self.active.serial == d.serial) else "smartphone", 15, T.TEXT2), label)
            act.setEnabled(d.online)
            act.triggered.connect(lambda checked=False, s=d.serial: self._switch_device(s))
        if self.devices:
            menu.addSeparator()
        act = menu.addAction(icons.icon("refresh", 15, T.TEXT2), "重新检测设备")
        act.triggered.connect(self._recheck)
        menu.exec(self.sidebar.device_card.mapToGlobal(QPoint(0, self.sidebar.device_card.height() + 4)))

    def _switch_device(self, serial: str):
        if self.active is not None and self.active.serial == serial:
            return
        self._preferred_serial = serial
        self.active = None
        self._polling = False
        self._recheck()

    def _recheck(self):
        if self.service is None:
            self.apps_page.set_state("loading")
            self._resolve_adb()
        elif self.active is None:
            self.apps_page.set_state("loading")
        self._refresh_profile_page()
        self._polling = False
        self._poll_devices()

    def _begin_session(self, dev: Device, token: int):
        serial = dev.serial
        self._flush_meta_writes()
        self._reset_meta_ui()
        self._meta_queue.clear()
        self._meta_active = 0
        self._meta_gen += 1
        self._data_req += 1
        req = self._data_req
        self.apps = []
        self._apps_by_pkg = {}
        self._loading_list = True
        self.apps_page.set_loading(True)
        self.apps_page.set_rows([])
        self.apps_page.set_state("loading")
        self._update_sidebar_counts()
        self._refresh_profile_page()
        submit(self.control_pool, self.service.device_props,
               lambda props, t=token, s=serial: self._on_props(t, s, props),
               lambda _e, t=token, s=serial: None, serial)
        device_dict = {
            "serial": dev.serial, "brand": dev.brand, "model": dev.model, "market": dev.market,
            "android": dev.android, "sdk": dev.sdk, "abi": dev.abi, "resolution": dev.resolution,
        }
        submit(self.control_pool, self._load_session_job,
               lambda payload, t=token, s=serial, r=req: self._on_packages(t, s, r, payload),
               lambda err, t=token, s=serial, r=req: self._on_packages_error(t, s, r, err),
               serial, device_dict)
        self._begin_info_session(dev)

    def _load_session_job(self, serial: str, device: dict) -> tuple:
        apps = self.service.load_packages(serial)
        cached = self.store.cached_details(serial)
        meta = self.store.device_meta(serial)
        tasks = []
        for app in apps:
            hit = cached.get(app.package)
            if hit and hit[0] == app.version_code:
                app.apply_detail(hit[1])
            rec = meta.get(app.package)
            version_changed = bool(rec and rec.get("version_code") and app.version_code
                                   and int(rec["version_code"]) != int(app.version_code))
            icon_stale = False
            if rec:
                if rec.get("name"):
                    app.name = rec["name"]
                if rec.get("icon"):
                    app.icon_bytes = rec["icon"]
                    app.icon_mime = rec.get("icon_mime") or "image/png"
                    w, h = appicon.png_size(app.icon_bytes)
                    icon_stale = (w > 0 and min(w, h) < appicon.ICON_MIN_FRESH)
            if version_changed:
                need_name, need_icon = True, True
            else:
                need_name, need_icon = not bool(app.name), (not bool(app.icon_bytes)) or icon_stale
            if (need_name or need_icon) and app.apk_path:
                app.name_pending = need_name
                tasks.append((app.package, int(app.version_code or 0), app.apk_path, need_name, need_icon))
        self.store.sync_device_apps(serial, apps, device=device)
        return apps, tasks

    @staticmethod
    def _device_card_texts(d, info: dict = None) -> tuple:
        if d is None:
            return "未连接设备", "请连接手机并开启 USB 调试"
        info = info or {}
        title = info.get("name") or d.display_name or d.serial or "Android 设备"
        model = info.get("model") or (d.model or "").replace("_", " ")
        if model:
            sub = f"型号 {model}"
        else:
            sub = " · ".join(x for x in (
                d.brand.title() if d.brand else "",
                f"Android {d.android}" if d.android else "",
                f"SDK {d.sdk}" if d.sdk else "",
            ) if x) or "正在读取设备信息…"
        return title, sub

    def _update_device_card(self, d=None, info: dict = None):
        d = d or self.active
        if d is None:
            return
        if info is None and self._info and self._info.get("serial") == d.serial:
            info = self._info
        title, sub = self._device_card_texts(d, info)
        self.sidebar.device_card.set_state("connected", title, sub)
        info = info or {}
        model = info.get("model") or (d.model or "").replace("_", " ")
        tip = [title, f"型号 {model}" if model else "",
               f"{d.brand.title() if d.brand else ''} · Android {d.android or '—'} · SDK {d.sdk or '—'}".strip(" ·"),
               " · ".join(x for x in (d.abi, d.resolution) if x), f"序列号 {d.serial}",
               "点击查看设备列表"]
        self.sidebar.device_card.setToolTip("\n".join(t for t in tip if t.strip()))

    def _on_props(self, token: int, serial: str, props: dict):
        if self._destroyed or token != self.sid or self.active is None or self.active.serial != serial:
            return
        self.active = replace(self.active, **props)
        d = self.active
        self._update_device_card(d)
        for page in self._info_pages():
            page.set_device(d, True)
        self._refresh_profile_page()

    def _on_packages(self, token: int, serial: str, req: int, payload: tuple):
        if self._destroyed or token != self.sid or req != self._data_req:
            return
        if self.active is None or self.active.serial != serial:
            return
        apps, tasks = payload
        self._loading_list = False
        self._detail_fetching.clear()
        self.apps_page.set_loading(False)
        self.apps = apps
        self._apps_by_pkg = {a.package: a for a in apps}
        self._update_sidebar_counts()
        self.apps_page.set_state("normal")
        self._apply_scope_rows()
        self._refresh_profile_page()
        self._start_details_load(token, serial, req)
        self._start_meta_load(token, serial, tasks)

    def _on_packages_error(self, token: int, serial: str, req: int, err: str):
        if self._destroyed or token != self.sid or req != self._data_req:
            return
        self._loading_list = False
        self.apps_page.set_loading(False)
        self.apps_page.set_state("error", err)
        self._log("error", "读取应用列表失败", "", err)
        self._refresh_profile_page()

    def _start_details_load(self, token: int, serial: str, req: int):
        if self.service is None:
            return
        submit(self.control_pool, self.service.load_all_details,
               lambda details, t=token, s=serial, r=req: self._on_details(t, s, r, details),
               lambda err, t=token, s=serial, r=req: self._on_details_error(t, s, r, err), serial)

    def _on_details(self, token: int, serial: str, req: int, details: dict):
        if self._destroyed or token != self.sid or req != self._data_req:
            return
        if self.active is None or self.active.serial != serial:
            return
        items = {}
        for app in self.apps:
            d = details.get(app.package)
            if d is None:
                continue
            if not d.version_code:
                d.version_code = app.version_code
            app.apply_detail(d)
            items[app.package] = (app.version_code or d.version_code, d)
        if items:
            self._submit_io(self.store.remember_details, serial, items)
        self.apps_page.refresh_all()
        self.profile_page.refresh()

    META_WORKERS = 4

    def _submit_io(self, fn, *args):
        submit(self.io_pool, fn, None, None, *args)

    def _start_meta_load(self, token: int, serial: str, tasks: list):
        self._flush_meta_writes()
        self._reset_meta_ui()
        self._meta_gen += 1
        gen = self._meta_gen
        self._meta_active = 0
        self._meta_queue = []
        if self.service is None or not tasks:
            return
        pkgs = [t[0] for t in tasks]
        self._meta_queue = [(gen, token, serial, pkg, vc, path, want_name, want_icon)
                            for (pkg, vc, path, want_name, want_icon) in tasks]
        self.apps_page.refresh_rows(pkgs)
        self.profile_page.refresh_rows(pkgs)
        self._pump_meta_queue()

    def _prioritize_meta_queue(self):
        if not self._meta_queue or not self.apps_page.isVisible():
            return
        order = self.apps_page.visible_packages()
        if not order:
            return
        rank = {p: i for i, p in enumerate(order)}
        big = len(order) + 10000
        self._meta_queue.sort(key=lambda it: rank.get(it[3], big))

    def _pump_meta_queue(self):
        if self._destroyed or self.service is None:
            return
        self._prioritize_meta_queue()
        svc = self.service
        while self._meta_active < self.META_WORKERS and self._meta_queue:
            item = self._meta_queue.pop(0)
            gen, token, serial, pkg, vc, path, want_name, want_icon = item
            if gen != self._meta_gen or token != self.sid:
                continue
            self._meta_active += 1
            submit(self.meta_pool, self._meta_job,
                   lambda meta, it=item: self._on_meta_job_done(it, meta),
                   lambda _err, it=item: self._on_meta_job_done(it, None),
                   svc, gen, token, serial, pkg, path, want_icon)

    def _meta_job(self, svc, gen: int, token: int, serial: str, pkg: str, path: str, want_icon: bool):
        if self._destroyed or gen != self._meta_gen or token != self.sid:
            return None
        try:
            return svc.fetch_meta(serial, pkg, path, want_icon=want_icon)
        except Exception:  # noqa: BLE001
            return None

    def _on_meta_job_done(self, item: tuple, meta):
        gen, token, serial, pkg, vc, path, want_name, want_icon = item
        if self._destroyed:
            return
        current = (gen == self._meta_gen and token == self.sid)
        if current:
            if self._meta_active > 0:
                self._meta_active -= 1
            if self.active is not None and self.active.serial == serial:
                m = meta or {}
                name = (m.get("name") or "") if want_name else ""
                icon = (m.get("icon") or None) if want_icon else None
                self._on_app_meta(token, serial, pkg, vc, name, icon, m.get("icon_mime") or "")
        self._pump_meta_queue()

    def _on_app_meta(self, token: int, serial: str, pkg: str, vc: int, name: str, icon, mime: str):
        if self._destroyed or token != self.sid or self.active is None or self.active.serial != serial:
            return
        app = self._apps_by_pkg.get(pkg)
        if app is None:
            return
        if vc and app.version_code and vc != app.version_code:
            return
        app.name_pending = False
        icon_b = bytes(icon) if icon else None
        changed = False
        if name:
            app.name = name
            changed = True
        if icon_b:
            app.icon_bytes = icon_b
            app.icon_mime = mime or "image/png"
            changed = True
        if changed:
            self._meta_write_buf.append({
                "serial": serial, "package": pkg, "version_code": vc, "name": name or "",
                "icon": icon_b, "icon_mime": mime or ("image/png" if icon_b else ""),
            })
            if len(self._meta_write_buf) >= 16 or (self._meta_active == 0 and not self._meta_queue):
                self._flush_meta_writes()
            else:
                if self._meta_write_timer is None:
                    self._meta_write_timer = QTimer(self)
                    self._meta_write_timer.setSingleShot(True)
                    self._meta_write_timer.timeout.connect(self._flush_meta_writes)
                self._meta_write_timer.start(150)
        self._queue_meta_ui(pkg)
        if self._meta_active == 0 and not self._meta_queue:
            self._flush_meta_ui()
            self._flush_meta_writes()

    def _reset_meta_ui(self):
        self._meta_ui_dirty.clear()
        if self._meta_ui_timer is not None:
            self._meta_ui_timer.stop()

    def _queue_meta_ui(self, pkg: str):
        self._meta_ui_dirty.add(pkg)
        if self._meta_ui_timer is None:
            self._meta_ui_timer = QTimer(self)
            self._meta_ui_timer.setSingleShot(True)
            self._meta_ui_timer.timeout.connect(self._flush_meta_ui)
        if not self._meta_ui_timer.isActive():
            self._meta_ui_timer.start(90)

    def _flush_meta_ui(self):
        if self._destroyed:
            return
        if self._meta_ui_timer is not None:
            self._meta_ui_timer.stop()
        dirty, self._meta_ui_dirty = self._meta_ui_dirty, set()
        if not dirty or self.active is None:
            return
        if self.apps_page.isVisible():
            self.apps_page.refresh_rows(dirty)
        if self.profile_page.isVisible():
            self.profile_page.refresh_rows(dirty)

    def _flush_meta_writes(self):
        if self._meta_write_timer is not None:
            self._meta_write_timer.stop()
        buf, self._meta_write_buf = self._meta_write_buf, []
        if not buf:
            return
        by_serial: dict = {}
        for item in buf:
            serial = item.get("serial") or ""
            by_serial.setdefault(serial, []).append(item)
        for serial, rows in by_serial.items():
            if serial:
                self._submit_io(self.store.update_app_meta_batch, serial, rows)

    def _on_details_error(self, token: int, serial: str, req: int, err: str):
        if self._destroyed or token != self.sid or req != self._data_req:
            return
        for app in self.apps_page.selected_apps():
            if app.detail is None:
                self._fetch_single_detail(app.package)

    def reload_packages(self):
        if self._destroyed:
            return
        if self.service is None:
            self._recheck()
            return
        if self.active is None or not self.active.online:
            self._recheck()
            return
        if self._busy or self._loading_list:
            return
        serial = self.active.serial
        token = self.sid
        self._flush_meta_writes()
        self._reset_meta_ui()
        self._meta_queue.clear()
        self._meta_active = 0
        self._meta_gen += 1
        self._data_req += 1
        req = self._data_req
        self._loading_list = True
        self.apps_page.set_loading(True)
        if not self.apps:
            self.apps_page.set_state("loading")
        self._refresh_profile_page()
        d = self.active
        device_dict = {
            "serial": d.serial, "brand": d.brand, "model": d.model, "market": d.market,
            "android": d.android, "sdk": d.sdk, "abi": d.abi, "resolution": d.resolution,
        }
        submit(self.control_pool, self._load_session_job,
               lambda payload, t=token, s=serial, r=req: self._on_packages(t, s, r, payload),
               lambda err, t=token, s=serial, r=req: self._on_packages_error(t, s, r, err),
               serial, device_dict)

    def _on_selection_changed(self, apps: list):
        for app in apps:
            if app.detail is None:
                self._fetch_single_detail(app.package)

    def _fetch_single_detail(self, pkg: str):
        if self.service is None or self.active is None or not self.active.online:
            return
        if pkg in self._detail_fetching:
            return
        serial = self.active.serial
        token = self.sid
        self._detail_fetching.add(pkg)
        self.apps_page.set_detail_loading(pkg, True)
        submit(self.control_pool, self.service.load_detail,
               lambda detail, t=token, s=serial, p=pkg: self._on_single_detail(t, s, p, detail),
               lambda _e, t=token, p=pkg: self._on_single_detail(t, "", p, None), serial, pkg)

    def _on_single_detail(self, token: int, serial: str, pkg: str, detail):
        if token != self.sid:
            return
        self._detail_fetching.discard(pkg)
        if self._destroyed or self.active is None or self.active.serial != serial:
            return
        self.apps_page.set_detail_loading(pkg, False)
        if detail is not None:
            app = next((a for a in self.apps if a.package == pkg), None)
            if app is not None:
                if detail.version_code and app.version_code and detail.version_code != app.version_code:
                    self.apps_page.apply_detail(pkg)
                    return
                if not detail.version_code:
                    detail.version_code = app.version_code
                app.apply_detail(detail)
                self._submit_io(self.store.remember_details, self.active.serial,
                                {pkg: (app.version_code, detail)})
        self.apps_page.apply_detail(pkg)

    def _log(self, kind: str, title: str, cmd: str = "", output: str = ""):
        self.logs_page.add_entry(LogEntry(datetime.now().strftime("%H:%M:%S"), kind, title, cmd, output))

    def _copy_logs(self):
        if not self.logs_page.entries:
            return
        QApplication.clipboard().setText(self.logs_page.plain_text())
        self.toast.show_message(f"已复制 {len(self.logs_page.entries)} 条记录", "success")

    def _clear_logs(self):
        if not self.logs_page.entries:
            return
        self.logs_page.clear()
        self.toast.show_message("已清空操作记录", "info")

    def _make_menu(self) -> QMenu:
        m = QMenu(self)
        m.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        m.setAttribute(Qt.WA_TranslucentBackground, True)
        return m

    def _add_action(self, menu: QMenu, text: str, icon_name: str, slot, enabled: bool = True):
        act = menu.addAction(icons.icon(icon_name, 15, T.TEXT2), text)
        act.setEnabled(enabled)
        if enabled:
            act.triggered.connect(lambda checked=False: slot())
        return act

    def _show_menu(self, kind: str, global_pos):
        if kind == "more":
            menu = self._make_menu()
            self._add_action(menu, "刷新列表", "refresh", self.reload_packages)
            menu.addSeparator()
            has_rows = self.apps_page.proxy.rowCount() > 0
            has_sel = bool(self.apps_page.selected_apps())
            self._add_action(menu, "全选", "check-circle", self.apps_page.select_all, has_rows)
            self._add_action(menu, "取消选择", "xmark", self.apps_page.clear_selection, has_sel)
            menu.addSeparator()
            self._add_action(menu, "操作记录", "clock", lambda: self.navigate("logs"))
            menu.exec(global_pos)
            return
        selected = self.apps_page.selected_apps()
        menu = self._make_menu()
        if kind == "row":
            self._build_selection_menu(menu, selected, include_open=True)
        elif kind == "more_bottom":
            self._build_selection_menu(menu, selected, include_open=True)
        elif kind == "background":
            has_rows = self.apps_page.proxy.rowCount() > 0
            self._add_action(menu, "全选", "check-circle", self.apps_page.select_all, has_rows)
            self._add_action(menu, "刷新列表", "refresh", self.reload_packages)
        menu.exec(global_pos)

    def _build_selection_menu(self, menu: QMenu, selected: list, include_open: bool = True):
        n = len(selected)
        usable = [a for a in selected if not a.risk_info.is_protected]
        if include_open:
            self._add_action(menu, "打开应用", "arrow-up-right", lambda: self._run_simple("launch", selected), n > 0)
            self._add_action(menu, "强制停止", "octagon", lambda: self._run_simple("force_stop", selected), n > 0)
            menu.addSeparator()
        self._add_action(menu, "启用", "play", lambda: self._run_batch("enable", selected),
                         any(not a.enabled for a in usable))
        self._add_action(menu, "停用", "pause", lambda: self._run_batch("disable", selected),
                         any(a.enabled for a in usable))
        self._add_action(menu, "卸载", "trash", lambda: self._run_batch("uninstall", selected), bool(usable))
        menu.addSeparator()
        self._add_action(menu, "复制包名", "copy", lambda: self._copy_packages(selected), n > 0)
        self._add_action(menu, "导出 APK…", "share", lambda: self._export_apks(selected), n > 0)

    def _on_page_action(self, action: str, selected: list):
        if action == "more":
            btn = self.apps_page.bottom.btn_more
            pos = btn.mapToGlobal(QPoint(btn.width() - 210, -6))
            self._show_menu("more_bottom", pos)
            return
        if action in ("enable", "disable", "uninstall"):
            self._run_batch(action, selected)

    def _set_busy(self, busy: bool):
        self._busy = bool(busy)
        self.apps_page.bottom.set_busy(self._busy)
        self.profile_page.set_busy(self._busy)
        self.apps_page.btn_refresh.setEnabled(not self._busy)
        self.apps_page.btn_more.setEnabled(not self._busy)

    def _on_progress(self, current: int, total: int):
        if self._busy:
            self.busy_hud.set_text(f"正在{self._busy_verb} {current} / {total}…")

    def _guard_busy(self) -> bool:
        if self._busy:
            self.toast.show_message("有操作正在进行，请稍候", "info")
            return False
        if self.active is None or not self.active.online or self.service is None:
            self.toast.show_message("设备未连接", "error")
            return False
        return True

    def _run_batch(self, action: str, selected: list, confirmed: bool = False):
        if not self._guard_busy():
            return
        if action == "enable":
            targets = [a for a in selected if not a.enabled]
            if not targets:
                self.toast.show_message("所选应用均为已启用状态", "info")
                return
        elif action == "disable":
            targets = [a for a in selected if a.enabled]
            if not targets:
                self.toast.show_message("所选应用均为已停用状态", "info")
                return
        else:
            targets = list(selected)
            if not targets:
                return
        blocked = [a for a in targets if a.risk_info.is_protected]
        if blocked:
            targets = [a for a in targets if not a.risk_info.is_protected]
            names = "、".join(a.package for a in blocked[:3]) + (" 等" if len(blocked) > 3 else "")
            if not targets:
                self.toast.show_message(f"受保护组件禁止操作：{names}", "error")
                return
            self.toast.show_message(f"已跳过 {len(blocked)} 个受保护组件：{names}", "info")
        if not confirmed and not self._confirm_batch(action, targets):
            return
        verb = {"enable": "启用", "disable": "停用", "uninstall": "卸载"}[action]
        fn = {"enable": self.service.enable, "disable": self.service.disable,
              "uninstall": self.service.uninstall}[action]
        serial = self.active.serial
        token = self.sid
        n = len(targets)

        def job():
            results = []
            for i, app in enumerate(targets):
                self.progress.emit(i + 1, n)
                try:
                    results.append(fn(serial, app.package))
                except Exception as exc:  # noqa: BLE001
                    results.append(OpResult(False, f"{verb} {app.package}", "", "", str(exc)))
            return results

        self._busy_verb = verb
        self._set_busy(True)
        self.busy_hud.start(f"正在{verb} 1 / {n}…")
        submit(self.control_pool, job,
               lambda results, t=token, v=verb: self._on_batch_done(t, v, results),
               lambda err, t=token, v=verb: self._on_batch_done(t, v, [OpResult(False, v, "", "", err)]))

    def _confirm_batch(self, action: str, targets: list) -> bool:
        n = len(targets)
        pkgs = [a.package for a in targets]
        has_system = any(a.system for a in targets)
        icon = None
        if n == 1:
            try:
                first_app = next((a for a in self.apps if a.package == pkgs[0]), None)
                icon = T.icon_pixmap(pkgs[0], 52, self.devicePixelRatioF() or 1.0,
                                     first_app.icon_bytes if first_app else b"")
            except Exception:  # noqa: BLE001
                icon = None
        if action == "uninstall":
            title = f"卸载 {pkgs[0]}？" if n == 1 else f"卸载选中的 {n} 个应用？"
            msg = ("将从当前用户（User 0）卸载该应用，系统分区中的原始 APK 不会被删除。"
                   if n == 1 else
                   f"将从当前用户（User 0）卸载以下 {n} 个应用，系统分区中的原始 APK 不会被删除。")
            if has_system:
                msg += "\n其中包含系统应用：卸载仅对当前用户生效，重新安装系统更新或恢复出厂设置后可恢复。"
            risky = [a for a in targets if a.risk_info.is_risky]
            if risky:
                msg += f"\n其中 {len(risky)} 个为高风险应用（{'、'.join(a.package for a in risky[:3])}{' 等' if len(risky) > 3 else ''}），卸载可能破坏系统功能。"
            return confirm(self, title, msg, confirm_text="卸载", destructive=True, kind="warn",
                           details_html=bullets_html(pkgs) if n > 1 else "", icon_pixmap=icon, width=420)
        if action == "disable":
            title = f"停用 {pkgs[0]}？" if n == 1 else f"停用选中的 {n} 个应用？"
            msg = ("停用后应用会从桌面隐藏且无法运行，但不会被卸载，可随时在本工具中重新启用。"
                   if n == 1 else
                   f"停用后这些应用会从桌面隐藏且无法运行，但不会被卸载，可随时重新启用。")
            if has_system:
                msg += "\n其中包含系统应用：停用可能影响部分系统功能，请谨慎操作。"
            risky = [a for a in targets if a.risk_info.is_risky]
            if risky:
                msg += f"\n其中 {len(risky)} 个为高风险应用（{'、'.join(a.package for a in risky[:3])}{' 等' if len(risky) > 3 else ''}），停用可能破坏系统功能。"
            return confirm(self, title, msg, confirm_text="停用", destructive=bool(risky), kind="warn",
                           details_html=bullets_html(pkgs) if n > 1 else "", icon_pixmap=icon, width=420)
        title = f"启用 {pkgs[0]}？" if n == 1 else f"启用选中的 {n} 个应用？"
        msg = "启用后应用会恢复到桌面并可正常运行。"
        return confirm(self, title, msg, confirm_text="启用", destructive=False, kind="info",
                       details_html=bullets_html(pkgs) if n > 1 else "", icon_pixmap=icon, width=420)

    def _on_batch_done(self, token: int, verb: str, results: list):
        self._set_busy(False)
        self.busy_hud.stop()
        for r in results:
            self._log("success" if r.ok else "error", r.title, r.cmd, r.output)
        ok_n = sum(1 for r in results if r.ok)
        fail_n = len(results) - ok_n
        if fail_n == 0:
            notify(self, f"{verb}完成", f"已成功{verb} {ok_n} 个应用。", kind="success",
                   details_html=results_html(results), confirm_text="好", width=440)
        else:
            kind = "warn" if ok_n else "error"
            notify(self, f"{verb}未完全成功", f"成功 {ok_n} 个，失败 {fail_n} 个。", kind=kind,
                   details_html=results_html(results), confirm_text="好", width=440)
        if token == self.sid and self.active is not None and self.active.online:
            self.reload_packages()

    def _info_pages(self) -> tuple:
        return (self.device_info_page, self.system_info_page)

    def _begin_info_session(self, dev):
        serial = dev.serial
        self._info = None
        self._info_serial = serial
        self._info_cached = False
        self._info_loading = False
        self._info_req += 1
        cached = self.store.cached_device_info(serial)
        if cached:
            self._info = cached
            self._info_cached = True
        for page in self._info_pages():
            page.set_device(dev, True)
            page.clear()
            page.set_device(dev, True)
            if cached:
                page.set_info(cached, cached=True)
        self._load_device_info()

    def _sync_info_pages(self):
        active = self.active
        online = bool(active is not None and active.online)
        for page in self._info_pages():
            page.set_device(active, online)
            if not online:
                if self._info is None:
                    page.clear()
                if active is None:
                    page.set_state("no_device")
                else:
                    page.set_state("unauthorized" if active.state == "unauthorized" else "offline")
            elif self._info is not None and self._info.get("serial") == active.serial:
                page.set_info(self._info, cached=self._info_cached)
                if self._info_loading:
                    page.set_loading(True)
            elif self._info_loading:
                page.set_state("info_loading")

    def _load_device_info(self, force: bool = False):
        if self._destroyed:
            return
        if self.service is None or self.active is None or not self.active.online:
            self._sync_info_pages()
            return
        if self._info_loading and not force:
            return
        serial = self.active.serial
        token = self.sid
        self._info_loading = True
        self._info_req += 1
        req = self._info_req
        for page in self._info_pages():
            page.set_device(self.active, True)
            if self._info is not None and self._info.get("serial") == serial:
                page.set_info(self._info, cached=self._info_cached)
                page.set_loading(True)
            else:
                page.clear()
                page.set_device(self.active, True)
                page.set_state("info_loading")
        submit(self.control_pool, self.service.device_info,
               lambda info, t=token, s=serial, r=req: self._on_device_info(t, s, r, info),
               lambda err, t=token, s=serial, r=req: self._on_device_info_error(t, s, r, err), serial)

    def _on_device_info(self, token: int, serial: str, req: int, info: dict):
        if (self._destroyed or token != self.sid or req != self._info_req
                or self.active is None or self.active.serial != serial):
            return
        self._info_loading = False
        self._info = info
        self._info_serial = serial
        self._info_cached = False
        self._submit_io(self.store.save_device_info, serial, info)
        d = self.active
        updates = {}
        if info.get("android") and info["android"] != d.android:
            updates["android"] = info["android"]
        if info.get("sdk") and info["sdk"] != d.sdk:
            updates["sdk"] = info["sdk"]
        if info.get("brand") and info["brand"].lower() != (d.brand or "").lower():
            updates["brand"] = info["brand"]
        if info.get("name") and info["name"] != d.market:
            updates["market"] = info["name"]
        if info.get("model") and info["model"] != (d.model or "").replace("_", " "):
            updates["model"] = info["model"]
        if updates:
            self.active = replace(d, **updates)
            d = self.active
        self._update_device_card(d, info)
        for page in self._info_pages():
            page.set_device(d, True)
            page.set_info(info, cached=False)
        self._refresh_profile_page()

    def _on_device_info_error(self, token: int, serial: str, req: int, err: str):
        if (self._destroyed or token != self.sid or req != self._info_req
                or self.active is None or self.active.serial != serial):
            return
        self._info_loading = False
        for page in self._info_pages():
            page.set_device(self.active, True)
            if self._info is not None and self._info.get("serial") == serial:
                page.set_info(self._info, cached=self._info_cached)
                page.set_loading(False)
            else:
                page.set_state("info_error", err or "请检查设备连接后重试")

    def _copy_info(self, kind: str):
        info = self._info
        if not info:
            self.toast.show_message("设备信息尚未读取完成", "info")
            return
        text = DI.section_text(info, kind)
        QApplication.clipboard().setText(text)
        label = "设备详情" if kind == "device" else "系统详情"
        self.toast.show_message(f"已复制{label}（{len(text)} 字）", "success")
        self._log("success", f"复制{label}", "", f"共 {len(text)} 个字符")

    def _export_info(self, kind: str):
        info = self._info
        if not info:
            self.toast.show_message("设备信息尚未读取完成", "info")
            return
        label = "设备详情" if kind == "device" else "系统详情"
        serial = self.active.serial if self.active is not None else info.get("serial", "")
        base_dir = self.store.get("export_dir") or self.store.exports_dir
        os.makedirs(base_dir, exist_ok=True)
        suggested = os.path.join(base_dir, f"{kind}-{safe_filename(serial)}-{datetime.now():%Y%m%d-%H%M%S}.json")
        path, _flt = QFileDialog.getSaveFileName(self, f"导出{label}", suggested, "JSON 文件 (*.json)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".json"
        try:
            with open(path, "w", encoding="utf-8") as fh:
                import json
                json.dump(info, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            self.toast.show_message(f"导出失败：{exc}", "error")
            return
        self._log("success", f"导出{label}", f"export -> {path}", f"{info.get('name', '')} · {info.get('fetched_at', '')}")
        self.toast.show_message(f"已导出{label} JSON", "success")

    def _refresh_profile_page(self):
        if not hasattr(self, "profile_page") or self.profile_page is None:
            return
        active = self.active
        online = bool(active is not None and active.online)
        self.profile_page.set_device(active, online)
        if active is None:
            state = self.apps_page._base_state
            if state == "normal":
                state = "no_device"
            self.profile_page.set_apps([], None, loading=False, state=state)
            return
        if not active.online:
            state = "unauthorized" if active.state == "unauthorized" else "offline"
            self.profile_page.set_apps([], self.store.load_profile(active.serial), loading=False, state=state)
            return
        loading = bool(self._loading_list and not self.apps)
        state = self.apps_page._base_state
        if state == "normal" or state == "error":
            profile = self.store.load_profile(active.serial)
            self.profile_page.set_apps(self.apps if state == "normal" else [], profile, loading=loading, state=state)
        else:
            profile = self.store.load_profile(active.serial)
            self.profile_page.set_apps([], profile, loading=loading, state=state or "loading")

    def _save_profile(self):
        if not self._guard_busy():
            return
        if not self.apps:
            self.toast.show_message("应用列表尚未加载完成", "info")
            return
        serial = self.active.serial
        snap = P.build_snapshot(serial, self.active, self.apps)
        try:
            path = self.store.save_profile(serial, snap)
        except OSError as exc:
            self.toast.show_message(f"保存失败：{exc}", "error")
            return
        cnt = P.profile_counts(snap)
        self._log("success", "保存设备档案", f"profile -> {path}",
                  f"共 {cnt['total']} 个应用：第三方 {cnt['third']}、系统 {cnt['system']}、"
                  f"已启用 {cnt['enabled']}、已停用 {cnt['disabled']}、受保护 {cnt['protected']}、高风险 {cnt['risky']}")
        self.toast.show_message(f"已保存设备档案（{cnt['total']} 个应用）", "success")
        self._refresh_profile_page()

    def _export_disabled(self):
        if not self._guard_busy():
            return
        disabled = [a for a in self.apps if not a.enabled]
        if not disabled:
            self.toast.show_message("当前没有已停用的应用可导出", "info")
            return
        base_dir = self.store.get("profile_dir") or self.store.exports_dir
        os.makedirs(base_dir, exist_ok=True)
        suggested = os.path.join(base_dir, P.default_export_name(self.active, self.active.serial))
        path, _flt = QFileDialog.getSaveFileName(
            self, "导出禁用软件名单", suggested, "文本名单 (*.txt);;JSON 名单 (*.json)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".txt"
        try:
            n = P.export_disabled_list(disabled, path, self.active.serial, self.active)
        except OSError as exc:
            self.toast.show_message(f"导出失败：{exc}", "error")
            return
        self._log("success", "导出禁用名单", f"export -> {path}", f"已导出 {n} 个已停用应用的包名")
        self.toast.show_message(f"已导出 {n} 个禁用包名", "success")

    def _import_disabled(self):
        if not self._guard_busy():
            return
        base_dir = self.store.get("profile_dir") or self.store.exports_dir
        start = base_dir if os.path.isdir(base_dir) else os.path.expanduser("~")
        path, _flt = QFileDialog.getOpenFileName(
            self, "导入禁用名单并批量禁用", start,
            "名单文件 (*.txt *.json *.list);;所有文件 (*)")
        if not path:
            return
        try:
            pkgs, meta = P.parse_list_file(path)
        except (OSError, ValueError) as exc:
            notify(self, "无法读取名单", str(exc), kind="error", confirm_text="好", width=400)
            return
        if not pkgs:
            notify(self, "名单为空", "没有在文件中找到有效的包名。", kind="info", confirm_text="好", width=400)
            return
        index = {a.package: a for a in self.apps}
        targets, already, missing, blocked = [], [], [], []
        for pkg in pkgs:
            app = index.get(pkg)
            if app is None:
                missing.append(pkg)
            elif app.risk_info.is_protected:
                blocked.append(pkg)
            elif not app.enabled:
                already.append(pkg)
            else:
                targets.append(app)
        risky_n = sum(1 for a in targets if a.risk_info.is_risky)
        rows = [
            f"<b>{len(pkgs)}</b> 个包名：待停用 <b>{len(targets)}</b> 个"
            f"（其中高风险 {risky_n} 个）",
            f"已停用 {len(already)} 个 · 本机不存在 {len(missing)} 个 · 受保护跳过 {len(blocked)} 个",
        ]
        details = "".join(f'<div style="margin: 1px 0;">{r}</div>' for r in rows)
        sample = [a.package for a in targets[:10]]
        if sample:
            details += bullets_html(sample + ([f"… 以及另外 {len(targets) - 10} 个"] if len(targets) > 10 else []))
        if blocked:
            details += f'<div style="color:{T.RED_TEXT}; margin-top:2px;">受保护组件已自动跳过：{html.escape("、".join(blocked[:4]))}{" 等" if len(blocked) > 4 else ""}</div>'
        if missing:
            details += f'<div style="color:{T.TEXT3};">本机无对应应用：{html.escape("、".join(missing[:4]))}{" 等" if len(missing) > 4 else ""}</div>'
        if not targets:
            notify(self, "没有需要停用的应用", "名单中所有可操作的应用均已是停用或受保护状态。",
                   kind="info", details_html=details, confirm_text="好", width=440)
            return
        if not confirm(self, f"按名单停用 {len(targets)} 个应用？",
                       f"将根据名单「{os.path.basename(path)}」批量停用以下应用（已停用的会自动跳过），可随时在本工具中重新启用。",
                       confirm_text="批量停用", destructive=bool(risky_n), kind="warn",
                       details_html=details, icon_pixmap=icons.pixmap("pause", 22, T.ORANGE), width=460):
            return
        self._log("info", "导入禁用名单", f"import <- {path}",
                  f"共 {len(pkgs)} 项：待停用 {len(targets)}、已停用 {len(already)}、不存在 {len(missing)}、受保护跳过 {len(blocked)}")
        self._run_batch("disable", targets, confirmed=True)

    def _on_profile_action(self, kind: str, selected: list):
        if kind == "more":
            btn = self.profile_page.bottom.btn_more
            pos = btn.mapToGlobal(QPoint(btn.width() - 210, -6))
            menu = self._make_menu()
            self._build_selection_menu(menu, selected, include_open=True)
            menu.exec(pos)
            return
        if kind in ("enable", "disable", "uninstall"):
            self._run_batch(kind, selected)

    def _run_simple(self, action: str, selected: list):
        if not self._guard_busy():
            return
        if not selected:
            return
        targets = list(selected)
        if action == "clear_data":
            pkgs = [a.package for a in targets]
            title = f"清除 {pkgs[0]} 的应用数据？" if len(pkgs) == 1 else f"清除选中的 {len(pkgs)} 个应用数据？"
            if not confirm(self, title, "将删除应用的全部本地数据（相当于恢复到刚安装的状态），此操作不可撤销。",
                           confirm_text="清除数据", destructive=True, kind="warn",
                           details_html=bullets_html(pkgs) if len(pkgs) > 1 else "", width=420):
                return
        verb, fn = {
            "force_stop": ("强制停止", self.service.force_stop),
            "clear_data": ("清除数据", self.service.clear_data),
            "launch": ("打开", self.service.launch),
        }[action]
        serial = self.active.serial
        token = self.sid
        n = len(targets)

        def job():
            results = []
            for i, app in enumerate(targets):
                self.progress.emit(i + 1, n)
                try:
                    results.append(fn(serial, app.package))
                except Exception as exc:  # noqa: BLE001
                    results.append(OpResult(False, f"{verb} {app.package}", "", "", str(exc)))
            return results

        self._busy_verb = verb
        self._set_busy(True)
        self.busy_hud.start(f"正在{verb} 1 / {n}…")
        submit(self.control_pool, job,
               lambda results, t=token, v=verb: self._on_simple_done(t, v, results),
               lambda err, t=token, v=verb: self._on_simple_done(t, v, [OpResult(False, v, "", "", err)]))

    def _on_simple_done(self, token: int, verb: str, results: list):
        self._set_busy(False)
        self.busy_hud.stop()
        for r in results:
            self._log("success" if r.ok else "error", r.title, r.cmd, r.output)
        ok_n = sum(1 for r in results if r.ok)
        fail_n = len(results) - ok_n
        if fail_n == 0:
            self.toast.show_message(results[0].message if len(results) == 1 else f"已{verb} {ok_n} 个应用", "success")
        else:
            notify(self, f"{verb}未完全成功", f"成功 {ok_n} 个，失败 {fail_n} 个。",
                   kind="warn" if ok_n else "error", details_html=results_html(results),
                   confirm_text="好", width=440)
        if verb == "清除数据" and ok_n and token == self.sid:
            pass

    def _copy_packages(self, selected: list):
        if not selected:
            return
        QApplication.clipboard().setText("\n".join(a.package for a in selected))
        self.toast.show_message(f"已复制 {len(selected)} 个包名", "success")

    def _export_apks(self, selected: list):
        if not self._guard_busy() or not selected:
            return
        start_dir = self.store.get("export_dir") or os.path.expanduser("~")
        dest = QFileDialog.getExistingDirectory(self, "选择 APK 导出目录", start_dir)
        if not dest:
            return
        self.store.set("export_dir", dest)
        serial = self.active.serial
        token = self.sid
        targets = [a.package for a in selected]
        n = len(targets)

        def job():
            results = []
            for i, pkg in enumerate(targets):
                self.progress.emit(i + 1, n)
                try:
                    results.append(self.service.pull_apk(serial, pkg, dest))
                except Exception as exc:  # noqa: BLE001
                    results.append(OpResult(False, f"导出 APK · {pkg}", "", "", str(exc)))
            return results

        self._busy_verb = "导出"
        self._set_busy(True)
        self.busy_hud.start(f"正在导出 1 / {n}…")
        submit(self.control_pool, job,
               lambda results, t=token: self._on_export_done(t, results),
               lambda err, t=token: self._on_export_done(t, [OpResult(False, "导出 APK", "", "", err)]))

    def _on_export_done(self, token: int, results: list):
        self._set_busy(False)
        self.busy_hud.stop()
        for r in results:
            self._log("success" if r.ok else "error", r.title, r.cmd, r.output)
        ok_n = sum(1 for r in results if r.ok)
        fail_n = len(results) - ok_n
        if fail_n == 0:
            self.toast.show_message(f"已导出 {ok_n} 个应用的 APK", "success")
        else:
            notify(self, "导出未完全成功", f"成功 {ok_n} 个，失败 {fail_n} 个。",
                   kind="warn" if ok_n else "error", details_html=results_html(results),
                   confirm_text="好", width=460)

    def _choose_apk(self):
        start_dir = self.store.get("last_apk_dir") or os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "选择 APK 安装包", start_dir,
                                              "Android 安装包 (*.apk);;所有文件 (*)")
        if not path:
            return
        self._accept_apk(path)

    def _accept_apk(self, path: str):
        if not path.lower().endswith(".apk"):
            self.toast.show_message("请选择 .apk 文件", "error")
            return
        if not os.path.isfile(path):
            self.toast.show_message("文件不存在或无法读取", "error")
            return
        self.navigate("install")
        self.install_page.set_file(path)

    def _on_apk_changed(self, path: str):
        if path:
            self.store.set("last_apk_dir", os.path.dirname(path))

    def _start_install(self, path: str, reinstall: bool, downgrade: bool):
        if self._busy or self.service is None or self.active is None:
            return
        if not os.path.isfile(path):
            self.install_page.show_result(False, "APK 文件不存在或已被移动", "")
            return
        serial = self.active.serial
        token = self.sid
        name = os.path.basename(path)
        self._busy = True
        self._set_busy(True)
        self.busy_hud.start(f"正在安装 {name}…")
        submit(self.control_pool, self.service.install_apk,
               lambda res, t=token: self._on_install_done(t, res),
               lambda err, t=token: self._on_install_done(
                   t, OpResult(False, f"安装 {name}", "", err, err)),
               serial, path, reinstall, downgrade)

    def _on_install_done(self, token: int, res: OpResult):
        self._busy = False
        self._set_busy(False)
        self.busy_hud.stop()
        self._log("success" if res.ok else "error", res.title, res.cmd, res.output)
        if self.stack.currentWidget() is self.install_page:
            self.install_page.show_result(res.ok, res.message, res.output)
        if res.ok:
            self.toast.show_message("安装成功", "success")
        if token == self.sid and self.active is not None and self.active.online:
            self.reload_packages()

    def _on_inspector_toggled(self, on: bool):
        self.store.set("inspector", bool(on))

    def _toggle_inspector(self):
        self.navigate(self.scope) if self.stack.currentWidget() is not self.apps_page else None
        self.apps_page.set_inspector_visible(not self.apps_page.inspector.isVisible())
        self._on_inspector_toggled(self.apps_page.inspector.isVisible())

    def _focus_search(self):
        if self.stack.currentWidget() is not self.apps_page:
            self.navigate(self.scope)
        self.apps_page.focus_search()

    def _apk_from_event(self, e) -> str:
        md = e.mimeData()
        if not md.hasUrls():
            return ""
        for url in md.urls():
            local = url.toLocalFile()
            if local.lower().endswith(".apk") and os.path.isfile(local):
                return local
        return ""

    def dragEnterEvent(self, e):
        if self._apk_from_event(e):
            e.acceptProposedAction()
            if self.stack.currentWidget() is not self.install_page and not self._busy:
                self.navigate("install")
            self.install_page.drop.set_drag_active(True)
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self.install_page.drop.set_drag_active(False)

    def dropEvent(self, e):
        self.install_page.drop.set_drag_active(False)
        path = self._apk_from_event(e)
        if path and not self._busy:
            e.acceptProposedAction()
            self._accept_apk(path)

    def _refresh_storage_page(self):
        if not hasattr(self, "storage_page") or self.storage_page is None:
            return
        self.storage_page.set_paths(self.store.paths.summary())
        self.storage_page.set_stats(self.store.cache_stats())

    def _open_cache_dir(self):
        cache_dir = self.store.paths.cache_dir
        try:
            os.makedirs(cache_dir, exist_ok=True)
        except OSError as exc:
            self.toast.show_message(f"无法创建缓存目录：{exc}", "error")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(cache_dir)):
            self.toast.show_message("无法打开缓存目录", "error")

    def _clear_cache(self):
        stats = self.store.cache_stats()
        if int(stats.get("files", 0)) <= 0:
            self.toast.show_message("缓存目录已是空的", "info")
            return
        if confirm(self, "清理全部缓存？",
                   f"将删除 cache 目录中的 {stats.get('files', 0)} 个缓存文件（{DI.format_bytes(stats.get('bytes', 0)) or '0 B'}）。"
                   "设备档案与应用名称/图标数据库不会受影响，再次连接设备时会自动重新生成缓存。",
                   confirm_text="清理缓存", destructive=True, kind="warn",
                   icon_pixmap=icons.pixmap("trash", 22, T.ORANGE), width=430):
            self.storage_page.set_busy(True)
            submit(self.io_pool, self.store.clear_cache, self._on_cache_cleared, self._on_cache_clear_error)

    def _on_cache_cleared(self, result: dict):
        if self._destroyed:
            return
        self.storage_page.set_busy(False)
        self._refresh_storage_page()
        errors = result.get("errors") or []
        freed = DI.format_bytes(result.get("bytes", 0)) or "0 B"
        if errors:
            self._log("warn", "清理缓存", "", "; ".join(errors))
            self.toast.show_message(f"部分缓存未能删除：{errors[0]}", "error")
        else:
            self._log("success", "清理缓存", f"clear cache -> {self.store.paths.cache_dir}",
                      f"删除 {result.get('files', 0)} 个文件，释放 {freed}")
            self.toast.show_message(f"已清理 {result.get('files', 0)} 个缓存文件（{freed}）", "success")

    def _on_cache_clear_error(self, err: str):
        if self._destroyed:
            return
        self.storage_page.set_busy(False)
        self._refresh_storage_page()
        self.toast.show_message(f"清理缓存失败：{err}", "error")

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            if self.stack.currentWidget() is self.apps_page:
                if self.apps_page.search.text():
                    self.apps_page.clear_search()
                    return
                if self.apps_page.selected_apps():
                    self.apps_page.clear_selection()
                    return
        if e.key() == Qt.Key_F5:
            self.reload_packages()
            return
        super().keyPressEvent(e)

    def closeEvent(self, e):
        self._destroyed = True
        self.sid += 1
        self._data_req += 1
        self._info_req += 1
        self._meta_gen += 1
        self._reset_meta_ui()
        self._meta_queue.clear()
        if self.client is not None:
            try:
                self.client.cancel_all()
            except Exception:  # noqa: BLE001
                pass
        self._flush_meta_writes()
        if self._poll_timer is not None:
            self._poll_timer.stop()
        geo = self._normal_geo if (self._zoomed and self._normal_geo is not None) else self.geometry()
        self.store.set("bounds", [geo.x(), geo.y(), geo.width(), geo.height()])
        self.store.set("sidebar_w", int(self.sidebar.width()))
        self.store.save()
        try:
            self.io_pool.waitForDone(1500)
        except Exception:  # noqa: BLE001
            pass
        for pool in (self.poll_pool, self.meta_pool, self.control_pool):
            try:
                pool.clear()
            except Exception:  # noqa: BLE001
                pass
        for pool in (self.poll_pool, self.meta_pool, self.control_pool):
            try:
                pool.waitForDone(400)
            except Exception:  # noqa: BLE001
                pass
        super().closeEvent(e)
