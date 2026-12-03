# beeoffice/app.py
"""
蜜蜂办公 BeeOffice —— 主窗口

本次更新：
  - 新增 _make_tab_title 辅助方法，标签命名精确到秒 + 同名自动加序号
  - 新增 notify_self_save 方法：标记某文件为自己保存的，避免 fileChanged 误触发
  - _on_file_changed 增加"自己保存"过滤：2 秒内自己保存的文件不再提示
  - _new_beewrite / _new_word_doc / _new_beesheet / _new_beeshow 四处使用新命名
  - _new_beewrite 调用 editor.set_doc_kind("markdown")
  - _new_word_doc 调用 editor.set_doc_kind("word")
  - _open_text_file 设置 markdown 类型并记录路径
  - _open_docx_file 改用 _new_word_doc() 并设置 word 类型

v5.0.1 修复（P0-6）：
  - notify_self_save / _is_self_save 从单文件记录改为多文件时间戳 dict
    原因：原实现只记一个文件路径，多文件保存时前一个文件的"自己保存"
    标记会被后一个文件覆盖，导致误弹"文件已被外部修改"对话框

v5.0.2 图片修复：
  - _open_text_file / _open_docx_file 打开文档后调用 set_current_file_path
    使后续粘贴/插入的图片保存到文档所在目录的 media/，而非 ~/media/

v5.0.3 修复（核心）：
  - 修正 _open_docx_file.on_result 的调用顺序：
      BUG：原顺序 set_content → _switch_mode → set_current_file_path
           导致 _switch_mode 内 set_markdown 解析 ![](相对路径) 时
           rich_editor._current_file_dir 仍是默认 ~/，
           图片找不到 → 插入 [图片缺失] 占位文字 → 保存后图片彻底丢失
      FIX：先 set_current_file_path（同步目录），
           再 set_content / _switch_mode（加载内容并解析图片）
  - _open_text_file 同步调整（一致性）

v5.0.4：
  - 本文件无改动（图片段落居中修复在 beewrite_rich_editor.py /
    beewrite_export_mixin.py 里）

v5.0.5 修复：
  - set_global_status 改用 self._status_timer（QTimer(self) 绑定生命周期），
    替代原来的 QTimer.singleShot(lambda: ...)
    原因：singleShot 不绑定控件生命周期，窗口关闭后定时器回调仍会执行，
          status_label 已析构时抛 RuntimeError:
          "Internal C++ object (PySide6.QtWidgets.QLabel) already deleted"
  - 新增 _reset_status_text 辅助方法，带 RuntimeError 保护
  - 新增 try/except 包裹 status_label.setText，防止关闭期间调用崩溃
"""
import os
import sys
import time
import logging
import subprocess
from pathlib import Path
from datetime import datetime

from PySide6.QtWidgets import (
    QMainWindow, QStatusBar, QLabel, QMessageBox, QFileDialog,
    QDialog, QVBoxLayout, QTextEdit, QWidget, QToolBar, QToolButton, QMenu, QApplication,
    QListWidget, QListWidgetItem, QDialogButtonBox, QAbstractItemView, QPlainTextEdit,
)
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtCore import Qt, QTimer, Signal, QFileSystemWatcher, QSize, QSettings

from beeoffice.tab_manager import TabManager
from beeoffice.settings import AppSettings
from beeoffice.theme import Theme
from beeoffice.icon import create_app_icon
from beeoffice.i18n import tr, set_language
from beeoffice.async_task import AsyncTaskManager
from beeoffice.ribbon_icons import ribbon_icon


TEXT_EXTENSIONS = (".md", ".txt")
SHEET_EXTENSIONS = (".csv", ".xlsx", ".xls")
AUTOSAVE_INTERVAL_MS = 60 * 1000
CTRL_LONG_PRESS_SECONDS = 1.0
RESTORE_SESSION_DELAY_MS = 100
FIRST_RUN_CHECK_DELAY_MS = 900
# 自己保存后多少秒内忽略 fileChanged 信号
SELF_SAVE_IGNORE_SECONDS = 2.0
# 自己保存记录的过期清理阈值（秒）——超过此值从 dict 中移除
SELF_SAVE_RECORD_TTL = 10.0


class BeeApp(QMainWindow):
    """蜜蜂办公主窗口"""

    status_message = Signal(str)

    def __init__(self):
        super().__init__()

        self.settings = AppSettings()
        Theme.set_theme(self.settings.theme)
        Theme.set_high_contrast(getattr(self.settings, "high_contrast", False))
        Theme.set_accent(self.settings.accent_color)
        set_language(self.settings.language)

        self.setWindowTitle(tr("app.title"))
        self.resize(*self.settings.window_size)
        self.setWindowIcon(create_app_icon())

        self.plugins = []
        self.plugin_manager = None
        self._modules_loaded = False

        self.tab_manager = TabManager(self)
        self.setCentralWidget(self.tab_manager)

        from beeoffice.menus import setup_menus
        setup_menus(self)
        self._build_quick_access_bar()
        self.tab_manager.currentChanged.connect(self._update_main_chrome)
        QTimer.singleShot(0, self._update_main_chrome)

        self.status = QStatusBar()
        self.status_label = QLabel(tr("app.ready"))
        self.status.addWidget(self.status_label)
        self.setStatusBar(self.status)

        self._apply_theme()

        self._sync_worker = None
        self.mobile_server = None
        self._shortcuts_dlg = None
        self._onboarding_overlay = None

        self.file_watcher = QFileSystemWatcher(self)
        self.file_watcher.fileChanged.connect(self._on_file_changed)
        self._last_file_change_prompt = None
        # P0-6：多文件自己保存记录 {path: timestamp}
        # 原实现只记一个文件，多文件保存时容易误弹"外部修改"对话框
        self._recent_self_saves = {}

        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self._autosave)
        self.autosave_timer.start(AUTOSAVE_INTERVAL_MS)
        try:
            from beeoffice.recovery import RecoveryStore
            self._recovery_store = RecoveryStore()
            import os as _os
            self._close_guard_enabled = _os.environ.get("BEEOFFICE_DISABLE_RECOVERY") != "1"
            if _os.environ.get("BEEOFFICE_DISABLE_RECOVERY") != "1":
                QTimer.singleShot(1500, self._check_recovery)
        except Exception as e:  # noqa: BLE001
            logging.warning(f"初始化恢复快照失败: {e}")
            self._recovery_store = None

        # v5.0.5：状态栏文字重置定时器
        # 使用 QTimer(self) 而非 QTimer.singleShot，
        # 因为 singleShot 不绑定控件生命周期，
        # 窗口关闭后回调仍会执行，导致 status_label 已析构时崩溃。
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._reset_status_text)

        self._ctrl_pressed_time = 0.0
        self._ctrl_timer = QTimer(self)
        self._ctrl_timer.setInterval(100)
        self._ctrl_timer.timeout.connect(self._check_ctrl_press)

        QShortcut(QKeySequence("Ctrl+W"), self).activated.connect(
            self.tab_manager.close_current_tab
        )
        QShortcut(QKeySequence("Ctrl+Tab"), self).activated.connect(self._next_tab)
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self).activated.connect(
            self._prev_tab
        )

        QTimer.singleShot(50, self._lazy_load_modules)
        QTimer.singleShot(RESTORE_SESSION_DELAY_MS, self._restore_session)
        QTimer.singleShot(FIRST_RUN_CHECK_DELAY_MS, self._check_first_run)
        QTimer.singleShot(3000, self._check_auto_sync)

    # ==================================================================
    # 标签命名
    # ==================================================================
    def _make_tab_title(self, prefix: str) -> str:
        """
        生成不重复的标签标题：
          - 时间戳精确到秒
          - 若同名已存在，自动追加 (2) / (3) ...
        """
        base = f"{prefix}-{datetime.now().strftime('%H%M%S')}"
        existing = {
            self.tab_manager.tabText(i)
            for i in range(self.tab_manager.count())
        }
        if base not in existing:
            return base
        n = 2
        while f"{base}({n})" in existing:
            n += 1
        return f"{base}({n})"

    # ==================================================================
    # 自己保存通知（P0-6 修复）
    # ==================================================================
    def notify_self_save(self, path: str):
        """
        由 beewrite 保存成功后调用，标记"某文件是自己刚写的"。
        在 SELF_SAVE_IGNORE_SECONDS 秒内的 fileChanged 信号将被忽略。

        P0-6：用 dict 记录多个文件，避免多文件保存互相覆盖。

        :param path: 刚保存的文件路径
        """
        now = time.time()
        self._recent_self_saves[str(path)] = now
        # 顺手清理过期记录，避免 dict 无限增长
        self._recent_self_saves = {
            p: t for p, t in self._recent_self_saves.items()
            if now - t < SELF_SAVE_RECORD_TTL
        }

    def _is_self_save(self, path: str) -> bool:
        """判断 path 是否为自己刚保存的文件（在忽略窗口内）"""
        ts = self._recent_self_saves.get(str(path), 0)
        return (time.time() - ts) < SELF_SAVE_IGNORE_SECONDS

    def sync_tab_title(self, widget, path: str):
        """
        同步某标签的标题为文件名，并刷新窗口标题。

        :param widget: 标签内的 widget
        :param path: 文件路径
        """
        try:
            idx = self.tab_manager.indexOf(widget)
            if idx < 0:
                return
            name = Path(path).name
            # 保留文档类型前缀图标
            doc_kind = getattr(widget, "_doc_kind", "markdown")
            if doc_kind == "word":
                prefix = "📝 "
            elif doc_kind == "markdown":
                prefix = "📝 "
            else:
                prefix = ""
            self.tab_manager.setTabText(idx, f"{prefix}{name}")
            # 如果是当前标签，同步窗口标题
            if idx == self.tab_manager.currentIndex():
                self.setWindowTitle(tr("auto.app.146cba16", "{prefix}{name} - 🐝 蜜蜂办公").format(prefix=prefix, name=name))
        except Exception as e:
            logging.error(f"同步标签标题失败: {e}")

    # ==================================================================
    # 事件处理
    # ==================================================================
    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Control:
            self._ctrl_pressed_time = time.time()
            if not self._ctrl_timer.isActive():
                self._ctrl_timer.start()
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Control:
            self._ctrl_timer.stop()
            if time.time() - self._ctrl_pressed_time > CTRL_LONG_PRESS_SECONDS:
                self._show_shortcuts_overlay()
        super().keyReleaseEvent(event)

    def _check_ctrl_press(self):
        if time.time() - self._ctrl_pressed_time > CTRL_LONG_PRESS_SECONDS:
            self._ctrl_timer.stop()
            self._show_shortcuts_overlay()

    def _show_shortcuts_overlay(self):
        try:
            from beeoffice.shortcuts import get_shortcut_help
        except Exception as e:
            logging.error(f"加载快捷键帮助失败: {e}")
            return

        if self._shortcuts_dlg is not None:
            try:
                self._shortcuts_dlg.close()
            except Exception:
                pass
            self._shortcuts_dlg = None

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("dialog.shortcuts_title", "⌨️ 快捷键"))
        dlg.resize(400, 500)
        layout = QVBoxLayout(dlg)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(get_shortcut_help())
        layout.addWidget(text)
        dlg.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        dlg.show()

        self._shortcuts_dlg = dlg
        QTimer.singleShot(3000, self._close_shortcuts_overlay)

    def _close_shortcuts_overlay(self):
        if self._shortcuts_dlg is not None:
            try:
                self._shortcuts_dlg.close()
            except Exception:
                pass
            self._shortcuts_dlg = None

    # ==================================================================
    # 标签切换
    # ==================================================================
    def _next_tab(self):
        count = self.tab_manager.count()
        if count == 0:
            return
        current = self.tab_manager.currentIndex()
        self.tab_manager.setCurrentIndex((current + 1) % count)

    def _prev_tab(self):
        count = self.tab_manager.count()
        if count == 0:
            return
        current = self.tab_manager.currentIndex()
        self.tab_manager.setCurrentIndex((current - 1) % count)

    # ==================================================================
    # 文件监视
    # ==================================================================
    def _get_watched_paths(self):
        try:
            return set(self.tab_manager.get_open_file_paths())
        except Exception:
            return set(getattr(self.tab_manager, "_tab_file_paths", {}).values())

    def _on_file_changed(self, path):
        # 1. 只处理被监视的路径
        if path not in self._get_watched_paths():
            return

        # 2. 新增：忽略自己刚保存触发的 fileChanged
        if self._is_self_save(path):
            return

        # 3. 避免同一文件重复提示
        if self._last_file_change_prompt == path:
            return

        self._last_file_change_prompt = path
        QTimer.singleShot(
            2000, lambda: setattr(self, "_last_file_change_prompt", None)
        )

        reply = QMessageBox.question(
            self,
            tr("msg.file_changed_title", "文件已更改"),
            tr(
                "msg.file_changed",
                "{path}\n已在外部被修改，是否重新加载？",
            ).format(path=path),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply == QMessageBox.Yes:
            self._open_recent(path)

    def _add_file_watch(self, path):
        if path and path not in self.file_watcher.files():
            try:
                self.file_watcher.addPath(str(path))
            except Exception as e:
                logging.error(f"添加文件监视失败 {path}: {e}")

    # ==================================================================
    # 自动保存
    # ==================================================================
    def _snapshot_open_tabs(self):
        """把所有未保存的 Word/Markdown 标签写入恢复快照。"""
        if getattr(self, "_recovery_store", None) is None:
            return 0
        tabs = []
        for i in range(self.tab_manager.count()):
            widget = self.tab_manager.widget(i) if hasattr(self.tab_manager, "widget") else None
            if widget is None or not self._has_unsaved_changes(widget):
                continue
            kind = getattr(widget, "_doc_kind", "")
            if not kind:
                cls = type(widget).__name__.lower()
                if "beewrite" in cls or "word" in cls:
                    kind = "markdown"
            if kind not in ("word", "markdown"):
                continue
            try:
                content = self._get_widget_content(widget)
            except Exception:
                continue
            tabs.append({
                "kind": kind,
                "title": self.tab_manager.tabText(i) if hasattr(self.tab_manager, "tabText") else "",
                "path": getattr(widget, "_current_file_path", "") or "",
                "content": content,
            })
        if tabs:
            self._recovery_store.save(tabs)
        else:
            self._recovery_store.clear()
        return len(tabs)

    def _check_recovery(self):
        """启动时检查崩溃恢复快照。"""
        if getattr(self, "_recovery_store", None) is None:
            return
        data = self._recovery_store.load()
        if not data or not data.get("tabs"):
            return
        from PySide6.QtWidgets import QMessageBox
        tabs = data["tabs"]
        answer = QMessageBox.question(
            self, "恢复未保存内容",
            f"发现上次运行有 {len(tabs)} 个未保存文档。" + "\n\n是否恢复？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer == QMessageBox.Yes:
            restored = 0
            for tab in tabs:
                try:
                    kind = tab.get("kind")
                    if kind == "word":
                        widget = self._new_word_doc()
                    elif kind == "markdown":
                        widget = self._new_beewrite()
                    else:
                        continue
                    if widget is None:
                        widget = self.tab_manager.currentWidget()
                    if widget is None or not hasattr(widget, "set_content"):
                        continue
                    if hasattr(widget, "set_current_file_path") and tab.get("path"):
                        widget.set_current_file_path(tab["path"])
                    widget.set_content(tab.get("content") or "")
                    if kind == "word" and hasattr(widget, "_switch_mode"):
                        widget._switch_mode("rich_text")
                    if tab.get("path"):
                        widget._current_file_path = tab["path"]
                    restored += 1
                except Exception as e:
                    logging.warning(f"恢复文档失败: {e}")
            self.set_global_status(f"已恢复 {restored} 个未保存文档", 5000)
        self._recovery_store.clear()

    def _autosave(self):
        widget = self.tab_manager.currentWidget()
        if getattr(self, "_recovery_store", None) is not None:
            try:
                self._snapshot_open_tabs()
            except Exception as e:
                logging.warning(f"写入恢复快照失败: {e}")
        if widget is None:
            return
        if not (hasattr(widget, "save") and self._has_unsaved_changes(widget)):
            return
        # 未命名的新 BeeWrite 文档不要自动弹“另存为”，只依赖恢复快照；
        # 测试/插件假控件没有 _doc_kind，仍允许走原有 save() 行为。
        if (not getattr(widget, "_current_file_path", None)
                and getattr(widget, "_doc_kind", None)):
            return

        try:
            if widget.save():
                self.set_global_status(tr("msg.autosave_done", "已自动保存"), 3000)
                try:
                    self.tab_manager._tab_initial_content[id(widget)] = (
                        self._get_widget_content(widget)
                    )
                    self.tab_manager._mark_saved(widget)
                except Exception as e:
                    logging.error(f"更新自动保存状态失败: {e}")
        except Exception as e:
            logging.error(f"自动保存失败: {e}")

    def _has_unsaved_changes(self, widget):
        try:
            initial = self.tab_manager._tab_initial_content.get(id(widget), "")
        except Exception:
            initial = ""
        return self._get_widget_content(widget) != initial

    def _get_widget_content(self, widget):
        if hasattr(widget, "content"):
            try:
                return widget.content()
            except Exception:
                pass
        if hasattr(widget, "toPlainText"):
            try:
                return widget.toPlainText()
            except Exception:
                pass
        return ""

    # ==================================================================
    # 延迟加载
    # ==================================================================
    def _lazy_load_modules(self):
        try:
            from beeoffice.plugin_manager import PluginManager
            self.plugin_manager = PluginManager(self)
            self.plugin_manager.discover_plugins()
            self.plugins = self.plugin_manager.plugins
            self.plugin_manager.load_plugins()

            self._register_plugin_menus()

            # 精简版（BEEOFFICE_LITE）不含 QtWebEngine，蜜演插件会因
            # ImportError 被跳过。这里显式说明，避免用户以为程序坏了。
            names = " ".join(str(getattr(p, "name", "")) for p in self.plugins)
            if "beeshow" not in names.lower() and "蜜演" not in names:
                logging.info(
                    "蜜演未加载：当前为精简版（未打包 QtWebEngine），"
                    "其余模块不受影响"
                )
        except Exception as e:
            logging.error(f"加载插件失败: {e}")

        self._modules_loaded = True
        self.status_label.setText(tr("app.ready"))

        # 启动计时：main() 里把进程起点记在 _startup_t0 上，
        # 这里打印"真正可交互"的总耗时（窗口 show 之后的插件加载也计入）。
        try:
            t0 = getattr(self, "_startup_t0", None)
            if t0 is not None:
                logging.info(
                    f"启动完成（含插件加载）: "
                    f"{(time.perf_counter() - t0) * 1000:.0f}ms"
                )
        except Exception:
            pass

    def _register_plugin_menus(self):
        if not self.plugin_manager:
            return
        menu_bar = self.menuBar()
        for plugin in self.plugins:
            if hasattr(plugin, "register_menus"):
                try:
                    plugin.register_menus(menu_bar)
                except Exception as e:
                    logging.error(
                        f"插件 {getattr(plugin, 'name', '未知')} 注册菜单失败: {e}"
                    )

    # ==================================================================
    # 最近文件
    # ==================================================================
    def _update_recent_menu(self):
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()

        if not self.settings.recent_files:
            action = self.recent_menu.addAction(
                tr("menu.file.no_recent", "无最近文件")
            )
            action.setEnabled(False)
        else:
            for path in self.settings.recent_files:
                display = path if len(path) <= 64 else "…" + path[-61:]
                action = self.recent_menu.addAction(display)
                action.setToolTip(path)
                action.triggered.connect(
                    lambda checked=False, p=path: self._open_recent(p)
                )

        self.recent_menu.addSeparator()
        clear_action = self.recent_menu.addAction(
            tr("menu.file.clear_recent", "清除最近列表")
        )
        clear_action.triggered.connect(self._clear_recent)

    def _open_recent(self, path):
        if not Path(path).exists():
            from beeoffice.ui_dialogs import show_error

            show_error(
                self,
                tr("msg.file_not_found", "文件不存在"),
                tr("msg.file_not_found_detail", "无法找到文件：\n{path}").format(
                    path=path
                ),
                details=path,
            )
            if path in self.settings.recent_files:
                self.settings.recent_files.remove(path)
                self.settings.save()
                self._update_recent_menu()
            return

        ext = Path(path).suffix.lower()

        if ext in SHEET_EXTENSIONS:
            self._open_sheet_file(path)
        elif ext == ".docx":
            self._open_docx_file(path)
        elif ext in TEXT_EXTENSIONS:
            self._open_text_file(path)
        else:
            logging.warning(tr("auto.app.eb30832b", "不支持的文件类型: {ext}").format(ext=ext))

        self.settings.add_recent_file(path)
        self._update_recent_menu()

    def _open_sheet_file(self, path):
        self._new_beesheet()
        widget = self.tab_manager.currentWidget()
        if not hasattr(widget, "_read_sheet_file"):
            return

        self.set_global_status(
            tr("msg.loading_sheet", "正在加载表格..."), 0
        )

        def on_result(df):
            # 线程安全（P0）：文件在后台线程读取（_read_sheet_file 不含 Qt 调用），
            # 模型修改/弹框必须回到 GUI 线程（on_result 是队列连接，跑在主线程）。
            try:
                applied = widget._apply_imported_dataframe(df, path)
            except Exception as e:
                logging.error(f"应用表格数据失败: {e}")
                on_error(e)
                return
            if not applied:
                # 用户在"是否截断"里选了否，保留空表即可
                self.set_global_status(tr("app.ready", "就绪"), 3000)
                return
            self.tab_manager.set_tab_file_path(widget, path)
            self._add_file_watch(path)
            self.set_global_status(
                tr("msg.open_success", "已打开 {file}").format(
                    file=Path(path).name
                ),
                3000,
            )

        def on_error(err):
            QMessageBox.warning(
                self, tr("msg.open_failed", "打开失败"), str(err)
            )
            self.set_global_status(tr("msg.open_failed", "打开失败"), 3000)

        AsyncTaskManager.run(
            widget._read_sheet_file,
            path,
            on_result=on_result,
            on_error=on_error,
        )

    def _open_docx_file(self, path):
        """
        打开 .docx 文件（改用 _new_word_doc，直接是 Word 类型）

        v5.0.3 修复：调整调用顺序，确保 set_current_file_path 在
                      set_content / _switch_mode 之前被调用。

        原因：_switch_mode("rich_text") 内部会调 set_markdown()，
              解析 ![](相对路径) 时需要正确的 rich_editor._current_file_dir。
              若目录未同步，图片会被替换为 [图片缺失] 占位文字。
        """
        self._new_word_doc()
        widget = self.tab_manager.currentWidget()
        if not hasattr(widget, "set_content"):
            return

        self.set_global_status(
            tr("msg.loading_docx", "正在打开 Word 文档..."), 0
        )

        try:
            from beeoffice.plugins.bee_export import (
                import_from_docx, read_docx_sections,
                read_docx_header_footer_images_by_section,
                read_docx_footer_images_by_section,
            )
            docx_sections = read_docx_sections(path)
            hf_by_section = read_docx_header_footer_images_by_section(path)
            footer_imgs = read_docx_footer_images_by_section(path)
            for i, section in enumerate(docx_sections):
                if i < len(hf_by_section):
                    section.setdefault("settings", {})["header_images"] = hf_by_section[i]
                if i < len(footer_imgs):
                    section.setdefault("settings", {})["footer_images"] = footer_imgs[i]
            section_breaks = [s.get("paragraph_index") for s in docx_sections if s.get("paragraph_index") is not None]
        except Exception as e:
            logging.error(f"导入 bee_export 失败: {e}")
            # 损坏/不兼容 DOCX：尝试提取可读文本，避免完全打不开
            try:
                from beeoffice.docx_recovery import recover_plain_text
                recovered = recover_plain_text(path)
            except Exception:
                recovered = ""
            if recovered.strip():
                widget = self._new_word_doc()
                if widget is None:
                    widget = self.tab_manager.currentWidget()
                if widget is not None and hasattr(widget, "set_content"):
                    widget.set_content(recovered)
                    if hasattr(widget, "_switch_mode"):
                        try:
                            widget._switch_mode("rich_text")
                        except Exception:
                            pass
                    widget._doc_kind = "word"
                    # 不把恢复文档绑定到原损坏文件，避免用户保存时覆盖源文件
                    widget._current_file_path = ""
                    widget._recovered_from_corrupt = True
                    if hasattr(widget, "set_current_file_path"):
                        widget.set_current_file_path("")
                    self.set_global_status(
                        "DOCX 结构异常，已恢复可读文本；请另存为新文件", 6000
                    )
                    return
            QMessageBox.warning(
                self, tr("msg.open_failed", "打开失败"),
                f"{e}\n\n文件：{path}\n\n未能提取可读文本；"
                "请尝试用 Word/WPS 修复，或从备份恢复。",
            )
            return

        def on_result(md_content):
            # ============================================================
            # v5.0.3：先同步文件目录，再加载内容
            # ============================================================
            # 1. 先设置文档类型和路径
            widget._doc_kind = "word"
            widget._current_file_path = path
            # 2. 再同步到 rich_editor._current_file_dir
            #    （这一步必须在 set_content / _switch_mode 之前！）
            if hasattr(widget, "set_current_file_path"):
                widget.set_current_file_path(path)

            # 3. 现在目录已同步，加载内容
            #    _switch_mode 内部 set_markdown 解析 ![](相对路径) 时
            #    rich_editor._current_file_dir 已是正确目录
            widget.set_content(md_content)
            if hasattr(widget, "_switch_mode"):
                try:
                    widget._switch_mode("rich_text")
                except Exception as e:
                    logging.error(f"切换到富文本模式失败: {e}")
            if hasattr(widget, "_apply_imported_sections"):
                try:
                    widget._apply_imported_sections(docx_sections)
                except Exception as e:
                    logging.error(f"恢复 DOCX 分节失败: {e}")
            if hasattr(widget, "_apply_imported_toc_markers"):
                try:
                    widget._apply_imported_toc_markers()
                except Exception as e:
                    logging.error(f"恢复 DOCX TOC 域失败: {e}")
            # 恢复页眉/页脚/首页/奇偶页配置（P0 硬化）
            try:
                from beeoffice.plugins.bee_export import read_docx_header_footer
                meta = read_docx_header_footer(path)
                widget._header_text = meta.get("header", "")
                widget._footer_text = meta.get("footer", "")
                widget._different_first_page = meta.get("different_first_page", False)
                widget._header_first_text = meta.get("header_first", "")
                widget._odd_even_pages = meta.get("odd_even_pages", False)
                widget._header_even_text = meta.get("header_even", "")
                widget._footer_even_text = meta.get("footer_even", "")
                from beeoffice.plugins.bee_export import (
                    read_docx_page_settings, read_docx_table_styles,
                    read_docx_header_footer_images,
                )
                widget._page_settings.update(read_docx_page_settings(path))
                widget._docx_table_styles = read_docx_table_styles(path)
                hf_imgs = read_docx_header_footer_images(path)
                widget._header_images = hf_imgs
                widget._footer_images = []
            except Exception as e:
                logging.error(f"恢复 DOCX 页眉页脚/页面设置失败: {e}")

            if hasattr(widget, "_enter_paged_edit"):
                widget._enter_paged_edit()

            # 3.5 恢复旁挂的批注 / 书签（P0：此前只写不读，重开即丢）
            if hasattr(widget, "load_annotations"):
                widget.load_annotations(path)
            try:
                from beeoffice.plugins.beewrite_docx_comments import read_comments_from_docx
                native_comments = read_comments_from_docx(path)
                if native_comments and hasattr(widget, "_load_native_comments"):
                    widget._load_native_comments(native_comments)
            except Exception as e:
                logging.warning(f"导入 DOCX 原生批注失败（已忽略）: {e}")

            # 4. 收尾
            if hasattr(widget, "_update_save_btn_text"):
                widget._update_save_btn_text()
            self.tab_manager.set_tab_file_path(widget, path)
            self._add_file_watch(path)
            # 同步标签标题为文件名
            self.sync_tab_title(widget, path)
            self.set_global_status(
                tr("msg.open_success", "已打开 {file}").format(
                    file=Path(path).name
                ),
                3000,
            )

        def on_error(err):
            QMessageBox.warning(
                self, tr("msg.open_failed", "打开失败"), str(err)
            )
            self.set_global_status(tr("msg.open_failed", "打开失败"), 3000)

        extra = {"section_breaks": section_breaks} if section_breaks else {}
        AsyncTaskManager.run(
            import_from_docx,
            path,
            on_result=on_result,
            on_error=on_error,
            **extra,
        )

    def _open_text_file(self, path):
        """
        打开 .md / .txt 文件

        v5.0.3：与 _open_docx_file 一致，先同步路径再加载内容
                （防御性一致，避免未来改动引入 bug）
        """
        self._new_beewrite()
        widget = self.tab_manager.currentWidget()
        if not hasattr(widget, "set_content"):
            return

        content = None
        for enc in ("utf-8", "gbk", "gb2312", "latin-1"):
            try:
                with open(path, "r", encoding=enc) as f:
                    content = f.read()
                break
            except UnicodeDecodeError:
                continue
            except Exception as e:
                logging.error(f"读取文件失败 {path} ({enc}): {e}")
                continue

        if content is None:
            QMessageBox.warning(
                self,
                tr("msg.open_failed", "打开失败"),
                tr("msg.encoding_failed", "无法识别文件编码：\n{path}").format(
                    path=path
                ),
            )
            return

        # ============================================================
        # v5.0.3：先同步文件目录，再加载内容
        # ============================================================
        # 1. 先设置文档类型和路径
        widget._doc_kind = "markdown"
        widget._current_file_path = path
        # 2. 再同步到 rich_editor._current_file_dir
        if hasattr(widget, "set_current_file_path"):
            widget.set_current_file_path(path)

        # 3. 加载内容
        widget.set_content(content)

        # 3.5 恢复旁挂的批注 / 书签（P0：此前只写不读，重开即丢）
        if hasattr(widget, "load_annotations"):
            widget.load_annotations(path)

        # 4. 收尾
        if hasattr(widget, "_update_save_btn_text"):
            widget._update_save_btn_text()
        self.tab_manager.set_tab_file_path(widget, path)
        self._add_file_watch(path)
        # 同步标签标题为文件名
        self.sync_tab_title(widget, path)

    def _clear_recent(self):
        self.settings.recent_files = []
        self.settings.save()
        self._update_recent_menu()

    # ==================================================================
    # 会话恢复
    # ==================================================================
    def _restore_session(self):
        if not self.settings.open_tabs:
            return

        existing = [p for p in self.settings.open_tabs if Path(p).exists()]
        if not existing:
            return

        preview = "\n".join(f"• {Path(p).name}" for p in existing[:5])
        if len(existing) > 5:
            preview += "\n..."

        reply = QMessageBox.question(
            self,
            tr("msg.restore_session_title", "恢复会话"),
            tr(
                "msg.restore_session",
                "上次有 {count} 个文件未关闭，是否恢复？",
            ).format(count=len(existing)) + "\n\n" + preview,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply == QMessageBox.Yes:
            for filepath in existing:
                self._open_recent(filepath)

    # ==================================================================
    # 命令面板
    # ==================================================================
    def show_command_palette(self):
        from beeoffice.commands import build_command_palette
        palette = build_command_palette(self)
        palette.exec()

    # ==================================================================
    # 新建文档
    # ==================================================================
    def _new_beewrite(self):
        """新建蜜写文档（保存为 .md）"""
        from beeoffice.plugins.beewrite import BeeWriteEditor
        editor = BeeWriteEditor()
        editor.set_doc_kind("markdown")
        self.tab_manager.addTab(editor, self._make_tab_title("📝 蜜写"))
        self.tab_manager.setCurrentWidget(editor)
        return editor

    def _new_word_doc(self):
        """新建 Word 文档（保存为 .docx）"""
        from beeoffice.plugins.beewrite import BeeWriteEditor
        editor = BeeWriteEditor()
        editor.set_doc_kind("word")
        if hasattr(editor, "set_content"):
            editor.set_content(
                tr("msg.new_doc_content", "# 新建文档\n\n在此输入内容...")
            )
        if hasattr(editor, "_switch_mode"):
            try:
                editor._switch_mode("rich_text")
            except Exception as e:
                logging.error(f"切换到富文本模式失败: {e}")
        if hasattr(editor, "_enter_paged_edit"):
            editor._enter_paged_edit()

        self.tab_manager.addTab(editor, self._make_tab_title("📝 Word"))
        self.tab_manager.setCurrentWidget(editor)
        self.set_global_status(tr("msg.word_created", "Word 文档已创建"), 5000)
        return editor

    def _new_beesheet(self):
        """新建蜜算表格"""
        from beeoffice.plugins.beesheet import BeeSheetView
        sheet = BeeSheetView()
        self.tab_manager.addTab(sheet, self._make_tab_title("📊 蜜算"))
        self.tab_manager.setCurrentWidget(sheet)
        return sheet

    def _new_beeshow(self):
        """新建蜜演幻灯片"""
        from beeoffice.ppt_guard import ppt_available

        if not ppt_available():
            QMessageBox.warning(
                self,
                tr("auto.app.ppt_unavailable_title", "蜜演暂不可用"),
                tr(
                    "auto.app.ppt_unavailable",
                    "当前桌面会话无法初始化 QtWebEngine，创建蜜演会让整个应用退出，"
                    "已阻止本次创建。\n\n"
                    "请从普通 Windows 桌面启动；如仍失败，请附 app.log 与终端 stderr。",
                ),
            )
            return None

        from beeoffice.plugins.beeshow import BeeShowView
        show = BeeShowView()
        self.tab_manager.addTab(show, self._make_tab_title("🎥 蜜演"))
        self.tab_manager.setCurrentWidget(show)
        return show

    # ==================================================================
    # 保存
    # ==================================================================
    def _save_current(self):
        widget = self.tab_manager.currentWidget()
        if widget is None:
            return

        if hasattr(widget, "save"):
            try:
                if widget.save():
                    try:
                        self.tab_manager._mark_saved(widget)
                    except Exception:
                        pass
                    # 保存成功后同步标签标题
                    path = getattr(widget, "_current_file_path", None)
                    if path:
                        self.sync_tab_title(widget, path)
                    self.status_label.setText(tr("msg.saved", "已保存"))
                else:
                    self.status_label.setText(tr("msg.save_failed", "保存失败"))
            except Exception as e:
                logging.error(f"保存失败: {e}")
                self.status_label.setText(tr("msg.save_failed", "保存失败"))
        elif hasattr(widget, "_export_xlsx"):
            widget._export_xlsx()

    def _save_as_current(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "save_as"):
            widget.save_as()
            # 保存后同步标题
            path = getattr(widget, "_current_file_path", None)
            if path:
                self.sync_tab_title(widget, path)

    def _save_as_template(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "save_as_template"):
            widget.save_as_template()

    def _open_pdf_toolbox_extra(self):
        """PDF 书签管理 + 图片签名（在远端页面工具之外的增量能力）。"""
        from beeoffice.plugins.pdf_toolbox_dialog import PdfToolboxDialog

        PdfToolboxDialog(self).exec()

    def _open_macro_console(self):
        """宏控制台：白名单命令 + 审计日志。"""
        from beeoffice.plugins.macro_console_dialog import MacroConsoleDialog

        MacroConsoleDialog(self).exec()

    # ==================================================================
    # 导出
    # ==================================================================
    def _run_async_export(self, fn, *args, success_msg, failure_msg, status_text):
        self.set_global_status(status_text, 0)

        def on_result(success):
            if success:
                QMessageBox.information(self, tr("msg.success", "完成"), success_msg)
                self.set_global_status(tr("msg.export_complete", "导出完成"), 3000)
            else:
                QMessageBox.warning(self, tr("msg.failed", "失败"), failure_msg)
                self.set_global_status(tr("msg.export_failed", "导出失败"), 3000)

        def on_error(err):
            QMessageBox.warning(self, tr("msg.failed", "失败"), str(err))
            self.set_global_status(tr("msg.export_failed", "导出失败"), 3000)

        AsyncTaskManager.run(fn, *args, on_result=on_result, on_error=on_error)

    def _export_docx(self):
        widget = self.tab_manager.currentWidget()
        if not hasattr(widget, "get_rendered_content"):
            QMessageBox.warning(
                self,
                tr("msg.hint", "提示"),
                tr("msg.export_docx_unsupported", "当前文档不支持导出 DOCX"),
            )
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export_word", "导出 Word"),
            "document.docx",
            "Word (*.docx)",
        )
        if not path:
            return

        from beeoffice.plugins.bee_export import export_to_docx
        content = widget.get_rendered_content()

        self._run_async_export(
            export_to_docx,
            content,
            path,
            success_msg=tr("msg.export_saved", "已导出:\n{path}").format(path=path),
            failure_msg=tr("msg.export_failed", "导出失败"),
            status_text=tr("msg.exporting_docx", "正在导出 Word 文档..."),
        )

    def _export_pdf(self):
        widget = self.tab_manager.currentWidget()
        if not hasattr(widget, "get_rendered_content"):
            QMessageBox.warning(
                self,
                tr("msg.hint", "提示"),
                tr("msg.export_pdf_unsupported", "当前文档不支持导出 PDF"),
            )
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export_pdf", "导出 PDF"),
            "document.pdf",
            "PDF (*.pdf)",
        )
        if not path:
            return

        from beeoffice.plugins.bee_export import export_to_pdf
        content = widget.get_rendered_content()

        self._run_async_export(
            export_to_pdf,
            content,
            path,
            success_msg=tr("msg.export_saved", "已导出:\n{path}").format(path=path),
            failure_msg=tr(
                "msg.export_need_weasyprint", "导出失败，可能需要 WeasyPrint"
            ),
            status_text=tr("msg.exporting_pdf", "正在导出 PDF..."),
        )

    def _export_html(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "export_html"):
            widget.export_html()

    def _find_current(self):
        widget = self.tab_manager.currentWidget()
        if widget is None:
            return

        if hasattr(widget, "find_bar"):
            editor = widget.editor if hasattr(widget, "editor") else None
            try:
                widget.find_bar.show_for_editor(editor)
            except Exception as e:
                logging.error(f"打开查找栏失败: {e}")
        else:
            QMessageBox.information(
                self,
                tr("dialog.find_title", "查找"),
                tr("msg.find_not_supported", "当前文档不支持查找替换功能。"),
            )

    # ==================================================================
    # 模板
    # ==================================================================
    def _show_template_picker(self):
        from beeoffice.templates import show_template_picker
        show_template_picker(self)

    def _generate_report(self):
        widget = self.tab_manager.currentWidget()
        if not hasattr(widget, "get_rendered_content"):
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export_report", "导出报告"),
            tr("auto.app.d6d0f8de", "报告.pdf"),
            "PDF (*.pdf)",
        )
        if not path:
            return

        from beeoffice.plugins.bee_export import export_to_pdf
        if export_to_pdf(widget.get_rendered_content(), path):
            QMessageBox.information(
                self,
                tr("msg.success", "成功"),
                tr("msg.export_saved", "已保存:\n{path}").format(path=path),
            )
        else:
            QMessageBox.warning(
                self,
                tr("msg.failed", "失败"),
                tr("msg.export_need_weasyprint", "需要 WeasyPrint"),
            )

    def _link_sheet_to_write(self):
        sheet_widget, sheet_name = None, ""
        for i in range(self.tab_manager.count()):
            w = self.tab_manager.widget(i)
            if hasattr(w, "model") and hasattr(w.model, "df"):
                sheet_widget = w
                sheet_name = self.tab_manager.tabText(i).replace("📊 ", "")
                break

        if not sheet_widget:
            QMessageBox.information(
                self,
                tr("msg.hint", "提示"),
                tr("msg.no_sheet", "请先打开蜜算表格"),
            )
            return

        write_widget = None
        for i in range(self.tab_manager.count()):
            w = self.tab_manager.widget(i)
            if hasattr(w, "register_sheet_source"):
                write_widget = w
                break
        if not write_widget:
            write_widget = self._new_beewrite()

        if hasattr(write_widget, "register_sheet_source"):
            write_widget.register_sheet_source(sheet_name, sheet_widget.model.df)

        self.tab_manager.setCurrentWidget(write_widget)

    # ==================================================================
    # 帮助
    # ==================================================================
    def _show_shortcuts(self):
        from beeoffice.shortcuts import get_shortcut_help
        editor = self._new_beewrite()
        if hasattr(editor, "set_content"):
            editor.set_content(get_shortcut_help())

    def show_about(self):
        from beeoffice.__version__ import (
            __version__,
            __author__,
            __email__,
            __slogan__,
        )
        QMessageBox.about(
            self,
            tr("dialog.about_title", "关于蜜蜂办公"),
            tr("auto.app.ca83dd76", "<h2 style='color:#FFB300;'>🐝 蜜蜂办公 BeeOffice</h2><p><b>{0} {1}</b></p><p>{2}</p><br><p>{3}：{4}</p><p>{5}：{6}</p>").format(tr('about.version', '版本'), __version__, __slogan__, tr('about.author', '开发者'), __author__, tr('about.email', '联系邮箱'), __email__),
        )

    def show_free_scope(self):
        """免费版边界说明：免费、本地、无账号、不支持范围。"""
        text = (
            "<h3>🐝 蜜蜂办公 BeeOffice · 免费版</h3>"
            "<p><b>免费、本地、无账号、无广告、无遥测。</b></p>"
            "<p><b>适合：</b>本地打开/编辑/导出常见文档，简单表格、演示、PDF 处理。</p>"
            "<p><b>不承诺：</b></p>"
            "<ul>"
            "<li>与 Microsoft Office / WPS 像素级一致；</li>"
            "<li>完整 Word 修订/复杂排版；</li>"
            "<li>Excel 透视表/宏/VBA；</li>"
            "<li>PPT 完整母版/动画编辑；</li>"
            "<li>OCR、法律级电子签名、云协作、移动端。</li>"
            "</ul>"
            "<p>当前为 <b>Unsigned Beta</b>，SmartScreen 可能提示；"
            "请从 GitHub Releases 下载并核对 SHA256。</p>"
        )
        QMessageBox.information(self, "免费版说明 / 边界", text)

    # ==================================================================
    # 主题
    # ==================================================================
    def _toggle_theme(self, checked):
        mode = "dark" if checked else "light"
        Theme.set_theme(mode)
        self.settings.theme = mode
        self.settings.save()
        self._apply_theme()

    def _toggle_high_contrast(self, checked):
        self.settings.high_contrast = bool(checked)
        self.settings.save()
        Theme.set_high_contrast(bool(checked))
        self._apply_theme()

    def _set_accent(self, accent_name):
        Theme.set_accent(accent_name)
        self.settings.accent_color = accent_name
        self.settings.save()
        self._apply_theme()

    def _build_quick_access_bar(self):
        """WPS 风格快捷工具栏：文件入口 + 新建/打开/保存/命令面板。"""
        bar = QToolBar("快捷工具栏", self)
        self.quick_toolbar = bar
        bar.setObjectName("WpsQuickBar")
        bar.setMovable(False)
        bar.setIconSize(QSize(18, 18))
        bar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.TopToolBarArea, bar)

        accent = Theme.tokens().get("accent", "#E67E22")
        file_btn = QToolButton()
        file_btn.setText("文件")
        file_btn.setPopupMode(QToolButton.InstantPopup)
        file_btn.setStyleSheet(
            f"QToolButton{{background:{accent};color:white;font-weight:bold;"
            "padding:5px 16px;border:none;border-radius:4px;}"
            "QToolButton:pressed{background:#C0392B;}"
        )
        file_menu = QMenu(file_btn)
        file_menu.addAction("新建文档", self._new_beewrite)
        file_menu.addAction("新建表格", self._new_beesheet)
        file_menu.addAction("打开", self.tab_manager.open_file)
        file_menu.addSeparator()
        file_menu.addAction("保存", self._save_current)
        file_menu.addAction("另存为", self._save_as_current)
        file_menu.addSeparator()
        file_menu.addAction("命令面板", self.show_command_palette)
        file_btn.setMenu(file_menu)
        bar.addWidget(file_btn)
        bar.addSeparator()

        self._quick_settings = QSettings("BeeOffice", "QuickBar")
        self._quick_actions = {}
        for key, text, icon, slot, shortcut in (
            ("new", "新建", "new", self._new_beewrite, "Ctrl+N"),
            ("open", "打开", "open", self.tab_manager.open_file, "Ctrl+O"),
            ("save", "保存", "save", self._save_current, "Ctrl+S"),
            ("command", "命令面板", "command", self.show_command_palette, "Ctrl+Shift+P"),
            ("print", "打印", "print", self._print_current, "Ctrl+P"),
            ("share", "分享", "export", self._share_current, ""),
        ):
            act = QAction(ribbon_icon(icon), text, self)
            if shortcut:
                act.setToolTip(f"{text}（{shortcut}）")
            act.triggered.connect(slot)
            bar.addAction(act)
            self._quick_actions[key] = (act, text)

        self._quick_end_sep = bar.addSeparator()

        # 快捷栏自定义：勾选/取消按钮，QSettings 记忆
        gear = QToolButton()
        gear.setText("⚙")
        gear.setToolTip("自定义快捷工具栏")
        gear.setPopupMode(QToolButton.InstantPopup)
        gear_menu = QMenu(gear)
        for key, (act, text) in self._quick_actions.items():
            check = QAction(text, gear)
            check.setCheckable(True)
            check.setChecked(bool(self._quick_settings.value(
                f"visible/{key}", True, type=bool
            )))
            act.setVisible(check.isChecked())
            check.toggled.connect(
                lambda checked, k=key, a=act: self._toggle_quick_action(k, a, checked)
            )
            gear_menu.addAction(check)
        gear_menu.addSeparator()
        gear_menu.addAction("调整顺序…", self._customize_quick_order)
        gear.setMenu(gear_menu)
        bar.addWidget(gear)
        saved_order = self._quick_settings.value("order", [], type=list) or []
        ordered = [k for k in saved_order if k in self._quick_actions]
        for key in ordered:
            bar.removeAction(self._quick_actions[key][0])
        for key in ordered:
            bar.insertAction(self._quick_end_sep, self._quick_actions[key][0])

    def _customize_quick_order(self):
        """拖拽调整快捷按钮顺序并持久化。"""
        keys = list(self._quick_actions.keys())
        saved = self._quick_settings.value("order", keys, type=list) or []
        order = [k for k in saved if k in keys]
        order += [k for k in keys if k not in order]

        dlg = QDialog(self)
        dlg.setWindowTitle("调整快捷工具栏顺序")
        layout = QVBoxLayout(dlg)
        lst = QListWidget(dlg)
        lst.setDragDropMode(QAbstractItemView.InternalMove)
        for key in order:
            item = QListWidgetItem(self._quick_actions[key][1])
            item.setData(Qt.UserRole, key)
            lst.addItem(item)
        layout.addWidget(lst)
        btns = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dlg
        )
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        layout.addWidget(btns)
        if dlg.exec() != QDialog.Accepted:
            return
        new_order = [lst.item(i).data(Qt.UserRole) for i in range(lst.count())]
        self._quick_settings.setValue("order", new_order)
        for key in new_order:
            act = self._quick_actions[key][0]
            self.quick_toolbar.removeAction(act)
            self.quick_toolbar.insertAction(self._quick_end_sep, act)

    def _toggle_quick_action(self, key, action, visible):
        action.setVisible(visible)
        self._quick_settings.setValue(f"visible/{key}", visible)

    def _print_current(self):
        """打印当前标签页；不支持时给出提示。"""
        widget = self.tab_manager.currentWidget()
        for name in ("_print_preview", "print_preview"):
            fn = getattr(widget, name, None)
            if callable(fn):
                try:
                    fn()
                    return
                except Exception as e:  # noqa: BLE001
                    logging.error(f"打印失败: {e}")
                    break
        QMessageBox.information(self, "打印", "当前页面暂不支持打印预览。")

    def _share_current(self):
        """分享当前文件：复制路径到剪贴板；未保存时提示先保存。"""
        widget = self.tab_manager.currentWidget()
        path = getattr(widget, "_current_file_path", None)
        if not path:
            QMessageBox.information(self, "分享", "请先保存当前文档，再分享文件。")
            return
        QApplication.clipboard().setText(str(path))
        self.set_global_status(f"已复制文件路径：{path}", 3000)

    def _update_main_chrome(self, *_):
        """文档标签页使用自身 Ribbon 时隐藏主菜单和主快捷栏，扩大编辑区。"""
        try:
            current = self.tab_manager.currentWidget()
        except Exception:
            current = None
        is_welcome = isinstance(current, QPlainTextEdit)
        show = is_welcome or self.tab_manager.count() == 0
        try:
            self.menuBar().setVisible(show)
        except Exception:
            pass
        if hasattr(self, "quick_toolbar"):
            self.quick_toolbar.setVisible(show)

    def _apply_theme(self):
        self.setStyleSheet(Theme.get_stylesheet())
        for widget in self.findChildren(QWidget):
            if hasattr(widget, "apply_theme"):
                try:
                    widget.apply_theme()
                except Exception:
                    pass

    def _switch_language(self, lang_code):
        set_language(lang_code)
        self.settings.language = lang_code
        self.settings.save()
        QMessageBox.information(
            self,
            tr("dialog.language_switch", "语言切换"),
            tr("msg.language_switched", "语言已切换，请重启应用。"),
        )

    # ==================================================================
    # 状态栏
    # ==================================================================
    def set_global_status(self, message, timeout=0):
        """
        设置状态栏消息。

        timeout > 0 时，超时后自动恢复为 "就绪"。

        v5.0.5 修复：
          - 改用 self._status_timer（QTimer(self) 绑定生命周期），
            替代原来的 QTimer.singleShot(lambda: ...)
          - 原实现 singleShot 不绑定控件生命周期，
            窗口关闭后回调仍会执行，导致 status_label 已析构时抛
            RuntimeError: Internal C++ object already deleted
          - setText 也加 try/except 保护，防止关闭瞬间调用
        """
        try:
            self.status_label.setText(message)
        except RuntimeError:
            # 窗口已销毁，忽略
            return

        self._status_timer.stop()
        if timeout > 0:
            self._status_timer.start(timeout)

    def _reset_status_text(self):
        """
        状态栏超时恢复为"就绪"。

        v5.0.5 新增：由 self._status_timer 触发，
        带 RuntimeError 保护，防止控件已析构时崩溃。
        """
        try:
            self.status_label.setText(tr("app.ready"))
        except RuntimeError:
            pass

    # ==================================================================
    # 首次运行引导
    # ==================================================================
    def _check_first_run(self):
        if self.settings.has_completed_onboarding:
            return
        try:
            from beeoffice.plugins.onboarding import (
                OnboardingOverlay,
                get_default_steps,
            )
            steps = get_default_steps(self)
            if not steps:
                return
            overlay = OnboardingOverlay(self)
            overlay.finished.connect(self._on_onboarding_finished)
            overlay.set_steps(steps)
            overlay.show()
            self._onboarding_overlay = overlay
        except Exception as e:
            logging.error(f"加载引导失败: {e}")

    def _on_onboarding_finished(self):
        self.settings.has_completed_onboarding = True
        self.settings.save()
        self._onboarding_overlay = None

    # ==================================================================
    # PDF 批注
    # ==================================================================
    def check_for_updates(self):
        """检查 GitHub Releases 是否有新版本（不自动安装）。"""
        from beeoffice.__version__ import __version__
        from beeoffice.update_checker import UpdateError, check_for_update

        try:
            info = check_for_update(__version__)
        except UpdateError as e:
            QMessageBox.warning(self, tr("msg.update_check_failed", "检查更新失败"), str(e))
            return
        if info is None:
            QMessageBox.information(
                self,
                tr("msg.update_none", "已是最新版本"),
                tr("msg.update_none_detail", "当前版本：{version}").format(version=__version__),
            )
            return
        reply = QMessageBox.question(
            self,
            tr("msg.update_available", "发现新版本"),
            tr("msg.update_available_detail",
               "当前版本：{current}\n最新版本：{latest}\n\n是否打开下载页面？").format(
                current=__version__, latest=info.version),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply == QMessageBox.Yes and info.html_url:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(info.html_url))

    def _open_pdf_pages(self):
        """打开 PDF 页面工具（合并/提取/删除/旋转/拆分）。"""
        from beeoffice.plugins.pdf_pages_dialog import PdfPagesDialog

        dialog = PdfPagesDialog(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        self._pdf_pages_dialog = dialog      # 防止被垃圾回收
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def _open_pdf_annotator(self, filepath=None):
        from beeoffice.plugins.pdf_annotator import PDFAnnotator

        if not filepath:
            path, _ = QFileDialog.getOpenFileName(
                self,
                tr("dialog.open_pdf", "打开 PDF"),
                "",
                "PDF (*.pdf)",
            )
            if not path:
                return
            filepath = path

        try:
            annotator = PDFAnnotator()
            annotator.setAttribute(Qt.WA_DeleteOnClose)
            annotator.open_pdf(filepath)
            annotator.show()
        except Exception as e:
            logging.error(f"打开 PDF 批注失败: {e}")
            QMessageBox.warning(
                self, tr("msg.failed", "失败"), str(e)
            )

    # ==================================================================
    # 蜜演
    # ==================================================================
    def _play_beeshow(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "_start_play"):
            widget._start_play()

    def _export_beeshow_pptx(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "_export_pptx"):
            widget._export_pptx()

    # ==================================================================
    # 云存储 / 同步
    # ==================================================================
    def _show_webdav_settings(self):
        from beeoffice.cloud_settings import show_cloud_settings
        show_cloud_settings(self)

    def _sync_now(self):
        from beeoffice.cloud import get_cloud_storage

        storage = get_cloud_storage()
        if not storage:
            QMessageBox.information(
                self,
                tr("msg.hint", "提示"),
                tr("msg.webdav_config_required", "请先配置云存储"),
            )
            return

        if self._sync_worker is not None:
            try:
                if self._sync_worker.isRunning():
                    QMessageBox.information(
                        self,
                        tr("msg.hint", "提示"),
                        tr("msg.sync_in_progress", "同步正在进行中"),
                    )
                    return
            except Exception:
                pass

        self.set_global_status(tr("msg.syncing", "正在同步..."), 0)

        def sync_files():
            conflicts = []
            sync_ref = []
            local_dir = Path.home() / ".beeoffice_data"
            remote_dir = "/beeoffice"
            local_dir.mkdir(parents=True, exist_ok=True)

            success = True
            for file in local_dir.rglob("*"):
                if not file.is_file():
                    continue
                try:
                    rel_path = file.relative_to(local_dir)
                    remote_path = f"{remote_dir}/{rel_path.as_posix()}"
                    if not storage.upload(str(file), remote_path):
                        success = False
                except Exception as e:
                    logging.error(f"上传失败 {file}: {e}")
                    success = False

            # P1-37：用户文档此前完全没被同步（只传了配置/模板）。
            # 现在把「已打开的 + 最近列表」里的文档做双向同步。
            doc_summary = ""
            try:
                from beeoffice.document_sync import (
                    DocumentSync, collect_documents,
                )
                scope = getattr(
                    self.settings, "cloud_sync_scope", "recent"
                )
                docs = collect_documents(self, scope)
                if docs:
                    sync = DocumentSync(storage)
                    report = sync.sync(docs)
                    doc_summary = report.summary()
                    if report.failed:
                        success = False
                    logging.info(f"文档同步：{doc_summary}")
                    conflicts.extend(report.conflict_details)
                    sync_ref.append(sync)
            except Exception as e:
                logging.error(f"文档同步失败: {e}")
                success = False

            base = (
                tr("msg.sync_success", "同步完成")
                if success
                else tr("msg.sync_partial_failed", "部分文件同步失败")
            )
            return (
                success,
                (f"{base}（{doc_summary}）" if doc_summary else base),
                (sync_ref[0] if sync_ref else None),
                conflicts,
            )

        def on_result(result):
            success, msg, sync, conflicts = result
            if success:
                QMessageBox.information(self, tr("msg.success", "完成"), msg)
            else:
                QMessageBox.warning(self, tr("msg.warning", "警告"), msg)
            self.set_global_status(msg, 3000)

            # 有冲突就给出处理入口，而不是让用户自己去翻文件管理器
            if conflicts and sync is not None:
                try:
                    from beeoffice.plugins.sync_conflict_dialog import (
                        show_conflicts,
                    )
                    self._conflict_dialog = show_conflicts(
                        sync, conflicts, self
                    )
                except Exception as e:
                    logging.error(f"打开冲突处理窗口失败: {e}")

        def on_error(err):
            logging.error(f"同步失败: {err}")
            QMessageBox.warning(
                self, tr("msg.error", "错误"), tr("msg.sync_failed", "同步失败")
            )
            self.set_global_status(tr("msg.sync_failed", "同步失败"), 3000)

        self._sync_worker = AsyncTaskManager.run(
            sync_files, on_result=on_result, on_error=on_error
        )

    def _check_auto_sync(self):
        try:
            from beeoffice.cloud import get_cloud_storage

            if not (self.settings.cloud_enabled and self.settings.cloud_auto_sync):
                return
            if get_cloud_storage():
                self._sync_now()
        except Exception as e:
            logging.error(f"自动同步检查失败: {e}")

    # ==================================================================
    # 内存监控
    # ==================================================================
    def _show_memory_monitor(self):
        from beeoffice.plugins.memory_monitor import MemoryMonitor
        try:
            monitor = MemoryMonitor(self)
            monitor.show()
        except Exception as e:
            logging.error(f"打开内存监控失败: {e}")

    # ==================================================================
    # 日志
    # ==================================================================
    def _open_log_directory(self):
        from beeoffice.crash_handler import CrashHandler

        log_dir = str(CrashHandler.LOG_DIR)
        if not os.path.exists(log_dir):
            try:
                os.makedirs(log_dir)
            except Exception as e:
                logging.error(f"创建日志目录失败: {e}")
                return

        try:
            if os.name == "nt":
                subprocess.run(["explorer", log_dir])
            elif sys.platform == "darwin":
                subprocess.run(["open", log_dir])
            else:
                subprocess.run(["xdg-open", log_dir])
        except Exception as e:
            logging.error(f"打开日志目录失败: {e}")

    # ==================================================================
    # 移动端
    # ==================================================================
    def _open_mobile_download(self):
        import webbrowser
        webbrowser.open(
            "https://github.com/TomJerryGit/beeoffice/releases"
        )

    def _stop_mobile_server(self):
        if self.mobile_server is not None:
            try:
                self.mobile_server.stop()
            except Exception as e:
                logging.error(f"关闭移动端服务器失败: {e}")
            finally:
                self.mobile_server = None

    def _start_mobile_server(self, allow_lan: bool = False):
        """启动手机查看；allow_lan=True 时需用户显式确认。"""
        from beeoffice.mobile import MobileServer

        if allow_lan:
            reply = QMessageBox.warning(
                self,
                tr("auto.app.mobile_lan_title", "局域网手机查看"),
                tr(
                    "auto.app.mobile_lan_warning",
                    "开启后，同一局域网内的设备都能访问当前打开的文档。\n"
                    "仅建议在可信网络使用；查看结束后请立即停止服务。\n\n"
                    "继续开启？",
                ),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        try:
            current = self.mobile_server
            if current is not None:
                same_mode = bool(getattr(current, "allow_lan", False)) == allow_lan
                if same_mode:
                    current.start()
                    return
                self._stop_mobile_server()
            if allow_lan:
                self.mobile_server = MobileServer(self, allow_lan=True)
            else:
                self.mobile_server = MobileServer(self)
            self.mobile_server.start()
        except Exception as e:
            logging.error(f"启动移动端服务器失败: {e}")
            QMessageBox.warning(
                self, tr("msg.failed", "失败"), str(e)
            )

    # ==================================================================
    # 批量转换
    # ==================================================================
    def _run_batch_convert(self, fn, input_title, output_title, status_text):
        input_dir = QFileDialog.getExistingDirectory(self, input_title)
        if not input_dir:
            return
        output_dir = QFileDialog.getExistingDirectory(self, output_title)
        if not output_dir:
            return

        self.set_global_status(status_text, 0)

        def on_result(results):
            lines = "\n".join(
                f"{r.get('status', '?')} {r.get('file', '?')}" for r in results
            )
            QMessageBox.information(
                self, tr("msg.success", "完成"), lines or tr("msg.no_files", "无文件")
            )
            self.set_global_status(
                tr("msg.batch_done", "批量转换完成"), 3000
            )

        def on_error(err):
            logging.error(f"批量转换失败: {err}")
            QMessageBox.warning(self, tr("msg.failed", "失败"), str(err))
            self.set_global_status(tr("msg.batch_failed", "批量转换失败"), 3000)

        AsyncTaskManager.run(fn, input_dir, output_dir,
                             on_result=on_result, on_error=on_error)

    def _batch_docx_to_md(self):
        from beeoffice.plugins.bee_export import batch_convert_docx_to_md
        self._run_batch_convert(
            batch_convert_docx_to_md,
            tr("dialog.select_docx_dir", "选择 DOCX 文件夹"),
            tr("dialog.select_output_dir", "选择输出文件夹"),
            tr("msg.converting", "正在批量转换..."),
        )

    def _batch_md_to_docx(self):
        from beeoffice.plugins.bee_export import batch_convert_md_to_docx
        self._run_batch_convert(
            batch_convert_md_to_docx,
            tr("dialog.select_md_dir", "选择 MD 文件夹"),
            tr("dialog.select_output_dir", "选择输出文件夹"),
            tr("msg.converting", "正在批量转换..."),
        )

    # ==================================================================
    # 蜜算增强
    # ==================================================================
    def _analyze_current_sheet(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "_analyze_data"):
            widget._analyze_data()

    def _nl_formula(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "_nl_to_formula"):
            widget._nl_to_formula()

    # ==================================================================
    # 宏
    # ==================================================================
    def _play_macro(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "_play_macro"):
            widget._play_macro()

    def _toggle_macro(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "_toggle_macro_recording"):
            widget._toggle_macro_recording()

    # ==================================================================
    # 插件市场
    # ==================================================================
    def _show_plugin_market(self):
        from beeoffice.plugins.plugin_market import show_plugin_market
        show_plugin_market(self)

    # ==================================================================
    # AI 辅助
    # ==================================================================
    def _ai_continue(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "_ai_continue"):
            widget._ai_continue()

    def _ai_polish(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "_ai_polish"):
            widget._ai_polish()

    def _ai_summarize(self):
        widget = self.tab_manager.currentWidget()
        if widget is not None and hasattr(widget, "_ai_summarize"):
            widget._ai_summarize()

    # ==================================================================
    # 关闭
    # ==================================================================
    def _dirty_tabs(self):
        dirty = []
        for i in range(self.tab_manager.count()):
            w = self.tab_manager.widget(i) if hasattr(self.tab_manager, "widget") else None
            if w is not None and self._has_unsaved_changes(w):
                dirty.append(w)
        return dirty

    def _confirm_close_save(self):
        """关闭前保护未保存文档；返回 False 表示取消关闭。"""
        import os as _os
        if not getattr(self, "_close_guard_enabled", True):
            return True
        dirty = self._dirty_tabs()
        if not dirty:
            return True
        answer = QMessageBox.warning(
            self, "未保存的文档",
            f"有 {len(dirty)} 个文档尚未保存。\n\n"
            "是：保存\n否：放弃并退出（仍会保留恢复快照）\n取消：返回编辑",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if answer == QMessageBox.Cancel:
            return False
        if answer == QMessageBox.Save:
            for w in dirty:
                try:
                    if hasattr(w, "save") and not w.save():
                        return False
                except Exception as e:  # noqa: BLE001
                    logging.error(f"关闭前保存失败: {e}")
                    return False
        else:
            try:
                self._snapshot_open_tabs()
            except Exception as e:  # noqa: BLE001
                logging.warning(f"关闭前写恢复快照失败: {e}")
        return True

    def closeEvent(self, event):
        if not self._confirm_close_save():
            event.ignore()
            return
        try:
            self.autosave_timer.stop()
        except Exception:
            pass

        try:
            self._ctrl_timer.stop()
        except Exception:
            pass

        # v5.0.5：停止状态栏定时器
        try:
            self._status_timer.stop()
        except Exception:
            pass

        self._stop_mobile_server()

        try:
            self.settings.open_tabs = self.tab_manager.get_open_file_paths()
            self.settings.window_size = (self.width(), self.height())
            self.settings.save()
        except Exception as e:
            logging.error(f"保存设置失败: {e}")

        if self.plugin_manager:
            try:
                self.plugin_manager.close_all()
            except Exception as e:
                logging.error(f"关闭插件管理器失败: {e}")
        else:
            for plugin in self.plugins:
                try:
                    plugin.on_close()
                except Exception as e:
                    logging.error(
                        f"关闭插件 {getattr(plugin, 'name', '未知')} 失败: {e}"
                    )

        try:
            AsyncTaskManager.wait_for_done(2000)
        except Exception:
            pass

        event.accept()