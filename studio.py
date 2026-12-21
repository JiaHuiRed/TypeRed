"""Native desktop controls, the single cat animation and the shared palette."""
from bisect import bisect_right
from functools import lru_cache
import math
from pathlib import Path
import random
from typing import NamedTuple

from PySide6.QtCore import QDir, QEvent, QPointF, QRectF, QSize, QStringListModel, Qt, QTimer
from PySide6.QtGui import (QColor, QIcon, QLinearGradient, QMovie, QPainter,
                           QPainterPath, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListView, QListWidget,
                               QListWidgetItem, QMenu, QPushButton, QSizePolicy,
                               QTabBar, QVBoxLayout, QWidget)


class Ink(NamedTuple):
    name: str
    paper: str
    rail: str
    well: str
    line: str
    text: str
    muted: str
    accent: str
    tint: str
    ridge: str


PALETTE = {
    'light': Ink('纸白', '#fffefd','#f6f5f2','#ecebe7','#e5e3df','#28282a','#686866','#b43c36','#f8e6e2','#556261'),
    'eye-care': Ink('青竹', '#f2f7ef','#e9f0e5','#dce8d7','#d1dece','#25392c','#526854','#32684c','#d8e9da','#3b6655'),
    'cream': Ink('麦色', '#fff8e9','#f6eddb','#eee2ca','#e6d8be','#43372c','#78634b','#9d4528','#f3dfc7','#705d49'),
    'dark': Ink('暮色', '#20232a','#191c22','#2c3038','#383c46','#e3e5ea','#abb1be','#f29789','#473133','#8299a5'),
    'night': Ink('深夜', '#0e0f10','#141516','#232526','#2d2f30','#dadad8','#a3a5a5','#e6988e','#382625','#819295'),
}
_PATHS = {
    'panel': 'M4 4h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V5q0-1 1-1M9 4v16',
    'plus': 'M12 5v14M5 12h14',
    'back': 'M15 5l-7 7 7 7', 'next': 'M9 5l7 7-7 7',
    'close': 'M6 6l12 12M6 18L18 6',
    'file': 'M6 2.5h8l5 5v14H5v-19h1M14 3v5h5M9 12h6M9 16h4',
    'folder': 'M3 18V6q0-1 1-1h5l2 2h8q1 0 1 1v2M2 19l3-9h17l-3 9z',
    'read': 'M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
    'split': 'M3 4h18v16H3zM12 4v16M6 8h3M6 12h2M15 8h3M15 12h3M15 16h2',
    'source': 'M8 6l-6 6 6 6M16 6l6 6-6 6M14 4l-4 16',
    'search': 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6',
    'theme': 'M12 21a9 9 0 1 1 0-18q9 0 9 8c0 7-10 1-7 7q1 3-2 3ZM7 11h.5M10 7.5h.5M15 8h.5',
    'menu': 'M5 12h.3M12 12h.3M19 12h.3',
    'focus': 'M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6',
    'exit': 'M3 9h6V3M15 3v6h6M21 15h-6v6M9 21v-6H3',
    'outline': 'M4 6h1M4 12h1M4 18h1M9 6h11M9 12h8M9 18h10',
    'clock': 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
    'bookmark': 'M6 3h12v18l-6-4-6 4z',
    'save': 'M4 3h12l5 5v13H3V3h1M8 3v6h8V3M7 21v-7h10v7',
    'check': 'M4 12l5 5L20 6', 'minus': 'M5 12h14',
}


@lru_cache(maxsize=160)
def glyph(name, color, size=17):
    stroke = 3.5 if name == 'menu' else 1.7
    xml = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size*3}" height="{size*3}" '
           f'viewBox="0 0 24 24"><path d="{_PATHS[name]}" stroke="{color}" stroke-width="{stroke}" '
           'fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pix = QPixmap()
    pix.loadFromData(xml.encode(), 'SVG')
    return QIcon(pix)


def theme_swatch(ink):
    pix = QPixmap(48, 48)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(3, 3)
    frame = QPainterPath()
    frame.addRoundedRect(QRectF(.5, .5, 15, 15), 3, 3)
    painter.fillPath(frame, QColor(ink.paper))
    painter.setClipPath(frame)
    painter.fillRect(QRectF(0, 0, 5, 16), QColor(ink.rail))
    painter.setClipping(False)
    painter.setPen(QPen(QColor(ink.muted), 1))
    painter.drawPath(frame)
    painter.end()
    return QIcon(pix)


def button(text, tip, action, name='', role='tool'):
    btn = QPushButton(text)
    btn.setObjectName(role)
    btn.setAccessibleName(tip.split('  ')[0])
    btn.setToolTip(tip)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFocusPolicy(Qt.TabFocus)
    btn.setFixedHeight(32)
    if not text:
        btn.setFixedWidth(32)
    if name:
        btn.setProperty('glyph', name)
        btn.setIconSize(QSize(17, 17))
    btn.clicked.connect(lambda _=False: action())
    return btn


def recolor(root, ink):
    for btn in root.findChildren(QPushButton):
        name = btn.property('glyph')
        if name:
            color = '#ffffff' if btn.objectName() == 'primary' else (
                ink.accent if btn.isChecked() else ink.muted)
            btn.setIcon(glyph(name, color))


def style(c):
    return f"""
        QWidget {{font-family:"Segoe UI","Microsoft YaHei UI","Noto Sans CJK SC",sans-serif;
                  font-size:13px; color:{c.text};}}
        #top, #home, #mainFrame, QStatusBar {{background:{c.paper};}}
        #top {{border-bottom:1px solid {c.line};}}
        #side {{background:{c.rail};}}
        #switch {{background:{c.well}; border-radius:8px;}}
        QPushButton {{background:transparent; border:1px solid transparent; border-radius:6px; padding:0 6px;}}
        QPushButton:hover {{background:{c.well};}}
        QPushButton:focus {{border-color:{c.accent};}}
        QPushButton:disabled {{color:{c.muted};}}
        QPushButton#choice {{color:{c.muted}; padding:0 7px; font-size:12px;}}
        QPushButton#choice:checked {{background:{c.paper}; color:{c.accent}; font-weight:600;}}
        QPushButton#primary {{background:#b83d35; color:white; padding:0 12px; font-weight:600;}}
        QPushButton#primary:hover {{background:#9e302a;}}
        QPushButton#secondary {{background:{c.paper}; border:1px solid {c.line}; padding:0 12px;}}
        QPushButton#secondary:hover, QPushButton#secondary:focus {{border-color:{c.accent};}}
        QPushButton#minor, QLabel#minor {{font-size:12px; color:{c.muted};}}
        QLabel#section {{font-weight:600; font-size:14px;}}
        QLabel#brand {{font-family:"Segoe UI","DejaVu Sans"; font-size:16px; font-weight:700;}}
        QTabBar::tab {{background:transparent; color:{c.muted}; padding:0 9px; margin:0 1px;
                      height:33px; min-width:86px; max-width:168px; border-radius:7px;}}
        QTabBar::tab:hover {{background:{c.rail};}}
        QTabBar::tab:selected {{background:{c.well}; color:{c.text};}}
        QTabBar::scroller {{width:18px;}}
        QTabBar QToolButton {{background:{c.paper}; border:none;}}
        QPushButton#closeTab {{padding:0; border:none; border-radius:5px;}}
        QPushButton#closeTab:hover {{background:{c.tint};}}
        QListView {{background:transparent; border:none; outline:none;}}
        QListView::item {{height:33px; border-radius:6px; padding:0 9px; color:{c.muted};}}
        QListView::item:hover {{background:{c.well}; color:{c.text};}}
        QListView::item:selected {{background:{c.tint}; color:{c.accent};}}
        QSplitter::handle {{background:{c.line};}}
        QSplitter::handle:hover {{background:{c.accent};}}
        QStatusBar {{border-top:1px solid {c.line}; padding:0 9px; font-size:12px; color:{c.muted};}}
        QStatusBar::item {{border:none;}}
        QStatusBar QPushButton {{font-size:12px; padding:0 3px; color:{c.muted};}}
        QStatusBar QPushButton#path {{text-align:left; background:transparent; color:{c.muted};}}
        QStatusBar QPushButton#path:enabled:hover {{color:{c.accent};}}
        QMenu {{background:{c.paper}; border:1px solid {c.line}; padding:5px;}}
        QMenu::item {{padding:7px 20px 7px 22px; border-radius:5px;}}
        QMenu::item:selected {{background:{c.tint}; color:{c.accent};}}
        QMenu::item:disabled {{color:{c.muted};}}
        QMenu::separator {{height:1px; background:{c.line}; margin:5px 7px;}}
        QLineEdit, QSpinBox {{background:{c.rail}; border:1px solid {c.line}; padding:3px 8px; border-radius:5px;}}
        QLineEdit:focus {{border-color:{c.accent};}}
        QScrollBar:vertical {{width:9px; background:transparent; margin:0;}}
        QScrollBar::handle:vertical {{background:{c.line}; min-height:36px; border-radius:4px;}}
        QScrollBar::handle:vertical:hover {{background:{c.muted};}}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{height:0;}}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{background:transparent;}}
    """


def choices(options, action):
    row = QWidget()
    row.setObjectName('switch')
    row.setFixedHeight(34)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(3, 3, 3, 3)
    layout.setSpacing(1)
    buttons = []
    for i, (text, name, tip) in enumerate(options):
        btn = button(text, tip, lambda n=i: action(n), name, 'choice')
        btn.setFixedHeight(28)
        btn.setCheckable(True)
        btn.setAutoExclusive(True)
        layout.addWidget(btn, 1)
        buttons.append(btn)
    buttons[0].setChecked(True)
    return row, buttons


class TitleBar(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self._drag = self._key = None
        self.setObjectName('top')
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(54)
        row = QHBoxLayout(self)
        row.setContentsMargins(17, 0, 14, 0)
        row.setSpacing(4)
        for color, tip, action in [('#eb655c', '关闭', win.close), ('#eeb448', '最小化', win.showMinimized),
                                   ('#50b576', '缩放', win._toggle_maximize)]:
            light = button('', tip, action)
            light.setFixedSize(13, 13)
            light.setStyleSheet(f'QPushButton{{background:{color};padding:0;border-radius:6px;}}'
                                'QPushButton:hover{border:2px solid rgba(0,0,0,0.18);}')
            row.addWidget(light)
            row.addSpacing(1)
        row.addSpacing(12)
        self.brand = QLabel()
        self.brand.setObjectName('brand')
        self.brand.setAttribute(Qt.WA_TransparentForMouseEvents)
        row.addWidget(self.brand)
        row.addSpacing(12)
        self.panel = button('', '切换侧栏  Ctrl+\\', win.toggle_sidebar, 'panel')
        self.back = button('', '后退  Alt+←', win._nav_back, 'back')
        self.forward = button('', '前进  Alt+→', win._nav_forward, 'next')
        for widget in (self.panel, self.back, self.forward):
            row.addWidget(widget)
        self.tabs = QTabBar()
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setElideMode(Qt.ElideMiddle)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setMinimumWidth(76)
        self.tabs.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.tabs.tabMoved.connect(win._on_tab_moved)
        self.tabs.currentChanged.connect(win._on_tab_changed)
        row.addWidget(self.tabs)
        self.new = button('', '新建文档  Ctrl+N', win._new_file, 'plus')
        row.addWidget(self.new)
        row.addStretch(1)
        row.addSpacing(12)
        self.switch, self.modes = choices(
            [('阅读', 'read', '阅读'), ('分屏', 'split', '分屏编辑  Ctrl+E'), ('源码', 'source', '源码编辑')],
            win.set_mode)
        row.addWidget(self.switch)
        self.find = button('', '查找  Ctrl+F', win._toggle_search, 'search')
        self.theme = button('', '外观  Ctrl+T', self._appearance, 'theme')
        self.menu = button('', '更多操作', self._menu, 'menu')
        for widget in (self.find, self.theme, self.menu):
            row.addWidget(widget)

    def refresh(self):
        win = self.win
        c = PALETTE[win.theme]
        opened = win._tab() is not None
        self.brand.setText(f'Type<span style="color:{c.accent}">Red</span>')
        wide = win.width() >= 1000
        self.brand.setVisible(wide or not opened)
        for btn in (self.panel, self.new, self.switch, self.find, self.tabs):
            btn.setVisible(opened)
        self.back.setVisible(wide and opened)
        self.forward.setVisible(wide and opened)
        self.back.setEnabled(win._nav_idx > 0)
        self.forward.setEnabled(win._nav_idx + 1 < len(win._nav_history))
        for btn, title in zip(self.modes, ['阅读', '分屏', '源码']):
            btn.setText(title if win.width() >= 870 else '')
            btn.setFixedWidth(66 if win.width() >= 870 else 34)
        self.modes[win.mode].setChecked(True)
        if self._key != (win.theme, win.mode):
            self._key = win.theme, win.mode
            recolor(self, c)

    def _appearance(self):
        menu = QMenu(self)
        for key, ink in PALETTE.items():
            label = ink.name + ('   ✓' if self.win.theme == key else '')
            item = menu.addAction(theme_swatch(ink), label)
            item.triggered.connect(lambda _, k=key: self.win.set_theme(k))
        menu.addSeparator()
        for label, checked, action in [('宋体阅读', self.win.serif, self.win.set_serif),
                                       ('小猫动画', self.win.cat.animate, self.win.cat.set_animate)]:
            item = menu.addAction(label)
            item.setCheckable(True)
            item.setChecked(checked)
            item.triggered.connect(action)
        menu.exec(self.theme.mapToGlobal(self.theme.rect().bottomLeft()))
        menu.deleteLater()

    def _menu(self):
        w = self.win
        menu = QMenu(self)
        for text, action, enabled in [
            ('新建文档\tCtrl+N', w._new_file, True), ('打开文件…\tCtrl+O', w.open_file_dialog, True),
            ('保存\tCtrl+S', w.save_file, w._tab()), ('另存为…\tCtrl+Shift+S', w._save_as_file, w._tab()),
            ('重新加载\tCtrl+R', w._reload_from_disk, w.current_file), ('', None, False),
            ('导出 PDF…\tCtrl+Alt+P', w.export_pdf, w._tab()),
            ('导出 HTML…\tCtrl+Shift+E', w.export_html, w._tab()),
            ('打印…\tCtrl+P', w.print_document, w._tab()), ('', None, False),
            ('快速跳转\tCtrl+K', w.quick_jump, True), ('专注模式\tF11', w.toggle_focus, w._tab()),
            ('使用手册\tF1', w.open_guide, True), ('清空最近记录和书签', w.clear_recent_files, True),
        ]:
            if not text:
                menu.addSeparator()
                continue
            item = menu.addAction(text)
            item.setEnabled(bool(enabled))
            item.triggered.connect(lambda _, fn=action: fn())
        menu.exec(self.menu.mapToGlobal(self.menu.rect().bottomRight()))
        menu.deleteLater()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self.win.windowHandle().startSystemMove():
            self._drag = e.globalPosition().toPoint() - self.win.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.win.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        self.win._toggle_maximize()


class Ridge(QWidget):
    """Static landscape, repainted only for changes in size, palette or DPI."""
    def __init__(self, win, hero=False):
        super().__init__()
        self.win = win
        self.hero = hero
        self._key = None
        if not hero:
            self.setFixedHeight(154)

    def paintEvent(self, event):
        key = (self.size(), self.win.theme, self.devicePixelRatioF())
        if self._key != key:
            self._key = key
            self._image = QPixmap(self.size() * key[2])
            self._image.setDevicePixelRatio(key[2])
            self._paint()
        QPainter(self).drawPixmap(0, 0, self._image)

    def _paint(self):
        c = PALETTE[self.win.theme]
        paper = c.paper if self.hero else c.rail
        self._image.fill(QColor(paper))
        p = QPainter(self._image)
        p.setRenderHint(QPainter.Antialiasing)
        width, height = self.width(), self.height()
        p.scale(width / 800, height / 280)
        sun = 588 if self.hero else 549
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#df6856' if self.win.theme not in ('night', 'dark') else '#d48773'))
        radius = 37 if self.hero else 55
        p.drawEllipse(QPointF(sun, 87), radius, radius * width / 800 * 280 / height)
        rng = random.Random(51)
        for i, profile in enumerate([
            [201,179,190,137,157,93,122,93,112,62,101,81,133,98,119,73,98],
            [256,180,207,164,190,178,149,168,111,140,123,150,136,112,146,104,126],
            [158,135,173,159,138,172,160,193,167,198,178,197,167,180,142,159,134],
            [220,178,207,193,223,204,236,204,222,230,190,207,178,196,182,157,172],
            [216,224,247,226,249,235,253,250,231,249,247,221,241,218,229,206,195],
        ]):
            pts = list(map(float, profile))
            for step in range(6):
                new = []
                for a, b in zip(pts, pts[1:]):
                    new.extend([a, (a+b)/2 + rng.uniform(-1, 1)*10*(0.63**step)])
                pts = new + pts[-1:]
            color = QColor(c.ridge)
            color.setAlpha([48,68,96,132,192][i])
            fade = QLinearGradient(0, min(pts), 0, max(pts)+24)
            fade.setColorAt(0, color)
            mist = QColor(paper)
            mist.setAlpha(240)
            fade.setColorAt(1, color if i == 4 else mist)
            p.setBrush(fade)
            points = [QPointF(j*800/(len(pts)-1), y) for j,y in enumerate(pts)]
            p.drawPolygon(QPolygonF(points+[QPointF(802,286), QPointF(-2,286)]))
            if i >= 3:
                for _ in range(130):
                    pt = rng.choice(points)
                    if pt.x() < 300 or pt.x() > 667:
                        h = rng.random() ** 3 * (22 if i == 4 else 10) + 2
                        p.drawPolygon(QPolygonF([pt+QPointF(0,-h), pt+QPointF(-h/5,2), pt+QPointF(h/5,2)]))
        p.setPen(QPen(QColor(c.ridge), 1.4, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        for x, y, k in [(445, 54, 6), (464, 46, 4), (482, 61, 4)]:
            path = QPainterPath(QPointF(x-k,y-k/2))
            path.quadTo(x-1,y-k/2,x,y)
            path.quadTo(x+2,y-k,x+k,y-k)
            p.drawPath(path)
        if self.hero:
            fade = QLinearGradient(0, 0, 512, 0)
            fade.setColorAt(0.38, QColor(paper))
            clear = QColor(paper)
            clear.setAlpha(0)
            fade.setColorAt(1, clear)
            p.fillRect(QRectF(0,0,801,281), fade)
        p.end()


class Cat(QWidget):
    def __init__(self, win, path):
        super().__init__(win)
        self.win = win
        self.setFixedSize(96, 78)
        self.setCursor(Qt.PointingHandCursor)
        self.animate = True
        self.movie = QMovie(path)
        self.movie.setScaledSize(QSize(52, 52))
        self.movie.frameChanged.connect(lambda _: self.update())
        self.idle = QTimer(self, singleShot=True, interval=45000)
        self.idle.timeout.connect(self._sleep)
        self.reaction = QTimer(self, singleShot=True)
        self.reaction.timeout.connect(self.wake)
        self.state = 'idle'
        self.setAccessibleName('小猫书签')
        self.hide()

    def dock(self, ridge):
        if self.parentWidget() != ridge:
            self.parentWidget().removeEventFilter(self)
            self.setParent(ridge)
            ridge.installEventFilter(self)
            self._place(ridge)
            self.show()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            self._place(obj)
        return False

    def _place(self, ridge):
        self.move(int(ridge.width() * (0.79 if ridge.hero else 0.34)) - 48, ridge.height()-96)

    def set_animate(self, enabled):
        self.pause()
        self.animate = enabled
        self.wake()

    def wake(self):
        self.reaction.stop()
        self.state = 'idle'
        if not self.animate:
            self.movie.jumpToFrame(0)
        elif self.isVisible() and not self.win.isMinimized():
            self.movie.setSpeed(85)
            self.movie.start()
            self.idle.start()
        self.update()

    def react(self, state):
        if not self.isVisible() or self.win.isMinimized() or (state == 'typing' and not self.animate):
            return
        if self.state != state:
            self.state = state
            self.idle.stop()
            if self.animate:
                self.movie.setSpeed(165 if state == 'typing' else 100)
                self.movie.start()
            self.update()
        self.reaction.start(650 if state == 'typing' else 1400)

    def pause(self):
        self.idle.stop()
        self.reaction.stop()
        self.movie.stop()

    def _sleep(self):
        self.state = 'sleep'
        self.movie.setPaused(True)
        self.update()

    def showEvent(self, e):
        self.wake()

    def hideEvent(self, e):
        self.pause()

    def enterEvent(self, e):
        if self.state == 'sleep':
            self.wake()
        td = self.win._tab()
        if td is None:
            self.setToolTip('查看小猫书签  Ctrl+M' if self.win.home.has_marks else '打开使用手册')
        elif td.mark is None:
            self.setToolTip('帮我记住这里  Ctrl+M')
        else:
            self.setToolTip(f'回到第 {td.mark + 1} 行  Ctrl+M\n右键取消标记')

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.position().toPoint()):
            if e.button() == Qt.LeftButton:
                self.win.toggle_mark()
            elif e.button() == Qt.RightButton:
                self.win.clear_mark()

    def paintEvent(self, e):
        c = PALETTE[self.win.theme]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        lift = int(4*math.sin(self.movie.currentFrameNumber() * .8)) if self.state == 'typing' else 0
        sleep = self.state == 'sleep'
        p.drawPixmap(22, 37 if sleep else 21+lift, 52, 36 if sleep else 52, self.movie.currentPixmap())
        p.setPen(QColor(c.text))
        if sleep:
            p.drawText(61, 40, 'z Z')
        if self.state in ('saved', 'marked', 'return'):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c.paper))
            p.drawRoundedRect(QRectF(23, 0, 60, 23), 9, 9)
            p.setPen(QColor(c.accent))
            p.drawText(QRectF(23, 0, 60, 23), Qt.AlignCenter,
                       {'saved': '已保存', 'marked': '记住啦', 'return': '回来啦'}[self.state])
        else:
            td = self.win._tab()
            if (td is not None and td.mark is not None) or (td is None and self.win.home.has_marks):
                glyph('bookmark', c.accent).paint(p, 66, 14, 16, 16)
        p.end()


class PathButton(QPushButton):
    """底栏按可用空间截短路径，复制时始终使用完整的本机路径。"""
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.path = ''
        self.label = ''
        self.setObjectName('path')
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(72)
        self.setFixedHeight(26)
        self.setFocusPolicy(Qt.TabFocus)
        self.clicked.connect(self._copy)

    def display(self, path, fallback):
        native = QDir.toNativeSeparators(path)
        label = native or fallback
        if (native, label) == (self.path, self.label):
            return
        self.path, self.label = native, label
        self.setEnabled(bool(native))
        self.setCursor(Qt.PointingHandCursor if native else Qt.ArrowCursor)
        self.setToolTip(f'{native}\n点击复制完整路径' if native else '')
        self.setAccessibleName(f'复制路径 {native}' if native else label)
        self._elide()

    def _elide(self):
        text = self.fontMetrics().elidedText(self.label, Qt.ElideMiddle, max(0, self.width() - 12))
        self.setText(text.replace('&', '&&'))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _copy(self):
        if self.path:
            QApplication.clipboard().setText(self.path)
            self.win.statusBar().showMessage('已复制文件路径', 1400)


class QuickJump(QDialog):
    """只绘制可见项，按已有标题和路径筛选，不读取文件内容。"""
    def __init__(self, win, entries):
        super().__init__(win, Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle('快速跳转')
        self.setObjectName('jump')
        self.resize(min(620, win.width() - 48), min(354, win.height() - 48))
        c = PALETTE[win.theme]
        self.setStyleSheet(f'#jump {{background:{c.paper}; border:1px solid {c.line};}}')
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 10)
        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setAccessibleName('快速跳转')
        self.query.setPlaceholderText('查找章节、标签、最近文件或书签')
        self.query.setMinimumHeight(36)
        self.query.installEventFilter(self)
        row.addWidget(self.query)
        self.bookmarks = button('书签', '只看小猫书签', self._toggle_bookmarks, 'bookmark', 'choice')
        self.bookmarks.setCheckable(True)
        self.bookmarks.setAutoDefault(False)
        self.bookmarks.setIcon(glyph('bookmark', c.accent))
        row.addWidget(self.bookmarks)
        close = button('', '关闭  Esc', self.reject, 'close')
        close.setAutoDefault(False)
        close.setIcon(glyph('close', c.muted))
        row.addWidget(close)
        col.addLayout(row)
        self.results = QListView()
        self.results.setAccessibleName('跳转结果')
        self.results.setUniformItemSizes(True)
        self.results.setTextElideMode(Qt.ElideMiddle)
        self.results.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.results.setFocusPolicy(Qt.NoFocus)
        self.model = QStringListModel(self)
        self.results.setModel(self.model)
        col.addWidget(self.results, 1)
        self.hint = QLabel()
        self.hint.setObjectName('minor')
        col.addWidget(self.hint)
        self.query.textChanged.connect(self._filter)
        self.query.returnPressed.connect(self.choose)
        self.results.clicked.connect(self.choose)
        self.set_entries(entries)
        self.query.setFocus()

    def set_entries(self, entries):
        self.entries = [(label, label.casefold(), action) for label, action in entries]
        self.marked = [(label, label.casefold(), action) for label, action in self.parent()._bookmark_entries()]
        self.bookmarks.setVisible(bool(self.marked))
        self._filter(self.query.text())

    def _toggle_bookmarks(self):
        self.query.setPlaceholderText('在书签中查找文件名或路径' if self.bookmarks.isChecked()
                                      else '查找章节、标签、最近文件或书签')
        self._filter(self.query.text())
        self.query.setFocus()

    def _filter(self, value):
        words = value.casefold().split()
        marked = self.bookmarks.isChecked()
        pool = self.marked if marked else self.entries
        self.matches = [entry for entry in pool if all(w in entry[1] for w in words)]
        if words and not marked:
            self.matches.extend(entry for entry in self.marked if all(w in entry[1] for w in words))
        self.model.setStringList([entry[0] for entry in self.matches])
        self.results.setCurrentIndex(self.model.index(0))
        if self.matches:
            hint = '跳转后保留书签' if marked else 'Esc 关闭'
            self.hint.setText(f'{len(self.matches)} 项     ↑ ↓ 选择     Enter 跳转     {hint}')
        else:
            self.hint.setText('没有匹配项，试试其他关键词' if self.entries or words
                              else '打开文档后，可在这里查找章节和文件')

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Up, Qt.Key_Down):
            row = self.results.currentIndex().row()
            if self.matches:
                row = (row + (1 if event.key() == Qt.Key_Down else -1)) % len(self.matches)
                self.results.setCurrentIndex(self.model.index(row))
            return True
        return super().eventFilter(obj, event)

    def choose(self):
        row = self.results.currentIndex().row()
        if 0 <= row < len(self.matches):
            action = self.matches[row][2]
            self.accept()
            action()


def recent_menu(win, path, pos):
    menu = QMenu(win)
    menu.addAction('打开文件', lambda: win.load_file(path))
    menu.addAction('从头阅读', lambda: win.read_from_start(path))
    menu.addSeparator()
    menu.addAction('从最近移除', lambda: win.forget_recent(path))
    menu.exec(pos)
    menu.deleteLater()


class Sidebar(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName('side')
        self.setAttribute(Qt.WA_StyledBackground)
        self.setMinimumWidth(186)
        self.setMaximumWidth(380)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(14, 18, 14, 18)
        row.setSpacing(8)
        row.addWidget(button('新建', '新建文档  Ctrl+N', win._new_file, 'plus', 'primary'), 1)
        row.addWidget(button('打开', '打开文件  Ctrl+O', win.open_file_dialog, 'folder', 'secondary'), 1)
        col.addLayout(row)
        self.rail, self.buttons = choices([('大纲','outline','文档大纲'), ('最近','clock','最近打开')], self.select)
        row = QHBoxLayout()
        row.setContentsMargins(14, 0, 14, 12)
        row.addWidget(self.rail)
        col.addLayout(row)
        self.items = QListWidget()
        self.items.setUniformItemSizes(True)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.ElideRight)
        self.items.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.items.itemClicked.connect(self._jump)
        self.items.itemActivated.connect(self._jump)
        self.items.setContextMenuPolicy(Qt.CustomContextMenu)
        self.items.customContextMenuRequested.connect(self._recent_menu)
        row = QVBoxLayout()
        row.setContentsMargins(10, 0, 10, 0)
        self.empty = QLabel('暂无章节标题')
        self.empty.setObjectName('minor')
        self.empty.setAlignment(Qt.AlignCenter)
        row.addWidget(self.empty)
        row.addWidget(self.items, 1)
        col.addLayout(row, 1)
        self.ridge = Ridge(win)
        col.addWidget(self.ridge)
        self.outline = []
        self.recent = False
        self.rows = {}
        self.source_lines = []

    def _recent_menu(self, pos):
        item = self.items.itemAt(pos)
        if self.recent and item:
            recent_menu(self.win, item.data(Qt.UserRole), self.items.viewport().mapToGlobal(pos))

    def select(self, idx):
        self.recent = bool(idx)
        self.populate()

    def populate(self):
        self.items.clear()
        self.rows.clear()
        self.source_lines.clear()
        self.items.setAccessibleName('最近文档' if self.recent else '文档大纲')
        if self.recent:
            c = PALETTE[self.win.theme]
            for path, percent, marked in self.win.recent_items():
                icon = glyph('bookmark', c.accent) if marked else glyph('file', c.muted)
                item = QListWidgetItem(icon, Path(path).name)
                item.setData(Qt.UserRole, path)
                item.setToolTip(path + (f'\n上次读到 {percent}%' if percent else ''))
                self.items.addItem(item)
        else:
            for slug, title, level in self.outline:
                item = QListWidgetItem('\u2003' * (level-2) + title)
                item.setData(Qt.UserRole, slug)
                item.setToolTip(title)
                self.rows[slug] = self.items.count()
                if isinstance(slug, int):
                    self.source_lines.append(slug)
                self.items.addItem(item)
            if self.rows:
                self.items.setCurrentRow(0)
        self.empty.setText('暂无最近文档' if self.recent else '暂无章节标题')
        self.empty.setVisible(not self.items.count())
        self.items.setVisible(bool(self.items.count()))
        recolor(self.rail, PALETTE[self.win.theme])

    def highlight(self, slug):
        row = self.rows.get(slug)
        if row is not None and not self.recent and self.items.currentRow() != row:
            self.items.setCurrentRow(row)

    def highlight_source(self, top):
        if self.source_lines:
            self.highlight(self.source_lines[max(0, bisect_right(self.source_lines, top) - 1)])

    def _jump(self, item):
        if self.recent:
            self.win.load_file(item.data(Qt.UserRole))
        else:
            self.win.jump_to_heading(item.data(Qt.UserRole))


class Home(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName('home')
        self.setAttribute(Qt.WA_StyledBackground)
        col = QVBoxLayout(self)
        col.setSpacing(0)
        col.setContentsMargins(0, 0, 0, 0)
        col.addStretch(3)
        self.center = QWidget()
        self.center.setMaximumWidth(850)
        self.center.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row = QHBoxLayout()
        row.setContentsMargins(42, 0, 42, 0)
        row.addWidget(self.center)
        col.addLayout(row)
        col.addStretch(5)
        content = QVBoxLayout(self.center)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        self.hero = Ridge(win, hero=True)
        content.addWidget(self.hero)
        hero = QVBoxLayout(self.hero)
        hero.setContentsMargins(4, 0, 0, 0)
        hero.setSpacing(5)
        hero.addStretch()
        self.title = QLabel()
        self.title.setStyleSheet('font: bold 55px "Georgia", "DejaVu Serif", serif;')
        hero.addWidget(self.title)
        self.caption = QLabel('Markdown  阅读与写作')
        self.caption.setObjectName('minor')
        self.caption.setStyleSheet('font-size: 15px; letter-spacing:1px;')
        hero.addWidget(self.caption)
        hero.addSpacing(16)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        for text, action, key, role in [('新建文档', win._new_file, 'plus', 'primary'),
                                        ('打开文件', win.open_file_dialog, 'folder', 'secondary')]:
            btn = button(text, text, action, key, role)
            btn.setFixedSize(122, 38)
            actions.addWidget(btn)
        actions.addStretch()
        hero.addLayout(actions)
        hero.addStretch()
        head = QHBoxLayout()
        head.setContentsMargins(4, 22, 2, 9)
        heading = QLabel('最近打开')
        heading.setObjectName('section')
        head.addWidget(heading)
        head.addStretch()
        head.addWidget(button('快速跳转   Ctrl+K', '快速跳转  Ctrl+K', win.quick_jump, 'search', 'minor'))
        head.addWidget(button('使用手册   F1', '使用手册  F1', win.open_guide, 'read', 'minor'))
        content.addLayout(head)
        self.has_marks = False
        self._entries_key = None
        self.entries = QVBoxLayout()
        self.entries.setSpacing(0)
        content.addLayout(self.entries)

    def refresh(self):
        c = PALETTE[self.win.theme]
        height = self.win.height()
        self.hero.setFixedHeight(175 if height < 610 else min(276, height//3))
        count = max(1, min(6, (height - self.hero.height() - 204)//49))
        self.has_marks = bool(self.win._bookmarks())
        rows = list(self.win.recent_items())[:count]
        key = (self.win.theme, tuple(rows))
        if key == self._entries_key:
            return
        self._entries_key = key
        self.title.setText(f'Type<span style="color:{c.accent}">Red</span>')
        while self.entries.count():
            widget = self.entries.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        if not rows:
            empty = QLabel('拖入 Markdown、文本或 XMind 文件，从这里开始。')
            empty.setObjectName('minor')
            empty.setFixedHeight(48)
            self.entries.addWidget(empty)
        for path, percent, marked in rows:
            file = Path(path)
            tip = path + (f'\n上次读到 {percent}%' if percent else '') + ('  ·  有书签' if marked else '')
            entry = button('', tip, lambda f=path: self.win.load_file(f))
            entry.setContextMenuPolicy(Qt.CustomContextMenu)
            entry.customContextMenuRequested.connect(
                lambda pos, f=path, btn=entry: recent_menu(self.win, f, btn.mapToGlobal(pos)))
            entry.setMinimumWidth(0)
            entry.setMaximumWidth(1700)
            entry.setFixedHeight(48)
            entry.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            line = QHBoxLayout(entry)
            line.setContentsMargins(10, 0, 14, 0)
            icon = QLabel()
            icon.setPixmap(glyph('bookmark' if marked else 'file', c.accent).pixmap(17, 17))
            line.addWidget(icon)
            name = QLabel()
            name.setTextFormat(Qt.PlainText)
            name.setText(name.fontMetrics().elidedText(file.name, Qt.ElideMiddle, 274))
            name.setMinimumWidth(0)
            line.addWidget(name, 1)
            folder = QLabel()
            folder.setObjectName('minor')
            folder.setTextFormat(Qt.PlainText)
            folder.setText(folder.fontMetrics().elidedText(file.parent.name, Qt.ElideMiddle, 136))
            line.addWidget(folder)
            if any(row[1] for row in rows):
                progress = QLabel('已读完' if percent == 100 else f'读到 {percent}%' if percent else '')
                progress.setObjectName('minor')
                progress.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
                progress.setFixedWidth(74)
                line.addWidget(progress)
            arrow = QLabel()
            arrow.setPixmap(glyph('next', c.muted).pixmap(17, 17))
            line.addWidget(arrow)
            for label in entry.findChildren(QLabel):
                label.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.entries.addWidget(entry)
        recolor(self, c)
