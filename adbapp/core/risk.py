from __future__ import annotations

import re
from dataclasses import dataclass

LEVEL_NONE = ""
LEVEL_RISKY = "risky"
LEVEL_PROTECTED = "protected"

LEVEL_TITLES = {
    LEVEL_PROTECTED: "受保护",
    LEVEL_RISKY: "高风险",
}


@dataclass(frozen=True)
class RiskInfo:
    level: str = LEVEL_NONE
    reason: str = ""

    @property
    def title(self) -> str:
        return LEVEL_TITLES.get(self.level, "")

    @property
    def is_protected(self) -> bool:
        return self.level == LEVEL_PROTECTED

    @property
    def is_risky(self) -> bool:
        return self.level in (LEVEL_PROTECTED, LEVEL_RISKY)


_PROTECTED_RULES = [
    (r"android", "Android 系统框架，停用后设备无法开机或正常工作"),
    (r"com\.android\.systemui", "系统界面，负责状态栏、导航栏、通知栏与最近任务"),
    (r"com\.android\.shell", "ADB 调试通道，停用后将无法再通过本工具管理设备"),
    (r"com\.android\.settings", "系统设置"),
    (r"com\.android\.phone", "电话服务（拨号、移动网络注册）"),
    (r"com\.android\.server\.telecom", "通话管理服务"),
    (r"com\.android\.providers\.settings", "系统设置存储"),
    (r"com\.android\.providers\.telephony", "电话与短信数据存储"),
    (r"com\.android\.providers\.media(\.module)?", "媒体存储，影响相册、音乐等本地媒体访问"),
    (r"com\.(android|google\.android)\.permissioncontroller", "权限管理服务，停用后应用无法申请权限"),
    (r"com\.(android|google\.android)\.packageinstaller", "应用安装器，停用后无法安装 APK"),
    (r"com\.android\.externalstorage", "外部存储访问服务"),
    (r"com\.android\.keychain", "系统密钥库服务"),
    (r"com\.android\.certinstaller", "证书安装器"),
    (r"com\.android\.localtransport", "本地备份传输服务"),
    (r"com\.android\.networkstack(\.permissionconfig)?", "网络栈服务，停用后可能完全断网"),
    (r"com\.android\.modulemetadata", "系统模块元数据"),
]

_RISKY_RULES = [
    (r"com\.android\.webview|com\.google\.android\.webview", "系统 WebView，大量应用依赖它显示网页内容"),
    (r"com\.(hihonor|huawei)\.android\.launcher|com\.miui\.home|com\.google\.android\.apps\.nexuslauncher"
     r"|com\.android\.launcher3?|com\.(oppo|heytap|coloros)\.launcher|com\.vivo\.launcher"
     r"|com\.bbk\.launcher|com\.sec\.android\.app\.launcher", "系统桌面，停用后可能无法进入主屏幕"),
    (r"com\.(google\.)?android\.inputmethod\..+|.+\.inputmethod.+|.+\.(ime)(\..+)?"
     r"|com\.baidu\.input|com\.sohu\.inputmethod|com\.iflytek\.inputmethod", "输入法/键盘，停用后可能无法输入文字"),
    (r"com\.android\.bluetooth", "蓝牙服务"),
    (r"com\.android\.nfc", "NFC 服务"),
    (r"com\.google\.android\.(gms|gsf)|com\.android\.vending|com\.google\.android\.vending",
     "Google 移动服务框架，许多应用依赖它运行"),
    (r"com\.android\.documentsui", "系统文件选择器"),
    (r"com\.android\.mtp", "MTP 文件传输服务"),
    (r"com\.android\.se", "安全元件服务（NFC 支付等）"),
    (r"com\.android\.rkpdapp", "远程密钥配置服务"),
    (r"com\.android\.dynsystem", "动态系统更新服务"),
    (r"com\.(hihonor|huawei)\.systemmanager|com\.(miui|xiaomi)\.security(center)?|com\.coloros\.safecenter"
     r"|com\.vivo\.security|com\.iint\.securitycenter", "厂商系统管家/安全中心，负责权限与电池管理"),
    (r"com\.android\.providers\.contacts", "联系人数据存储"),
    (r"com\.android\.providers\.downloads(\..+)?", "系统下载管理服务"),
    (r"com\.android\.cellbroadcastservice", "紧急广播服务"),
]

_PROTECTED_RE = [(re.compile(p), reason) for p, reason in _PROTECTED_RULES]
_RISKY_RE = [(re.compile(p), reason) for p, reason in _RISKY_RULES]
_cache: dict = {}


def classify(pkg: str) -> RiskInfo:
    info = _cache.get(pkg)
    if info is not None:
        return info
    info = RiskInfo()
    if pkg:
        for rx, reason in _PROTECTED_RE:
            if rx.fullmatch(pkg):
                info = RiskInfo(LEVEL_PROTECTED, reason)
                break
        if not info.level:
            for rx, reason in _RISKY_RE:
                if rx.fullmatch(pkg):
                    info = RiskInfo(LEVEL_RISKY, reason)
                    break
    _cache[pkg] = info
    return info


def is_protected(pkg: str) -> bool:
    return classify(pkg).is_protected


def groups_for(pkg: str) -> tuple:
    lv = classify(pkg).level
    return (lv,) if lv else ()
