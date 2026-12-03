from beeoffice.lan_security import (
    allowed_hosts,
    cookie_value,
    fetch_site_ok,
    host_ok,
    origin_ok,
    session_cookie,
)


def test_host_allowlist_loopback_only():
    hosts = allowed_hosts(8888, allow_lan=False)
    assert "127.0.0.1:8888" in hosts
    assert "localhost:8888" in hosts
    assert not any(
        h not in ("127.0.0.1:8888", "localhost:8888") for h in hosts
    )


def test_host_ok_exact_match():
    hosts = {"127.0.0.1:8888"}
    assert host_ok("127.0.0.1:8888", hosts)
    assert host_ok("127.0.0.1:8888.", hosts)
    assert not host_ok("127.0.0.1.evil:8888", hosts)
    assert not host_ok("", hosts)


def test_origin_rules():
    hosts = {"127.0.0.1:8888"}
    assert origin_ok("", hosts)
    assert origin_ok("http://127.0.0.1:8888", hosts)
    assert not origin_ok("http://evil.example", hosts)
    assert not origin_ok("https://127.0.0.1:8888", hosts)
    assert not origin_ok("null", hosts)


def test_fetch_site_rules():
    assert fetch_site_ok("")
    assert fetch_site_ok("same-origin")
    assert fetch_site_ok("none")
    assert not fetch_site_ok("cross-site")
    assert not fetch_site_ok("same-site")


def test_cookie_helpers():
    raw = "a=1; beeoffice_mobile_session=token-123; b=2"
    assert cookie_value(raw, "beeoffice_mobile_session") == "token-123"
    assert cookie_value("", "beeoffice_mobile_session") == ""

    cookie = session_cookie("beeoffice_mobile_session", "abc")
    assert "HttpOnly" in cookie
    assert "SameSite=Strict" in cookie
    assert "Path=/" in cookie
