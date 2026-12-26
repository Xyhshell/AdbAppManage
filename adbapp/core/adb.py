from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, fields
from typing import Iterable, Optional

from . import devinfo as DI
from . import paths
from . import risk

IS_WIN = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0

PROJECT_ROOT = paths.app_dir()
_BIG_READ_GATE = threading.Semaphore(2)

SCOPES = ("third", "system", "enabled", "disabled", "protected", "all")
SCOPE_LABELS = {
    "third": "第三方应用",
    "system": "系统应用",
    "enabled": "已启用应用",
    "disabled": "已停用应用",
    "protected": "风险应用",
    "all": "全部应用",
}

_SAFE_PKG = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*$")
_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9_./$]+$")


class AdbError(RuntimeError):
    def __init__(self, message: str, result: Optional["AdbResult"] = None):
        super().__init__(message)
        self.result = result


@dataclass
class AdbResult:
    ok: bool
    code: int
    out: str
    err: str
    argv: list
    elapsed: float = 0.0

    @property
    def text(self) -> str:
        parts = [p.strip() for p in (self.out, self.err) if p and p.strip()]
        return "\n".join(parts)


@dataclass
class Device:
    serial: str
    state: str = "device"
    model: str = ""
    product: str = ""
    device: str = ""
    transport_id: str = ""
    brand: str = ""
    market: str = ""
    android: str = ""
    sdk: str = ""
    abi: str = ""
    resolution: str = ""

    @property
    def online(self) -> bool:
        return self.state == "device"

    @property
    def display_name(self) -> str:
        if self.market:
            return self.market
        if self.model:
            return self.model.replace("_", " ")
        return self.serial

    @property
    def subtitle(self) -> str:
        bits = []
        if self.brand:
            bits.append(self.brand.title())
        if self.android:
            bits.append(f"Android {self.android}")
        if self.sdk:
            bits.append(f"SDK {self.sdk}")
        return " · ".join(bits) if bits else self.serial


@dataclass
class AppDetails:
    version_name: str = ""
    version_code: int = 0
    min_sdk: int = 0
    target_sdk: int = 0
    abi: str = ""
    signing: str = ""
    system: bool = False
    installer: str = ""
    first_install: str = ""
    last_update: str = ""
    perm_count: int = 0
    code_path: str = ""

    def to_cache(self, version_code: int) -> dict:
        data = asdict(self)
        data["vc"] = int(version_code)
        return data

    @classmethod
    def from_cache(cls, data: dict) -> "AppDetails":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})


@dataclass
class AppInfo:
    package: str
    apk_path: str = ""
    version_code: int = 0
    uid: int = -1
    system: bool = False
    enabled: bool = True
    detail: Optional[AppDetails] = None
    name: str = ""
    name_pending: bool = False
    icon_bytes: bytes = b""
    icon_mime: str = ""

    @property
    def apk_name(self) -> str:
        return self.apk_path.rsplit("/", 1)[-1] if self.apk_path else ""

    @property
    def version_name(self) -> str:
        return self.detail.version_name if self.detail else ""

    @property
    def target_sdk(self) -> int:
        return self.detail.target_sdk if self.detail else 0

    @property
    def risk_info(self) -> risk.RiskInfo:
        return risk.classify(self.package)

    @property
    def risk_level(self) -> str:
        return risk.classify(self.package).level

    @property
    def display_name(self) -> str:
        return self.name or self.package

    @property
    def category(self) -> str:
        lv = self.risk_level
        if lv == risk.LEVEL_PROTECTED:
            return "受保护"
        if lv == risk.LEVEL_RISKY:
            return "高风险"
        return "系统" if self.system else "第三方"

    @property
    def status(self) -> str:
        return "已启用" if self.enabled else "已停用"

    def apply_detail(self, detail: Optional[AppDetails]) -> None:
        if detail is None:
            return
        self.detail = detail
        if detail.version_code:
            self.version_code = detail.version_code
        if self.version_code:
            detail.version_code = self.version_code

    def matches(self, tokens: Iterable[str]) -> bool:
        info = self.risk_info
        hay = " ".join((
            self.package,
            self.name,
            self.apk_name,
            self.apk_path,
            self.version_name,
            str(self.version_code) if self.version_code else "",
            self.category,
            self.status,
            info.title,
            info.reason,
            "系统" if self.system and not info.level else "",
            self.detail.abi if self.detail else "",
        )).lower()
        return all(tok in hay for tok in tokens)


@dataclass
class OpResult:
    ok: bool
    title: str
    cmd: str
    output: str
    message: str = ""


def _adb_exe_name() -> str:
    return "adb.exe" if IS_WIN else "adb"


def find_adb(configured: str = "") -> str:
    candidates = []
    if configured:
        candidates.append(configured)
    env_path = os.environ.get("ADBAPP_ADB_PATH", "").strip()
    if env_path:
        candidates.append(env_path)
    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(var, "").strip()
        if root:
            candidates.append(os.path.join(root, "platform-tools", _adb_exe_name()))
    candidates.append(os.path.join(paths.app_dir(), "platform-tools", _adb_exe_name()))
    which = shutil.which("adb")
    if which:
        candidates.append(which)
    for cand in candidates:
        cand = os.path.expanduser(cand.strip().strip('"'))
        if cand and os.path.isfile(cand):
            return cand
    return ""


def format_command(argv: Iterable[str]) -> str:
    parts = []
    for i, arg in enumerate(argv):
        if i == 0:
            parts.append("adb")
            continue
        if any(ch in arg for ch in ' \t"') and not arg.startswith("shell "):
            parts.append('"' + arg.replace('"', '\\"') + '"')
        else:
            parts.append(arg)
    return " ".join(parts)


class AdbClient:
    def __init__(self, adb_path: str):
        self.path = adb_path
        self._cancel = threading.Event()

    def cancel_all(self) -> None:
        self._cancel.set()

    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self, args, serial: Optional[str] = None, timeout: float = 30.0, binary: bool = False) -> AdbResult:
        argv = [self.path]
        if serial:
            argv += ["-s", serial]
        argv += list(args)
        t0 = time.monotonic()
        if self._cancel.is_set():
            return AdbResult(False, -1, "", "已取消", argv, 0.0)
        try:
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=CREATE_NO_WINDOW,
            )
        except FileNotFoundError:
            return AdbResult(False, -1, "", f"未找到 adb 可执行文件：{self.path}", argv, time.monotonic() - t0)
        except OSError as exc:
            return AdbResult(False, -1, "", str(exc), argv, time.monotonic() - t0)

        deadline = t0 + max(0.1, float(timeout or 0.1))
        out_b, err_b = b"", b""
        try:
            while True:
                try:
                    out_b, err_b = proc.communicate(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    if self._cancel.is_set():
                        self._kill_quietly(proc)
                        try:
                            out_b, err_b = proc.communicate(timeout=2)
                        except Exception:  # noqa: BLE001
                            pass
                        return AdbResult(False, -1, "", "已取消", argv, time.monotonic() - t0)
                    if time.monotonic() >= deadline:
                        self._kill_quietly(proc)
                        try:
                            out_b, err_b = proc.communicate(timeout=2)
                        except Exception:  # noqa: BLE001
                            pass
                        return AdbResult(False, -1, "", "命令执行超时", argv, time.monotonic() - t0)
                except OSError as exc:
                    self._kill_quietly(proc)
                    return AdbResult(False, -1, "", str(exc), argv, time.monotonic() - t0)
        finally:
            if proc.poll() is None:
                self._kill_quietly(proc)
                try:
                    proc.wait(timeout=2)
                except Exception:  # noqa: BLE001
                    pass
        elapsed = time.monotonic() - t0
        if binary:
            out, err = out_b, ""
        else:
            out = out_b.decode("utf-8", "replace")
            err = err_b.decode("utf-8", "replace")
        return AdbResult(proc.returncode == 0, proc.returncode, out, err, argv, elapsed)

    @staticmethod
    def _kill_quietly(proc) -> None:
        try:
            proc.kill()
        except OSError:
            pass

    def run_limited(self, args, serial: Optional[str] = None, max_bytes: int = 32 * 1024 * 1024,
                    timeout: float = 45.0) -> tuple:
        max_bytes = max(0, int(max_bytes))
        if self._cancel.is_set():
            return b"", False, "已取消"
        if max_bytes == 0:
            return b"", False, ""
        argv = [self.path]
        if serial:
            argv += ["-s", serial]
        argv += list(args)
        try:
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            )
        except (FileNotFoundError, OSError) as exc:
            return b"", False, str(exc)

        stop = threading.Event()
        deadline = time.monotonic() + max(0.1, float(timeout or 0.1))

        def watchdog():
            while proc.poll() is None:
                if self._cancel.is_set() or time.monotonic() >= deadline:
                    self._kill_quietly(proc)
                    return
                time.sleep(0.05)

        wd = threading.Thread(target=watchdog, daemon=True)
        wd.start()
        chunks, total, truncated = [], 0, False
        try:
            while total < max_bytes:
                chunk = proc.stdout.read(min(65536, max_bytes - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
            if total >= max_bytes and proc.poll() is None:
                truncated = True
                self._kill_quietly(proc)
        except OSError:
            pass
        finally:
            stop.set()
            try:
                proc.stdout.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=2)
            except Exception:  # noqa: BLE001
                self._kill_quietly(proc)
            wd.join(timeout=0.3)
        err = "已取消" if self._cancel.is_set() else ""
        return b"".join(chunks)[:max_bytes], truncated, err


_DEVICE_STATES = {
    "device", "offline", "unauthorized", "recovery", "sideload",
    "bootloader", "host", "authorizing", "connecting",
}
_DEVICE_LINE = re.compile(r"^(\S+)\s+(.+)$")
_PKG_LINE = re.compile(r"^package:(.+)$")
_PKG_HEAD = re.compile(r"^\s*Package \[([^\]]+)\] \([^)]*\):\s*$")


def parse_devices(text: str) -> list[Device]:
    devices: list[Device] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("*") or line.startswith("List of devices"):
            continue
        m = _DEVICE_LINE.match(line)
        if not m:
            continue
        serial, rest = m.group(1), m.group(2).strip()
        tokens = rest.split()
        state = tokens[0].lower()
        if state == "no" and len(tokens) > 1 and tokens[1] == "permissions":
            state = "no permissions"
        if state not in _DEVICE_STATES and state != "no permissions":
            continue
        info = {"model": "", "product": "", "device": "", "transport_id": ""}
        for tok in tokens[1:]:
            if ":" in tok:
                key, val = tok.split(":", 1)
                if key in info:
                    info[key] = val
        devices.append(Device(serial=serial, state=state, **info))
    return devices


def parse_package_list(text: str) -> dict:
    result: dict = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        m = _PKG_LINE.match(line)
        if not m:
            continue
        body = m.group(1).strip()
        head, _, tail = body.partition(" ")
        apk_path = ""
        if "=" in head:
            path, _, pkg = head.rpartition("=")
            apk_path = path.strip()
        else:
            pkg = head
        pkg = pkg.strip()
        if not pkg or not _SAFE_PKG.match(pkg):
            continue
        version_code = 0
        uid = -1
        vm = re.search(r"versionCode\s*[:=]\s*(\d+)", tail, re.I)
        if vm:
            version_code = int(vm.group(1))
        um = re.search(r"uid\s*[:=]\s*(\d+)", tail, re.I)
        if um:
            uid = int(um.group(1))
        result[pkg] = {"apk_path": apk_path, "version_code": version_code, "uid": uid}
    return result


def parse_package_set(text: str) -> set:
    return set(parse_package_list(text).keys())


def _parse_package_block(lines: list) -> AppDetails:
    d = AppDetails()
    in_requested = False
    req_indent = -1
    perm_count = 0
    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))
        if in_requested:
            if indent > req_indent and ":" not in stripped and "=" not in stripped:
                perm_count += 1
                continue
            in_requested = False
        if stripped == "requested permissions:" and indent >= 4:
            in_requested = True
            req_indent = indent
            continue
        if stripped.startswith("firstInstallTime=") and not stripped.startswith("runtime"):
            d.first_install = stripped.split("=", 1)[1].strip()
            continue
        if indent == 4:
            key, eq, val = stripped.partition("=")
            if not eq:
                continue
            val = val.strip()
            if key == "codePath":
                d.code_path = val
            elif key == "primaryCpuAbi":
                d.abi = "" if val in ("null", "") else val
            elif key == "versionName":
                d.version_name = val
            elif key == "apkSigningVersion":
                d.signing = val
            elif key == "installerPackageName":
                d.installer = "" if val in ("null", "") else val
            elif key == "lastUpdateTime":
                d.last_update = val
            elif key in ("flags", "pkgFlags"):
                if re.search(r"(^|[\s\[])SYSTEM([\s\]]|$)", val):
                    d.system = True
            elif key == "versionCode":
                m = re.match(r"(\d+)", val)
                if m:
                    d.version_code = int(m.group(1))
                mn = re.search(r"minSdk=(\d+)", val)
                if mn:
                    d.min_sdk = int(mn.group(1))
                tg = re.search(r"targetSdk=(\d+)", val)
                if tg:
                    d.target_sdk = int(tg.group(1))
    d.perm_count = perm_count
    return d


def parse_dumpsys_packages(text: str) -> dict:
    details: dict = {}
    lines = [ln.rstrip("\r") for ln in (text or "").splitlines()]
    total = len(lines)
    i = 0
    start = -1
    while i < total:
        if lines[i].strip() == "Packages:":
            start = i + 1
            break
        i += 1
    if start < 0:
        for idx, line in enumerate(lines):
            if _PKG_HEAD.match(line):
                start = idx
                break
        if start < 0:
            return details
    i = start
    while i < total:
        line = lines[i]
        if line.startswith("Hidden system packages:"):
            break
        m = _PKG_HEAD.match(line)
        if not m:
            if line and not line.startswith(" "):
                break
            i += 1
            continue
        pkg = m.group(1).strip()
        if not _SAFE_PKG.match(pkg):
            i += 1
            continue
        j = i + 1
        block = []
        while j < total:
            nxt = lines[j]
            if _PKG_HEAD.match(nxt):
                break
            if nxt and not nxt.startswith(" "):
                break
            block.append(nxt)
            j += 1
        details[pkg] = _parse_package_block(block)
        i = j
    return details


def parse_props(text: str) -> dict:
    props = {}
    for raw in text.splitlines():
        line = raw.strip()
        if "=" in line:
            k, _, v = line.partition("=")
            props[k.strip()] = v.strip()
    return props


def parse_apk_paths(text: str) -> list:
    paths = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("package:"):
            p = line[len("package:"):].strip()
            if p:
                paths.append(p)
    return paths


_SYSTEM_PREFIXES = ("/system/", "/product/", "/vendor/", "/odm/", "/apex/",
                    "/system_ext/", "/vendor_dlkm/", "/odm_dlkm/")


def _looks_like_system_path(apk_path: str) -> bool:
    p = (apk_path or "").strip()
    return any(p.startswith(pref) for pref in _SYSTEM_PREFIXES)


def in_scope(app: AppInfo, scope: str) -> bool:
    if scope == "third":
        return not app.system
    if scope == "system":
        return app.system
    if scope == "enabled":
        return app.enabled
    if scope == "disabled":
        return not app.enabled
    if scope == "protected":
        return bool(app.risk_level)
    return True


_UNINSTALL_HINTS = {
    "DELETE_FAILED_INTERNAL_ERROR": "系统拒绝卸载该应用",
    "DELETE_FAILED_DEVICE_POLICY_MANAGER": "设备策略禁止卸载（如企业管控或家长控制）",
    "DELETE_FAILED_OWNER_BLOCKED": "应用受设备所有者保护，无法卸载",
    "DELETE_FAILED_USER_RESTRICTED": "当前用户被限制卸载该应用",
    "DELETE_FAILED_ABORTED": "卸载过程被中止",
}
_INSTALL_HINTS = {
    "INSTALL_FAILED_VERSION_DOWNGRADE": "设备上的版本更高，请开启“允许降级安装”后重试",
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": "与设备上已安装版本的签名不一致，需先卸载旧版本",
    "INSTALL_FAILED_INSUFFICIENT_STORAGE": "设备存储空间不足",
    "INSTALL_FAILED_OLDER_SDK": "APK 要求的最低系统版本高于设备当前版本",
    "INSTALL_PARSE_FAILED": "APK 文件无效或已损坏",
    "INSTALL_FAILED_INVALID_APK": "APK 文件无效",
    "INSTALL_FAILED_USER_RESTRICTED": "系统限制了 USB 安装，请在开发者选项中允许“USB 安装/监控 ADB 安装”",
    "INSTALL_FAILED_ABORTED": "设备端取消了本次安装",
    "INSTALL_CANCELED_BY_USER": "设备端取消了本次安装",
    "INSTALL_FAILED_NO_MATCHING_ABIS": "APK 不包含设备可用的 CPU 架构",
    "INSTALL_FAILED_DUPLICATE_PERMISSION": "与已安装应用存在冲突的权限声明",
    "INSTALL_FAILED_CONFLICTING_PROVIDER": "与已安装应用存在冲突的 ContentProvider",
    "INSTALL_FAILED_DEPRECATED_SDK_VERSION": "设备系统版本过高，不再支持该 APK 的目标 SDK",
    "INSTALL_FAILED_TEST_ONLY": "该 APK 仅允许测试安装（testOnly）",
}


def explain_uninstall_failure(text: str) -> str:
    m = re.search(r"Failure \[([A-Z_]+)", text or "")
    if m:
        code = m.group(1)
        hint = _UNINSTALL_HINTS.get(code)
        return f"{hint}（{code}）" if hint else f"卸载失败（{code}）"
    return ""


def explain_install_failure(text: str) -> str:
    m = re.search(r"Failure \[([A-Z_]+)", text or "")
    if m:
        code = m.group(1)
        hint = _INSTALL_HINTS.get(code)
        return f"{hint}（{code}）" if hint else f"安装失败（{code}）"
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1][:160] if lines else "安装失败"


def first_error_line(result: AdbResult, fallback: str = "") -> str:
    noise = ("adb server", "daemon", "* daemon")
    for src in (result.err, result.out):
        for raw in (src or "").splitlines():
            line = raw.strip()
            if not line or any(n in line for n in noise):
                continue
            return line[:160]
    return fallback or f"adb 命令执行失败（退出码 {result.code}）"


def zf_read(path: str, name: str) -> bytes:
    import zipfile
    with zipfile.ZipFile(path) as zf:
        return zf.read(name)


class AdbService:
    def __init__(self, client: AdbClient):
        self.client = client

    def start_server(self) -> AdbResult:
        return self.client.run(["start-server"], timeout=20)

    def list_devices(self) -> list:
        r = self.client.run(["devices", "-l"], timeout=12)
        if not r.ok and "devices" not in r.out:
            raise AdbError(first_error_line(r, "无法访问 adb 服务"), r)
        return parse_devices(r.out)

    def device_props(self, serial: str) -> dict:
        script = (
            "echo brand=$(getprop ro.product.manufacturer); "
            "echo model=$(getprop ro.product.model); "
            "echo market=$(getprop ro.product.marketname); "
            "echo market2=$(getprop ro.config.marketing_name); "
            "echo market3=$(getprop ro.product.vendor.marketname); "
            "echo market4=$(getprop ro.product.odm.marketname); "
            "echo market5=$(getprop ro.product.system.marketname); "
            "echo release=$(getprop ro.build.version.release); "
            "echo sdk=$(getprop ro.build.version.sdk); "
            "echo abi=$(getprop ro.product.cpu.abi); "
            "echo size=$(wm size 2>/dev/null | tail -n 1)"
        )
        r = self.client.run(["shell", script], serial=serial, timeout=15)
        props = parse_props(r.out)
        size = props.get("size", "")
        if ":" in size:
            size = size.split(":", 1)[1].strip()
        market = ""
        for key in ("market", "market2", "market3", "market4", "market5"):
            val = props.get(key, "").strip()
            if val and val.lower() not in ("unknown", "null"):
                market = val
                break
        return {
            "brand": props.get("brand", ""),
            "model": props.get("model", ""),
            "market": market,
            "android": props.get("release", ""),
            "sdk": props.get("sdk", ""),
            "abi": props.get("abi", ""),
            "resolution": size,
        }

    def device_info(self, serial: str) -> dict:
        r = self.client.run(["shell", DI.INFO_SCRIPT], serial=serial, timeout=50)
        if not r.out or DI.INFO_BEGIN not in r.out:
            raise AdbError(first_error_line(r, "读取设备信息失败"), r)
        raw = DI.parse_info_output(r.out)
        return DI.build_info(raw, serial=serial)

    def load_packages(self, serial: str) -> list:
        r = self.client.run(["shell", "pm list packages -f --show-versioncode -U"], serial=serial, timeout=40)
        if not r.ok or "package:" not in r.out:
            r = self.client.run(["shell", "pm list packages -f"], serial=serial, timeout=40)
        if not r.out or "package:" not in r.out:
            r = self.client.run(["shell", "cmd package list packages -f"], serial=serial, timeout=40)
        if not r.out or "package:" not in r.out:
            raise AdbError(first_error_line(r, "读取应用列表失败"), r)
        meta = parse_package_list(r.out)
        if not meta:
            raise AdbError("设备返回了空的应用列表", r)

        marker_script = (
            "echo @@ADBAPP_SYS@@; pm list packages -s 2>/dev/null; "
            "echo @@ADBAPP_DIS@@; pm list packages -d 2>/dev/null"
        )
        mr = self.client.run(["shell", marker_script], serial=serial, timeout=35)
        system_set, disabled_set = set(), set()
        if "@@ADBAPP_SYS@@" in mr.out and "@@ADBAPP_DIS@@" in mr.out:
            sys_part, _, rest = mr.out.partition("@@ADBAPP_DIS@@")
            sys_part = sys_part.split("@@ADBAPP_SYS@@", 1)[-1]
            system_set = parse_package_set(sys_part)
            disabled_set = parse_package_set(rest)
        if not system_set:
            for cmd in ("pm list packages -s", "cmd package list packages -s"):
                rr = self.client.run(["shell", cmd], serial=serial, timeout=30)
                if rr.ok and "package:" in rr.out:
                    system_set = parse_package_set(rr.out)
                    if system_set:
                        break
        if not disabled_set and "@@ADBAPP_DIS@@" not in (mr.out or ""):
            rr = self.client.run(["shell", "pm list packages -d"], serial=serial, timeout=30)
            if rr.ok:
                disabled_set = parse_package_set(rr.out)

        apps = []
        for pkg in sorted(meta.keys(), key=str.lower):
            info = meta[pkg]
            is_system = pkg in system_set
            if not system_set:
                is_system = _looks_like_system_path(info["apk_path"])
            apps.append(AppInfo(
                package=pkg,
                apk_path=info["apk_path"],
                version_code=info["version_code"],
                uid=info["uid"],
                system=is_system,
                enabled=pkg not in disabled_set,
            ))
        return apps

    def load_all_details(self, serial: str) -> dict:
        r = self.client.run(["shell", "dumpsys package"], serial=serial, timeout=120)
        if not r.ok or ("Packages:" not in r.out and "Package [" not in r.out):
            raise AdbError(first_error_line(r, "读取应用详情失败"), r)
        details = parse_dumpsys_packages(r.out)
        if not details:
            raise AdbError("未能从 dumpsys 输出中解析出应用详情", r)
        return details

    def load_detail(self, serial: str, pkg: str) -> Optional[AppDetails]:
        if not _SAFE_PKG.match(pkg):
            return None
        r = self.client.run(["shell", f"dumpsys package {pkg}"], serial=serial, timeout=25)
        if not r.out:
            return None
        return parse_dumpsys_packages(r.out).get(pkg)

    @staticmethod
    def _guard(pkg: str, action: str) -> Optional[OpResult]:
        info = risk.classify(pkg)
        if info.is_protected:
            return OpResult(False, f"{action} {pkg}", "", "", f"受保护组件，禁止{action}：{info.reason}")
        return None

    def uninstall(self, serial: str, pkg: str, user: int = 0) -> OpResult:
        if not _SAFE_PKG.match(pkg):
            return OpResult(False, f"卸载 {pkg}", "", "", "非法包名")
        blocked = self._guard(pkg, "卸载")
        if blocked:
            return blocked
        r = self.client.run(["shell", f"pm uninstall --user {user} {pkg}"], serial=serial, timeout=30)
        text = r.text.strip()
        ok = "Success" in text and "Failure" not in text
        msg = "已从当前用户卸载" if ok else (explain_uninstall_failure(text) or (text.splitlines()[0][:140] if text else "卸载失败"))
        return OpResult(ok, f"卸载 {pkg}", format_command(r.argv), text, msg)

    def disable(self, serial: str, pkg: str, user: int = 0) -> OpResult:
        if not _SAFE_PKG.match(pkg):
            return OpResult(False, f"停用 {pkg}", "", "", "非法包名")
        blocked = self._guard(pkg, "停用")
        if blocked:
            return blocked
        r = self.client.run(["shell", f"pm disable-user --user {user} {pkg}"], serial=serial, timeout=30)
        text = r.text.strip()
        ok = bool(re.search(r"new state:\s*disabled", text, re.I)) and not re.search(
            r"Exception|(?m)^Error\b|Failure", text, re.I)
        if ok:
            msg = "已停用"
        elif re.search(r"SecurityException|not allowed|protected", text):
            msg = "系统禁止停用该应用（受保护的系统组件）"
        else:
            msg = text.splitlines()[0][:140] if text else "停用失败"
        return OpResult(ok, f"停用 {pkg}", format_command(r.argv), text, msg)

    def enable(self, serial: str, pkg: str, user: int = 0) -> OpResult:
        if not _SAFE_PKG.match(pkg):
            return OpResult(False, f"启用 {pkg}", "", "", "非法包名")
        r = self.client.run(["shell", f"pm enable --user {user} {pkg}"], serial=serial, timeout=30)
        text = r.text.strip()
        ok = bool(re.search(r"new state:\s*enabled", text, re.I)) and not re.search(
            r"Exception|(?m)^Error\b|Failure", text, re.I)
        msg = "已启用" if ok else (text.splitlines()[0][:140] if text else "启用失败")
        return OpResult(ok, f"启用 {pkg}", format_command(r.argv), text, msg)

    def force_stop(self, serial: str, pkg: str) -> OpResult:
        if not _SAFE_PKG.match(pkg):
            return OpResult(False, f"强制停止 {pkg}", "", "", "非法包名")
        r = self.client.run(["shell", f"am force-stop {pkg}"], serial=serial, timeout=20)
        text = r.text.strip()
        ok = r.ok and not re.search(r"Exception|(?m)^Error\b", text)
        return OpResult(ok, f"强制停止 {pkg}", format_command(r.argv), text, "已强制停止" if ok else (text[:140] or "操作失败"))

    def clear_data(self, serial: str, pkg: str, user: int = 0) -> OpResult:
        if not _SAFE_PKG.match(pkg):
            return OpResult(False, f"清除数据 {pkg}", "", "", "非法包名")
        blocked = self._guard(pkg, "清除数据")
        if blocked:
            return blocked
        r = self.client.run(["shell", f"pm clear --user {user} {pkg}"], serial=serial, timeout=30)
        text = r.text.strip()
        ok = "Success" in text
        msg = "已清除应用数据" if ok else (text.splitlines()[0][:140] if text else "清除失败")
        return OpResult(ok, f"清除数据 {pkg}", format_command(r.argv), text, msg)

    def launch(self, serial: str, pkg: str) -> OpResult:
        if not _SAFE_PKG.match(pkg):
            return OpResult(False, f"打开 {pkg}", "", "", "非法包名")
        r = self.client.run(
            ["shell", f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1"],
            serial=serial, timeout=25,
        )
        text = r.text.strip()
        lower = text.lower()
        if "no activities found" in lower or "monkey aborted" in lower:
            ok, msg = False, "该应用没有可启动的界面"
        elif "events injected: 1" in lower:
            ok, msg = True, "已在设备上启动"
        elif not r.ok or re.search(r"Exception|Error", text):
            ok = False
            msg = text.splitlines()[-1][:140] if text else "启动失败"
        else:
            ok, msg = True, "已发送启动请求"
        return OpResult(ok, f"打开 {pkg}", format_command(r.argv), text, msg)

    def apk_paths(self, serial: str, pkg: str) -> list:
        if not _SAFE_PKG.match(pkg):
            return []
        r = self.client.run(["shell", f"pm path {pkg}"], serial=serial, timeout=20)
        return parse_apk_paths(r.out)

    def pull_apk(self, serial: str, pkg: str, dest_dir: str) -> OpResult:
        paths = self.apk_paths(serial, pkg)
        title = f"导出 APK · {pkg}"
        if not paths:
            return OpResult(False, title, "", "", "无法获取 APK 路径")
        target_dir = os.path.join(dest_dir, pkg)
        try:
            os.makedirs(target_dir, exist_ok=True)
        except OSError as exc:
            return OpResult(False, title, "", str(exc), f"无法创建目录：{exc}")
        logs, saved = [], []
        ok_all = True
        for remote in paths:
            name = remote.rsplit("/", 1)[-1] or "base.apk"
            local = os.path.join(target_dir, name)
            r = self.client.run(["pull", remote, local], serial=serial, timeout=180)
            logs.append(format_command(r.argv) + "\n" + r.text)
            if r.ok and os.path.isfile(local):
                saved.append(local)
            else:
                ok_all = False
        output = "\n".join(logs)
        cmd = f"adb -s {serial} pull <pm path> → {target_dir}"
        if ok_all and saved:
            return OpResult(True, title, cmd, output, f"已导出 {len(saved)} 个文件到 {target_dir}")
        return OpResult(False, title, cmd, output, "部分或全部文件导出失败")

    def _remote_size(self, serial: str, remote: str) -> int:
        import shlex
        q = shlex.quote(remote)
        for cmd in (f"stat -c %s {q}", f"wc -c < {q}"):
            try:
                r = self.client.run(["shell", cmd], serial=serial, timeout=10)
                if r.ok:
                    value = int((r.text or "").strip().splitlines()[-1].strip())
                    if value > 0:
                        return value
            except (ValueError, IndexError, AttributeError):
                pass
        return 0

    def _read_entries(self, serial: str, quoted: str, entries: dict, names: list,
                      headroom: int = 640, timeout: float = 60.0) -> dict:
        from .apkname import inflate_entry

        if not hasattr(self.client, "run_limited"):
            return {}
        wanted = [n for n in names if n in entries]
        if not wanted:
            return {}
        specs = []
        scripts = []
        total = 0
        big = False
        for n in wanted:
            off, csize, method, _us = entries[n]
            seg = 30 + headroom + int(csize)
            specs.append((n, int(csize), method, seg))
            scripts.append(f"tail -c +{off + 1} {quoted} | head -c {seg}")
            total += seg
            if csize > 8 * 1024 * 1024:
                big = True
        if big:
            _BIG_READ_GATE.acquire()
        try:
            buf, _tr, _err = self.client.run_limited(
                ["exec-out", "; ".join(scripts)], serial=serial, max_bytes=total, timeout=timeout)
        finally:
            if big:
                _BIG_READ_GATE.release()
        out = {}
        pos = 0
        for n, csize, method, seg in specs:
            chunk = buf[pos:pos + seg]
            pos += seg
            out[n] = inflate_entry(chunk, csize, method)
        return out

    def fetch_meta(self, serial: str, pkg: str, apk_path: str = "",
                   lang: str = "zh", region: str = "CN", want_icon: bool = True) -> dict:
        empty = {"name": "", "icon": b"", "icon_mime": ""}
        if not _SAFE_PKG.match(pkg):
            return empty
        remote = apk_path or next(iter(self.apk_paths(serial, pkg)), "")
        if not remote:
            return empty
        import shlex

        from . import apkname, appicon

        q = shlex.quote(remote)
        tail_len = 512 * 1024
        if hasattr(self.client, "run_limited"):
            tail, _tr, _err = self.client.run_limited(
                ["exec-out", f"tail -c {tail_len} {q}"], serial=serial,
                max_bytes=tail_len, timeout=30)
            tinfo = apkname.zip_tail_info(tail) if tail else None
            if tinfo:
                cd = b""
                if tinfo["cd_start"] >= 0:
                    cd = tail[tinfo["cd_start"]:tinfo["cd_start"] + tinfo["cd_size"]]
                else:
                    cd, _t2, _e2 = self.client.run_limited(
                        ["exec-out", f"tail -c +{tinfo['cd_offset'] + 1} {q} | head -c {tinfo['cd_size']}"],
                        serial=serial, max_bytes=tinfo["cd_size"], timeout=30)
                if len(cd) == tinfo["cd_size"]:
                    entries = apkname.parse_central_directory(cd)
                    m_entry = entries.get("AndroidManifest.xml")
                    a_entry = entries.get("resources.arsc")
                    if m_entry and m_entry[1] <= 4 * 1024 * 1024:
                        names = ["AndroidManifest.xml"]
                        if a_entry and a_entry[1] <= 32 * 1024 * 1024:
                            names.append("resources.arsc")
                        got = self._read_entries(serial, q, entries, names)
                        manifest = got.get("AndroidManifest.xml", b"")
                        arsc = got.get("resources.arsc") or None
                        if manifest:
                            info = apkname.parse_manifest_info(manifest, arsc, lang, region)
                            result = {"name": (info.get("label") or "").strip(), "icon": b"", "icon_mime": ""}
                            if want_icon:
                                def read_entry(name: str) -> bytes:
                                    if name not in entries:
                                        return b""
                                    return self._read_entries(serial, q, entries, [name], timeout=30).get(name, b"")

                                try:
                                    png = appicon.build_icon_png(info, arsc, read_entry)
                                except Exception:  # noqa: BLE001 - 图标失败不影响名称
                                    png = b""
                                if png:
                                    result["icon"] = png
                                    result["icon_mime"] = "image/png"
                            if result["name"] or result["icon"]:
                                return result
        return self._fetch_meta_by_pull(serial, pkg, remote, lang, region, want_icon)

    @staticmethod
    def meta_from_apk_file(path: str, lang: str = "zh", region: str = "CN", want_icon: bool = True) -> dict:
        import zipfile

        from . import apkname, appicon

        result = {"name": "", "icon": b"", "icon_mime": ""}
        try:
            with zipfile.ZipFile(path) as zf:
                names = set(zf.namelist())
                if "AndroidManifest.xml" not in names:
                    return result
                manifest = zf.read("AndroidManifest.xml")
                arsc = zf.read("resources.arsc") if "resources.arsc" in names else None
        except (OSError, zipfile.BadZipFile, KeyError, RuntimeError):
            return result
        try:
            info = apkname.parse_manifest_info(manifest, arsc, lang, region)
            result["name"] = (info.get("label") or "").strip()
            if want_icon:
                def read_entry(name: str) -> bytes:
                    try:
                        return zf_read(path, name)
                    except Exception:  # noqa: BLE001
                        return b""

                png = appicon.build_icon_png(info, arsc, read_entry)
                if png:
                    result["icon"] = png
                    result["icon_mime"] = "image/png"
        except Exception:  # noqa: BLE001
            pass
        return result

    def _fetch_meta_by_pull(self, serial: str, pkg: str, remote: str,
                            lang: str, region: str, want_icon: bool) -> dict:
        empty = {"name": "", "icon": b"", "icon_mime": ""}
        size = self._remote_size(serial, remote)
        if size <= 0 or size > 48 * 1024 * 1024:
            return empty
        import uuid

        tmp_dir = paths.AppPaths().tmp_dir
        try:
            os.makedirs(tmp_dir, exist_ok=True)
        except OSError:
            tmp_dir = tempfile.gettempdir()
        local = os.path.join(
            tmp_dir,
            f"adbapp_meta_{os.getpid()}_{uuid.uuid4().hex[:10]}.apk",
        )
        try:
            r = self.client.run(["pull", remote, local], serial=serial, timeout=120)
            if not r.ok or not os.path.isfile(local):
                return empty
            return self.meta_from_apk_file(local, lang, region, want_icon)
        finally:
            try:
                os.remove(local)
            except OSError:
                pass

    def fetch_label(self, serial: str, pkg: str, apk_path: str = "",
                    lang: str = "zh", region: str = "CN") -> str:
        return self.fetch_meta(serial, pkg, apk_path, lang, region, want_icon=False).get("name", "")

    def install_apk(self, serial: str, apk_path: str, reinstall: bool = True, downgrade: bool = True,
                    timeout: float = 600.0) -> OpResult:
        args = ["install"]
        if reinstall:
            args.append("-r")
        if downgrade:
            args.append("-d")
        args.append(apk_path)
        r = self.client.run(args, serial=serial, timeout=timeout)
        text = r.text.strip()
        ok = r.ok and "Success" in text and "Failure" not in text
        msg = "安装成功" if ok else explain_install_failure(text)
        return OpResult(ok, f"安装 {os.path.basename(apk_path)}", format_command(r.argv), text, msg)
