from __future__ import annotations

import json
import os
import re
import time

from . import risk

LIST_SCHEMA = "adbapp-disabled-list"
_PROFILE_SCHEMA = 1
_PKG_RE = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+$")


def device_dict(device) -> dict:
    if isinstance(device, dict):
        return dict(device)
    if device is None:
        return {}
    return {
        "serial": getattr(device, "serial", ""),
        "market": getattr(device, "market", ""),
        "model": getattr(device, "model", ""),
        "brand": getattr(device, "brand", ""),
        "android": getattr(device, "android", ""),
        "sdk": getattr(device, "sdk", ""),
        "abi": getattr(device, "abi", ""),
        "resolution": getattr(device, "resolution", ""),
    }


def device_summary(dev: dict) -> str:
    dev = dev or {}
    name = dev.get("market") or (dev.get("model") or "").replace("_", " ") or dev.get("serial") or ""
    bits = [name] if name else []
    brand = (dev.get("brand") or "").title()
    if brand and brand.lower() not in name.lower():
        bits.append(brand)
    if dev.get("android"):
        bits.append(f"Android {dev['android']}")
    return " · ".join(bits) or "未知设备"


def build_snapshot(serial: str, device, apps: list, saved_at: str = "") -> dict:
    saved_at = saved_at or time.strftime("%Y-%m-%d %H:%M:%S")
    apps_map = {}
    groups = {"enabled": [], "disabled": [], "third": [], "system": [], "protected": [], "risky": []}
    for app in sorted(apps, key=lambda a: a.package.lower()):
        info = app.risk_info
        pkg = app.package
        apps_map[pkg] = {
            "name": app.name or "",
            "version_name": app.version_name or "",
            "version_code": int(app.version_code or 0),
            "system": bool(app.system),
            "enabled": bool(app.enabled),
            "risk": info.level,
            "risk_reason": info.reason,
        }
        groups["enabled" if app.enabled else "disabled"].append(pkg)
        groups["system" if app.system else "third"].append(pkg)
        if info.level == risk.LEVEL_PROTECTED:
            groups["protected"].append(pkg)
        elif info.level == risk.LEVEL_RISKY:
            groups["risky"].append(pkg)
    return {
        "schema": _PROFILE_SCHEMA,
        "serial": serial,
        "saved_at": saved_at,
        "device": device_dict(device),
        "apps": apps_map,
        "groups": groups,
    }


def profile_counts(profile: dict) -> dict:
    apps = (profile or {}).get("apps") or {}
    groups = (profile or {}).get("groups") or {}
    if not groups and apps:
        groups = {"enabled": [], "disabled": [], "third": [], "system": [], "protected": [], "risky": []}
        for pkg, item in apps.items():
            groups["enabled" if item.get("enabled", True) else "disabled"].append(pkg)
            groups["system" if item.get("system") else "third"].append(pkg)
            if item.get("risk") == risk.LEVEL_PROTECTED:
                groups["protected"].append(pkg)
            elif item.get("risk") == risk.LEVEL_RISKY:
                groups["risky"].append(pkg)
    return {
        "total": len(apps),
        "enabled": len(groups.get("enabled") or []),
        "disabled": len(groups.get("disabled") or []),
        "third": len(groups.get("third") or []),
        "system": len(groups.get("system") or []),
        "protected": len(groups.get("protected") or []),
        "risky": len(groups.get("risky") or []),
    }


def export_disabled_list(apps: list, path: str, serial: str = "", device=None) -> int:
    items = sorted(apps, key=lambda a: a.package.lower())
    if (path or "").lower().endswith(".json"):
        payload = {
            "schema": 1,
            "type": LIST_SCHEMA,
            "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "serial": serial,
            "device": device_dict(device) if device is not None else {},
            "count": len(items),
            "packages": [
                {
                    "package": a.package,
                    "name": a.name or "",
                    "version_name": a.version_name or "",
                    "version_code": int(a.version_code or 0),
                    "system": bool(a.system),
                    "risk": a.risk_level,
                }
                for a in items
            ],
        }
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
    else:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            for a in items:
                fh.write(a.package + "\n")
    return len(items)


def _extract_packages(data) -> tuple:
    meta = {}
    pkgs = []
    if isinstance(data, dict):
        meta = {
            "serial": data.get("serial", ""),
            "device": data.get("device") or {},
            "exported_at": data.get("exported_at") or data.get("saved_at", ""),
            "type": data.get("type") or ("adbapp-profile-snapshot"
                                         if isinstance(data.get("apps"), dict) and isinstance(data.get("groups"), dict)
                                         else ""),
        }
        if isinstance(data.get("packages"), list):
            for item in data["packages"]:
                if isinstance(item, str):
                    pkgs.append(item)
                elif isinstance(item, dict):
                    p = item.get("package") or item.get("pkg") or ""
                    if p:
                        pkgs.append(str(p))
        elif isinstance(data.get("apps"), dict):
            groups = data.get("groups") or {}
            if isinstance(groups.get("disabled"), list):
                pkgs = [str(p) for p in groups["disabled"]]
            else:
                pkgs = [p for p, it in data["apps"].items() if isinstance(it, dict) and it.get("enabled") is False]
        else:
            for key in ("disabled", "packages", "apps"):
                val = data.get(key)
                if isinstance(val, list):
                    pkgs = [str(p if isinstance(p, str) else (p.get("package") or p.get("pkg") or "")) for p in val]
                    break
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                pkgs.append(item)
            elif isinstance(item, dict):
                p = item.get("package") or item.get("pkg") or ""
                if p:
                    pkgs.append(str(p))
    out = []
    seen = set()
    for p in pkgs:
        p = p.strip()
        if p and _PKG_RE.match(p) and p not in seen:
            seen.add(p)
            out.append(p)
    return out, meta


def parse_list_file(path: str) -> tuple:
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return [], {}
    text = ""
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text.strip():
        return [], {}
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            data = json.loads(text)
        except ValueError:
            return [], {}
        return _extract_packages(data)
    pkgs, seen = [], set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        pkg = re.split(r"[\s,;]+", line)[0].strip()
        if _PKG_RE.match(pkg) and pkg not in seen:
            seen.add(pkg)
            pkgs.append(pkg)
    return pkgs, {}


def default_export_name(device=None, serial: str = "") -> str:
    dev = device_dict(device) if device is not None else {}
    name = dev.get("market") or dev.get("model") or serial or "device"
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "device"
    return f"disabled-{name}-{time.strftime('%Y%m%d-%H%M')}.txt"
