# beeoffice/plugins/html_sanitize.py
"""
文档渲染用的 HTML 白名单净化（DOC-01）。

背景
----
蜜写/蜜演把 Markdown 里的原始 HTML 直接交给 `setHtml()`。蜜演预览跑在
QtWebEngine 里（页面还主动注入内联 `<script>`），因此文档作者写的
`<script>`、`onerror=`、`javascript:` 会真的执行；导出 HTML 后转发给
别人，也会在浏览器里执行。

本模块用标准库 `HTMLParser` 做**白名单重建**，而不是正则替换：

* 只保留白名单标签与属性；
* 删除 `script/style/iframe/object/embed/svg/math/...` 及其中内容；
* 删除所有 `on*`、`srcdoc`、`formaction`；
* `javascript:` / `vbscript:` / `data:text/html` / `data:image/svg+xml` 等
  URL 直接丢弃；
* 保留正文、表格、图片、音视频、`data-*`（动态数字/形变标记需要）、
  内联 `style` 和 `class`。

它不是完整的 HTML 消毒器（不处理 CSS 沙箱、浏览器 0day），但能消掉
“文档内脚本执行”这条主路径。**不依赖 Qt**，可单独测试。
"""
import html
from html.parser import HTMLParser


#: 允许的标签（未列出的标签只丢标签、保留子节点）
ALLOWED_TAGS = {
    "a", "abbr", "address", "article", "aside", "audio", "b", "bdi", "bdo",
    "blockquote", "br", "caption", "center", "cite", "code", "col", "colgroup",
    "dd", "del", "details", "div", "dl", "dt", "em", "figcaption", "figure",
    "font", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "i",
    "img", "ins", "kbd", "li", "main", "mark", "nav", "ol", "p", "picture",
    "pre", "q", "rp", "rt", "ruby", "s", "samp", "section", "small", "source",
    "span", "strong", "sub", "summary", "sup", "table", "tbody", "td", "tfoot",
    "th", "thead", "time", "tr", "u", "ul", "var", "video", "wbr",
}

#: 连同内容一起删除的标签（脚本/样式/嵌入对象/可执行容器）
DROP_WITH_CONTENT = {
    "applet", "base", "embed", "frame", "frameset", "head", "iframe", "link",
    "math", "meta", "noscript", "object", "script", "style", "svg", "template",
    "title",
}

#: void 元素：不进入嵌套栈
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
             "link", "meta", "source", "track", "wbr"}

#: 所有允许标签都可用的属性
GLOBAL_ATTRS = {"class", "id", "style", "title", "dir", "lang", "role"}

#: 标签专属属性
TAG_ATTRS = {
    "a": {"href", "name", "target", "rel"},
    "img": {"src", "alt", "width", "height", "border"},
    "video": {"src", "poster", "controls", "autoplay", "loop", "muted",
              "width", "height", "preload", "playsinline"},
    "audio": {"src", "controls", "autoplay", "loop", "muted", "preload"},
    "source": {"src", "type", "media"},
    "table": {"border", "cellpadding", "cellspacing", "width", "height",
              "align", "bgcolor", "summary"},
    "td": {"colspan", "rowspan", "align", "valign", "scope", "width",
           "height", "bgcolor", "nowrap"},
    "th": {"colspan", "rowspan", "align", "valign", "scope", "width",
           "height", "bgcolor", "nowrap"},
    "tr": {"align", "valign", "bgcolor"},
    "col": {"span", "width", "align"},
    "colgroup": {"span", "width", "align"},
    "ol": {"start", "type", "reversed"},
    "li": {"value", "type"},
    "font": {"color", "face", "size"},
    "blockquote": {"cite"},
    "q": {"cite"},
    "time": {"datetime"},
    "del": {"cite", "datetime"},
    "ins": {"cite", "datetime"},
    "details": {"open"},
    "hr": {"size", "width", "color", "noshade"},
}

#: 布尔属性：有值/无值都输出成裸属性
BOOL_ATTRS = {"controls", "autoplay", "loop", "muted", "preload", "playsinline",
              "reversed", "open", "nowrap", "noshade"}

#: 需要做 URL 检查的属性
URL_ATTRS = {"href", "src", "poster", "cite"}

#: 允许的 data:image 子类型（不允许 svg+xml，避免脚本型 SVG）
_DATA_IMAGE_PREFIXES = (
    "data:image/png;", "data:image/jpeg;", "data:image/jpg;",
    "data:image/gif;", "data:image/webp;", "data:image/bmp;",
    "data:image/png,", "data:image/jpeg,", "data:image/gif,",
    "data:image/webp,", "data:image/bmp,",
)


def _safe_url(value: str, attr: str):
    """过滤 URL 属性；不安全返回 None。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    # 去掉控制字符与空白后再看 scheme，避免 "java\tscript:"
    compact = "".join(text.split()).lower()
    if compact.startswith(("javascript:", "vbscript:", "file:")):
        return None
    if compact.startswith("data:"):
        if attr in ("href", "cite"):
            return None
        if not compact.startswith(_DATA_IMAGE_PREFIXES):
            return None
    return text


def _safe_style(value: str):
    """CSS 里不允许表达式/脚本式 URL。"""
    if value is None:
        return None
    text = str(value)
    low = text.lower().replace("\\", "")
    if any(bad in low for bad in (
        "expression(", "javascript:", "vbscript:", "-moz-binding",
        "behavior:",
    )):
        return None
    return text


def _clean_attrs(tag: str, attrs):
    allowed = TAG_ATTRS.get(tag, set())
    out = []
    for raw_name, raw_value in attrs:
        name = str(raw_name or "").lower()
        if not name or name.startswith("on"):
            continue
        if name in {
            "srcdoc", "formaction", "action", "background", "srcset",
            "usemap", "http-equiv", "charset",
        }:
            continue
        if (name not in GLOBAL_ATTRS
                and name not in allowed
                and not name.startswith("data-")):
            continue

        value = raw_value
        if name in URL_ATTRS:
            value = _safe_url(value, name)
            if value is None:
                continue
        elif name == "style":
            value = _safe_style(value)
            if value is None:
                continue
        elif value is None and name not in BOOL_ATTRS:
            continue

        if value is None:
            out.append(name)
        else:
            out.append(f'{name}="{html.escape(str(value), quote=True)}"')
    return "".join(" " + item for item in out)


class _Sanitizer(HTMLParser):
    """白名单重建器。"""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts = []
        self.stack = []
        self.drop_tag = None
        self.drop_depth = 0

    # ---------- 内部 ----------
    def _emit_start(self, tag: str, attrs):
        self.parts.append(f"<{tag}{_clean_attrs(tag, attrs)}>")
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    # ---------- HTMLParser 回调 ----------
    def handle_starttag(self, tag, attrs):
        tag = (tag or "").lower()
        if self.drop_tag:
            if tag == self.drop_tag:
                self.drop_depth += 1
            return
        if tag in DROP_WITH_CONTENT:
            if tag in VOID_TAGS:
                return
            self.drop_tag = tag
            self.drop_depth = 1
            return
        if tag not in ALLOWED_TAGS:
            # 未知标签：丢标签、保留子节点（例如 <custom>文本</custom>）
            return
        self._emit_start(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        tag = (tag or "").lower()
        if self.drop_tag:
            return
        if tag in DROP_WITH_CONTENT or tag not in ALLOWED_TAGS:
            return
        self.parts.append(f"<{tag}{_clean_attrs(tag, attrs)}>")
    def handle_endtag(self, tag):
        tag = (tag or "").lower()
        if self.drop_tag:
            if tag == self.drop_tag:
                self.drop_depth -= 1
                if self.drop_depth <= 0:
                    self.drop_tag = None
                    self.drop_depth = 0
            return
        if tag in VOID_TAGS or tag not in ALLOWED_TAGS:
            return
        if tag not in self.stack:
            return
        # 关闭到匹配标签为止；同时补上被省略的闭合标签
        while self.stack:
            top = self.stack.pop()
            self.parts.append(f"</{top}>")
            if top == tag:
                break

    def handle_data(self, data):
        if self.drop_tag or not data:
            return
        self.parts.append(html.escape(data, quote=False))

    def handle_entityref(self, name):
        if not self.drop_tag:
            self.parts.append(f"&{name};")

    def handle_charref(self, name):
        if not self.drop_tag:
            self.parts.append(f"&#{name};")

    def handle_comment(self, data):
        return

    def handle_decl(self, decl):
        return

    def handle_pi(self, data):
        return

    def close(self):
        super().close()
        while self.stack:
            self.parts.append(f"</{self.stack.pop()}>")


def sanitize_html(fragment: str) -> str:
    """
    净化一段 HTML 片段，返回白名单重建后的结果。

    解析失败时**失败关闭**：把原文按纯文本转义，宁可显示源码也不执行。
    """
    if not fragment:
        return fragment or ""
    parser = _Sanitizer()
    try:
        parser.feed(str(fragment))
        parser.close()
        return "".join(parser.parts)
    except Exception:
        return html.escape(str(fragment), quote=False)
