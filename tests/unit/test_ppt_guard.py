from types import SimpleNamespace

import pytest

import beeoffice.ppt_guard as guard


@pytest.fixture(autouse=True)
def _reset_cache():
    guard.reset_cache()
    yield
    guard.reset_cache()


def test_probe_success(monkeypatch):
    monkeypatch.setattr(
        guard.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0, stderr=b""),
    )
    assert guard.ppt_available(timeout=1) is True


def test_probe_nonzero_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        guard.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=5, stderr=b"fatal"),
    )
    assert guard.ppt_available(timeout=1) is False


def test_probe_timeout_is_unavailable(monkeypatch):
    def _timeout(*a, **k):
        raise guard.subprocess.TimeoutExpired("probe", 1)

    monkeypatch.setattr(guard.subprocess, "run", _timeout)
    assert guard.ppt_available(timeout=1) is False


def test_probe_result_is_cached(monkeypatch):
    monkeypatch.setattr(
        guard.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0, stderr=b""),
    )
    assert guard.ppt_available(timeout=1) is True

    monkeypatch.setattr(
        guard.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=9, stderr=b""),
    )
    assert guard.ppt_available(timeout=1) is True


def test_probe_command_source_uses_module(monkeypatch):
    monkeypatch.setattr(guard.sys, "frozen", False, raising=False)
    cmd = guard._probe_command()
    assert cmd[-3:] == ["-m", "beeoffice.main", guard.PROBE_FLAG]
