# tests/test_mobile_api.py
"""移动端 HTTP 服务器 API 测试"""
import http.client
import json
import socket
import threading
import time
import urllib.request
import urllib.error
import pytest


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _http_get(url, timeout=3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _raw_get(port, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    conn.request("GET", path, headers=headers or {})
    resp = conn.getresponse()
    body = resp.read()
    hdrs = dict(resp.getheaders())
    conn.close()
    return resp.status, hdrs, body


class _FakeWidgetWithContent:
    def content(self):
        return "# 测试标题\n\n正文内容"


class _FakeTabManager:
    def __init__(self, widgets):
        self._widgets = widgets
        self._titles = [f"tab-{i}" for i in range(len(widgets))]

    def count(self):
        return len(self._widgets)

    def widget(self, i):
        if 0 <= i < len(self._widgets):
            return self._widgets[i]
        return None

    def tabText(self, i):
        return self._titles[i]


class _FakeParent:
    def __init__(self, tm):
        self.tab_manager = tm


@pytest.fixture
def mobile_server(qapp):
    from beeoffice.mobile import MobileServer, _ThreadingHTTPServer

    parent = _FakeParent(_FakeTabManager([_FakeWidgetWithContent()]))
    server = MobileServer(parent)
    port = _free_port()
    server.port = port
    server.ip = "127.0.0.1"
    server.temp_dir.mkdir(parents=True, exist_ok=True)
    server._generate_index()

    handler = server._create_handler()
    httpd = _ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.server = httpd
    server.thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server.thread.start()

    for _ in range(20):
        try:
            _http_get(f"http://127.0.0.1:{port}/api/docs", timeout=1)
            break
        except Exception:
            time.sleep(0.05)

    yield server
    server.stop()


class TestDocsAPI:
    def test_docs_returns_json(self, mobile_server):
        """带令牌时返回文档列表。"""
        status, body = _http_get(
            f"http://127.0.0.1:{mobile_server.port}/api/docs"
            f"?t={mobile_server.token}"
        )
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        assert isinstance(data, list)

    def test_docs_requires_token(self, mobile_server):
        """安全回归：缺少令牌必须 403，且不泄露任何文档信息。"""
        status, body = _http_get(
            f"http://127.0.0.1:{mobile_server.port}/api/docs"
        )
        assert status == 403
        assert b"tab-0" not in body

    def test_wrong_token_rejected(self, mobile_server):
        """错误令牌同样 403。"""
        status, _ = _http_get(
            f"http://127.0.0.1:{mobile_server.port}/api/docs?t=wrong"
        )
        assert status == 403

    def test_bootstrap_exchanges_query_token_for_httponly_cookie(
        self, mobile_server
    ):
        port = mobile_server.port
        status, headers, _ = _raw_get(
            port,
            f"/?t={mobile_server.token}",
            {"Host": f"127.0.0.1:{port}"},
        )
        assert status == 303
        assert headers.get("Location") == "/"
        cookie_header = headers.get("Set-Cookie", "")
        assert "HttpOnly" in cookie_header
        assert "SameSite=Strict" in cookie_header

        cookie = cookie_header.split(";", 1)[0]
        status, headers, body = _raw_get(
            port,
            "/api/docs",
            {"Host": f"127.0.0.1:{port}", "Cookie": cookie},
        )
        assert status == 200
        data = json.loads(body.decode("utf-8"))
        assert data[0]["title"] == "tab-0"

    def test_root_without_token_or_cookie_is_denied(self, mobile_server):
        port = mobile_server.port
        status, _, _ = _raw_get(
            port, "/", {"Host": f"127.0.0.1:{port}"}
        )
        assert status == 403

    def test_foreign_host_rejected(self, mobile_server):
        status, _, _ = _raw_get(
            mobile_server.port,
            f"/api/docs?t={mobile_server.token}",
            {"Host": "evil.example:80"},
        )
        assert status == 403

    def test_foreign_origin_rejected(self, mobile_server):
        status, _, _ = _raw_get(
            mobile_server.port,
            f"/api/docs?t={mobile_server.token}",
            {
                "Host": f"127.0.0.1:{mobile_server.port}",
                "Origin": "http://evil.example",
            },
        )
        assert status == 403

    def test_cross_site_fetch_rejected(self, mobile_server):
        status, _, _ = _raw_get(
            mobile_server.port,
            f"/api/docs?t={mobile_server.token}",
            {
                "Host": f"127.0.0.1:{mobile_server.port}",
                "Sec-Fetch-Site": "cross-site",
            },
        )
        assert status == 403


class TestNoCwdHijack:
    def test_cwd_unchanged_after_start(self, qapp):
        import os
        from beeoffice.mobile import MobileServer
        before = os.getcwd()
        parent = _FakeParent(_FakeTabManager([_FakeWidgetWithContent()]))
        server = MobileServer(parent)
        server.temp_dir.mkdir(parents=True, exist_ok=True)
        server._generate_index()
        after = os.getcwd()
        assert before == after
