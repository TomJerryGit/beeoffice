# tests/unit/test_beeshow_sanitize.py
"""DOC-01：蜜演 `_md_to_html` 在渲染前净化原始 HTML。"""
from beeoffice.plugins.beeshow_slide_mixin import SlideMixin


class _Host(SlideMixin):
    """只提供 `_md_to_html` 需要的最小宿主方法。"""

    def _process_dynamic_numbers(self, md):
        return md

    def _process_videos(self, md):
        return md

    def _process_morph_ids(self, md):
        return md

    def _apply_morph_ids_to_html(self, html):
        return html


def test_md_to_html_removes_script():
    out = _Host()._md_to_html(
        "# 标题\n\n<script>alert(1)</script>\n\n正文"
    )
    assert "<script" not in out
    assert "alert(1)" not in out
    assert "<h1>标题</h1>" in out
    assert "正文" in out


def test_md_to_html_removes_event_and_iframe():
    out = _Host()._md_to_html(
        '<img src="a.png" onerror="x">'
        '<iframe src="https://evil"></iframe>'
    )
    assert "onerror" not in out
    assert "<iframe" not in out
    assert '<img src="a.png">' in out


def test_md_to_html_keeps_legit_html():
    out = _Host()._md_to_html(
        '<video src="a.mp4" controls></video>'
        '<table><tr><td colspan="2">x</td></tr></table>'
    )
    assert '<video src="a.mp4" controls></video>' in out
    assert '<td colspan="2">x</td>' in out
