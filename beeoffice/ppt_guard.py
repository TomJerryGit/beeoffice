# beeoffice/ppt_guard.py
"""蜜演（QtWebEngine）可用性探测。

背景：
    QtWebEngine 在部分受限 Windows 桌面/驱动环境下会在创建
    QWebEngineView 时 native abort（0x5 / 0x80000003），Python 的
    try/except 捕获不到，整个 BeeOffice 会直接退出。

策略：
    首次打开蜜演前，在**子进程**里真正创建一次 BeeShowView。
    子进程崩溃只影响探测结果，主应用保留并给出可操作提示。
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

PROBE_FLAG = "--beeoffice-ppt-probe"
_CACHE: Optional[bool] = None


def _probe_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, PROBE_FLAG]
    root = Path(__file__).resolve().parent.parent
    return [sys.executable, "-m", "beeoffice.main", PROBE_FLAG]


def _probe_cwd() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def reset_cache() -> None:
    global _CACHE
    _CACHE = None


def ppt_available(timeout: int = 8) -> bool:
    """探测蜜演是否可用；结果在进程内缓存。"""
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    env = os.environ.copy()
    # 探测进程只验证初始化；不要递归进入正常启动。
    env["BEEOFFICE_PPT_PROBE"] = "1"
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            _probe_command(),
            cwd=str(_probe_cwd()),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            creationflags=creationflags,
        )
        _CACHE = proc.returncode == 0
        if not _CACHE:
            logging.warning(
                "蜜演 QtWebEngine 探测失败（code=%s）",
                proc.returncode,
            )
    except Exception as e:  # noqa: BLE001 - 探测失败一律降级
        _CACHE = False
        logging.warning(f"蜜演 QtWebEngine 探测异常: {e}")
    return _CACHE


def run_probe_child() -> int:
    """子进程入口：创建一次 BeeShowView；成功返回 0。"""
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from beeoffice.plugins.beeshow import BeeShowView

    view = BeeShowView()
    view.setAttribute(Qt.WA_DontShowOnScreen, True)
    view.show()
    QTimer.singleShot(1500, app.quit)
    app.exec()
    return 0
