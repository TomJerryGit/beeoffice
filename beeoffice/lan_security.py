# beeoffice/lan_security.py
"""局域网 HTTP/WebSocket 服务共用的 Host / Origin / Cookie 校验。"""
from __future__ import annotations

import socket
from http.cookies import SimpleCookie
from urllib.parse import urlsplit

LOOPBACK_NAMES = {"127.0.0.1", "localhost", "::1"}


def local_addresses() -> set[str]:
    """返回本机可用的 IPv4/IPv6 地址（不含空地址）。"""
    found = {"127.0.0.1", "localhost"}
    try:
        hostname = socket.gethostname()
        found.add(hostname.lower())
        for info in socket.getaddrinfo(hostname, None):
            addr = info[4][0]
            if addr:
                found.add(addr.lower())
    except OSError:
        pass
    return found


def allowed_hosts(port: int, allow_lan: bool, advertised_ip: str = "") -> set[str]:
    """Host:port 白名单；局域网模式才加入非回环地址。"""
    names = {"127.0.0.1", "localhost"}
    if allow_lan:
        names |= local_addresses()
        if advertised_ip:
            names.add(advertised_ip.lower())
    else:
        names = {"127.0.0.1", "localhost"}
    return {f"{name}:{port}" for name in names if name}


def host_ok(header: str, allowed: set[str]) -> bool:
    host = (header or "").strip().lower().rstrip(".")
    return bool(host) and host in allowed


def origin_ok(origin: str, allowed: set[str], scheme: str = "http") -> bool:
    """没有 Origin 的顶层导航放行；有 Origin 时必须精确同源。"""
    raw = (origin or "").strip()
    if not raw:
        return True
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return False
    if parsed.scheme.lower() != scheme or not parsed.netloc:
        return False
    return parsed.netloc.lower() in allowed


def fetch_site_ok(value: str) -> bool:
    """浏览器 Fetch Metadata：只接受同源/直接导航。"""
    return (value or "").strip().lower() in ("", "none", "same-origin")


def cookie_value(header: str, name: str) -> str:
    if not header:
        return ""
    try:
        jar = SimpleCookie()
        jar.load(header)
        morsel = jar.get(name)
        return morsel.value if morsel else ""
    except Exception:
        return ""


def session_cookie(name: str, token: str, max_age: int = 8 * 3600) -> str:
    """HttpOnly + SameSite=Strict；HTTP 局域网不能加 Secure。"""
    return (
        f"{name}={token}; Path=/; Max-Age={max_age}; "
        "HttpOnly; SameSite=Strict"
    )
