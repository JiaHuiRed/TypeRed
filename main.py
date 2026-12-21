# author Red
# TypeRed — Markdown Reader & Editor v0.9.2
#//#260518 Red 0.3.0 编辑模式/实时预览/Markdown格式快捷键/上下标高亮渲染
#//#260518 Red 0.3.1 欢迎页详细化/修复代码围栏嵌套渲染/README补全快捷键
#//#260518 Red 0.3.2 pygments_css缓存/字数统计/编辑模式Ctrl+F指向编辑区
#//#260519 Red 0.3.3 纯Qt边缘缩放覆盖层/修复Win11无边框窗口无法调整大小
#//#260519 Red 0.4.0 查找替换(Ctrl+H)/图片拖入自动插入语法/插入表格对话框(Ctrl+Shift+T)
#//#260519 Red 0.4.1 修复通过右键"打开方式"启动时显示欢迎页而非目标文件
#//#260519 Red 0.4.2 修复含BOM的UTF-8文件首行标题无法渲染
#//#260519 Red 0.4.3 任务栏图标支持最小化/还原切换/绿灯最大化还原
#//#260519 Red 0.4.4 修复绿灯还原不回正确尺寸/任务栏SWP_FRAMECHANGED生效
#//#260519 Red 0.4.5 修复关闭时保存最大化尺寸导致下次启动过大/默认窗口尺寸缩小
#//#260520 Red 0.4.6 链接拦截(内链渲染/外链浏览器)/导航历史Alt+左右/修夋HTML块内Markdown渲染
#//#260521 Red 0.5.0 行号显示/自动保存30s/TOC拖拽调宽/性能优化(MD复用+渲染缓存)/修复左下角缩放/修复保存触发重载
#//#260522 Red 0.5.1 修复右侧边缘缩放与WebView滚动条重叠（右侧检测边距缩小至4px）
#//#260523 Red 0.5.2 修复正文目录锚点无法跳转（JS优先preventDefault + Python同文件fragment检测）
#//#260601 Red 0.6.4 修复mistune HTML标签转义问题
#//#260528 Red 0.5.6 提取JS和欢迎页到frontend/、文件监听器去重
#//#260601 Red 0.6.0 mistune 替换 markdown 渲染引擎 / 自定义 TOC + 代码高亮渲染器
#//#260601 Red 0.6.1 支持打开 .xmind 思维导图文件（Zen JSON + 旧版 XML 格式）/ 思维导图模式CSS
#//#260601 Red 0.6.2 真毛玻璃：WA_TranslucentBackground + paintEvent半透明背景 + 标题栏/搜索栏/状态栏透明
#//#260914 Red 0.8.1 导出 HTML / 系统打印（隐藏视图全量渲染，light 主题无 TOC）；修 _typograph 裸 pre 标签残留（0.6.5 起）
#//#260914 Red 0.8.2 预览/编辑器左右互换：渲染预览占据左侧主阅读位，编辑器移至右侧
#//#260930 Red 0.8.3 修超大文件预览白屏与多标签预览错页，预览页 CSP 脚本隔离，原子保存/渲染取消/目录高亮等健壮性修复
#//#261221 Red 0.8.4 修复图片与文档链接、跨标签保存、外部冲突、刷新和长文查找

import sys
import os
import re
import html
import ctypes
import tempfile
import json
import hashlib
import secrets
from dataclasses import dataclass
from pathlib import Path


import emoji
import mistune
from pygments import highlight
from pygments.lexers import get_lexer_by_name
from pygments.formatters import HtmlFormatter

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QFileDialog, QLabel, QPushButton, QSizeGrip,
    QPlainTextEdit, QPlainTextDocumentLayout, QSplitter, QLineEdit, QTabBar,
    QDialog, QSpinBox, QFormLayout, QDialogButtonBox, QMessageBox,
    QStackedWidget,
)
from PySide6.QtCore import (
    Qt, QUrl, QStandardPaths, QPointF, QRectF, QRect, QEvent, QObject,
    QFileSystemWatcher, QSettings, QSize, QPoint, QTimer,
    QThread, Signal, QSignalBlocker,
)
from PySide6.QtGui import (
    QIcon, QDragEnterEvent, QDropEvent, QKeySequence, QShortcut,
    QPainter, QColor, QPixmap, QFont, QPainterPath, QLinearGradient,
    QTextCursor, QTextDocument, QRegion, QDesktopServices,
)

from bisect import bisect_right
from studio import PALETTE, Cat, Home, PathButton, QuickJump, Sidebar, TitleBar, button, glyph, recolor, style
from document_io import RecoveryStore, embed_images, valid_position, valid_session, write_output

VERSION  = "0.9.2"
APP_NAME = "TypeRed"
BASE_DIR = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))


def _cleanup_typered_tmp(path: str) -> None:
    """清理上一次超大页面写入的临时文件，避免堆积。"""
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass

MAX_RECENT = 10
SUPPORTED_EXTS = ('.md', '.markdown', '.mdown', '.txt', '.xmind')
# 渐进渲染阈值：>50KB 启用分块，>256KB 异步渲染
CHUNK_THRESHOLD = 50 * 1024
CHUNK_INITIAL = 5  # 首屏渲染块数
# QWebEngine setHtml has a 2 MiB limit after percent-encoding; leave headroom.
MAX_SET_HTML_ENCODED_BYTES = 1_800_000

# ── 主题定义 ──────────────────────────────────────────────────────────────────

THEMES = list(PALETTE)
GUIDE = os.path.join(BASE_DIR, 'frontend', 'welcome.md')

THEME_PYG: dict[str, str] = {
    'light':    'friendly',
    'eye-care': 'friendly',
    'cream':    'autumn',
    'dark':     'monokai',
    'night':    'monokai',
}

# ── Tab 数据 ──────────────────────────────────────────────────────────────────

@dataclass
class _TabData:
    """单个标签页的状态快照。"""
    path: str = ''
    text: str = ''
    modified: bool = False
    is_xmind: bool = False
    disk_hash: bytes | None = None
    encoding: str = 'utf-8'
    newline: str = os.linesep
    scroll_y: int = 0
    progress: int = 0
    cursor: int = 0

    anchor: tuple[int, int] | None = None
    document: QTextDocument | None = None
    recovered: bool = False
    mark: int | None = None
    mark_cursor: QTextCursor | None = None

    @property
    def read_only(self):
        return self.is_xmind or self.path == GUIDE

    @property
    def label(self):
        return '使用手册' if self.path == GUIDE else os.path.basename(self.path) or 'untitled.md'

    def restore_position(self, item):
        signature = item.get('signature')
        if signature is not None and (not self.disk_hash or signature != self.disk_hash.hex()):
            return
        self.cursor, self.scroll_y = item['cursor'], item['scroll']
        self.anchor = tuple(item['anchor']) if item.get('anchor') else None
        progress = item.get('progress')
        if type(progress) is int and 0 <= progress <= 100:
            self.progress = progress

    def set_mark(self, line):
        self.mark = line
        self.mark_cursor = None
        if self.document is not None and line is not None:
            block = self.document.findBlockByNumber(min(line, self.document.blockCount() - 1))
            self.mark_cursor = QTextCursor(block)



# ── 程序化图标 ────────────────────────────────────────────────────────────────

def make_app_icon() -> QIcon:
    size = 256
    pix  = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    grad = QLinearGradient(QPointF(0, 0), QPointF(size, size))
    grad.setColorAt(0.0, QColor('#5b7cf7'))
    grad.setColorAt(1.0, QColor('#8b5cf6'))
    path = QPainterPath()
    path.addRoundedRect(QRectF(10, 10, size - 20, size - 20), 54, 54)
    p.fillPath(path, grad)
    font = QFont('Segoe UI', 100, QFont.Bold)
    p.setFont(font)
    p.setPen(QColor(255, 255, 255, 230))
    p.drawText(pix.rect(), Qt.AlignCenter, 'TR')
    p.end()
    return QIcon(pix)


# ── Markdown 渲染 ─────────────────────────────────────────────────────────────

def _document_url(url: str) -> str:
    """转成相对 file 基址可解析的路径，保留转义、查询串与章节名。"""
    if re.match(r'^file:///(?!/)', url, re.I):
        url = url[7:]
    elif re.match(r'^[a-z]:(?:/|\\|%5c)', url, re.I):
        url = '/' + url
    elif re.match(r'^[a-z][a-z0-9+.-]*:|^//', url, re.I):
        return url
    return re.sub(r'\\|%5c', '/', url, flags=re.I)


class _SourceState(mistune.BlockState):
    def process(self, src):
        super().process(src)
        if not self.parent:
            self._newlines = [m.start() for m in re.finditer('\n', src)]

    def mark(self, token, offset):
        if not self.parent and token is not None:
            token.setdefault('_source_line', bisect_right(self._newlines, offset - 1))

    def add_paragraph(self, text):
        super().add_paragraph(text)
        self.mark(self.last_token(), self.cursor)


class _SourceParser(mistune.BlockParser):
    state_cls = _SourceState

    def parse_method(self, match, state):
        start = len(state.tokens)
        result = super().parse_method(match, state)
        if not state.parent:
            for token in state.tokens[start:]:
                state.mark(token, match.start())
        return result


class TypeRedRenderer(mistune.HTMLRenderer):
    def __init__(self):
        super().__init__(escape=False)
        self.toc_entries: list[tuple[int, str, str]] = []
        self._slugs = {}

    def render_token(self, token, state):
        result = super().render_token(token, state)
        if '_source_line' in token and token['type'] != 'block_html':
            return re.sub(r'^(\s*<[a-zA-Z0-9]+)', lambda m: m[0] + f' data-source-line="{token["_source_line"]}"',
                          result, count=1)
        return result

    def text(self, text: str) -> str:
        # 只处理展示文字。源码、代码示例、URL 和 HTML 属性原样保留。
        if ':' in text:
            text = emoji.emojize(text, language='alias')
        return _typograph(super().text(text))

    def link(self, text: str, url: str, title: str | None = None) -> str:
        return super().link(text, _document_url(url), title)

    def image(self, text: str, url: str, title: str | None = None) -> str:
        return super().image(text, _document_url(url), title)

    def reset_toc(self):
        self.toc_entries.clear()
        self._slugs.clear()

    def heading(self, text: str, level: int) -> str:
        slug = re.sub(r'<[^>]+>', '', text)
        slug = re.sub(r'[^\w\u4e00-\u9fff]+', '-', slug).strip('-').lower()
        if not slug:
            slug = 'heading'
        base = slug
        i = self._slugs.get(base, 1)
        while slug in self._slugs:
            slug = f'{base}-{i}'
            i += 1
        self._slugs[base] = i
        self._slugs.setdefault(slug, 1)
        self.toc_entries.append((level, slug, text))
        return f'<h{level} id="{slug}">{text}<a class="headerlink" href="#{slug}">\u00b6</a></h{level}>'

    def block_code(self, text: str, info: str | None = None) -> str:
        # #260828 Red 0.8.0 代码块加语言标签与复制按钮（复制原文由 JS 取 code.textContent）
        lang = info.strip().split()[0] if info else ''
        safe_lang = html.escape(lang, quote=True)
        head = (
            f'<div class="code-head"><span class="code-lang">{safe_lang}</span>'
            f'<button class="code-copy" type="button" aria-label="复制代码">复制</button></div>'
        )
        if lang:
            try:
                lexer = get_lexer_by_name(lang)
                highlighted = highlight(text, lexer, HtmlFormatter(nowrap=True))
                return (f'<div class="codehilite">{head}'
                        f'<pre><code class="language-{safe_lang}">{highlighted}</code></pre></div>')
            except Exception:
                pass
        return (f'<div class="codehilite">{head}'
                f'<pre><code>{html.escape(text)}</code></pre></div>')


_TOC_TAG_STRIP = re.compile(r'<[^>]+>')


def build_toc(entries: list[tuple[int, str, str]]) -> str:
    filtered = [(l, s, t) for l, s, t in entries if 2 <= l <= 4]
    if not filtered:
        return ''
    lines = ['<ul>']
    prev = 2
    for level, slug, text in filtered:
        while level < prev:
            lines.append('</ul></li>')
            prev -= 1
        while level > prev:
            lines.append('<ul>')
            prev += 1
        # #260828 Red 0.8.0 侧栏标题会被 ellipsis 截断，补 title 让悬停能看到全文
        plain = _TOC_TAG_STRIP.sub('', text).replace('"', '&quot;')
        lines.append(f'<li><a href="#{slug}" title="{plain}" data-level="{level}">{text}</a>')
    while prev > 2:
        lines.append('</ul></li>')
        prev -= 1
    lines.append('</ul>')
    return '\n'.join(lines)


# ── 智能排版替换 ──────────────────────────────────────────────────────────
#//#260601 Red 0.6.5 markdown-it typographer 风格的智能排版 + emoji

_TYPOGRAPH = [
    (r'\.\.\.',              '\u2026'),  # ... → …
    (r'(?<!-)--(?!-)',       '\u2014'),  # -- → — (em dash, not ---)
    (r'-&gt;',               '\u2192'),  # -> → → (HTML-escaped >)
    (r'&lt;-',               '\u2190'),  # <- → ←
    (r'=&gt;',               '\u21d2'),  # => → ⇒
    (r'\(c\)',               '\u00a9'),  # (c) → ©
    (r'\(r\)',               '\u00ae'),  # (r) → ®
    (r'\(tm\)',              '\u2122'),  # (tm) → ™
]

def _typograph(text: str) -> str:
    for pattern, repl in _TYPOGRAPH:
        text = re.sub(pattern, repl, text)
    return text


# ── 块级拆分与渐进渲染 ─────────────────────────────────────────────────────────
#//#260615 Red 0.7.7 大文档分块渐进加载

def _chunk_rendered_html(body: str, chunk_size: int = 30) -> list[str]:
    """将渲染后的 HTML 按顶层块级元素切分成块，用于渐进加载。

    通过跟踪标签嵌套深度正确识别顶层元素边界（含 <ul>/<blockquote>/<pre> 等嵌套结构）。
    """
    TOP_TAGS = {'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'div', 'pre',
                'ul', 'ol', 'blockquote', 'table', 'hr', 'figure', 'dl'}
    VOID_TAGS = {
        'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
        'meta', 'param', 'source', 'track', 'wbr',
    }
    any_tag = re.compile(r'<(/?)(\w+)[^>]*?(/?)>')

    stack: list[str] = []
    split_points = [0]

    for match in any_tag.finditer(body):
        tag = match.group(2).lower()
        if tag not in TOP_TAGS:
            continue
        is_closing = bool(match.group(1))
        is_self_closing = bool(match.group(3))
        if is_closing:
            if stack and stack[-1] == tag:
                stack.pop()
                if not stack:
                    split_points.append(match.end())
        elif is_self_closing or tag in VOID_TAGS:
            if not stack:
                split_points.append(match.end())
        elif not is_self_closing:
            if not stack:
                # 新顶层元素开始 —— split_points 已在前面记录
                pass
            stack.append(tag)

    blocks = []
    for i in range(len(split_points) - 1):
        blk = body[split_points[i]:split_points[i + 1]].strip()
        if blk:
            blocks.append(blk)
    if split_points and split_points[-1] < len(body):
        trailing = body[split_points[-1]:].strip()
        if trailing:
            blocks.append(trailing)

    return ['\n'.join(blocks[i:i + chunk_size]) for i in range(0, len(blocks), chunk_size)]


def render_chunked(text: str, initial_chunks: int = 5) -> tuple[str, str, str]:
    """分块渲染：全量渲染获取正确 HTML + TOC，然后切块供渐进加载。

    Returns:
        (initial_body_html, remaining_chunks_json, toc_html)
    """
    body, toc = render_markdown(text)
    chunks = _chunk_rendered_html(body)
    if len(chunks) <= initial_chunks + 1:
        return body, '[]', toc
    initial = '\n'.join(chunks[:initial_chunks])
    remaining = json.dumps(chunks[initial_chunks:])
    return initial, remaining, toc


_MD_INSTANCE: mistune.Markdown | None = None


def _get_md_instance() -> mistune.Markdown:
    """获取/创建全局复用的 mistune Markdown 实例。"""
    global _MD_INSTANCE
    if _MD_INSTANCE is None:
        _MD_INSTANCE = _create_md_instance()
    return _MD_INSTANCE


def _render_to_body_toc(text: str, own_md: bool = False) -> tuple[str, str]:
    """共享渲染核心：Markdown → body HTML + TOC。
    
    后台线程渲染时传入 own_md=True，使用独立 mistune 实例避免线程竞态。
    """
    if own_md:
        md = _create_md_instance()
    else:
        md = _get_md_instance()
    md.renderer.reset_toc()
    body = md(text)
    toc = build_toc(md.renderer.toc_entries)
    return body, toc


def render_markdown(text: str) -> tuple[str, str]:
    return _render_to_body_toc(text)


def _create_md_instance():
    """创建独立的 mistune Markdown 实例（线程安全）。"""
    inline = mistune.InlineParser(hard_wrap=True)
    plugins = [mistune.plugins.import_plugin(p) for p in [
        'speedup', 'table', 'footnotes', 'def_list', 'abbr',
        'mark', 'superscript', 'subscript', 'strikethrough',
        'task_lists', 'url',
    ]]
    return mistune.Markdown(
        renderer=TypeRedRenderer(), block=_SourceParser(), inline=inline, plugins=plugins,
    )


def _content_fingerprint(text: str) -> str:
    """返回文本的短指纹，替代 hash() 以保证跨进程稳定。"""
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:16]


def _json_safe_embed(s: str) -> str:
    """将 JSON 字符串安全嵌入 HTML <script> 标签内。"""
    return re.sub(r'</script>', r'<\\/script>', s, flags=re.IGNORECASE).replace('<!--', '<\\!--')


class _ExternalChange(Exception):
    """自打开或上次写入以来，文件已被其他程序改写或删除。"""


def _disk_hash(data: bytes) -> bytes:
    return hashlib.blake2b(data, digest_size=16).digest()


def _read_document(path: str) -> _TabData:
    if path == GUIDE:
        text = Path(GUIDE).read_text(encoding='utf8')
        return _TabData(path=GUIDE, text=text.replace('__APP_NAME__', APP_NAME).replace('__VERSION__', VERSION))
    if not os.path.isfile(path):
        raise FileNotFoundError(f'找不到文件 {path}')
    if path.lower().endswith('.xmind'):
        text = _xmind_to_markdown(path)
        if not text:
            raise ValueError('无法解析 XMind 文件')
        return _TabData(path=path, text=text, is_xmind=True)
    if not path.lower().endswith(SUPPORTED_EXTS):
        raise ValueError('不支持的附件类型，请用对应应用打开')
    data = Path(path).read_bytes()
    if b'\0' in data:
        raise ValueError('无法作为文本打开二进制文件')
    encoding = 'utf-8-sig' if data.startswith(b'\xef\xbb\xbf') else 'utf-8'
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        encoding = 'gbk'
        text = data.decode(encoding)
    line_end = re.search(r'\r\n|\n|\r', text)
    return _TabData(path=path, text=text.replace('\r\n', '\n').replace('\r', '\n'),
                    disk_hash=_disk_hash(data), encoding=encoding,
                    newline=line_end.group() if line_end else os.linesep)


def _atomic_write(path: str, data: bytes, expected: bytes | None) -> bytes:
    # 临时文件用唯一名称。替换前再次核对磁盘版本，不依赖监听器的投递顺序或时间戳精度。
    tmp = tempfile.NamedTemporaryFile(dir=os.path.dirname(path), prefix='.typered-', delete=False)
    try:
        with tmp:
            tmp.write(data)
        try:
            current = _disk_hash(Path(path).read_bytes())
        except FileNotFoundError:
            current = None
        if current != expected:
            raise _ExternalChange()
        os.replace(tmp.name, path)
    finally:
        _cleanup_typered_tmp(tmp.name)
    return _disk_hash(data)


class _ChunkedRenderWorker(QThread):
    """后台线程执行分块 Markdown 渲染（全量 → 切块 → 渐进加载）。"""
    rendered = Signal(int, str, str, str)  # request_id, initial_body, remaining_json, toc

    def __init__(self, text: str, title: str, request_id: int, parent=None):
        super().__init__(parent)
        self._text = text
        self._title = title
        self._request_id = request_id

    def run(self):
        try:
            #260930 Red 分阶段响应中断：被新渲染取代后不再烧 CPU 跑完旧任务
            if self.isInterruptionRequested():
                return
            full_body, toc = _render_to_body_toc(self._text, own_md=True)
            if self.isInterruptionRequested():
                return
            chunks = _chunk_rendered_html(full_body)
            if self.isInterruptionRequested():
                return
            initial = '\n'.join(chunks[:CHUNK_INITIAL])
            remaining = json.dumps(chunks[CHUNK_INITIAL:])
        except Exception as ex:
            #260828 Red 异常文本可能含 < > 等字符，转义后再插进页面，避免破页
            initial, remaining, toc = (
                f'<p style="color:red">渲染失败：{html.escape(str(ex))}</p>', '[]', ''
            )
        self.rendered.emit(self._request_id, initial, remaining, toc)


_PYG_CACHE: dict[str, str] = {}


def pygments_css(theme: str) -> str:
    if theme not in _PYG_CACHE:
        try:
            _PYG_CACHE[theme] = HtmlFormatter(style=THEME_PYG.get(theme, 'friendly')).get_style_defs('.codehilite')
        except Exception:
            _PYG_CACHE[theme] = ''
    return _PYG_CACHE[theme]


# ── XMind 思维导图解析 ─────────────────────────────────────────────────────────

def _xmind_to_markdown(path: str) -> str:
    import zipfile, json, xml.etree.ElementTree as ET
    try:
        with zipfile.ZipFile(path) as zf:
            if 'content.json' in zf.namelist():
                data = json.loads(zf.read('content.json'))
                return _xmind_zen_to_md(data)
            if 'content.xml' in zf.namelist():
                tree = ET.parse(zf.open('content.xml'))
                return _xmind_8_to_md(tree)
    except Exception:
        return ''


def _xmind_zen_to_md(data: list) -> str:
    lines = [f'# {APP_NAME} — XMind 思维导图\n']
    for sheet in data:
        root = sheet.get('rootTopic', {})
        _xmind_topic(lines, root, 2)
    return '\n'.join(lines)

def _xmind_topic(lines: list, topic: dict, level: int):
    title = topic.get('title', '').strip()
    note = topic.get('notes', {}).get('plain', {}).get('content', '').strip()
    if title:
        marker = '#' * min(level, 6)
        lines.append(f'{marker} {title}')
        if note:
            for p in note.split('\n'):
                lines.append(f'> {p}')
        lines.append('')
    children = topic.get('children', {}).get('attached', [])
    for child in children:
        _xmind_topic(lines, child, level + 1)

def _xmind_8_to_md(tree) -> str:
    ns = {'x': 'urn:xmind:xmap:xmlns:content:2.0'}
    lines = [f'# {APP_NAME} — XMind 思维导图\n']
    for sheet in tree.findall('.//x:sheet', ns):
        title_el = sheet.find('x:title', ns)
        title = title_el.text.strip() if title_el is not None and title_el.text else ''
        if title:
            lines.append(f'## {title}\n')
        topic = sheet.find('x:topic', ns)
        if topic is not None:
            _xmind_xml_topic(topic, lines, 3, ns)
    return '\n'.join(lines)

def _xmind_xml_topic(topic, lines: list, level: int, ns: dict):
    title_el = topic.find('x:title', ns)
    title = title_el.text.strip() if title_el is not None and title_el.text else ''
    if title:
        marker = '#' * min(level, 6)
        lines.append(f'{marker} {title}')
        lines.append('')
    for child in topic.findall('x:children/x:topics/x:topic', ns):
        _xmind_xml_topic(child, lines, level + 1, ns)


#260828 Red 缓存用 None 做「尚未加载」哨兵：早先判 `not _CSS_CACHE`，读盘失败
# 存 '' 后每次 build_page 都会再试一遍磁盘，文件真丢时变成每帧 IO。
_CSS_CACHE: str | None = None
_JS_CACHE: str | None = None

def _load_css() -> str:
    global _CSS_CACHE
    if _CSS_CACHE is None:
        try:
            with open(os.path.join(BASE_DIR, 'frontend', 'style.css'), encoding='utf-8') as f:
                colors = ''.join(
                    f'html.{theme} {{--bg:{c.paper};--bg-sidebar:{c.rail};--text:{c.text};'
                    f'--text-muted:{c.muted};--link:{c.accent};--border:{c.line};--code-bg:{c.well};}}'
                    for theme, c in PALETTE.items())
                _CSS_CACHE = colors + f.read().lstrip('\ufeff')
        except Exception:
            _CSS_CACHE = ''
    return _CSS_CACHE

def _load_js() -> str:
    global _JS_CACHE
    if _JS_CACHE is None:
        try:
            with open(os.path.join(BASE_DIR, 'frontend', 'script.js'), encoding='utf-8') as f:
                _JS_CACHE = f.read()
        except Exception:
            _JS_CACHE = ''
    return _JS_CACHE


def build_page(body: str, toc: str, theme: str, title: str = '', is_xmind: bool = False) -> str:
    css_content = _load_css()
    js_content = _load_js()
    toc_block = f'<nav id="toc">{toc}</nav><div id="toc-resize"></div>' if toc.strip() else ''
    extra_class = f' mindmap' if is_xmind else ''
    #260930 Red 每页随机 nonce：只有内置脚本放行，正文里的原生 <script>/事件属性一律被 CSP 拦截
    nonce = secrets.token_hex(16)
    csp = f"script-src 'nonce-{nonce}'; object-src 'none'"
    return f"""<!DOCTYPE html>
<html class="{theme}{extra_class}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<title>{html.escape(title)}</title>
<style>{css_content}</style>
<style>{pygments_css(theme)}</style>
</head>
<body>
<div id="layout">
  {toc_block}
  <article id="content">{body}</article>
</div>
<script nonce="{nonce}">{js_content}</script>
</body>
</html>"""


# ── 分块页面生成（渐进加载）────────────────────────────────────────────────

_CHUNKED_JS = r"""
<script nonce="%NONCE%">
(function(){
'use strict';
var chunks = %CHUNKS_JSON%;
var idx = 0, BUFFER = 600, BATCH = 5;
var content = document.getElementById('content');
var hint = document.getElementById('content-loading');

window.typeRedLong = chunks.length >= 24 || chunks.some(chunk => chunk.length > 250000);
function append(count) {
  var end = Math.min(chunks.length, idx + count);
  var fragment = document.createDocumentFragment();
  while (idx < end) {
    var d = document.createElement('div');
    if (window.typeRedLong) d.className = 'long-chunk';
    d.innerHTML = chunks[idx];
    chunks[idx++] = null;
    fragment.appendChild(d);
  }
  content.appendChild(fragment);
  if (idx === chunks.length) {
    hint.style.display = 'none';
    window.removeEventListener('scroll', loadMore);
  }
}

function loadMore() {
  while (idx < chunks.length && document.body.scrollHeight - innerHeight - scrollY <= BUFFER) {
    append(BATCH);
  }
}

// 普通浏览保持渐进加载。全文查找、跳至未挂载的标题和恢复远处阅读位置才补齐正文。
window.typeRedLoadThrough = function(line) {
  const start = idx;
  while (idx < chunks.length) {
    var match = chunks[idx].match(/data-source-line="([0-9]+)"/);
    if (match && Number(match[1]) > line) break;
    append(1);
  }
  if (idx > start && idx < chunks.length) append(1);
};
// 目标位于块末尾时，留出下方的视口高度，避免 scrollIntoView 被截断。
window.typeRedLoadTarget = function(id, slug) {
  while (idx < chunks.length && !document.getElementById(id) && !document.getElementById(slug)
         && !document.getElementsByName(id).length) append(BATCH);
  if (idx < chunks.length) append(1);
};
window.typeRedLoadAll = function() {
  if (idx < chunks.length) append(chunks.length - idx);
};
window.addEventListener('scroll', loadMore, {passive:true});
loadMore();
})();
</script>
"""


def build_chunked_page(initial_body: str, remaining_json: str, toc: str, theme: str, title: str = '') -> str:
    """构建带渐进加载的分块预览页面。"""
    css_content = _load_css()
    js_content = _load_js()
    toc_block = f'<nav id="toc">{toc}</nav><div id="toc-resize"></div>' if toc.strip() else ''
    # 注入分块 JS（先换 nonce 再嵌 JSON，防止 </script> 提前闭合标签）
    nonce = secrets.token_hex(16)
    csp = f"script-src 'nonce-{nonce}'; object-src 'none'"
    loader = _CHUNKED_JS.replace('%NONCE%', nonce).replace('%CHUNKS_JSON%', _json_safe_embed(remaining_json))
    return f"""<!DOCTYPE html>
<html class="{theme}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<title>{html.escape(title)}</title>
<style>{css_content}</style>
<style>{pygments_css(theme)}</style>
<style>
#content-loading {{ text-align:center; padding:2em; color:var(--text-muted); font-size:14px; }}
</style>
</head>
<body>
<div id="layout">
  {toc_block}
  <article id="content">{initial_body}</article>
</div>
<div id="content-loading" style="display:{'none' if remaining_json == '[]' else 'block'}">加载中…</div>
<script nonce="{nonce}">{js_content}</script>
{loader}
</body>
</html>"""


# ── 拖拽过滤器 ────────────────────────────────────────────────────────────────

class DragFilter(QObject):

    def __init__(self, win: 'TypeRedWindow'):
        super().__init__(win)
        self._win = win

    def eventFilter(self, obj, event):
        t = event.type()
        if t == QEvent.Type.DragEnter:
            for u in event.mimeData().urls():
                if u.toLocalFile().lower().endswith(SUPPORTED_EXTS):
                    event.acceptProposedAction()
                    return True
        elif t == QEvent.Type.Drop:
            for u in event.mimeData().urls():
                path = u.toLocalFile()
                if path.lower().endswith(SUPPORTED_EXTS):
                    self._win.load_file(path)
                    return True
        return False



# ── 自定义页面（链接拦截）────────────────────────────────────────────────────

#260526 Red MarkdownPage 移入 _init_view 延迟加载，避免模块级导入 QtWebEngine


# ── 行号区 ────────────────────────────────────────────────────────────────────

class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):
        return QSize(self._editor._line_number_width(), 0)

    def paintEvent(self, e):
        self._editor._paint_line_numbers(e)


# ── Markdown 编辑器 ───────────────────────────────────────────────────────────

class Editor(QPlainTextEdit):
    """带 Markdown 格式快捷键的纯文本编辑器。"""
    _IMG_EXTS = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg', '.ico', '.tiff', '.tif', '.avif')

    def __init__(self, on_change):
        super().__init__()
        self._on_change = on_change
        self._theme = 'light'
        self.setFont(QFont('Cascadia Code, JetBrains Mono, Consolas, Courier New', 13))
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setTabStopDistance(28)  # 约4个字符宽
        self.textChanged.connect(on_change)

        self._line_num_area = LineNumberArea(self)
        self.blockCountChanged.connect(self._update_line_number_width)
        self.updateRequest.connect(self._update_line_number_area)
        self._update_line_number_width(0)



    # ── 行号 ──────────────────────────────────────────────────────────────────

    def _line_number_width(self) -> int:
        digits = len(str(max(1, self.blockCount())))
        return 10 + self.fontMetrics().horizontalAdvance('9') * digits

    def _update_line_number_width(self, _):
        self.setViewportMargins(self._line_number_width(), 0, 0, 0)

    def refresh_line_numbers(self):
        """同步 viewportMargins 与行号区 geometry，两者用同一宽度。"""
        w = self._line_number_width()
        self.setViewportMargins(w, 0, 0, 0)
        cr = self.contentsRect()
        self._line_num_area.setGeometry(QRect(cr.left(), cr.top(), w, cr.height()))


    def attach(self, tab):
        if tab.document is None:
            doc = QTextDocument()
            doc.setDocumentLayout(QPlainTextDocumentLayout(doc))
            doc.setDefaultFont(self.font())
            doc.setPlainText(tab.text)
            doc.setModified(False)
            tab.document = doc
            tab.set_mark(tab.mark)
        # setDocument 会同步重置滚动条。此时读取 firstVisibleBlock 可能进入未完成的布局。
        with QSignalBlocker(self), QSignalBlocker(self.verticalScrollBar()):
            if self.document() is not tab.document:
                self.setDocument(tab.document)
                self._bound_doc = tab.document
            cursor = self.textCursor()
            cursor.setPosition(min(tab.cursor, tab.document.characterCount() - 1))
            self.setTextCursor(cursor)
        self.refresh_line_numbers()

    def _update_line_number_area(self, rect, dy):
        if dy:
            self._line_num_area.scroll(0, dy)
        else:
            self._line_num_area.update(0, rect.y(), self._line_num_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_number_width(0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self._line_num_area.setGeometry(
            QRect(cr.left(), cr.top(), self._line_number_width(), cr.height())
        )

    def _paint_line_numbers(self, event):
        painter = QPainter(self._line_num_area)
        bg, fg = PALETTE[self._theme].rail, PALETTE[self._theme].muted
        painter.fillRect(event.rect(), QColor(bg))

        block     = self.firstVisibleBlock()
        block_num = block.blockNumber()
        top    = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        line_h = self.fontMetrics().height()

        painter.setFont(self.font())
        painter.setPen(QColor(fg))
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(
                    QRect(0, top, self._line_num_area.width() - 5, line_h),
                    Qt.AlignRight | Qt.AlignVCenter,
                    str(block_num + 1)
                )
            block = block.next()
            top    = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_num += 1

    # ── 格式包裹 ──────────────────────────────────────────────────────────────

    def _wrap(self, marker: str, end: str = ''):
        if not end:
            end = marker
        cur = self.textCursor()
        if cur.hasSelection():
            text = cur.selectedText()
            cur.insertText(f'{marker}{text}{end}')
        else:
            pos = cur.position()
            cur.insertText(f'{marker}{end}')
            cur.setPosition(pos + len(marker))
            self.setTextCursor(cur)

    # ── 标题行 ────────────────────────────────────────────────────────────────

    def _set_heading(self, level: int):
        cur = self.textCursor()
        cur.movePosition(QTextCursor.StartOfLine)
        cur.movePosition(QTextCursor.EndOfLine, QTextCursor.KeepAnchor)
        line = cur.selectedText()
        line = re.sub(r'^#{1,6}\s*', '', line)
        prefix = '#' * level + ' ' if level > 0 else ''
        cur.insertText(prefix + line)

    # ── 列表 ──────────────────────────────────────────────────────────────────

    def _toggle_list(self, ordered: bool):
        cur = self.textCursor()
        cur.movePosition(QTextCursor.StartOfLine)
        cur.movePosition(QTextCursor.EndOfLine, QTextCursor.KeepAnchor)
        line = cur.selectedText()
        # 已有列表标记则去掉
        if re.match(r'^(\d+\.\s+|-\s+)', line):
            line = re.sub(r'^(\d+\.\s+|-\s+)', '', line)
        else:
            line = ('1. ' if ordered else '- ') + line
        cur.insertText(line)

    # ── Tab 缩进 ──────────────────────────────────────────────────────────────

    def keyPressEvent(self, e):
        if self.isReadOnly():
            return super().keyPressEvent(e)
        # Tab → 4 空格
        if e.key() == Qt.Key_Tab and not e.modifiers():
            self.insertPlainText('    ')
            return
        # Shift+Tab → 去除前4空格
        if e.key() == Qt.Key_Backtab:
            cur = self.textCursor()
            cur.movePosition(QTextCursor.StartOfLine)
            cur.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor,
                             min(4, len(self.document().findBlockByNumber(
                                 cur.blockNumber()).text())))
            txt = cur.selectedText()
            stripped = re.sub(r'^ {1,4}', '', txt)
            cur.insertText(stripped)
            return
        # Ctrl+B 粗体
        if e.key() == Qt.Key_B and e.modifiers() == Qt.ControlModifier:
            self._wrap('**')
            return
        # Ctrl+I 斜体
        if e.key() == Qt.Key_I and e.modifiers() == Qt.ControlModifier:
            self._wrap('*')
            return
        # Ctrl+Alt+S 删除线
        if e.key() == Qt.Key_S and e.modifiers() == (Qt.ControlModifier | Qt.AltModifier):
            self._wrap('~~')
            return
        # Ctrl+Shift+H 高亮
        if e.key() == Qt.Key_H and e.modifiers() == (Qt.ControlModifier | Qt.ShiftModifier):
            self._wrap('==')
            return
        # Ctrl+Shift+P 上标 ^
        if e.key() == Qt.Key_P and e.modifiers() == (Qt.ControlModifier | Qt.ShiftModifier):
            self._wrap('^')
            return
        # Ctrl+Shift+B 下标 ~
        if e.key() == Qt.Key_B and e.modifiers() == (Qt.ControlModifier | Qt.ShiftModifier):
            self._wrap('~')
            return
        # Ctrl+1~6 标题
        if e.modifiers() == Qt.ControlModifier and Qt.Key_1 <= e.key() <= Qt.Key_6:
            self._set_heading(e.key() - Qt.Key_0)
            return
        # Ctrl+0 取消标题
        if e.key() == Qt.Key_0 and e.modifiers() == Qt.ControlModifier:
            self._set_heading(0)
            return
        # Ctrl+Shift+U 无序列表
        if e.key() == Qt.Key_U and e.modifiers() == (Qt.ControlModifier | Qt.ShiftModifier):
            self._toggle_list(False)
            return
        # Ctrl+Shift+O 有序列表
        if e.key() == Qt.Key_O and e.modifiers() == (Qt.ControlModifier | Qt.ShiftModifier):
            self._toggle_list(True)
            return
        super().keyPressEvent(e)

    # ── 图片拖入 ──────────────────────────────────────────────────────────────

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            for u in e.mimeData().urls():
                if u.toLocalFile().lower().endswith(self._IMG_EXTS):
                    e.acceptProposedAction()
                    return
        super().dragEnterEvent(e)

    def dropEvent(self, e):
        if self.isReadOnly():
            return super().dropEvent(e)
        for u in e.mimeData().urls():
            path = u.toLocalFile()
            if path.lower().endswith(self._IMG_EXTS):
                # Markdown 中用绝对 URL 路径，空格、括号与 # 不再截断图片地址。
                src = u.path(QUrl.FullyEncoded).replace('(', '%28').replace(')', '%29')
                if u.host():
                    src = '//' + u.host() + src
                self.insertPlainText(f'![]({src})')
                e.acceptProposedAction()
                return
        super().dropEvent(e)

    def apply_theme(self, theme):
        self._theme = theme
        c = PALETTE[theme]
        self.setStyleSheet(f"""
            QPlainTextEdit {{
                background: {c.paper}; color: {c.text}; border: none;
                font-family: 'Cascadia Code', 'JetBrains Mono', Consolas, 'DejaVu Sans Mono', monospace;
                font-size: 15px; padding: 16px 20px;
                selection-background-color: {c.tint}; selection-color: {c.text};
            }}
        """)
        self._line_num_area.update()


class SearchBar(QWidget):
    def __init__(self, win: 'TypeRedWindow', view=None):
        super().__init__(win)
        self._view   = view
        self._win    = win
        self._editor = None
        self._case_sensitive = False
        self._whole_word = False
        self.setVisible(False)

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(8, 4, 8, 4)
        vbox.setSpacing(3)

        # 搜索行
        row1 = QWidget()
        h1 = QHBoxLayout(row1)
        h1.setContentsMargins(0, 0, 0, 0)
        h1.setSpacing(6)
        self.input = QLineEdit()
        self.input.setPlaceholderText('搜索…')
        self.input.setFixedHeight(26)
        self.input.textChanged.connect(self._search)
        self.input.returnPressed.connect(self._next)
        h1.addWidget(self.input)
        self._match_label = QLabel()
        h1.addWidget(self._match_label)

        self._btn_case = QPushButton('Aa')
        self._btn_case.setCheckable(True)
        self._btn_case.setFixedSize(26, 26)
        self._btn_case.setToolTip('大小写匹配')
        self._btn_case.toggled.connect(self._on_toggle_changed)
        h1.addWidget(self._btn_case)

        self._btn_word = QPushButton('W')
        self._btn_word.setCheckable(True)
        self._btn_word.setFixedSize(26, 26)
        self._btn_word.setToolTip('全词匹配')
        self._btn_word.toggled.connect(self._on_toggle_changed)
        h1.addWidget(self._btn_word)


        for label, fn in [('↑', self._prev), ('↓', self._next), ('✕', self.hide_bar)]:
            btn = QPushButton(label)
            btn.setFixedSize(26, 26)
            btn.clicked.connect(fn)
            h1.addWidget(btn)
        vbox.addWidget(row1)

        # 替换行
        self._replace_row = QWidget()
        h2 = QHBoxLayout(self._replace_row)
        h2.setContentsMargins(0, 0, 0, 0)
        h2.setSpacing(6)
        self.replace_input = QLineEdit()
        self.replace_input.setPlaceholderText('替换为…')
        self.replace_input.setFixedHeight(26)
        h2.addWidget(self.replace_input)
        btn_rep = QPushButton('替换')
        btn_rep.setFixedHeight(26)
        btn_rep.clicked.connect(self._replace_one)
        h2.addWidget(btn_rep)
        btn_rep_all = QPushButton('全部替换')
        btn_rep_all.setFixedHeight(26)
        btn_rep_all.clicked.connect(self._replace_all)
        h2.addWidget(btn_rep_all)
        self._replace_row.setVisible(False)
        vbox.addWidget(self._replace_row)

    def set_view(self, view):
        self._view = view
        view.page().findTextFinished.connect(self._found_in_view)

    def _found_in_view(self, result):
        if self.isVisible() and self._editor is None and self.input.text():
            total = result.numberOfMatches()
            self._match_label.setText(f'{result.activeMatch()}/{total}' if total else '无匹配')

    def set_target(self, editor=None):
        self._editor = editor
        self._btn_word.setVisible(editor is not None)
        self._match_label.clear()

    def show_bar(self, replace_mode: bool = False):
        self._replace_row.setVisible(replace_mode and self._editor is not None)
        self.setVisible(True)
        self.input.setFocus()
        self.input.selectAll()
        if self._editor is None and self.input.text():
            self._search(self.input.text())

    def hide_bar(self):
        self.setVisible(False)
        if self._editor:
            cur = self._editor.textCursor()
            cur.clearSelection()
            self._editor.setTextCursor(cur)
            self._editor.setFocus()
        elif self._view:
            self._view.page().runJavaScript("window.typeRedClearSearch?.()")
            self._view.findText('')
            self._view.setFocus()

    def _editor_flags(self):
        flags = QTextDocument.FindFlag(0)
        if self._case_sensitive:
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if self._whole_word:
            flags |= QTextDocument.FindFlag.FindWholeWords
        return flags

    def _view_flags(self):
        from PySide6.QtWebEngineCore import QWebEnginePage
        flags = QWebEnginePage.FindFlag(0)
        if self._case_sensitive:
            flags |= QWebEnginePage.FindFlag.FindCaseSensitively
        return flags

    def _on_toggle_changed(self):
        self._case_sensitive = self._btn_case.isChecked()
        self._whole_word = self._btn_word.isChecked()
        self._search(self.input.text())

    def _find_in_view(self, text: str, flags, direction=0):
        view = self._view
        if not view:
            return
        if not text:
            self._match_label.clear()
            view.page().runJavaScript('window.typeRedClearSearch?.()')
            view.findText('')
            return
        self._match_label.setText('查找中…')
        if not self._win._preview_ready:
            return  # 页面加载完成后会按当前输入重新搜索
        # 必须等浏览器把剩余段落插入 DOM，Qt 的页内搜索只看已挂载的文字。
        generation = self._win._render_generation

        def search(result):
            if (generation == self._win._render_generation and self.isVisible()
                    and self._editor is None and text == self.input.text()):
                if result:
                    self._match_label.setText(result)
                else:
                    view.findText(text, flags)

        js = f'window.typeRedFind?.({json.dumps(text)}, {json.dumps(self._case_sensitive)}, {direction})'
        view.page().runJavaScript(js, 0, search)

    def _search(self, text: str):
        if self._editor:
            # 逐字输入时从选区起点重新查找，避免每输入一个字符就跳到下一处。
            cur = self._editor.textCursor()
            cur.setPosition(cur.selectionStart())
            self._editor.setTextCursor(cur)
            if text:
                self._editor.find(text, self._editor_flags())
        elif self._view:
            self._find_in_view(text, self._view_flags())

    def _next(self):
        text = self.input.text()
        if self._editor:
            self._editor.find(text, self._editor_flags())
        elif self._view:
            self._find_in_view(text, self._view_flags(), 1)

    def _prev(self):
        text = self.input.text()
        if self._editor:
            self._editor.find(text, self._editor_flags() | QTextDocument.FindFlag.FindBackward)
        elif self._view:
            from PySide6.QtWebEngineCore import QWebEnginePage
            self._find_in_view(text, self._view_flags() | QWebEnginePage.FindFlag.FindBackward, -1)

    def _replace_one(self):
        text = self.input.text()
        if not self._editor or self._editor.isReadOnly() or not text:
            return
        cur = self._editor.textCursor()
        flags = self._editor_flags()
        if cur.hasSelection():
            match = self._editor.document().find(text, cur.selectionStart(), flags)
            if (not match.isNull() and match.selectionStart() == cur.selectionStart()
                    and match.selectionEnd() == cur.selectionEnd()):
                cur.insertText(self.replace_input.text())
                self._editor.setTextCursor(cur)
        self._editor.find(text, flags)

    def _replace_all(self):
        text = self.input.text()
        if not self._editor or self._editor.isReadOnly() or not text:
            return
        # 与查找共用 Qt 的大小写和全词规则。按原文插入路径，全部替换只需撤销一次。
        replacement = self.replace_input.text()
        flags = self._editor_flags()
        doc = self._editor.document()
        block = QTextCursor(doc)
        block.beginEditBlock()
        count = 0
        try:
            match = doc.find(text, 0, flags)
            while not match.isNull():
                match.insertText(replacement)
                count += 1
                match = doc.find(text, match.position(), flags)
        finally:
            block.endEditBlock()
        self._win.statusBar().showMessage(f'已替换 {count} 处' if count else '未找到匹配项')

    def apply_theme(self, theme):
        c = PALETTE[theme]
        self.setStyleSheet(f"""
            QPushButton {{padding: 0 3px; font-size: 12px;}}
            QPushButton:checked {{background:{c.tint}; color:{c.accent};}}
        """)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide_bar()
        else:
            super().keyPressEvent(e)

class _EdgeOverlay(QWidget):
    """透明覆盖层，`setMask` 只在窗口边缘接收鼠标事件，
       中间区域事件穿透到子部件。处理边缘拖拽缩放。"""
    _MARGIN    = 8   # 上/下/左 边缘宽度
    _MARGIN_R  = 4   # 260522 Red 右侧用更小边距，避免与 WebView 滚动条重叠
    _MIN_W     = 640
    _MIN_H     = 420
    _CURSORS   = {
        'tl': Qt.SizeFDiagCursor, 'tr': Qt.SizeBDiagCursor,
        'bl': Qt.SizeBDiagCursor, 'br': Qt.SizeFDiagCursor,
        'l': Qt.SizeHorCursor,    'r': Qt.SizeHorCursor,
        't': Qt.SizeVerCursor,    'b': Qt.SizeVerCursor,
    }

    def __init__(self, parent, window):
        super().__init__(parent)
        self._window    = window
        self._resizing  = False
        self._edge      = None
        self._start_pos = None
        self._start_geo = None
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)

    def _update_mask(self):
        w, h = self.width(), self.height()
        m, mr = self._MARGIN, self._MARGIN_R
        full  = QRegion(0, 0, w, h)
        inner = QRegion(m, m, w - m - mr, h - 2*m)  # 260522 Red 右侧用 mr
        self.setMask(full.subtracted(inner))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._update_mask()

    def _edge_at(self, pos):
        w, h = self.width(), self.height()
        m, mr = self._MARGIN, self._MARGIN_R
        x, y = int(pos.x()), int(pos.y())
        on_l = x <= m; on_r = x >= w - mr - 1  # 260522 Red 右侧检测用 mr
        on_t = y <= m; on_b = y >= h - m - 1
        if on_t and on_l: return 'tl'
        if on_t and on_r: return 'tr'
        if on_b and on_l: return 'bl'
        if on_b and on_r: return 'br'
        if on_l: return 'l'
        if on_r: return 'r'
        if on_t: return 't'
        if on_b: return 'b'
        return None

    def mouseMoveEvent(self, e):
        if self._resizing and self._edge:
            dx = e.globalPosition().x() - self._start_pos.x()
            dy = e.globalPosition().y() - self._start_pos.y()
            rx, ry, rw, rh = self._start_geo
            edge = self._edge
            if 'l' in edge: rx += dx; rw -= dx
            if 'r' in edge: rw += dx
            if 't' in edge: ry += dy; rh -= dy
            if 'b' in edge: rh += dy
            if rw < self._MIN_W:
                if 'l' in edge: rx -= (self._MIN_W - rw)
                rw = self._MIN_W
            if rh < self._MIN_H:
                if 't' in edge: ry -= (self._MIN_H - rh)
                rh = self._MIN_H
            self._window.setGeometry(int(rx), int(ry), int(rw), int(rh))
            return
        edge = self._edge_at(e.position())
        self.setCursor(self._CURSORS.get(edge, Qt.ArrowCursor))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            edge = self._edge_at(e.position())
            if edge:
                self._resizing  = True
                self._edge      = edge
                self._start_pos = e.globalPosition().toPoint()
                self._start_geo = (self._window.x(), self._window.y(),
                                   self._window.width(), self._window.height())
                return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self._resizing:
            self._resizing  = False
            self._edge      = None
            self._start_pos = None
            self._start_geo = None
            return
        super().mouseReleaseEvent(e)


# ── 主窗口 ────────────────────────────────────────────────────────────────────


class TypeRedWindow(QMainWindow):
    def __init__(self, app_icon: QIcon, initial_file: str = '', *, recovery_dir=None):
        super().__init__()
        self._initial_file    = initial_file
        self._pre_max_geo     = None          # 最大化前保存的窗口尺寸
        self._nav_history: list[tuple[str, str]] = []    # 导航历史栈
        self._nav_idx     = -1
        self.theme            = 'light'
        self.current_file     = ''
        self._current_text    = ''
        self._modified        = False
        self._edit_mode       = False
        self._restore_last    = ''
        self._cached_text     = ''
        self._last_render_key = None
        self._pending_source_line = None
        self._pending_location = None
        self._preview_ready = False
        self._preview_tmp = None
        self._is_xmind        = False
        self.mode = 0
        self._focus_mode = False
        self._sidebar_pref = None
        self._zoom = 100
        self.serif = False
        self._pdf_path = ''
        self._aligning_editor = False
        self._sync_serial = 0
        self._line_count = 1
        self._chunked_worker  = None
        self._print_view      = None   # 打印用隐藏 WebView（全量渲染）
        self._print_printer   = None
        self._print_tmp       = None
        self._chunked_workers: list[_ChunkedRenderWorker] = []
        self._render_generation = 0
        self._page_generation = -1
        self._tabs: list[_TabData] = []
        self._current_tab_idx = -1
        self._app_icon        = app_icon
        self._settings        = QSettings('Red', APP_NAME)
        self._watcher         = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_file_changed)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(400)
        self._preview_timer.timeout.connect(self._update_preview)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(30_000)
        self._autosave_timer.timeout.connect(self._autosave)
        self._autosave_timer.start()

        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.setInterval(200)
        self._status_timer.timeout.connect(self._update_status_bar)

        if recovery_dir is None:
            recovery_dir = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)) / 'drafts'
        self._recovery = RecoveryStore(recovery_dir)
        self._draft_timer = QTimer(self, singleShot=True, interval=750)
        self._draft_timer.timeout.connect(self._flush_drafts)
        self._position_timer = QTimer(self, singleShot=True, interval=100)
        self._position_timer.timeout.connect(self._remember_location)
        self._scroll_timer = QTimer(self, singleShot=True, interval=32)
        self._scroll_timer.timeout.connect(self._sync_panes)
        self._build_ui()
        self._restore_state()
        self._apply_appearance()
        self.setAcceptDrops(True)

    # ── UI 构建 ───────────────────────────────────────────────────────────────


    def _build_ui(self):
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.resize(1180, 780)
        self.setMinimumSize(640, 420)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(self._app_icon)
        self.titlebar = TitleBar(self)
        self.tab_bar = self.titlebar.tabs
        self.view = None
        self.editor = Editor(self._on_editor_changed)
        self.editor.verticalScrollBar().valueChanged.connect(self._editor_scrolled)
        self.editor.hide()
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setHandleWidth(1)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.editor)
        self.sidebar = Sidebar(self)
        self.workspace = QSplitter(Qt.Horizontal)
        self.workspace.setHandleWidth(1)
        self.workspace.setChildrenCollapsible(False)
        self.workspace.addWidget(self.sidebar)
        self.workspace.addWidget(self.splitter)
        self.workspace.setStretchFactor(0, 0)
        self.workspace.setStretchFactor(1, 1)
        self.home = Home(self)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.workspace)
        self.search_bar = SearchBar(self)
        central = QWidget()
        central.setObjectName('mainFrame')
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.titlebar)
        layout.addWidget(self.search_bar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.cat = Cat(self, os.path.join(BASE_DIR, 'frontend', 'mona-loading.gif'))
        self._leave_focus = button('', '退出专注模式  Esc', self.toggle_focus, 'exit')
        self._leave_focus.setParent(central)
        self._leave_focus.hide()
        status = self.statusBar()
        status.setSizeGripEnabled(False)
        status.setFixedHeight(33)
        self._state = button('', '保存  Ctrl+S', self.save_file, 'save')
        self._state.setMinimumWidth(88)
        self._state.setMaximumWidth(112)
        self._state.setFixedHeight(26)
        status.addWidget(self._state)
        self._path_button = PathButton(self)
        status.addWidget(self._path_button, 1)
        self._status_label = QLabel()
        self._status_label.setObjectName('minor')
        status.addWidget(self._status_label)
        self._progress = QLabel()
        self._progress.setObjectName('minor')
        status.addPermanentWidget(self._progress)
        self._zoom_buttons = [
            button('', '缩小预览', lambda: self.set_zoom(self._zoom - 10), 'minus'),
            button('100%', '还原预览大小', lambda: self.set_zoom(100)),
            button('', '放大预览', lambda: self.set_zoom(self._zoom + 10), 'plus'),
        ]
        self._focus_btn = button('', '专注模式  F11', self.toggle_focus, 'focus')
        for btn in self._zoom_buttons + [self._focus_btn]:
            btn.setFixedSize(51 if btn.text() else 28, 26)
            status.addPermanentWidget(btn)
        status.addPermanentWidget(QSizeGrip(self))
        self._loading_overlay = QLabel('  正在排版…  ', central)
        self._loading_overlay.setAlignment(Qt.AlignCenter)
        self._loading_overlay.hide()
        self._edge_overlay = _EdgeOverlay(self, self)
        self._edge_overlay.setGeometry(self.rect())
        self._edge_overlay.show()
        self._edge_overlay.raise_()
        self._register_shortcuts()

    def _nav_back(self):
        self._go_history(self._nav_idx - 1)

    def _nav_forward(self):
        self._go_history(self._nav_idx + 1)

    def _go_history(self, idx: int):
        if 0 <= idx < len(self._nav_history):
            path, fragment = self._nav_history[idx]
            if self.load_file(path, _push_history=False, fragment=fragment):
                self._nav_idx = idx
                self.titlebar.refresh()

    def _remember_path(self, path: str, fragment: str = ''):
        if not path:
            return
        if self._nav_idx >= 0:
            previous, anchor = self._nav_history[self._nav_idx]
            if previous == path and (not fragment or fragment == anchor):
                return
        del self._nav_history[self._nav_idx + 1:]
        self._nav_history.append((path, fragment))
        self._nav_idx = len(self._nav_history) - 1

    def _toggle_maximize(self):
        if self.isMaximized():
            self.showNormal()
            if self._pre_max_geo is not None:
                self.setGeometry(self._pre_max_geo)
        else:
            self._pre_max_geo = self.geometry()
            self.showMaximized()

    # ── 多标签页 ──────────────────────────────────────────────────────────────

    def _tab(self) -> _TabData | None:
        """当前标签页数据，无标签时返回 None。"""
        if 0 <= self._current_tab_idx < len(self._tabs):
            return self._tabs[self._current_tab_idx]
        return None

    def _capture_tab(self):
        td = self._tab()
        if td is None:
            return
        if self._edit_mode:
            if self.mode == 2:
                td.anchor = (self.editor.firstVisibleBlock().blockNumber(), 0)
                td.scroll_y = 0
                bar = self.editor.verticalScrollBar()
                td.progress = round(100 * bar.value() / max(1, bar.maximum()))
            td.cursor = self.editor.textCursor().position()
            td.text = self.editor.toPlainText()
        if self._preview_ready and not td.scroll_y and not td.anchor:
            td.progress = 0

    def _insert_tab(self, td: _TabData) -> int:
        # addTab/removeTab 会同步发 currentChanged。数据列表和标签栏都就绪后再切换。
        with QSignalBlocker(self.tab_bar):
            self._tabs.append(td)
            idx = self.tab_bar.addTab(('* ' if td.modified else '') + td.label)
            self.tab_bar.setTabToolTip(idx, td.path if td.path != GUIDE else td.label)
            self._setup_close_btn(idx)
        return idx

    def _setup_close_btn(self, idx):
        def close():
            for i in range(self.tab_bar.count()):
                if self.tab_bar.tabButton(i, QTabBar.RightSide) is btn:
                    self._close_tab(i)
                    break

        btn = button('', '关闭标签  Ctrl+W', close, 'close', 'closeTab')
        btn.setFixedSize(18, 18)
        btn.setIconSize(QSize(14, 14))
        btn.setIcon(glyph('close', PALETTE[self.theme].muted))
        self.tab_bar.setTabButton(idx, QTabBar.RightSide, btn)

    def _on_tab_moved(self, from_idx: int, to_idx: int):
        """同步标签栏的视觉顺序与内部数据顺序。"""
        if from_idx == to_idx or not (0 <= from_idx < len(self._tabs)):
            return
        tab_data = self._tabs.pop(from_idx)
        self._tabs.insert(to_idx, tab_data)
        if self._current_tab_idx == from_idx:
            self._current_tab_idx = to_idx
        elif from_idx < self._current_tab_idx <= to_idx:
            self._current_tab_idx -= 1
        elif to_idx <= self._current_tab_idx < from_idx:
            self._current_tab_idx += 1

    def _confirm_close(self, td: _TabData) -> bool:
        if not td.modified:
            return True
        name = os.path.basename(td.path) or 'untitled.md'
        answer = QMessageBox.question(
            self, '未保存的更改', f'「{name}」有未保存的更改，是否保存？',
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save,
        )
        if answer == QMessageBox.Save:
            return self._save_tab(td)
        return answer == QMessageBox.Discard

    def _close_tab(self, idx: int):
        if not 0 <= idx < len(self._tabs):
            return
        self._capture_tab()
        td = self._tabs[idx]
        if not self._confirm_close(td):
            return
        self._remember_reading([td])
        active = td is self._tab()
        with QSignalBlocker(self.tab_bar):
            self._tabs.pop(idx)
            self.tab_bar.removeTab(idx)
            self._current_tab_idx = self.tab_bar.currentIndex()
        self._flush_drafts(capture=False)
        if not active:
            if self.sidebar.recent:
                self.sidebar.populate()
            return
        if self._tabs:
            self._activate_tab(self._current_tab_idx)
            return
        self._suspend_watcher()
        self._preview_timer.stop()
        self._pending_location = self._pending_source_line = None
        self._last_render_key = None
        self.current_file = self._current_text = self._cached_text = ''
        self._modified = self._is_xmind = False
        self.statusBar().clearMessage()
        self.editor.attach(_TabData())
        if self._edit_mode:
            self.toggle_edit()
        self._show_welcome()
        self._update_title()
        self._update_status_bar()

    def _on_tab_changed(self, idx: int):
        if 0 <= idx < len(self._tabs) and idx != self._current_tab_idx:
            self._capture_tab()
            self._activate_tab(idx)

    def _activate_tab(self, idx: int, fragment: str = '', push_history: bool = True):
        """仅从目标标签恢复内容。删除标签后旧索引可能已经属于另一份文档。"""
        self.statusBar().clearMessage()
        self._suspend_watcher()
        self._preview_timer.stop()
        self._scroll_timer.stop()
        self._position_timer.stop()
        self._sync_serial += 1
        if self._chunked_worker:
            self._chunked_worker.requestInterruption()
        with QSignalBlocker(self.tab_bar):
            self.tab_bar.setCurrentIndex(idx)
        self._current_tab_idx = idx
        td = self._tabs[idx]
        self.current_file = td.path
        self._current_text = self._cached_text = td.text
        self._modified = td.modified
        self._is_xmind = td.is_xmind
        self._resume_watcher()
        if push_history:
            self._remember_path(td.path, fragment)
        self.cat.wake()
        if self._edit_mode:
            self.editor.attach(td)
        self.editor.setReadOnly(td.read_only)
        self._outline([])
        if self.sidebar.recent:
            self.sidebar.populate()
        self._progress.clear()
        self._layout_studio()
        self._pending_location = fragment, td.scroll_y, td.anchor
        self._pending_source_line = None
        self._update_preview()
        self._update_title()
        self._update_status_bar()
        if td.disk_hash is not None:
            self._on_file_changed(td.path)

    def _update_tab_name(self):
        """将当前文件名同步到标签栏。"""
        td = self._tab()
        if td is None or self._current_tab_idx < 0:
            return
        name = td.label
        if td.modified:
            name = '* ' + name
        self.tab_bar.setTabText(self._current_tab_idx, name)
        self.tab_bar.setTabToolTip(self._current_tab_idx, td.label if td.path == GUIDE else td.path)
        self._update_file_state()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, '_edge_overlay'):
            self._edge_overlay.setGeometry(self.rect())
            self._layout_studio()
            if (e.oldSize().width() >= 840) != (self.width() >= 840):
                self._update_status_bar()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and hasattr(self, 'cat'):
            if self.isMinimized():
                self.cat.pause()
            elif self.cat.isVisible():
                self.cat.wake()

    def showEvent(self, e):
        super().showEvent(e)
        # 为无边框窗口加 WS_MINIMIZEBOX，使任务栏图标支持点击最小化/还原切换
        try:
            GWL_STYLE        = -16
            WS_MINIMIZEBOX   = 0x00020000
            SWP_FRAMECHANGED = 0x0020
            SWP_NOMOVE       = 0x0002
            SWP_NOSIZE       = 0x0001
            SWP_NOZORDER     = 0x0004
            hwnd  = int(self.winId())
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_STYLE)
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_STYLE, style | WS_MINIMIZEBOX)
            ctypes.windll.user32.SetWindowPos(
                hwnd, None, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED
            )
        except Exception:
            pass


    def _init_view(self):
        early = self._tab()
        sessions = list(self._recovery.pending())
        if not sessions and not early and not self._initial_file:
            try:
                saved = json.loads(self._settings.value('session', ''))
                if valid_session(saved):
                    sessions.append(saved)
            except (ValueError, TypeError):
                pass
        selected = None
        recovered = 0
        for session in sessions:
            for i, item in enumerate(session['tabs']):
                path = item['path']
                existing = self._find_tab(path) if path else None
                if 'draft' in item:
                    td = _TabData(path=path if existing is None else '', text=item['draft'],
                                  modified=True, recovered=True, encoding=item['encoding'],
                                  newline=item['newline'], disk_hash=bytes.fromhex(item['hash']) or None)
                    recovered += 1
                elif path and existing is None:
                    try:
                        td = _read_document(path)
                    except (OSError, ValueError):
                        continue
                else:
                    continue
                td.restore_position(item)
                mark = item.get('mark')
                if 'draft' not in item and not td.read_only:
                    self._restore_mark(td)
                elif type(mark) is int and 0 <= mark <= td.text.count('\n'):
                    td.set_mark(mark)
                idx = self._insert_tab(td)
                if i == session.get('active') or selected is None:
                    selected = idx
        if not early:
            if selected is not None:
                self._activate_tab(selected)
            path = self._initial_file or (self._restore_last if not self._tabs else '')
            if path:
                self.load_file(path)
            if self._tab() is None:
                self._show_welcome()
        if recovered:
            if self._tab().recovered and not self._edit_mode:
                self.toggle_edit()
            self._flush_drafts()
            self.statusBar().showMessage(f'已找回 {recovered} 份草稿，请检查后按 Ctrl+S 保存', 12000)

    def _session(self, *, drafts):
        tabs = []
        active = 0
        for td in self._tabs:
            if td.path == GUIDE or (not td.path and not (drafts and td.modified)):
                continue
            if td is self._tab():
                active = len(tabs)
            entry = dict(path=td.path, cursor=td.cursor, scroll=td.scroll_y, anchor=td.anchor,
                         progress=td.progress)
            if td.disk_hash and not td.modified:
                entry['signature'] = td.disk_hash.hex()
            elif td.modified and not drafts:
                # 确认放弃的草稿与原文件行号可能已经不同。
                entry.update(cursor=0, scroll=0, anchor=None, progress=0)
            if td.read_only or (drafts and td.modified):
                entry['mark'] = td.mark
            if drafts and td.modified:
                entry.update(draft=td.text, encoding=td.encoding, newline=td.newline,
                             hash=td.disk_hash.hex() if td.disk_hash else '')
            tabs.append(entry)
        return dict(tabs=tabs, active=active)

    def _flush_drafts(self, *, capture=True):
        self._draft_timer.stop()
        if capture:
            self._capture_tab()
        try:
            dirty = any(td.modified for td in self._tabs)
            self._recovery.save(self._session(drafts=True) if dirty else None)
        except OSError as ex:
            self.statusBar().showMessage(f'本地草稿写入失败：{ex}', 8000)

    def _restore_state(self):
        theme = self._settings.value('theme', 'light')
        if theme in THEMES:
            self.theme = theme
        self.serif = self._settings.value('serif', False, type=bool)
        self.cat.animate = self._settings.value('animate_cat', True, type=bool)
        self._sidebar_pref = {'on': True, 'off': False}.get(self._settings.value('sidebar', 'auto'))
        width = self._settings.value('sidebar_width', 236, type=int)
        self.workspace.setSizes([max(186, min(380, width)), max(480, self.width() - width)])
        self._zoom = max(60, min(200, self._settings.value('zoom', 100, type=int)))
        pos  = self._settings.value('pos')
        size = self._settings.value('size')
        if isinstance(pos, QPoint):
            self.move(pos)
        if isinstance(size, QSize):
            screen = QApplication.primaryScreen().availableSize()
            if size.width() < screen.width() * 0.9 and size.height() < screen.height() * 0.9:
                self.resize(size)

        self._restore_last = self._settings.value('last_file', '')
        if self._restore_last and not os.path.isfile(self._restore_last):
            self._restore_last = ''

    def _save_state(self):
        self._settings.setValue('theme',     self.theme)
        self._settings.setValue('serif', self.serif)
        self._settings.setValue('animate_cat', self.cat.animate)
        self._settings.setValue('zoom', self._zoom)
        self._settings.setValue('sidebar', {True: 'on', False: 'off', None: 'auto'}[self._sidebar_pref])
        if not self.sidebar.isHidden() and self.sidebar.width() >= 186:
            self._settings.setValue('sidebar_width', self.sidebar.width())
        # 最大化时保存最大化前的尺寸，避免下次启动以全屏大小打开
        if self.isMaximized() and self._pre_max_geo is not None:
            self._settings.setValue('pos',  self._pre_max_geo.topLeft())
            self._settings.setValue('size', self._pre_max_geo.size())
        else:
            self._settings.setValue('pos',  self.pos())
            self._settings.setValue('size', self.size())
        self._settings.setValue('last_file', self.current_file if self.current_file != GUIDE else '')
        self._settings.setValue('session', json.dumps(self._session(drafts=False)))

    def closeEvent(self, e):
        self._capture_tab()
        for td in self._tabs:
            if not self._confirm_close(td):
                e.ignore()
                return
        self._remember_reading(self._tabs)
        self._save_state()
        self._draft_timer.stop()
        try:
            self._recovery.close()
        except OSError as ex:
            self.statusBar().showMessage(f'无法清理恢复文件：{ex}', 8000)
        self._stop_chunked_workers()
        if self._preview_tmp:
            _cleanup_typered_tmp(self._preview_tmp)
        super().closeEvent(e)


    # ── 最近文件 ──────────────────────────────────────────────────────────────

    def get_recent_files(self) -> list[str]:
        files = self._settings.value('recent_files', [])
        if isinstance(files, str):
            files = [files]
        if not isinstance(files, list):
            return []
        return [path for path in files if isinstance(path, str) and path][:MAX_RECENT]

    def _add_recent(self, path: str):
        if path == GUIDE:
            return
        key = os.path.normcase(path)
        recent = [p for p in self.get_recent_files() if os.path.normcase(p) != key]
        self._settings.setValue('recent_files', [path] + recent[:MAX_RECENT - 1])
        if len(recent) >= MAX_RECENT:
            self._remember_reading()
        if self.sidebar.recent:
            self.sidebar.populate()

    def _records(self, name):
        try:
            data = json.loads(self._settings.value(name, '{}'))
            return data if isinstance(data, dict) else {}
        except (TypeError, ValueError):
            return {}

    def _reading_positions(self):
        return {key: item for key, item in self._records('reading_positions').items()
                if valid_position(item) and isinstance(item.get('signature'), str)
                and type(item.get('progress')) is int and 0 <= item['progress'] <= 100}

    def _remember_reading(self, tabs=()):
        # 只在确认关闭后写入。滚动时仅更新标签，不向配置中写正文或标题。
        positions = self._reading_positions()
        recent = {os.path.normcase(path) for path in self.get_recent_files()}
        for td in tabs:
            key = os.path.normcase(td.path)
            if key not in recent or td.modified or td.read_only or not td.disk_hash:
                continue
            if not (td.scroll_y or td.cursor or (td.anchor and td.anchor[0])):
                positions.pop(key, None)
            else:
                positions[key] = dict(signature=td.disk_hash.hex(), cursor=td.cursor,
                                      scroll=td.scroll_y, anchor=td.anchor, progress=td.progress)
        positions = {k: v for k, v in positions.items() if k in recent}
        self._settings.setValue('reading_positions', json.dumps(positions, ensure_ascii=False))

    def _restore_reading(self, td):
        if not td.disk_hash or td.read_only:
            return
        item = self._reading_positions().get(os.path.normcase(td.path))
        if item:
            td.restore_position(item)

    def recent_items(self):
        positions = self._reading_positions()
        marks = self._bookmarks()
        for path in self.get_recent_files():
            key = os.path.normcase(path)
            item = positions.get(key, {})
            idx = self._find_tab(path)
            if idx is None:
                yield path, item.get('progress', 0), key in marks
            else:
                td = self._tabs[idx]
                yield path, td.progress, td.mark is not None

    def forget_recent(self, path):
        key = os.path.normcase(path)
        self._settings.setValue('recent_files', [
            p for p in self.get_recent_files() if os.path.normcase(p) != key])
        self._remember_reading()
        self.home.refresh()
        if self.sidebar.recent:
            self.sidebar.populate()

    def clear_recent_files(self):
        self._settings.setValue('recent_files', [])
        self._settings.remove('bookmarks')
        self._settings.remove('reading_positions')
        for td in self._tabs:
            td.set_mark(None)
        self.cat.wake()
        self.home.refresh()
        if self.sidebar.recent:
            self.sidebar.populate()

    def quick_jump(self, *, bookmarks=False):
        if self._preview_timer.isActive():
            self._preview_timer.stop()
            self._update_preview()
        dialog = QuickJump(self, self._jump_entries())
        if bookmarks and dialog.marked:
            dialog.bookmarks.click()
        dialog.open()

    def _jump_entries(self):
        entries = []
        parents = {}
        for number, (slug, name, level) in enumerate(self.sidebar.outline, 1):
            parents = {k: v for k, v in parents.items() if k < level}
            trail = '  ›  '.join(parents.values())
            label = f'章节 {number}    {name}' + (f'    ·    {trail}' if trail else '')
            entries.append((label, lambda s=slug: self.jump_to_heading(s)))
            parents[level] = name

        seen = set()
        for i, td in enumerate(self._tabs):
            detail = ''
            if td.path:
                seen.add(os.path.normcase(td.path))
                if td.path != GUIDE:
                    detail = '    ·    ' + os.path.dirname(td.path)
            label = f'标签 {i+1}    {"* " if td.modified else ""}{td.label}{detail}'
            entries.append((label, lambda idx=i: self.tab_bar.setCurrentIndex(idx)))
        for path in self.get_recent_files():
            key = os.path.normcase(os.path.abspath(path))
            if key not in seen:
                seen.add(key)
                label = f'最近    {os.path.basename(path)}    ·    {os.path.dirname(path)}'
                entries.append((label, lambda p=path: self.load_file(p)))
        return entries

    def _bookmark_entries(self):
        # 已打开的标签可能刚被编辑或还未命名，始终优先使用内存中的位置。
        seen = set()
        for idx, td in enumerate(self._tabs):
            seen.add(os.path.normcase(td.path))
            if td.mark is not None:
                detail = os.path.dirname(td.path) if td.path and td.path != GUIDE else f'标签 {idx + 1}'
                label = f'书签    {td.label}    ·    第 {td.mark + 1} 行    ·    {detail}'
                yield label, lambda i=idx: self._visit_bookmark(i)
        recent = {os.path.normcase(p): p for p in self.get_recent_files()}
        for key, (_, line) in reversed(self._bookmarks().items()):
            if key in seen:
                continue
            path = recent.get(key, key)
            label = f'书签    {os.path.basename(path)}    ·    第 {line + 1} 行    ·    {os.path.dirname(path)}'
            yield label, lambda p=path: self._visit_bookmark(p)

    def _visit_bookmark(self, target):
        if isinstance(target, int):
            self.tab_bar.setCurrentIndex(target)
        elif not self.load_file(target):
            return
        td = self._tab()
        if td is None or td.mark is None:
            self.statusBar().showMessage('文件内容已变化，原书签已失效', 3500)
            return
        # 直达书签不消耗标记。长文尚未完成渲染时，覆盖普通续读位置。
        self._go_to_source_line(td.mark)
        self.cat.react('return')

    def read_from_start(self, path):
        if self.load_file(path):
            self._go_to_source_line(0)

    def _go_to_source_line(self, line):
        if self.mode == 2:
            self._scroll_source(line, move_cursor=True)
        else:
            self._pending_location = ('', 0, (line, 0))
            self._restore_location()

    def _goto_line(self):
        """Ctrl+G 跳转到指定行"""
        if not self._edit_mode:
            return
        from PySide6.QtWidgets import QInputDialog
        total = self.editor.blockCount()
        line, ok = QInputDialog.getInt(
            self, '跳转到行', f'行号 (1-{total}):',
            self.editor.textCursor().blockNumber() + 1, 1, total
        )
        if ok:
            block = self.editor.document().findBlockByNumber(line - 1)
            self.editor.setTextCursor(QTextCursor(block))
            self.editor.centerCursor()

    def _register_shortcuts(self):
        QShortcut(QKeySequence('Ctrl+N'),       self).activated.connect(self._new_file)
        QShortcut(QKeySequence('Ctrl+O'),       self).activated.connect(self.open_file_dialog)
        QShortcut(QKeySequence('Ctrl+T'),       self).activated.connect(self._cycle_theme)
        QShortcut(QKeySequence('Ctrl+K'),       self).activated.connect(self.quick_jump)
        QShortcut(QKeySequence('Ctrl+F'),       self).activated.connect(self._toggle_search)
        QShortcut(QKeySequence('Ctrl+H'),       self).activated.connect(self._toggle_replace)
        QShortcut(QKeySequence('Ctrl+P'),       self).activated.connect(self.print_document)
        QShortcut(QKeySequence('Ctrl+Alt+P'),   self).activated.connect(self.export_pdf)
        QShortcut(QKeySequence('Ctrl+Shift+E'), self).activated.connect(self.export_html)
        QShortcut(QKeySequence('Ctrl+R'),       self).activated.connect(self._reload_from_disk)
        QShortcut(QKeySequence('Ctrl+E'),       self).activated.connect(self.toggle_edit)
        QShortcut(QKeySequence('Ctrl+S'),       self).activated.connect(self.save_file)
        QShortcut(QKeySequence('Ctrl+Shift+S'), self).activated.connect(self._save_as_file)
        QShortcut(QKeySequence('Ctrl+Shift+T'), self).activated.connect(self._insert_table_dialog)
        QShortcut(QKeySequence('Escape'),       self).activated.connect(self._escape)
        QShortcut(QKeySequence('Ctrl+G'),       self).activated.connect(self._goto_line)
        QShortcut(QKeySequence('Alt+Left'),     self).activated.connect(self._nav_back)
        QShortcut(QKeySequence('Alt+Right'),    self).activated.connect(self._nav_forward)

        for key, action in [('Ctrl+\\', self.toggle_sidebar), ('Ctrl+M', self.toggle_mark),
                            ('F11', self.toggle_focus), ('F1', self.open_guide),
                            ('Ctrl+W', lambda: self._close_tab(self._current_tab_idx)),
                            ('Ctrl+Tab', lambda: self._cycle_tab(1)), ('Ctrl+Shift+Tab', lambda: self._cycle_tab(-1)),
                            ('Ctrl+Shift+M', lambda: self.set_mode((self.mode + 1) % 3))]:
            QShortcut(QKeySequence(key), self).activated.connect(action)

    def _cycle_tab(self, step):
        if self._tabs:
            self.tab_bar.setCurrentIndex((self._current_tab_idx + step) % len(self._tabs))

    def _escape(self):
        def dismiss(closed_image):
            if closed_image:
                return
            if self.search_bar.isVisible():
                self.search_bar.hide_bar()
            elif self._focus_mode:
                self.toggle_focus()
        if self._preview_ready and self.view:
            self.view.page().runJavaScript(
                "(() => {const el = document.querySelector('#img-overlay.active'); el?.click(); return !!el;})()",
                0, dismiss)
        else:
            dismiss(False)

    def _toggle_search(self):
        if not self._tab():
            return
        if self._edit_mode:
            self.search_bar.set_target(self.editor)
        else:
            self.search_bar.set_target(None)
        self.search_bar.show_bar(replace_mode=False)

    def _toggle_replace(self):
        if not self._edit_mode or self.editor.isReadOnly():
            return
        self.search_bar.set_target(self.editor)
        self.search_bar.show_bar(replace_mode=True)

    def _insert_table_dialog(self):
        if not self._edit_mode or self.editor.isReadOnly():
            return
        dlg = QDialog(self)
        dlg.setWindowTitle('插入表格')
        dlg.setFixedWidth(260)
        form = QFormLayout(dlg)
        form.setContentsMargins(16, 16, 16, 12)
        form.setSpacing(10)
        rows_spin = QSpinBox(); rows_spin.setRange(1, 30); rows_spin.setValue(3)
        cols_spin = QSpinBox(); cols_spin.setRange(1, 15); cols_spin.setValue(3)
        form.addRow('行数（含标题行）', rows_spin)
        form.addRow('列数', cols_spin)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() != QDialog.Accepted:
            return
        rows = rows_spin.value()
        cols = cols_spin.value()
        header    = '| ' + ' | '.join(f'列{i+1}' for i in range(cols)) + ' |'
        separator = '| ' + ' | '.join('---' for _ in range(cols)) + ' |'
        body_rows = ['| ' + ' | '.join('   ' for _ in range(cols)) + ' |'] * max(0, rows - 1)
        table = '\n'.join([header, separator] + body_rows)
        self.editor.insertPlainText('\n' + table + '\n')

    # ── 欢迎页 ────────────────────────────────────────────────────────────────

    def open_guide(self):
        self.load_file(GUIDE)

    def _ensure_view(self):
        """各个标签共用一个预览视图。"""
        if self.view is not None:
            return
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWebEngineCore import QWebEnginePage
        class _Page(QWebEnginePage):
            def __init__(self, win, parent=None):
                super().__init__(parent)
                self._win = win
            def acceptNavigationRequest(self, url, nav_type, _is_main):
                if nav_type != QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
                    return True
                # 禁止浏览器自行替换预览。等本次导航回调返回后再切标签。
                target = QUrl(url)
                QTimer.singleShot(0, self._win, lambda: self._win._follow_link(target))
                return False
        self.view = QWebEngineView()
        self.view.setPage(_Page(self, self.view))
        self.view.loadFinished.connect(lambda ok: self._check_preview() if ok else None)
        self.view.setAcceptDrops(False)
        self._drag_filter = DragFilter(self)
        self.view.installEventFilter(self._drag_filter)
        self.view.page().scrollPositionChanged.connect(self._preview_scrolled)
        self.view.page().setBackgroundColor(QColor(PALETTE[self.theme].paper))
        self.splitter.insertWidget(0, self.view)
        self.view.setZoomFactor(self._zoom / 100)
        self.search_bar.set_view(self.view)

    def _follow_link(self, url: QUrl):
        if url.isLocalFile():
            path = url.toLocalFile()
            if path.lower().endswith(Editor._IMG_EXTS):
                src = json.dumps(url.toString(QUrl.FullyEncoded))
                self.view.page().runJavaScript(f'window.typeRedImage?.({src})')
            else:
                self.load_file(path, fragment=url.fragment(QUrl.FullyDecoded))
        elif url.scheme() in ('http', 'https', 'mailto'):
            QDesktopServices.openUrl(url)
        else:
            self.statusBar().showMessage('无法打开此类链接', 5000)

    def _check_preview(self):
        # 拒绝链接导航后紧接着换页时，Qt 可能合并加载信号。只认当前 DOM。
        generation = self._page_generation
        if self._preview_ready or generation != self._render_generation:
            return

        def checked(ready):
            if ready and generation == self._render_generation and not self._preview_ready:
                self._preview_loaded()

        self.view.page().runJavaScript(
            f"document.documentElement?.dataset.preview === '{generation}' && "
            "document.readyState === 'complete'", 0, checked)

    def _preview_loaded(self):
        self._preview_ready = True
        self._position_timer.start()
        self._restore_location()
        query = self.search_bar.input.text()
        if query and self.search_bar.isVisible() and not self._edit_mode:
            self.search_bar._search(query)


    def _restore_location(self):
        if not self._preview_ready:
            return
        if self._pending_location is None:
            if self.mode == 0 and self._pending_source_line is not None:
                line = self._pending_source_line
                self._pending_source_line = None
                self.view.page().runJavaScript(f'window.typeRedScrollToLine?.({line}, 0)')
            else:
                self._sync_panes()
            return
        fragment, y, anchor = self._pending_location
        self._pending_location = self._pending_source_line = None
        self._preview_scrolled()
        if fragment:
            self.view.page().runJavaScript(f'window.typeRedJump?.({json.dumps(fragment)})')
        elif anchor:
            line, offset = anchor
            self.view.page().runJavaScript(f'window.typeRedScrollToLine?.({line}, {offset})')
        elif y > 0:
            self.view.page().runJavaScript(
                f'if (document.body.scrollHeight - innerHeight < {y}) window.typeRedLoadAll?.();'
                f'window.scrollTo(0, {y});')

    def _show_welcome(self):
        self._outline([])
        self._render_generation += 1
        self._preview_ready = False
        self._loading_overlay.hide()
        self._focus_mode = False
        if self._chunked_worker:
            self._chunked_worker.requestInterruption()
        self.search_bar.hide_bar()
        if self.view:
            self.view.setHtml('')
        self._layout_studio()

    def _suspend_watcher(self):
        if self.current_file and self.current_file in self._watcher.files():
            self._watcher.removePath(self.current_file)

    def _resume_watcher(self):
        if self.current_file and not self._is_xmind and self.current_file not in self._watcher.files():
            self._watcher.addPath(self.current_file)

    # ── 文件操作 ──────────────────────────────────────────────────────────────

    def open_file_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, '打开 Markdown / XMind 文件', '',
            'Markdown / XMind 文件 (*.md *.markdown *.mdown *.txt *.xmind)'
        )
        if path:
            self.load_file(path)

    def _find_tab(self, path: str) -> int | None:
        key = os.path.normcase(os.path.abspath(path))
        return next((i for i, td in enumerate(self._tabs)
                     if td.path and os.path.normcase(td.path) == key), None)

    def load_file(self, path: str, _push_history: bool = True, *, fragment: str = '') -> bool:
        path = os.path.abspath(path)
        idx = self._find_tab(path)
        if idx is not None:
            if idx == self._current_tab_idx:
                if fragment:
                    self._pending_location = (fragment, 0, None)
                    self._restore_location()
                return True
            self._capture_tab()
        else:
            # 先读完并校验，再创建标签。失败时不改变正在编辑的文档或历史。
            try:
                td = _read_document(path)
            except (OSError, ValueError) as ex:
                self.statusBar().showMessage(f'打开失败：{ex}', 6000)
                return False
            self._restore_mark(td)
            self._restore_reading(td)
            self._capture_tab()
            old = self._tab()
            if old and not old.path and not old.modified and not old.text:
                idx = self._current_tab_idx
                self._tabs[idx] = td
            else:
                idx = self._insert_tab(td)
        self._activate_tab(idx, fragment, _push_history)
        self._add_recent(path)
        return True

    def save_file(self):
        td = self._tab()
        if td is None:
            return False
        self._capture_tab()
        return self._save_tab(td)

    def _save_as_file(self):
        td = self._tab()
        if td is None:
            return False
        self._capture_tab()
        return self._save_tab(td, save_as=True)

    def _save_tab(self, td: _TabData, *, save_as=False, automatic=False) -> bool:
        active = td is self._tab()
        path = td.path
        if td.read_only and not save_as:
            self.statusBar().showMessage('此文档为只读，可另存为 Markdown', 5000)
            return False
        if save_as or not path:
            path, _ = QFileDialog.getSaveFileName(
                self, '另存为', 'TypeRed 使用手册.md' if td.path == GUIDE else td.path or 'untitled.md', 'Markdown 文件 (*.md);;文本文件 (*.txt)'
            )
            if not path:
                return False
            if not os.path.splitext(path)[1] or path.lower().endswith('.xmind'):
                path += '.md'
                if os.path.exists(path):
                    self.statusBar().showMessage('补全扩展名后文件已存在，请指定完整文件名', 6000)
                    return False
            if not path.lower().endswith(SUPPORTED_EXTS):
                self.statusBar().showMessage('请选择 Markdown 或文本文件名', 6000)
                return False
            path = os.path.abspath(path)
            if os.path.normcase(path) == os.path.normcase(GUIDE):
                self.statusBar().showMessage('内置手册为只读，请另选文件', 5000)
                return False
            other = self._find_tab(path)
            if other is not None and self._tabs[other] is not td:
                self.statusBar().showMessage('目标已在其他标签中打开，请另选文件', 6000)
                return False
        same = bool(td.path) and os.path.normcase(path) == os.path.normcase(td.path)
        if same and not td.modified:
            return True
        encoding = td.encoding if same else 'utf-8'
        try:
            expected = td.disk_hash if same else (
                _disk_hash(Path(path).read_bytes()) if os.path.exists(path) else None
            )
            data = td.text.replace('\n', td.newline).encode(encoding)
            signature = _atomic_write(path, data, expected)
        except _ExternalChange:
            self._warn_external(td)
            return False
        except (OSError, UnicodeError) as ex:
            self.statusBar().showMessage(f'保存失败：{ex}。可用 Ctrl+Shift+S 另存为 UTF-8', 8000)
            return False

        if active:
            self._suspend_watcher()
        td.path = path
        td.disk_hash = signature
        td.encoding = encoding
        td.modified = td.is_xmind = td.recovered = False
        self._store_mark(td)
        if td.document is not None:
            td.document.setModified(False)
        if not same:
            self._add_recent(path)
        if active:
            self.current_file = path
            self._current_text = self._cached_text = td.text
            self._modified = self._is_xmind = False
            self._resume_watcher()
            self.editor.setReadOnly(False)
            if not same:
                self._remember_path(path)
                self._update_preview()
            self._update_title()
            self._update_status_bar()
        else:
            idx = next(i for i, item in enumerate(self._tabs) if item is td)
            self.tab_bar.setTabText(idx, os.path.basename(path))
        self._flush_drafts()
        self.cat.react('saved')
        label = '自动保存' if automatic else '已保存'
        message = f'{label}：{os.path.basename(path)}'
        self.statusBar().showMessage(message, 2000)
        return True

    def _new_file(self):
        self._capture_tab()
        self._activate_tab(self._insert_tab(_TabData()))
        if not self._edit_mode:
            self.toggle_edit()
        self.editor.setFocus()

    def _reload_from_disk(self):
        old = self._tab()
        if not old or not old.path:
            return
        if old.modified:
            answer = QMessageBox.question(
                self, '重新加载', '放弃本页未保存的修改，读取磁盘上的最新内容？',
                QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel,
            )
            if answer != QMessageBox.Discard:
                return
        try:
            fresh = _read_document(old.path)
        except (OSError, ValueError) as ex:
            self.statusBar().showMessage(f'重新加载失败：{ex}', 6000)
            return
        self._capture_tab()
        if old.disk_hash == fresh.disk_hash and not old.modified:
            fresh.cursor, fresh.scroll_y, fresh.anchor = old.cursor, old.scroll_y, old.anchor
            fresh.progress = old.progress
        if fresh.read_only:
            fresh.set_mark(old.mark)
        else:
            self._restore_mark(fresh)
        self._tabs[self._current_tab_idx] = fresh
        self._activate_tab(self._current_tab_idx, push_history=False)
        self._flush_drafts()
        self.statusBar().showMessage('已从磁盘重新加载', 2000)

    def _autosave(self):
        if QApplication.activeModalWidget() is not None:
            return
        td = self._tab()
        if self._edit_mode and td and td.modified and td.path and not td.read_only and not td.recovered:
            self._capture_tab()
            self._save_tab(td, automatic=True)

    def _warn_external(self, td: _TabData):
        hint = '已暂停写入。Ctrl+Shift+S 另存草稿，Ctrl+R 重新加载' if td.modified else 'Ctrl+R 重新加载'
        self.statusBar().showMessage(f'{os.path.basename(td.path)} 已被外部修改或移除，{hint}', 10000)

    def _on_file_changed(self, path: str):
        td = self._tab()
        if not td or td.path != path or td.disk_hash is None:
            return
        self._resume_watcher()
        try:
            if _disk_hash(Path(path).read_bytes()) == td.disk_hash:
                return
        except OSError:
            pass
        self._warn_external(td)

    # ── 编辑模式 ──────────────────────────────────────────────────────────────


    def toggle_edit(self):
        self.set_mode(0 if self._edit_mode else 1)

    def set_mode(self, mode):
        if mode == self.mode:
            return
        if self.search_bar.isVisible():
            self.search_bar.hide_bar()
        if self._tab() is None and mode:
            self._activate_tab(self._insert_tab(_TabData()))
        old = self.mode
        if self._edit_mode:
            self._capture_tab()
            self._current_text = self._cached_text = self.editor.toPlainText()
            top_line = self.editor.firstVisibleBlock().blockNumber()
        elif mode:
            self.editor.attach(self._tab())
            self.editor.setReadOnly(self._tab().read_only)
        self.mode = mode
        self._edit_mode = mode != 0
        self._layout_studio()
        if self._edit_mode:
            self.editor.setFocus()
        if mode == 2:
            self._preview_timer.stop()
            self._scroll_timer.stop()
            self._position_timer.stop()
            self._render_generation += 1
            self._loading_overlay.hide()
            self._preview_ready = False
            self._last_render_key = None
            if self._chunked_worker:
                self._chunked_worker.requestInterruption()
            self._pending_location = self._pending_source_line = None
            self._source_outline()
            if old == 0 and self._tab().anchor:
                self._scroll_source(self._tab().anchor[0])
        elif old == 2 and self._tab():
            self._pending_location = None
            self._pending_source_line = top_line
            self._update_preview()
        elif mode == 1:
            self._preview_scrolled()
        elif self._preview_ready:
            self._position_timer.start()
        self._update_status_bar()

    def toggle_sidebar(self):
        if self._tab():
            self._sidebar_pref = self.sidebar.isHidden()
            self._layout_studio()

    def toggle_focus(self):
        if self._tab():
            self._focus_mode = not self._focus_mode
            self._layout_studio()

    def set_serif(self, enabled):
        self.serif = enabled
        if self.view:
            self.view.page().runJavaScript(f"document.body.classList.toggle('serif', {json.dumps(enabled)})")

    def set_zoom(self, value):
        self._zoom = max(60, min(200, value))
        self._zoom_buttons[1].setText(f'{self._zoom}%')
        if self.view:
            self.view.setZoomFactor(self._zoom / 100)

    def _layout_studio(self):
        opened = self._tab() is not None
        focus = self._focus_mode and opened
        self.stack.setCurrentWidget(self.workspace if opened else self.home)
        self.titlebar.setVisible(not focus)
        self.titlebar.refresh()
        self.statusBar().setVisible(not focus)
        self._leave_focus.setVisible(focus)
        self._leave_focus.move(self.width()-50, 12)
        self._leave_focus.raise_()
        side = self._sidebar_pref
        if side is None:
            side = self.width() >= (1110 if self.mode == 1 else 845)
        self.sidebar.setVisible(opened and side and not focus)
        if not opened:
            self.home.refresh()
        if self.view:
            self.view.setVisible(opened and self.mode != 2)
        self.editor.setVisible(opened and self._edit_mode)
        if opened and self.mode == 1 and min(self.splitter.sizes(), default=0) == 0:
            self.splitter.setSizes([500, 500])
        self.cat.dock(self.sidebar.ridge if opened else self.home.hero)
        self._state.setVisible(opened)
        self._focus_btn.setVisible(opened)
        self._progress.setVisible(opened and self.mode != 2)
        for btn in self._zoom_buttons:
            btn.setVisible(opened and self.mode != 2 and self.width() >= 820)

    def _outline(self, entries):
        if isinstance(entries, str):
            entries = [(slug, html.unescape(name), int(level)) for slug, name, level in
                       re.findall(r'<a href="#([^"]+)" title="([^"]*)" data-level="([234])"', entries)]
        if entries != self.sidebar.outline:
            self.sidebar.outline = entries
            # 大文档可能在跳转面板打开后才完成后台渲染。
            dialog = self.findChild(QuickJump, 'jump')
            if dialog and dialog.isVisible():
                dialog.set_entries(self._jump_entries())
            if not self.sidebar.recent:
                self.sidebar.populate()

    def _source_outline(self):
        entries, fence = [], ''
        for i, line in enumerate(self._cached_text.splitlines()):
            if fence:
                if re.fullmatch(r' {0,3}' + fence[0] + '{' + str(len(fence)) + r',}\s*', line):
                    fence = ''
                continue
            start = re.match(r' {0,3}(`{3,}|~{3,})', line)
            if start:
                fence = start[1]
                continue
            m = re.match(r' {0,3}(#{2,4})\s+(.+)', line)
            if m:
                entries.append((i, m[2].strip(), len(m[1])))
        self._outline(entries)

    def jump_to_heading(self, slug):
        if self.mode == 2:
            if isinstance(slug, int):
                self._scroll_source(slug, move_cursor=True)
        else:
            self._pending_location = (slug, 0, None)
            self._restore_location()

    def _scroll_source(self, line, *, move_cursor=False):
        block = self.editor.document().findBlockByNumber(line)
        if block.isValid():
            if move_cursor:
                self.editor.setTextCursor(QTextCursor(block))
                self.editor.setFocus()
            self.editor.verticalScrollBar().setValue(block.firstLineNumber())

    def _bookmarks(self):
        data = self._records('bookmarks')
        return {path: value for path, value in data.items()
                if os.path.isabs(path) and '\0' not in path and isinstance(value, list)
                and len(value) == 2 and isinstance(value[0], str) and re.fullmatch('[0-9a-f]{32}', value[0])
                and type(value[1]) is int and 0 <= value[1] < 10**9}

    def _store_mark(self, td):
        # 草稿中的行号可能与磁盘不同。保存成功再记录，取消则立即生效。
        if not td.path or td.read_only or not td.disk_hash or (td.modified and td.mark is not None):
            return
        data = self._bookmarks()
        key = os.path.normcase(td.path)
        if td.mark is None and key not in data:
            return
        data.pop(key, None)
        if td.mark is not None:
            data[key] = [td.disk_hash.hex(), td.mark]
        while len(data) > MAX_RECENT:
            data.pop(next(iter(data)))
        self._settings.setValue('bookmarks', json.dumps(data, ensure_ascii=False))

    def _restore_mark(self, td):
        if not td.disk_hash or td.read_only:
            return
        value = self._bookmarks().get(os.path.normcase(td.path))
        if value:
            if value[0] == td.disk_hash.hex() and value[1] <= td.text.count('\n'):
                td.set_mark(value[1])
            else:
                self._store_mark(td)  # 清理失效书签，避免它一直出现在快速跳转中。

    def _change_mark(self, td, line):
        td.set_mark(line)
        self._store_mark(td)
        if self.sidebar.recent:
            self.sidebar.populate()
        if td.modified:
            self._draft_timer.start()

    def clear_mark(self):
        td = self._tab()
        if td is not None:
            self._change_mark(td, None)
            self.cat.wake()
            self.statusBar().showMessage('已取消本页标记', 1600)

    def toggle_mark(self):
        td = self._tab()
        if td is None:
            if self._bookmarks():
                self.quick_jump(bookmarks=True)
            else:
                self.open_guide()
            return
        use_editor = self._edit_mode and (not self._preview_ready or self._preview_timer.isActive())
        if td.mark is not None:
            line = td.mark
            if use_editor:
                self._scroll_source(line, move_cursor=True)
            else:
                self._go_to_source_line(line)
            self._change_mark(td, None)
            self.cat.react('return')
            self.statusBar().showMessage('已回到标记的段落', 2000)
            return
        generation = self._render_generation

        def remember(line):
            if (self._tab() is not td or generation != self._render_generation
                    or not isinstance(line, (int, float)) or line < 0):
                return
            self._change_mark(td, int(line))
            self.cat.react('marked')
            self.statusBar().showMessage('已记住这一段。再次点击小猫或按 Ctrl+M 返回', 3200)

        if use_editor:
            remember(self.editor.firstVisibleBlock().blockNumber())
        elif self._preview_ready:
            self.view.page().runJavaScript('window.typeRedTopLine?.(true)', 0, remember)

    def _on_editor_changed(self):
        td = self._tab()
        if td is None:
            return
        self.cat.react('typing')
        modified = td.recovered or self.editor.document().isModified()
        if modified != self._modified:
            self._modified = td.modified = modified
            self._update_title()
        if not self._draft_timer.isActive():
            self._draft_timer.start()
        if td.mark_cursor is not None:
            td.mark = td.mark_cursor.blockNumber()
        self._preview_timer.start()
        self._cached_text = self.editor.toPlainText()
        self._status_timer.start()

    def _update_file_state(self):
        td = self._tab()
        if not td:
            return
        state = ('只读' if td.read_only else '找回的草稿' if td.recovered else '未保存'
                 if td.modified or not td.path else '已保存')
        self._state.setText(state)
        self._state.setEnabled(not td.read_only and (td.modified or not td.path))
        c = PALETTE[self.theme]
        saved = not td.modified and bool(td.path)
        self._state.setIcon(glyph('check' if saved else 'save', c.muted if saved else c.accent))

    def _update_status_bar(self):
        td = self._tab()
        if not td:
            self._path_button.display('', f'v{VERSION}')
            self._status_label.clear()
            return
        text = self._cached_text if self._edit_mode else self._current_text
        if td.path == GUIDE:
            self._path_button.display('', '内置使用手册')
        else:
            self._path_button.display(td.path, '未命名文档')
        encoding = 'XMind' if td.is_xmind else td.encoding.upper().replace('-SIG', ' BOM')
        self._line_count = text.count('\n') + 1
        info = f'{self._line_count:,} 行     {len(text):,} 字符'
        if self.width() >= 840:
            try:
                size = os.path.getsize(td.path)
            except OSError:
                size = 0
            info += f'     {len(text.split()):,} 词     {size/1024:.1f} KB'
        self._status_label.setText(f'   {info}       {encoding}')
        self._update_file_state()

    def _editor_scrolled(self, *_):
        if self.mode == 2:
            self.sidebar.highlight_source(self.editor.firstVisibleBlock().blockNumber())
        if self.mode == 1 and not self._aligning_editor and self._pending_location is None:
            self._sync_serial += 1
            self._pending_source_line = self.editor.firstVisibleBlock().blockNumber()
            self._scroll_timer.start()

    def _remember_location(self):
        td = self._tab()
        if td is None or not self._preview_ready or not self.view:
            return
        generation = self._render_generation

        def remember(value):
            if td is self._tab() and generation == self._render_generation and isinstance(value, str):
                parts = value.split('|', 4)
                if len(parts) != 5 or not parts[0].isdigit() or not parts[1].isdigit():
                    return
                width, y, value, slug, percent = parts
                # 分屏切换时 Chromium 可能仍按上一帧宽度排版。此时沿用像素位置，
                # 避免同一个滚动高度在新布局下被解释成另一段文字。
                if abs(int(width) - self.view.width() * self.view.devicePixelRatioF()) > 3:
                    return
                # 和段落、进度一起取样。关闭时再读 Qt 的滚动位置可能拿到上一帧。
                td.scroll_y = int(y)
                if percent.isdigit():
                    td.progress = int(percent)
                    self._progress.setText(f'阅读 {percent}%    ')
                self.sidebar.highlight(slug)
                if re.fullmatch(r'[0-9]{1,9}:-?[0-9]{1,9}', value):
                    td.anchor = tuple(map(int, value.split(':')))
                else:
                    # 直接回到页首时 Qt 可能合并滚动信号，不能继续沿用上次的段落。
                    td.anchor = None

        self.view.page().runJavaScript(
            "[Math.round(innerWidth * devicePixelRatio), Math.max(0, Math.floor(scrollY)), "
            "window.typeRedReadingPosition?.(), window.typeRedSection?.(), "
            f"window.typeRedProgress?.({self._line_count})].join('|')", 0, remember)

    def _preview_scrolled(self, position=None):
        td = self._tab()
        if self._preview_ready and td is not None:
            if position is not None:
                y = max(0, int(position.y()))
                # 同一高度的 Qt 信号可能晚于网页取样，保留已确认的段落。
                if y != td.scroll_y:
                    td.scroll_y = y
                    td.anchor = None
            self._position_timer.start()
        if self._edit_mode and self._preview_ready and self._pending_source_line is None:
            self._sync_serial += 1
            self._scroll_timer.start()

    def _sync_panes(self):
        if self.mode != 1 or not self._preview_ready or not self.view:
            return
        if self._pending_source_line is not None:
            line = self._pending_source_line
            self._pending_source_line = None
            self.view.page().runJavaScript(f'window.typeRedScrollToLine?.({line})')
            return
        serial = self._sync_serial
        generation = self._render_generation

        def align(line):
            if (self.mode != 1 or not isinstance(line, (float, int)) or line < 0
                    or serial != self._sync_serial or generation != self._render_generation):
                return
            self._aligning_editor = True
            try:
                self._scroll_source(int(line))
            finally:
                self._aligning_editor = False

        self.view.page().runJavaScript('window.typeRedTopLine?.()', 0, align)

    def _update_preview(self):
        if self.mode == 2:
            self._source_outline()
            if self._pending_location:
                fragment, _, anchor = self._pending_location
                self._pending_location = None
                if anchor and not fragment:
                    self._scroll_source(anchor[0])
            return
        self._ensure_view()
        if self._edit_mode:
            text = self._cached_text or self.editor.toPlainText()
        else:
            text = self._current_text
        if not text and not self.current_file:
            self._outline([])
            self._render_generation += 1
            self._loading_overlay.hide()
            self._last_render_key = None
            if self.view:
                self._set_page_html(build_page('', '', self.theme, APP_NAME))
            return
        title = os.path.basename(self.current_file) if self.current_file else APP_NAME
        # 用 len+指纹 双重校验代替全文比较（hash() 跨进程不稳定）
        document_key = (
            os.path.normcase(os.path.abspath(self.current_file))
            if self.current_file else id(self._tab())
        )
        key = (
            self.theme, document_key, self._is_xmind, title,
            len(text), _content_fingerprint(text),
        )
        if key == self._last_render_key:
            if self._pending_location is not None:
                self._restore_location()
            else:
                self._editor_scrolled()
            return
        changed_document = self._last_render_key is None or self._last_render_key[1] != document_key
        self._last_render_key = key
        self._preview_ready = False
        self._render_generation += 1
        request_id = self._render_generation
        if self._edit_mode:
            self._pending_source_line = self.editor.firstVisibleBlock().blockNumber()
        self._loading_overlay.adjustSize()
        self._loading_overlay.move(self.width() - self._loading_overlay.width() - 22, 64)
        self._loading_overlay.show()
        self._loading_overlay.raise_()
        self._loading_overlay.repaint()

        # 三级渲染策略：
        #   小文件 ≤50KB  → 同步全量渲染
        #   中文件 50K-256K → 同步分块渲染（首屏快）
        #   大文件 >256KB  → 后台线程分块渲染（UI 不冻结）
        if len(text) > 256 * 1024:
            if changed_document:
                # 新文件异步渲染期间，旧预览中的链接不应再可见或可点。
                self.view.page().runJavaScript("if (document.body) document.body.style.visibility = 'hidden'")
            self._start_chunked_async_render(text, title, request_id)
            return
        try:
            if len(text) > CHUNK_THRESHOLD:
                body, remaining, toc = render_chunked(text, initial_chunks=CHUNK_INITIAL)
                self._apply_chunked_result(body, remaining, toc, title)
            else:
                body, toc = render_markdown(text)
                self._apply_render_result(body, toc, title)
        except Exception as ex:
            self._preview_failed(ex)

    def _preview_failed(self, error: Exception):
        self._last_render_key = None
        self._loading_overlay.hide()
        self._preview_ready = False
        self._pending_location = self._pending_source_line = None
        message = f'渲染失败：{error}'
        self.statusBar().showMessage(message)
        self._page_generation = self._render_generation
        self.view.setHtml(f'<meta charset="utf-8"><p>{html.escape(message)}</p>')

    def _start_chunked_async_render(self, text: str, title: str, request_id: int):
        """后台线程分块渲染，避免大文件阻塞 UI。"""
        old = self._chunked_worker
        if old is not None and old.isRunning():
            old.requestInterruption()
            old.quit()
        worker = _ChunkedRenderWorker(text, title, request_id, parent=self)
        worker.rendered.connect(self._on_chunked_render_done)
        worker.finished.connect(self._forget_chunked_worker)
        worker.finished.connect(worker.deleteLater)
        self._chunked_workers.append(worker)
        self._chunked_worker = worker
        worker.start()

    def _forget_chunked_worker(self):
        worker = self.sender()
        if worker in self._chunked_workers:
            self._chunked_workers.remove(worker)
        if worker is self._chunked_worker:
            self._chunked_worker = None

    def _stop_chunked_workers(self):
        workers = self._chunked_workers[:]
        self._chunked_workers.clear()
        self._chunked_worker = None
        for worker in workers:
            if worker.isRunning():
                worker.requestInterruption()
                worker.quit()
                worker.wait()

    def _apply_render_result(self, body, toc, title):
        """应用全量渲染结果到 WebView（0.7.6 旧路径）。"""
        self._loading_overlay.hide()
        if not self.view:
            return
        self._outline(toc)
        page_html = build_page(body, '', self.theme, title, is_xmind=self._is_xmind)
        self._set_page_html(page_html)

    def _apply_chunked_result(self, body, remaining_json, toc, title):
        """应用分块渲染结果到 WebView。"""
        self._loading_overlay.hide()
        if not self.view:
            return
        self._outline(toc)
        page_html = build_chunked_page(body, remaining_json, '', self.theme, title)
        self._set_page_html(page_html)

    def _set_page_html(self, page_html: str):
        """统一 setHtml / load 分发，处理 Chromium 2MB 限制。"""
        self._preview_ready = False
        self._page_generation = self._render_generation
        page_html = page_html.replace('<html ', f'<html data-preview="{self._page_generation}" ', 1)
        # 正常加载时定时回调直接返回。拦截导航丢失完成信号时补查一次。
        QTimer.singleShot(450, self, self._check_preview)
        if self.serif:
            page_html = page_html.replace('<body>', '<body class="serif">', 1)
        try:
            # 文件自身作为基址，既能解析相对资源，也能正确解析 #章节。
            base_url = QUrl.fromLocalFile(self.current_file or os.path.join(BASE_DIR, 'welcome.md'))
            if self._preview_tmp:
                _cleanup_typered_tmp(self._preview_tmp)
                self._preview_tmp = None
            if len(QUrl.toPercentEncoding(page_html)) > MAX_SET_HTML_ENCODED_BYTES:
                base = html.escape(base_url.toString(QUrl.FullyEncoded), quote=True)
                page_html = page_html.replace('<head>', f'<head><base href="{base}">', 1)
                with tempfile.NamedTemporaryFile('w', encoding='utf-8', suffix='.html',
                                                 prefix='typered-', delete=False) as tmp:
                    self._preview_tmp = tmp.name
                    tmp.write(page_html)
                self.view.load(QUrl.fromLocalFile(self._preview_tmp))
            else:
                self.view.setHtml(page_html, base_url)
        except Exception as ex:
            self._preview_failed(ex)

    def _on_chunked_render_done(self, request_id: int, body: str, remaining: str, toc: str):
        """后台分块渲染完成，自动读取标题。"""
        if request_id != self._render_generation:
            return
        title = os.path.basename(self.current_file) if self.current_file else APP_NAME
        self._apply_chunked_result(body, remaining, toc, title)

    def _update_title(self):
        td = self._tab()
        if td is not None:
            self.setWindowTitle(('* ' if td.modified else '') + f'{td.label} — {APP_NAME}')
        else:
            self.setWindowTitle(f'{APP_NAME} v{VERSION}')
        self._update_tab_name()

    def _export_source_text(self) -> str | None:
        """导出/打印共用的源文本，与 _update_preview 取值一致；无内容时提示并返回 None。"""
        if self._edit_mode:
            text = self._cached_text or self.editor.toPlainText()
        else:
            text = self._current_text
        if not text and not self.current_file:
            self.statusBar().showMessage('请先打开一个文件')
            return None
        return text

    def export_pdf(self):
        self._print_or_pdf(pdf=True)

    def export_html(self):
        text = self._export_source_text()
        if text is None:
            return
        base = self.current_file or os.path.abspath('untitled.md')
        path, option = QFileDialog.getSaveFileName(self, '导出 HTML', os.path.splitext(base)[0]+'.html',
                                                   'HTML（嵌入本地图片） (*.html);;HTML（保留图片链接） (*.html)')
        if not path or not self._valid_output(path, '.html'):
            return
        try:
            body, toc = render_markdown(text)
            missing = 0
            if '保留' not in option:
                body, missing = embed_images(body, base)
            page = build_page(body, toc, self.theme, self._tab().label, is_xmind=self._is_xmind)
            write_output(path, page.encode())
        except Exception as ex:
            self.statusBar().showMessage(f'导出失败：{ex}', 6000)
            return
        detail = f'，{missing} 张图片未嵌入' if missing else ''
        self.statusBar().showMessage(f'已导出 {path}{detail}', 5000)

    def _valid_output(self, path, extension):
        if not path.lower().endswith(extension) or self._find_tab(os.path.abspath(path)) is not None:
            self.statusBar().showMessage(f'请另选一个 {extension} 文件', 6000)
            return False
        return True

    def print_document(self):
        self._print_or_pdf(pdf=False)

    def _print_or_pdf(self, *, pdf):
        text = self._export_source_text()
        if text is None or self._print_view is not None:
            return
        source = self.current_file or os.path.abspath('untitled.md')
        self._pdf_path = ''
        if pdf:
            path, _ = QFileDialog.getSaveFileName(self, '导出 PDF', os.path.splitext(source)[0]+'.pdf', 'PDF (*.pdf)')
            if not path or not self._valid_output(path, '.pdf'):
                return
            self._pdf_path = path
        else:
            from PySide6.QtPrintSupport import QPrintDialog, QPrinter
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            if QPrintDialog(printer, self).exec() != QDialog.Accepted:
                return
            self._print_printer = printer
        try:
            body, _ = render_markdown(text)
            page = build_page(body, '', 'light', self._tab().label, is_xmind=self._is_xmind)
            self._start_print_view(page, source)
        except Exception as ex:
            self._cleanup_print_view()
            self.statusBar().showMessage(f'输出失败：{ex}', 6000)

    def _start_print_view(self, page_html, source):
        from PySide6.QtWebEngineWidgets import QWebEngineView
        w = QWebEngineView()
        w.setAttribute(Qt.WA_DontShowOnScreen, True)
        w.resize(1000, 1400)
        w.loadFinished.connect(self._on_print_view_ready)
        w.printFinished.connect(self._on_print_finished)
        self._print_view = w
        base_url = QUrl.fromLocalFile(source)
        if len(QUrl.toPercentEncoding(page_html)) > MAX_SET_HTML_ENCODED_BYTES:
            base = html.escape(base_url.toString(QUrl.FullyEncoded), quote=True)
            page_html = page_html.replace('<head>', f'<head><base href="{base}">', 1)
            with tempfile.NamedTemporaryFile('w', encoding='utf-8', suffix='.html',
                                             prefix='typered-print-', delete=False) as tmp:
                self._print_tmp = tmp.name
                tmp.write(page_html)
            w.load(QUrl.fromLocalFile(self._print_tmp))
        else:
            w.setHtml(page_html, base_url)
        w.show()

    def _on_print_view_ready(self, ok):
        w = self._print_view
        if w is None:
            return
        if not ok:
            self._cleanup_print_view()
            self.statusBar().showMessage('输出失败：页面加载失败')
        elif self._pdf_path:
            w.page().printToPdf(self._pdf_ready)
        else:
            self.statusBar().showMessage('正在打印…')
            w.print(self._print_printer)

    def _pdf_ready(self, data):
        if not self._pdf_path:
            return
        try:
            content = bytes(data)
            if not content.startswith(b'%PDF-'):
                raise OSError('无效的 PDF')
            write_output(self._pdf_path, content)
            self.statusBar().showMessage(f'已导出 {self._pdf_path}', 5000)
        except OSError as ex:
            self.statusBar().showMessage(f'导出失败：{ex}', 6000)
        finally:
            self._cleanup_print_view()

    def _on_print_finished(self, ok: bool):
        self._cleanup_print_view()
        self.statusBar().showMessage('打印完成' if ok else '打印失败')

    def _cleanup_print_view(self):
        w = self._print_view
        self._print_view = None
        self._pdf_path = ''
        self._print_printer = None
        if w is not None:
            w.deleteLater()
        if self._print_tmp:
            _cleanup_typered_tmp(self._print_tmp)
            self._print_tmp = None

    # ── 主题 ──────────────────────────────────────────────────────────────────

    def _cycle_theme(self):
        idx = (THEMES.index(self.theme) + 1) % len(THEMES)
        self.set_theme(THEMES[idx])


    def _apply_appearance(self):
        c = PALETTE[self.theme]
        self.setStyleSheet(style(c))
        if self.view:
            self.view.page().setBackgroundColor(QColor(c.paper))
        self.editor.apply_theme(self.theme)
        self.search_bar.apply_theme(self.theme)
        self._loading_overlay.setStyleSheet(f'padding:4px;background:{c.rail};color:{c.muted};border-radius:6px;')
        self._leave_focus.setIcon(glyph('exit', c.muted))
        self._leave_focus.setStyleSheet(f'background:{c.rail};border-radius:8px;')
        recolor(self.statusBar(), c)
        recolor(self.sidebar, c)
        self.sidebar.populate()
        self.sidebar.ridge.update()
        self.home.hero.update()
        self.set_zoom(self._zoom)
        self._layout_studio()
        self._update_status_bar()

    def set_theme(self, theme):
        if theme == self.theme or theme not in THEMES:
            return
        self.theme = theme
        self._apply_appearance()
        if self._tab() and self.mode != 2:
            if self._preview_ready:
                self._position_timer.start()
                css = json.dumps(pygments_css(theme))
                self.view.page().runJavaScript(
                    f'document.documentElement.classList.remove(...{json.dumps(THEMES)});'
                    f'document.documentElement.classList.add({json.dumps(theme)});'
                    f'document.head.querySelectorAll("style")[1].textContent = {css};')
                if self._last_render_key:
                    self._last_render_key = (theme, *self._last_render_key[1:])
            else:
                self._update_preview()

    # ── 拖拽 ──────────────────────────────────────────────────────────────────

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            for u in event.mimeData().urls():
                if u.toLocalFile().lower().endswith(SUPPORTED_EXTS):
                    event.acceptProposedAction()
                    return

    def dropEvent(self, event: QDropEvent):
        for u in event.mimeData().urls():
            path = u.toLocalFile()
            if path.lower().endswith(SUPPORTED_EXTS):
                self.load_file(path)
                break


# ── 入口 ──────────────────────────────────────────────────────────────────────

def main():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Red.TypeRed.Reader')
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)

    icon = make_app_icon()
    app.setWindowIcon(icon)

    initial_file = sys.argv[1] if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]) else ''
    win = TypeRedWindow(icon, initial_file)
    # 有文件参数时提前初始化 WebView 以便加载内容；无文件时即刻弹窗
    if initial_file:
        win._init_view()
    win.show()
    # 先显示原生首页，再处理文档恢复
    if not initial_file:
        QTimer.singleShot(600, win._init_view)

    sys.exit(app.exec())


if __name__ == '__main__':
    main()
