# tests/unit/test_secret_store.py
"""SEC-01：敏感字段本地加密（Windows DPAPI / 其它平台 b64 回退）。"""
import base64

import pytest

from beeoffice import secret_store


def test_roundtrip_recovers_plaintext():
    plain = "sk-测试密钥-1234567890"
    token = secret_store.protect(plain)
    assert token != plain
    assert secret_store.unprotect(token) == plain


def test_ciphertext_does_not_contain_plaintext():
    plain = "my-secret-password"
    token = secret_store.protect(plain)
    assert plain not in token
    naive = base64.b64encode(plain.encode()).decode()
    assert token != naive
    assert not token.endswith(naive)


def test_legacy_base64_still_decodes():
    legacy = base64.b64encode("旧密码".encode("utf-8")).decode("ascii")
    assert secret_store.unprotect(legacy) == "旧密码"


def test_empty_values_pass_through():
    assert secret_store.protect("") == ""
    assert secret_store.unprotect("") == ""


def test_b64_prefix_roundtrip():
    token = secret_store.PREFIX_B64 + base64.b64encode(
        "回退".encode("utf-8")
    ).decode("ascii")
    assert secret_store.unprotect(token) == "回退"


@pytest.mark.skipif(
    not secret_store.is_encrypted(), reason="仅 Windows 有 DPAPI"
)
def test_windows_uses_dpapi_prefix():
    token = secret_store.protect("abc")
    assert token.startswith(secret_store.PREFIX_DPAPI)


@pytest.mark.skipif(
    secret_store.is_encrypted(), reason="非 Windows 才走 b64 回退"
)
def test_non_windows_uses_b64_prefix():
    token = secret_store.protect("abc")
    assert token.startswith(secret_store.PREFIX_B64)


def test_settings_roundtrip_uses_new_codec(tmp_path):
    """Settings 存取一轮后，配置文件里不应出现明文密码。"""
    from beeoffice.settings import AppSettings

    path = tmp_path / "settings.json"
    settings = AppSettings(path=path)
    settings.ai_api_key = "超级机密-key"
    assert settings.save() is True

    raw = path.read_text(encoding="utf-8")
    assert "超级机密-key" not in raw, "配置文件里不应出现明文密钥"

    reloaded = AppSettings(path=path)
    assert reloaded.ai_api_key == "超级机密-key"


def test_legacy_settings_file_still_loads(tmp_path):
    """旧版 Base64 配置必须能读；不能因为升级而丢密码。"""
    import json

    from beeoffice.settings import AppSettings

    path = tmp_path / "settings.json"
    legacy = base64.b64encode("旧密码".encode("utf-8")).decode("ascii")
    path.write_text(json.dumps({
        "version": 1,
        "webdav_pass": legacy,
        "ai_api_key": legacy,
        "cloud_config": {"password": legacy, "access_token": legacy},
    }), encoding="utf-8")

    settings = AppSettings(path=path)
    assert settings.webdav_pass == "旧密码"
    assert settings.ai_api_key == "旧密码"
    assert settings.cloud_config["password"] == "旧密码"
    assert settings.cloud_config["access_token"] == "旧密码"
