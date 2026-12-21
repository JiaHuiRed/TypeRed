"""Local Qt integration tests. Only write inside TemporaryDirectory."""
import json
import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDropEvent, QImage, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QTabBar
from PySide6.QtWebEngineWidgets import QWebEngineView  # initialize before QApplication

import main


class WindowCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["TypeRed-tests"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "文档 #1"
        self.root.mkdir()
        self.settings = settings = QSettings(str(self.root / "test.ini"), QSettings.IniFormat)
        with patch.object(main, "QSettings", return_value=settings):
            self.w = main.TypeRedWindow(main.make_app_icon(), recovery_dir=self.root / "drafts")
        self.w.resize(1100, 690)
        self.w.show()
        self.w._autosave_timer.stop()
        self.addCleanup(self.dispose)

    def dispose(self):
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Discard):
            self.w.close()
        self.w.deleteLater()
        QTest.qWait(30)

    def file(self, filename, text):
        path = self.root / filename
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        return path

    def until(self, fn):
        deadline = time.monotonic() + 6
        while not fn():
            if time.monotonic() >= deadline:
                self.fail("Qt did not reach expected state: " + repr(fn))
            QTest.qWait(20)

    def js(self, script):
        result = []
        self.w.view.page().runJavaScript(script, 0, result.append)
        self.until(lambda: result)
        return result[0]

    def ready(self, heading):
        self.until(lambda: self.w._preview_ready and
                   self.js("document.querySelector('#content h1')?.textContent") == heading + "¶")


class Documents(WindowCase):
    def test_linked_images_and_attachments_stay_out_of_editor(self):
        img = QImage(48, 24, QImage.Format_RGB32)
        img.fill(Qt.red)
        self.assertTrue(img.save(str(self.root / "图 A--1.png")))
        self.assertTrue(img.save(str(self.root / "thumb.png")))
        self.file("asset.bin", b"not a document")
        doc = self.file("a.md", "# Alpha\n\n[![图](thumb.png)](图%20A--1.png)\n\n"
                        "[原图](图%20A--1.png)\n\n[附件](asset.bin)\n\n[空](missing.md)")
        w = self.w
        w.load_file(str(doc))
        self.ready("Alpha")
        w.toggle_edit()
        w.editor.appendPlainText("draft")
        self.until(lambda: self.js("document.querySelector('#content')?.innerText.includes('draft')"))
        self.assertTrue(self.js('''Array.from(document.querySelectorAll('#content a[href*=png]'))
            .every(a => getComputedStyle(a).textDecorationLine === 'none')'''))
        for selector in ["a img", "a[href*=png]:not(:has(img))"]:
            self.js(f'document.querySelector("#content {selector}").click()')
            self.until(lambda: self.js("document.querySelector('#img-overlay.active img')?.naturalWidth") == 48)
            self.js("document.querySelector('#img-overlay').click()")
        for selector in ["asset", "missing"]:
            self.js(f'document.querySelector("#content a[href*={selector}]").click()')
            QTest.qWait(90)
        self.assertEqual(w.tab_bar.count(), 1)
        self.assertEqual(w.current_file, str(doc))
        self.assertTrue(w.editor.toPlainText().endswith("draft"))
        self.assertTrue(w._modified)

    def test_failed_load_does_not_create_or_relabel_tabs(self):
        doc = self.file("a.md", "# Alpha")
        self.w.load_file(str(doc))
        for name, raw in [("bad.xmind", b"bad"), ("fake.md", b"a\0broken"), ("asset.png", b"img")]:
            self.w.load_file(str(self.file(name, raw)))
            self.assertEqual(self.w.tab_bar.count(), 1)
            self.assertEqual(self.w.current_file, str(doc))
            self.assertEqual(self.w._current_text, "# Alpha")

    def test_close_left_save_right(self):
        w = self.w
        a = self.file("a.md", "# Alpha")
        b = self.file("b.md", "# Beta")
        w.load_file(str(a))
        w.load_file(str(b))
        w.toggle_edit()
        w.editor.appendPlainText("draft")
        w.tab_bar.setCurrentIndex(0)
        QTest.mouseClick(w.tab_bar.tabButton(0, QTabBar.RightSide), Qt.LeftButton)
        self.assertEqual(w.current_file, str(b))
        self.assertTrue(w._modified)
        self.assertEqual(w.editor.toPlainText(), "# Beta\ndraft")
        w.save_file()
        self.assertEqual(b.read_text(), "# Beta\ndraft")
        self.assertEqual(a.read_text(), "# Alpha")

    def test_close_inactive_and_reorder(self):
        w = self.w
        for name in ["a", "b", "c"]:
            w.load_file(str(self.file(name + ".md", name)))
        w.toggle_edit()
        w.editor.appendPlainText("draft")
        w.tab_bar.moveTab(2, 1)
        w._close_tab(0)
        self.assertEqual(w.tab_bar.currentIndex(), w._current_tab_idx)
        self.assertEqual(Path(w.current_file).name, "c.md")
        self.assertEqual(w.editor.toPlainText(), "c\ndraft")
        self.assertTrue(w._modified)

    def test_reload_then_external_change_blocks_all_saves(self):
        w = self.w
        doc = self.file("a.md", "# Alpha")
        w.load_file(str(doc))
        self.ready("Alpha")
        doc.write_bytes(b"# Final")
        QTest.keyClick(w, Qt.Key_R, Qt.ControlModifier)
        self.until(lambda: w._current_text == "# Final")
        w.toggle_edit()
        w.editor.appendPlainText("draft")
        doc.write_bytes(b"# Other")
        w._autosave()
        self.assertEqual(doc.read_bytes(), b"# Other")
        self.assertTrue(w._modified)
        w.save_file()
        self.assertEqual(doc.read_bytes(), b"# Other")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
            w._reload_from_disk()
        self.assertTrue(w.editor.toPlainText().endswith("draft"))
        copy = self.root / "copy.md"
        with patch.object(main.QFileDialog, "getSaveFileName", return_value=(str(copy), "")):
            self.assertTrue(w._save_as_file())
        self.assertEqual(copy.read_text(), "# Final\ndraft")
        self.assertEqual(doc.read_bytes(), b"# Other")

    def test_auto_save_does_not_recreate_deleted_file(self):
        w = self.w
        p = self.file("gone.md", "original")
        w.load_file(str(p))
        w.toggle_edit()
        w.editor.appendPlainText("draft")
        p.unlink()
        w._autosave()
        self.assertFalse(p.exists())
        self.assertTrue(w._modified)

    def test_fragment_and_back_restore_scroll(self):
        w = self.w
        doc = self.file("a.md", "# Alpha\n\n" + "text\n\n" * 48 + "[target](B--2.md#末章)")
        self.file("B--2.md", "# Beta\n\n" + "text\n\n" * 48 + "## 末章\n\nEnd")
        w.load_file(str(doc))
        self.ready("Alpha")
        self.js("window.scrollTo(0, 560)")
        self.until(lambda: w.view.page().scrollPosition().y() > 500)
        y = self.js("scrollY")
        self.js("document.querySelector('#content p a').click()")
        self.ready("Beta")
        self.until(lambda: self.js("document.getElementById('末章').getBoundingClientRect().top < innerHeight"))
        w._nav_back()
        self.ready("Alpha")
        self.until(lambda: abs(self.js("scrollY") - y) < 5)
        w._nav_forward()
        self.ready("Beta")
        self.until(lambda: self.js("scrollY") > 500)
        self.assertEqual(w.tab_bar.count(), 2)

    def test_search_unloaded_tail(self):
        w = self.w
        doc = self.file("long.md", "# Long\n\n" + ("abc def " * 14 + "\n\n") * 700 + "end-mark-943")
        w.load_file(str(doc))
        self.ready("Long")
        hits = []
        w.view.page().findTextFinished.connect(lambda result: hits.append(result.numberOfMatches()))
        w._toggle_search()
        w.search_bar.input.setText("end-mark-943")
        self.until(lambda: 1 in hits)
        self.assertEqual(w.search_bar._match_label.text(), "1/1")
        self.assertTrue(self.js("getComputedStyle(document.querySelector('#content-loading')).display === 'none'"))
        self.assertTrue(self.js("document.querySelector('#content').textContent.includes('end-mark-943')"))

    def test_markdown_and_save_preserve_source(self):
        raw = ':rocket:\r\n\r\n```text\r\n<div>:rocket:</div>\r\n```\r\n\r\n[x](file--one.md)\r\n'
        doc = self.file("a.md", raw.encode("utf-8-sig"))
        self.w.load_file(str(doc))
        self.w.toggle_edit()
        self.w.save_file()
        self.assertEqual(doc.read_bytes(), raw.encode("utf-8-sig"))
        self.w.editor.moveCursor(QTextCursor.End)
        self.w.editor.insertPlainText("新内容")
        self.assertTrue(self.w.save_file())
        self.assertEqual(doc.read_bytes(), (raw + "新内容").encode("utf-8-sig"))
        body, _ = main.render_markdown(raw)
        self.assertIn("🚀", body)
        self.assertIn("&lt;div&gt;:rocket:&lt;/div&gt;", body)
        self.assertIn('href="file--one.md"', body)

    def test_startup_does_not_overwrite_early_draft(self):
        w = self.w
        w._restore_last = str(self.file("old.md", "old"))
        w._new_file()
        w.editor.insertPlainText("new draft")
        w._init_view()
        self.assertEqual(w.tab_bar.count(), 1)
        self.assertEqual(w.editor.toPlainText(), "new draft")
        self.assertTrue(w._modified)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Save), \
             patch.object(main.QFileDialog, "getSaveFileName", return_value=("", "")):
            w._close_tab(0)
        self.assertTrue(w._modified)
        self.assertEqual(w.tab_bar.count(), 1)

    def test_save_inactive_when_closing(self):
        w = self.w
        first = self.file("a.md", "one")
        second = self.file("b.md", "two")
        w.load_file(str(first))
        w.toggle_edit()
        w.editor.appendPlainText("draft1")
        w.load_file(str(second))
        w.editor.appendPlainText("draft2")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Save):
            w._close_tab(0)
        self.assertEqual(first.read_text(), "one\ndraft1")
        self.assertEqual(second.read_text(), "two")
        self.assertEqual(w.current_file, str(second))
        self.assertEqual(w.editor.toPlainText(), "two\ndraft2")
        self.assertTrue(w._modified)

    def test_autosave_then_change_on_disk_blocks_close(self):
        w = self.w
        doc = self.file("a.md", "原文".encode("gbk"))
        w.load_file(str(doc))
        w.toggle_edit()
        for word in ("甲", "乙"):
            w.editor.appendPlainText(word)
            w._autosave()
            self.assertFalse(w._modified)
            self.assertTrue(doc.read_bytes().decode("gbk").endswith(word))
        w.editor.appendPlainText("丙")
        doc.write_bytes(b"outside")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Save):
            self.assertFalse(w.close())
        self.assertEqual(doc.read_bytes(), b"outside")
        self.assertTrue(w.editor.toPlainText().endswith("丙"))
        self.assertFalse(list(self.root.glob(".typered-*")))

    def test_bad_reload_leaves_draft_then_valid_reload_replaces_it(self):
        w = self.w
        doc = self.file("a.md", "# Alpha")
        w.load_file(str(doc))
        w.toggle_edit()
        w.editor.appendPlainText("draft")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Discard):
            doc.write_bytes(b"\0")
            w._reload_from_disk()
            self.assertEqual(w.editor.toPlainText(), "# Alpha\ndraft")
            self.assertTrue(w._modified)
            doc.write_bytes(b"# Beta")
            w._reload_from_disk()
        self.assertFalse(w._modified)
        self.assertEqual(w.editor.toPlainText(), "# Beta")
        self.ready("Beta")

    def test_xmind_and_save_as_destinations(self):
        w = self.w
        other = self.file("open.md", "other")
        asset = self.file("image.png", b"image")
        diagram = self.root / "diagram.xmind"
        with zipfile.ZipFile(diagram, "w") as archive:
            archive.writestr("content.json", json.dumps([{"rootTopic": {"title": "示例"}}]))
        original = diagram.read_bytes()
        w.load_file(str(other))
        w.toggle_edit()
        w.load_file(str(diagram))
        self.assertTrue(w.editor.isReadOnly())
        self.assertFalse(w.save_file())
        for dest in [other, asset]:
            with patch.object(main.QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
                self.assertFalse(w._save_as_file())
        self.assertEqual(other.read_text(), "other")
        self.assertEqual(asset.read_bytes(), b"image")
        target = self.root / "copy.md"
        with patch.object(main.QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            self.assertTrue(w._save_as_file())
        self.assertIn("示例", target.read_text(encoding="utf-8"))
        self.assertFalse(w.editor.isReadOnly())
        self.assertEqual(diagram.read_bytes(), original)

    def test_temp_preview_resolves_encoded_relative_links(self):
        w = self.w
        doc = self.file("a.md", "# Alpha\n\n[章节](B%20%23%E4%B9%99.md#末章)\n\n[站点](https://example.org/a--b)")
        dest = self.file("B #乙.md", "# Beta\n\n" + "p\n\n" * 50 + "## 末章")
        with patch.object(main, "MAX_SET_HTML_ENCODED_BYTES", 1):
            w.load_file(str(doc))
            self.ready("Alpha")
            tmp = Path(w._preview_tmp)
            self.assertTrue(tmp.exists())
            with patch.object(main.QDesktopServices, "openUrl") as opened:
                self.js("document.querySelector('#content a[href^=https]').click()")
                self.until(lambda: opened.called)
                self.assertEqual(opened.call_args.args[0].toString(), "https://example.org/a--b")
            self.assertEqual(w.tab_bar.count(), 1)
            self.js("document.querySelector('#content a[href^=B]').click()")
            self.ready("Beta")
            self.until(lambda: self.js("scrollY") > 500)
            self.assertFalse(tmp.exists())
            self.assertEqual(w.current_file, str(dest))

    def test_drag_image_with_spaces_and_hash(self):
        w = self.w
        w._new_file()
        image = self.root / "图 片 (1)#2.png"
        img = QImage(42, 24, QImage.Format_RGB32)
        img.fill(Qt.red)
        self.assertTrue(img.save(str(image)))
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(image))])
        event = QDropEvent(QPointF(1, 1), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        w.editor.dropEvent(event)
        self.assertTrue(event.isAccepted())
        self.until(lambda: self.js("document.querySelector('#content img')?.naturalWidth") == 42)
        self.js("document.querySelector('#content img').click()")
        self.assertTrue(self.js("!!document.querySelector('#img-overlay.active')"))
        QTest.keyClick(w, Qt.Key_Escape)
        self.until(lambda: self.js("!document.querySelector('#img-overlay.active')"))

    def test_replace_respects_flags_literal_paths_and_undo(self):
        w = self.w
        original = "A a ant A"
        w.load_file(str(self.file("test.md", original)))
        w.toggle_edit()
        w._toggle_replace()
        bar = w.search_bar
        bar._btn_word.setChecked(True)
        bar.input.setText("a")
        bar.replace_input.setText(r"C:\new\folder")
        bar._replace_all()
        self.assertEqual(w.editor.toPlainText(), r"C:\new\folder C:\new\folder ant C:\new\folder")
        w.editor.undo()
        self.assertEqual(w.editor.toPlainText(), original)
        w.editor.moveCursor(QTextCursor.Start)
        bar._search("a")
        bar.replace_input.setText("ok")
        bar._replace_one()
        self.assertEqual(w.editor.toPlainText(), "ok a ant A")
        self.assertEqual(w.editor.textCursor().selectedText(), "a")

    def test_render_failure_clears_previous_preview(self):
        w = self.w
        w.load_file(str(self.file("first.md", "# Alpha")))
        self.ready("Alpha")
        with patch.object(main, "render_markdown", side_effect=ValueError("bad markup")):
            w.load_file(str(self.file("second.md", "# Beta")))
        self.until(lambda: self.js("document.body.innerText.includes('渲染失败')"))
        self.assertNotIn("Alpha", self.js("document.body.innerText"))
        self.assertEqual(w._current_text, "# Beta")
        w._reload_from_disk()
        self.ready("Beta")

    def test_same_page_jump_to_unloaded_heading(self):
        w = self.w
        doc = self.file("long.md", "# Long\n\n[最后](#END--section)\n\n" +
                        ("abc def " * 14 + "\n\n") * 700 + "## End--Section\n\nDone")
        w.load_file(str(doc))
        self.ready("Long")
        self.assertFalse(self.js("!!document.querySelector('#end-section')"))
        self.js("document.querySelector('#content p a').click()")
        self.until(lambda: self.js("document.querySelector('#end-section')?.getBoundingClientRect().top < innerHeight"))
        self.assertEqual(w.tab_bar.count(), 1)

    def test_windows_paths_and_file_urls(self):
        body, _ = main.render_markdown(r"[章](C:\docs\A--B.md#end) ![](..\images\pic.png)")
        self.assertIn('href="/C:/docs/A--B.md#end"', body)
        self.assertIn('src="../images/pic.png"', body)
        dest = self.file("目标 #2.md", "# Beta")
        src = self.file("entry.md", f"# Alpha\n\n[打开]({dest.as_uri()})")
        self.w.load_file(str(src))
        self.ready("Alpha")
        self.js("document.querySelector('#content p a').click()")
        self.ready("Beta")
        self.assertEqual(self.w.current_file, str(dest))
