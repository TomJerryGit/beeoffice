"""Integration checks for the Word table surface (not just RichTextEditor)."""
import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextTable
from PySide6.QtTest import QTest


def _tables(editor):
    return [
        frame for frame in editor.rich_editor.document().rootFrame().childFrames()
        if isinstance(frame, QTextTable)
    ]


def test_word_opens_in_continuous_editor_and_table_is_editable(beewrite_editor, qtbot):
    beewrite_editor._switch_mode("rich_text")
    assert beewrite_editor.editor_stack.currentWidget() is not beewrite_editor._paged_canvas
    beewrite_editor.rich_editor.insert_dataframe_table(pd.DataFrame({"A": [1], "B": [2]}))
    assert _tables(beewrite_editor)


def test_word_table_cell_accepts_click_and_typing(beewrite_editor, qtbot):
    beewrite_editor._switch_mode("rich_text")
    beewrite_editor.resize(1000, 700)
    beewrite_editor.show()
    qtbot.waitExposed(beewrite_editor)
    editor = beewrite_editor.rich_editor
    editor.insert_dataframe_table(pd.DataFrame({"A": [1], "B": [2]}))
    table = _tables(beewrite_editor)[0]
    cell = table.cellAt(1, 1)
    editor.setTextCursor(cell.firstCursorPosition())
    editor.ensureCursorVisible()
    qtbot.wait(50)
    point = editor.cursorRect(cell.firstCursorPosition()).center()
    QTest.mouseClick(editor.viewport(), Qt.LeftButton, pos=point)
    QTest.keyClicks(editor, "9")
    assert "9" in cell.firstCursorPosition().block().text()
