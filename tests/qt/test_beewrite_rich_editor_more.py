"""GUI 覆盖率批次：RichTextEditor 转换/粘贴/表格。"""
import pandas as pd
import pytest
from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtGui import QImage, QTextCursor, QTextTable
from PySide6.QtTest import QTest

from beeoffice.plugins.beewrite_rich_editor import RichTextEditor


@pytest.fixture
def editor(qtbot):
    e = RichTextEditor()
    qtbot.addWidget(e)
    return e


def test_empty_cursor_and_breaks(editor):
    assert editor._is_empty_doc() is True
    assert isinstance(editor._cursor_at_end(), QTextCursor)
    assert editor._current_block_is_empty(editor.textCursor()) is True
    editor.insertPlainText("hello")
    assert editor._is_empty_doc() is False
    editor.insert_horizontal_line()
    editor.insert_page_break()
    editor.insert_section_break()
    editor.insert_current_date()


def test_markdown_roundtrip(editor):
    md = "# 标题\n\n**粗体** *斜体* `code`\n\n- a\n- b\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"
    editor.set_markdown(md)
    out = editor.to_markdown()
    assert "标题" in out
    assert "粗体" in out
    assert "|" in out


def test_tsv_paste_and_helpers(editor):
    mime = QMimeData()
    mime.setText("A\tB\n1\t2\n3\t4")
    assert editor._looks_like_tsv_table("A\tB\n1\t2") is True
    assert editor._looks_like_tsv_table("plain text") is False
    assert editor._parse_tsv("A\tB\n1\t2") == [["A", "B"], ["1", "2"]]
    assert editor._split_md_row("| A | B |") == ["A", "B"]
    editor.insertFromMimeData(mime)
    assert editor.to_markdown()


def test_excel_style_image_plus_tsv_pastes_as_editable_table(editor):
    """Excel 同时给图片和 TSV 时必须保留可编辑表格，而不是压成图片。"""
    img = QImage(8, 8, QImage.Format_RGB32)
    img.fill(Qt.red)
    mime = QMimeData()
    mime.setImageData(img)
    mime.setText("A\tB\n1\t2")
    editor.insertFromMimeData(mime)
    tables = [
        frame for frame in editor.document().rootFrame().childFrames()
        if isinstance(frame, QTextTable)
    ]
    assert len(tables) == 1
    table = tables[0]
    assert table.rows() == 2
    assert table.columns() == 2
    assert "A" in editor.toPlainText()


def test_table_column_boundary_is_detected(editor, qtbot):
    """两列表格在列边界上必须能命中拖拽手柄。"""
    editor.resize(900, 600)
    editor.show()
    qtbot.waitExposed(editor)
    editor.insert_dataframe_table(pd.DataFrame({"A": [1], "B": [2]}))
    tables = [
        frame for frame in editor.document().rootFrame().childFrames()
        if isinstance(frame, QTextTable)
    ]
    table = tables[0]
    boundary = editor.cursorRect(
        table.cellAt(0, 1).firstCursorPosition()
    ).left()
    point = QPoint(boundary, editor.cursorRect(
        table.cellAt(0, 0).firstCursorPosition()
    ).center().y())
    hit = editor._table_col_boundary(point)
    assert hit is not None
    assert hit[1] == 0


def test_table_cell_can_be_clicked_and_edited(editor, qtbot):
    """A real QTextTable cell must accept a click and typed text."""
    editor.resize(900, 600)
    editor.show()
    qtbot.waitExposed(editor)
    editor.insert_dataframe_table(pd.DataFrame({"A": [1], "B": [2]}))
    tables = [
        frame for frame in editor.document().rootFrame().childFrames()
        if isinstance(frame, QTextTable)
    ]
    table = tables[0]
    cell = table.cellAt(1, 0)
    point = editor.cursorRect(cell.firstCursorPosition()).center()
    QTest.mouseClick(editor.viewport(), Qt.LeftButton, pos=point)
    QTest.keyClicks(editor, "7")
    assert "7" in cell.firstCursorPosition().block().text()


def test_table_row_boundary_is_detected(editor, qtbot):
    editor.resize(900, 600)
    editor.show()
    qtbot.waitExposed(editor)
    editor.insert_dataframe_table(pd.DataFrame({"A": [1, 2], "B": [3, 4]}))
    tables = [
        frame for frame in editor.document().rootFrame().childFrames()
        if isinstance(frame, QTextTable)
    ]
    table = tables[0]
    boundary = editor.cursorRect(
        table.cellAt(1, 0).firstCursorPosition()
    ).top()
    point = QPoint(
        editor.cursorRect(table.cellAt(0, 0).firstCursorPosition()).center().x(),
        boundary,
    )
    hit = editor._table_row_boundary(point)
    assert hit is not None
    assert hit[1] == 0


def test_table_column_drag_sets_width_constraints(editor, qtbot):
    editor.resize(900, 600)
    editor.show()
    qtbot.waitExposed(editor)
    editor.insert_dataframe_table(pd.DataFrame({"A": [1], "B": [2]}))
    tables = [
        frame for frame in editor.document().rootFrame().childFrames()
        if isinstance(frame, QTextTable)
    ]
    table = tables[0]
    boundary = editor.cursorRect(table.cellAt(0, 1).firstCursorPosition()).left()
    point = QPoint(boundary, editor.cursorRect(
        table.cellAt(0, 0).firstCursorPosition()
    ).center().y())
    QTest.mousePress(editor.viewport(), Qt.LeftButton, pos=point)
    QTest.mouseMove(editor.viewport(), point + QPoint(40, 0))
    QTest.mouseRelease(editor.viewport(), Qt.LeftButton, pos=point + QPoint(40, 0))
    constraints = table.format().columnWidthConstraints()
    assert len(constraints) == table.columns()


def test_delete_whole_table(editor):
    editor.insert_dataframe_table(pd.DataFrame({"A": [1], "B": [2]}))
    tables = [
        frame for frame in editor.document().rootFrame().childFrames()
        if isinstance(frame, QTextTable)
    ]
    assert tables
    editor._delete_table(tables[0])
    left = [
        frame for frame in editor.document().rootFrame().childFrames()
        if isinstance(frame, QTextTable)
    ]
    assert left == []


def test_dataframe_table(editor):
    editor.insert_dataframe_table(pd.DataFrame({"A": [1, 2], "B": ["x", "y"]}))
    assert "| A | B |" in editor.to_markdown() or "A" in editor.toPlainText()


def test_heading_lists_quote(editor):
    editor._insert_heading("标题", 2)
    editor._insert_code_block('print(1)')
    editor._insert_quote('引用')
    editor._insert_list_item("item")
    editor._insert_block()
    assert editor.toPlainText() != ""
