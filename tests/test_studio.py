"""Desktop integration on a real Qt event loop."""
from threading import Event
from unittest.mock import patch

from test_documents import WindowCase, main, QTest, Qt, QTextCursor
from PySide6.QtGui import QMovie
from PySide6.QtWidgets import QMenu


class Studio(WindowCase):
    def chapter(self):
        doc = self.file("chapter.md", "# Chapter\n\n" + "".join(
            f"## Part {i}\n\n" if i % 10 == 0 else f"Paragraph {i}\n\n" for i in range(180)))
        self.w.load_file(str(doc))
        self.ready("Chapter")
        return doc

    def test_home_and_guide(self):
        w = self.w
        w._init_view()
        self.assertIsNone(w.view)
        self.assertTrue(w.home.isVisible())
        self.assertIs(w.cat.parentWidget(), w.home.hero)
        w.resize(640, 420)
        QTest.qWait(80)
        self.assertTrue(w.home.hero.rect().contains(w.cat.geometry()))
        QTest.mouseClick(w.cat, Qt.LeftButton)
        self.until(lambda: w._preview_ready)
        self.assertTrue(w._tab().read_only)
        self.assertIn(main.VERSION, self.js("document.body.innerText"))
        self.assertNotIn(main.GUIDE, w.get_recent_files())
        w.set_mode(2)
        self.assertTrue(w.editor.isReadOnly())
        self.assertFalse(w.save_file())
        saved = self.root / "copy.md"
        with patch.object(main.QFileDialog, "getSaveFileName", return_value=(str(saved), "")):
            w._save_as_file()
        self.assertFalse(w.editor.isReadOnly())
        self.assertIn(main.VERSION, saved.read_text(encoding="utf8"))
        w._close_tab(0)
        self.assertIs(w.cat.parentWidget(), w.home.hero)
        self.assertTrue(w.home.isVisible())

    def test_mark_tracks_insert_and_is_private_to_tab(self):
        w = self.w
        path = self.chapter()
        self.js("""document.querySelector('[data-source-line="102"]').scrollIntoView()""")
        self.until(lambda: self.js("typeRedTopLine(true)") == 102)
        QTest.mouseClick(w.cat, Qt.LeftButton)
        self.until(lambda: w._tab().mark == 102)
        self.assertEqual(w.cat.state, "marked")
        w.load_file(str(self.file("other.md", "# Nearby")))
        self.ready("Nearby")
        self.assertIsNone(w._tab().mark)
        w.tab_bar.setCurrentIndex(0)
        self.ready("Chapter")
        w.set_mode(2)
        w.editor.moveCursor(QTextCursor.Start)
        w.editor.insertPlainText("preface\n\n")
        self.assertEqual(w._tab().mark, 104)
        self.assertEqual(w.cat.state, "typing")
        self.assertTrue(w.save_file())
        self.assertEqual(w.cat.state, "saved")
        self.assertEqual(path.read_text(), w.editor.toPlainText())
        w.set_mode(0)
        self.ready("Chapter")
        QTest.mouseClick(w.cat, Qt.LeftButton)
        self.until(lambda: self.js("typeRedTopLine(true)") == 104)
        self.assertIsNone(w._tab().mark)
        self.assertEqual(w.cat.state, "return")
        self.assertFalse(w._modified)

    def test_mark_and_static_cat_survive_session(self):
        w = self.w
        self.chapter()
        w.set_mode(2)
        w.editor.verticalScrollBar().setValue(48)
        w.cat.set_animate(False)
        QTest.keyClick(w.editor, Qt.Key_M, Qt.ControlModifier)
        self.assertEqual(w._tab().mark, 48)
        self.assertEqual(w.cat.movie.state(), QMovie.NotRunning)
        self.assertTrue(w.close())
        w.deleteLater()
        QTest.qWait(50)
        with patch.object(main, "QSettings", return_value=self.settings):
            self.w = w = main.TypeRedWindow(main.make_app_icon(), recovery_dir=self.root / "drafts")
        w.show()
        w._init_view()
        self.ready("Chapter")
        self.assertEqual(w._tab().mark, 48)
        self.assertFalse(w.cat.animate)
        self.assertEqual(w.cat.movie.state(), QMovie.NotRunning)
        QTest.mouseClick(w.cat, Qt.RightButton)
        self.assertIsNone(w._tab().mark)

    def test_idle_and_hidden_cat_do_no_work(self):
        w = self.w
        self.chapter()
        cat = w.cat
        self.assertTrue(cat.movie.isValid())
        self.assertEqual(cat.movie.state(), QMovie.Running)
        cat.idle.start(30)
        self.until(lambda: cat.state == "sleep")
        self.assertEqual(cat.movie.state(), QMovie.Paused)
        self.assertFalse(cat.idle.isActive())
        cat.wake()
        self.assertEqual(cat.movie.state(), QMovie.Running)
        for toggle in (w.toggle_sidebar, w.toggle_focus, w.hide):
            toggle()
            self.assertFalse(cat.isVisible())
            self.assertEqual(cat.movie.state(), QMovie.NotRunning)
            self.assertFalse(cat.idle.isActive() or cat.reaction.isActive())
            (w.show if toggle == w.hide else toggle)()
            self.until(lambda: cat.movie.state() == QMovie.Running)
        w.showMinimized()
        self.until(lambda: cat.movie.state() == QMovie.NotRunning)
        w.showNormal()
        self.until(lambda: cat.movie.state() == QMovie.Running)
        w.workspace.setSizes([360, 710])
        QTest.qWait(60)
        self.assertAlmostEqual(cat.geometry().center().x(), w.sidebar.width() * .34, delta=2)

    def test_source_skips_preview_and_preserves_undo(self):
        w = self.w
        self.chapter()
        page = w.view.page()
        with patch.object(w, "_set_page_html") as render:
            QTest.mouseClick(w.titlebar.modes[2], Qt.LeftButton)
            w.editor.moveCursor(QTextCursor.End)
            w.editor.insertPlainText("\n~~~\n## Fake\n~~~\n## New\n")
            self.until(lambda: not w._preview_timer.isActive())
            self.assertTrue(w.view.isHidden())
            self.assertEqual(w.sidebar.items.count(), 19)
            self.assertEqual(w.sidebar.items.item(18).text(), "New")
            render.assert_not_called()
        QTest.mouseClick(w.titlebar.modes[1], Qt.LeftButton)
        self.ready("Chapter")
        self.assertIs(page, w.view.page())
        self.assertTrue(self.js('!!document.getElementById("new")'))
        w.editor.undo()
        self.assertNotIn("## New", w.editor.toPlainText())
        QTest.mouseClick(w.titlebar.modes[0], Qt.LeftButton)
        self.until(lambda: self.js('!!document.getElementById("chapter") && !document.getElementById("new")'))
        self.assertIs(page, w.view.page())

    def test_outline_and_recent_navigation(self):
        w = self.w
        doc = self.chapter()
        items = w.sidebar.items

        def click(row):
            item = items.item(row)
            items.scrollToItem(item)
            QTest.mouseClick(items.viewport(), Qt.LeftButton, pos=items.visualItemRect(item).center())

        click(5)
        self.until(lambda: self.js("typeRedSection()") == "part-50")
        self.js("typeRedJump('part-80')")
        self.until(lambda: items.currentRow() == 8)
        w.set_mode(2)
        click(6)
        self.assertEqual(w.editor.textCursor().blockNumber(), 122)
        w.load_file(str(self.file("other.md", "# Another")))
        QTest.mouseClick(w.sidebar.buttons[1], Qt.LeftButton)
        click(1)
        self.assertEqual(w.current_file, str(doc))
        self.assertEqual(w.tab_bar.count(), 2)

    def test_appearance_menu_previews_match_selected_theme(self):
        menu = QMenu(self.w.titlebar)
        with patch("studio.QMenu", return_value=menu), patch.object(menu, "exec"):
            self.w.titlebar._appearance()
        themes = {"纸白": "light", "青竹": "eye-care", "麦色": "cream", "暮色": "dark", "深夜": "night"}
        actions = [a for a in menu.actions() if not a.icon().isNull()]
        self.assertEqual([a.text().split()[0] for a in actions], list(themes))
        for action, key in zip(actions, themes.values()):
            with self.subTest(theme=key):
                image = action.icon().pixmap(16, 16).toImage()
                action.trigger()
                self.assertEqual(self.w.theme, key)
                ink = main.PALETTE[key]
                self.assertEqual(image.pixelColor(image.rect().center()).name(), ink.paper)
                rail = image.pixelColor(image.width() // 5, image.height() // 2)
                self.assertEqual(rail.name(), ink.rail)

    def test_appearance_focus_and_compact_layout(self):
        w = self.w
        self.chapter()
        generation = w._render_generation
        for theme in main.THEMES:
            w.set_theme(theme)
            self.assertEqual(self.js("document.documentElement.className"), theme)
            self.assertEqual(self.js("getComputedStyle(document.body).getPropertyValue('--bg')"),
                             main.PALETTE[theme].paper)
        w.set_serif(True)
        self.assertTrue(self.js("document.body.classList.contains('serif')"))
        w.set_zoom(110)
        self.assertAlmostEqual(w.view.zoomFactor(), 1.1)
        self.assertEqual(w._render_generation, generation)
        w.resize(640, 420)
        QTest.qWait(70)
        self.assertFalse(w.sidebar.isVisible())
        self.assertEqual(w.width(), 640)
        self.assertTrue(w.titlebar.rect().contains(w.titlebar.menu.geometry()))
        QTest.keyClick(w, Qt.Key_F11)
        self.assertFalse(w.titlebar.isVisible() or w.statusBar().isVisible())
        QTest.keyClick(w, Qt.Key_Escape)
        self.until(w.titlebar.isVisible)

    def test_unavailable_thumbnail_preserves_link(self):
        w = self.w
        self.file('target.md', '# Target')
        w.load_file(str(self.file("entry.md", "# Pictures\n\n[![Caption](missing.png)](target.md)")))
        self.ready("Pictures")
        self.until(lambda: self.js("document.querySelector('.image-fallback')?.textContent") == "Caption")
        self.js("document.querySelector('.image-fallback').click()")
        self.ready("Target")
        self.assertEqual(w.tab_bar.count(), 2)

    def test_page_top_and_incremental_progress(self):
        w = self.w
        text = "# Book\n\n" + "".join(f"Section {i} " + "text " * 22 + "\n\n" for i in range(900))
        w.load_file(str(self.file("book.md", text)))
        self.ready("Book")
        w.set_mode(2)
        w.set_mode(0)
        self.ready("Book")
        self.until(lambda: "0%" in w._progress.text())
        self.assertEqual(self.js("scrollY"), 0)
        self.assertFalse(self.js("document.body.innerText.includes('Section 899')"))
        self.js("""document.querySelector('[data-source-line="160"]').scrollIntoView()""")
        self.until(lambda: "9%" in w._progress.text())
        self.assertFalse(self.js("document.body.innerText.includes('Section 899')"))
        self.js("typeRedLoadAll(); scrollTo(0, document.documentElement.scrollHeight)")
        self.until(lambda: "100%" in w._progress.text())

    def test_outline_ids_remain_unique_after_repeated_titles(self):
        body, _ = main.render_markdown("## Test\n\n## Test-1\n\n## Test\n\n## Test-1\n\n## Test")
        for slug in ("test", "test-1", "test-2", "test-1-1", "test-3"):
            self.assertEqual(body.count(f'id="{slug}"'), 1)
        self.assertIn('id="test"', main.render_markdown("## Test")[0])

    def test_escape_closes_only_the_top_layer(self):
        w = self.w
        self.chapter()
        w.toggle_focus()
        self.js("typeRedImage('missing.png')")
        self.assertTrue(self.js("!!document.querySelector('#img-overlay.active')"))
        QTest.keyClick(w, Qt.Key_Escape)
        self.until(lambda: self.js("!document.querySelector('#img-overlay.active')"))
        self.assertTrue(w._focus_mode)
        QTest.keyClick(w, Qt.Key_Escape)
        self.until(lambda: not w._focus_mode)

    def test_source_switch_releases_cancelled_renderer(self):
        w = self.w
        started, resume = Event(), Event()

        def render(*args, **kwargs):
            started.set()
            resume.wait(5)
            return "<p>superseded</p>", ""

        with patch.object(main, "_render_to_body_toc", side_effect=render):
            w.load_file(str(self.file("big.md", "# Large\n\n" + ("x" * 200 + "\n\n") * 1500)))
            try:
                self.until(started.is_set)
                w.set_mode(2)
            finally:
                resume.set()
            self.until(lambda: not w.findChildren(main._ChunkedRenderWorker))
        self.assertFalse(w._chunked_workers)
        self.assertIsNone(w._chunked_worker)
        self.assertFalse(w._preview_ready)
        self.assertTrue(w.editor.toPlainText().startswith("# Large"))
