# tests/unit/test_html_sanitize.py
"""DOC-01：蜜写/蜜演 HTML 白名单净化回归。"""
from beeoffice.plugins.html_sanitize import sanitize_html


def test_script_is_removed_with_content():
    out = sanitize_html("<h1>标题</h1><script>alert(1)</script><p>后文</p>")
    assert "<script" not in out
    assert "alert(1)" not in out
    assert "<h1>标题</h1>" in out
    assert "<p>后文</p>" in out


def test_event_handlers_are_removed():
    out = sanitize_html('<p onclick="x">hi</p><img src="a.png" onerror="x">')
    assert "onclick" not in out
    assert "onerror" not in out
    assert '<p>hi</p>' in out
    assert '<img src="a.png">' in out


def test_javascript_url_is_removed():
    out = sanitize_html('<a href="javascript:alert(1)">x</a>')
    assert "javascript" not in out.lower()
    assert "<a>x</a>" in out


def test_entity_encoded_javascript_url_is_removed():
    out = sanitize_html('<a href="&#106;avascript:alert(1)">x</a>')
    assert "javascript" not in out.lower()
    assert "<a>x</a>" in out


def test_iframe_is_removed_with_fallback():
    out = sanitize_html('<iframe src="x">fallback</iframe><p>after</p>')
    assert "iframe" not in out.lower()
    assert "fallback" not in out
    assert "<p>after</p>" in out


def test_style_and_svg_are_removed():
    out = sanitize_html(
        '<style>@import "x";</style><svg onload="x"><circle/></svg><p>ok</p>'
    )
    assert "<style" not in out
    assert "<svg" not in out
    assert "onload" not in out
    assert "<p>ok</p>" in out


def test_video_and_table_are_preserved():
    out = sanitize_html(
        '<video src="a.mp4" controls poster="p.png"></video>'
        '<table><tr><td colspan="2">x</td></tr></table>'
    )
    assert '<video src="a.mp4" controls poster="p.png"></video>' in out
    assert '<td colspan="2">x</td>' in out


def test_data_attributes_and_style_are_preserved():
    out = sanitize_html(
        '<div data-morph-id="x" data-to="100" style="color:red">t</div>'
    )
    assert 'data-morph-id="x"' in out
    assert 'data-to="100"' in out
    assert 'style="color:red"' in out


def test_svg_data_image_is_rejected_but_png_is_allowed():
    assert 'src=' not in sanitize_html(
        '<img src="data:image/svg+xml;base64,PHN2Zz4=">'
    )
    assert 'src="data:image/png;base64,AAA="' in sanitize_html(
        '<img src="data:image/png;base64,AAA=">'
    )


def test_unknown_tags_keep_text_children():
    out = sanitize_html("<custom>保留文字</custom>")
    assert "保留文字" in out
    assert "<custom" not in out


def test_unclosed_tags_are_closed():
    out = sanitize_html("<p>unclosed <b>bold")
    assert out.endswith("</b></p>")


def test_void_drop_tags_do_not_swallow_following_content():
    out = sanitize_html('<meta charset="utf-8"><link rel="x"><p>after</p>')
    assert "<p>after</p>" in out
