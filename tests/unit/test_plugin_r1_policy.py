"""R1 插件安装止血：默认禁止未签名安装。"""

import pytest

from beeoffice import plugin_trust
from beeoffice.plugin_trust import (
    ALLOW_UNSIGNED_ENV,
    unsigned_install_allowed,
    unsigned_install_hint,
)


def test_unsigned_install_defaults_false(monkeypatch):
    monkeypatch.delenv(ALLOW_UNSIGNED_ENV, raising=False)
    assert unsigned_install_allowed() is False


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_unsigned_install_explicit_opt_in(monkeypatch, value):
    monkeypatch.setenv(ALLOW_UNSIGNED_ENV, value)
    assert unsigned_install_allowed() is True


@pytest.mark.parametrize("value", ["", "0", "false", "no", "please"])
def test_unsigned_install_other_values_stay_blocked(monkeypatch, value):
    monkeypatch.setenv(ALLOW_UNSIGNED_ENV, value)
    assert unsigned_install_allowed() is False


def test_hint_mentions_escape_hatch():
    hint = unsigned_install_hint()
    assert plugin_trust.ALLOW_UNSIGNED_ENV in hint
    assert "未签名" in hint


def test_zip_install_checks_gate_before_file_dialog(qapp, monkeypatch):
    from beeoffice.plugins import plugin_market as market

    dialog = market.PluginMarketDialog(None)
    monkeypatch.setattr(
        market.PluginMarketDialog,
        "_guard_unsigned_install",
        lambda self: False,
    )
    opened = []
    monkeypatch.setattr(
        market.QFileDialog,
        "getOpenFileName",
        lambda *a, **k: opened.append(1) or ("", ""),
    )
    dialog._install_from_zip()
    assert opened == []
