"""R2：WebDAV 连接必须使用 https（回环例外）。"""
import pytest

from beeoffice.cloud_security import (
    InsecureWebDAVError,
    insecure_webdav_allowed,
    validate_webdav_url,
)


def test_https_allowed():
    url = "https://example.com/dav"
    assert validate_webdav_url(url) == url


@pytest.mark.parametrize("url", [
    "http://example.com/dav",
    "ftp://example.com/dav",
    "file:///tmp/dav",
    "https://user:pass@example.com/dav",
    "https://example.com/dav#frag",
    "https://",
])
def test_unsafe_or_invalid_rejected(url):
    with pytest.raises(InsecureWebDAVError):
        validate_webdav_url(url)


def test_loopback_http_allowed():
    assert validate_webdav_url("http://127.0.0.1:8080/dav")
    assert validate_webdav_url("http://localhost/dav")
    assert validate_webdav_url("http://[::1]:8080/dav")


def test_insecure_env_override(monkeypatch):
    monkeypatch.setenv("BEEOFFICE_ALLOW_INSECURE_WEBDAV", "1")
    assert insecure_webdav_allowed() is True
    assert validate_webdav_url("http://example.com/dav") == (
        "http://example.com/dav"
    )


def test_webdav_storage_rejects_plain_http():
    from beeoffice.cloud_sync.webdav import WebDAVStorage

    with pytest.raises(InsecureWebDAVError):
        WebDAVStorage({
            "url": "http://example.com/dav",
            "username": "u",
            "password": "p",
        })
