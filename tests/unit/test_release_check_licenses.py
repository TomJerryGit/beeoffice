"""发布 ZIP 的许可文本与 PyMuPDF 边界检查。"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from release_check import check_zip  # noqa: E402


def _make_zip(tmp_path, names):
    path = tmp_path / "BeeOffice-v1.0.0-windows.zip"
    with zipfile.ZipFile(path, "w") as z:
        for name in names:
            z.writestr(name, "x")
    return path


BASE_NAMES = [
    "BeeOffice/BeeOffice.exe",
    "BeeOffice/LICENSE",
    "BeeOffice/THIRD_PARTY_NOTICES.md",
    "BeeOffice/licenses/LGPL-3.0.txt",
    "BeeOffice/licenses/GPL-3.0.txt",
    "BeeOffice/licenses/Qt-NOTICE.txt",
]


def test_check_zip_accepts_license_bundle(tmp_path):
    assert check_zip(_make_zip(tmp_path, BASE_NAMES)) == []


def test_check_zip_requires_license_bundle(tmp_path):
    errors = check_zip(_make_zip(tmp_path, ["BeeOffice/BeeOffice.exe"]))
    assert any("缺少许可文件" in e for e in errors)


def test_check_zip_rejects_pymupdf(tmp_path):
    path = _make_zip(
        tmp_path,
        BASE_NAMES + ["BeeOffice/_internal/fitz/__init__.py"],
    )
    errors = check_zip(path)
    assert any("PyMuPDF" in e for e in errors)
