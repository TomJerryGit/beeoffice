# tests/unit/test_run_tests_isolated_gate.py
"""回归：隔离运行器必须把原生崩溃计入退出码，除非显式 --allow-crash。"""
import importlib.util
import sys
from pathlib import Path


def _load_runner():
    root = Path(__file__).resolve().parents[2]
    path = root / "tools" / "run_tests_isolated.py"
    spec = importlib.util.spec_from_file_location("_iso_runner", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_run_one(_path):
    counts = {key: 0 for key in ("passed", "failed", "error",
                                 "skipped", "xfailed", "xpassed")}
    counts["passed"] = 1
    return counts, "1 passed", True, 0.1, Path("fake.log")


def test_unexpected_crash_returns_nonzero(monkeypatch, capsys):
    runner = _load_runner()
    fake = runner.ROOT / "tests" / "unit" / "_fake_crash.py"
    monkeypatch.setattr(runner, "discover", lambda targets: [fake])
    monkeypatch.setattr(runner, "run_one", _fake_run_one)
    monkeypatch.setattr(sys, "argv", ["prog", "--quiet"])

    assert runner.main() == 1
    out = capsys.readouterr().out
    assert "UNEXPECTED" in out


def test_allowed_crash_returns_zero(monkeypatch, capsys):
    runner = _load_runner()
    fake = runner.ROOT / "tests" / "unit" / "_fake_crash.py"
    rel = fake.relative_to(runner.ROOT).as_posix()
    monkeypatch.setattr(runner, "discover", lambda targets: [fake])
    monkeypatch.setattr(runner, "run_one", _fake_run_one)
    monkeypatch.setattr(
        sys, "argv", ["prog", "--quiet", "--allow-crash", rel]
    )

    assert runner.main() == 0
    out = capsys.readouterr().out
    assert "ALLOWED" in out
