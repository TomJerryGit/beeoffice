# beeoffice/plugins/beewrite.py
"""
蜜写 BeeWrite —— 主编辑器（组装层）

各功能按职责拆分到 beewrite_*_mixin.py：
  - ToolbarMixin   : 工具栏构建
  - ModeMixin      : 模式切换 + 基础格式 + 内容接口
  - ParagraphMixin : 段落格式 + 字符底纹 + 多级列表
  - TableMixin     : 表格 + Markdown 表格 + Excel 数据
  - DocMixin       : 页眉页脚 + 目录 + 水印 + 页码 + 页面设置 + 打印
  - ExportMixin    : 导出 + 保存 + 模板
  - CommentMixin   : 批注 + 书签 + 修订
  - LinkMixin      : 超链接 + 交叉引用 + 图片 / 公式 / 文本框
  - AIMixin        : AI 辅助
  - ViewMixin      : 视图 + 查找替换 + 粘贴 + 撤销重做 + 状态栏

底层组件：
  - beewrite_utils.py          : 工具函数 + FORMAT_PAINTER
  - beewrite_rich_editor.py    : RichTextEditor(QTextEdit)
  - beewrite_md_table_dialog.py: MarkdownTableEditorDialog

历史更新（P0/P1 阶段）：
  - 修正所有 bewrite_* → beewrite_* 导入拼写
  - variable_panel 默认隐藏，避免占用 250px 压缩编辑区
  - 分屏初始宽度改为 [0, 500, 450, 0, 0]
  - 新增 _doc_kind 字段（"markdown" / "word"）
  - 新增 _current_file_path 字段（首次保存后记录路径）
  - 新增 set_doc_kind(kind) 方法（由 app.py 调用）
  - layout.addWidget(splitter, 1) 让编辑区占满剩余空间
  - 新增 closeEvent 方法（P0 阶段清理资源）

v5.0.2 图片修复：
  - 新增 set_current_file_path() 方法
    保存/打开文档后把路径同步到 rich_editor._current_file_dir，
    使粘贴/插入的图片保存到文档同目录的 media/ 而非 ~/media/
  - closeEvent 补充断开更多信号连接

v5.0.2 增强（本次）：
  - set_current_file_path 增强：同时设置 _current_file_path 和同步
    rich_editor._current_file_dir，并打印 debug 日志便于排查
  - 新增 get_current_file_path() 公开方法（供 RichTextEditor 兜底查找）
  - 新增 get_current_file_dir() 公开方法（返回当前文档所在目录）
  - closeEvent 清理 _current_file_path 时记录日志
"""
import logging

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QStackedWidget,
    QPlainTextEdit, QTextEdit, QLabel,
)
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont, QShortcut, QKeySequence, QTextCursor

from beeoffice.plugins.find_replace import FindReplaceBar
from beeoffice.plugins.data_binding import DataSourceManager, BindingEngine
from beeoffice.plugins.variable_panel import VariablePanel
from beeoffice.plugins.html_sanitize import sanitize_html

# ==================== 底层组件 ====================
from beeoffice.plugins.beewrite_utils import (
    FormatPainterState,
    FORMAT_PAINTER,
)
from beeoffice.plugins.beewrite_rich_editor import RichTextEditor
from beeoffice.plugins.beewrite_md_table_dialog import MarkdownTableEditorDialog

# ==================== 协作相关（已有文件） ====================
from beeoffice.plugins.beewrite_comment import (
    CommentManager,
    CommentPanel,
    CommentEditDialog,
)
from beeoffice.plugins.beewrite_bookmark import BookmarkManager
from beeoffice.plugins.beewrite_revision import RevisionManager
from beeoffice.plugins.beewrite_hyperlink import (
    HyperlinkDialog,
    HyperlinkManagerDialog,
)
from beeoffice.plugins.beewrite_crossref import CrossRefManager

# ==================== 插入对象（已有文件） ====================
from beeoffice.plugins.beewrite_image import ImageEditorDialog
from beeoffice.plugins.beewrite_formula import FormulaDialog
from beeoffice.plugins.beewrite_textbox import TextBoxDialog, insert_textbox
from beeoffice.plugins.beewrite_page_extras import (
    WatermarkDialog,
    PageNumberDialog,
    build_watermark_html,
    build_page_number_css,
)

# ==================== 视图组件（已有文件） ====================
from beeoffice.plugins.beewrite_nav_panel import NavigationPanel
from beeoffice.plugins.beewrite_page_overlay import PageLayoutOverlay
from beeoffice.plugins.beewrite_page_frame import PageEditorFrame
from beeoffice.plugins.beewrite_paged_canvas import PagedCanvas

# ==================== Mixin 层 ====================
from beeoffice.plugins.beewrite_toolbar_mixin import ToolbarMixin
from beeoffice.plugins.ribbon_widget import RibbonBar
from beeoffice.plugins.beewrite_mode_mixin import ModeMixin
from beeoffice.plugins.beewrite_paragraph_mixin import ParagraphMixin
from beeoffice.plugins.beewrite_table_mixin import TableMixin
from beeoffice.plugins.beewrite_doc_mixin import DocMixin
from beeoffice.plugins.beewrite_export_mixin import ExportMixin
from beeoffice.plugins.beewrite_comment_mixin import CommentMixin
from beeoffice.plugins.beewrite_link_mixin import LinkMixin
from beeoffice.plugins.beewrite_ai_mixin import AIMixin
from beeoffice.plugins.beewrite_view_mixin import ViewMixin
from beeoffice.plugins.beewrite_note_mixin import NoteMixin
from beeoffice.plugins.beewrite_view_tools_mixin import ViewToolsMixin
from beeoffice.i18n import tr


# ==================== 主编辑器 ====================
def _safe_disconnect(signal):
    """PySide6 6.12 对无连接信号 disconnect 会发 RuntimeWarning；清理阶段静默处理。"""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        try:
            signal.disconnect()
        except Exception:
            pass


class BeeWriteEditor(
    ToolbarMixin,
    ModeMixin,
    ParagraphMixin,
    TableMixin,
    DocMixin,
    ExportMixin,
    CommentMixin,
    LinkMixin,
    AIMixin,
    ViewMixin,
    NoteMixin,
    ViewToolsMixin,
    QWidget,
):
    """蜜写主编辑器：组装所有 Mixin + 底层组件"""

    contentChanged = Signal()

    # ==================== 初始化 ====================
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("BeeWrite")

        # ---------- 核心状态 ----------
        self.data_source_manager = DataSourceManager()
        self.binding_engine = BindingEngine(self.data_source_manager)
        self._edit_mode = "markdown"

        # 文档类型："markdown"（默认）或 "word"
        self._doc_kind = "markdown"
        # 当前文件路径（用于 Ctrl+S 直接写回 + 图片相对路径解析）
        self._current_file_path = None
        # 切模式时的 Markdown 源码缓存（用于保留样式）
        self._md_cache_before_switch = None

        # 页面设置
        self._page_settings = {
            "paper": "A4",
            "orientation": "portrait",
            "margin_top": 2.54,
            "margin_bottom": 2.54,
            "margin_left": 3.17,
            "margin_right": 3.17,
            "columns": 1,
            "line_numbers": False,
            "page_border": False,
            "page_border_color": "#000000",
            "page_border_width": 4,
        }

        # 协作管理器
        self._comment_manager = CommentManager()
        self._bookmark_manager = BookmarkManager()
        self._revision_manager = RevisionManager()
        self._crossref_manager = CrossRefManager()

        # 水印 / 页码
        self._watermark_config = None
        self._page_number_config = None

        # 阅读 / 双屏状态
        self._reading_mode = False
        self._split_view_active = False
        self._zoom_percent = 100

        # ---------- 工具栏（由 ToolbarMixin 构建） ----------
        self._toolbar1 = self._build_toolbar1()
        self._toolbar2 = self._build_toolbar2()
        self._mode_toolbar = self._build_mode_toolbar()
        self._quick_toolbar = self._build_quick_toolbar()
        self._status_bar = self._build_status_bar()

        # ---------- 编辑器栈 ----------
        self.editor_stack = QStackedWidget()

        # Markdown 源码编辑器
        self.markdown_editor = QPlainTextEdit()
        self.markdown_editor.setFont(QFont("Consolas", 13))
        self.editor_stack.addWidget(self.markdown_editor)

        # 富文本编辑器
        self.rich_editor = RichTextEditor()
        self.rich_editor.cursorPositionChanged.connect(
            self._update_format_state
        )
        self._rich_frame = PageEditorFrame(
            self.rich_editor,
            lambda: self._page_settings,
            self._page_overlay_info,
        )
        self.editor_stack.addWidget(self._rich_frame)
        self.rich_editor.installEventFilter(self)
        self.markdown_editor.installEventFilter(self)
        self._page_overlay = PageLayoutOverlay(
            self.rich_editor,
            lambda: self._page_settings,
            self._page_overlay_info,
        )
        self._paged_canvas = PagedCanvas(
            lambda: self._page_settings,
            self._page_overlay_info,
        )
        self._paged_canvas.position_clicked.connect(self._on_paged_canvas_click)
        self._paged_canvas.selection_changed.connect(self._sync_canvas_selection)
        self._paged_canvas.find_requested.connect(self._on_canvas_find)
        self._paged_canvas.object_edit_requested.connect(
            self._on_canvas_object_edit
        )
        self._paged_canvas.content_changed.connect(self._on_canvas_content_changed)
        self.editor_stack.addWidget(self._paged_canvas)
        try:
            self.rich_editor.document().contentsChanged.connect(
                self._on_rich_doc_contents_changed
            )
        except Exception:
            pass

        # ---------- 预览区 ----------
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.installEventFilter(self)

        # ---------- 变量面板（默认隐藏） ----------
        self.variable_panel = VariablePanel()
        self.variable_panel.setVisible(False)
        self.variable_panel.refresh_requested.connect(self._refresh_variables)
        self.variable_panel.bind_data_source.connect(
            self._bind_external_source
        )

        # ---------- 批注面板 ----------
        self._comment_panel = CommentPanel()
        self._comment_panel.setVisible(False)
        self._comment_panel.jump_requested.connect(self._on_comment_jump)
        self._comment_panel.delete_requested.connect(self._on_comment_delete)
        self._comment_panel.resolve_requested.connect(
            self._on_comment_resolve
        )
        self._comment_panel.reply_requested.connect(self._on_comment_reply)
        self._comment_panel.close_requested.connect(
            lambda: self._comment_panel.setVisible(False)
        )

        # ---------- 统一导航面板（目录/章节/书签/查找替换） ----------
        self._outline_panel = NavigationPanel()
        self._outline_panel.setVisible(False)
        self._outline_panel.jump_requested.connect(self._on_outline_jump)
        self._outline_panel.close_requested.connect(
            lambda: self._outline_panel.setVisible(False)
        )

        # ---------- 主分屏（初始宽度调整） ----------
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._outline_panel)
        splitter.addWidget(self.editor_stack)
        splitter.addWidget(self.preview)
        splitter.addWidget(self._comment_panel)
        splitter.addWidget(self.variable_panel)
        splitter.setSizes([0, 500, 450, 0, 0])
        self._main_splitter = splitter

        # ---------- 查找栏 ----------
        self.find_bar = FindReplaceBar()
        self.find_bar.hide()
        self._outline_panel.attach_find_bar(self.find_bar)

        # ---------- 工具栏容器 ----------
        toolbar_container = QVBoxLayout()
        toolbar_container.setContentsMargins(0, 0, 0, 0)
        toolbar_container.setSpacing(1)
        # WPS 式 Ribbon：把两行平铺工具栏收进「开始 / 插入」标签页
        self._ribbon = RibbonBar()

        def _clone_click(toolbar, target):
            """复用现有工具栏按钮的点击逻辑，避免复制业务代码。"""
            def _go():
                for action in toolbar.actions():
                    widget = toolbar.widgetForAction(action)
                    if (widget is not None and hasattr(widget, "text")
                            and target in widget.text()):
                        widget.click()
                        return
            return _go

        _ICONS = {
            "页面设置": "page", "页眉页脚": "page", "页面视图": "view",
            "目录": "toc", "目录域": "toc", "交叉引用": "link", "链接": "link",
            "页码": "page", "水印": "comment", "拼写检查": "search",
            "批注": "comment", "批注栏": "comment", "修订": "track",
            "查看修改": "track", "大纲": "toc", "阅读": "view",
            "双屏": "view", "收起": "view",
        }

        def _add_large(group, label, target, toolbar):
            group.add_large_button(
                label, target, _clone_click(toolbar, target),
                icon_name=_ICONS.get(target),
            )

        # 文件：保存/导出/页面设置等高频文件操作（原快速栏）
        page = self._ribbon.add_tab("文件")
        group = self._ribbon.add_group(page, "📄 文件与导出")
        group.add_layout(self._quick_toolbar)

        # 开始：模式切换（Markdown/所见即所得）+ 字体/段落
        page = self._ribbon.add_tab("开始")
        group = self._ribbon.add_group(page, "模式")
        group.add_layout(self._mode_toolbar)

        font_group = self._ribbon.add_group(page, "字体")
        font_group.add_widget(self._font_combo)
        font_group.add_widget(self._size_combo)
        self._font_combo.show()
        self._size_combo.show()
        for label, target in (
            ("B", "B"), ("I", "I"), ("U", "U"), ("S", "S"),
            ("文字色", "文字色"), ("高亮", "高亮"), ("底纹", "底纹"),
        ):
            font_group.add_small_button(
                label, target, _clone_click(self._toolbar1, target),
                icon_name="formula" if target in ("B", "I", "U", "S") else "home",
            )

        para_group = self._ribbon.add_group(page, "段落")
        para_group.add_widget(self._head_combo)
        self._head_combo.show()
        for label, target in (
            ("左对齐", "左"), ("居中", "中"), ("右对齐", "右"),
            ("段落", "段落"), ("格式刷", "格式刷"), ("AI", "AI"),
        ):
            para_group.add_small_button(
                label, target, _clone_click(self._toolbar1, target),
                icon_name="page",
            )
        para_group.add_small_button("清除格式", "清除格式", self._clear_formatting, icon_name="page")
        font_group.add_small_button("样式库", "样式库", self._show_style_gallery, icon_name="toc")

        # 插入：按 WPS 分组细化（表格/对象、列表、页面、引用审阅）
        page = self._ribbon.add_tab("插入")
        for title, items in (
            ("列表", (
                ("列表", "列表", "insert"),
                ("编号", "编号", "insert"),
                ("多级列表", "多级", "insert"),
            )),
            ("表格与对象", (
                ("表格", "表格", "table"),
                ("Excel 数据", "Excel", "table"),
                ("图片", "图片", "image"),
                ("公式", "公式", "formula"),
                ("文本框", "文本框", "insert"),
            )),
            ("页面", (
                ("分割线", "分割线", "page"),
                ("分页符", "分页符", "page"),
                ("分节符", "分节符", "page"),
                ("日期", "日期", "page"),
                ("页眉", "页眉", "page"),
                ("页脚", "页脚", "page"),
                ("页码", "页码", "page"),
            )),
            ("引用与审阅", (
                ("链接", "链接", "link"),
                ("交叉引用", "交叉引用", "link"),
                ("目录", "目录", "toc"),
                ("批注", "批注", "comment"),
                ("批注栏", "批注栏", "comment"),
                ("修订", "修订", "track"),
                ("查看修改", "查看修改", "track"),
            )),
        ):
            group = self._ribbon.add_group(page, title)
            for label, target, icon_name in items:
                group.add_large_button(
                    label, target,
                    _clone_click(self._toolbar2, target),
                    icon_name=icon_name,
                )

        # 页面：页面设置/页眉页脚/页面视图/打印
        page = self._ribbon.add_tab("页面")
        group = self._ribbon.add_group(page, "📄 页面设置")
        # 多行组：左侧大按钮 + 下方小按钮行
        group.add_large_button(
            "📄\n页面设置", "页面设置",
            _clone_click(self._quick_toolbar, "页面设置"),
            icon_name="page",
        )
        group.add_row()
        for label, target in (
            ("页眉页脚", "页眉页脚"),
            ("页面视图", "页面视图"),
        ):
            group.add_small_button(
                label, target,
                _clone_click(self._quick_toolbar, target),
                icon_name="page" if target == "页眉页脚" else "view",
            )
        group.add_small_button(
            "页眉页脚设置", "页眉页脚设置",
            self._show_header_footer_dialog, icon_name="page",
        )
        group.add_small_button("插入封面", "插入封面", self._insert_cover_page, icon_name="page")
        group.add_small_button("页面背景", "页面背景", self._set_page_background, icon_name="fill")
        group.add_small_button("分节符", "分节符", self._insert_section_break, icon_name="page")
        group.add_small_button("节设置", "节设置", self._show_section_settings_dialog, icon_name="page")

        # 引用：目录/交叉引用/页码/分节符/水印
        page = self._ribbon.add_tab("引用")
        group = self._ribbon.add_group(page, "📑 引用与目录")
        for label, target in (
            ("📑\n目录", "目录"),
            ("📑\n目录域", "目录域"),
            ("🔢\n交叉引用", "交叉引用"),
            ("🔗\n链接", "链接"),
            ("📄\n页码", "页码"),
            ("💧\n水印", "水印"),
        ):
            _add_large(group, label, target, self._toolbar2)
        group.add_small_button("脚注", "脚注", self._insert_footnote, icon_name="comment")
        group.add_small_button("尾注", "尾注", self._insert_endnote, icon_name="comment")
        group.add_small_button("题注", "题注", self._insert_caption, icon_name="toc")
        group.add_small_button("交叉引用+", "交叉引用+", self._insert_cross_reference, icon_name="link")
        group.add_small_button("更新目录", "更新目录", self._update_toc, icon_name="toc")

        # 审阅：拼写/批注/修订
        page = self._ribbon.add_tab("审阅")
        group = self._ribbon.add_group(page, "🔤 校对与审阅")
        group.add_large_button(
            "🔤\n拼写检查", "拼写检查",
            _clone_click(self._quick_toolbar, "拼写检查"),
            icon_name="search",
        )
        group.add_large_button(
            "💬\n批注", "批注",
            _clone_click(self._toolbar2, "批注"),
            icon_name="comment",
        )
        group.add_row()
        for label, target, icon_name in (
            ("批注栏", "批注栏", "comment"),
            ("修订", "修订", "track"),
            ("查看修改", "查看修改", "track"),
        ):
            group.add_small_button(
                label, target, _clone_click(self._toolbar2, target),
                icon_name=icon_name,
            )
        group.add_small_button("字数统计", "字数统计", self._show_word_count_dialog, icon_name="page")
        group.add_small_button("文档比较", "文档比较", self._compare_with_original, icon_name="stats")

        # 视图：大纲/阅读/双屏/折叠
        page = self._ribbon.add_tab("视图")
        group = self._ribbon.add_group(page, "👁 视图")
        _add_large(group, "📄\n页面视图", "页面视图", self._quick_toolbar)
        for label, target in (
            ("📑\n大纲", "大纲"),
            ("📖\n阅读", "阅读"),
            ("📊\n双屏", "双屏"),
            ("▲\n收起", "收起"),
        ):
            _add_large(group, label, target, self._toolbar2)
        group.add_small_button("全屏", "全屏", self._toggle_fullscreen, icon_name="view")
        group.add_small_button("标尺", "标尺", self._toggle_ruler, icon_name="page")
        group.add_small_button("网格", "网格", self._toggle_grid_lines, icon_name="table")
        group.add_small_button("单页", "单页", self._open_single_page_view, icon_name="page")
        group.add_small_button("多页", "多页", self._open_multi_page_view, icon_name="page")

        # 上下文标签：光标进入表格时出现“表格工具”
        ctx = self._ribbon.add_context_tab("表格工具")
        ctx_group = self._ribbon.add_group(ctx, "📋 表格")
        ctx_group.add_small_button("表格样式", "表格样式", self._show_table_style_dialog, icon_name="fill")
        ctx_group.add_small_button("删除表格", "删除表格", self._delete_current_table, icon_name="table")
        for label, target, icon_name in (
            ("📋\n表格", "表格", "table"),
            ("🔗\n合并", "合并", "table"),
            ("🔲\n拆分", "拆分", "table"),
            ("▦\n底纹", "底色", "data"),
        ):
            ctx_group.add_large_button(
                label, target, _clone_click(self._toolbar2, target),
                icon_name=icon_name,
            )
        if hasattr(self, "_update_table_context"):
            try:
                self.rich_editor.cursorPositionChanged.connect(
                    self._update_table_context
                )
            except Exception:  # noqa: BLE001
                pass
        toolbar_container.addWidget(self._ribbon)
        self._ribbon.add_quick_action("💾", "保存 (Ctrl+S)", self.save, icon_name="save")
        self._ribbon.add_quick_action("📖", "页面视图", self._open_page_view, icon_name="view")
        self._ribbon.add_quick_action("🖨", "打印预览", self._print_preview, icon_name="print")

        # ---------- 总布局 ----------
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(toolbar_container)
        # 关键修复：加 stretch=1，让分屏占满剩余空间，消除下方空白
        layout.addWidget(splitter, 1)
        layout.addLayout(self._status_bar)
        self.apply_theme()

        # ---------- 信号连接 ----------
        self._update_timer = QTimer(self)
        self._update_timer.setSingleShot(True)
        self._update_timer.timeout.connect(self._smart_refresh)

        # 内容变化信号做 300ms 防抖（P1-26）。
        # 原实现每次按键都 emit contentChanged，下游拿到信号就会
        # 把整篇文档序列化一遍（富文本 → Markdown），长文档打字明显卡顿。
        # 这里把连续输入合并成一次通知；content() 本身仍是按需计算，
        # 所以不会丢数据，只是把"通知"从每键一次降到停手后一次。
        self._content_signal_timer = QTimer(self)
        self._content_signal_timer.setSingleShot(True)
        self._content_signal_timer.setInterval(300)
        self._content_signal_timer.timeout.connect(
            lambda: self.contentChanged.emit()
        )

        self.markdown_editor.textChanged.connect(
            self._on_markdown_text_changed
        )
        self.rich_editor.textChanged.connect(
            self._content_signal_timer.start
        )

        # 状态栏更新
        self.markdown_editor.textChanged.connect(self._update_status_bar)
        self.rich_editor.textChanged.connect(self._update_status_bar)
        self.markdown_editor.cursorPositionChanged.connect(
            self._update_cursor_position
        )
        self.rich_editor.cursorPositionChanged.connect(
            self._update_cursor_position
        )

        # Markdown 编辑器双击 → 表格可视化编辑
        self.markdown_editor.mouseDoubleClickEvent = self._on_md_double_click

        # ---------- 快捷键 ----------
        QShortcut(QKeySequence("Ctrl+S"), self).activated.connect(self.save)
        QShortcut(QKeySequence("Ctrl+B"), self).activated.connect(
            self._toggle_bold
        )
        QShortcut(QKeySequence("Ctrl+I"), self).activated.connect(
            self._toggle_italic
        )
        QShortcut(QKeySequence("Ctrl+U"), self).activated.connect(
            self._toggle_underline
        )
        QShortcut(QKeySequence("Ctrl+K"), self).activated.connect(
            self._insert_hyperlink
        )
        QShortcut(QKeySequence("Ctrl+Shift+V"), self).activated.connect(
            self._paste_plain
        )
        QShortcut(QKeySequence("Ctrl+P"), self).activated.connect(
            self._print_preview
        )
        QShortcut(QKeySequence("Ctrl+Alt+P"), self).activated.connect(
            self._open_page_view
        )
        QShortcut(QKeySequence("Ctrl+PageUp"), self).activated.connect(self._page_prev)
        QShortcut(QKeySequence("Ctrl+PageDown"), self).activated.connect(self._page_next)
        QShortcut(QKeySequence("Ctrl+Shift+I"), self).activated.connect(
            self._insert_image
        )
        QShortcut(QKeySequence("Ctrl+Shift+E"), self).activated.connect(
            self._insert_formula
        )
        QShortcut(QKeySequence("Ctrl+Shift+R"), self).activated.connect(
            self._toggle_revision
        )
        QShortcut(QKeySequence("Ctrl+Alt+M"), self).activated.connect(
            self._add_comment
        )
        QShortcut(QKeySequence("Ctrl+Shift+B"), self).activated.connect(
            self._add_bookmark
        )
        QShortcut(QKeySequence("Ctrl+B, G"), self).activated.connect(
            self._show_bookmark_list
        )
        QShortcut(QKeySequence("Ctrl+Shift+O"), self).activated.connect(
            self._toggle_outline
        )
        QShortcut(QKeySequence("Ctrl+="), self).activated.connect(self._zoom_in)
        QShortcut(QKeySequence("Ctrl++"), self).activated.connect(self._zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self).activated.connect(self._zoom_out)
        QShortcut(QKeySequence("Ctrl+0"), self).activated.connect(self._zoom_reset)
        QShortcut(QKeySequence("F11"), self).activated.connect(
            self._toggle_reading_mode
        )
        QShortcut(QKeySequence("Escape"), self).activated.connect(
            self._close_find_bar
        )
        QShortcut(QKeySequence("F3"), self).activated.connect(
            lambda: (
                self.find_bar.find_next()
                if self.find_bar.isVisible()
                else self._find_current()
            )
        )
        QShortcut(QKeySequence("Shift+F3"), self).activated.connect(
            lambda: (
                self.find_bar.find_prev()
                if self.find_bar.isVisible()
                else self._find_current()
            )
        )

        # Markdown 表格快捷操作
        QShortcut(QKeySequence("Alt+Down"), self).activated.connect(
            self._md_add_row_below
        )
        QShortcut(QKeySequence("Alt+Up"), self).activated.connect(
            self._md_add_row_above
        )
        QShortcut(QKeySequence("Alt+Right"), self).activated.connect(
            self._md_add_col_right
        )
        QShortcut(QKeySequence("Alt+Left"), self).activated.connect(
            self._md_add_col_left
        )

        # 初始化状态
        self._refresh_preview()
        self._refresh_variables()
        # Ribbon 模式下工具栏必须保持可见；原实现初始化时隐藏，
        # 导致“开始/插入”标签页只剩分组标题、没有任何按钮。

        self._update_status_bar()
        self._update_cursor_position()

    # ==================== 文档类型切换 ====================
    def set_doc_kind(self, kind: str):
        """
        由外部（app.py）设置文档类型。

        :param kind: "markdown" 或 "word"
        """
        if kind not in ("markdown", "word"):
            return
        self._doc_kind = kind
        # 同步保存按钮文字
        if hasattr(self, "_update_save_btn_text"):
            self._update_save_btn_text()

    # ==================== v5.0.2 新增：同步文件路径 ====================
    def set_current_file_path(self, path: str):
        """
        v5.0.2 新增：设置当前文件路径，并同步到 rich_editor 的 _current_file_dir。

        目的：使富文本模式下粘贴/插入的图片，保存到文档所在目录的 media/，
              而非用户主目录 ~/media/。

        调用时机：
          - ExportMixin._write_docx 保存成功后
          - ExportMixin._write_md   保存成功后
          - app.py._open_text_file  打开成功后
          - app.py._open_docx_file  打开成功后

        v5.0.2 增强：
          - 打印 debug 日志，便于排查图片路径问题
          - 同时保存 self._current_file_path 与 rich_editor._current_file_dir

        :param path: 文档的绝对路径
        """
        if not path:
            return
        self._current_file_path = str(path)
        try:
            from pathlib import Path as _Path
            base_dir = _Path(path).parent
            if hasattr(self, "rich_editor"):
                self.rich_editor.set_current_file_dir(str(base_dir))
                logging.debug(
                    f"[BeeWriteEditor.set_current_file_path] "
                    f"file_path={path}, "
                    f"rich_editor._current_file_dir={base_dir}"
                )
        except Exception as e:
            logging.error(f"同步 rich_editor 目录失败: {e}")

    # ==================== v5.0.2 新增：路径访问器 ====================
    def _page_overlay_info(self):
        return (
            getattr(self, "_header_text", "") or "",
            getattr(self, "_footer_text", "") or "",
            dict(self._page_number_config or {}),
        )

    def _refresh_paged_canvas(self):
        try:
            self._paged_canvas.refresh_from(
                self.rich_editor.document(),
                self._page_settings,
                *self._page_overlay_info(),
            )
        except Exception:
            pass

    def _toggle_paged_canvas(self, checked=False):
        if checked:
            if self._edit_mode != "rich_text":
                self._switch_mode("rich_text")
            self._refresh_paged_canvas()
            self._paged_canvas.set_editable(True)
            self.editor_stack.setCurrentWidget(self._paged_canvas)
            self.set_global_status(
                "分页画布：表格/图片单击会切回连续编辑", 4000
            )
        else:
            self._paged_canvas.set_editable(False)
            self._paged_canvas.release_source_layout()
            self.editor_stack.setCurrentWidget(
                getattr(self, "_rich_frame", self.rich_editor)
            )

    def _leave_paged_canvas(self) -> bool:
        """Switch back to the continuous rich-text editor.

        The paged canvas is a read-only rendering surface for tables/images;
        object editing and column-boundary dragging require the real editor.
        """
        if not hasattr(self, "editor_stack") or not hasattr(self, "_paged_canvas"):
            return False
        was_paged = self.editor_stack.currentWidget() is self._paged_canvas
        if was_paged:
            btn = getattr(self, "_paged_canvas_btn", None)
            if btn is not None:
                btn.blockSignals(True)
                btn.setChecked(False)
                btn.blockSignals(False)
            self._paged_canvas.set_editable(False)
            self._paged_canvas.release_source_layout()
            self.editor_stack.setCurrentWidget(
                getattr(self, "_rich_frame", self.rich_editor)
            )
        return was_paged

    def _on_canvas_object_edit(self, position: int):
        self._leave_paged_canvas()
        self._on_page_view_position(position)
        self.set_global_status(
            "表格/图片已切回连续编辑（分页画布暂不支持对象内编辑）", 5000
        )

    def _on_canvas_find(self):
        self._leave_paged_canvas()
        self._find_current()

    def _sync_canvas_selection(self, start: int, end: int):
        if start < 0:
            return
        try:
            cursor = self.rich_editor.textCursor()
            if start >= 0:
                cursor.setPosition(int(start))
                cursor.setPosition(int(end), QTextCursor.KeepAnchor)
            else:
                cursor.setPosition(int(self._paged_canvas._cursor_position))
            self.rich_editor.setTextCursor(cursor)
        except Exception:
            pass

    def _on_canvas_content_changed(self):
        try:
            self.rich_editor.document().setModified(True)
            self._sync_canvas_selection(-1, -1)
        except Exception:
            pass

    def _on_rich_doc_contents_changed(self):
        try:
            if (self.editor_stack.currentWidget() is self._paged_canvas
                    and not self._paged_canvas._pending_refresh):
                from PySide6.QtCore import QTimer
                QTimer.singleShot(0, self._refresh_paged_canvas)
        except Exception:
            pass

    def _enter_paged_edit(self):
        """Word 文档默认进入分页编辑画布（可切回连续编辑）。"""
        try:
            if self._edit_mode != "rich_text":
                self._switch_mode("rich_text")
            self._toggle_paged_canvas(True)
            btn = getattr(self, "_paged_canvas_btn", None)
            if btn is not None:
                btn.blockSignals(True)
                btn.setChecked(True)
                btn.blockSignals(False)
            self._refresh_paged_canvas()
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self._paged_canvas.fit_width)
        except Exception:
            pass

    def _on_paged_canvas_click(self, position: int):
        btn = getattr(self, "_paged_canvas_btn", None)
        if btn is not None:
            btn.blockSignals(True)
            btn.setChecked(False)
            btn.blockSignals(False)
        self._paged_canvas.set_editable(False)
        self._paged_canvas.release_source_layout()
        self.editor_stack.setCurrentWidget(
            getattr(self, "_rich_frame", self.rich_editor)
        )
        self._on_page_view_position(position)

    def _page_prev(self):
        if hasattr(self, "_page_overlay"):
            self._page_overlay.scroll_to_page(self._page_overlay.current_page() - 1)

    def _page_next(self):
        if hasattr(self, "_page_overlay"):
            self._page_overlay.scroll_to_page(self._page_overlay.current_page() + 1)

    def _toggle_page_overlay(self, checked=False):
        enabled = bool(checked)
        self._page_overlay.set_enabled(enabled)
        if hasattr(self, "_rich_frame"):
            self._rich_frame.set_preview_enabled(enabled)
        btn = getattr(self, "_page_overlay_btn", None)
        if btn is not None:
            btn.blockSignals(True)
            btn.setChecked(enabled)
            btn.blockSignals(False)

    def _set_page_overlay_enabled(self, enabled: bool):
        self._page_overlay.set_enabled(enabled)
        if hasattr(self, "_rich_frame"):
            self._rich_frame.set_preview_enabled(enabled)
        btn = getattr(self, "_page_overlay_btn", None)
        if btn is not None:
            btn.setChecked(enabled)

    def apply_theme(self):
        """高对比度/深色主题下刷新编辑器内部样式（内联 QSS 优先于全局）。"""
        try:
            from beeoffice.theme import Theme
            high = Theme.is_high_contrast()
            dark = Theme.is_dark()
        except Exception:
            high, dark = False, False
        from beeoffice.theme import Theme
        _t = Theme.tokens()
        if high:
            self.markdown_editor.setStyleSheet(
                "QPlainTextEdit{border:none;padding:8px;background:#000000;"
                "color:#FFFFFF;selection-background-color:#FFD600;"
                "selection-color:#000000;}"
            )
            self.preview.setStyleSheet(
                "QTextEdit{background:#000000;color:#FFFFFF;border:none;padding:12px;}"
            )
        elif dark:
            self.markdown_editor.setStyleSheet(
                f"QPlainTextEdit{{border:none;padding:8px;background:{_t['surface_alt']};"
                f"color:{_t['text']};}}"
            )
            self.preview.setStyleSheet(
                f"QTextEdit{{background:{_t['surface_alt']};color:{_t['text']};"
                "border:none;padding:12px;}"
            )
        else:
            self.markdown_editor.setStyleSheet(
                f"QPlainTextEdit{{border:none;padding:8px;background:{_t['surface_alt']};"
                f"color:{_t['text']};}}"
            )
            self.preview.setStyleSheet(
                f"QTextEdit{{background:{_t['surface']};color:{_t['text']};"
                "border:none;padding:12px;}"
            )
        if hasattr(self, "rich_editor"):
            self.rich_editor.apply_theme()
        if hasattr(self, "_rich_frame"):
            self._rich_frame.refresh()
        if hasattr(self, "find_bar") and hasattr(self.find_bar, "apply_theme"):
            self.find_bar.apply_theme()
        if hasattr(self, "_outline_panel") and hasattr(self._outline_panel, "apply_theme"):
            self._outline_panel.apply_theme()

    def get_current_file_path(self) -> str:
        """
        v5.0.2 新增：返回当前文档路径（可能为 None）。

        供 RichTextEditor 在解析图片相对路径时兜底查找。
        """
        return self._current_file_path

    def get_current_file_dir(self) -> str:
        """
        v5.0.2 新增：返回当前文档所在目录（可能为 None）。

        优先级：
          1. _current_file_path 的父目录
          2. rich_editor._current_file_dir

        用途：RichTextEditor._insert_image_by_path 查找图片基准目录。
        """
        try:
            if self._current_file_path:
                from pathlib import Path as _Path
                return str(_Path(self._current_file_path).parent)
        except Exception:
            pass
        if hasattr(self, "rich_editor"):
            return getattr(self.rich_editor, "_current_file_dir", None)
        return None

    # ==================== 通用工具方法 ====================
    def _set_status(self, msg, timeout=0):
        """向上查找主窗口并设置全局状态"""
        p = self
        while p:
            if hasattr(p, "set_global_status"):
                p.set_global_status(msg, timeout)
                return
            p = p.parent()

    def _find_main_window(self):
        """向上查找主窗口（带 tab_manager 的对象）"""
        p = self
        while p:
            if hasattr(p, "tab_manager"):
                return p
            p = p.parent()
        return None

    # ==================== 预览 / 变量刷新 ====================
    def _refresh_preview(self):
        """刷新右侧预览"""
        md = self.content()
        if not md.strip():
            self.preview.setHtml("<p style='color:#AAA'>预览区域</p>")
            return
        try:
            import markdown
            rendered, _ = self.binding_engine.render(md)
            html = markdown.markdown(
                rendered,
                extensions=[
                    "tables",
                    "fenced_code",
                    "nl2br",
                    "sane_lists",
                    "toc",
                ],
            )
            # DOC-01：QTextEdit 不执行 JS，但仍对原始 HTML 做白名单净化，
            # 避免 iframe/事件属性/本地资源引用进入预览与后续导出。
            html = sanitize_html(html)
            self.preview.setHtml(html)
        except Exception as e:
            logging.error(f"预览渲染失败: {e}")
            self.preview.setPlainText(f"预览出错：{e}")

    def _refresh_variables(self):
        """刷新变量面板"""
        self.variable_panel.update_variables(
            self.binding_engine.preview(self.content()),
            self.data_source_manager.source_names,
        )

    def _smart_refresh(self):
        """防抖刷新：预览 + 变量"""
        self._refresh_preview()
        self._refresh_variables()

    # ==================== Markdown 文本变化 ====================
    def _on_markdown_text_changed(self):
        """Markdown 内容变化：防抖刷新 + 大纲延迟刷新"""
        self._update_timer.start(300)
        # P1-26：内容变化通知同样走防抖，避免每次按键都整篇序列化
        self._content_signal_timer.start()
        if self._outline_panel.isVisible():
            if not hasattr(self, "_outline_refresh_timer"):
                self._outline_refresh_timer = QTimer(self)
                self._outline_refresh_timer.setSingleShot(True)
                self._outline_refresh_timer.timeout.connect(
                    self._refresh_outline_if_visible
                )
            self._outline_refresh_timer.start(600)

    # ==================== 数据源绑定 ====================
    def _bind_external_source(self, name, filepath):
        """绑定外部数据源文件"""
        try:
            self.data_source_manager.register_file(name, filepath)
        except Exception as e:
            self._set_status(tr("auto.beewrite.bd70f072", "绑定失败: {e}").format(e=e), 3000)

    def register_sheet_source(self, name, df):
        """注册来自蜜算的 DataFrame 数据源"""
        self.data_source_manager.register_dataframe(name, df)

    # ==================================================================
    # 关闭事件（P0 阶段新增：清理资源）
    # ==================================================================
    def closeEvent(self, event):
        """
        关闭时清理资源：
          - 停止定时器
          - 停止线程池任务
          - 清空格式刷状态
          - 断开信号连接
          - 隐藏面板
          - 清空管理器引用
        """
        # 1. 停止防抖定时器
        try:
            if hasattr(self, "_update_timer") and self._update_timer:
                self._update_timer.stop()
            if (hasattr(self, "_outline_refresh_timer")
                    and self._outline_refresh_timer):
                self._outline_refresh_timer.stop()
        except Exception as e:
            logging.error(f"停止定时器失败: {e}")

        # 2. 清空格式刷状态
        try:
            FORMAT_PAINTER.clear()
        except Exception as e:
            logging.error(f"清空格式刷失败: {e}")

        # 3. 停止异步任务（若有，最多等 500ms，避免阻塞退出）
        try:
            from beeoffice.async_task import AsyncTaskManager
            AsyncTaskManager.wait_for_done(500)
        except Exception:
            pass

        # 4. 断开 RichTextEditor 的信号连接
        try:
            if hasattr(self, "rich_editor"):
                try:
                    _safe_disconnect(self.rich_editor.cursorPositionChanged)
                except Exception:
                    pass
                try:
                    _safe_disconnect(self.rich_editor.textChanged)
                except Exception:
                    pass
        except Exception as e:
            logging.error(f"断开信号失败: {e}")

        # 5. 断开 Markdown 编辑器的信号连接
        try:
            if hasattr(self, "markdown_editor"):
                try:
                    _safe_disconnect(self.markdown_editor.textChanged)
                except Exception:
                    pass
                try:
                    _safe_disconnect(self.markdown_editor.cursorPositionChanged)
                except Exception:
                    pass
        except Exception as e:
            logging.error(f"断开 Markdown 编辑器信号失败: {e}")

        # 6. 隐藏批注面板 / 大纲面板 / 变量面板
        try:
            if hasattr(self, "_comment_panel"):
                self._comment_panel.setVisible(False)
            if hasattr(self, "_outline_panel"):
                self._outline_panel.setVisible(False)
            if hasattr(self, "variable_panel"):
                self.variable_panel.setVisible(False)
        except Exception:
            pass

        # 7. 清空管理器引用（帮助 GC）
        try:
            self._comment_manager = None
            self._bookmark_manager = None
            self._revision_manager = None
            self._crossref_manager = None
        except Exception:
            pass

        # 8. 保留 _current_file_path 直到销毁（供日志/调试用途）
        try:
            if self._current_file_path:
                logging.debug(
                    f"[BeeWriteEditor.closeEvent] "
                    f"closing, file={self._current_file_path}"
                )
        except Exception:
            pass

        logging.info("BeeWriteEditor 已关闭，资源已清理")
        event.accept()