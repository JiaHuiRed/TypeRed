"""Cross-version regression cases for local documents, printing and recovery."""
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from test_documents import WindowCase, main, QTest, Qt, QMessageBox, QTextCursor, QImage
from PySide6.QtPdf import QPdfDocument


class Exports(WindowCase):
    def test_pdf_includes_unloaded_tail_and_immediate_edit(self):
        w = self.w
        text = "# Long\n\n" + "".join(f"PARA{i:04} " + "text abc " * 9 + "\n\n" for i in range(700))
        w.load_file(str(self.file("long.md", text)))
        self.ready("Long")
        self.assertFalse(self.js("document.body.innerText.includes('PARA0699')"))
        w.toggle_edit()
        w.editor.moveCursor(QTextCursor.End)
        w.editor.insertPlainText("LATESTEDIT")
        target = self.root / "full.pdf"
        with patch.object(main.QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            w.export_pdf()
        self.assertNotIn("已导出", w.statusBar().currentMessage())
        self.until(lambda: target.exists() and "已导出" in w.statusBar().currentMessage())
        pdf = QPdfDocument(None)
        pdf.load(str(target))
        self.assertGreater(pdf.pageCount(), 5)
        tail = ''.join(pdf.getAllText(i).text() for i in range(pdf.pageCount()-2, pdf.pageCount()))
        self.assertIn('PARA0699', tail)
        self.assertIn('LATESTEDIT', tail)
        pdf.close()

    def test_pdf_error_keeps_target(self):
        w = self.w
        w.load_file(str(self.file("a.md", "# Alpha")))
        target = self.file("out.pdf", "original")
        w._pdf_path = str(target)
        w._pdf_ready(b"not a PDF")
        self.assertIn("失败", w.statusBar().currentMessage())
        self.assertEqual(target.read_bytes(), b"original")

    def test_portable_html_works_after_images_move(self):
        w = self.w
        img = QImage(64, 37, QImage.Format_RGB32)
        img.fill(Qt.red)
        picture = self.root / "图 #2.png"
        self.assertTrue(img.save(str(picture)))
        w.load_file(str(self.file("a.md", "# Alpha\n\n[![预览](图%20%232.png)](图%20%232.png)")))
        self.ready("Alpha")
        out = self.root / "share.html"
        with patch.object(main.QFileDialog, "getSaveFileName", return_value=(str(out), "")):
            w.export_html()
        self.assertIn('src="data:image/png;base64,', out.read_text(encoding="utf-8"))
        picture.unlink()
        w.view.load(main.QUrl.fromLocalFile(str(out)))
        self.until(lambda: self.js("document.URL.endsWith('share.html') && document.querySelector('#content img')?.naturalWidth === 64"))
        self.js("document.querySelector('#content img').click()")
        self.until(lambda: self.js("document.querySelector('#img-overlay img').naturalWidth === 64"))

    def test_pdf_temp_page_and_write_failure_cleanup(self):
        w = self.w
        w.load_file(str(self.file("a.md", "# Alpha")))
        self.ready("Alpha")
        dest = self.root / "missing" / "a.pdf"
        with patch.object(main, "MAX_SET_HTML_ENCODED_BYTES", 1), \
             patch.object(main.QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
            w.export_pdf()
        tmp = Path(w._print_tmp)
        self.until(lambda: w._print_view is None)
        self.assertFalse(tmp.exists())
        self.assertIn('失败', w.statusBar().currentMessage())

    def test_html_missing_and_external_images_remain_links(self):
        body = '<p><img src="gone.png"><img src="https://example.org/img.png"></p>'
        result, missing = main.embed_images(body, str(self.root / "entry.md"))
        self.assertEqual(result, body)
        self.assertEqual(missing, 2)


class Editing(WindowCase):
    def test_undo_and_redo_cross_tabs_and_modes(self):
        w = self.w
        w.load_file(str(self.file("first.md", "# First")))
        w.toggle_edit()
        w.editor.appendPlainText("line")
        w.load_file(str(self.file("next.md", "# Second")))
        w.editor.appendPlainText("other")
        w.set_mode(0)
        w.tab_bar.setCurrentIndex(0)
        w.set_mode(2)
        w.editor.undo()
        self.assertEqual(w.editor.toPlainText(), "# First")
        w.editor.redo()
        self.assertEqual(w.editor.toPlainText(), "# First\nline")
        w.tab_bar.setCurrentIndex(1)
        self.assertTrue(w.editor.toPlainText().endswith("other"))

    def test_save_marks_undo_checkpoint_and_reload_starts_new_history(self):
        w = self.w
        w.load_file(str(self.file("first.md", "# First")))
        w.toggle_edit()
        w.editor.appendPlainText("line")
        self.assertTrue(w.save_file())
        w.editor.undo()
        self.assertTrue(w._modified)
        w.editor.redo()
        self.assertFalse(w._modified)
        w._reload_from_disk()
        self.assertFalse(w.editor.document().isUndoAvailable())


class Recovery(WindowCase):
    def reopen(self):
        self.w.deleteLater()
        QTest.qWait(60)
        with patch.object(main, "QSettings", return_value=self.settings):
            self.w = main.TypeRedWindow(main.make_app_icon(), recovery_dir=self.root / "drafts")
        self.w.resize(1100, 690)
        self.w.show()
        self.w._init_view()

    def test_exit_and_resume_tabs_position_and_cursor(self):
        w = self.w
        w.load_file(str(self.file("first.md", "# Alpha\n\n" + "a\n\n" * 100)))
        self.ready("Alpha")
        w.toggle_edit()
        cur = w.editor.textCursor()
        cur.setPosition(15)
        w.editor.setTextCursor(cur)
        w.toggle_edit()
        self.js("window.scrollTo(0, 750)")
        self.until(lambda: w.view.page().scrollPosition().y() > 740)
        w.load_file(str(self.file("b.md", "# Beta")))
        w.tab_bar.setCurrentIndex(0)
        self.ready("Alpha")
        self.until(lambda: w.view.page().scrollPosition().y() > 740)
        self.assertTrue(w.close())
        self.reopen()
        self.ready("Alpha")
        self.assertEqual(self.w.tab_bar.count(), 2)
        self.until(lambda: abs(self.js("scrollY") - 750) < 5)
        self.w.toggle_edit()
        self.assertEqual(self.w.editor.textCursor().position(), 15)

    def test_recovery_live_lock_external_change_and_discard(self):
        w = self.w
        doc = self.file("file.md", "# Alpha")
        w.load_file(str(doc))
        w.toggle_edit()
        w.editor.appendPlainText("local")
        w._new_file()
        w.editor.insertPlainText("untitled 🎈")
        self.until(lambda: w._recovery.path.exists())
        another = main.RecoveryStore(self.root / "drafts")
        self.assertFalse(list(another.pending()))
        doc.write_text("outside")
        w.tab_bar.setCurrentIndex(0)
        self.assertFalse(w.save_file())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Discard):
            self.assertTrue(w.close())
        self.assertFalse(w._recovery.path.exists())
        self.assertEqual(doc.read_text(), "outside")

    def test_recovery_after_real_abrupt_exit(self):
        doc = self.file("file.md", "# File")
        script = """
import os, sys, main
from pathlib import Path
from PySide6.QtTest import QTest
from unittest.mock import patch
root=Path(sys.argv[1])
app=main.QApplication([])
settings=main.QSettings(str(root/'child.ini'), main.QSettings.IniFormat)
with patch.object(main, 'QSettings', return_value=settings):
    w=main.TypeRedWindow(main.make_app_icon(), recovery_dir=root/'drafts')
w.load_file(str(root/'file.md'))
w.toggle_edit()
w.editor.appendPlainText('edited')
w._new_file()
w.editor.insertPlainText('unsaved')
for i in range(80):
    QTest.qWait(40)
    if w._recovery.path.exists():
        os._exit(0)
os._exit(1)
"""
        subprocess.run([sys.executable, "-c", script, str(self.root)], check=True, timeout=20,
                       cwd=main.BASE_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        doc.write_text("changed")
        self.w._init_view()
        self.assertEqual(len(self.w._tabs), 2)
        self.assertEqual(self.w.editor.toPlainText(), "unsaved")
        self.w.tab_bar.setCurrentIndex(0)
        self.assertTrue(self.w._tab().recovered)
        self.assertIn("edited", self.w.editor.toPlainText())
        self.w._autosave()
        self.assertFalse(self.w.save_file())
        self.assertEqual(doc.read_text(), "changed")

    def test_long_resume_at_source_paragraph(self):
        self.w.load_file(str(self.file("long.md", "# Book\n\n" + ("text " * 20 + "\n\n") * 1300)))
        self.ready("Book")
        self.js("typeRedScrollToLine(1720, 4)")
        self.until(lambda: self.w._tab().anchor and self.w._tab().anchor[0] == 1720)
        self.w.close()
        self.reopen()
        self.ready("Book")
        self.until(lambda: self.js("typeRedTopLine(true)") == 1720)


class Reading(WindowCase):
    def test_bidirectional_scroll_uses_blocks_without_moving_cursor(self):
        w = self.w
        body = "# Chapter\n\n" + "".join(
            f"Paragraph {i}\n\n" if i % 5 else f"## Section {i}\n\n" for i in range(200))
        w.load_file(str(self.file("read.md", body)))
        self.ready("Chapter")
        w.toggle_edit()
        QTest.qWait(150)
        cursor = w.editor.textCursor().position()
        self.js("""document.querySelector('[data-source-line="122"]').scrollIntoView()""")
        self.until(lambda: w.editor.firstVisibleBlock().blockNumber() == 122)
        self.assertEqual(w.editor.textCursor().position(), cursor)
        w.editor.verticalScrollBar().setValue(216)
        self.until(lambda: abs(self.js("""document.querySelector('[data-source-line="216"]').getBoundingClientRect().top""")) < 3)
        QTest.qWait(220)
        self.assertEqual(w.editor.firstVisibleBlock().blockNumber(), 216)
        self.assertFalse(w._modified)

    def test_large_index_case_navigation_and_inline_text(self):
        w = self.w
        text = "# Index\n\nmatch **A+b**\n\n" + ("test text " * 10 + "\n\n") * 1100 + "MATCH A+b"
        w.load_file(str(self.file("long.md", text)))
        self.ready("Index")
        self.assertTrue(self.js("window.typeRedLong"))
        w._toggle_search()
        bar = w.search_bar
        bar.input.setText("match A+b")
        self.until(lambda: bar._match_label.text() == "1/2")
        bar._next()
        self.until(lambda: bar._match_label.text() == "2/2")
        self.assertGreater(self.js("scrollY"), 4000)
        self.assertEqual(self.js("Array.from(CSS.highlights.get('typered-hit'))[0].toString()"), "MATCH A+b")
        bar._prev()
        self.until(lambda: bar._match_label.text() == "1/2")
        bar._btn_case.setChecked(True)
        self.until(lambda: bar._match_label.text() == "1/1")
        bar.hide_bar()
        self.assertFalse(self.js("CSS.highlights.has('typered-hit')"))

    def test_zoom_drag_and_double_click(self):
        pic = QImage(1800, 1200, QImage.Format_RGB32)
        pic.fill(Qt.blue)
        self.assertTrue(pic.save(str(self.root / "photo.png")))
        self.w.load_file(str(self.file("a.md", "# Photo\n\n![abc](photo.png)")))
        self.ready("Photo")
        self.js("document.querySelector('#content img').click()")
        self.until(lambda: self.js("document.querySelector('#img-overlay img').naturalWidth === 1800"))
        self.js("window.photo = document.querySelector('#img-overlay img')")
        size = self.js("photo.getBoundingClientRect().width")
        self.js("photo.dispatchEvent(new WheelEvent('wheel', {bubbles:true, deltaY:-120, clientX:400, clientY:300}))")
        self.assertGreater(self.js("photo.getBoundingClientRect().width"), size)
        self.js("document.querySelector('[data-action=actual]').click()")
        self.assertAlmostEqual(self.js("photo.getBoundingClientRect().width"), 1800, delta=2)
        self.js("photo.dispatchEvent(new MouseEvent('dblclick', {bubbles:true}))")
        self.assertAlmostEqual(self.js("photo.getBoundingClientRect().width"), size, delta=2)
