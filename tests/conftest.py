# tests/conftest.py
"""
Pytest 测试基座

提供：
  - QApplication 单例（pytest-qt 自动管理）
  - 临时工作目录 fixture
  - 示例文档 fixture
  - 示例表格 fixture
  - 临时设置文件 fixture
  - 轻量 BeeApp fixture（P1-4）
  - 完整插件 BeeApp fixture（P1-4）
  - BeeShowView fixture（P1-12 / P0-2 / P0-4）
  - QtWebEngine 会话级清理（自动）

依赖：
  - pytest
  - pytest-qt
  - PySide6
"""
import os
import sys
import tempfile
from pathlib import Path

# QtWebEngine 在 offscreen 全量累计执行时会触发 Chromium 多进程崩溃；
# 测试统一使用单进程 WebEngine。仅影响 pytest，不影响打包应用。
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("BEEOFFICE_DISABLE_RECOVERY", "1")
os.environ.setdefault(
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "--no-sandbox --disable-gpu --single-process --disable-dev-shm-usage",
)

import pytest

# 确保项目根目录在 sys.path 里，便于 import beeoffice
PROJECT_ROOT = Path(__file__).parent.parent.resolve()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ==================== 应用级 fixture ====================

@pytest.fixture(scope="session")
def qapp_args():
    """QApplication 参数"""
    return ["beeoffice-test"]


@pytest.fixture
def temp_workspace(tmp_path):
    """提供一个临时工作目录"""
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    return workspace


@pytest.fixture
def temp_settings(tmp_path, monkeypatch):
    """
    隔离设置文件：把 Path.home() 指向 tmp_path。

    这样 AppSettings() 会自然使用 tmp_path/.beeoffice_settings.json，
    且**所有默认值都来自 settings.py 本身**。

    历史教训：旧实现复制了一份默认值（_patched_settings_init），
    settings.py 新增 ai_api_key 等字段后 fixture 没跟上，
    save() 抛 AttributeError 被宽泛 except 吞掉，把配置写成空文件——
    表现为 4 个"莫名其妙"的测试失败。
    """
    settings_path = tmp_path / ".beeoffice_settings.json"
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    yield settings_path


# ==================== 数据 fixture ====================

@pytest.fixture
def sample_markdown():
    """示例 Markdown 文本"""
    return """# 永遇乐·京口北固亭怀古

【宋】辛弃疾

千古江山，英雄无觅孙仲谋处。舞榭歌台，风流总被雨打风吹去。斜阳草树，寻常巷陌，人道寄奴曾住。想当年，金戈铁马，气吞万里如虎。

元嘉草草，封狼居胥，赢得仓皇北顾。四十三年，望中犹记，烽火扬州路。可堪回首，佛狸祠下，一片神鸦社鼓。凭谁问：廉颇老矣，尚能饭否？

| 序号 | 姓名 | 收入 |
|-----|------|-----:|
| 1 | 张三 | 200 |
| 2 | 李四 | 300 |
| 3 | 王伟 | 200 |
| 4 | 马丽 | 400 |
"""


@pytest.fixture
def sample_table_rows():
    """示例表格二维列表"""
    return [
        ["序号", "姓名", "收入"],
        ["1", "张三", "200"],
        ["2", "李四", "300"],
        ["3", "王伟", "200"],
        ["4", "马丽", "400"],
    ]


@pytest.fixture
def sample_dataframe():
    """示例 DataFrame"""
    import pandas as pd
    return pd.DataFrame({
        "序号": [1, 2, 3, 4],
        "姓名": ["张三", "李四", "王伟", "马丽"],
        "收入": [200, 300, 200, 400],
    })


# ==================== Qt fixture ====================

@pytest.fixture
def beewrite_editor(qtbot, temp_settings):
    """
    提供一个隔离的 BeeWriteEditor 实例。

    P1-3：
      - yield 后先调 close() 触发 closeEvent（停定时器、清格式刷等）
      - 再调 deleteLater() 释放 Qt 对象

    v5.0.5：恢复 close() 调用。
      上次发的 conftest.py 只有 deleteLater()，缺 close()，
      导致 closeEvent 未触发（定时器未停、格式刷未清），
      虽然大部分测试能过，但会在跨测试场景留下僵尸定时器。
      此处恢复为"先 close 再 deleteLater"。
    """
    from beeoffice.plugins.beewrite import BeeWriteEditor
    editor = BeeWriteEditor()
    qtbot.addWidget(editor)
    yield editor

    # v5.0.5：先 close 触发 closeEvent 清理资源
    try:
        editor.close()
    except Exception:
        pass
    # 再 deleteLater 释放 Qt 对象
    try:
        editor.deleteLater()
    except Exception:
        pass


# ==================== P1-2：日志静默 ====================

@pytest.fixture(autouse=True)
def _quiet_expected_errors():
    """
    P1-2：降级 root logger，避免预期异常污染 pytest.log。

    很多测试故意触发 ValueError（如 VLOOKUP 未找到、MOD 除零），
    这些日志不需要出现在 pytest.log 里。

    autouse=True 表示本 fixture 对每个测试自动生效，
    无需在测试函数签名里显式声明。
    """
    import logging
    root = logging.getLogger()
    old_level = root.level
    root.setLevel(logging.CRITICAL)
    yield
    root.setLevel(old_level)


# ==================== P1-4：轻量 BeeApp fixture ====================

@pytest.fixture
def app(qtbot, temp_settings, monkeypatch):
    """
    P1-4：轻量 BeeApp fixture。

    屏蔽所有自动初始化：
      - _lazy_load_modules：不加载插件（否则每次创建窗口都会走
        discover_plugins + load_plugins，日志刷屏 + 拖慢测试）
      - _restore_session：不弹恢复会话（避免模态对话框阻塞）
      - _check_first_run：不弹首次运行引导
      - _check_auto_sync：不触发云同步

    与 app_with_plugins 的区别：
      - 本 fixture 创建后 plugin_manager 仍为 None，plugins 为空
      - 适用于大多数"只测 UI 逻辑"的测试
    """
    from beeoffice.app import BeeApp

    monkeypatch.setattr(BeeApp, "_lazy_load_modules", lambda self: None)
    monkeypatch.setattr(BeeApp, "_restore_session", lambda self: None)
    monkeypatch.setattr(BeeApp, "_check_first_run", lambda self: None)
    monkeypatch.setattr(BeeApp, "_check_auto_sync", lambda self: None)

    window = BeeApp()
    qtbot.addWidget(window)
    yield window

    try:
        window.close()
    except Exception:
        pass


@pytest.fixture
def app_with_plugins(qtbot, temp_settings):
    """
    P1-4：完整加载插件的 BeeApp，用于测试 plugin_manager 场景。

    不屏蔽 _lazy_load_modules，让它自然执行（QTimer.singleShot 50ms）。
    qtbot.wait(150) 给足够时间让插件加载完。

    与 app 的区别：
      - 本 fixture 创建后 plugin_manager 非 None，plugins 已加载
      - 适用于测试 plugin_manager / 插件注册 / 插件市场等场景
      - 代价是每次创建会更慢（约 100~200ms）
    """
    from beeoffice.app import BeeApp

    window = BeeApp()
    qtbot.addWidget(window)

    # 等待 _lazy_load_modules 执行（singleShot 50ms，留 150ms 余量）
    qtbot.wait(150)

    yield window

    try:
        window.close()
    except Exception:
        pass


# ==================== P1-12 / P0-2 / P0-4：BeeShowView 公共 fixture ====================

@pytest.fixture
def beeshow_view(qtbot):
    """
    BeeShowView fixture。

    职责：
      - 构造 BeeShowView
      - 测试结束后做"软清理"：
          · 停止播放（停定时器、关播放窗口）
          · 断开 preview 父子关系，主动 deleteLater 释放 WebEngine profile
        目的：消除 pytest 退出时的警告：
            Release of profile requested but WebEnginePage still not deleted.

    为什么不主动 view.deleteLater()：
      pytest-qt 的 qtbot.addWidget() 会在测试结束时统一 close + deleteLater。
      若 fixture 里也 deleteLater，会触发双重删除，抛：
          RuntimeError: Internal C++ object (BeeShowView) already deleted.
      （v5.0.5 修：移除 fixture 末尾的 view.deleteLater + qtbot.wait，
        由 qtbot.addWidget 兜底）

    适用于：
      - P1-12 演讲者模式
      - P0-2 _PlayWindow 键盘转发
      - P0-4 导出时 QWebEngineView 引用保持
      - P1-13 拖拽重排序
    """
    from beeoffice.plugins.beeshow import BeeShowView

    view = BeeShowView()
    qtbot.addWidget(view)
    yield view

    # 软清理 1：停止播放，关闭 _play_window / _notes_window
    try:
        view._stop_play()
    except Exception:
        pass

    # 软清理 2：主动释放 _preview 的 WebEngine profile
    # （preview 是 view 的 child，view 被 qtbot 删时会连带删，
    #   但 profile 释放是异步的，主动断父子关系能加速回收）
    try:
        if hasattr(view, "_preview") and view._preview is not None:
            view._preview.setParent(None)
            view._preview.deleteLater()
    except Exception:
        pass

    # ★ 不再手动 view.deleteLater() / qtbot.wait()
    #    —— qtbot.addWidget 已在测试结束时统一清理


# ==================== QtWebEngine 会话级清理 ====================

@pytest.fixture(scope="session", autouse=True)
def _cleanup_webengine_at_session_end():
    """保留 fixture 名称；QtWebEngine 会话级手动清理已停用。

    历史实现会在 session 结束时遍历 app.allWidgets() 并对
    QWebEngineView/page 调 deleteLater，以消除 profile 警告。Qt 6.12 下
    pytest-qt 已先销毁 Python 包装对象，再访问会触发原生 access violation
    （不是 Python 异常，try/except 拦不住）。

    现在清理交给每个用例的 qtbot 销毁 + 进程退出兜底（见
    pytest_sessionfinish/pytest_unconfigure）；这里不再触碰已 teardown 的
    WebEngine 对象。
    """
    yield
    return


def pytest_sessionfinish(session, exitstatus):
    """记录 pytest 结果；QtWebEngine 的析构兜底在 unconfigure 执行。"""
    global _QT_WEBENGINE_EXIT_STATUS
    import sys

    if "PySide6.QtWebEngineWidgets" in sys.modules:
        _QT_WEBENGINE_EXIT_STATUS = int(exitstatus)


def pytest_unconfigure(config):
    """在 pytest 打印完 summary 后跳过 QWebEngineProfile 析构。

    Qt 6.12 下解释器退出阶段会在 QWebEngineProfile 销毁时触发 access violation
    （进程 0xC0000005），把“1755 passed”判成失败。sessionfinish 已保存 exitstatus，
    且 coverage 的 sessionfinish 报告已生成；这里只跳过 Qt 析构。
    """
    global _QT_WEBENGINE_EXIT_STATUS
    if _QT_WEBENGINE_EXIT_STATUS is None:
        return
    import os
    import sys

    print(
        "[QtWebEngine] exit workaround: skip profile destructor after tests",
        flush=True,
    )
    sys.stdout.flush()
    sys.stderr.flush()
    # Windows 上 os._exit 仍会走 CRT/DLL 卸载，QtWebEngine 线程可能在卸载中
    # 访问违例；TerminateProcess 需要绕过 Python/CRT 析构。
    #
    # 注意：TerminateProcess 是**异步**的，调用返回不代表进程已经结束。
    # 原先紧接着调用 os._exit 会在终止生效前再次进入 CRT 析构，出现偶发
    # 0xC0000005（“1923 passed”却以访问违例退出）。成功后必须阻塞在当前
    # 线程，不再执行任何 Python/Qt 清理，让系统完成终止。
    if sys.platform == "win32":
        import ctypes
        import time

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.TerminateProcess.restype = ctypes.c_int
        terminated = kernel32.TerminateProcess(
            kernel32.GetCurrentProcess(),
            int(_QT_WEBENGINE_EXIT_STATUS) & 0xFFFFFFFF,
        )
        if terminated:
            while True:
                time.sleep(60)
        # TerminateProcess 失败时才退回 os._exit（至少保留退出码）
    os._exit(int(_QT_WEBENGINE_EXIT_STATUS))


_QT_WEBENGINE_EXIT_STATUS = None
