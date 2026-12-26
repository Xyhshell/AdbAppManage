from __future__ import annotations

import os
import shutil
import sys

PROJECT_NAME = "AdbAppManage"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> str:
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def data_root() -> str:
    override = os.environ.get("ADBAPP_HOME", "").strip().strip('"')
    if override:
        return os.path.abspath(os.path.expanduser(override))
    return app_dir()


class AppPaths:
    def __init__(self, root: str = None):
        self.root = os.path.abspath(root or data_root())
        self.config_file = os.path.join(self.root, "config.json")

        self.cache_dir = os.path.join(self.root, "cache")
        self.details_dir = os.path.join(self.cache_dir, "details")
        self.info_dir = os.path.join(self.cache_dir, "info")
        self.tmp_dir = os.path.join(self.cache_dir, "tmp")

        self.data_dir = os.path.join(self.root, "data")
        self.devices_dir = os.path.join(self.data_dir, "devices")
        self.profiles_dir = os.path.join(self.data_dir, "profiles")
        self.exports_dir = os.path.join(self.data_dir, "exports")

    def ensure(self) -> "AppPaths":
        for path in (self.cache_dir, self.details_dir, self.info_dir, self.tmp_dir,
                     self.data_dir, self.devices_dir, self.profiles_dir, self.exports_dir):
            os.makedirs(path, exist_ok=True)
        return self

    def summary(self) -> dict:
        return {
            "root": self.root,
            "config": self.config_file,
            "cache": self.cache_dir,
            "details_cache": self.details_dir,
            "info_cache": self.info_dir,
            "temp": self.tmp_dir,
            "data": self.data_dir,
            "devices": self.devices_dir,
            "profiles": self.profiles_dir,
            "exports": self.exports_dir,
        }

    @staticmethod
    def _dir_stats(path: str) -> tuple:
        files = 0
        size = 0
        if not os.path.isdir(path):
            return files, size
        for base, _dirs, names in os.walk(path):
            for name in names:
                try:
                    st = os.stat(os.path.join(base, name), follow_symlinks=False)
                except OSError:
                    continue
                files += 1
                size += st.st_size
        return files, size

    def cache_stats(self) -> dict:
        total_files, total_size = self._dir_stats(self.cache_dir)
        parts = {}
        for key, path in (("details", self.details_dir),
                          ("info", self.info_dir),
                          ("tmp", self.tmp_dir)):
            files, size = self._dir_stats(path)
            parts[key] = {"files": files, "bytes": size}
        return {
            "path": self.cache_dir,
            "files": total_files,
            "bytes": total_size,
            "parts": parts,
        }

    def clear_cache(self) -> dict:
        freed_files = 0
        freed_bytes = 0
        errors = []
        if os.path.isdir(self.cache_dir):
            for name in os.listdir(self.cache_dir):
                target = os.path.join(self.cache_dir, name)
                files, size = self._dir_stats(target) if os.path.isdir(target) and not os.path.islink(target) else (1, 0)
                if not os.path.isdir(target) or os.path.islink(target):
                    try:
                        files, size = 1, os.path.getsize(target)
                    except OSError:
                        files, size = 1, 0
                try:
                    if os.path.isdir(target) and not os.path.islink(target):
                        shutil.rmtree(target)
                    else:
                        os.unlink(target)
                    freed_files += files
                    freed_bytes += size
                except OSError as exc:
                    errors.append(f"{name}: {exc}")
        self.ensure()
        return {"files": freed_files, "bytes": freed_bytes, "errors": errors}
