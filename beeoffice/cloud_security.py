# beeoffice/cloud_security.py
"""云存储连接的安全校验。"""
from __future__ import annotations

import os
from urllib.parse import urlsplit

_ALLOW_INSECURE_ENV = "BEEOFFICE_ALLOW_INSECURE_WEBDAV"
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class InsecureWebDAVError(ValueError):
    """WebDAV 地址不安全或格式非法。"""


def insecure_webdav_allowed() -> bool:
    return os.environ.get(_ALLOW_INSECURE_ENV, "").strip().lower() in {
        "1", "true", "yes", "on"
    }


def validate_webdav_url(url: str, allow_insecure: bool = False) -> str:
    """要求远程 WebDAV 使用 https；仅回环允许 http。

    - 拒绝 ftp/file 等协议；
    - 拒绝 URL 内嵌用户名/密码；
    - 拒绝带 fragment 的地址；
    - 测试/受控环境可用 BEEOFFICE_ALLOW_INSECURE_WEBDAV=1 放行 http。
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
    except ValueError as e:
        raise InsecureWebDAVError(f"WebDAV 地址无效: {e}") from e
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise InsecureWebDAVError("WebDAV 地址必须以 https:// 开头")
    if not parsed.hostname:
        raise InsecureWebDAVError("WebDAV 地址缺少主机名")
    if parsed.username or parsed.password:
        raise InsecureWebDAVError("WebDAV 地址不能内嵌用户名/密码")
    if parsed.fragment:
        raise InsecureWebDAVError("WebDAV 地址不能包含 fragment")
    if scheme == "http":
        host = (parsed.hostname or "").lower()
        if host not in _LOOPBACK and not allow_insecure and not insecure_webdav_allowed():
            raise InsecureWebDAVError(
                "远程 WebDAV 必须使用 https://；仅 127.0.0.1/localhost 允许 http"
            )
    return raw
