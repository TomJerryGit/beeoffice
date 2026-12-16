# tests/unit/test_settings_private_mode.py
"""设置文件应尽量只对当前用户可读（POSIX 0600）。"""
import os
import stat

import pytest


@pytest.mark.skipif(os.name == "nt", reason="Windows 用 ACL，不检查 POSIX mode")
def test_settings_file_is_private(tmp_path):
    from beeoffice.settings import AppSettings

    path = tmp_path / "settings.json"
    settings = AppSettings(path=path)
    settings.ai_api_key = "sk-test"
    assert settings.save() is True

    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode == 0o600, f"设置文件权限过宽: {oct(mode)}"
