"""程序化 PDF 导出路径（beecmd 使用）不弹对话框、返回布尔值。"""

from pathlib import Path

import beeoffice.plugins.bee_export as bee_export
from beeoffice.plugins.beewrite_export_mixin import ExportMixin


class _DummyEditor:
    def get_page_settings(self):
        return None

    def get_rendered_content(self):
        return "正文"

    def _apply_page_settings_to_content(self, content, page_settings):
        return content


def test_export_pdf_with_path_returns_success(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        bee_export,
        "export_to_pdf",
        lambda content, path: calls.append((content, path)) or True,
    )
    out = tmp_path / "out.pdf"
    assert ExportMixin.export_pdf(_DummyEditor(), str(out)) is True
    assert calls == [("正文", str(out))]


def test_export_pdf_with_path_returns_false_on_backend_failure(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        bee_export, "export_to_pdf", lambda content, path: False
    )
    assert ExportMixin.export_pdf(_DummyEditor(), str(tmp_path / "x.pdf")) is False


def test_export_pdf_with_path_returns_false_on_exception(
    tmp_path, monkeypatch
):
    def boom(content, path):
        raise RuntimeError("weasyprint failed")

    monkeypatch.setattr(bee_export, "export_to_pdf", boom)
    assert ExportMixin.export_pdf(_DummyEditor(), str(tmp_path / "x.pdf")) is False
