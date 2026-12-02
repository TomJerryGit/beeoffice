"""R1 插件安装信任策略。

R1 只做“默认禁用未签名插件”的止血；真正的插件签名/manifest 校验在 R2。
没有签名基础设施时，任何插件包都按“未签名”处理。

显式测试逃生口：
    BEEOFFICE_ALLOW_UNSIGNED_PLUGINS=1

该环境变量只用于开发/受控测试，不应出现在发布启动器或用户文档的推荐流程里。
"""
from __future__ import annotations

import os

ALLOW_UNSIGNED_ENV = "BEEOFFICE_ALLOW_UNSIGNED_PLUGINS"

_TRUE_VALUES = {"1", "true", "yes", "on"}


def unsigned_install_allowed() -> bool:
    """是否允许安装未签名插件（默认 False）。"""
    return os.environ.get(ALLOW_UNSIGNED_ENV, "").strip().lower() in _TRUE_VALUES


def unsigned_install_hint() -> str:
    """给 UI/日志提示用的固定说明。"""
    return (
        "默认禁止安装未签名插件。插件是完整的 Python 代码，可读取文档、"
        "访问网络和修改文件。\n\n"
        "如确需在受控测试环境安装，请设置环境变量 "
        f"{ALLOW_UNSIGNED_ENV}=1 后重启应用；发布版不应开启。"
    )
