"""Atomic output, local image embedding and per-window recovery."""
import base64
import html
import json
import re
import uuid
from html.parser import HTMLParser
from pathlib import Path

from PySide6.QtCore import QIODevice, QLockFile, QMimeDatabase, QSaveFile, QUrl


def write_output(path, data):
    out = QSaveFile(str(path))
    if not out.open(QIODevice.WriteOnly):
        raise OSError(out.errorString())
    if out.write(data) != len(data):
        out.cancelWriting()
        raise OSError(out.errorString())
    if not out.commit():
        raise OSError(out.errorString())


_IMAGE = re.compile(r'\.(?:png|gif|jpe?g|webp|svg|bmp|ico|tiff?|avif)$', re.I)
_ATTR = re.compile(r"""([^\s=<>/]+)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""")


class _Images(HTMLParser):
    def __init__(self, source, body):
        super().__init__(convert_charrefs=False)
        self.base = QUrl.fromLocalFile(source)
        self.lines = [0] + [m.end() for m in re.finditer('\n', body)]
        self.cache = {}
        self.missing = set()
        self.changes = []
        self.mime = QMimeDatabase()

    def handle_starttag(self, tag, attrs):
        if tag not in ('img', 'a'):
            return
        target = 'src' if tag == 'img' else 'href'
        for m in _ATTR.finditer(self.get_starttag_text()):
            if m[1].lower() != target:
                continue
            value = html.unescape(m[2].strip('\'"'))
            if value.startswith(('data:', '#')):
                return
            url = self.base.resolved(QUrl(value))
            if tag == 'a' and not _IMAGE.search(url.path()):
                return
            path = url.toLocalFile()
            if not path or url.host() or not _IMAGE.search(path) or not Path(path).is_file():
                self.missing.add(value)
                return
            if path not in self.cache:
                try:
                    data = Path(path).read_bytes()
                except OSError:
                    self.missing.add(value)
                    return
                mime = self.mime.mimeTypeForFile(path).name()
                if not mime.startswith('image/'):
                    self.missing.add(value)
                    return
                self.cache[path] = f'"data:{mime};base64,{base64.b64encode(data).decode()}"'
            line, column = self.getpos()
            offset = self.lines[line-1] + column
            self.changes.append((offset + m.start(2), offset + m.end(2), self.cache[path]))
            return


def embed_images(body, source):
    parser = _Images(source, body)
    parser.feed(body)
    parser.close()
    parts, start = [], 0
    for a, b, data in parser.changes:
        parts.extend((body[start:a], data))
        start = b
    parts.append(body[start:])
    return ''.join(parts), len(parser.missing)


def valid_position(item):
    if not isinstance(item, dict):
        return False
    for name in ('cursor', 'scroll'):
        if type(item.get(name)) is not int or not 0 <= item[name] <= 2**31 - 1:
            return False
    anchor = item.get('anchor')
    return (anchor is None or (isinstance(anchor, list) and len(anchor) == 2
            and all(type(n) is int and abs(n) < 10**9 for n in anchor) and anchor[0] >= 0))


def valid_session(data):
    if not isinstance(data, dict) or not isinstance(data.get('tabs'), list):
        return False
    for item in data['tabs']:
        if not valid_position(item) or not isinstance(item.get('path'), str):
            return False
        if 'draft' in item:
            if not isinstance(item['draft'], str) or item.get('encoding') not in ('utf-8', 'utf-8-sig', 'gbk'):
                return False
            if item.get('newline') not in ('\n', '\r', '\r\n'):
                return False
            if not isinstance(item.get('hash'), str) or not re.fullmatch('[0-9a-f]{32}|', item['hash']):
                return False
    return True


class RecoveryStore:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / (uuid.uuid4().hex + '.json')
        self.lock = self._lock(self.path)
        self.claims = {}

    @staticmethod
    def _lock(path):
        lock = QLockFile(str(path) + '.lock')
        lock.setStaleLockTime(0)
        return lock

    def pending(self):
        for path in sorted(self.folder.glob('*.json')):
            if path == self.path or path in self.claims:
                continue
            lock = self._lock(path)
            if not lock.tryLock(0):
                continue
            try:
                data = json.loads(path.read_text(encoding='utf8'))
                if valid_session(data):
                    self.claims[path] = lock
                    yield data
            except (ValueError, OSError):
                pass
            finally:
                if path not in self.claims:
                    lock.unlock()

    def save(self, snapshot):
        if snapshot is None:
            self.path.unlink(missing_ok=True)
        else:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not self.lock.isLocked() and not self.lock.tryLock(0):
                raise OSError('无法锁定本地草稿')
            write_output(self.path, json.dumps(snapshot, ensure_ascii=False).encode())
        for path, lock in list(self.claims.items()):
            path.unlink(missing_ok=True)
            lock.unlock()
            del self.claims[path]

    def close(self):
        self.save(None)
        self.lock.unlock()
