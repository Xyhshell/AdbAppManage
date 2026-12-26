from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from typing import Optional

from .adb import AppDetails
from .devdb import DeviceDB
from .paths import AppPaths

DEFAULT_CONFIG = {
    "adb_path": "",
    "scope": "third",
    "inspector": True,
    "bounds": None,
    "sidebar_w": 226,
    "last_apk_dir": "",
    "export_dir": "",
    "profile_dir": "",
    "reinstall": True,
    "downgrade": True,
}


def _atomic_write(path: str, data) -> None:
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp_", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _read_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def safe_filename(text: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", (text or "").strip())
    return clean.strip("._") or "device"


def _dedupe(items: dict) -> dict:
    out = {}
    for pkg, item in (items or {}).items():
        if not isinstance(item, dict):
            continue
        try:
            vc = int(item.get("vc", 0))
        except (TypeError, ValueError):
            vc = 0
        name = str(item.get("name", "") or "")
        if name:
            out[pkg] = (vc, name)
    return out


class Store:
    def __init__(self, base_dir: str = None):
        self.paths = AppPaths(base_dir).ensure()
        self.base_dir = self.paths.root
        self.config_path = self.paths.config_file
        self.cache_dir = self.paths.cache_dir
        self.profiles_dir = self.paths.profiles_dir
        self.exports_dir = self.paths.exports_dir

        self._lock = threading.RLock()
        self.config = dict(DEFAULT_CONFIG)
        self.config.update(_read_json(self.config_path, {}))
        self.devdb = DeviceDB(self.paths.devices_dir)

        self._migrate_legacy_cache()

    def _migrate_legacy_cache(self) -> None:
        legacy_names = os.path.join(self.cache_dir, "names.json")
        if os.path.isfile(legacy_names):
            legacy = _read_json(legacy_names, {})
            for serial, items in legacy.items():
                for pkg, (vc, name) in _dedupe(items if isinstance(items, dict) else {}).items():
                    self.devdb.seed_name(serial, pkg, vc, name)

        legacy_details = os.path.join(self.cache_dir, "details.json")
        if os.path.isfile(legacy_details):
            data = _read_json(legacy_details, {})
            for serial, bucket in data.items():
                if not isinstance(bucket, dict):
                    continue
                target = self._details_file(serial)
                if os.path.isfile(target):
                    continue
                clean = {}
                for pkg, item in bucket.items():
                    if isinstance(pkg, str) and isinstance(item, dict):
                        clean[pkg] = item
                if clean:
                    _atomic_write(target, clean)

    def get(self, key: str, default=None):
        return self.config.get(key, default)

    def set(self, key: str, value) -> None:
        if self.config.get(key) != value:
            self.config[key] = value

    def save(self) -> None:
        with self._lock:
            _atomic_write(self.config_path, self.config)

    def _details_file(self, serial: str) -> str:
        return os.path.join(self.paths.details_dir, f"{safe_filename(serial)}.json")

    def _info_file(self, serial: str) -> str:
        return os.path.join(self.paths.info_dir, f"{safe_filename(serial)}.json")

    def cached_details(self, serial: str) -> dict:
        with self._lock:
            raw = _read_json(self._details_file(serial), {})
        out = {}
        if not isinstance(raw, dict):
            return out
        for pkg, item in raw.items():
            if not isinstance(pkg, str) or not isinstance(item, dict):
                continue
            try:
                vc = int(item.get("vc", 0))
                out[pkg] = (vc, AppDetails.from_cache(item))
            except (TypeError, ValueError):
                continue
        return out

    def remember_details(self, serial: str, items: dict) -> None:
        if not items:
            return
        with self._lock:
            path = self._details_file(serial)
            bucket = _read_json(path, {})
            if not isinstance(bucket, dict):
                bucket = {}
            for pkg, pair in items.items():
                try:
                    vc, detail = pair
                except (TypeError, ValueError):
                    continue
                if isinstance(detail, AppDetails):
                    bucket[pkg] = detail.to_cache(int(vc or 0))
            _atomic_write(path, bucket)

    def clear_device_details(self, serial: str) -> None:
        with self._lock:
            try:
                os.remove(self._details_file(serial))
            except OSError:
                pass

    def save_cache(self) -> None:
        return None

    def cache_stats(self) -> dict:
        return self.paths.cache_stats()

    def clear_cache(self) -> dict:
        with self._lock:
            return self.paths.clear_cache()

    def device_meta(self, serial: str) -> dict:
        return self.devdb.merged_meta(serial)

    def sync_device_apps(self, serial: str, apps: list, device: dict = None) -> int:
        return self.devdb.sync_apps(serial, apps, device=device)

    def update_app_meta(self, serial: str, pkg: str, vc: int = 0, name: str = "",
                        icon: bytes = None, icon_mime: str = "") -> None:
        self.devdb.update_meta(serial, pkg, vc, name=name, icon=icon, icon_mime=icon_mime)

    def update_app_meta_batch(self, serial: str, items: list) -> None:
        self.devdb.update_meta_batch(serial, items)

    def cached_names(self, serial: str) -> dict:
        out = {}
        for pkg, rec in self.devdb.merged_meta(serial).items():
            if rec.get("name"):
                out[pkg] = (int(rec.get("version_code") or 0), rec["name"])
        return out

    def remember_names(self, serial: str, items: dict) -> None:
        rows = []
        for pkg, pair in items.items():
            try:
                vc, name = pair
            except (TypeError, ValueError):
                continue
            if name:
                rows.append({"package": pkg, "version_code": int(vc or 0), "name": name})
        if rows:
            self.devdb.update_meta_batch(serial, rows)

    def cached_device_info(self, serial: str) -> Optional[dict]:
        with self._lock:
            data = _read_json(self._info_file(serial), {})
        if not isinstance(data, dict) or data.get("serial") != serial:
            return None
        return data

    def save_device_info(self, serial: str, info: dict) -> None:
        with self._lock:
            data = dict(info)
            data["serial"] = serial
            _atomic_write(self._info_file(serial), data)

    def clear_device_info(self, serial: str) -> None:
        with self._lock:
            try:
                os.remove(self._info_file(serial))
            except OSError:
                pass

    def profile_path(self, serial: str) -> str:
        return os.path.join(self.profiles_dir, f"{safe_filename(serial)}.json")

    def load_profile(self, serial: str) -> Optional[dict]:
        with self._lock:
            data = _read_json(self.profile_path(serial), {})
        return data if isinstance(data, dict) and data.get("apps") else None

    def save_profile(self, serial: str, snapshot: dict, backup: bool = True) -> str:
        with self._lock:
            path = self.profile_path(serial)
            if backup and os.path.isfile(path):
                try:
                    os.replace(path, path + ".bak")
                except OSError:
                    pass
            _atomic_write(path, snapshot)
            return path

    def list_profiles(self) -> list:
        out = []
        try:
            names = os.listdir(self.profiles_dir)
        except OSError:
            return out
        for fn in names:
            if not fn.endswith(".json"):
                continue
            data = _read_json(os.path.join(self.profiles_dir, fn), {})
            if not isinstance(data, dict) or not data.get("apps"):
                continue
            device = data.get("device") or {}
            out.append({
                "serial": data.get("serial", ""),
                "saved_at": data.get("saved_at", ""),
                "device": device,
                "total": len(data.get("apps") or {}),
                "disabled": len((data.get("groups") or {}).get("disabled") or []),
            })
        out.sort(key=lambda x: x.get("saved_at", ""), reverse=True)
        return out


def timestamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")
