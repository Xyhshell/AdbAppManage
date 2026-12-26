from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from adbapp import (APP_AUTHOR, APP_COPYRIGHT, APP_DESCRIPTION, APP_EXE,  # noqa: E402
                   APP_NAME, APP_TITLE, __version__)

DIST_DIR = HERE / "dist"
BUILD_DIR = HERE / "build"
ASSETS_DIR = HERE / "assets"
ICON_PATH = ASSETS_DIR / "adbapp.ico"
RUNTIME_DIRS = ("cache", "data")


def _ver_tuple(version: str) -> tuple:
    nums = []
    for part in (version or "0").split(".")[:4]:
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits or 0))
    return tuple((nums + [0, 0, 0, 0])[:4])


def ensure_icon() -> Path:
    if ICON_PATH.is_file():
        return ICON_PATH
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication
    from adbapp.ui import icons

    app = QApplication.instance() or QApplication([])  # noqa: F841
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    blobs = []
    for size in sizes:
        img = icons.app_pixmap(size, 1.0).toImage().convertToFormat(QImage.Format_ARGB32)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        blobs.append(bytes(buf.data()))
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = bytearray()
    payload = bytearray()
    for size, blob in zip(sizes, blobs):
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
        payload += blob
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    ICON_PATH.write_bytes(header + bytes(entries) + bytes(payload))
    return ICON_PATH


def git_owner() -> str:
    try:
        url = subprocess.check_output(
            ["git", "-C", str(HERE), "remote", "get-url", "origin"],
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8", timeout=10,
        ).strip()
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


def version_file_text() -> str:
    ver = _ver_tuple(__version__)
    ver4 = ".".join(str(n) for n in ver)
    ver3 = __version__
    strings = [
        ("Author", APP_AUTHOR),
        ("CompanyName", APP_AUTHOR),
        ("FileDescription", f"{APP_NAME} {APP_DESCRIPTION}"),
        ("FileVersion", ver4),
        ("InternalName", APP_NAME),
        ("LegalCopyright", APP_COPYRIGHT),
        ("OriginalFilename", f"{APP_EXE}.exe"),
        ("ProductName", APP_NAME),
        ("ProductVersion", ver3),
        ("Comments", f"作者：{APP_AUTHOR}"),
    ]
    rows = ",\n         ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings)
    return (
        "# -*- coding: utf-8 -*-\n"
        "VSVersionInfo(\n"
        f"  ffi=FixedFileInfo(\n"
        f"    filevers={ver!r},\n"
        f"    prodvers={ver!r},\n"
        "    mask=0x3f,\n"
        "    flags=0x0,\n"
        "    OS=0x40004,\n"
        "    fileType=0x1,\n"
        "    subtype=0x0,\n"
        "    date=(0, 0)\n"
        "  ),\n"
        "  kids=[\n"
        "    StringFileInfo([\n"
        "      StringTable(\n"
        "        '080404B0',\n"
        f"        [{rows}])\n"
        "    ]),\n"
        "    VarFileInfo([VarStruct('Translation', [0x0804, 1200])])\n"
        "  ]\n"
        ")\n"
    )


def find_adb(configured: str) -> Path | None:
    if configured:
        p = Path(configured).expanduser()
        return p if p.is_file() else None
    candidates = []
    try:
        cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
        if isinstance(cfg, dict) and cfg.get("adb_path"):
            candidates.append(cfg["adb_path"])
    except (OSError, ValueError):
        pass
    env_path = os.environ.get("ADBAPP_ADB_PATH", "").strip()
    if env_path:
        candidates.append(env_path)
    candidates.append(str(HERE / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")))
    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(var, "").strip()
        if root:
            candidates.append(os.path.join(root, "platform-tools", "adb.exe"))
    which = shutil.which("adb")
    if which:
        candidates.append(which)
    for cand in candidates:
        p = Path(cand).expanduser()
        if p.is_file():
            return p
    return None


def bundle_adb(adb_path: Path, app_dir: Path) -> list:
    dest = app_dir / "platform-tools"
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    names = ["adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"]
    for name in names:
        src = adb_path.parent / name
        if src.is_file():
            shutil.copy2(src, dest / name)
            copied.append(name)
    return copied


def dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def make_zip(app_dir: Path, zip_path: Path) -> None:
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file in sorted(app_dir.rglob("*")):
            if not file.is_file():
                continue
            rel = file.relative_to(app_dir)
            if rel.parts and rel.parts[0] in RUNTIME_DIRS:
                continue
            if rel.as_posix() == "config.json":
                continue
            zf.write(file, f"{app_dir.name}/{rel.as_posix()}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} {__version__} 打包脚本")
    parser.add_argument("--with-adb", metavar="PATH", help="指定要内置的 adb.exe 路径")
    parser.add_argument("--no-adb", action="store_true", help="不内置 adb")
    parser.add_argument("--no-zip", action="store_true", help="不生成 zip 压缩包")
    parser.add_argument("--keep-build", action="store_true", help="保留 build/ 中间文件")
    parser.add_argument("--console", action="store_true", help="保留控制台窗口（调试用）")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    print(f"== 打包 {APP_NAME} v{__version__} ==")
    print(f"   软件名称: {APP_TITLE}")
    print(f"   作者    : {APP_AUTHOR}  |  {APP_COPYRIGHT}")
    owner = git_owner()
    if owner:
        print(f"   项目所属: {owner}")
        if owner.lower() != APP_AUTHOR.lower():
            print(f"[错误] 软件作者 {APP_AUTHOR} 与 Git 项目所属 {owner} 不一致，请先统一归属信息。")
            return 2
    else:
        print("   项目所属: 未检测到 Git 仓库，使用软件元数据中的作者信息")

    if os.name != "nt":
        print("[错误] 该脚本用于生成 Windows 可执行文件，请在 Windows 上运行。")
        return 2
    if sys.version_info < (3, 10):
        print("[错误] 需要 Python 3.10 或更高版本。")
        return 2
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("[错误] 当前环境未安装 PyInstaller，请先执行：")
        print(f'       "{sys.executable}" -m pip install pyinstaller')
        return 2

    app_dir = DIST_DIR / APP_EXE
    exe_path = app_dir / f"{APP_EXE}.exe"
    zip_path = DIST_DIR / f"{APP_EXE}-{__version__}-win64.zip"

    print("[1/5] 清理旧产物与中间文件")
    shutil.rmtree(BUILD_DIR, ignore_errors=True)
    if app_dir.exists():
        shutil.rmtree(app_dir, ignore_errors=True)
    for old_zip in DIST_DIR.glob(f"{APP_EXE}-*-win64.zip"):
        try:
            old_zip.unlink()
        except OSError:
            pass
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    icon_path = ensure_icon()
    version_path = BUILD_DIR / "version_info.txt"
    version_path.write_text(version_file_text(), encoding="utf-8")

    print("[2/5] PyInstaller 收集依赖并构建")
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onedir", "--noupx",
        "--name", APP_EXE,
        "--icon", str(icon_path),
        "--version-file", str(version_path),
        "--distpath", str(DIST_DIR),
        "--workpath", str(BUILD_DIR),
        "--specpath", str(BUILD_DIR),
        "--paths", str(HERE),
        "--hidden-import", "selftest",
        "--exclude-module", "tkinter",
        "--exclude-module", "_tkinter",
        str(HERE / "main.py"),
    ]
    if not args.console:
        cmd.insert(4, "--windowed")
    proc = subprocess.run(cmd, cwd=str(HERE))
    if proc.returncode != 0 or not exe_path.is_file():
        print(f"[错误] PyInstaller 构建失败（退出码 {proc.returncode}）")
        return 1

    print("[3/5] 内置 adb 与离线文档")
    adb_copied = []
    if not args.no_adb:
        adb_path = find_adb(args.with_adb or "")
        if adb_path is not None:
            adb_copied = bundle_adb(adb_path, app_dir)
            print(f"   已内置 adb: {adb_path} -> platform-tools ({', '.join(adb_copied)})")
        else:
            print("   未找到可内置的 adb（可用 --with-adb 指定）；运行时将读取配置 / 环境变量 / Android SDK / PATH。")
    for name in ("README.md", "LICENSE"):
        src = HERE / name
        if src.is_file():
            shutil.copy2(src, app_dir / name)
    docs_src = HERE / "docs"
    if docs_src.is_dir():
        shutil.copytree(docs_src, app_dir / "docs")
    for runtime_dir in RUNTIME_DIRS:
        shutil.rmtree(app_dir / runtime_dir, ignore_errors=True)
    for cfg_name in ("config.json",):
        try:
            (app_dir / cfg_name).unlink()
        except OSError:
            pass

    print("[4/5] 生成 zip 压缩包" if not args.no_zip else "[4/5] 跳过 zip")
    if not args.no_zip:
        make_zip(app_dir, zip_path)

    if not args.keep_build:
        shutil.rmtree(BUILD_DIR, ignore_errors=True)

    print("[5/5] 构建完成")
    print(f"   可执行文件: {exe_path}")
    print(f"   目录大小  : {dir_size(app_dir) / 1024 / 1024:.1f} MB")
    if zip_path.is_file():
        print(f"   压缩包    : {zip_path} ({zip_path.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"   版本信息  : {APP_NAME} {__version__} | {APP_DESCRIPTION} | 作者 {APP_AUTHOR}")
    print(f"   内置 adb  : {'是（' + '、'.join(adb_copied) + '）' if adb_copied else '否'}")
    print(f"   耗时      : {time.perf_counter() - t0:.1f} 秒")
    print(f"   平台      : {platform.platform()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
