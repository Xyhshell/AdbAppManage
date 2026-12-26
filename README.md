# AdbAppManage

Android 设备与应用管理工具，Windows 桌面程序，基于 Python 和 PySide6。

AdbAppManage 通过 ADB 读取 Android 设备信息与系统信息，管理第三方应用、系统应用、已启用应用、已停用应用和受保护应用。程序为每台连接过的设备建立独立的软件配置档案和应用名称数据库，支持批量启用、停用、卸载、清除数据、导出 APK，以及禁用名单的导出和导入。

## 演示数据说明

README 中的截图、示例设备、示例应用、序列号、IP 地址、版本号和导出内容全部为虚构数据，仅用于展示界面和功能。截图由独立的虚拟 ADB 模拟环境生成，该模拟环境不随仓库发布。仓库不包含真实设备序列号、真实设备型号、真实应用清单或个人信息，实际使用时产生的数据只保存在本机数据目录。

示例设备为 `Demo Phone 9 Pro`，示例序列号为 `DEMO-SN-0001`，示例 IP 为 `192.0.2.23`，示例应用为 `示例聊天` 和 `com.demo.chat` 等 `com.demo.*` 包名。

## 功能

### 设备与系统信息

- 设备详情页读取设备名称、型号、品牌、代号、序列号、Android 版本、SDK、安全补丁、语言、时区、处理器、内存、存储、电池、屏幕和网络信息，支持刷新、复制和导出 JSON。
- 系统详情页读取系统属性、CPU、内存、存储分区、电池、显示、GPU、内核、网络配置、WebView 和硬件特性，支持属性搜索和复制。
- 设备信息采集不依赖固定机型，通过多条命令回退和结果校验适配不同 Android 版本和厂商 ROM。
- 侧边栏设备卡片同时显示设备名称和设备型号。设备名称过长时自动截断，也可以向右拖动侧边栏查看完整名称。

### 应用管理

- 应用列表分为第三方应用、系统应用、已启用应用、已停用应用、风险应用和全部应用，并显示各分类数量。
- 后台线程批量读取 APK 标签和图标，列表和详情面板显示应用图标、软件名、包名、版本、安装来源、权限数量、安装时间、更新时间和 APK 路径。
- 支持多选批量启用、停用、卸载、强制停止、打开应用、清除数据、复制包名和导出 APK。耗时操作在后台线程执行。
- 应用分为普通、高风险和受保护三类。受保护的系统核心组件禁止停用和卸载。高风险应用操作前再次确认并说明影响。
- 按设备序列号建立独立 SQLite 数据库，保存包名、软件名、图标和版本映射。再次连接同一设备时直接读取数据库。设备返回的名称与数据库不一致时，以当前连接设备的名称和图标为准，并写回数据库。

### 设备档案与名单

- 保存当前设备的软件配置，包括应用分类、启用状态、停用状态和风险等级。
- 将当前已停用应用导出为 `.txt` 文本名单或 `.json` 名单。
- 导入 `.txt`、`.json` 或 `.list` 名单，确认后跳过受保护、不存在或已经停用的应用，批量停用其余应用并显示结果。

### 工具与维护

- 安装本地 APK，支持覆盖安装和卸载后重装，并显示命令输出。
- 缓存统一存放在独立的 `cache/` 目录，可以查看占用并清理，不影响设备档案、应用数据库和导出文件。
- 操作记录保存每条 ADB 命令、执行结果和输出，支持复制和清空。
- 关于对话框显示软件名称、版本、作者、版权和数据目录。

### 界面

- 界面参照 Apple Human Interface Guidelines，使用浅色半透明侧边栏、圆角卡片、柔和投影和系统强调色。
- 自定义圆角提示框、菜单和对话框，图标按屏幕缩放比例输出。
- 窗口控制按钮、侧边栏导航和列表操作在界面线程中响应，设备采集和批量操作在后台线程执行。
- 支持高分屏缩放。侧边栏可向右拖动加宽，双击恢复默认宽度。

## 界面预览

以下截图均使用虚拟演示数据生成，详见文首「演示数据说明」。

### 应用列表

![第三方应用列表](docs/preview-apps.png)

### 风险应用

![风险应用](docs/preview-risk.png)

### 系统应用

![系统应用](docs/preview-system-apps.png)

### 设备详情

![设备详情](docs/preview-device.png)

### 系统详情

![系统详情](docs/preview-system.png)

![系统属性搜索](docs/preview-system-props.png)

### 设备档案

![设备档案](docs/preview-profile.png)

### 导入禁用名单

![导入禁用名单](docs/preview-import.png)

### 安装应用

![安装应用](docs/preview-install.png)

### 存储与缓存

![存储与缓存](docs/preview-storage.png)

### 操作记录

![操作记录](docs/preview-logs.png)

### 关于

![关于](docs/preview-about.png)

## 环境要求

- Windows 10 或 Windows 11，64 位
- 源码运行需要 Python 3.10 或更高版本
- 运行依赖为 `PySide6-Essentials`，见 `requirements.txt`
- 打包依赖为 `PyInstaller`，见 `requirements-build.txt`
- ADB 可以使用系统 PATH 中的 `adb`，也可以使用项目或程序目录中的 `adb.exe`，或用 `ADBAPP_ADB_PATH` 指定

## 安装与运行

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

命令行参数：

```powershell
python main.py --version
python main.py --selftest
```

程序按以下顺序查找 ADB：

1. 环境变量 `ADBAPP_ADB_PATH`
2. 程序目录下的 `adb.exe` 或 `platform-tools\adb.exe`
3. 项目根目录下的 `adb.exe`
4. 系统 PATH 中的 `adb`

手机需要开启 USB 调试。连接电脑后在手机上确认 USB 调试授权，`adb devices` 显示状态为 `device` 后即可在程序中使用。

默认数据根目录为程序所在目录，源码运行时为项目根目录。可以通过环境变量修改：

```powershell
$env:ADBAPP_HOME = "D:\AdbAppManageData"
python main.py
```

## 打包

```powershell
pip install -r requirements-build.txt
python build.py --with-adb "C:\path\to\platform-tools\adb.exe"
```

也可以运行 `build.bat`，脚本会依次查找项目 `.venv`、上级目录 `.venv` 和 PATH 中的 Python。

打包参数：

| 参数 | 说明 |
| --- | --- |
| `--with-adb PATH` | 将指定的 `adb.exe` 放入发布包 |
| `--no-adb` | 不内置 adb |
| `--no-zip` | 不生成 zip 压缩包 |
| `--keep-build` | 保留 `build/` 中间目录 |
| `--console` | 保留控制台窗口，调试时使用 |

产物位于 `dist/`：

- `dist/AdbAppManage/AdbAppManage.exe`
- `dist/AdbAppManage-1.0.0-win64.zip`

构建脚本会清理旧产物，并把软件名称、版本、作者和版权写入可执行文件属性。如果当前目录是 Git 仓库，构建脚本会读取 `origin` 的项目所属，并要求该名称与 `adbapp/__init__.py` 中的 `APP_AUTHOR` 一致，否则停止构建。

## 使用步骤

1. 手机开启「开发者选项」中的「USB 调试」，用 USB 连接电脑，在 AdbAppManage 中刷新设备列表。
2. 在左侧侧边栏选择设备。拖动侧边栏右边缘可以调整宽度。
3. 在「设备详情」和「系统详情」查看设备与系统信息，可以复制或导出 JSON。
4. 在「第三方应用」「系统应用」「全部应用」等分类中查看应用。选中应用后在右侧查看版本、安装来源、权限和路径等信息，勾选后可批量操作。
5. 停用、启用或卸载应用前会显示确认对话框。风险应用会提示影响，受保护组件不能操作。
6. 在「设备档案」保存当前设备的软件配置、导出禁用名单，或导入名单并批量禁用。
7. 在「存储与缓存」查看和清理 `cache/`，在「操作记录」查看历史命令和执行结果。

## 注意事项

- 首次连接设备时需要读取 APK 标签和图标，耗时比后续连接长。解析结果会写入该设备的 SQLite 数据库。
- 不同厂商 ROM 的包名、权限和命令输出存在差异。程序会保护核心系统包，并对高风险应用再次确认，但系统级操作仍有风险，请谨慎使用。
- 卸载系统应用或清除应用数据可能导致数据丢失，操作前请做好备份。

## 目录结构

```text
AdbAppManage/
├─ adbapp/
│  ├─ __init__.py           软件名称、版本、作者和版权
│  ├─ core/
│  │  ├─ adb.py             ADB 调用、应用模型和输出解析
│  │  ├─ apkname.py         APK 标签与图标资源解析
│  │  ├─ appicon.py         应用图标提取、缩放和缓存
│  │  ├─ devdb.py           设备应用目录数据库
│  │  ├─ devinfo.py         设备详情与系统详情采集解析
│  │  ├─ paths.py           运行时目录、缓存统计和清理
│  │  ├─ profile.py         设备档案和名单导入导出
│  │  ├─ risk.py            应用风险规则
│  │  ├─ store.py           配置、缓存和持久数据
│  │  └─ tasks.py           线程池和任务调度
│  └─ ui/
│     ├─ dialogs.py         提示框和对话框
│     ├─ icons.py           矢量图标
│     ├─ shell.py           侧边栏、导航和页面容器
│     ├─ theme.py           主题和全局样式
│     ├─ widgets.py         自绘控件
│     ├─ window.py          主窗口和业务交互
│     └─ pages/
│        ├─ apps.py         应用列表和详情
│        ├─ common.py       页面公共组件
│        ├─ info.py         设备详情和系统详情
│        ├─ install.py      安装应用
│        ├─ logs.py         操作记录
│        ├─ profile.py      设备档案
│        └─ storage.py      存储与缓存
├─ assets/                  程序图标
├─ docs/                    README 截图，使用虚拟演示数据
├─ main.py                  启动入口
├─ selftest.py              逻辑自检
├─ build.py                 PyInstaller 打包脚本
├─ build.bat                Windows 打包入口
├─ requirements.txt         运行依赖
├─ requirements-build.txt   打包依赖
├─ LICENSE                  MIT 许可证
└─ README.md
```

运行后在数据根目录生成：

```text
<数据根目录>/
├─ config.json
├─ cache/
│  ├─ details/
│  ├─ info/
│  └─ tmp/
└─ data/
   ├─ devices/<序列号>.db
   ├─ profiles/<序列号>.json
   └─ exports/
```

`cache/` 是缓存目录，清理后会在下次连接设备时重新生成。`data/` 保存设备数据库、设备档案和导出文件。删除 `data/devices/` 下的数据库后，该设备下次连接时会重新解析应用名称和图标。

## 测试

`selftest.py` 不需要连接设备，覆盖 ADB 输出解析、应用模型、风险规则、保护逻辑、设备数据库、设备与系统信息解析、设备档案、名单导入导出、缓存清理、图标解析、软件元数据、作者归属和兼容性用例。

```powershell
python selftest.py
python main.py --selftest
```

打包后的 `AdbAppManage.exe --selftest` 也可以运行自检，窗口模式没有控制台输出，退出码为 0 表示通过。

## 设计说明

- `adbapp/core` 负责 ADB 调用、解析、存储和规则，不依赖 Qt；`adbapp/ui` 负责界面和交互。
- 设备采集、应用标签与图标读取、批量操作在线程池中执行，并限制同时执行的任务数。
- 应用信息读取优先使用通用的 `cmd package` 和 `dumpsys package` 输出，失败时按系统版本回退，未知字段留空显示。
- 受保护系统组件在界面层和逻辑层都会被拦截。ADB 命令失败时返回错误信息并写入操作记录。

## 数据与隐私

- 程序只在本地运行，不包含联网上报、统计或同步功能。
- 运行数据只写入本机数据目录。
- 仓库中的截图和示例数据均为虚构内容，不包含真实设备信息或个人信息。

## 常见问题

连接不上设备时，确认 USB 调试已开启、数据线支持数据传输、手机已确认 USB 调试授权，并在终端执行 `adb devices`。显示 `unauthorized` 时在手机上确认授权，显示 `offline` 时可以重新插拔数据线或重启 ADB。

提示找不到 ADB 时，将 `adb.exe` 放到 `AdbAppManage.exe` 同目录或 `platform-tools\adb.exe`，或安装 Android SDK Platform-Tools 并加入 PATH，也可以设置 `ADBAPP_ADB_PATH`。

应用名称首次加载较慢时，等待后台解析完成即可。结果会写入该设备的数据库，后续连接会更快。

部分系统应用不能停用或卸载，是因为它们被识别为受保护的系统核心组件。停用或卸载这些应用可能导致无法开机、无法输入、断网或无法继续使用 ADB。

清理缓存不会删除设备档案、设备数据库和导出文件，这些数据不在 `cache/` 目录中。

## 许可

本项目使用 [MIT License](LICENSE)。

- 作者：Xyhshell
- 版权：Copyright © 2026 Xyhshell
- 版本：1.0.0