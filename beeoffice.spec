# -*- mode: python ; coding: utf-8 -*-
"""
BeeOffice PyInstaller 打包配置（参考模板）

构建命令：
    python build_release.py         # 推荐（自动清理 + 校验和）
    # 或直接：
    pyinstaller beeoffice.spec --clean --noconfirm

产物结构（onedir 模式）：
    dist/BeeOffice/
    ├── BeeOffice.exe              # Windows 可执行文件
    ├── _internal/                 # Python 运行时与依赖
    └── ...

说明：
  - 本 spec 基于 Python 3.11 + PyInstaller 6.x + PySide6 6.5+
  - 若使用更低版本 Python（3.9/3.10），请核对 PyInstaller 参数兼容性
  - 打包耗时约 3~10 分钟，视机器性能而定
"""
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

# 控制台编码兜底：spec 里会打印带 emoji 的日志，
# 在 GBK 控制台（Windows 默认）会抛 UnicodeEncodeError 直接中断打包。
# 用户从 cmd/PowerShell 直接跑 build.py 时同样会踩到。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ==================== 项目根目录 ====================
# SPECPATH 由 PyInstaller 注入，指向 spec 文件所在目录
# 若单独运行 Python 解析（非 PyInstaller 环境），回退到 cwd
try:
    PROJECT_ROOT = Path(SPECPATH)
except NameError:
    PROJECT_ROOT = Path.cwd()

print(f"🐝 项目根目录: {PROJECT_ROOT}")


# ==================== 数据文件 ====================
datas = []

# 语言包（beeoffice/locales/*.json）
locales_dir = PROJECT_ROOT / "beeoffice" / "locales"
if locales_dir.exists():
    datas.append((str(locales_dir), "beeoffice/locales"))
    print(f"   + locales:   {locales_dir}")
else:
    print(f"   ⚠ locales 不存在: {locales_dir}")

# 资源目录（beeoffice/resources/*）
resources_dir = PROJECT_ROOT / "beeoffice" / "resources"
if resources_dir.exists():
    datas.append((str(resources_dir), "beeoffice/resources"))
    print(f"   + resources: {resources_dir}")

# 图标（若有）
for icon_name in ("icon.ico", "icon.icns", "icon.png"):
    icon_path = resources_dir / icon_name
    if icon_path.exists():
        datas.append((str(icon_path), "beeoffice/resources"))
        print(f"   + icon:      {icon_path}")


# ==================== 隐藏导入 ====================
hiddenimports = [
    # PySide6 WebEngine（蜜演 beeshow.py 使用 QWebEngineView）
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngine",
    # PySide6 打印支持（蜜写打印预览）
    "PySide6.QtPrintSupport",
    # PySide6 SVG（图表导出可能使用）
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    # 云存储 SDK（延迟导入，静态分析可能漏掉）
    "webdav3.client",
    "requests",
    # 设置文件里的 DPAPI 凭据模块（settings 内延迟导入，显式声明更稳妥）
    "beeoffice.secret_store",
    # matplotlib Agg 后端（蜜写公式渲染、蜜算图表）
    "matplotlib.backends.backend_agg",
]

# 自动收集插件包下所有子模块
# 防止 plugin_manager 动态 import 时被 PyInstaller 静态分析遗漏
try:
    plugin_submodules = collect_submodules("beeoffice.plugins")
    hiddenimports += plugin_submodules
    print(f"   + plugins:   {len(plugin_submodules)} 个子模块")
except Exception as e:
    print(f"   ⚠ 收集插件子模块失败: {e}")

# 云存储适配器
try:
    cloud_sync_submodules = collect_submodules("beeoffice.cloud_sync")
    hiddenimports += cloud_sync_submodules
    print(f"   + cloud_sync:{len(cloud_sync_submodules)} 个子模块")
except Exception as e:
    print(f"   ⚠ 收集云存储子模块失败: {e}")


# PDF 后端：动态导入，必须显式收集
binaries = []
for _mod in ("pypdf", "reportlab", "pypdfium2"):
    try:
        hiddenimports += collect_submodules(_mod)
        print(f"   + pdf backend: {_mod}")
    except Exception as e:
        print(f"   ⚠ 收集 {_mod} 失败: {e}")
for _mod in ("reportlab", "pypdfium2"):
    try:
        datas += collect_data_files(_mod)
    except Exception as e:
        print(f"   ⚠ 收集 {_mod} 数据失败: {e}")
    try:
        binaries += collect_dynamic_libs(_mod)
    except Exception as e:
        print(f"   ⚠ 收集 {_mod} 动态库失败: {e}")


# ==================== 排除（减小体积） ====================
excludes = [
    # 测试相关
    "pytest",
    "pytest_qt",
    "pytest_cov",
    "_pytest",
    # 开发工具
    "black",
    "ruff",
    "mypy",
    "pyinstaller",
    # 许可证/运行时边界：PyMuPDF 只在测试环境使用，不能进入发布包
    "fitz",
    "pymupdf",
    # GUI 库（只保留 PySide6）
    "PyQt5",
    "PyQt6",
    "PySide2",
    "tkinter",
    # 科学计算中未使用的
    "IPython",
    "jupyter",
    "notebook",
    "nbformat",
    # matplotlib 的非 Qt 后端
    # 注意：不要排除 backend_qtagg —— beesheet_chart_mixin.py 依赖它。
    # （历史问题：这里曾排除 backend_qt5agg，而代码又 import 它，
    #   结果是源码能跑、打包后图表必崩。）
    "matplotlib.backends.backend_tkagg",
    "matplotlib.backends.backend_wx",
    "matplotlib.backends.backend_wxagg",
]


# ==================== 精简版（拆分蜜演） ====================
# 背景：Qt6WebEngineCore.dll 单个就 194MB，加上 locales/resources 约 250MB，
#      占了整个 605MB 包体的四成。
# 用法：$env:BEEOFFICE_LITE=1; python -m PyInstaller beeoffice.spec
# 结果：主包约 350MB；蜜演不可用，插件加载时会被跳过（plugin_manager 容错），
#      其余三个模块完全正常。
LITE = os.environ.get("BEEOFFICE_LITE", "").strip().lower() in ("1", "true", "yes")
if LITE:
    hiddenimports = [h for h in hiddenimports if "WebEngine" not in h]
    excludes += [
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngine",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtWebChannel",
        "PySide6.QtPdf",
        "PySide6.QtQuick",
    ]
    print("   + 模式:      精简版（不含蜜演 / WebEngine）")


# ==================== Analysis ====================
a = Analysis(
    [str(PROJECT_ROOT / "beeoffice" / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(PROJECT_ROOT / "packaging" / "rthook_beeoffice_dirs.py")],
    excludes=excludes,
    noarchive=False,
)


# ==================== PYZ ====================
pyz = PYZ(a.pure)


# ==================== EXE ====================
# 查找图标（若存在）
_icon_path = None
for name in ("icon.ico", "icon.icns"):
    candidate = resources_dir / name
    if candidate.exists():
        _icon_path = str(candidate)
        break

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BeeOffice",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,                # 隐藏控制台窗口
    disable_windowed_traceback=False,
    argv_emulation=False,         # macOS 用；Windows 下无影响
    target_arch=None,
    codesign_identity=None,       # macOS 签名用
    entitlements_file=None,       # macOS 权限用
    icon=_icon_path,
)


# ==================== COLLECT ====================
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="BeeOffice",
)
