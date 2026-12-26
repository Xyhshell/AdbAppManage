from __future__ import annotations

import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import zipfile

try:
    HERE = os.path.dirname(os.path.abspath(__file__))
except Exception:
    HERE = getattr(sys, "_MEIPASS", os.getcwd())
if HERE and HERE not in sys.path:
    sys.path.insert(0, HERE)

from adbapp import APP_AUTHOR, APP_COPYRIGHT, APP_DESCRIPTION, APP_NAME, APP_TITLE, __version__  # noqa: E402
from adbapp.core import adb as A  # noqa: E402
from adbapp.core import apkname as APK  # noqa: E402
from adbapp.core import devinfo as DI  # noqa: E402
from adbapp.core import paths as PATHS  # noqa: E402
from adbapp.core import profile as P  # noqa: E402
from adbapp.core import risk as R  # noqa: E402
from adbapp.core.store import Store, safe_filename  # noqa: E402

_FAILED = []


def check(name: str, cond: bool, detail: str = ""):
    if cond:
        print(f"  [ok] {name}")
    else:
        print(f"  [FAIL] {name} {detail}")
        _FAILED.append(name)


DEVICES_SAMPLE = """* daemon not running; starting now at tcp:5037
* daemon started successfully
adb server version (39) doesn't match this client (41); killing...
List of devices attached
AC9C024C11002895       device product:PTP-AN20 model:PTP_AN20 device:HNPTP transport_id:1
emulator-5554          offline transport_id:2
R58M12345AB            unauthorized usb:1-3 transport_id:3

"""

PACKAGES_SAMPLE = """Error: java.lang.SecurityException: Shell does not have permission to access user 10
package:/data/app/~~s0epjek2iZ0FmQCIgBZ8ew==/com.demo.mall-sGDc9WBmHbsBxYqpgp05xA==/base.apk=com.demo.mall versionCode:1200590203 uid:10288
package:/data/app/~~V3nmO251uwFO69OmnuzSTg==/com.demo.alpha-K8Pv4GhyL6CK7VkKbMj5Aw==/base.apk=com.demo.alpha versionCode:390 uid:10322
package:com.legacy.app
package:/system/app/Settings/Settings.apk=com.android.settings versionCode:37 uid:1000
"""

DUMPSYS_SAMPLE = """Activity Resolver Table:
  Schemes:
      fake:
        882c7e5 com.demo.one/com.demo.Main filter abc
Packages:
  Package [com.demo.one] (e222fb0):
    appId=10288
    codePath=/data/app/~~abc==/com.demo.one-xyz==
    primaryCpuAbi=arm64-v8a
    versionCode=1200590203 minSdk=21 targetSdk=30
    versionName=12.59.203
    apkSigningVersion=2
    flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA ]
    lastUpdateTime=2026-06-04 23:23:51
    installerPackageName=com.huawei.appmarket
    requested permissions:
      android.permission.INTERNET
      android.permission.CAMERA
      android.permission.READ_EXTERNAL_STORAGE
    install permissions:
      android.permission.INTERNET: granted=true
    User 0: ceDataInode=43909 installed=true hidden=false suspended=false stopped=true lastStoppedCaller=android enabled=0
      dataDir=/data/user/0/com.demo.one
      firstInstallTime=2026-02-23 17:06:00
      runtime permissions:
        android.permission.CAMERA: granted=true, flags=[ USER_SET ]
  Package [com.android.settings] (a1b2c3d):
    codePath=/system/app/Settings
    primaryCpuAbi=null
    versionCode=37 minSdk=31 targetSdk=36
    versionName=17.0
    flags=[ SYSTEM HAS_CODE ]
    lastUpdateTime=2025-01-01 08:00:00
    installerPackageName=null
    requested permissions:
    User 0: installed=true enabled=0
      firstInstallTime=2024-12-01 10:00:00
Hidden system packages:
  Package [com.hidden.thing] (ffff):
    versionName=9.9
Dexopt state:
  [com.demo.one]
    path: /data/app/base.apk
"""


class FakeClient:
    def __init__(self, responses=None):
        self.calls = []
        self.responses = responses or {}
        self.path = "adb"

    def run(self, args, serial=None, timeout=30.0, binary=False):
        self.calls.append((serial, list(args)))
        key = " ".join(args)
        out, err, code = ("", "", 0)
        for pattern, resp in self.responses.items():
            if pattern in key:
                out, err, code = resp
                break
        return A.AdbResult(code == 0, code, out, err, ["adb"] + list(args))


DUMPSYS_BLANK_SAMPLE = """Packages:

  Package [com.blank.app] (e222fb0):

    codePath=/data/app/~~abc==/com.blank.app-xyz==

    primaryCpuAbi=arm64-v8a

    versionCode=3040 minSdk=24 targetSdk=34

    versionName=8.0.69

    apkSigningVersion=2

    lastUpdateTime=2026-02-23 17:07:30

    installerPackageName=null

    flags=[ HAS_CODE ]

    requested permissions:

      android.permission.INTERNET

      android.permission.CAMERA

      android.permission.POST_NOTIFICATIONS

    install permissions:

      android.permission.INTERNET: granted=true

    User 0: ceDataInode=1 installed=true enabled=0

      firstInstallTime=2026-02-24 08:03:07
"""


def test_parsers():
    print("- 解析器")
    devs = A.parse_devices(DEVICES_SAMPLE)
    check("设备数量为 3", len(devs) == 3, str(devs))
    check("在线设备型号与序列号", devs[0].online and devs[0].model == "PTP_AN20" and devs[0].transport_id == "1")
    check("离线/未授权状态识别", devs[1].state == "offline" and devs[2].state == "unauthorized")
    check("display_name 美化", devs[0].display_name == "PTP AN20")

    pkgs = A.parse_package_list(PACKAGES_SAMPLE)
    check("包数量为 4", len(pkgs) == 4, str(list(pkgs)))
    m = pkgs["com.demo.mall"]
    check("解析 versionCode/uid", m["version_code"] == 1200590203 and m["uid"] == 10288)
    check("解析 apk 路径", m["apk_path"].endswith("base.apk") and "==" in m["apk_path"])
    check("兼容旧格式无路径", pkgs["com.legacy.app"]["apk_path"] == "" and pkgs["com.legacy.app"]["version_code"] == 0)
    check("过滤 SecurityException 噪声", "Error" not in "".join(pkgs.keys()))

    details = A.parse_dumpsys_packages(DUMPSYS_SAMPLE)
    check("详情只含 Packages 段两包", set(details.keys()) == {"com.demo.one", "com.android.settings"}, str(list(details)))
    d = details["com.demo.one"]
    check("versionName / versionCode", d.version_name == "12.59.203" and d.version_code == 1200590203)
    check("minSdk / targetSdk", d.min_sdk == 21 and d.target_sdk == 30)
    check("CPU 架构 / 签名方案", d.abi == "arm64-v8a" and d.signing == "2")
    check("安装来源映射前数据", d.installer == "com.huawei.appmarket")
    check("安装/更新时间", d.first_install == "2026-02-23 17:06:00" and d.last_update == "2026-06-04 23:23:51")
    check("请求权限数", d.perm_count == 3, str(d.perm_count))
    check("第三方包不带 SYSTEM 标记", d.system is False)
    s = details["com.android.settings"]
    check("系统应用 SYSTEM 标记", s.system is True and s.abi == "")
    check("忽略 Hidden system packages", "com.hidden.thing" not in details)

    bd = A.parse_dumpsys_packages(DUMPSYS_BLANK_SAMPLE).get("com.blank.app")
    check("兼容空行分隔的新版 dumpsys", bd is not None and bd.version_name == "8.0.69"
          and bd.version_code == 3040 and bd.target_sdk == 34 and bd.perm_count == 3
          and bd.first_install == "2026-02-24 08:03:07" and bd.installer == ""
          and bd.signing == "2", str(bd))

    paths = A.parse_apk_paths("package:/data/app/x/base.apk\npackage:/data/app/x/split_config.arm64_v8a.apk\n")
    check("pm path 多路径解析", len(paths) == 2 and paths[1].endswith("split_config.arm64_v8a.apk"))


def test_scope_and_models():
    print("- 分类与模型")
    apps = [
        A.AppInfo("com.a.third", apk_path="/data/app/a/base.apk", version_code=5, system=False, enabled=True),
        A.AppInfo("com.b.sys", apk_path="/system/app/b/base.apk", version_code=7, system=True, enabled=True),
        A.AppInfo("com.c.disabled", version_code=9, system=False, enabled=False),
    ]
    check("第三方=非系统", [a.package for a in apps if A.in_scope(a, "third")] == ["com.a.third", "com.c.disabled"])
    check("系统", [a.package for a in apps if A.in_scope(a, "system")] == ["com.b.sys"])
    check("已启用", [a.package for a in apps if A.in_scope(a, "enabled")] == ["com.a.third", "com.b.sys"])
    check("已停用", [a.package for a in apps if A.in_scope(a, "disabled")] == ["com.c.disabled"])
    check("全部", len([a for a in apps if A.in_scope(a, "all")]) == 3)
    check("matches 关键字", apps[0].matches(["third"]) and apps[0].matches(["base", "5"]) and not apps[0].matches(["sys"]))
    check("apk_name 派生", apps[0].apk_name == "base.apk" and apps[2].apk_name == "")
    check("应用详情挂载", (lambda a: (a.apply_detail(A.AppDetails(version_name="1.0", version_code=5, target_sdk=33)), a.version_name == "1.0" and a.target_sdk == 33)[1])(A.AppInfo("com.x.y", version_code=5)))


def test_service_commands():
    print("- 命令构造与结果判定")
    client = FakeClient({
        "pm uninstall --user 0 com.ok.app": ("Success", "", 0),
        "pm uninstall --user 0 com.bad.app": ("Failure [DELETE_FAILED_INTERNAL_ERROR]", "", 0),
        "pm disable-user --user 0 com.ok.app": ("Package com.ok.app new state: disabled-user", "", 0),
        "pm disable-user --user 0 com.prot.app": ("Exception occurred while executing 'disable-user':\njava.lang.SecurityException", "", 0),
        "pm enable --user 0 com.off.app": ("Package com.off.app new state: enabled", "", 0),
        "am force-stop": ("", "", 0),
        "pm clear --user 0": ("Success", "", 0),
        "monkey -p com.ok.app": ("Events injected: 1", "", 0),
        "monkey -p com.noui.app": ("** No activities found to run, monkey aborted.", "", 0),
        "install -r -d": ("Performing Streamed Install\nSuccess", "", 0),
        "dumpsys package com.demo.one": (DUMPSYS_SAMPLE, "", 0),
    })
    svc = A.AdbService(client)

    r = svc.uninstall("S1", "com.ok.app")
    check("卸载成功判定", r.ok and "pm uninstall --user 0 com.ok.app" in r.cmd, r.cmd)
    r = svc.uninstall("S1", "com.bad.app")
    check("卸载失败含中文原因", (not r.ok) and "DELETE_FAILED_INTERNAL_ERROR" in r.message and "拒绝" in r.message, r.message)
    r = svc.uninstall("S1", "bad pkg; rm")
    check("非法包名被拒绝", (not r.ok) and "非法包名" in r.message)

    r = svc.disable("S1", "com.ok.app")
    check("停用命令与判定", r.ok and "pm disable-user --user 0 com.ok.app" in r.cmd)
    r = svc.disable("S1", "com.prot.app")
    check("停用受保护应用失败", (not r.ok) and "禁止停用" in r.message, r.message)
    r = svc.enable("S1", "com.off.app")
    check("启用命令为 pm enable --user 0（修正原 -d 误用）", r.ok and "pm enable --user 0 com.off.app" in r.cmd and "-d" not in r.cmd, r.cmd)

    check("强制停止", svc.force_stop("S1", "com.ok.app").ok)
    check("清除数据", svc.clear_data("S1", "com.ok.app").ok)
    check("启动成功", svc.launch("S1", "com.ok.app").ok)
    r = svc.launch("S1", "com.noui.app")
    check("无启动界面提示", (not r.ok) and "没有可启动" in r.message, r.message)

    r = svc.install_apk("S1", r"C:\tmp\demo app.apk", reinstall=True, downgrade=True)
    check("降级安装参数 -r -d", r.ok and "install -r -d" in r.cmd, r.cmd)
    r = svc.install_apk("S1", r"C:\tmp\demo.apk", reinstall=False, downgrade=False)
    check("普通安装不带 -r -d", " -r " not in r.cmd and " -d " not in r.cmd, r.cmd)

    d = svc.load_detail("S1", "com.demo.one")
    check("单包详情查询", d is not None and d.version_name == "12.59.203")
    check("设备序列号传递给 adb -s", client.calls[0][0] == "S1")

    check("安装失败原因映射", "允许降级安装" in A.explain_install_failure("Failure [INSTALL_FAILED_VERSION_DOWNGRADE]"))
    check("未知失败回退原始文本", "boom" in A.explain_install_failure("something\nboom"))


def test_store():
    print("- 配置与缓存")
    with tempfile.TemporaryDirectory() as tmp:
        st = Store(tmp)
        st.set("scope", "all")
        st.set("bounds", [10, 20, 1200, 800])
        st.remember_details("SERIAL1", {"com.a": (5, A.AppDetails(version_name="1.5", version_code=5, target_sdk=34))})
        st.save()
        st.save_cache()
        st2 = Store(tmp)
        check("配置持久化", st2.get("scope") == "all" and st2.get("bounds") == [10, 20, 1200, 800])
        cached = st2.cached_details("SERIAL1")
        check("详情缓存持久化", "com.a" in cached and cached["com.a"][0] == 5 and cached["com.a"][1].version_name == "1.5")
        check("缓存对象可转回 AppDetails", isinstance(cached["com.a"][1], A.AppDetails))
        cache_dir = os.path.join(tmp, "cache")
        check("详情缓存独立写入 cache/details",
              os.path.isfile(os.path.join(cache_dir, "details", "SERIAL1.json")))
        with open(os.path.join(cache_dir, "tmp", "junk.bin"), "wb") as fh:
            fh.write(b"x" * 2048)
        st2.save_device_info("SERIAL1", {"serial": "SERIAL1", "name": "Demo"})
        check("信息快照独立写入 cache/info",
              os.path.isfile(os.path.join(cache_dir, "info", "SERIAL1.json")))
        stats = st2.cache_stats()
        check("缓存统计包含 details/info/tmp", stats["files"] >= 3 and stats["bytes"] >= 2048
              and set(stats["parts"]) == {"details", "info", "tmp"}, str(stats))
        st2.save_profile("SERIAL1", {"schema": 1, "serial": "SERIAL1", "apps": {"com.a": {}}, "groups": {}})
        res = st2.clear_cache()
        check("清理缓存只清 cache 并返回统计", res["errors"] == [] and res["files"] >= 3
              and st2.cache_stats()["files"] == 0, str(res))
        check("清理缓存不影响 data 持久数据",
              os.path.isfile(os.path.join(tmp, "data", "profiles", "SERIAL1.json"))
              and os.path.isfile(os.path.join(tmp, "config.json")))
        check("清理后 cache 子目录自动重建",
              all(os.path.isdir(os.path.join(cache_dir, d)) for d in ("details", "info", "tmp")))
    with tempfile.TemporaryDirectory() as tmp:
        bad = os.path.join(tmp, "config.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        st3 = Store(tmp)
        check("损坏配置回退默认值", st3.get("scope") == "third")


def test_find_adb():
    print("- adb 定位")
    with tempfile.TemporaryDirectory() as tmp:
        fake = os.path.join(tmp, "adb.exe" if A.IS_WIN else "adb")
        with open(fake, "w") as fh:
            fh.write("")
        old = os.environ.get("ADBAPP_ADB_PATH")
        os.environ["ADBAPP_ADB_PATH"] = fake
        try:
            check("环境变量 ADBAPP_ADB_PATH 优先", A.find_adb("") == fake)
            check("配置路径优先于环境变量", A.find_adb(fake) == fake)
        finally:
            if old is None:
                os.environ.pop("ADBAPP_ADB_PATH", None)
            else:
                os.environ["ADBAPP_ADB_PATH"] = old


def test_risk():
    print("- 风险分级")
    prot = ["com.android.systemui", "com.android.settings", "com.android.shell", "com.android.phone",
            "com.android.providers.media", "com.android.permissioncontroller"]
    risky = ["com.android.webview", "com.google.android.gms", "com.android.vending",
             "com.android.inputmethod.latin", "com.android.bluetooth", "com.android.nfc"]
    plain = ["com.demo.chat", "com.example.demo", "com.example.video"]
    check("受保护组件识别", all(R.classify(p).is_protected for p in prot), str([R.classify(p).level for p in prot]))
    check("高风险组件识别", all(R.classify(p).is_risky for p in risky), str([R.classify(p).level for p in risky]))
    check("普通应用无风险标记", all(not R.classify(p).level for p in plain), str([R.classify(p).level for p in plain]))
    check("风险原因非空", all(R.classify(p).reason for p in prot + risky))
    check("is_protected 快捷判断", R.is_protected("com.android.systemui") and not R.is_protected("com.demo.chat"))
    g = R.groups_for("com.android.systemui")
    check("groups_for 分类", g == ("protected",) and R.groups_for("com.android.webview") == ("risky",)
          and R.groups_for("com.demo.chat") == (), str(g))


def test_guard():
    print("- 受保护组件本地拦截")
    client = FakeClient({})
    svc = A.AdbService(client)
    for action, label in (("uninstall", "卸载"), ("disable", "停用"), ("clear_data", "清除数据")):
        r = getattr(svc, action)("S1", "com.android.systemui")
        check(f"受保护组件禁止{label}", (not r.ok) and f"禁止{label}" in r.message and "受保护" in r.message, r.message)
    check("拦截时不调用 adb", len(client.calls) == 0, str(client.calls))
    r = svc.enable("S1", "com.android.systemui")
    check("启用不受拦截限制（走 adb）", "pm enable" in r.cmd or len(client.calls) >= 1, r.cmd)


def test_display_name():
    print("- 显示名称与分类")
    a = A.AppInfo("com.demo.chat", version_code=5)
    check("无名称时回退包名", a.display_name == "com.demo.chat" and a.category == "第三方")
    a.name = "Demo Chat"
    check("有名称时显示软件名", a.display_name == "Demo Chat" and a.matches(["demo chat"]))
    s = A.AppInfo("com.android.systemui", version_code=37, system=True)
    check("受保护分类", s.category == "受保护" and s.risk_level == R.LEVEL_PROTECTED)
    k = A.AppInfo("com.android.webview", version_code=131, system=True)
    check("高风险分类", k.category == "高风险" and k.risk_level == R.LEVEL_RISKY)
    check("风险应用 scope", A.in_scope(s, "protected") and A.in_scope(k, "protected") and not A.in_scope(a, "protected"))


def _spool(strings):
    offsets, data = [], b""
    for s in strings:
        b = s.encode("utf-8")
        n1 = bytes([len(s)]) if len(s) < 0x80 else bytes([0x80 | (len(s) >> 8), len(s) & 0xFF])
        n2 = bytes([len(b)]) if len(b) < 0x80 else bytes([0x80 | (len(b) >> 8), len(b) & 0xFF])
        offsets.append(len(data))
        data += n1 + n2 + b + b"\x00"
    while len(data) % 4:
        data += b"\x00"
    start = 28 + 4 * len(strings)
    head = struct.pack("<HHIIIIII", 0x0001, 28, start + len(data), len(strings), 0, 0x100, start, 0)
    return head + b"".join(struct.pack("<I", o) for o in offsets) + data


def _axml(label=None, res_id=None):
    pool = ["label", "http://schemas.android.com/apk/res/android", "application", "manifest"]
    if label is not None:
        pool.append(label)
        raw_idx, vtype, vdata = 4, 0x03, 4
    else:
        raw_idx, vtype, vdata = 0xFFFFFFFF, 0x01, res_id
    sp = _spool(pool)
    resmap = struct.pack("<HHII", 0x0180, 8, 12, 0x01010001)
    attr = struct.pack("<III", 1, 0, raw_idx) + struct.pack("<HBBI", 8, 0, vtype, vdata)
    ext = struct.pack("<IIHHHHHH", 0xFFFFFFFF, 2, 20, 20, 1, 0, 0, 0)
    elem = struct.pack("<HHIII", 0x0102, 16, 56, 1, 0xFFFFFFFF) + ext + attr
    body = sp + resmap + elem
    return struct.pack("<HHI", 0x0003, 8, 8 + len(body)) + body


def _arsc(configs, compact=False):
    gstrings = ["Default Name", "中文名称", "English Name"]
    gpool = _spool(gstrings)
    inner = b""
    for lang, region, sidx in configs:
        cfg = bytearray(48)
        struct.pack_into("<I", cfg, 0, 48)
        if lang:
            cfg[8:10] = lang.encode("ascii")
        if region:
            cfg[10:12] = region.encode("ascii")
        chsz = 20 + len(cfg)
        entries_start = chsz + 4
        size = entries_start + (8 if compact else 16)
        head = struct.pack("<HHIBBHII", 0x0201, chsz, size, 1, 0, 0, 1, entries_start) + bytes(cfg)
        if compact:
            entry = struct.pack("<HHI", 0, 0x0308, sidx)
        else:
            entry = struct.pack("<HHI", 8, 0, 0) + struct.pack("<HBBI", 8, 0, 0x03, sidx)
        inner += head + struct.pack("<I", 0) + entry
    phsz = 288
    pkg = (struct.pack("<HHII", 0x0200, phsz, phsz + len(inner), 0x7F)
           + b"\x00" * 256 + b"\x00" * 16 + b"\x00" * 4 + inner)
    return struct.pack("<HHII", 0x0002, 12, 12 + len(gpool) + len(pkg), 1) + gpool + pkg


def test_apkname():
    print("- APK 软件名解析（AXML / ARSC）")
    with tempfile.TemporaryDirectory() as tmp:
        def make_apk(name, manifest, arsc=None):
            path = os.path.join(tmp, name)
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr("AndroidManifest.xml", manifest)
                if arsc is not None:
                    zf.writestr("resources.arsc", arsc)
            return path

        p = make_apk("literal.apk", _axml(label="示例应用"))
        check("AXML 字面量标签", APK.apk_label(p) == "示例应用", APK.apk_label(p))
        p = make_apk("literal_en.apk", _axml(label="Demo App"))
        check("AXML 英文标签", APK.apk_label(p) == "Demo App", APK.apk_label(p))
        p = make_apk("ref.apk", _axml(res_id=0x7F010000), _arsc([("", "", 0), ("en", "US", 2), ("zh", "CN", 1)]))
        check("ARSC 资源引用优先 zh-CN", APK.apk_label(p) == "中文名称", APK.apk_label(p))
        p = make_apk("ref_default.apk", _axml(res_id=0x7F010000), _arsc([("", "", 0), ("en", "US", 2)]))
        check("ARSC 无中文时回落默认配置", APK.apk_label(p) == "Default Name", APK.apk_label(p))
        p = make_apk("ref_other.apk", _axml(res_id=0x7F010000), _arsc([("en", "US", 2)]))
        check("ARSC 仅其他语言", APK.apk_label(p) == "English Name", APK.apk_label(p))
        p = make_apk("ref_compact.apk", _axml(res_id=0x7F010000),
                     _arsc([("", "", 0), ("zh", "CN", 1)], compact=True))
        check("ARSC 紧凑条目（Android 14+）", APK.apk_label(p) == "中文名称", APK.apk_label(p))

        full = io.BytesIO()
        with zipfile.ZipFile(full, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("META-INF/MANIFEST.MF", b"x" * 300)
            zf.writestr("AndroidManifest.xml", _axml(res_id=0x7F010000))
            zf.writestr("resources.arsc", _arsc([("", "", 0), ("zh", "CN", 1)]))
        raw_full = full.getvalue()
        cd_off, cd_size, cnt = APK.zip_directory_info(raw_full[-4096:], len(raw_full))
        check("EOCD 定位中央目录", cd_off > 0 and cd_size > 0 and cnt == 3, f"{cd_off},{cd_size},{cnt}")
        cd = raw_full[cd_off:cd_off + cd_size]
        ents = APK.parse_central_directory(cd)
        check("中央目录读取条目", "AndroidManifest.xml" in ents and "resources.arsc" in ents
              and ents["AndroidManifest.xml"][1] > 0, str(ents))
        lo, cs, method, _us = ents["AndroidManifest.xml"]
        seg = raw_full[lo:lo + 30 + 600 + cs]
        man = APK.inflate_entry(seg, cs, method)
        check("按偏移截取并解压清单", bool(man) and man[:4] == b"\x03\x00\x08\x00", man[:4].hex())
        check("EOCD 非法输入返回 0", APK.zip_directory_info(b"garbage", 100) == (0, 0, 0))
        p = make_apk("broken.apk", b"not a manifest", _arsc([("zh", "CN", 1)]))
        check("损坏 APK 返回空字符串", APK.apk_label(p) == "")
        check("不存在文件返回空字符串", APK.apk_label(os.path.join(tmp, "missing.apk")) == "")

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\n" + b"x" * 500)
            zf.writestr("AndroidManifest.xml", _axml(res_id=0x7F010000))
            zf.writestr("resources.arsc", _arsc([("", "", 0), ("zh", "CN", 1)]))
            zf.writestr("classes.dex", b"dex\n035\x00" + b"\x00" * 4096)
        raw = buf.getvalue()
        check("流式解析（压缩 APK 头部）", APK.label_from_stream(raw) == "中文名称", APK.label_from_stream(raw))
        cut = raw[:len(raw) // 2]
        part = APK.label_from_stream(cut)
        check("流式解析截断不抛异常", part in ("", "中文名称"), repr(part))
        check("流式解析无 ZIP 返回空", APK.label_from_stream(b"not a zip at all") == "")
        check("流式解析空字节返回空", APK.label_from_stream(b"") == "")
        buf2 = io.BytesIO()
        with zipfile.ZipFile(buf2, "w", zipfile.ZIP_STORED) as zf:
            zf.writestr("AndroidManifest.xml", _axml(label="直读名称"))
        check("流式解析（存储方式+字面量）", APK.label_from_stream(buf2.getvalue()) == "直读名称")


def test_profile():
    print("- 设备档案与禁用名单")
    class Dev:
        serial = "SERIAL/01"
        market = "Demo Phone 9 Pro"
        model = "demo9pro"
        brand = "demotech"
        android = "16"
        sdk = "36"
        abi = "arm64-v8a"
        resolution = "1280x2856"

    apps = [
        A.AppInfo("com.demo.chat", version_code=100, system=False, enabled=True),
        A.AppInfo("com.demo.video", version_code=200, system=False, enabled=False),
        A.AppInfo("com.android.systemui", version_code=37, system=True, enabled=True),
        A.AppInfo("com.android.webview", version_code=131, system=True, enabled=True),
    ]
    for a, vn in zip(apps, ("8.0", "8.3", "17", "131")):
        a.apply_detail(A.AppDetails(version_name=vn, version_code=a.version_code))
    apps[0].name = "Demo Chat"
    snap = P.build_snapshot("SERIAL/01", Dev(), apps, saved_at="2026-01-02 03:04:05")
    check("快照基础字段", snap["schema"] == 1 and snap["serial"] == "SERIAL/01" and snap["saved_at"] == "2026-01-02 03:04:05")
    check("快照设备信息", snap["device"]["market"] == "Demo Phone 9 Pro" and snap["device"]["android"] == "16")
    g = snap["groups"]
    check("快照分组", g["disabled"] == ["com.demo.video"] and g["third"] == ["com.demo.chat", "com.demo.video"]
          and g["system"] == ["com.android.systemui", "com.android.webview"]
          and g["protected"] == ["com.android.systemui"] and g["risky"] == ["com.android.webview"], str(g))
    check("快照应用条目", snap["apps"]["com.demo.chat"]["name"] == "Demo Chat" and snap["apps"]["com.demo.chat"]["version_code"] == 100
          and snap["apps"]["com.android.systemui"]["risk"] == R.LEVEL_PROTECTED)
    cnt = P.profile_counts(snap)
    check("档案计数", cnt == {"total": 4, "enabled": 3, "disabled": 1, "third": 2, "system": 2,
                            "protected": 1, "risky": 1}, str(cnt))
    with tempfile.TemporaryDirectory() as tmp:
        disabled = [a for a in apps if not a.enabled]
        txt = os.path.join(tmp, "dis.txt")
        n = P.export_disabled_list(disabled, txt, "SERIAL/01", Dev())
        with open(txt, "r", encoding="utf-8") as fh:
            check("导出 TXT 名单", n == 1 and fh.read().strip() == "com.demo.video")
        jpath = os.path.join(tmp, "dis.json")
        P.export_disabled_list(disabled, jpath, "SERIAL/01", Dev())
        with open(jpath, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        check("导出 JSON 名单", data["type"] == "adbapp-disabled-list" and data["count"] == 1
              and data["packages"][0]["package"] == "com.demo.video" and data["serial"] == "SERIAL/01")
        pkgs, meta = P.parse_list_file(jpath)
        check("导入 JSON 名单往返", pkgs == ["com.demo.video"] and meta["serial"] == "SERIAL/01")
        mixed = os.path.join(tmp, "mixed.txt")
        with open(mixed, "w", encoding="utf-8") as fh:
            fh.write("# 注释\ncom.a.b\n\ncom.a.b\n  com.c.d  \nbad line!\nnot_a_pkg\ncom.e.f,extra\n")
        pkgs, _ = P.parse_list_file(mixed)
        check("导入 TXT 名单（去重/忽略非法行）", pkgs == ["com.a.b", "com.c.d", "com.e.f"], str(pkgs))
        snapfile = os.path.join(tmp, "snap.json")
        with open(snapfile, "w", encoding="utf-8") as fh:
            json.dump(snap, fh)
        pkgs, meta = P.parse_list_file(snapfile)
        check("导入设备档案快照取已停用", pkgs == ["com.demo.video"] and meta["type"] == "adbapp-profile-snapshot")
        simple = os.path.join(tmp, "simple.json")
        with open(simple, "w", encoding="utf-8") as fh:
            fh.write('{"disabled": ["com.x.y", "com.x.y", "bad"]}')
        pkgs, _ = P.parse_list_file(simple)
        check("导入简单 JSON 结构", pkgs == ["com.x.y"], str(pkgs))
        bad = os.path.join(tmp, "bad.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        check("损坏 JSON 返回空", P.parse_list_file(bad) == ([], {}))
        check("默认导出文件名", P.default_export_name(Dev(), "SERIAL/01").startswith("disabled-Demo_Phone_9_Pro-")
              and P.default_export_name(Dev(), "SERIAL/01").endswith(".txt"))
        check("safe_filename 过滤非法字符", safe_filename("A/B:C D") == "A_B_C_D", safe_filename("A/B:C D"))


def test_store_ext():
    print("- 名称缓存与设备档案存储")
    with tempfile.TemporaryDirectory() as tmp:
        st = Store(tmp)
        st.remember_names("S1", {"com.a": (5, "Demo Chat"), "com.b": (0, "")})
        st.remember_details("S1", {"com.a": (5, A.AppDetails(version_name="1", version_code=5))})
        st.save_cache()
        st2 = Store(tmp)
        names = st2.cached_names("S1")
        check("名称缓存持久化", names == {"com.a": (5, "Demo Chat")}, str(names))
        check("名称缓存无写入空名称", "com.b" not in names)
        snap1 = {"schema": 1, "serial": "S1", "saved_at": "t1", "device": {"market": "M"}, "apps": {"com.a": {"enabled": True}},
                 "groups": {"enabled": ["com.a"], "disabled": [], "third": ["com.a"], "system": [], "protected": [], "risky": []}}
        snap2 = dict(snap1, saved_at="t2")
        path = st2.save_profile("S1", snap1)
        check("档案路径位于 data/profiles", path == os.path.join(tmp, "data", "profiles", "S1.json") and os.path.isfile(path))
        check("档案读取", st2.load_profile("S1")["saved_at"] == "t1")
        st2.save_profile("S1", snap2)
        check("再次保存生成 .bak", os.path.isfile(path + ".bak") and st2.load_profile("S1")["saved_at"] == "t2")
        with open(path + ".bak", "r", encoding="utf-8") as fh:
            check(".bak 内容为旧档案", json.load(fh)["saved_at"] == "t1")
        listed = st2.list_profiles()
        check("档案列表摘要", len(listed) == 1 and listed[0]["serial"] == "S1" and listed[0]["total"] == 1
              and listed[0]["saved_at"] == "t2", str(listed))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        check("损坏档案回退 None", st2.load_profile("S1") is None)
        check("不存在的设备档案", st2.load_profile("NOPE") is None)


def _type_chunk(type_id, v_type, v_data, density=0):
    cfg = bytearray(48)
    struct.pack_into("<I", cfg, 0, 48)
    struct.pack_into("<H", cfg, 14, density)
    chsz = 20 + len(cfg)
    entries_start = chsz + 4
    size = entries_start + 16
    head = struct.pack("<HHIBBHII", 0x0201, chsz, size, type_id, 0, 0, 1, entries_start) + bytes(cfg)
    entry = struct.pack("<HHI", 8, 0, 0) + struct.pack("<HBBI", 8, 0, v_type, v_data)
    return head + struct.pack("<I", 0) + entry


def _arsc_multi(strings, type_specs):
    gpool = _spool(strings)
    inner = b""
    for type_id, entries in type_specs:
        for v_type, v_data, density in entries:
            inner += _type_chunk(type_id, v_type, v_data, density)
    phsz = 288
    pkg = (struct.pack("<HHII", 0x0200, phsz, phsz + len(inner), 0x7F)
           + b"\x00" * 256 + b"\x00" * 16 + b"\x00" * 4 + inner)
    return struct.pack("<HHII", 0x0002, 12, 12 + len(gpool) + len(pkg), 1) + gpool + pkg


def _axml_icon(icon_res):
    pool = ["label", "icon", "http://schemas.android.com/apk/res/android", "manifest", "application"]
    sp = _spool(pool)
    resmap = struct.pack("<HHIIII", 0x0180, 8, 20, 0x01010001, 0x01010002, 0x0101001F)
    attr = struct.pack("<III", 2, 1, 0xFFFFFFFF) + struct.pack("<HBBI", 8, 0, 0x01, icon_res)
    ext = struct.pack("<IIHHHHHH", 0xFFFFFFFF, 4, 20, 20, 1, 0, 0, 0)
    elem = struct.pack("<HHIII", 0x0102, 16, 16 + len(ext) + len(attr), 1, 0xFFFFFFFF) + ext + attr
    body = sp + resmap + elem
    return struct.pack("<HHI", 0x0003, 8, 8 + len(body)) + body


def _axml_adaptive(bg_res, fg_res):
    pool = ["adaptive-icon", "background", "foreground", "drawable",
            "http://schemas.android.com/apk/res/android"]
    sp = _spool(pool)

    def elem(name_idx, n_attrs=0, res=0):
        attrs = b""
        if n_attrs:
            attrs = struct.pack("<III", 4, 3, 0xFFFFFFFF) + struct.pack("<HBBI", 8, 0, 0x01, res)
        ext = struct.pack("<IIHHHHHH", 0xFFFFFFFF, name_idx, 20, 20, n_attrs, 0, 0, 0)
        return struct.pack("<HHIII", 0x0102, 16, 16 + 20 + len(attrs), 1, 0xFFFFFFFF) + ext + attrs

    body = sp + elem(0) + elem(1, 1, bg_res) + elem(2, 1, fg_res)
    return struct.pack("<HHI", 0x0003, 8, 8 + len(body)) + body


def test_icon_and_zip_tail():
    print("- 图标解析与 ZIP 尾部分析")
    from adbapp.core import appicon
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QColor, QImage

    def tiny_png(color="#0A7CFF", size=24):
        img = QImage(size, size, QImage.Format_ARGB32)
        img.fill(QColor(color))
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        return bytes(ba)

    with tempfile.TemporaryDirectory() as tmp:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("META-INF/MANIFEST.MF", b"x" * 300)
            zf.writestr("AndroidManifest.xml", _axml(res_id=0x7F010000))
            zf.writestr("resources.arsc", _arsc([("", "", 0), ("zh", "CN", 1)]))
            zf.writestr("res/mipmap-xxxhdpi-v4/ic_launcher.png", tiny_png())
        raw = buf.getvalue()
        info = APK.zip_tail_info(raw)
        check("尾部分析：定位中央目录", bool(info) and info["cd_start"] >= 0 and info["cd_size"] > 0, str(info))
        tail_only = raw[-(22 + 16):]
        info2 = APK.zip_tail_info(tail_only)
        check("尾部分析：中央目录超出截取范围时给出偏移", bool(info2) and info2["cd_start"] == -1
              and info2["cd_offset"] == info["cd_offset"] and info2["cd_size"] == info["cd_size"], str(info2))
        ents = APK.parse_central_directory(raw[info["cd_offset"]:info["cd_offset"] + info["cd_size"]])
        check("中央目录解析全部条目", {"AndroidManifest.xml", "resources.arsc",
              "res/mipmap-xxxhdpi-v4/ic_launcher.png"} <= set(ents), str(sorted(ents)[:4]))

        png = tiny_png()
        arsc = _arsc_multi(["res/mipmap-mdpi-v4/ic_launcher.png", "res/mipmap-xxxhdpi-v4/ic_launcher.png"], [
            (3, [(0x03, 0, 160), (0x03, 1, 640)]),
        ])
        plan = APK.plan_icon(arsc, 0x7F030000)
        check("图标规划：位图按密度优先 xxxhdpi", plan["mode"] == "raster"
              and plan["paths"][0] == "res/mipmap-xxxhdpi-v4/ic_launcher.png" and len(plan["paths"]) == 2, str(plan))
        apk_path = os.path.join(tmp, "raster.apk")
        with zipfile.ZipFile(apk_path, "w") as zf:
            zf.writestr("AndroidManifest.xml", _axml_icon(0x7F030000))
            zf.writestr("resources.arsc", arsc)
            zf.writestr("res/mipmap-mdpi-v4/ic_launcher.png", tiny_png("#34C759", 48))
            zf.writestr("res/mipmap-xxxhdpi-v4/ic_launcher.png", tiny_png("#0A7CFF", 96))
        meta = A.AdbService.meta_from_apk_file(apk_path)
        img = QImage()
        img.loadFromData(QByteArray(meta["icon"]))
        check(f"APK 文件解析位图图标并归一化为 {appicon.ICON_SIZE}px PNG",
              meta["icon_mime"] == "image/png" and img.width() == appicon.ICON_SIZE
              and img.height() == appicon.ICON_SIZE, f"{len(meta['icon'])} {img.width()}x{img.height()}")
        check("ARSC 字符串资源解析兼容", APK.resolve_string_resource(_arsc([("zh", "CN", 1)]), 0x7F010000) == "中文名称")

        arsc2 = _arsc_multi(["res/mipmap-anydpi-v26/ic_launcher.xml",
                             "res/mipmap-xxxhdpi-v4/ic_launcher_foreground.png"], [
            (3, [(0x03, 0, 0x1000)]),
            (4, [(0x1C, 0xFF112233, 0)]),
            (5, [(0x03, 1, 640)]),
        ])
        plan2 = APK.plan_icon(arsc2, 0x7F030000)
        check("图标规划：仅 XML 时返回 xml 模式", plan2["mode"] == "xml"
              and plan2["paths"][0] == "res/mipmap-anydpi-v26/ic_launcher.xml", str(plan2))
        tree = APK.parse_icon_xml(_axml_adaptive(0x7F040000, 0x7F050000), arsc2)
        check("自适应图标 XML 解析出背景色与前景图", tree["mode"] == "adaptive"
              and tree["bg"]["colors"] == [0xFF112233]
              and tree["fg"]["paths"] == ["res/mipmap-xxxhdpi-v4/ic_launcher_foreground.png"], str(tree))
        apk2 = os.path.join(tmp, "adaptive.apk")
        with zipfile.ZipFile(apk2, "w") as zf:
            zf.writestr("AndroidManifest.xml", _axml_icon(0x7F030000))
            zf.writestr("resources.arsc", arsc2)
            zf.writestr("res/mipmap-anydpi-v26/ic_launcher.xml", _axml_adaptive(0x7F040000, 0x7F050000))
            zf.writestr("res/mipmap-xxxhdpi-v4/ic_launcher_foreground.png", tiny_png("#FF9500", 108))
        meta2 = A.AdbService.meta_from_apk_file(apk2)
        img2 = QImage()
        img2.loadFromData(QByteArray(meta2["icon"]))
        check(f"自适应图标合成输出 {appicon.ICON_SIZE}px PNG",
              img2.width() == appicon.ICON_SIZE and img2.height() == appicon.ICON_SIZE and len(meta2["icon"]) > 100,
              f"{len(meta2['icon'])} {img2.width()}x{img2.height()}")
        check("图标输出尺寸满足高分屏阈值且 PNG 头部尺寸解析正确",
              appicon.ICON_SIZE >= 144 and appicon.ICON_SIZE >= appicon.ICON_MIN_FRESH
              and appicon.png_size(meta["icon"]) == (appicon.ICON_SIZE, appicon.ICON_SIZE)
              and appicon.png_size(b"not-png") == (0, 0))
        arsc3 = _arsc_multi(["res/drawable/ic_vector.xml"], [(3, [(0x03, 0, 0)])])
        apk3 = os.path.join(tmp, "vector.apk")
        with zipfile.ZipFile(apk3, "w") as zf:
            zf.writestr("AndroidManifest.xml", _axml_icon(0x7F030000))
            zf.writestr("resources.arsc", arsc3)
            zf.writestr("res/drawable/ic_vector.xml", b"\x03\x00\x08\x00vector")
        meta3 = A.AdbService.meta_from_apk_file(apk3)
        check("矢量图标无法栅格化时安全回退为空", meta3["icon"] == b"", str(len(meta3["icon"])))
        check("normalize_png 丢弃非法字节", appicon.normalize_png(b"not an image") == b"")


def test_devdb():
    print("- 设备应用数据库（每设备 SQLite / 名称冲突规则）")
    with tempfile.TemporaryDirectory() as tmp:
        st = Store(tmp)
        apps_a = [A.AppInfo("com.x", version_code=10, system=False, enabled=True),
                  A.AppInfo("com.y", version_code=2, system=True, enabled=False)]
        apps_a[0].name = "甲应用"
        apps_a[1].name = "乙应用"
        st.sync_device_apps("PHONE_A", apps_a, device={"serial": "PHONE_A", "market": "Phone A"})
        st.update_app_meta("PHONE_A", "com.x", 10, name="甲应用", icon=b"\x89PNG_FAKE_A", icon_mime="image/png")
        st.sync_device_apps("PHONE_B", [A.AppInfo("com.x", version_code=10), A.AppInfo("com.z", version_code=1)])
        st.update_app_meta("PHONE_B", "com.x", 10, name="乙手机里的名字")
        meta_a, meta_b = st.device_meta("PHONE_A"), st.device_meta("PHONE_B")
        check("每设备独立数据库文件位于 data/devices", os.path.isfile(os.path.join(tmp, "data", "devices", "PHONE_A.db"))
              and os.path.isfile(os.path.join(tmp, "data", "devices", "PHONE_B.db"))
              and os.path.isfile(os.path.join(tmp, "data", "devices", "_catalog.db")))
        check("设备库隔离：同包名各用本机名称", meta_a["com.x"]["name"] == "甲应用"
              and meta_b["com.x"]["name"] == "乙手机里的名字", f"{meta_a['com.x']['name']} / {meta_b['com.x']['name']}")
        check("设备库保存图标与清单状态", meta_a["com.x"]["icon"] == b"\x89PNG_FAKE_A"
              and meta_a["com.y"]["system"] is True and meta_a["com.y"]["enabled"] is False
              and set(meta_a) == {"com.x", "com.y"} and set(meta_b) == {"com.x", "com.z"})
        st.sync_device_apps("PHONE_C", [A.AppInfo("com.x", version_code=10)])
        meta_c = st.device_meta("PHONE_C")
        check("新设备回退全局目录（名称取最近设备、图标保留）", meta_c["com.x"]["name"] == "乙手机里的名字"
              and meta_c["com.x"]["icon"] == b"\x89PNG_FAKE_A", str(meta_c))
        st.update_app_meta("PHONE_A", "com.x", 11, name="甲应用新版")
        meta_a2 = st.device_meta("PHONE_A")
        check("同包名不同名以连接设备解析结果为准", meta_a2["com.x"]["name"] == "甲应用新版"
              and meta_a2["com.x"]["version_code"] == 11 and meta_a2["com.x"]["icon"] == b"\x89PNG_FAKE_A")
        os.makedirs(os.path.join(tmp, "cache"), exist_ok=True)
        with open(os.path.join(tmp, "cache", "names.json"), "w", encoding="utf-8") as fh:
            json.dump({"OLD": {"com.old": {"vc": 3, "name": "旧名"}}}, fh, ensure_ascii=False)
        st3 = Store(tmp)
        check("旧 names.json 迁移进设备数据库", st3.cached_names("OLD") == {"com.old": (3, "旧名")},
              str(st3.cached_names("OLD")))
        stats = st3.devdb.stats("PHONE_A")
        check("设备库统计", stats["total"] == 2 and stats["named"] == 1 and stats["icons"] == 1, str(stats))
        st3.update_app_meta("PHONE_A", "com.x", 11, name="甲应用新版")
        check("仅更新名称时保留已有图标", st3.device_meta("PHONE_A")["com.x"]["icon"] == b"\x89PNG_FAKE_A")
        listed_a = [A.AppInfo("com.x", version_code=11, system=False, enabled=True, apk_path="/data/app/x/base.apk"),
                    A.AppInfo("com.y", version_code=2, system=True, enabled=False, apk_path="/system/app/y/base.apk")]
        listed_a[0].name = ""
        st3.sync_device_apps("PHONE_A", listed_a, device={"serial": "PHONE_A"})
        ma = st3.device_meta("PHONE_A")
        check("重复同步保留已保存名称与图标（不丢设备元数据）",
              ma["com.x"]["name"] == "甲应用新版" and ma["com.x"]["icon"] == b"\x89PNG_FAKE_A", str(ma["com.x"]))
        st3.sync_device_apps("PHONE_A", [A.AppInfo("com.x", version_code=11, system=False, enabled=True)])
        ma = st3.device_meta("PHONE_A")
        check("同步时移除已卸载的包", set(ma) == {"com.x"}, str(set(ma)))
        st3.update_app_meta("PHONE_B", "com.x", 10, name="B手机专属名", icon=b"ICON_B", icon_mime="image/png")
        ma, mb = st3.device_meta("PHONE_A"), st3.device_meta("PHONE_B")
        check("同包名在两台手机分别保留各自名称",
              ma["com.x"]["name"] == "甲应用新版" and mb["com.x"]["name"] == "B手机专属名",
              f"{ma['com.x']['name']} / {mb['com.x']['name']}")
        st.sync_device_apps("PHONE_D", [A.AppInfo("com.x", version_code=10)])
        md = st.device_meta("PHONE_D")
        check("新设备同名包回退全局目录且图标不丢失", md["com.x"]["name"] == "B手机专属名"
              and md["com.x"]["icon"] == b"ICON_B", str(md.get("com.x")))


def test_devinfo():
    sample = "\n".join([
        "@@INFO@@",
        "@@K:q_brand@@", "DemoTech",
        "@@K:q_model@@", "DX-9000",
        "@@K:q_market@@", "Demo Phone X",
        "@@K:q_serial@@", "DEMO-SN-0001",
        "@@K:q_release@@", "17",
        "@@K:q_sdk@@", "37",
        "@@K:q_build_id@@", "DEMO-DX9000 1.0.0",
        "@@K:q_selinux@@", "Enforcing",
        "@@K:meminfo@@", "MemTotal:        8000000 kB\nMemAvailable:    4000000 kB\nSwapTotal: 2000000 kB\nSwapFree: 1000000 kB",
        "@@K:df@@", "Filesystem 1K-blocks Used Available Use% Mounted on\n/dev/block/dm-1 100000000 40000000 60000000 40% /data",
        "@@K:battery@@", "Current Battery Service state:\n  AC powered: false\n  USB powered: true\n  status: 2\n  health: 2\n  present: true\n  level: 86\n  voltage: 4200\n  temperature: 310\n  technology: Li-poly",
        "@@K:wm@@", "Physical size: 1280x2856\nPhysical density: 480",
        "@@K:display@@", "mBaseDisplayInfo=DisplayInfo{\"real 1280 x 2856\", density 480, fps=120.0}",
        "@@K:cpuinfo@@", "Processor\t: Demo X1\nHardware\t: Demo SoC\nprocessor\t: 0\nprocessor\t: 1\nprocessor\t: 2\nprocessor\t: 3",
        "@@K:cpu_max@@", "3200000",
        "@@K:uptime@@", "345600.00 1000.00",
        "@@K:loadavg@@", "1.20 0.80 0.50 3/900 12345",
        "@@K:ipaddr@@", "2: wlan0    inet 192.0.2.23/24 brd 192.0.2.255 scope global wlan0",
        "@@K:features@@", "feature:android.hardware.camera\nfeature:android.hardware.nfc",
        "@@K:getprop@@", "[ro.build.version.release]: [17]\n[ro.build.version.sdk]: [37]\n[ro.product.manufacturer]: [DemoTech]\n[ro.product.marketname]: [Demo Phone X]\n[ro.build.display.id]: [DEMO.1.0]",
    ])
    raw = DI.parse_info_output(sample)
    check("信息分段解析", raw.get("q_brand") == "DemoTech" and "level: 86" in raw.get("battery", "") and "wlan0" in raw.get("ipaddr", ""))
    info = DI.build_info(raw, "DEMO-SN-0001", "2026-12-21 10:00:00")
    check("设备名称优先市场名", info["name"] == "Demo Phone X" and info["model"] == "DX-9000", str(info.get("name")))
    sys_flat = "\n".join(f"{r[0]}={r[1]}" for sec in info["system_sections"] for r in sec["rows"])
    check("系统标识与徽标", info["badge"] == "Android 17 · SDK 37" and "Android" in sys_flat,
          str(info.get("badge")) + " / " + sys_flat[:200])
    check("内存 / 存储 / 电池解析", info["metrics_device"][0]["value"] == "7.6 GB"
          and info["stats"]["battery"] == 86 and info["stats"]["battery_status"] == "正在充电"
          and info["stats"]["storage_total"] > 95e9, str(info.get("stats")))
    check("屏幕分辨率与刷新率", info["stats"]["resolution"] == "1280x2856" and str(info["stats"]["density"]) == "480" and abs(info["stats"]["refresh"] - 120.0) < 0.01,
          str(info.get("stats")))
    check("CPU 核心与频率", info["stats"]["cores"] == 4 and info["stats"]["cpu_max"] == "3.20 GHz", str(info.get("stats")))
    check("系统特性与属性", len(info["features"]) == 2 and info["props"].get("ro.build.version.release") == "17" and len(info["props"]) == 5)
    check("设备 / 系统分组齐全", len(info["device_sections"]) == 7 and len(info["system_sections"]) == 5,
          f"{len(info['device_sections'])}/{len(info['system_sections'])}")
    dev_text = DI.section_text(info, "device")
    sys_text = DI.section_text(info, "system")
    check("复制文本包含关键字段", "Demo Phone X" in dev_text and "192.0.2.23" in dev_text
          and "全部系统属性" in sys_text and "android.hardware.nfc" in sys_text)
    empty = DI.build_info({}, "X")
    check("空数据兜底", empty["serial"] == "X" and empty["features"] == [] and isinstance(empty["props"], dict))


def test_info_cache():
    with tempfile.TemporaryDirectory() as tmp:
        st = Store(tmp)
        info = {"schema": 1, "serial": "DEV1", "name": "Demo Phone", "model": "D1",
                "stats": {}, "props": {"a": "b"}, "features": ["f"], "device_sections": [], "system_sections": []}
        st.save_device_info("DEV1", info)
        back = st.cached_device_info("DEV1")
        check("设备信息快照写入 cache/info 并读回", back is not None and back.get("serial") == "DEV1"
              and back.get("name") == "Demo Phone" and back.get("props", {}).get("a") == "b"
              and os.path.isfile(os.path.join(tmp, "cache", "info", "DEV1.json")))
        check("不同序列号不会读到别的设备快照", st.cached_device_info("DEV2") is None)
        st.devdb.kv_set("DEV1", "k1", "v1")
        st.devdb.kv_set("DEV1", "k1", "v2")
        check("kv 表覆盖写与读取", st.devdb.kv_get("DEV1", "k1") == "v2" and st.devdb.kv_get("DEV1", "none") == "")
        st.save_device_info("DEV1", {"serial": "DEV1", "name": "Updated", "stats": {}, "props": {}, "features": [],
                                     "device_sections": [], "system_sections": []})
        check("重复保存覆盖旧快照", st.cached_device_info("DEV1").get("name") == "Updated")


def test_paths_and_cache():
    print("- 运行时路径隔离与 ADBAPP_HOME")
    with tempfile.TemporaryDirectory() as tmp:
        old = os.environ.get("ADBAPP_HOME")
        os.environ["ADBAPP_HOME"] = tmp
        try:
            ap = PATHS.AppPaths()
            check("ADBAPP_HOME 覆盖根目录", ap.root == os.path.abspath(tmp), ap.root)
            ap.ensure()
            summary = ap.summary()
            check("summary 包含 config/cache/data 路径",
                  summary["config"] == os.path.join(ap.root, "config.json")
                  and summary["cache"] == os.path.join(ap.root, "cache")
                  and summary["devices"] == os.path.join(ap.root, "data", "devices")
                  and summary["exports"] == os.path.join(ap.root, "data", "exports"),
                  str(summary))
            check("ensure 创建全部子目录",
                  all(os.path.isdir(p) for p in (ap.cache_dir, ap.details_dir, ap.info_dir, ap.tmp_dir,
                                                 ap.data_dir, ap.devices_dir, ap.profiles_dir, ap.exports_dir)))
            with open(os.path.join(ap.details_dir, "a.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            with open(os.path.join(ap.info_dir, "b.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            with open(os.path.join(ap.tmp_dir, "c.tmp"), "wb") as fh:
                fh.write(b"abc")
            stats = ap.cache_stats()
            check("cache_stats 按子目录归类", stats["files"] == 3
                  and stats["parts"]["details"]["files"] == 1
                  and stats["parts"]["info"]["files"] == 1
                  and stats["parts"]["tmp"]["files"] == 1, str(stats))
            os.makedirs(os.path.join(ap.profiles_dir, "keep"), exist_ok=True)
            res = ap.clear_cache()
            check("clear_cache 统计与结果一致", res["files"] == 3 and res["bytes"] >= 3 and res["errors"] == []
                  and ap.cache_stats()["files"] == 0, str(res))
            check("clear_cache 保留 data 目录", os.path.isdir(os.path.join(ap.profiles_dir, "keep")))
        finally:
            if old is None:
                os.environ.pop("ADBAPP_HOME", None)
            else:
                os.environ["ADBAPP_HOME"] = old


def test_load_packages_commands():
    print("- 包清单读取命令与回退")
    marker = ("echo @@ADBAPP_SYS@@; pm list packages -s 2>/dev/null; "
              "echo @@ADBAPP_DIS@@; pm list packages -d 2>/dev/null")
    out_main = (
        "package:/data/app/com.a/base.apk=com.a versionCode:5 uid:10001\n"
        "package:/system/app/Settings/Settings.apk=com.android.settings versionCode:37 uid:1000\n"
        "package:/data/app/com.c/base.apk=com.c versionCode:1 uid:10002\n"
    )
    out_marker = "@@ADBAPP_SYS@@\npackage:com.android.settings\n@@ADBAPP_DIS@@\npackage:com.c\n"
    client = FakeClient({
        "pm list packages -f --show-versioncode -U": (out_main, "", 0),
        "@@ADBAPP_SYS@@": (out_marker, "", 0),
    })
    svc = A.AdbService(client)
    apps = svc.load_packages("S1")
    by = {a.package: a for a in apps}
    check("主清单 + 合并标记脚本一次读取", len(apps) == 3 and len(client.calls) == 2, str(client.calls))
    check("系统/第三方/停用状态正确判定",
          by["com.android.settings"].system and not by["com.a"].system
          and by["com.a"].enabled and not by["com.c"].enabled, str({k: (v.system, v.enabled) for k, v in by.items()}))

    client2 = FakeClient({
        "pm list packages -f --show-versioncode -U": ("", "Unknown option --show-versioncode", 1),
        "pm list packages -f": ("", "pm: inaccessible", 1),
        "cmd package list packages -f": ("package:/data/app/com.old/base.apk=com.old\n", "", 0),
    })
    svc2 = A.AdbService(client2)
    apps2 = svc2.load_packages("S2")
    check("旧机型主命令逐级回退", [a.package for a in apps2] == ["com.old"], str(apps2))
    check("主列表命令尝试顺序正确", [c[1][1] for c in client2.calls[:3]] == [
        "pm list packages -f --show-versioncode -U", "pm list packages -f", "cmd package list packages -f"
    ], str(client2.calls[:3]))

    client3 = FakeClient({
        "pm list packages -f --show-versioncode -U": (out_main, "", 0),
        "@@ADBAPP_SYS@@": ("", "", 0),
        "cmd package list packages -s": ("", "", 1),
        "pm list packages -s": ("", "", 1),
        "pm list packages -d": ("", "", 1),
    })
    svc3 = A.AdbService(client3)
    apps3 = {a.package: a for a in svc3.load_packages("S3")}
    check("系统清单不可得时按安装路径兜底", apps3["com.android.settings"].system
          and not apps3["com.a"].system, str({k: v.system for k, v in apps3.items()}))


def test_parser_edges():
    print("- 解析器边界兼容")
    single = ("  Package [com.single.app] (abc):\r\n"
              "    codePath=/data/app/com.single.app/base.apk\r\n"
              "    versionCode=7 minSdk=23 targetSdk=33\r\n"
              "    versionName=1.2.3\r\n"
              "    requested permissions:\r\n"
              "      android.permission.INTERNET\r\n"
              "      android.permission.CAMERA\r\n"
              "    User 0: installed=true enabled=0\r\n")
    d = A.parse_dumpsys_packages(single).get("com.single.app")
    check("单包 dumpsys（无 Packages 头 + CRLF）", d is not None and d.version_name == "1.2.3"
          and d.version_code == 7 and d.target_sdk == 33 and d.perm_count == 2, str(d))
    pk = A.parse_package_list(
        "package:/data/app/a/base.apk=com.a versioncode=12 uid=10200\n"
        "package:/data/app/b/base.apk=com.b versionCode=34\n"
        "package:com.c\n"
        "bad;line package:/x=bad.pkg\n"
    )
    check("versioncode 大小写兼容与非法包名过滤",
          set(pk) == {"com.a", "com.b", "com.c"} and pk["com.a"]["version_code"] == 12
          and pk["com.a"]["uid"] == 10200 and pk["com.b"]["version_code"] == 34, str(pk))
    check("系统路径兜底判定", A._looks_like_system_path("/system/app/A/base.apk")
          and A._looks_like_system_path("/product/app/B/base.apk")
          and A._looks_like_system_path("/apex/com.android.x/base.apk")
          and not A._looks_like_system_path("/data/app/com.a/base.apk"))
    raw = {
        "q_brand": "DemoTech", "q_model": "DX-9100", "q_market": "", "q_market2": "", "q_market3": "Demo Phone X Pro",
        "q_market4": "", "q_market5": "", "q_release": "15", "q_sdk": "35", "q_locale": "zh-CN",
        "q_rom_hyperos": "", "getprop": "[ro.build.display.id]: [DEMO.1.0]\n[ro.hardware.egl]: [demo-gpu]\n",
        "battery": "  status: 3\n  level: 50\n  temperature: 300\n",
        "meminfo": "", "df": "", "wm": "", "display": "", "cpuinfo": "", "cpu_max": "", "uptime": "",
        "loadavg": "", "ipaddr": "", "features": "", "q_selinux": "Enforcing",
        "q_serial": "DEMO-SN-0002", "q_build_id": "DEMO-DX9100 1.0.0", "q_hw": "demo-soc",
    }
    info = DI.build_info(raw, "DEMO-SN-0002")
    check("市场名多来源回退（system.marketname 等）", info["name"] == "Demo Phone X Pro", info.get("name"))
    check("GPU 缺失回退 ro.hardware.egl", "demo-gpu" in str(info.get("stats", {})).lower()
          or "demo-gpu" in "".join(f"{r[0]}={r[1]}" for sec in info["device_sections"] + info["system_sections"] for r in sec["rows"]).lower(),
          str(info.get("stats")))
    check("电池状态 3=放电中", info["stats"]["battery_status"] == "放电中", str(info["stats"].get("battery_status")))


def _git_owner() -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", HERE, "remote", "get-url", "origin"],
            capture_output=True, text=True, encoding="utf-8", timeout=8,
        )
        url = (proc.stdout or "").strip() if proc.returncode == 0 else ""
    except Exception:
        return ""
    if not url:
        return ""
    if url.startswith("git@") and ":" in url:
        path = url.split(":", 1)[1]
    elif "://" in url:
        from urllib.parse import urlparse
        path = urlparse(url).path
    else:
        path = url
    parts = [part for part in path.strip("/").split("/") if part]
    return parts[-2] if len(parts) >= 2 else ""


def test_metadata():
    check("版本号为 1.0.0", __version__ == "1.0.0", __version__)
    check("软件名称与版权信息齐全", APP_NAME == "AdbAppManage" and APP_AUTHOR == "Xyhshell"
          and APP_COPYRIGHT == "Copyright © 2026 Xyhshell"
          and bool(APP_DESCRIPTION) and APP_TITLE.startswith("AdbAppManage"),
          f"{APP_NAME} / {APP_AUTHOR} / {APP_COPYRIGHT}")
    check("软件元数据不使用装饰符号", not any(ch in f"{APP_TITLE}{APP_DESCRIPTION}{APP_AUTHOR}{APP_COPYRIGHT}" for ch in "—·"),
          f"{APP_TITLE} / {APP_DESCRIPTION}")
    owner = _git_owner()
    if owner:
        check("作者与 Git 项目所属一致", owner.lower() == APP_AUTHOR.lower(), f"{owner} / {APP_AUTHOR}")


def run() -> int:
    print("AdbAppManage selftest")
    test_parsers()
    test_scope_and_models()
    test_service_commands()
    test_store()
    test_find_adb()
    test_risk()
    test_guard()
    test_display_name()
    test_apkname()
    test_icon_and_zip_tail()
    test_devdb()
    test_profile()
    test_store_ext()
    test_devinfo()
    test_info_cache()
    test_paths_and_cache()
    test_load_packages_commands()
    test_parser_edges()
    test_metadata()
    print()
    if _FAILED:
        print(f"失败 {len(_FAILED)} 项：{', '.join(_FAILED)}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(run())
