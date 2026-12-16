# tests/unit/test_export_html_sanitize.py
"""DOC-01：蜜写 HTML 导出对正文净化、对标题转义。"""
from beeoffice.plugins.bee_export import export_to_html


def test_export_html_removes_script_and_events(tmp_path):
    out = tmp_path / "out.html"
    md = (
        "# 标题 <script>alert(1)</script>\n\n"
        '<img src="a.png" onerror="alert(2)">\n\n'
        "<script>steal()</script>\n\n正文"
    )

    assert export_to_html(md, str(out)) is True
    text = out.read_text(encoding="utf-8")

    assert "<script" not in text
    assert "onerror" not in text
    assert "steal()" not in text
    # 标题里的尖括号被转义，不会重新形成标签
    assert "&lt;script&gt;" in text
    assert "<style>" in text  # 模板自带的样式保留
    assert 'src="a.png"' in text
    assert "正文" in text
