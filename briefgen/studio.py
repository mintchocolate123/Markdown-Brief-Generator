"""Studio：在本機開一個只有自己連得到的網頁編輯器。

所有網址都放在隨機產生的路徑底下（http://127.0.0.1:埠號/<token>/…），其他網頁猜不到，
也就不能透過瀏覽器讀寫使用者的檔案。Host 標頭另外檢查，擋下 DNS rebinding。
"""

import json
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import parse_qs, quote, unquote, urlsplit

from briefgen import export, library
from briefgen.convert import convert
from briefgen.page import IMAGE_TYPES, WEB, DeckRenderer, image_path, render_page, slide_css, theme_list

USUAL_PORT = 41780
MAX_BODY = 80 * 1024 * 1024
ASSETS = {'studio.css': 'text/css', 'studio.js': 'text/javascript', 'editor.js': 'text/javascript', 'fit.js': 'text/javascript'}
# 投影片內容來自使用者的檔案，頁面只允許執行自己的程式
PAGE_POLICY = "default-src 'self'; img-src * data: blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'"

NEW_DECK = """---
theme: {theme}
---
# {name}
## 副標題

---

# 第一頁

- 一行一個重點
- 圖片直接按 Ctrl+V 貼上

---

# 謝謝
"""


class ApiError(Exception):
    """要顯示給使用者的錯誤"""

    def __init__(self, message: str, status: int = 400, **extra: Any):
        super().__init__(message)
        self.status = status
        self.extra = extra


# --- API：每個函式收到 JSON 內容，回傳要變成 JSON 的資料 -----------------------

def _path(data: Dict) -> Path:
    path = Path(str(data.get('path') or ''))
    if not path.is_absolute() or path.suffix.lower() not in ('.md', '.markdown'):
        raise ApiError('只能開啟 .md 檔案')
    return path


def file_stamp(path: Path) -> str:
    """檔案有沒有被改過，用修改時間判斷（字串，避免 JavaScript 的整數精度問題）"""
    try:
        return str(path.stat().st_mtime_ns)
    except OSError:
        return ''


def _image_link(base: Path) -> Callable[[str], Optional[str]]:
    """預覽用網址載入圖片，不必每次都把圖片塞進 HTML"""
    def link(url: str) -> Optional[str]:
        path = image_path(url, base)
        if not path.is_file() or path.suffix.lower() not in IMAGE_TYPES:
            return None
        return f'image?path={quote(str(path), safe="")}&v={file_stamp(path)}'
    return link


def _deck(data: Dict, embed: bool) -> Tuple[DeckRenderer, Path]:
    path = _path(data)
    link = None if embed else _image_link(path.parent)
    return DeckRenderer(str(data.get('text') or ''), path.parent, path.stem, link), path


def api_home(data: Dict) -> Dict:
    decks = []
    for path in library.list_decks():
        try:
            deck = DeckRenderer(export.read_deck(path), path.parent, path.stem, _image_link(path.parent))
            deck.deck.slides = deck.deck.slides[:1]
            decks.append({'path': str(path), 'name': path.stem, 'title': deck.title, 'cover': ''.join(deck.slides()),
                          'theme': deck.theme, 'accent': deck.deck.meta.get('accent', ''), 'time': path.stat().st_mtime})
        except (OSError, export.ExportError):
            continue
    return {'folder': str(library.deck_folder()), 'decks': decks, 'themes': theme_list()}


def api_open(data: Dict) -> Dict:
    path = _path(data)
    if not path.is_file():
        raise ApiError(f'找不到檔案：{path}', 404)
    stamp = file_stamp(path)
    original = export.read_deck(path).replace('\r\n', '\n')
    text, _, changed = convert(original)
    library.add_recent(path)
    return {'path': str(path), 'name': path.name, 'stamp': stamp, 'text': text if changed else original,
            'legacy': original if changed else None}


def api_save(data: Dict) -> Dict:
    path = _path(data)
    now = file_stamp(path)
    if now and not data.get('force') and data.get('stamp') != now:
        raise ApiError('檔案在別的地方被改過', 409)
    if data.get('backup') and path.is_file():
        library.backup_path(path).write_bytes(path.read_bytes())
    # 先寫到暫存檔再取代，寫到一半出錯也不會弄壞原本的檔案
    newline = '\r\n' if path.is_file() and b'\r\n' in path.read_bytes() else '\n'
    temp = path.with_name(f'.{path.name}.tmp')
    try:
        temp.write_text(str(data.get('text') or ''), encoding='utf-8', newline=newline)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return {'stamp': file_stamp(path)}


def api_new(data: Dict) -> Dict:
    name = str(data.get('name') or '').strip()
    problem = library.name_error(name)
    if problem:
        raise ApiError(problem)
    folder = library.deck_folder()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{name}.md'
    if path.exists():
        raise ApiError(f'已經有一份叫「{name}」的簡報')
    path.write_text(NEW_DECK.format(name=name, theme=data.get('theme') or 'night'), encoding='utf-8', newline='\n')
    return api_open({'path': str(path)})


def api_render(data: Dict) -> Dict:
    deck, _ = _deck(data, embed=False)
    slides = deck.slides()
    lines = deck.source_line
    meta = deck.deck.meta
    return {'slides': slides, 'title': deck.title, 'theme': deck.theme, 'warnings': deck.sorted_warnings(),
            'ranges': [[lines(s.first_line), lines(s.last_line)] for s in deck.deck.slides],
            'notes': [s.notes for s in deck.deck.slides], 'meta': meta, 'converted': deck.converted}


def api_export(data: Dict) -> Dict:
    deck, path = _deck(data, embed=True)
    kind = data.get('kind')
    try:
        if kind == 'pdf':
            output = export.write_pdf(deck, path.with_suffix('.pdf'))
        else:
            output = export.write_html(deck, path.with_suffix('.html'))
    except export.ExportError as error:
        raise ApiError(str(error), 500)
    return {'path': str(output), 'name': output.name}


def api_reveal(data: Dict) -> Dict:
    path = Path(str(data.get('path') or ''))
    if not path.exists():
        raise ApiError(f'找不到 {path}', 404)
    export.reveal(path)
    return {}


def api_pick(data: Dict) -> Dict:
    """系統的選檔視窗"""
    kind = 'folder' if data.get('kind') == 'folder' else 'file'
    folder = library.deck_folder()
    start = folder if folder.is_dir() else library.documents_dir()
    done = subprocess.run([sys.executable, '-m', 'briefgen.dialog', kind, str(start)],
                          stdout=subprocess.PIPE, cwd=str(Path(__file__).parent.parent),
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if done.returncode:
        raise ApiError('無法開啟選檔視窗', 501)
    chosen = done.stdout.decode('utf-8').strip()
    if chosen and kind == 'folder':
        library.set_folder(Path(chosen))
    return {'path': str(Path(chosen)) if chosen else ''}


def api_stat(data: Dict) -> Dict:
    return {'stamp': file_stamp(_path(data))}


APIS = {name[4:]: function for name, function in list(globals().items()) if name.startswith('api_')}


# --- 伺服器 ----------------------------------------------------------------

class Studio(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False   # Windows 上設成 True 會讓兩個程式搶同一個埠號

    def __init__(self, port: int = 0):
        super().__init__(('127.0.0.1', port), Handler)
        self.token = secrets.token_urlsafe(18)
        self.shows: Dict[str, str] = {}   # 播放用的頁面
        self.pages: Dict[str, int] = {}   # 開著的頁面 -> 幾個檢查週期沒有消息
        self.seen = False

    @property
    def url(self) -> str:
        return f'http://127.0.0.1:{self.server_address[1]}/{self.token}/'

    def quit_when_closed(self, tick: float = 2.0) -> None:
        """視窗關掉後結束程式。數週期而不是看時間，電腦睡眠醒來才不會誤判"""
        empty = 0
        while empty < 4:   # 重新整理時會短暫沒有頁面
            time.sleep(tick)
            # 背景分頁的計時器可能一分鐘才跑一次，所以等久一點才當作已經關閉
            self.pages = {key: idle + 1 for key, idle in self.pages.items() if idle < 150}
            empty = empty + 1 if self.seen and not self.pages else 0
        self.shutdown()


class Handler(BaseHTTPRequestHandler):
    server: Studio
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args: Any) -> None:
        pass

    def _send(self, body: bytes, kind: str, status: int = 200, **headers: str) -> None:
        self.send_response(status)
        self.send_header('Content-Type', f'{kind}; charset=utf-8' if kind.startswith('text/') or 'json' in kind else kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        headers.setdefault('Cache_Control', 'no-store')
        for name, value in headers.items():
            self.send_header(name.replace('_', '-'), value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: Dict, status: int = 200) -> None:
        self._send(json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json', status)

    def _route(self) -> Optional[Tuple[str, Dict[str, str]]]:
        """檢查來源，回傳 (token 之後的路徑, 查詢參數)"""
        port = self.server.server_address[1]
        url = urlsplit(self.path)
        parts = url.path.split('/', 2)
        allowed = self.headers.get('Host') in (f'127.0.0.1:{port}', f'localhost:{port}')
        if not allowed or len(parts) < 3 or not secrets.compare_digest(parts[1].encode(), self.server.token.encode()):
            self._send('請從 briefgen 開啟 Studio'.encode('utf-8'), 'text/plain', 403)
            return None
        return parts[2], {key: values[0] for key, values in parse_qs(url.query).items()}

    def do_GET(self) -> None:
        route = self._route()
        if not route:
            return
        name, query = route
        if name == '':
            self._send((WEB / 'studio.html').read_bytes(), 'text/html', Content_Security_Policy=PAGE_POLICY)
        elif name in ASSETS:
            self._send((WEB / name).read_bytes(), ASSETS[name])
        elif name == 'slides.css':
            self._send(slide_css().encode('utf-8'), 'text/css')
        elif name == 'image':
            path = Path(query.get('path', ''))
            kind = IMAGE_TYPES.get(path.suffix.lower())
            if not kind or not path.is_file():
                self._send(b'', 'text/plain', 404)
            else:   # sandbox：直接打開 SVG 時，裡面的程式不能執行
                self._send(path.read_bytes(), kind, Cache_Control='max-age=3600', Content_Security_Policy='sandbox')
        elif name.startswith('play/') and name[5:] in self.server.shows:
            self._send(self.server.shows[name[5:]].encode('utf-8'), 'text/html')
        else:
            self._send(b'not found', 'text/plain', 404)

    def do_POST(self) -> None:
        route = self._route()
        if not route:
            return
        name, query = route
        size = int(self.headers.get('Content-Length') or 0)
        if size > MAX_BODY:
            self.close_connection = True
            self._json({'error': '檔案太大（上限 80 MB）'}, 413)
            return
        body = self.rfile.read(size)
        try:
            self._json(self._act(name, query, body))
        except ApiError as error:
            self._json({'error': str(error), **error.extra}, error.status)
        except (OSError, ValueError, export.ExportError) as error:
            self._json({'error': f'{error}'}, 500)

    def _act(self, name: str, query: Dict[str, str], body: bytes) -> Dict:
        server = self.server
        if name == 'api/ping':
            server.pages[query.get('id', '')] = 0
            server.seen = True
            return {}
        if name == 'api/bye':
            server.pages.pop(query.get('id', ''), None)
            return {}
        if name == 'api/image':
            md = _path(query)
            return {'path': library.store_image(md, unquote(query.get('name', '')), body)}
        data = json.loads(body or b'{}')
        if name == 'api/play':
            deck, _ = _deck(data, embed=True)
            key = secrets.token_urlsafe(6)
            server.shows = {**dict(list(server.shows.items())[-3:]), key: render_page(deck)}
            return {'url': f'play/{key}'}
        function = APIS.get(name[4:]) if name.startswith('api/') else None
        if not function:
            raise ApiError('沒有這個功能', 404)
        return function(data)


def open_window(url: str) -> None:
    """用 Edge / Chrome 的應用程式視窗開啟（沒有網址列）；沒有時用預設瀏覽器"""
    browser = export.find_browser()
    if browser:
        try:
            subprocess.Popen([browser, f'--app={url}', '--window-size=1500,920'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            pass
    webbrowser.open(url)


def start_server(port: int = 0) -> Studio:
    """沒指定埠號時盡量用同一個，瀏覽器才會記得視窗大小和沒存檔的草稿"""
    try:
        return Studio(port or USUAL_PORT)
    except OSError:
        if port:
            raise
        return Studio(0)


def run(path: Optional[Path] = None, port: int = 0, window: bool = True) -> int:
    server = start_server(port)
    url = server.url + (f'#{quote(str(path))}' if path else '')
    print(f'Studio：{url}')
    print('關閉視窗後程式會自動結束，也可以按 Ctrl+C。', flush=True)
    threading.Thread(target=server.quit_when_closed, daemon=True).start()
    if window:
        open_window(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
