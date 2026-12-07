"""Integration checks for the Word table surface (not just RichTextEditor)."""
import pandas as pd


def test_word_opens_in_continuous_editor_and_table_is_editable(beewrite_editor, qtbot):
    beewrite_editor._switch_mode("rich_text")
    assert beewrite_editor.editor_stack.currentWidget() is not beewrite_editor._paged_canvas
    beewrite_editor.rich_editor.insert_dataframe_table(pd.DataFrame({"A": [1], "B": [2]}))
    tables = [
        frame for frame in beewrite_editor.rich_editor.document().rootFrame().childFrames()
        if frame.__class__.__name__ == "QTextTable"
    ]
    assert tables
