"""DOCX 保存必须是原子写，失败不破坏原文件。"""
from docx import Document
from beeoffice.plugins.beewrite import BeeWriteEditor


def test_failed_save_keeps_original(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    p = tmp_path / "keep.docx"
    d = Document(); d.add_paragraph("ORIGINAL"); d.save(p)
    e = BeeWriteEditor(); qtbot.addWidget(e); e.show(); e._edit_mode = "rich_text"
    e.rich_editor.setPlainText("NEW")
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))

    def boom(path):
        with open(path, "wb") as f:
            f.write(b"partial")
        raise OSError("simulated failure")

    monkeypatch.setattr(e, "_rich_to_docx", boom)
    assert e._write_docx(str(p)) is False
    assert "ORIGINAL" in Document(p).paragraphs[0].text
    assert not list(tmp_path.glob(".beeoffice_*"))
