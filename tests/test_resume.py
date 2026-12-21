"""Reading positions, recent files and reusable bookmarks in the desktop app."""
import json
import os
from unittest.mock import patch

from test_documents import WindowCase, main, QTest, Qt, QTextCursor, QMessageBox
from PySide6.QtCore import QPointF


class Resume(WindowCase):
    def book(self, filename='笔记.md'):
        path = self.file(filename, '# Book\n\n' + 'Private text\n\n' * 120 +
                         '## Next\n\n' + 'More\n\n' * 100)
        self.w.load_file(str(path))
        self.ready('Book')
        return str(path)

    def scroll(self, line):
        self.js(f'typeRedScrollToLine({line}, 3)')
        self.until(lambda: self.w._tab().anchor and self.w._tab().anchor[0] == line)

    def restart(self):
        self.assertTrue(self.w.close())
        self.w.deleteLater()
        QTest.qWait(40)
        with patch.object(main, 'QSettings', return_value=self.settings):
            self.w = main.TypeRedWindow(main.make_app_icon(), recovery_dir=self.root / 'drafts')
        self.w.show()
        self.w._init_view()

    def jump_dialog(self):
        self.w.quick_jump()
        self.until(lambda: isinstance(self.app.activeModalWidget(), main.QuickJump))
        return self.app.activeModalWidget()

    def test_home_resumes_after_tab_close_and_restart(self):
        path = self.book()
        self.scroll(122)
        self.w._close_tab(0)
        self.assertNotIn('Private text', self.settings.value('reading_positions'))
        self.restart()
        self.assertIsNone(self.w.view)
        item = self.w.home.entries.itemAt(0).widget()
        self.assertIn('上次读到', item.toolTip())
        self.assertIn('%', item.toolTip())
        QTest.mouseClick(item, Qt.LeftButton)
        self.ready('Book')
        self.assertEqual(self.w.current_file, path)
        self.until(lambda: self.js('typeRedTopLine(true)') == 122)
        self.js('scrollTo(0,0)')
        self.until(lambda: self.w._tab().progress == 0)
        self.w._close_tab(0)
        self.assertFalse(self.w._reading_positions())

    def test_return_to_top_ignores_stale_scroll_position_on_close(self):
        self.book()
        self.scroll(122)
        w = self.w
        previous = QPointF(0, self.js('scrollY'))
        self.assertGreater(previous.y(), 0)
        self.js('scrollTo(0, 0)')
        w._remember_location()
        self.until(lambda: w._tab().progress == 0 and w._tab().anchor is None)
        # Chromium has sampled the top while Qt still reports the preceding frame.
        with patch.object(w.view.page(), 'scrollPosition', return_value=previous):
            w._close_tab(0)
        self.assertFalse(w._reading_positions())

    def test_source_cursor_and_inactive_close(self):
        path = self.book()
        w = self.w
        w.set_mode(2)
        w._scroll_source(99, move_cursor=True)
        w.load_file(str(self.file('other.md', '# Other')))
        w._close_tab(0)
        self.assertTrue(w.current_file.endswith('other.md'))
        w.load_file(path)
        self.assertEqual(w.editor.firstVisibleBlock().blockNumber(), 99)
        self.assertEqual(w.editor.textCursor().blockNumber(), 99)
        self.assertGreater(w._tab().progress, 0)

    def test_fragment_overrides_resume_and_changed_file_starts_at_top(self):
        path = self.book()
        self.scroll(80)
        self.w._close_tab(0)
        self.w.load_file(path, fragment='next')
        self.ready('Book')
        self.until(lambda: self.js('typeRedTopLine(true)') == 242)
        self.w._close_tab(0)
        self.file('笔记.md', '# Replacement\n\n' + 'Other\n\n' * 500)
        self.w.load_file(path)
        self.ready('Replacement')
        self.assertIsNone(self.w._tab().anchor)
        self.assertEqual(self.js('scrollY'), 0)

    def test_session_ignores_old_position_after_external_change(self):
        self.book()
        self.scroll(112)
        self.file('笔记.md', '# Revised\n\n' + 'New\n\n' * 200)
        self.restart()
        self.ready('Revised')
        self.assertEqual(self.js('scrollY'), 0)
        self.assertIsNone(self.w._tab().anchor)

    def test_bookmark_and_resume_are_independent(self):
        path = self.book()
        w = self.w
        self.scroll(100)
        w.toggle_mark()
        self.until(lambda: w._tab().mark == 100)
        self.scroll(170)
        w._close_tab(0)
        self.assertTrue(list(w.recent_items())[0][2])
        w.load_file(path)
        self.ready('Book')
        self.until(lambda: self.js('typeRedTopLine(true)') == 170)
        w._close_tab(0)
        with patch.object(main, '_read_document', side_effect=AssertionError('unexpected disk access')):
            dialog = self.jump_dialog()
            QTest.mouseClick(dialog.bookmarks, Qt.LeftButton)
            self.assertEqual(dialog.model.rowCount(), 1)
            self.assertIn('第 101 行', dialog.model.stringList()[0])
        QTest.keyClick(dialog.query, Qt.Key_Return)
        self.ready('Book')
        self.until(lambda: self.js('typeRedTopLine(true)') == 100)
        self.assertEqual(w._tab().mark, 100)
        w.toggle_mark()
        self.assertFalse(w._bookmarks())

    def test_quick_jump_uses_live_bookmark_in_dirty_document(self):
        self.book()
        w = self.w
        w.set_mode(2)
        w.editor.verticalScrollBar().setValue(40)
        w.toggle_mark()
        w.editor.moveCursor(QTextCursor.Start)
        w.editor.insertPlainText('intro\n\n')
        w._new_file()
        dialog = self.jump_dialog()
        dialog.query.setText('书签 笔记')
        self.assertEqual(dialog.model.rowCount(), 1)
        self.assertIn('第 43 行', dialog.model.stringList()[0])
        QTest.keyClick(dialog.query, Qt.Key_Return)
        self.assertEqual(w.editor.textCursor().blockNumber(), 42)
        self.assertEqual(w._tab().mark, 42)
        self.assertTrue(w._modified)
        self.assertEqual(len(w._tabs), 2)
        w.editor.undo()
        self.assertFalse(w._modified)

    def test_stale_bookmark_removed_only_after_open(self):
        self.book()
        w = self.w
        w.set_mode(2)
        w.editor.verticalScrollBar().setValue(70)
        w.toggle_mark()
        w._close_tab(0)
        self.file('笔记.md', '# Changed\n\n' + 'new\n\n' * 150)
        dialog = self.jump_dialog()
        dialog.query.setText('书签')
        self.assertEqual(dialog.model.rowCount(), 1)
        QTest.keyClick(dialog.query, Qt.Key_Return)
        self.ready('Changed')
        self.assertFalse(w._bookmarks())
        self.assertIn('失效', w.statusBar().currentMessage())
        self.assertEqual(self.js('scrollY'), 0)

    def test_forget_one_retains_bookmark_and_clear_removes_all(self):
        path = self.book()
        w = self.w
        self.scroll(72)
        w.toggle_mark()
        self.until(lambda: w._tab().mark == 72)
        w._close_tab(0)
        other = str(self.file('other.md', '# Other'))
        w._add_recent(other)
        w.forget_recent(path)
        self.assertEqual(w.get_recent_files(), [other])
        self.assertFalse(w._reading_positions())
        self.assertTrue(w._bookmarks())
        self.assertTrue(os.path.isfile(path))
        w._visit_bookmark(path)
        self.ready('Book')
        self.until(lambda: self.js('typeRedTopLine(true)') == 72)
        w.clear_recent_files()
        w._close_tab(0)
        self.assertFalse(w._reading_positions())
        self.assertFalse(w._bookmarks())
        self.assertFalse(w.get_recent_files())

    def test_cancel_and_discard_do_not_replace_saved_progress(self):
        path = self.book()
        w = self.w
        self.scroll(82)
        w._close_tab(0)
        w.load_file(path)
        self.ready('Book')
        w.set_mode(2)
        w.editor.appendPlainText('discard me')
        w.editor.verticalScrollBar().setValue(154)
        before = w._reading_positions()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Cancel):
            w._close_tab(0)
        self.assertTrue(w._modified)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Discard):
            w._close_tab(0)
        self.assertEqual(w._reading_positions(), before)
        self.assertEqual(next(iter(before.values()))['anchor'][0], 82)

    def test_bad_records_and_recent_limit(self):
        path = self.book()
        w = self.w
        self.settings.setValue('reading_positions', json.dumps({path: {'anchor': [4]}}))
        self.settings.setValue('bookmarks', json.dumps({path: [None, False], 'invalid': []}))
        self.assertFalse(w._reading_positions())
        self.assertFalse(w._bookmarks())
        self.scroll(42)
        w._close_tab(0)
        for i in range(main.MAX_RECENT):
            w._add_recent(str(self.root / f'{i}.md'))
        self.assertEqual(len(w.get_recent_files()), main.MAX_RECENT)
        self.assertNotIn(path, w.get_recent_files())
        self.assertFalse(w._reading_positions())

    def test_middle_heading_and_resume_keep_tail_unmounted(self):
        w = self.w
        block = 'Paragraph ' * 15 + '\n\n'
        path = str(self.file('large.md', '# Large\n\n' + block * 410 + '## Middle\n\n'
                             + block * 1460 + '## Last\n\nEnd'))
        w.load_file(path)
        self.ready('Large')
        self.assertFalse(self.js("!!document.getElementById('middle')"))
        w.jump_to_heading('middle')
        self.until(lambda: w._tab().anchor and w._tab().anchor[0] == 822)
        self.assertFalse(self.js("!!document.getElementById('last')"))
        w._close_tab(0)
        w.load_file(path)
        self.ready('Large')
        self.until(lambda: self.js('typeRedTopLine(true)') == 822)
        self.assertFalse(self.js("!!document.getElementById('last')"))

    def test_home_cat_shows_bookmarks_without_closed_outline_or_browser(self):
        self.book()
        self.scroll(134)
        self.w.toggle_mark()
        self.until(lambda: self.w._tab().mark == 134)
        self.w._close_tab(0)
        self.assertFalse(self.w.sidebar.outline)
        self.restart()
        w = self.w
        w.cat.set_animate(False)
        self.assertTrue(w.home.has_marks)
        QTest.mouseClick(w.cat, Qt.LeftButton)
        self.until(lambda: isinstance(self.app.activeModalWidget(), main.QuickJump))
        dialog = self.app.activeModalWidget()
        self.assertTrue(dialog.bookmarks.isChecked())
        self.assertEqual(dialog.model.rowCount(), 1)
        self.assertIn('第 135 行', dialog.model.stringList()[0])
        self.assertIsNone(w.view)
        QTest.keyClick(dialog.query, Qt.Key_Return)
        self.ready('Book')
        self.until(lambda: self.js('typeRedTopLine(true)') == 134)

    def test_recent_context_menu_starts_at_top_without_consuming_bookmark(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QMenu
        self.book()
        self.scroll(154)
        w = self.w
        w.toggle_mark()
        self.until(lambda: w._tab().mark == 154)
        w._close_tab(0)
        entry = w.home.entries.itemAt(0).widget()

        def select():
            menu = self.app.activePopupWidget()
            if isinstance(menu, QMenu):
                for action in menu.actions():
                    if action.text() == '从头阅读':
                        action.trigger()
                        break
                menu.close()

        QTimer.singleShot(40, select)
        entry.customContextMenuRequested.emit(entry.rect().center())
        self.ready('Book')
        self.assertEqual(self.js('scrollY'), 0)
        self.assertEqual(w._tab().mark, 154)
        w.toggle_mark()
        self.until(lambda: self.js('typeRedTopLine(true)') == 154)

    def test_no_hidden_tail_growth_when_syncing_near_top(self):
        w = self.w
        w.load_file(str(self.file('long.md', '# Long\n\n' + ('test ' * 18 + '\n\n') * 950)))
        self.ready('Long')
        count = self.js("document.querySelectorAll('#content p').length")
        self.js('for(let i=0; i<12; ++i) typeRedScrollToLine(20+i,0)')
        self.assertEqual(self.js("document.querySelectorAll('#content p').length"), count)

    def test_delayed_scroll_signal_at_sampled_height_keeps_anchor(self):
        self.book()
        self.scroll(100)
        td = self.w._tab()
        expected = td.anchor
        y = td.scroll_y
        self.assertGreater(y, 0)
        self.w._preview_scrolled(QPointF(0, y))
        self.assertEqual(td.anchor, expected)
        self.w._preview_scrolled(QPointF(0, y + 100))
        self.assertIsNone(td.anchor)
        self.assertEqual(td.scroll_y, y + 100)

    def test_old_split_width_cannot_overwrite_the_reading_anchor(self):
        self.book()
        w = self.w
        self.scroll(100)
        expected = w._tab().anchor
        self.js("""window.realWidth = Object.getOwnPropertyDescriptor(window, 'innerWidth');
                   window.typeRedReadingPosition = () => '102:0';
                   Object.defineProperty(window, 'innerWidth', {value: 444, configurable: true});""")
        w._remember_location()
        self.js('true')  # Wait for the preceding JS callback.
        self.assertEqual(w._tab().anchor, expected)
        self.js("Object.defineProperty(window, 'innerWidth', window.realWidth); true")
        w._remember_location()
        self.until(lambda: w._tab().anchor == (102, 0))
