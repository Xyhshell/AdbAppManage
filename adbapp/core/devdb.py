from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time


def _safe_filename(text: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", (text or "").strip())
    return clean.strip("._") or "device"


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


_SCHEMA_VERSION = "1"

_DEVICE_SCHEMA = """
CREATE TABLE IF NOT EXISTS apps (
    package TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    version_code INTEGER NOT NULL DEFAULT 0,
    version_name TEXT NOT NULL DEFAULT '',
    system INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    risk TEXT NOT NULL DEFAULT '',
    icon BLOB,
    icon_mime TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_CATALOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog (
    package TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    version_code INTEGER NOT NULL DEFAULT 0,
    icon BLOB,
    icon_mime TEXT NOT NULL DEFAULT '',
    source_serial TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);
"""


class DeviceDB:
    def __init__(self, devices_dir: str):
        self.dir = os.path.abspath(devices_dir)
        os.makedirs(self.dir, exist_ok=True)
        self._lock = threading.RLock()
        self._ready: set = set()
        self.last_error = ""

    def device_path(self, serial: str) -> str:
        return os.path.join(self.dir, f"{_safe_filename(serial)}.db")

    def catalog_path(self) -> str:
        return os.path.join(self.dir, "_catalog.db")

    def _open(self, path: str, schema: str) -> sqlite3.Connection:
        conn = sqlite3.connect(path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        if path not in self._ready:
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
            except sqlite3.Error as exc:
                self._error(exc)
            conn.executescript(schema)
            conn.commit()
            self._ready.add(path)
        return conn

    def _error(self, exc: Exception) -> None:
        self.last_error = f"{type(exc).__name__}: {exc}"

    def _dev(self, serial: str) -> sqlite3.Connection:
        return self._open(self.device_path(serial), _DEVICE_SCHEMA)

    def _cat(self) -> sqlite3.Connection:
        return self._open(self.catalog_path(), _CATALOG_SCHEMA)

    def close(self) -> None:
        self._ready.clear()

    def sync_apps(self, serial: str, apps: list, device: dict = None) -> int:
        now = _now()
        rows = []
        for app in apps:
            rows.append((
                app.package, int(app.version_code or 0), app.version_name or "",
                1 if app.system else 0, 1 if app.enabled else 0,
                app.risk_level or "", now,
            ))
        with self._lock:
            conn = None
            try:
                conn = self._dev(serial)
                with conn:
                    conn.execute("CREATE TEMP TABLE IF NOT EXISTS sync_keep(package TEXT PRIMARY KEY)")
                    conn.execute("DELETE FROM sync_keep")
                    conn.executemany("INSERT OR IGNORE INTO sync_keep(package) VALUES (?)",
                                     [(r[0],) for r in rows])
                    conn.executemany(
                        "INSERT INTO apps(package, version_code, version_name, system, enabled, risk, updated_at) "
                        "VALUES (?,?,?,?,?,?,?) "
                        "ON CONFLICT(package) DO UPDATE SET "
                        "version_code=CASE WHEN excluded.version_code>0 THEN excluded.version_code "
                        "ELSE apps.version_code END, "
                        "version_name=CASE WHEN excluded.version_name!='' THEN excluded.version_name "
                        "ELSE apps.version_name END, "
                        "system=excluded.system, enabled=excluded.enabled, "
                        "risk=excluded.risk, updated_at=excluded.updated_at", rows)
                    conn.execute("DELETE FROM apps WHERE package NOT IN (SELECT package FROM sync_keep)")
                    if device:
                        kv = {"device": json.dumps(device, ensure_ascii=False, default=str),
                              "last_sync": now, "schema": _SCHEMA_VERSION}
                        conn.executemany(
                            "INSERT INTO kv(key, value) VALUES (?,?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", list(kv.items()))
            except sqlite3.Error as exc:
                self._error(exc)
            finally:
                if conn is not None:
                    conn.close()
        return len(rows)

    def update_meta(self, serial: str, pkg: str, version_code: int = 0, name: str = "",
                    icon: bytes = None, icon_mime: str = "", version_name: str = "",
                    system: bool = None, enabled: bool = None, risk: str = "") -> None:
        self.update_meta_batch(serial, [{
            "package": pkg, "version_code": version_code, "name": name, "icon": icon,
            "icon_mime": icon_mime, "version_name": version_name, "system": system,
            "enabled": enabled, "risk": risk,
        }])

    def update_meta_batch(self, serial: str, rows: list) -> None:
        if not rows:
            return
        now = _now()
        norm = []
        for r in rows:
            icon = r.get("icon")
            icon_b = bytes(icon) if icon else None
            mime = (r.get("icon_mime") or "").strip()
            if icon_b is not None and not mime:
                mime = "image/png"
            norm.append({
                "package": r["package"], "vc": int(r.get("version_code") or 0),
                "name": r.get("name") or "", "icon": icon_b, "mime": mime,
                "version_name": r.get("version_name") or "",
                "system": r.get("system"), "enabled": r.get("enabled"), "risk": r.get("risk") or "",
            })
        with self._lock:
            conn = None
            try:
                conn = self._dev(serial)
                with conn:
                    for r in norm:
                        pkg, vc, name = r["package"], r["vc"], r["name"]
                        icon_b, mime = r["icon"], r["mime"]
                        row = conn.execute(
                            "SELECT name, icon, icon_mime FROM apps WHERE package=?", (pkg,)).fetchone()
                        if row is None:
                            conn.execute(
                                "INSERT INTO apps(package, name, version_code, version_name, system, enabled, risk, "
                                "icon, icon_mime, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                (pkg, name, vc, r["version_name"],
                                 1 if r["system"] else 0,
                                 1 if (r["enabled"] is None or r["enabled"]) else 0,
                                 r["risk"], icon_b, mime, now))
                        else:
                            new_name = name if name else (row["name"] or "")
                            if icon_b is not None:
                                new_icon, new_mime = icon_b, mime
                            else:
                                new_icon, new_mime = row["icon"], row["icon_mime"] or ""
                            sets = ["name=?", "icon=?", "icon_mime=?", "updated_at=?"]
                            vals = [new_name, new_icon, new_mime, now]
                            if vc:
                                sets.append("version_code=?")
                                vals.append(vc)
                            if r["version_name"]:
                                sets.append("version_name=?")
                                vals.append(r["version_name"])
                            vals.append(pkg)
                            conn.execute(f"UPDATE apps SET {', '.join(sets)} WHERE package=?", vals)
            except sqlite3.Error as exc:
                self._error(exc)
            finally:
                if conn is not None:
                    conn.close()
            if not any(r["name"] or r["icon"] is not None for r in norm):
                return
            cat = None
            try:
                cat = self._cat()
                with cat:
                    for r in norm:
                        pkg, vc, name = r["package"], r["vc"], r["name"]
                        icon_b, mime = r["icon"], r["mime"]
                        if not (name or icon_b is not None):
                            continue
                        cur = cat.execute(
                            "SELECT name, icon, icon_mime FROM catalog WHERE package=?", (pkg,)).fetchone()
                        c_name = name if name else ((cur["name"] or "") if cur else "")
                        if icon_b is not None:
                            c_icon, c_mime = icon_b, mime
                        elif cur is not None:
                            c_icon, c_mime = cur["icon"], cur["icon_mime"] or ""
                        else:
                            c_icon, c_mime = None, ""
                        cat.execute(
                            "INSERT INTO catalog(package, name, version_code, icon, icon_mime, source_serial, updated_at) "
                            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(package) DO UPDATE SET "
                            "name=excluded.name, "
                            "version_code=CASE WHEN excluded.version_code>0 THEN excluded.version_code "
                            "ELSE catalog.version_code END, "
                            "icon=excluded.icon, icon_mime=excluded.icon_mime, "
                            "source_serial=excluded.source_serial, updated_at=excluded.updated_at",
                            (pkg, c_name, vc, c_icon, c_mime, serial, now))
            except sqlite3.Error as exc:
                self._error(exc)
            finally:
                if cat is not None:
                    cat.close()

    def seed_name(self, serial: str, pkg: str, version_code: int, name: str) -> None:
        if not name:
            return
        with self._lock:
            conn = None
            try:
                conn = self._dev(serial)
                with conn:
                    row = conn.execute("SELECT name FROM apps WHERE package=?", (pkg,)).fetchone()
                    if row is None:
                        conn.execute(
                            "INSERT INTO apps(package, name, version_code, updated_at) VALUES (?,?,?,?)",
                            (pkg, name, int(version_code or 0), _now()))
                    elif not row["name"]:
                        conn.execute("UPDATE apps SET name=?, version_code=?, updated_at=? WHERE package=?",
                                     (name, int(version_code or 0), _now(), pkg))
            except sqlite3.Error as exc:
                self._error(exc)
            finally:
                if conn is not None:
                    conn.close()
            cat = None
            try:
                cat = self._cat()
                with cat:
                    cur = cat.execute("SELECT name FROM catalog WHERE package=?", (pkg,)).fetchone()
                    if cur is None:
                        cat.execute(
                            "INSERT INTO catalog(package, name, version_code, source_serial, updated_at) "
                            "VALUES (?,?,?,?,?)", (pkg, name, int(version_code or 0), serial, _now()))
            except sqlite3.Error as exc:
                self._error(exc)
            finally:
                if cat is not None:
                    cat.close()

    def clear_device(self, serial: str) -> None:
        with self._lock:
            conn = None
            try:
                conn = self._dev(serial)
                with conn:
                    conn.execute("DELETE FROM apps")
            except sqlite3.Error as exc:
                self._error(exc)
            finally:
                if conn is not None:
                    conn.close()

    def device_meta(self, serial: str) -> dict:
        out = {}
        with self._lock:
            conn = None
            try:
                conn = self._dev(serial)
                for row in conn.execute(
                        "SELECT package, name, version_code, version_name, system, enabled, risk, icon, icon_mime "
                        "FROM apps"):
                    out[row["package"]] = {
                        "name": row["name"] or "",
                        "version_code": int(row["version_code"] or 0),
                        "version_name": row["version_name"] or "",
                        "system": bool(row["system"]),
                        "enabled": bool(row["enabled"]),
                        "risk": row["risk"] or "",
                        "icon": bytes(row["icon"]) if row["icon"] is not None else b"",
                        "icon_mime": row["icon_mime"] or "",
                    }
            except sqlite3.Error as exc:
                self._error(exc)
            finally:
                if conn is not None:
                    conn.close()
        return out

    def catalog_meta(self) -> dict:
        out = {}
        with self._lock:
            conn = None
            try:
                conn = self._cat()
                for row in conn.execute(
                        "SELECT package, name, version_code, icon, icon_mime, source_serial FROM catalog"):
                    out[row["package"]] = {
                        "name": row["name"] or "",
                        "version_code": int(row["version_code"] or 0),
                        "icon": bytes(row["icon"]) if row["icon"] is not None else b"",
                        "icon_mime": row["icon_mime"] or "",
                        "source_serial": row["source_serial"] or "",
                    }
            except sqlite3.Error as exc:
                self._error(exc)
            finally:
                if conn is not None:
                    conn.close()
        return out

    def merged_meta(self, serial: str) -> dict:
        cat = self.catalog_meta()
        dev = self.device_meta(serial)
        out = {}
        for pkg, d in dev.items():
            c = cat.get(pkg) or {}
            name = d["name"] or c.get("name", "")
            icon = d["icon"] or c.get("icon", b"")
            mime = d["icon_mime"] if d["icon"] else c.get("icon_mime", "")
            out[pkg] = dict(d, name=name, icon=icon, icon_mime=mime)
        return out

    def stats(self, serial: str) -> dict:
        with self._lock:
            conn = None
            try:
                conn = self._dev(serial)
                row = conn.execute(
                    "SELECT COUNT(*) c, SUM(CASE WHEN name!='' THEN 1 ELSE 0 END) n, "
                    "SUM(CASE WHEN icon IS NOT NULL THEN 1 ELSE 0 END) i FROM apps").fetchone()
                return {"total": int(row["c"] or 0), "named": int(row["n"] or 0), "icons": int(row["i"] or 0)}
            except sqlite3.Error:
                return {"total": 0, "named": 0, "icons": 0}
            finally:
                if conn is not None:
                    conn.close()

    def kv_get(self, serial: str, key: str) -> str:
        with self._lock:
            conn = None
            try:
                conn = self._dev(serial)
                row = conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
                return row["value"] if row is not None else ""
            except sqlite3.Error:
                return ""
            finally:
                if conn is not None:
                    conn.close()

    def kv_set(self, serial: str, key: str, value: str) -> None:
        with self._lock:
            conn = None
            try:
                conn = self._dev(serial)
                with conn:
                    conn.execute(
                        "INSERT INTO kv(key, value) VALUES (?,?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
            except sqlite3.Error as exc:
                self._error(exc)
            finally:
                if conn is not None:
                    conn.close()
