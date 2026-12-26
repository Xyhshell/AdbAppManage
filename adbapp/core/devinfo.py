from __future__ import annotations

import math
import re
import time

_KEY_COMMANDS = [
    ("q_brand", "getprop ro.product.manufacturer"),
    ("q_brand2", "getprop ro.product.brand"),
    ("q_model", "getprop ro.product.model"),
    ("q_market", "getprop ro.product.marketname"),
    ("q_market2", "getprop ro.config.marketing_name"),
    ("q_market3", "getprop ro.product.vendor.marketname"),
    ("q_market4", "getprop ro.product.odm.marketname"),
    ("q_market5", "getprop ro.product.system.marketname"),
    ("q_device", "getprop ro.product.device"),
    ("q_product", "getprop ro.product.name"),
    ("q_board", "getprop ro.product.board"),
    ("q_hardware", "getprop ro.hardware"),
    ("q_platform", "getprop ro.board.platform"),
    ("q_soc_model", "getprop ro.soc.model"),
    ("q_soc_manufacturer", "getprop ro.soc.manufacturer"),
    ("q_serial", "getprop ro.serialno"),
    ("q_release", "getprop ro.build.version.release"),
    ("q_release_codename", "getprop ro.build.version.release_or_codename"),
    ("q_sdk", "getprop ro.build.version.sdk"),
    ("q_security_patch", "getprop ro.build.version.security_patch"),
    ("q_build_id", "getprop ro.build.display.id"),
    ("q_incremental", "getprop ro.build.version.incremental"),
    ("q_fingerprint", "getprop ro.build.fingerprint"),
    ("q_build_type", "getprop ro.build.type"),
    ("q_build_tags", "getprop ro.build.tags"),
    ("q_build_date", "getprop ro.build.date"),
    ("q_build_user", "getprop ro.build.user"),
    ("q_build_host", "getprop ro.build.host"),
    ("q_build_flavor", "getprop ro.build.flavor"),
    ("q_characteristics", "getprop ro.build.characteristics"),
    ("q_treble", "getprop ro.treble.enabled"),
    ("q_bootloader", "getprop ro.bootloader"),
    ("q_baseband", "getprop gsm.version.baseband"),
    ("q_cpu_abi", "getprop ro.product.cpu.abi"),
    ("q_cpu_abilist", "getprop ro.product.cpu.abilist"),
    ("q_locale", "getprop persist.sys.locale"),
    ("q_locale2", "getprop ro.product.locale"),
    ("q_language", "getprop persist.sys.language"),
    ("q_country", "getprop persist.sys.country"),
    ("q_timezone", "getprop persist.sys.timezone"),
    ("q_crypto_state", "getprop ro.crypto.state"),
    ("q_crypto_type", "getprop ro.crypto.type"),
    ("q_flash_locked", "getprop ro.boot.flash.locked"),
    ("q_verified_boot", "getprop ro.boot.verifiedbootstate"),
    ("q_vbmeta_state", "getprop ro.boot.vbmeta.device_state"),
    ("q_debuggable", "getprop ro.debuggable"),
    ("q_secure", "getprop ro.secure"),
    ("q_usb_state", "getprop sys.usb.state"),
    ("q_adb_tcp", "getprop service.adb.tcp.port"),
    ("q_selinux", "getenforce 2>/dev/null"),
    ("q_rom_emui", "getprop ro.build.version.emui"),
    ("q_rom_magic", "getprop ro.build.version.magic"),
    ("q_rom_miui", "getprop ro.miui.ui.version.name"),
    ("q_rom_oppo", "getprop ro.build.version.opporom"),
    ("q_rom_vivo", "getprop ro.vivo.os.version"),
    ("q_rom_oplus", "getprop ro.build.version.oplusrom"),
    ("q_rom_oneui", "getprop ro.build.version.oneui"),
    ("q_rom_oxygen", "getprop ro.build.version.oxygenos"),
    ("q_rom_harmony", "getprop ro.build.version.harmony"),
    ("q_rom_hyperos", "getprop ro.mi.os.version.name"),
    ("q_rom_flyme", "getprop ro.build.display.id"),
    ("cpuinfo", "cat /proc/cpuinfo 2>/dev/null | head -n 160"),
    ("cpu_cores", "ls -d /sys/devices/system/cpu/cpu[0-9]* 2>/dev/null | wc -l"),
    ("cpu_max", "cat /sys/devices/system/cpu/cpu*/cpufreq/cpuinfo_max_freq 2>/dev/null | sort -n | tail -n 1"),
    ("meminfo", "cat /proc/meminfo 2>/dev/null"),
    ("df", "df -k 2>/dev/null"),
    ("battery", "dumpsys battery 2>/dev/null"),
    ("wm", "wm size 2>/dev/null; wm density 2>/dev/null"),
    ("display", "dumpsys display 2>/dev/null | grep -E 'mBaseDisplayInfo=|DisplayDeviceInfo|renderFrameRate|fps=|mRefreshRate' | head -n 8"),
    ("gpu", "dumpsys SurfaceFlinger 2>/dev/null | grep -E 'GLES:|GPU|gpu' | head -n 8"),
    ("kernel", "uname -a 2>/dev/null"),
    ("uptime", "cat /proc/uptime 2>/dev/null"),
    ("loadavg", "cat /proc/loadavg 2>/dev/null"),
    ("processes", "ls /proc 2>/dev/null | grep -c '^[0-9]'"),
    ("ipaddr", "ip -o addr show 2>/dev/null | head -n 24"),
    ("iplink", "ip -o link show 2>/dev/null | head -n 24"),
    ("webview", "dumpsys webviewupdate 2>/dev/null | head -n 24"),
    ("features", "pm list features 2>/dev/null"),
    ("getprop", "getprop 2>/dev/null"),
]

INFO_BEGIN = "@@INFO@@"
INFO_SCRIPT = "; ".join(
    [f'echo "{INFO_BEGIN}"'] + [part for k, c in _KEY_COMMANDS for part in (f'echo "@@K:{k}@@"', c)]
)

_FLOAT_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _build_script() -> str:
    return INFO_SCRIPT


def parse_info_output(text: str) -> dict:
    out: dict = {}
    cur = None
    buf: list = []
    for line in (text or "").splitlines():
        s = line.strip()
        if s == INFO_BEGIN:
            continue
        m = re.match(r"^@@K:([a-z0-9_]+)@@$", s)
        if m:
            if cur is not None:
                out[cur] = "\n".join(buf).strip()
            cur = m.group(1)
            buf = []
            continue
        if cur is not None:
            buf.append(line.rstrip())
    if cur is not None:
        out[cur] = "\n".join(buf).strip()
    return out


def parse_getprop(text: str) -> dict:
    out = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\[([^\]]+)\]:\s*\[(.*)\]\s*$", line.strip())
        if m:
            out[m.group(1).strip()] = m.group(2).strip()
    return out


def _num(text: str, default: float = 0.0) -> float:
    m = _FLOAT_RE.search(text or "")
    try:
        return float(m.group(0)) if m else default
    except ValueError:
        return default


def _is_blank(v) -> bool:
    s = str(v or "").strip()
    return s == "" or s.lower() in ("unknown", "null", "none", "n/a")


def format_bytes(n, digits: int = 1) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    while n >= 1024 and i < len(units) - 1:
        n /= 1024.0
        i += 1
    if i == 0:
        return f"{int(n)} B"
    return f"{n:.{digits}f} {units[i]}"


def format_duration(seconds) -> str:
    try:
        s = int(float(seconds))
    except (TypeError, ValueError):
        return ""
    if s < 0:
        return ""
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m, sec = divmod(rem, 60)
    if d:
        return f"{d} 天 {h} 小时 {m} 分钟"
    if h:
        return f"{h} 小时 {m} 分钟"
    if m:
        return f"{m} 分 {sec} 秒"
    return f"{sec} 秒"


def parse_meminfo(text: str) -> dict:
    kv = {}
    for line in (text or "").splitlines():
        m = re.match(r"^([A-Za-z0-9_()]+):\s+(\d+)", line.strip())
        if m:
            kv[m.group(1)] = int(m.group(2)) * 1024
    total = kv.get("MemTotal", 0)
    free = kv.get("MemFree", 0)
    buffers = kv.get("Buffers", 0)
    cached = kv.get("Cached", 0) + kv.get("SReclaimable", 0)
    avail = kv.get("MemAvailable", 0) or (free + buffers + cached)
    avail = min(avail, total) if total else avail
    return {
        "total": total,
        "available": avail,
        "free": free,
        "buffers": buffers,
        "cached": cached,
        "swap_total": kv.get("SwapTotal", 0),
        "swap_free": kv.get("SwapFree", 0),
        "used": max(0, total - avail) if total else 0,
    }


def parse_df(text: str) -> dict:
    out = {}
    pending = []
    for raw in (text or "").splitlines():
        parts = raw.split()
        if not parts:
            continue
        if parts[0].lower() == "filesystem":
            pending = []
            continue
        if pending:
            merged = pending + parts
            if len(merged) >= 6 and re.fullmatch(r"\d+", parts[0]):
                parts, pending = merged, []
            else:
                pending = []
        if len(parts) < 6:
            pending = parts
            continue
        mount = parts[-1]
        if not mount.startswith("/"):
            continue
        nums = [int(tok) for tok in parts[1:-2] if re.fullmatch(r"\d+", tok)]
        if len(nums) < 3:
            continue
        total, used, avail = nums[0] * 1024, nums[1] * 1024, nums[2] * 1024
        try:
            pct = float(str(parts[-2]).replace("%", "").strip())
        except ValueError:
            pct = (used / total * 100.0) if total else 0.0
        out[mount] = {"total": total, "used": used, "avail": avail, "use_pct": pct}
    return out


def pick_storage(df: dict) -> dict:
    if not isinstance(df, dict) or not df:
        return {}
    for key in ("/data", "/storage/emulated/0", "/storage/emulated"):
        if key in df:
            return dict(df[key], mount=key)
    skip = ("/proc", "/sys", "/dev", "/acct", "/mnt")
    cands = [(k, v) for k, v in df.items() if not k.startswith(skip) and k.startswith("/")]
    if not cands:
        return {}
    k, v = max(cands, key=lambda kv: kv[1].get("total", 0))
    return dict(v, mount=k)


_BATTERY_STATUS = {1: "未知", 2: "正在充电", 3: "放电中", 4: "未充电", 5: "已充满"}
_BATTERY_HEALTH = {1: "未知", 2: "良好", 3: "过热", 4: "已损坏", 5: "电压过高",
                   6: "未知故障", 7: "温度过低"}


def parse_battery(text: str) -> dict:
    kv = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\s*([A-Za-z][A-Za-z0-9 _-]*?):\s*(.+?)\s*$", line)
        if m:
            kv[m.group(1).strip().lower()] = m.group(2).strip()
    out = {
        "raw": kv,
        "level": int(_num(kv.get("level", "0"))),
        "scale": int(_num(kv.get("scale", "100"))) or 100,
        "temperature": None,
        "voltage": None,
        "status": "",
        "health": "",
        "technology": kv.get("technology", ""),
        "charging": "",
        "present": kv.get("present", ""),
    }
    if "temperature" in kv:
        out["temperature"] = _num(kv["temperature"]) / 10.0
    if "voltage" in kv:
        out["voltage"] = _num(kv["voltage"]) / 1000.0
    try:
        out["status"] = _BATTERY_STATUS.get(int(_num(kv.get("status", "0"))), "")
    except ValueError:
        out["status"] = ""
    try:
        out["health"] = _BATTERY_HEALTH.get(int(_num(kv.get("health", "0"))), "")
    except ValueError:
        out["health"] = ""
    for src, label in (("ac powered", "交流电源"), ("usb powered", "USB"),
                       ("wireless powered", "无线充电"), ("dock powered", "底座")):
        if str(kv.get(src, "")).lower() == "true":
            out["charging"] = label
            break
    return out


def parse_wm(text: str) -> dict:
    out = {"physical": "", "override": "", "density": "", "override_density": ""}
    for line in (text or "").splitlines():
        s = line.strip()
        m = re.search(r"Physical size:\s*(\d+x\d+)", s)
        if m:
            out["physical"] = m.group(1)
        m = re.search(r"Override size:\s*(\d+x\d+)", s)
        if m:
            out["override"] = m.group(1)
        m = re.search(r"Physical density:\s*(\d+)", s)
        if m:
            out["density"] = m.group(1)
        m = re.search(r"Override density:\s*(\d+)", s)
        if m:
            out["override_density"] = m.group(1)
    return out


def parse_refresh_rate(text: str):
    for pat in (r"fps=(\d+(?:\.\d+)?)", r"renderFrameRate[ =:](\d+(?:\.\d+)?)",
                r"mRefreshRate[ =:](\d+(?:\.\d+)?)", r"refreshRate[ =:](\d+(?:\.\d+)?)"):
        m = re.search(pat, text or "", re.IGNORECASE)
        if m:
            try:
                val = float(m.group(1))
            except ValueError:
                continue
            if 10 <= val <= 240:
                return val
    return None


def parse_cpuinfo(text: str) -> dict:
    hardware = processor = ""
    cores = 0
    arm = ""
    for line in (text or "").splitlines():
        s = line.strip()
        low = s.lower()
        if low.startswith("hardware"):
            hardware = s.split(":", 1)[-1].strip()
        elif re.match(r"^processor\s*:\s*\d+\s*$", s):
            cores += 1
        elif low.startswith("processor") and not processor:
            processor = s.split(":", 1)[-1].strip()
        elif low.startswith("model name"):
            processor = s.split(":", 1)[-1].strip()
        elif low.startswith("cpu architecture"):
            arm = s.split(":", 1)[-1].strip()
        elif low.startswith("cpu part") and not arm:
            arm = s.split(":", 1)[-1].strip()
    return {"hardware": hardware, "processor": processor, "cores": cores, "arch": arm}


def parse_gpu(text: str) -> str:
    for line in (text or "").splitlines():
        s = line.strip()
        if "GLES:" in s:
            return s.split("GLES:", 1)[-1].strip().rstrip(";")
        if s.lower().startswith("gles") and ":" in s:
            return s.split(":", 1)[-1].strip()
    return ""


def parse_uptime(text: str):
    parts = (text or "").strip().split()
    try:
        return float(parts[0]) if parts else 0.0
    except (ValueError, IndexError):
        return 0.0


def parse_loadavg(text: str) -> dict:
    parts = (text or "").strip().split()
    out = {"1": "", "5": "", "15": "", "total": "", "last_pid": ""}
    for i, key in enumerate(("1", "5", "15")):
        if i < len(parts):
            out[key] = parts[i]
    if len(parts) >= 4 and "/" in parts[3]:
        a, b = parts[3].split("/", 1)
        out["total"] = a
    if len(parts) >= 5:
        out["last_pid"] = parts[4]
    return out


def parse_iplink(text: str) -> dict:
    out = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\d+:\s+(\S+?)(?:@\S+)?:\s+<([^>]*)>", line.strip())
        if not m:
            continue
        iface = m.group(1)
        flags = m.group(2).split(",")
        if "UP" in flags and "LOWER_UP" in flags:
            out[iface] = "已连接"
        elif "UP" in flags:
            out[iface] = "已启用"
        else:
            out[iface] = "未连接"
    return out


def parse_ipaddr(text: str) -> list:
    out = []
    seen = set()
    for line in (text or "").splitlines():
        m = re.match(r"^\d+:\s+(\S+)\s+(.*)$", line.strip())
        if not m:
            continue
        iface = m.group(1).split("@")[0]
        rest = m.group(2)
        state = ""
        am = re.search(r"\b(inet6?)\s+(\S+)(?:\s+brd\s+\S+)?(?:\s+scope\s+(\w+))?", rest)
        if not am:
            continue
        family, addr, scope = am.group(1), am.group(2), am.group(3) or ""
        if family == "inet6" and (addr.startswith("fe80") or scope == "link"):
            continue
        key = (iface, family, addr)
        if key in seen:
            continue
        seen.add(key)
        out.append({"iface": iface, "state": state, "family": family, "address": addr, "scope": scope})
    return out


def parse_features(text: str) -> list:
    out = []
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("feature:"):
            out.append(s.split(":", 1)[1].strip())
    return out


def parse_webview(text: str) -> dict:
    out = {"package": "", "version": ""}
    m = re.search(r"Current WebView package[^:]*:\s*\(?([A-Za-z0-9_.]+),\s*([^)]+)\)?", text or "")
    if m:
        out["package"], out["version"] = m.group(1), m.group(2).strip()
    else:
        m = re.search(r"packageName=([A-Za-z0-9_.]+)", text or "")
        if m:
            out["package"] = m.group(1)
        m2 = re.search(r"versionName=([^\s,}]+)", text or "")
        if m2:
            out["version"] = m2.group(1)
    return out


_ROM_PROP_KEYS = (
    ("品牌系统版本", ("ro.build.version.emui", "ro.build.version.magic", "ro.build.version.opporom",
                   "ro.build.version.oplusrom", "ro.build.version.oneui", "ro.build.version.oxygenos",
                   "ro.build.version.harmony", "ro.vivo.os.version", "ro.miui.ui.version.name",
                   "ro.mi.os.version.name")),
)


def _clean(v) -> str:
    return "" if _is_blank(v) else str(v).strip()


def _row(rows: list, label: str, value, mono: bool = False):
    v = _clean(value)
    if v:
        rows.append((label, v, mono))


def _section(title: str, icon: str, rows: list) -> dict:
    return {"title": title, "icon": icon, "rows": rows}


def build_info(raw: dict, serial: str = "", fetched_at: str = "") -> dict:
    raw = raw or {}
    props = parse_getprop(raw.get("getprop", ""))
    fetched_at = fetched_at or time.strftime("%Y-%m-%d %H:%M:%S")

    def rp(key: str) -> str:
        return _clean(raw.get(key, ""))

    def pp(key: str, default: str = "") -> str:
        return _clean(props.get(key, default))

    brand = rp("q_brand") or rp("q_brand2") or pp("ro.product.brand")
    model = rp("q_model") or pp("ro.product.model")
    market = ""
    for cand in (rp("q_market"), rp("q_market2"), rp("q_market3"), rp("q_market4"), rp("q_market5"),
                 pp("ro.product.marketname"), pp("ro.config.marketing_name"),
                 pp("ro.product.vendor.marketname"), pp("ro.product.odm.marketname"),
                 pp("ro.product.system.marketname")):
        if not _is_blank(cand):
            market = cand
            break
    model_pretty = model.replace("_", " ") if model else ""
    market_pretty = market.replace("_", " ") if market else ""
    if not _is_blank(market_pretty):
        name = market_pretty if market_pretty.lower() != model_pretty.lower() else market_pretty
    else:
        name = model_pretty
    if not name:
        name = serial or "Android 设备"
    android_ver = rp("q_release") or pp("ro.build.version.release")
    codename = rp("q_release_codename") or pp("ro.build.version.release_or_codename")
    sdk = rp("q_sdk") or pp("ro.build.version.sdk")
    brand_title = brand.title() if brand else ""
    device_code = rp("q_device") or pp("ro.product.device")
    product_name = rp("q_product") or pp("ro.product.name")
    board = rp("q_board") or pp("ro.product.board")
    hardware = rp("q_hardware") or pp("ro.hardware")
    platform = rp("q_platform") or pp("ro.board.platform")
    soc_model = rp("q_soc_model") or pp("ro.soc.model")
    soc_maker = rp("q_soc_manufacturer") or pp("ro.soc.manufacturer")
    serial_no = rp("q_serial") or pp("ro.serialno") or serial

    cpu = parse_cpuinfo(raw.get("cpuinfo", ""))
    try:
        cores_sys = int(_num(raw.get("cpu_cores", "0")))
    except ValueError:
        cores_sys = 0
    cores = max(cpu["cores"], cores_sys)
    cpu_max_khz = _num(raw.get("cpu_max", "0"))
    cpu_max = f"{cpu_max_khz / 1000000:.2f} GHz" if cpu_max_khz > 0 else ""
    cpu_name = cpu["hardware"] or cpu["processor"] or soc_model or platform or hardware

    mem = parse_meminfo(raw.get("meminfo", ""))
    df_all = parse_df(raw.get("df", ""))
    storage = pick_storage(df_all)

    batt = parse_battery(raw.get("battery", ""))
    batt_pct = int(round(batt["level"] * 100.0 / batt["scale"])) if batt["level"] else None
    if batt_pct is not None:
        batt_pct = max(0, min(100, batt_pct))

    wm = parse_wm(raw.get("wm", ""))
    res = wm["override"] or wm["physical"]
    density = wm["override_density"] or wm["density"]
    refresh = parse_refresh_rate(raw.get("display", ""))
    inch = ""
    if res:
        try:
            w, h = (int(x) for x in res.split("x", 1))
            m_dpi = re.search(r"(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*dpi", raw.get("display", ""))
            if m_dpi:
                xdpi, ydpi = float(m_dpi.group(1)), float(m_dpi.group(2))
                diag = math.hypot(w, h) / ((xdpi + ydpi) / 2.0)
                inch = f"约 {diag:.1f} 英寸" if diag > 0 else ""
            elif density:
                diag = math.hypot(w, h) / float(density)
                inch = f"{diag:.2f} 英寸"
        except (ValueError, ZeroDivisionError):
            inch = ""
    gpu = parse_gpu(raw.get("gpu", ""))
    if not gpu and pp("ro.hardware.egl"):
        gpu = f"EGL 驱动 · {pp('ro.hardware.egl')}"

    up_sec = parse_uptime(raw.get("uptime", ""))
    load = parse_loadavg(raw.get("loadavg", ""))
    proc_count = int(_num(raw.get("processes", "0")))
    webview = parse_webview(raw.get("webview", ""))
    features = parse_features(raw.get("features", ""))
    feat_set = set(features)
    ips = parse_ipaddr(raw.get("ipaddr", ""))
    iplink = parse_iplink(raw.get("iplink", ""))
    ip_lines = []
    for it in ips:
        tag = "IPv4" if it["family"] == "inet" else "IPv6"
        state = iplink.get(it["iface"], "")
        if it["iface"] == "lo":
            state = "本机回环"
        ip_lines.append(f"{it['iface']} · {tag} {it['address']}" + (f"（{state}）" if state else ""))
    ip_text = "\n".join(ip_lines)

    feature_checks = [
        ("NFC", ("android.hardware.nfc",)),
        ("蓝牙", ("android.hardware.bluetooth", "android.hardware.bluetooth_le")),
        ("GPS / 定位", ("android.hardware.location.gps",)),
        ("摄像头", ("android.hardware.camera", "android.hardware.camera.any")),
        ("指纹识别", ("android.hardware.fingerprint",)),
        ("人脸识别", ("android.hardware.biometrics.face",)),
        ("陀螺仪", ("android.hardware.sensor.gyroscope",)),
        ("加速度传感器", ("android.hardware.sensor.accelerometer",)),
        ("光线传感器", ("android.hardware.sensor.light",)),
        ("距离传感器", ("android.hardware.sensor.proximity",)),
        ("USB Host", ("android.hardware.usb.host",)),
        ("Wi-Fi", ("android.hardware.wifi",)),
        ("Wi-Fi Direct", ("android.hardware.wifi.direct",)),
        ("热点", ("android.hardware.wifi.tether",)),
        ("蓝牙低功耗", ("android.hardware.bluetooth_le",)),
        ("Vulkan", ("android.hardware.vulkan.version",)),
        ("OpenGL ES 3.2", ("android.hardware.opengles.aep",)),
    ]
    feature_summary = [label for label, keys in feature_checks if any(k in feat_set for k in keys)]
    sensor_count = sum(1 for f in features if f.startswith("android.hardware.sensor."))

    selinux = rp("q_selinux") or ""
    flash_locked = rp("q_flash_locked") or pp("ro.boot.flash.locked")
    verified = rp("q_verified_boot") or pp("ro.boot.verifiedbootstate")
    vbmeta = rp("q_vbmeta_state") or pp("ro.boot.vbmeta.device_state")
    debuggable = rp("q_debuggable") or pp("ro.debuggable")
    secure = rp("q_secure") or pp("ro.secure")
    crypto_state = rp("q_crypto_state") or pp("ro.crypto.state")
    crypto_type = rp("q_crypto_type") or pp("ro.crypto.type")
    boot_state = ""
    if verified:
        boot_state = {"green": "已验证（Green）", "orange": "已解锁（Orange）",
                      "yellow": "已锁定（Yellow）", "red": "验证失败（Red）"}.get(verified.lower(), verified)
    elif flash_locked:
        boot_state = "已锁定" if flash_locked == "1" else "已解锁"
    selinux_text = {"enforcing": "强制模式（Enforcing）", "permissive": "宽容模式（Permissive）",
                    "disabled": "已禁用"}.get(selinux.lower(), selinux)
    usb_state = rp("q_usb_state") or pp("sys.usb.state")
    adb_enabled = "adb" in usb_state.lower()
    adb_text = "已启用（USB 配置含 adb）" if adb_enabled else "已连接（当前 ADB 会话可用）"
    debug_build = debuggable == "1"
    boot_unlocked = (verified.lower() == "orange" or flash_locked == "0"
                     or vbmeta.lower() == "unlocked")
    risk_notes = []
    if boot_unlocked:
        risk_notes.append("Bootloader 已解锁")
    if debug_build:
        risk_notes.append("系统为可调试构建（userdebug/eng），并不代表已 Root")
    root_text = "；".join(risk_notes)
    storage_text = ""
    if storage:
        storage_text = (f"已用 {format_bytes(storage['used'])} / 共 {format_bytes(storage['total'])}"
                        f"（可用 {format_bytes(storage['avail'])}）")
    rom_values = []
    for label, keys in _ROM_PROP_KEYS:
        vals = []
        for k in keys:
            v = _clean(props.get(k))
            if v and v not in vals:
                vals.append(v)
        if vals:
            rom_values.append(("、".join(vals), "定制系统版本"))

    dev_sections = []

    rows = []
    _row(rows, "设备名称", name)
    _row(rows, "设备型号", model_pretty)
    _row(rows, "品牌 / 厂商", brand_title)
    _row(rows, "设备代号", device_code, mono=True)
    _row(rows, "产品名称", product_name, mono=True)
    _row(rows, "序列号", serial_no, mono=True)
    _row(rows, "Android 版本", android_ver + (f"（{codename}）" if codename and codename != android_ver else ""))
    _row(rows, "SDK / API", sdk)
    _row(rows, "安全补丁", rp("q_security_patch") or pp("ro.build.version.security_patch"))
    _row(rows, "设备形态", rp("q_characteristics") or pp("ro.build.characteristics"))
    _row(rows, "语言 / 地区", _locale_text(rp("q_locale") or rp("q_locale2") or pp("persist.sys.locale") or pp("ro.product.locale"),
                                       rp("q_language") or pp("persist.sys.language"),
                                       rp("q_country") or pp("persist.sys.country")))
    _row(rows, "时区", rp("q_timezone") or pp("persist.sys.timezone"))
    dev_sections.append(_section("基本信息", "smartphone", rows))

    rows = []
    _row(rows, "处理器", cpu_name)
    if soc_model and soc_model.lower() not in cpu_name.lower():
        _row(rows, "SoC 型号", soc_model)
    _row(rows, "SoC 厂商", soc_maker)
    _row(rows, "CPU 核心数", f"{cores} 核" if cores else "")
    _row(rows, "最高主频", cpu_max)
    _row(rows, "CPU 架构", rp("q_cpu_abi") or pp("ro.product.cpu.abi") or cpu["arch"])
    _row(rows, "指令集", rp("q_cpu_abilist") or pp("ro.product.cpu.abilist"))
    _row(rows, "GPU", gpu)
    _row(rows, "主板 / 平台", platform or board)
    _row(rows, "硬件代号", hardware, mono=True)
    _row(rows, "内存（RAM）", f"{format_bytes(mem['total'])}（已用 {format_bytes(mem['used'])}，可用 {format_bytes(mem['available'])}）" if mem["total"] else "")
    if mem.get("swap_total"):
        _row(rows, "交换内存", f"{format_bytes(mem['swap_total'])}（可用 {format_bytes(mem['swap_free'])}）")
    dev_sections.append(_section("处理器与内存", "cpu", rows))

    rows = []
    _row(rows, "分辨率", res)
    _row(rows, "屏幕密度", f"{density} dpi" if density else "")
    _row(rows, "屏幕尺寸", inch)
    _row(rows, "刷新率", f"{refresh:g} Hz" if refresh else "")
    if wm["physical"] and wm["override"] and wm["physical"] != wm["override"]:
        _row(rows, "物理分辨率", wm["physical"])
    if wm["density"] and wm["override_density"] and wm["density"] != wm["override_density"]:
        _row(rows, "物理密度", f"{wm['density']} dpi")
    dev_sections.append(_section("屏幕与显示", "layers", rows))

    rows = []
    if batt_pct is not None:
        _row(rows, "当前电量", f"{batt_pct}%")
    _row(rows, "充电状态", batt["status"])
    _row(rows, "供电方式", batt["charging"])
    _row(rows, "电池健康", batt["health"])
    if batt["temperature"] is not None:
        _row(rows, "电池温度", f"{batt['temperature']:.1f} °C")
    if batt["voltage"] is not None:
        _row(rows, "电池电压", f"{batt['voltage']:.2f} V")
    _row(rows, "电池技术", batt["technology"])
    dev_sections.append(_section("电池", "activity", rows))

    rows = []
    if storage:
        _row(rows, "数据分区", f"{format_bytes(storage['total'])}（已用 {format_bytes(storage['used'])}，可用 {format_bytes(storage['avail'])}）")
        _row(rows, "使用率", f"{storage['use_pct']:.1f}%")
    for mount, label in (("/system", "系统分区"), ("/vendor", "厂商分区"), ("/cache", "缓存分区")):
        if mount in df_all:
            info = df_all[mount]
            _row(rows, label, f"{format_bytes(info['total'])}（已用 {format_bytes(info['used'])}）")
    dev_sections.append(_section("存储", "folder", rows))

    rows = []
    _row(rows, "IP 地址", ip_text)
    if feature_summary:
        _row(rows, "支持的特性", "、".join(feature_summary))
    if sensor_count:
        _row(rows, "传感器数量", f"{sensor_count} 类")
    _row(rows, "USB 配置", usb_state)
    dev_sections.append(_section("网络与连接", "link", rows))

    rows = []
    _row(rows, "SELinux", selinux_text)
    _row(rows, "启动验证", boot_state)
    if vbmeta:
        _row(rows, "vbmeta 状态", vbmeta)
    _row(rows, "加密状态", "已加密" if crypto_state.lower() == "encrypted" else crypto_state)
    _row(rows, "加密方式", crypto_type)
    _row(rows, "ADB 调试", adb_text)
    _row(rows, "系统构建类型", rp("q_build_type") or pp("ro.build.type"))
    _row(rows, "构建标签", rp("q_build_tags") or pp("ro.build.tags"))
    _row(rows, "风险提示", root_text)
    dev_sections.append(_section("安全与调试", "shield", rows))

    sys_sections = []
    rows = []
    os_title = _os_family(props)
    _row(rows, "操作系统", os_title)
    _row(rows, "Android 版本", android_ver + (f"（{codename}）" if codename and codename != android_ver else ""))
    _row(rows, "SDK / API", sdk)
    _row(rows, "安全补丁", rp("q_security_patch") or pp("ro.build.version.security_patch"))
    _row(rows, "Build 编号", rp("q_build_id") or pp("ro.build.display.id"), mono=True)
    _row(rows, "增量版本", rp("q_incremental") or pp("ro.build.version.incremental"), mono=True)
    _row(rows, "构建类型", rp("q_build_type") or pp("ro.build.type"))
    _row(rows, "构建标签", rp("q_build_tags") or pp("ro.build.tags"))
    _row(rows, "构建日期", rp("q_build_date") or pp("ro.build.date"))
    _row(rows, "构建主机", rp("q_build_host") or pp("ro.build.host"), mono=True)
    _row(rows, "构建用户", rp("q_build_user") or pp("ro.build.user"), mono=True)
    _row(rows, "Treble", rp("q_treble") or pp("ro.treble.enabled"))
    sys_sections.append(_section("系统版本", "gear", rows))

    rows = []
    for val, label in rom_values:
        _row(rows, label, val)
    _row(rows, "Build Flavor", rp("q_build_flavor") or pp("ro.build.flavor"), mono=True)
    _row(rows, "Build 指纹", rp("q_fingerprint") or pp("ro.build.fingerprint"), mono=True)
    _row(rows, "Bootloader", rp("q_bootloader") or pp("ro.bootloader"), mono=True)
    _row(rows, "基带版本", rp("q_baseband") or pp("gsm.version.baseband"), mono=True)
    sys_sections.append(_section("系统构建与固件", "layers", rows))

    rows = []
    _row(rows, "内核版本", raw.get("kernel", ""), mono=True)
    _row(rows, "运行时 ABI", rp("q_cpu_abi") or pp("ro.product.cpu.abi"))
    _row(rows, "ABI 列表", rp("q_cpu_abilist") or pp("ro.product.cpu.abilist"))
    if webview["package"]:
        _row(rows, "系统 WebView", f"{webview['package']} {webview['version']}".strip(), mono=True)
    _row(rows, "当前语言", _locale_text(rp("q_locale") or rp("q_locale2") or pp("persist.sys.locale") or pp("ro.product.locale"),
                                       rp("q_language") or pp("persist.sys.language"),
                                       rp("q_country") or pp("persist.sys.country")))
    _row(rows, "时区", rp("q_timezone") or pp("persist.sys.timezone"))
    _row(rows, "系统属性总数", str(len(props)) if props else "")
    _row(rows, "系统特性总数", str(len(features)) if features else "")
    sys_sections.append(_section("运行时与区域", "layers", rows))

    rows = []
    if up_sec:
        _row(rows, "已运行时间", format_duration(up_sec))
        try:
            boot_at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - up_sec))
            _row(rows, "预计开机时间", boot_at)
        except (OverflowError, OSError, ValueError):
            pass
    _row(rows, "平均负载", f"1 分钟 {load['1']} · 5 分钟 {load['5']} · 15 分钟 {load['15']}" if load["1"] else "")
    _row(rows, "进程数量", f"{proc_count} 个" if proc_count else "")
    _row(rows, "内存使用", f"{format_bytes(mem['used'])} / {format_bytes(mem['total'])}（{_pct(mem['used'], mem['total'])}）" if mem["total"] else "")
    _row(rows, "存储使用", storage_text)
    sys_sections.append(_section("运行状态", "activity", rows))

    rows = []
    _row(rows, "SELinux", selinux_text)
    _row(rows, "启动验证", boot_state)
    _row(rows, "设备加密", ("已加密 · " + crypto_type) if crypto_state.lower() == "encrypted" and crypto_type else ("已加密" if crypto_state.lower() == "encrypted" else crypto_state))
    _row(rows, "ADB 调试", adb_text)
    _row(rows, "无线调试端口", rp("q_adb_tcp") or pp("service.adb.tcp.port"))
    _row(rows, "USB 配置", usb_state)
    _row(rows, "风险提示", root_text)
    sys_sections.append(_section("安全状态", "shield", rows))

    metrics_dev = [
        {"label": "内存", "value": format_bytes(mem["total"]) or "—",
         "sub": f"已用 {_pct(mem['used'], mem['total'])}" if mem["total"] else "",
         "ratio": (mem["used"] / mem["total"]) if mem["total"] else None, "color": T_BLUE},
        {"label": "存储", "value": format_bytes(storage.get("total")) or "—",
         "sub": f"已用 {storage['use_pct']:.0f}%" if storage else "",
         "ratio": (storage["used"] / storage["total"]) if storage and storage.get("total") else None, "color": T_GREEN},
        {"label": "电池", "value": f"{batt_pct}%" if batt_pct is not None else "—",
         "sub": batt["status"] or "", "ratio": (batt_pct / 100.0) if batt_pct is not None else None,
         "color": T_ORANGE if (batt_pct is not None and batt_pct <= 20) else T_GREEN},
        {"label": "屏幕", "value": res.replace("x", "×") if res else "—",
         "sub": (f"{refresh:g} Hz" + (" · " + inch if inch else "")) if refresh else inch, "ratio": None, "color": T_PURPLE},
    ]
    metrics_sys = [
        {"label": "Android", "value": android_ver or "—", "sub": f"SDK {sdk}" if sdk else "",
         "ratio": None, "color": T_BLUE},
        {"label": "内存使用", "value": _pct(mem["used"], mem["total"]) or "—",
         "sub": f"{format_bytes(mem['used'])} / {format_bytes(mem['total'])}" if mem["total"] else "",
         "ratio": (mem["used"] / mem["total"]) if mem["total"] else None, "color": T_PURPLE},
        {"label": "已运行", "value": _short_duration(up_sec) or "—",
         "sub": format_duration(up_sec) if up_sec else "", "ratio": None, "color": T_GREEN},
        {"label": "系统属性", "value": str(len(props)) if props else "—",
         "sub": f"{len(features)} 项系统特性" if features else "", "ratio": None, "color": T_ORANGE},
    ]

    badge = f"Android {android_ver} · SDK {sdk}" if android_ver or sdk else ""
    sub_parts = [p for p in (brand_title, model_pretty if model_pretty.lower() != name.lower() else "", serial) if p]
    subtitle = " · ".join(sub_parts)

    return {
        "schema": 1,
        "serial": serial,
        "fetched_at": fetched_at,
        "name": name,
        "model": model_pretty,
        "brand": brand_title,
        "android": android_ver,
        "sdk": sdk,
        "subtitle": subtitle,
        "badge": badge,
        "stats": {
            "ram_total": mem["total"], "ram_used": mem["used"], "ram_avail": mem["available"],
            "storage_total": storage.get("total", 0), "storage_used": storage.get("used", 0),
            "storage_avail": storage.get("avail", 0), "storage_pct": storage.get("use_pct", 0),
            "battery": batt_pct, "battery_status": batt["status"],
            "battery_temp": batt["temperature"], "battery_voltage": batt["voltage"],
            "resolution": res, "density": density, "refresh": refresh, "inch": inch,
            "cores": cores, "cpu_max": cpu_max, "uptime": up_sec,
            "processes": proc_count, "prop_count": len(props), "feature_count": len(features),
            "ip": ip_lines,
        },
        "device_sections": dev_sections,
        "system_sections": sys_sections,
        "metrics_device": metrics_dev,
        "metrics_system": metrics_sys,
        "props": dict(sorted(props.items())),
        "features": features,
        "feature_summary": feature_summary,
    }


T_BLUE = "#0A7CFF"
T_GREEN = "#34C759"
T_ORANGE = "#FF9500"
T_PURPLE = "#AF52DE"


def _short_duration(seconds) -> str:
    try:
        s = int(float(seconds))
    except (TypeError, ValueError):
        return ""
    if s <= 0:
        return ""
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m, sec = divmod(rem, 60)
    if d:
        return f"{d} 天"
    if h:
        return f"{h} 小时"
    if m:
        return f"{m} 分"
    return f"{sec} 秒"


def _pct(used, total) -> str:
    if not total:
        return ""
    return f"{used * 100.0 / total:.0f}%"


def _locale_text(locale: str, lang: str, country: str) -> str:
    if locale and not _is_blank(locale):
        return locale
    parts = [p for p in (lang, country) if p and not _is_blank(p)]
    return "-".join(parts)


def _os_family(props: dict) -> str:
    checks = [
        ("HarmonyOS NEXT", ("ro.build.harmony.version",)),
        ("HarmonyOS", ("hw_sc.build.platform.version", "ro.build.version.harmony")),
        ("MagicOS", ("ro.build.version.magic",)),
        ("EMUI", ("ro.build.version.emui",)),
        ("HyperOS / MIUI", ("ro.mi.os.version.name", "ro.miui.ui.version.name", "ro.mi.build.version")),
        ("ColorOS", ("ro.build.version.oplusrom", "ro.build.version.opporom")),
        ("OriginOS / Funtouch OS", ("ro.vivo.os.version",)),
        ("One UI", ("ro.build.version.oneui",)),
        ("OxygenOS", ("ro.build.version.oxygenos",)),
        ("Flyme", ("ro.build.display.id",)),
    ]
    for label, keys in checks:
        if label == "Flyme":
            val = (props.get("ro.build.display.id", "") or "").lower()
            if "flyme" in val:
                return "Flyme"
            continue
        for k in keys:
            if _clean(props.get(k)):
                return label
    brand = (props.get("ro.product.brand", "") or "").lower()
    maker = (props.get("ro.product.manufacturer", "") or "").lower()
    if "google" in brand or "google" in maker:
        return "Android（Google 原生）"
    return "Android"


def section_text(info: dict, kind: str = "device") -> str:
    info = info or {}
    lines = [f"{'设备详情' if kind == 'device' else '系统详情'} · {info.get('name', '')}"]
    if info.get("fetched_at"):
        lines.append(f"读取时间：{info['fetched_at']}")
    lines.append("")
    sections = info.get("device_sections" if kind == "device" else "system_sections") or []
    for sec in sections:
        lines.append(f"【{sec['title']}】")
        for row in sec.get("rows", []):
            label, value = row[0], row[1]
            mono = row[2] if len(row) > 2 else False
            if "\n" in value:
                lines.append(f"{label}：")
                lines.extend(f"  {v}" for v in value.splitlines())
            else:
                lines.append(f"{label}：{value}")
        lines.append("")
    if kind == "system":
        props = info.get("props") or {}
        if props:
            lines.append(f"【全部系统属性（{len(props)} 项）】")
            for k, v in props.items():
                lines.append(f"{k}={v}")
            lines.append("")
        feats = info.get("features") or []
        if feats:
            lines.append(f"【系统特性（{len(feats)} 项）】")
            lines.extend(feats)
            lines.append("")
    return "\n".join(lines).strip()
