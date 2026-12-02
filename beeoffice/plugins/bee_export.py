# beeoffice/plugins/bee_export.py
"""
蜜写导出模块：Markdown → HTML / DOCX / PDF / 目录 / 对比 / GIF
以及 DOCX → Markdown 的导入功能

依赖（可选）：
  - markdown      Markdown 渲染
  - python-docx   DOCX 读写
  - beautifulsoup4 HTML 解析
  - Pillow        GIF 生成
  - WeasyPrint    PDF 导出（可选）

v5.0.2 图片导入修复：
  - import_from_docx 现在会提取 DOCX 内嵌图片
    - 支持 DrawingML（现代 Word）：<w:drawing>/<a:blip r:embed="rIdX"/>
    - 支持 VML（旧版 Word）：<w:pict>/<v:imagedata r:id="rIdX"/>
    - 图片导出到 <docx同名>_media/ 目录
    - Markdown 使用相对路径引用
  - 新增 _extract_para_images 辅助函数

v5.0.2 增强（本次）：
  - import_from_docx 新增：
    - 表格单元格图片提取（遍历 doc.tables）
    - 页眉/页脚图片提取（遍历 section.header/footer）
  - _extract_para_images 增强：
    - 添加详细调试日志（logging.debug）
    - 记录每个图片的 rId、扩展名、保存路径、文件大小
  - 新增 _iter_table_paragraphs 遍历表格单元格段落
  - 新增 _iter_header_footer_paragraphs 遍历页眉页脚段落
"""

import re
import os
import io
import logging
import difflib
from html import escape as _html_escape
from pathlib import Path
from beeoffice.i18n import tr
from beeoffice.plugins.html_sanitize import sanitize_html

SECTION_BREAK_MARKER = "〖BEEOFFICE_SECTION_BREAK〗"
TOC_MARKER = "〖BEEOFFICE_TOC〗"

# ==================== 可选依赖导入 ====================
try:
    import markdown
    HAS_MARKDOWN = True
except ImportError:
    HAS_MARKDOWN = False

try:
    from docx import Document
    from docx.shared import Pt, RGBColor, Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    HAS_DOCX = True
except ImportError:
    HAS_DOCX = False

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


# ==================== 常量 ====================
DOCX_DEFAULT_STYLE = "Normal"

# XML 命名空间（DOCX 图片解析使用）
_NS_DRAWINGML = (
    "http://schemas.openxmlformats.org/drawingml/2006/main"
)
_NS_RELATIONSHIPS = (
    "http://schemas.openxmlformats.org/officeDocument/"
    "2006/relationships"
)
_NS_VML = "urn:schemas-microsoft-com:vml"
_NS_WORD = (
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
)

# 支持的图片扩展名
_SUPPORTED_IMAGE_EXTS = {
    'png', 'jpg', 'jpeg', 'gif', 'bmp', 'webp', 'emf', 'wmf', 'tiff'
}


# ==================== Markdown 渲染辅助 ====================
def _md_to_html(md_text):
    """Markdown 转 HTML 片段（含表格、代码块扩展）"""
    if not HAS_MARKDOWN:
        # 没有 markdown 库时，简单转义包裹
        escaped = (md_text.replace("&", "&amp;")
                          .replace("<", "&lt;")
                          .replace(">", "&gt;"))
        return f"<pre>{escaped}</pre>"
    return markdown.markdown(
        md_text,
        extensions=[
            'tables',
            'fenced_code',
            'codehilite',
            'toc',
            'nl2br',
            'sane_lists',
        ]
    )


def _md_to_html_full(md_text, title="BeeOffice 文档"):
    """Markdown 转完整 HTML 文档"""
    # DOC-01：导出 HTML/PDF 前对正文做白名单净化；标题单独转义。
    body = sanitize_html(_md_to_html(md_text))
    safe_title = _html_escape(str(title), quote=False)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{safe_title}</title>
<style>
    body {{
        font-family: -apple-system, "Segoe UI", "微软雅黑", sans-serif;
        max-width: 900px;
        margin: 0 auto;
        padding: 40px 20px;
        line-height: 1.8;
        color: #333;
    }}
    h1, h2, h3, h4, h5, h6 {{
        color: #E65100;
        margin-top: 1.5em;
        margin-bottom: 0.5em;
    }}
    h1 {{ border-bottom: 2px solid #FFB300; padding-bottom: 8px; }}
    h2 {{ border-bottom: 1px solid #FFE0B2; padding-bottom: 6px; }}
    pre {{
        background: #F5F5F5;
        padding: 12px 16px;
        border-radius: 6px;
        overflow-x: auto;
        border-left: 4px solid #FFB300;
    }}
    code {{
        background: #F5F5F5;
        padding: 2px 6px;
        border-radius: 3px;
        font-family: Consolas, Monaco, monospace;
        color: #D32F2F;
    }}
    table {{
        border-collapse: collapse;
        margin: 16px 0;
        width: 100%;
    }}
    th, td {{
        border: 1px solid #DDD;
        padding: 8px 12px;
        text-align: left;
    }}
    th {{ background: #FFF3E0; color: #E65100; font-weight: bold; }}
    tr:nth-child(even) {{ background: #FAFAFA; }}
    blockquote {{
        border-left: 4px solid #FFB300;
        padding-left: 16px;
        color: #666;
        font-style: italic;
        margin: 16px 0;
    }}
    img {{ max-width: 100%; height: auto; }}
    hr {{
        border: none;
        border-top: 1px solid #DDD;
        margin: 24px 0;
    }}
</style>
</head>
<body>
{body}
</body>
</html>"""


# ==================== 导出 Markdown ====================
def export_to_md(content):
    """
    Markdown 导出（本质是规范化处理）
    :param content: Markdown 文本
    :return: 规范化的 Markdown 文本
    """
    if content is None:
        return ""
    # 统一换行符
    text = content.replace("\r\n", "\n").replace("\r", "\n")
    # 去除文件末尾多余空白
    text = text.rstrip() + "\n"
    return text


# ==================== 导出 HTML ====================
def export_to_html(content, output_path):
    """
    Markdown 导出为 HTML 文件
    :param content: Markdown 文本
    :param output_path: 输出路径
    :return: 是否成功
    """
    try:
        # 提取标题
        title = "BeeOffice 文档"
        for line in content.split("\n"):
            m = re.match(r"^#\s+(.+)", line.strip())
            if m:
                title = m.group(1).strip()
                break

        html = _md_to_html_full(content, title)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html)
        return True
    except Exception as e:
        logging.error(f"HTML 导出失败: {e}")
        return False


# ==================== 导出 DOCX ====================
def export_to_docx(content, output_path):
    """
    Markdown 导出为 DOCX 文件
    :param content: Markdown 文本
    :param output_path: 输出路径
    :return: 是否成功
    """
    if not HAS_DOCX:
        logging.error("python-docx 未安装，无法导出 DOCX")
        return False

    try:
        # 用 HTML 中间层解析
        if HAS_BS4 and HAS_MARKDOWN:
            html = _md_to_html(content)
            soup = BeautifulSoup(html, "html.parser")
            doc = Document()
            _write_html_to_docx(soup, doc, docx_path=output_path)
        else:
            # 无中间层时，逐行处理
            doc = Document()
            _write_plain_to_docx(content, doc)

        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        doc.save(output_path)
        return True
    except Exception as e:
        logging.error(f"DOCX 导出失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def _resolve_image_path(src, docx_path=None):
    """
    把 HTML 里 <img src="..."> 解析成本地可读路径。

    候选顺序：绝对路径 → 当前工作目录 → 导出文件所在目录 → 用户主目录 → 原样。
    对应蜜写把图片存到 `<文档目录>/media/` 或 `<文档名>_media/` 的约定。
    """
    if not src:
        return None
    src = src.strip()
    if src.startswith("file:///"):
        src = src[8:]
    p = Path(src)
    candidates = [p] if p.is_absolute() else [
        Path.cwd() / p,
        (Path(docx_path).parent / p) if docx_path else None,
        Path.home() / p,
        p,
    ]
    for c in candidates:
        if c is None:
            continue
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def _add_image_to_paragraph(paragraph, src, docx_path=None,
                            max_width_inch=6.0):
    """
    把一张图片写入段落。

    约定（与导入侧一致）：找不到图片时插入 `[图片缺失: src]` 占位文字，
    不静默丢弃——原实现直接跳过，用户导出后才发现图没了。
    """
    path = _resolve_image_path(src, docx_path)
    if path is None:
        paragraph.add_run(f"[图片缺失: {src}]")
        logging.warning(tr("auto.bee_export.acc2c78e", "导出 DOCX：图片不存在 {src}").format(src=src))
        return False
    try:
        run = paragraph.add_run()
        run.add_picture(str(path), width=Inches(max_width_inch))
        return True
    except Exception as e:
        logging.warning(tr("auto.bee_export.190d98ef", "导出 DOCX：插入图片失败 {src}: {e}").format(src=src, e=e))
        paragraph.add_run(f"[图片缺失: {src}]")
        return False


def _write_html_to_docx(soup, doc, docx_path=None):
    """将 BeautifulSoup 树写入 docx 文档"""
    for element in soup.children:
        _write_element(element, doc, docx_path=docx_path)


def _write_element(element, doc, parent_para=None, docx_path=None):
    """递归写入单个 HTML 元素到 docx"""
    from bs4 import NavigableString, Tag

    if isinstance(element, NavigableString):
        text = str(element)
        if text.strip() and parent_para is not None:
            parent_para.add_run(text)
        return

    if not isinstance(element, Tag):
        return

    tag = element.name.lower()

    # 标题
    if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        level = int(tag[1])
        text = element.get_text().strip()
        if text:
            doc.add_heading(text, level=level)
        return

    # 段落（含"只有图片"的段落——Markdown 的 ![alt](path) 会渲染成这种）
    if tag == "p":
        has_img = element.find("img") is not None
        text = element.get_text().strip()
        if text or has_img:
            p = doc.add_paragraph()
            _write_inline(element, p, docx_path=docx_path)
            # 与蜜写富文本导出保持一致：纯图片段落居中 + 段前段后 12pt
            if has_img and not text:
                from docx.enum.text import WD_ALIGN_PARAGRAPH
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_before = Pt(12)
                p.paragraph_format.space_after = Pt(12)
        return

    # 列表
    if tag in ("ul", "ol"):
        for li in element.find_all("li", recursive=False):
            text = li.get_text().strip()
            style = "List Number" if tag == "ol" else "List Bullet"
            try:
                p = doc.add_paragraph(style=style)
                p.add_run(text)
            except Exception:
                p = doc.add_paragraph(f"• {text}" if tag == "ul"
                                     else f"1. {text}")
        return

    # 表格
    if tag == "table":
        _write_table(element, doc)
        return

    # 代码块
    if tag == "pre":
        code_text = element.get_text()
        p = doc.add_paragraph()
        run = p.add_run(code_text)
        run.font.name = "Consolas"
        run.font.size = Pt(10)
        return

    # 引用
    if tag == "blockquote":
        text = element.get_text().strip()
        p = doc.add_paragraph()
        run = p.add_run(text)
        run.italic = True
        run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
        return

    # 分割线
    if tag == "hr":
        doc.add_paragraph("─" * 40)
        return

    # 独立图片（不包在段落里）
    if tag == "img":
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(12)
        p.paragraph_format.space_after = Pt(12)
        _add_image_to_paragraph(p, element.get("src", ""), docx_path)
        return

    # 容器类标签：递归
    if tag in ("div", "section", "article", "body", "html"):
        for child in element.children:
            _write_element(child, doc, docx_path=docx_path)
        return

    # 其他：把文本抽出来
    text = element.get_text().strip()
    if text:
        doc.add_paragraph(text)


def _write_inline(element, paragraph, docx_path=None):
    """将元素的内联内容写入段落（保留加粗、斜体、图片）"""
    from bs4 import NavigableString, Tag

    for child in element.children:
        if isinstance(child, NavigableString):
            paragraph.add_run(str(child))
        elif isinstance(child, Tag):
            tag = child.name.lower()
            # 图片没有文本，必须在下面的空文本判断之前处理
            if tag == "img":
                _add_image_to_paragraph(
                    paragraph, child.get("src", ""), docx_path
                )
                continue
            text = child.get_text()
            if not text:
                continue
            run = paragraph.add_run(text)
            if tag in ("strong", "b"):
                run.bold = True
            elif tag in ("em", "i"):
                run.italic = True
            elif tag == "code":
                run.font.name = "Consolas"
                run.font.color.rgb = RGBColor(0xD3, 0x2F, 0x2F)
            elif tag == "a":
                run.font.color.rgb = RGBColor(0x15, 0x65, 0xC0)
                run.font.underline = True


def _write_table(table_tag, doc):
    """将 HTML 表格写入 docx"""
    from bs4 import Tag

    rows = table_tag.find_all("tr")
    if not rows:
        return

    # 计算列数
    n_cols = 0
    for tr in rows:
        cells = tr.find_all(["td", "th"])
        n_cols = max(n_cols, len(cells))
    if n_cols == 0:
        return

    doc_table = doc.add_table(rows=len(rows), cols=n_cols)
    doc_table.style = "Table Grid"

    for r, tr in enumerate(rows):
        cells = tr.find_all(["td", "th"])
        for c, cell in enumerate(cells):
            if c >= n_cols:
                break
            text = cell.get_text().strip()
            docx_cell = doc_table.cell(r, c)
            docx_cell.text = text
            # 表头加粗
            if cell.name == "th" or r == 0:
                for para in docx_cell.paragraphs:
                    for run in para.runs:
                        run.bold = True


def _write_plain_to_docx(content, doc):
    """无 BeautifulSoup 时的简化写入"""
    lines = content.split("\n")
    in_code = False
    code_buffer = []

    for line in lines:
        # 代码块
        if line.strip().startswith("```"):
            if in_code:
                # 结束代码块
                p = doc.add_paragraph()
                run = p.add_run("\n".join(code_buffer))
                run.font.name = "Consolas"
                run.font.size = Pt(10)
                code_buffer = []
                in_code = False
            else:
                in_code = True
            continue

        if in_code:
            code_buffer.append(line)
            continue

        # 标题
        m = re.match(r"^(#{1,6})\s+(.+)", line)
        if m:
            level = len(m.group(1))
            doc.add_heading(m.group(2).strip(), level=level)
            continue

        # 普通段落
        if line.strip():
            p = doc.add_paragraph()
            _write_inline_md(line, p)


def _write_inline_md(text, paragraph):
    """简化版的 Markdown 内联格式写入"""
    # 处理 **bold** 和 *italic*
    parts = re.split(r"(\*\*.*?\*\*|\*[^*]+\*)", text)
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("*") and part.endswith("*"):
            run = paragraph.add_run(part[1:-1])
            run.italic = True
        else:
            paragraph.add_run(part)


# ==================== 导出 PDF ====================
def export_to_pdf(content, output_path):
    """
    Markdown 导出为 PDF
    优先使用 WeasyPrint，失败时返回 False
    :param content: Markdown 文本
    :param output_path: 输出路径
    :return: 是否成功
    """
    try:
        from weasyprint import HTML
    except ImportError:
        logging.warning(tr("auto.bee_export.4a56e516", "WeasyPrint 未安装，无法导出 PDF"))
        return False

    try:
        html = _md_to_html_full(content, "BeeOffice PDF")
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        HTML(string=html).write_pdf(output_path)
        return True
    except Exception as e:
        logging.error(f"PDF 导出失败: {e}")
        return False


# ==================== DOCX → Markdown ====================
def read_docx_footer_images_by_section(docx_path, outdir=None):
    """按节提取页脚图片，返回 [[path,...], ...]。"""
    if not HAS_DOCX:
        return []
    try:
        import re as _re
        doc = Document(docx_path)
        docx_p = Path(docx_path).resolve()
        media_dir = Path(outdir) if outdir else docx_p.parent / (docx_p.stem + "_media_hf")
        media_dir.mkdir(parents=True, exist_ok=True)
        counter = [0]
        result = []
        for section in doc.sections:
            paths = []
            for container in (section.footer, getattr(section, "first_page_footer", None), getattr(section, "even_page_footer", None)):
                if container is None:
                    continue
                try:
                    for para in container.paragraphs:
                        for md in _extract_para_images(para, doc, media_dir, counter, docx_p):
                            m = _re.search(r"!\[[^\]]*\]\(([^)]+)\)", md)
                            if m:
                                raw = Path(m.group(1))
                                for cand in (raw, docx_p.parent / raw, media_dir / raw.name):
                                    if cand.is_file():
                                        paths.append(str(cand.resolve())); break
                except Exception:
                    continue
            result.append(paths)
        return result
    except Exception as e:
        logging.error(f"按节提取页脚图片失败: {e}")
        return []


def read_docx_header_footer_images_by_section(docx_path, outdir=None):
    """按节提取页眉/页脚图片，返回 [[path,...], ...]。"""
    if not HAS_DOCX:
        return []
    try:
        import re as _re
        doc = Document(docx_path)
        docx_p = Path(docx_path).resolve()
        media_dir = Path(outdir) if outdir else docx_p.parent / (docx_p.stem + "_media_hf")
        media_dir.mkdir(parents=True, exist_ok=True)
        counter = [0]
        result = []
        for section in doc.sections:
            paths = []
            for container in (section.header, section.footer,
                              getattr(section, "first_page_header", None),
                              getattr(section, "first_page_footer", None),
                              getattr(section, "even_page_header", None),
                              getattr(section, "even_page_footer", None)):
                if container is None:
                    continue
                try:
                    for para in container.paragraphs:
                        for md in _extract_para_images(para, doc, media_dir, counter, docx_p):
                            m = _re.search(r"!\[[^\]]*\]\(([^)]+)\)", md)
                            if m:
                                raw = Path(m.group(1))
                                for cand in (raw, docx_p.parent / raw, media_dir / raw.name):
                                    if cand.is_file():
                                        paths.append(str(cand.resolve())); break
                except Exception:
                    continue
            result.append(paths)
        return result
    except Exception as e:
        logging.error(f"按节提取页眉页脚图片失败: {e}")
        return []


def read_docx_header_footer_images(docx_path, outdir=None):
    """提取页眉/页脚图片，返回文件路径列表。"""
    if not HAS_DOCX:
        return []
    try:
        import re as _re
        doc = Document(docx_path)
        docx_p = Path(docx_path).resolve()
        media_dir = Path(outdir) if outdir else docx_p.parent / (docx_p.stem + "_media_hf")
        media_dir.mkdir(parents=True, exist_ok=True)
        counter = [0]
        paths = []
        for section in doc.sections:
            for container in (section.header, section.footer,
                              getattr(section, "first_page_header", None),
                              getattr(section, "first_page_footer", None),
                              getattr(section, "even_page_header", None),
                              getattr(section, "even_page_footer", None)):
                if container is None:
                    continue
                try:
                    for para in container.paragraphs:
                        for md in _extract_para_images(para, doc, media_dir, counter, docx_p):
                            m = _re.search(r"!\[[^\]]*\]\(([^)]+)\)", md)
                            if m:
                                raw = Path(m.group(1))
                                candidates = [raw, docx_p.parent / raw, media_dir / raw.name]
                                for cand in candidates:
                                    if cand.is_file():
                                        paths.append(str(cand.resolve()))
                                        break
                except Exception:
                    continue
        return paths
    except Exception as e:
        logging.error(f"提取页眉页脚图片失败: {e}")
        return []


def read_docx_header_footer(docx_path):
    """读取 DOCX 首页/奇偶页/普通页眉页脚，返回编辑器配置字典。"""
    if not HAS_DOCX:
        return {}
    try:
        doc = Document(docx_path)
        section = doc.sections[0]

        def text_of(container):
            if container is None:
                return ""
            return "\n".join(
                p.text.strip() for p in container.paragraphs if p.text.strip()
            )

        meta = {
            "header": text_of(section.header),
            "footer": text_of(section.footer),
            "different_first_page": bool(
                getattr(section, "different_first_page_header_footer", False)
            ),
            "header_first": text_of(getattr(section, "first_page_header", None)),
            "header_even": "",
            "footer_even": "",
            "odd_even_pages": False,
        }
        try:
            if doc.settings.odd_and_even_pages_header_footer:
                meta["odd_even_pages"] = True
                meta["header_even"] = text_of(section.even_page_header)
                meta["footer_even"] = text_of(section.even_page_footer)
        except Exception:
            pass
        return meta
    except Exception as e:
        logging.error(f"读取 DOCX 页眉页脚失败: {e}")
        return {}


def _section_settings_from_obj(sec):
    orientation = "landscape" if float(sec.page_width.mm) > float(sec.page_height.mm) else "portrait"
    width = float(sec.page_width.mm); height = float(sec.page_height.mm)
    paper = "A4"
    for name, (pw, ph) in {"A4": (210, 297), "A3": (297, 420), "A5": (148, 210),
                           "Letter": (215.9, 279.4), "Legal": (215.9, 355.6)}.items():
        if (abs(width - pw) < 2 and abs(height - ph) < 2) or (abs(width - ph) < 2 and abs(height - pw) < 2):
            paper = name; break
    cols = 1; line_numbers = False; border = False; border_color = "#000000"; border_width = 4
    try:
        from docx.oxml.ns import qn
        sectPr = sec._sectPr
        cols_el = sectPr.find(qn("w:cols"))
        if cols_el is not None:
            cols = int(cols_el.get(qn("w:num")) or 1)
        line_numbers = sectPr.find(qn("w:lnNumType")) is not None
        pgb = sectPr.find(qn("w:pgBorders"))
        if pgb is not None:
            top = pgb.find(qn("w:top"))
            if top is not None:
                border = top.get(qn("w:val")) not in (None, "nil", "none")
                if top.get(qn("w:color")):
                    border_color = "#" + top.get(qn("w:color"))
                if top.get(qn("w:sz")):
                    border_width = max(1, int(top.get(qn("w:sz"))) // 2)
    except Exception:
        pass
    def _text(container):
        if container is None:
            return ""
        try:
            return "\n".join(p.text.strip() for p in container.paragraphs if p.text.strip())
        except Exception:
            return ""

    header = _text(getattr(sec, "header", None))
    footer = _text(getattr(sec, "footer", None))
    different_first = bool(getattr(sec, "different_first_page_header_footer", False))
    header_first = _text(getattr(sec, "first_page_header", None)) if different_first else ""
    return {
        "paper": paper, "orientation": orientation,
        "margin_top": float(sec.top_margin.mm) if sec.top_margin else 25.4,
        "margin_bottom": float(sec.bottom_margin.mm) if sec.bottom_margin else 25.4,
        "margin_left": float(sec.left_margin.mm) if sec.left_margin else 31.7,
        "margin_right": float(sec.right_margin.mm) if sec.right_margin else 31.7,
        "columns": max(1, min(4, cols)), "line_numbers": bool(line_numbers),
        "page_border": bool(border), "page_border_color": border_color,
        "page_border_width": border_width,
        "header": header, "footer": footer,
        "different_first_page": different_first, "header_first": header_first,
    }


def read_docx_sections(docx_path):
    """返回各节设置及节结束段落索引（用于导入还原）。"""
    if not HAS_DOCX:
        return []
    try:
        doc = Document(docx_path)
        boundaries = []
        for idx, para in enumerate(doc.paragraphs):
            pPr = para._p.pPr
            if pPr is not None and pPr.sectPr is not None:
                boundaries.append(idx)
        result = []
        for i, sec in enumerate(doc.sections):
            result.append({
                "settings": _section_settings_from_obj(sec),
                "paragraph_index": boundaries[i] if i < len(boundaries) else None,
            })
        return result
    except Exception as e:
        logging.error(f"读取 DOCX 节失败: {e}")
        return []


def read_docx_page_settings(docx_path):
    """读取 DOCX 页面/分栏/行号设置，返回编辑器 page_settings 片段。"""
    if not HAS_DOCX:
        return {}
    try:
        doc = Document(docx_path)
        sec = doc.sections[0]
        width = float(sec.page_width.mm) if sec.page_width else 210.0
        height = float(sec.page_height.mm) if sec.page_height else 297.0
        orientation = "landscape" if width > height else "portrait"
        paper = "A4"
        for name, (pw, ph) in {
            "A4": (210, 297), "A3": (297, 420), "A5": (148, 210),
            "Letter": (215.9, 279.4), "Legal": (215.9, 355.6),
        }.items():
            if abs(width - pw) < 2 and abs(height - ph) < 2:
                paper = name
                break
            if abs(width - ph) < 2 and abs(height - pw) < 2:
                paper = name
                break
        cols = 1
        line_numbers = False
        try:
            from docx.oxml.ns import qn
            sectPr = sec._sectPr
            cols_el = sectPr.find(qn("w:cols"))
            if cols_el is not None:
                cols = int(cols_el.get(qn("w:num")) or 1)
            line_numbers = sectPr.find(qn("w:lnNumType")) is not None
        except Exception:
            pass
        result = {
            "paper": paper,
            "orientation": orientation,
            "margin_top": float(sec.top_margin.mm) if sec.top_margin else 25.4,
            "margin_bottom": float(sec.bottom_margin.mm) if sec.bottom_margin else 25.4,
            "margin_left": float(sec.left_margin.mm) if sec.left_margin else 31.7,
            "margin_right": float(sec.right_margin.mm) if sec.right_margin else 31.7,
            "columns": max(1, min(4, cols)),
            "line_numbers": bool(line_numbers),
            "page_border": False,
            "page_border_color": "#000000",
            "page_border_width": 4,
        }
        try:
            from docx.oxml.ns import qn
            pgb = sec._sectPr.find(qn("w:pgBorders"))
            if pgb is not None:
                top = pgb.find(qn("w:top"))
                if top is not None:
                    result["page_border"] = top.get(qn("w:val")) not in (None, "nil", "none")
                    color = top.get(qn("w:color"))
                    if color:
                        result["page_border_color"] = "#" + color
                    sz = top.get(qn("w:sz"))
                    if sz:
                        result["page_border_width"] = max(1, int(sz) // 2)
        except Exception:
            pass
        return result
    except Exception as e:
        logging.error(f"读取 DOCX 页面设置失败: {e}")
        return {}


def read_docx_table_styles(docx_path):
    """读取 DOCX 表格样式：表头填充、边框色、斑马纹。"""
    if not HAS_DOCX:
        return []
    try:
        doc = Document(docx_path)
        from docx.oxml.ns import qn
        styles = []
        for table in doc.tables:
            style = {"style": "", "header_fill": "", "border_color": "", "zebra": False,
                     "header_repeat": False, "column_widths": [], "alignment": ""}
            try:
                style["style"] = table.style.name if table.style else ""
            except Exception:
                pass
            try:
                tblPr = table._tbl.tblPr
                borders = tblPr.find(qn("w:tblBorders"))
                if borders is not None:
                    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                        el = borders.find(qn(f"w:{side}"))
                        if el is not None and el.get(qn("w:color")):
                            style["border_color"] = "#" + el.get(qn("w:color"))
                            break
            except Exception:
                pass
            try:
                if table.rows and table.rows[0].cells:
                    tcPr = table.rows[0].cells[0]._tc.get_or_add_tcPr()
                    shd = tcPr.find(qn("w:shd"))
                    if shd is not None and shd.get(qn("w:fill")):
                        style["header_fill"] = "#" + shd.get(qn("w:fill"))
            except Exception:
                pass
            try:
                if len(table.rows) > 2:
                    tcPr = table.rows[2].cells[0]._tc.get_or_add_tcPr()
                    style["zebra"] = tcPr.find(qn("w:shd")) is not None
            except Exception:
                pass
            try:
                trPr = table.rows[0]._tr.trPr
                style["header_repeat"] = trPr is not None and trPr.find(qn("w:tblHeader")) is not None
            except Exception:
                pass
            try:
                style["column_widths"] = [round(col.width.mm, 2) for col in table.columns if col.width]
            except Exception:
                pass
            try:
                style["alignment"] = str(table.alignment) if table.alignment is not None else ""
            except Exception:
                pass
            styles.append(style)
        return styles
    except Exception as e:
        logging.error(f"读取 DOCX 表格样式失败: {e}")
        return []


def _paragraph_has_toc(para) -> bool:
    try:
        xml = para._p.xml
        return "TOC \\o" in xml or "TOC \\h" in xml or 'instrText' in xml and "TOC" in xml
    except Exception:
        return False


def import_from_docx(docx_path, section_breaks=None):
    """
    从 DOCX 文件导入为 Markdown

    v5.0.2 图片修复：
      - 从段落的 <a:blip>（DrawingML）和 <v:imagedata>（VML）提取内嵌图片
      - 图片导出到 <docx同名>_media/ 目录
      - Markdown 中使用相对路径引用：![](<docx同名>_media/image_001.png)

    v5.0.2 增强：
      - 同时提取表格单元格内的图片
      - 同时提取页眉 / 页脚内的图片

    :param docx_path: DOCX 文件路径
    :return: Markdown 文本
    """
    if not HAS_DOCX:
        raise RuntimeError("python-docx 未安装，无法导入 DOCX")

    try:
        doc = Document(docx_path)
        md_lines = []

        # ---------- v5.0.2：准备图片导出目录 ----------
        docx_p = Path(docx_path).resolve()
        media_dir = docx_p.parent / (docx_p.stem + "_media")
        img_counter = [0]   # 用 list 便于内部函数修改

        logging.info(
            f"[import_from_docx] 源文件: {docx_p}\n"
            f"[import_from_docx] 媒体目录: {media_dir}"
        )

        # ---------- 1. 按文档顺序处理段落 / 表格 ----------
        from docx.oxml.ns import qn
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        logging.debug("[import_from_docx] 按 body 顺序处理段落/表格")
        breaks = set(section_breaks or [])

        def emit_break(idx):
            if idx in breaks:
                md_lines.append(SECTION_BREAK_MARKER)
                md_lines.append("")

        para_idx = 0
        for child in doc.element.body.iterchildren():
            if child.tag == qn("w:p"):
                para = Paragraph(child, doc)
                text = para.text.strip()
                inline_imgs = _extract_para_images(
                    para, doc, media_dir, img_counter, docx_p
                )
                for tb_text in _extract_textbox_texts(para):
                    if tb_text != text:
                        md_lines.append(tb_text)
                if _paragraph_has_toc(para):
                    md_lines.append(TOC_MARKER)
                    emit_break(para_idx)
                    para_idx += 1
                    continue
                if not text:
                    if inline_imgs:
                        for img_md in inline_imgs:
                            md_lines.append(img_md)
                    else:
                        md_lines.append("")
                    emit_break(para_idx)
                    para_idx += 1
                    continue
                style_name = para.style.name if para.style else ""
                if style_name.startswith("Heading"):
                    try:
                        level = int(style_name.split()[-1])
                    except (ValueError, IndexError):
                        level = 1
                    md_lines.append("#" * level + " " + text)
                    for img_md in inline_imgs:
                        md_lines.append(img_md)
                    emit_break(para_idx)
                    para_idx += 1
                    continue
                if "List" in style_name:
                    if "Number" in style_name:
                        md_lines.append("1. " + text)
                    else:
                        md_lines.append("- " + text)
                    for img_md in inline_imgs:
                        md_lines.append(img_md)
                    emit_break(para_idx)
                    para_idx += 1
                    continue
                md_lines.append(_para_to_md(para))
                for img_md in inline_imgs:
                    md_lines.append(img_md)
                emit_break(para_idx)
                para_idx += 1
            elif child.tag == qn("w:tbl"):
                table = Table(child, doc)
                md_lines.append("")
                md_lines.append(_docx_table_to_md(table))
                md_lines.append("")
                for para in _iter_table_paragraphs(table):
                    cell_imgs = _extract_para_images(
                        para, doc, media_dir, img_counter, docx_p
                    )
                    for img_md in cell_imgs:
                        md_lines.append(img_md)

        # 页眉/页脚图片不再混入正文：由 section 元数据单独处理
        # ---------- 完成汇总 ----------
        logging.info(
            f"[import_from_docx] 提取完成，共提取 {img_counter[0]} 张图片"
        )

        return "\n".join(md_lines)
    except Exception as e:
        logging.error(f"DOCX 导入失败: {e}")
        raise


def _extract_textbox_texts(para):
    """提取段落内 Word 原生文本框文本。"""
    try:
        from xml.etree import ElementTree
        xml = para._p.xml
        if "wps:txbx" not in xml:
            return []
        root = ElementTree.fromstring(xml)
        w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        wps = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
        texts = []
        for txbx in root.iter(wps + "txbx"):
            parts = [el.text or "" for el in txbx.iter(w + "t")]
            text = "".join(parts).strip()
            if text:
                texts.append(text)
        return texts
    except Exception:
        return []


def _extract_para_images(para, doc, media_dir, img_counter, docx_p):
    """
    v5.0.2 新增：从段落中提取内嵌图片。

    DOCX 中图片有两处存放位置：
      1. DrawingML（现代 Word）：<w:drawing>/<a:blip r:embed="rIdX"/>
      2. VML（旧版 Word）：<w:pict>/<v:imagedata r:id="rIdX"/>

    两种都处理，最大化兼容性。

    v5.0.2 增强：加入详细调试日志。

    :param para: python-docx 的 Paragraph 对象
    :param doc: python-docx 的 Document 对象（用于查找 relationships）
    :param media_dir: 图片保存目录（Path）
    :param img_counter: 计数器（单元素 list，用于生成递增序号）
    :param docx_p: DOCX 源文件路径（Path）
    :return: Markdown 图片语法列表，如 ["![](demo_media/image_001.png)"]
    """
    imgs_md = []

    try:
        # 收集所有图片引用的 rId
        r_ids = []

        # 1. DrawingML 图片（现代 Word）
        try:
            blips = para._element.findall(
                f'.//{{{_NS_DRAWINGML}}}blip'
            )
            for blip in blips:
                r_embed = blip.get(f'{{{_NS_RELATIONSHIPS}}}embed')
                if r_embed:
                    r_ids.append(("drawingml", r_embed))
                    logging.debug(
                        f"[_extract_para_images] 发现 DrawingML 图片: "
                        f"rId={r_embed}"
                    )
        except Exception as e:
            logging.debug(f"查找 DrawingML 图片失败: {e}")

        # 2. VML 图片（旧版 Word）
        try:
            vml_imgs = para._element.findall(
                f'.//{{{_NS_VML}}}imagedata'
            )
            for vml in vml_imgs:
                r_id = vml.get(f'{{{_NS_RELATIONSHIPS}}}id')
                if r_id:
                    r_ids.append(("vml", r_id))
                    logging.debug(
                        f"[_extract_para_images] 发现 VML 图片: "
                        f"rId={r_id}"
                    )
        except Exception as e:
            logging.debug(f"查找 VML 图片失败: {e}")

        # 3. 逐个提取图片二进制
        for source_type, r_id in r_ids:
            try:
                rel = doc.part.rels.get(r_id)
                if not rel or not rel.target_part:
                    logging.warning(
                        f"[_extract_para_images] 未找到关系: "
                        f"{source_type} rId={r_id}"
                    )
                    continue

                img_part = rel.target_part
                img_bytes = img_part.blob

                # 从 partname 推断扩展名：/word/media/image1.png → "png"
                part_name = str(img_part.partname)
                img_ext = part_name.rsplit('.', 1)[-1].lower()
                if img_ext not in _SUPPORTED_IMAGE_EXTS:
                    logging.debug(
                        f"[_extract_para_images] 未知扩展名 "
                        f"'{img_ext}'，回退为 png"
                    )
                    img_ext = 'png'

                img_counter[0] += 1
                img_name = f"image_{img_counter[0]:03d}.{img_ext}"

                # 保存到 media 目录
                media_dir.mkdir(parents=True, exist_ok=True)
                img_path = media_dir / img_name
                with open(img_path, "wb") as f:
                    f.write(img_bytes)

                logging.info(
                    f"[_extract_para_images] 已保存图片 "
                    f"{img_name} ({len(img_bytes)} bytes) → "
                    f"{img_path}"
                )

                # 相对于 docx 文件的相对路径
                rel_path = f"{docx_p.stem}_media/{img_name}"
                imgs_md.append(f"![]({rel_path})")
            except Exception as e:
                logging.warning(
                    f"[_extract_para_images] 提取单个图片失败 "
                    f"{source_type} rId={r_id}: {e}"
                )
    except Exception as e:
        logging.warning(tr("auto.bee_export.cdc1122c", "提取段落图片失败: {e}").format(e=e))

    return imgs_md


def _iter_table_paragraphs(table):
    """
    v5.0.2 新增：遍历表格中所有单元格的所有段落。

    表格可能是嵌套的（单元格里还有表格），
    所以递归处理单元格内嵌的表格。

    :param table: python-docx 的 Table 对象
    :yield: 每个 Paragraph 对象
    """
    try:
        for row in table.rows:
            for cell in row.cells:
                # 单元格内的段落
                for para in cell.paragraphs:
                    yield para
                # 单元格内嵌的表格（递归）
                for nested_table in cell.tables:
                    yield from _iter_table_paragraphs(nested_table)
    except Exception as e:
        logging.debug(f"遍历表格段落失败: {e}")


def _iter_header_footer_paragraphs(section):
    """
    v5.0.2 新增：遍历 section 的页眉和页脚中的所有段落。

    :param section: python-docx 的 Section 对象
    :yield: 每个 Paragraph 对象
    """
    # 页眉
    try:
        header = section.header
        if header is not None:
            for para in header.paragraphs:
                yield para
            for table in header.tables:
                yield from _iter_table_paragraphs(table)
    except Exception as e:
        logging.debug(f"处理页眉失败: {e}")

    # 页脚
    try:
        footer = section.footer
        if footer is not None:
            for para in footer.paragraphs:
                yield para
            for table in footer.tables:
                yield from _iter_table_paragraphs(table)
    except Exception as e:
        logging.debug(f"处理页脚失败: {e}")

    # 首页页眉 / 页脚（若与默认不同）
    try:
        first_header = section.first_page_header
        if first_header is not None:
            for para in first_header.paragraphs:
                yield para
    except Exception:
        pass

    try:
        first_footer = section.first_page_footer
        if first_footer is not None:
            for para in first_footer.paragraphs:
                yield para
    except Exception:
        pass


def _para_to_md(para):
    """将段落转为 Markdown（保留粗体、斜体）"""
    parts = []
    for run in para.runs:
        text = run.text
        if not text:
            continue
        if run.bold:
            text = f"**{text}**"
        if run.italic:
            text = f"*{text}*"
        parts.append(text)
    return "".join(parts)


def _flatten_nested_table(table, depth=0):
    """把嵌套表格压成单元格内可读文本，保留内容而不是丢弃。"""
    if depth > 2:
        return ""
    rows = []
    for row in table.rows:
        rows.append(" / ".join(cell.text.strip().replace("|", "\\|") for cell in row.cells))
    return " <br> ".join(r for r in rows if r)


def _docx_table_to_md(table):
    """将 docx 表格转为 Markdown 表格。

    合并单元格：同一底层 tc 在 python-docx 的 row.cells 中会重复出现，
    这里只保留左上角文本，其余置空，避免导入后内容重复。
    嵌套表格：压平为单元格内文本（<br>），至少不丢内容。
    """
    lines = []
    seen = set()
    for ri, row in enumerate(table.rows):
        cells = []
        for cell in row.cells:
            tc_id = id(cell._tc)
            if tc_id in seen:
                cells.append("")
                continue
            seen.add(tc_id)
            text = cell.text.strip().replace("|", "\\|")
            nested = [_flatten_nested_table(nt) for nt in getattr(cell, "tables", [])]
            nested = [n for n in nested if n]
            if nested:
                text = (text + " <br> " if text else "") + " <br> ".join(nested)
            cells.append(text)
        lines.append("| " + " | ".join(cells) + " |")
        if ri == 0:
            lines.append("|" + "|".join(["---"] * len(cells)) + "|")
    return "\n".join(lines)


# ==================== 批量转换 ====================
def batch_convert_docx_to_md(input_dir, output_dir):
    """
    批量将 DOCX 转为 Markdown
    :param input_dir: 输入目录
    :param output_dir: 输出目录
    :return: [{status, file}, ...]
    """
    results = []
    input_path = Path(input_dir)
    output_path = Path(output_dir)

    if not input_path.exists():
        return results

    output_path.mkdir(parents=True, exist_ok=True)

    for docx_file in input_path.glob("*.docx"):
        try:
            md_text = import_from_docx(str(docx_file))
            out_file = output_path / (docx_file.stem + ".md")
            with open(out_file, "w", encoding="utf-8") as f:
                f.write(md_text)
            results.append({
                "status": "✅",
                "file": docx_file.name,
                "output": str(out_file),
            })
        except Exception as e:
            results.append({
                "status": "❌",
                "file": docx_file.name,
                "error": str(e),
            })

    return results


def batch_convert_md_to_docx(input_dir, output_dir):
    """
    批量将 Markdown 转为 DOCX
    :param input_dir: 输入目录
    :param output_dir: 输出目录
    :return: [{status, file}, ...]
    """
    results = []
    input_path = Path(input_dir)
    output_path = Path(output_dir)

    if not input_path.exists():
        return results

    output_path.mkdir(parents=True, exist_ok=True)

    for md_file in input_path.glob("*.md"):
        try:
            with open(md_file, "r", encoding="utf-8") as f:
                content = f.read()
            out_file = output_path / (md_file.stem + ".docx")
            if export_to_docx(content, str(out_file)):
                results.append({
                    "status": "✅",
                    "file": md_file.name,
                    "output": str(out_file),
                })
            else:
                results.append({
                    "status": "❌",
                    "file": md_file.name,
                    "error": "导出失败",
                })
        except Exception as e:
            results.append({
                "status": "❌",
                "file": md_file.name,
                "error": str(e),
            })

    return results


# ==================== 目录生成 ====================
def generate_toc(md_text):
    """
    根据 Markdown 标题生成目录
    :param md_text: Markdown 文本
    :return: 目录 Markdown 文本
    """
    lines = md_text.split("\n")
    toc_items = []

    for line in lines:
        m = re.match(r"^(#{1,6})\s+(.+)", line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            # 生成锚点：中英文都保留，空格转 -
            anchor = re.sub(r'[^\w\u4e00-\u9fff\- ]', '', title)
            anchor = anchor.strip().replace(' ', '-').lower()
            toc_items.append((level, title, anchor))

    if not toc_items:
        return "（文档中没有标题，无法生成目录）"

    # 生成列表
    out = ["## 目录", ""]
    for level, title, anchor in toc_items:
        indent = "  " * (level - 1)
        out.append(f"{indent}- [{title}](#{anchor})")

    return "\n".join(out)


# ==================== 文档对比 ====================
def compare_documents(original, modified):
    """
    对比两份文档的差异
    :param original: 原始文本
    :param modified: 修改后文本
    :return: {additions, deletions, total_changes, diff}
    """
    orig_lines = original.split("\n")
    mod_lines = modified.split("\n")

    # 使用 difflib 生成 unified diff
    diff_lines = list(difflib.unified_diff(
        orig_lines, mod_lines,
        lineterm="",
        fromfile="原始",
        tofile="修改后"
    ))
    diff_text = "\n".join(diff_lines)

    additions = 0
    deletions = 0

    for line in diff_lines:
        if line.startswith("+") and not line.startswith("+++"):
            additions += 1
        elif line.startswith("-") and not line.startswith("---"):
            deletions += 1

    total_changes = additions + deletions

    return {
        "additions": additions,
        "deletions": deletions,
        "total_changes": total_changes,
        "diff": diff_text or "（无差异）",
    }


# ==================== 幻灯片导出 GIF ====================
def export_slides_to_gif(slides_html, output_path, css, duration_ms=2000):
    """
    将幻灯片导出为 GIF 动图
    :param slides_html: HTML 片段列表（每张幻灯片一个）
    :param output_path: 输出路径
    :param css: 主题 CSS（当前版本未使用，仅供未来扩展）
    :param duration_ms: 每帧显示时长（毫秒）
    :return: 是否成功
    """
    if not HAS_PIL:
        logging.error("Pillow 未安装，无法导出 GIF")
        return False

    try:
        frames = []
        for slide_html in slides_html:
            img = _render_slide_to_image(slide_html)
            if img is not None:
                frames.append(img)

        if not frames:
            logging.warning(tr("auto.bee_export.bab8a6b2", "没有可渲染的幻灯片"))
            return False

        # 保存为 GIF
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        frames[0].save(
            output_path,
            save_all=True,
            append_images=frames[1:],
            duration=duration_ms,
            loop=0
        )
        return True
    except Exception as e:
        logging.error(f"GIF 导出失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def _render_slide_to_image(html_content, width=1024, height=768):
    """
    将 HTML 片段渲染为 PIL Image
    当前实现：提取文本，绘制到白色背景
    """
    # 提取纯文本
    text = html_content
    if HAS_BS4:
        soup = BeautifulSoup(html_content, "html.parser")
        text = soup.get_text("\n").strip()
    else:
        # 简单去除 HTML 标签
        text = re.sub(r'<[^>]+>', '', html_content)
        text = re.sub(r'\n+', '\n', text).strip()

    if not text:
        text = "（空白幻灯片）"

    # 创建图片
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)

    # 尝试加载中文字体
    font = None
    font_paths = [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for fp in font_paths:
        if os.path.exists(fp):
            try:
                font = ImageFont.truetype(fp, 28)
                break
            except Exception:
                continue

    if font is None:
        font = ImageFont.load_default()

    # 文本换行
    wrapped_lines = _wrap_text(text, font, draw, width - 120)

    # 垂直居中
    line_height = 40
    total_height = len(wrapped_lines) * line_height
    y = max(60, (height - total_height) // 2)

    for line in wrapped_lines:
        # 标题行加大字号
        if line.startswith("# "):
            line = line[2:]
            title_font = font
            try:
                for fp in font_paths:
                    if os.path.exists(fp):
                        title_font = ImageFont.truetype(fp, 42)
                        break
            except Exception:
                pass
            draw.text((60, y), line, fill="black", font=title_font)
            y += 56
        else:
            draw.text((60, y), line, fill="#333333", font=font)
            y += line_height

        if y > height - 60:
            break

    return img


def _wrap_text(text, font, draw, max_width):
    """将文本按最大宽度换行"""
    lines = []
    for raw_line in text.split("\n"):
        raw_line = raw_line.strip()
        if not raw_line:
            lines.append("")
            continue

        # 逐字符累加，测量宽度
        current = ""
        for char in raw_line:
            test = current + char
            try:
                bbox = draw.textbbox((0, 0), test, font=font)
                w = bbox[2] - bbox[0]
            except Exception:
                w = len(test) * 20

            if w <= max_width:
                current = test
            else:
                if current:
                    lines.append(current)
                current = char
        if current:
            lines.append(current)

    return lines


# ==================== 兼容导出（供 app.py 直接调用） ====================
def export_html_to_docx(html_content, output_path):
    """HTML 内容 → DOCX（供特殊场景调用）"""
    if not HAS_DOCX or not HAS_BS4:
        return False
    try:
        soup = BeautifulSoup(html_content, "html.parser")
        doc = Document()
        _write_html_to_docx(soup, doc, docx_path=output_path)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        doc.save(output_path)
        return True
    except Exception as e:
        logging.error(f"HTML→DOCX 失败: {e}")
        return False