"""覆盖率门槛工具的行为测试。"""
import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "coverage_gate.py"


def _gate_namespace():
    return runpy.run_path(str(TOOL))


def _coverage_file(tmp_path, *, core_percent=100.0, total=70.0,
                   omit_first_core=False):
    ns = _gate_namespace()
    files = {}
    for index, name in enumerate(ns["CORE_MODULES"]):
        if omit_first_core and index == 0:
            continue
        files[name] = {
            "summary": {
                "percent_covered": core_percent,
                "missing_lines": 0 if core_percent >= 100.0 else 1,
            }
        }
    path = tmp_path / "coverage.json"
    path.write_text(
        json.dumps({"files": files, "totals": {"percent_covered": total}}),
        encoding="utf-8",
    )
    return path


def _run_gate(path):
    return subprocess.run(
        [sys.executable, str(TOOL), str(path)],
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_gate_passes_when_core_is_full_and_total_above_floor(tmp_path):
    proc = _run_gate(_coverage_file(tmp_path))
    assert proc.returncode == 0


def test_gate_fails_when_total_drops_below_floor(tmp_path):
    floor = _gate_namespace()["MIN_TOTAL_PERCENT"]
    proc = _run_gate(
        _coverage_file(tmp_path, total=floor - 1.0)
    )
    assert proc.returncode == 1


def test_gate_fails_when_core_module_missing(tmp_path):
    proc = _run_gate(_coverage_file(tmp_path, omit_first_core=True))
    assert proc.returncode == 1


@pytest.mark.parametrize("bad_total", [None, "not-a-number"])
def test_gate_fails_when_total_is_missing_or_invalid(tmp_path, bad_total):
    path = _coverage_file(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["totals"]["percent_covered"] = bad_total
    path.write_text(json.dumps(data), encoding="utf-8")
    proc = _run_gate(path)
    assert proc.returncode == 1
