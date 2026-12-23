"""Quick jump and bookmarks on a real event loop with isolated settings."""
import json
from unittest.mock import patch

from test_documents import WindowCase, main, QTest, Qt, QTextCursor


class Navigation(WindowCase):
    def jump(self, query=''):
        w = self.w
        w.activateWindow()
        self.until(w.isActiveWindow)
        QTest.keyClick(w.focusWidget() or w, Qt.Key_K, Qt.ControlModifier)
        self.until(lambda: isinstance(self.app.activeModalWidget(), main.QuickJump))
        dialog = self.app.activeModalWidget()
        dialog.query.setText(query)
        return dialog

    def test_empty_home_and_escape(self):
        w = self.w
        w._init_view()
        dlg = self.jump()
        self.assertEqual(dlg.model.rowCount(), 0)
        QTest.keyClick(dlg.query, Qt.Key_Return)
        self.assertTrue(dlg.isVisible())
        QTest.keyClick(dlg.query, Qt.Key_Escape)
        self.assertFalse(dlg.isVisible())
        self.assertIsNone(w.view)
        self.assertFalse(w._tabs)

    def test_repeated_headings_in_focus_mode(self):
        w = self.w
        middle = "paragraph\n\n" * 80
        w.load_file(str(self.file('story.md', '# Story\n\n## 北方\n\n### 小路\n\n' + middle
                                  + '## 南方\n\n### 小路\n\n' + middle)))
        self.ready('Story')
        w.toggle_focus()
        dlg = self.jump('小路')
        self.assertEqual(dlg.model.rowCount(), 2)
        self.assertIn('北方', dlg.model.stringList()[0])
        QTest.keyClick(dlg.query, Qt.Key_Down)
        QTest.keyClick(dlg.query, Qt.Key_Return)
        self.until(lambda: abs(self.js("document.querySelectorAll('h3')[1].getBoundingClientRect().top")) < 2)
        self.assertTrue(w._focus_mode)
        self.assertEqual(len(w._tabs), 1)

    def test_source_includes_latest_input_but_skips_fences(self):
        w = self.w
        w._new_file()
        w.set_mode(2)
        w.editor.setPlainText('# Book\n\n~~~\n## 小村\n~~~\n\n## 小村\nend')
        generation = w._render_generation
        dlg = self.jump('小村')
        self.assertEqual(dlg.model.rowCount(), 1)
        QTest.keyClick(dlg.query, Qt.Key_Return)
        self.assertEqual(w.editor.textCursor().blockNumber(), 6)
        self.assertEqual(w._render_generation, generation)
        self.assertEqual(w.mode, 2)

    def test_tabs_and_recents_with_identical_names(self):
        w = self.w
        for sub in ('first', 'second'):
            (self.root / sub).mkdir()
        first = str(self.file('first/笔记.md', '# Alpha'))
        second = str(self.file('second/笔记.md', '# Beta'))
        w._add_recent(second)
        w.load_file(first)
        self.ready('Alpha')
        w.set_mode(2)
        w.editor.appendPlainText('unsaved')
        dlg = self.jump('笔记')
        self.assertEqual(dlg.model.rowCount(), 2)
        self.assertIn('first', dlg.model.stringList()[0])
        dlg.query.setText('SEcOnd 笔记')
        self.assertEqual(dlg.model.rowCount(), 1)
        QTest.mouseClick(dlg.results.viewport(), Qt.LeftButton,
                         pos=dlg.results.visualRect(dlg.model.index(0)).center())
        self.until(lambda: w.current_file == second)
        self.assertEqual(w.editor.toPlainText(), '# Beta')
        dlg = self.jump('FIRST 笔记')
        QTest.keyClick(dlg.query, Qt.Key_Return)
        self.assertEqual(w.current_file, first)
        self.assertEqual(len(w._tabs), 2)
        self.assertTrue(w._modified)
        self.assertIn('unsaved', w.editor.toPlainText())
        w.editor.undo()
        self.assertEqual(w.editor.toPlainText(), '# Alpha')

    def test_filter_does_not_probe_disk_or_replace_draft(self):
        w = self.w
        w._new_file()
        w.editor.insertPlainText('draft')
        w._add_recent(str(self.root / 'missing.md'))
        with patch.object(main, '_read_document', side_effect=AssertionError('read before selection')):
            dlg = self.jump('missing')
            self.assertEqual(dlg.model.rowCount(), 1)
        QTest.keyClick(dlg.query, Qt.Key_Return)
        self.assertEqual(w.editor.toPlainText(), 'draft')
        self.assertTrue(w._modified)
        self.assertEqual(len(w._tabs), 1)

    def mark_chapter(self):
        w = self.w
        path = self.file('book.md', '# Long\n\n' + 'private paragraph\n\n' * 150)
        w.load_file(str(path))
        self.ready('Long')
        w.set_mode(2)
        w.editor.verticalScrollBar().setValue(82)
        w.toggle_mark()
        self.assertEqual(w._tab().mark, 82)
        return path

    def test_mark_follows_saved_text_and_is_consumed_after_reopening(self):
        w = self.w
        path = self.mark_chapter()
        w.editor.moveCursor(QTextCursor.Start)
        w.editor.insertPlainText('prefix\n\n')
        self.assertTrue(w.save_file())
        QTest.keyClick(w.editor, Qt.Key_W, Qt.ControlModifier)
        self.assertFalse(w._tabs)
        self.assertNotIn('private paragraph', self.settings.value('bookmarks'))
        w.load_file(str(path))
        self.assertEqual(w._tab().mark, 84)
        self.ready('Long')
        w.toggle_mark()
        self.until(lambda: self.js('typeRedTopLine(true)') == 84)
        w._close_tab(0)
        w.load_file(str(path))
        self.assertIsNone(w._tab().mark)

    def test_disk_edit_invalidates_mark_on_reload_and_reopen(self):
        w = self.w
        path = self.mark_chapter()
        path.write_text('# Long\n\n' + 'replacement\n\n' * 150, encoding='utf8')
        w._reload_from_disk()
        self.assertIsNone(w._tab().mark)
        w._close_tab(0)
        w.load_file(str(path))
        self.assertIsNone(w._tab().mark)

    def test_cancel_and_clear_recent_remove_persistent_marks(self):
        w = self.w
        path = self.mark_chapter()
        w.clear_mark()
        self.assertEqual(json.loads(self.settings.value('bookmarks')), {})
        w.toggle_mark()
        w.clear_recent_files()
        self.assertFalse(w.get_recent_files())
        self.assertIsNone(w._tab().mark)
        w._close_tab(0)
        self.settings.setValue('bookmarks', '{bad json')
        w.load_file(str(path))
        self.assertIsNone(w._tab().mark)

    def test_bounded_bookmarks_and_discarded_edits(self):
        w = self.w
        path = self.mark_chapter()
        w.editor.moveCursor(QTextCursor.Start)
        w.editor.insertPlainText('changed\n\n')
        with patch.object(main.QMessageBox, 'question', return_value=main.QMessageBox.Discard):
            w._close_tab(0)
        w.load_file(str(path))
        self.assertEqual(w._tab().mark, 82)
        w.set_mode(2)
        for n in range(main.MAX_RECENT):
            w.load_file(str(self.file(f'next{n}.md', 'next')))
            w.toggle_mark()
        self.assertEqual(len(w._bookmarks()), main.MAX_RECENT)
        w._close_tab(0)
        w.load_file(str(path))
        self.assertIsNone(w._tab().mark)

    def test_late_outline_keeps_filter_and_reaches_last_chunk(self):
        from threading import Event
        w = self.w
        resume = Event()
        render = main._render_to_body_toc

        def delayed(*args, **kwargs):
            resume.wait(6)
            return render(*args, **kwargs)

        text = '# Book\n\n' + ('word ' * 65 + '\n\n') * 850 + '## 末章\n\nlast'
        with patch.object(main, '_render_to_body_toc', side_effect=delayed):
            w.load_file(str(self.file('volume.md', text)))
            try:
                dlg = self.jump('末章')
                self.assertFalse(dlg.model.rowCount())
            finally:
                resume.set()
            self.until(lambda: dlg.model.rowCount() == 1)
            self.assertEqual(dlg.query.text(), '末章')
            QTest.keyClick(dlg.query, Qt.Key_Return)
            self.ready('Book')
            self.until(lambda: self.js("document.getElementById('末章')?.getBoundingClientRect().top < innerHeight"))

    def test_goto_line_counts_source_lines_even_when_wrapped(self):
        from PySide6.QtWidgets import QInputDialog
        w = self.w
        w.load_file(str(self.file('wrapped.md', '# Book\n\n' + ('word ' * 300) + '\n\n## After')))
        self.ready('Book')
        w.set_mode(2)
        with patch.object(QInputDialog, 'getInt', return_value=(5, True)):
            w._goto_line()
        self.assertEqual(w.editor.textCursor().blockNumber(), 4)

    def test_status_path_follows_tabs_save_as_and_home(self):
        from PySide6.QtCore import QDir
        w = self.w
        btn = w._path_button
        self.assertEqual(btn.text(), 'v' + main.VERSION)
        self.assertFalse(btn.isEnabled())
        w.open_guide()
        self.assertEqual(btn.text(), '内置使用手册')
        self.assertFalse(btn.isEnabled())
        w._new_file()
        self.assertEqual(btn.text(), '未命名文档')
        self.assertFalse(btn.isEnabled())
        target = str(self.root / 'draft.md')
        w.editor.insertPlainText('new')
        with patch.object(main.QFileDialog, 'getSaveFileName', return_value=(target, '')):
            self.assertTrue(w._save_as_file())
        self.assertEqual(btn.path, QDir.toNativeSeparators(target))
        self.assertTrue(btn.isEnabled())
        w.tab_bar.setCurrentIndex(0)
        self.assertEqual(btn.path, '')
        self.assertFalse(w.statusBar().currentMessage())
        w._close_tab(0)
        self.assertTrue(btn.isVisible())
        self.assertEqual(btn.path, QDir.toNativeSeparators(target))
        w._close_tab(0)
        self.assertEqual(btn.path, '')
        self.assertEqual(btn.text(), 'v' + main.VERSION)

    def test_long_path_elides_and_copies_without_losing_ampersands(self):
        from PySide6.QtCore import QDir
        w = self.w
        folder = '阅读与写作' * 10
        (self.root / folder).mkdir()
        path = str(self.file(folder + '/A & B.md', '# Book'))
        w.resize(640, 470)
        w.load_file(path)
        self.ready('Book')
        btn = w._path_button
        native = QDir.toNativeSeparators(path)
        # 固定按钮宽度，省略位置不随 dpi/字体度量漂移
        btn.setFixedWidth(300)
        self.until(lambda: '…' in btn.text() and btn.text().endswith('A && B.md'))
        self.assertIn('…', btn.text())
        self.assertTrue(btn.text().endswith('A && B.md'))
        self.assertIn(native, btn.toolTip())
        with patch.object(main.QApplication, 'clipboard') as clip:
            QTest.mouseClick(btn, Qt.LeftButton)
            clip.return_value.setText.assert_called_once_with(native)
        w.statusBar().clearMessage()
        btn.setMinimumWidth(72)
        btn.setMaximumWidth(16777215)
        w.resize(1680, 720)
        # 解除固定后路径栏随窗口伸展，保留尾部；不要求 1680 下全路径可见（随字体度量变化）
        self.until(lambda: btn.width() > 300 and btn.text().replace('&&', '&').endswith('A & B.md'))
        self.assertNotEqual(btn.width(), 300)
        self.assertFalse(w._modified)
