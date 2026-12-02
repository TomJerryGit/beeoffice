# tests/unit/test_beewrite_preview_sanitize.py
"""DOC-01：蜜写预览在 QTextEdit.setHtml 前净化原始 HTML。"""
from beeoffice.plugins.beewrite import BeeWriteEditor


class _Preview:
    def __init__(self):
        self.html = ""

    def setHtml(self, html):
        self.html = html

    def setPlainText(self, text):
        self.html = text


class _BindingEngine:
    def render(self, md):
        return md, {}


class _Editor:
    def __init__(self, md):
        self._md = md
        self.preview = _Preview()
        self.binding_engine = _BindingEngine()

    def content(self):
        return self._md


def test_preview_removes_script_and_event_handlers():
    editor = _Editor(
        "# 标题\n\n<script>alert(1)</script>\n\n"
        '<img src="a.png" onerror="alert(2)">'
    )

    BeeWriteEditor._refresh_preview(editor)

    assert "<script" not in editor.preview.html
    assert "onerror" not in editor.preview.html
    assert "<h1" in editor.preview.html and "标题" in editor.preview.html
    assert '<img src="a.png">' in editor.preview.html
