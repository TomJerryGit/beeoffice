"""R1 安全收口：mobile / 投屏默认只监听回环、令牌足够长。"""

from beeoffice.mobile import MobileServer
from beeoffice.plugins.beeshow_sync_server import SyncServer


class _Parent:
    pass


def test_mobile_defaults_to_loopback_and_strong_token():
    server = MobileServer(_Parent())
    assert server.allow_lan is False
    assert server._bind_host() == "127.0.0.1"
    assert len(server.token) >= 20
    assert "script-src 'self'" in server.CSP


def test_sync_server_defaults_to_loopback_and_strong_token():
    server = SyncServer(http_port=0, ws_port=0)
    assert server.host == "127.0.0.1"
    assert len(server.token) >= 20
    assert server._ws_token_ok(
        f"GET /?t={server.token} HTTP/1.1\r\nHost: x"
    ) is True
    assert server._ws_token_ok("GET /?t=wrong HTTP/1.1\r\nHost: x") is False
