"""把 Deck 轉成投影片 HTML，再組成可以獨立播放的單一 HTML 檔。"""

import base64
import json
import mimetypes
import re
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Callable, Dict, List, Optional
from urllib.parse import unquote

from briefgen.blocks import BlockRenderer
from briefgen.convert import convert
from briefgen.deck import Deck, Slide, parse_deck
from briefgen.inline import HEX_RE, FUNC_COLOR_RE, plain_text, wiki_image

ROOT = Path(__file__).parent
WEB = ROOT / 'web'
THEMES = ROOT / 'themes'
DEFAULT_THEME = 'night'

IMAGE_TYPES = {
    '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif',
    '.svg': 'image/svg+xml', '.webp': 'image/webp', '.bmp': 'image/bmp', '.avif': 'image/avif',
}
BIG_IMAGE = 1024 * 1024


# --- 風格 ------------------------------------------------------------------

def _read(path: Path) -> str:
    return path.read_text(encoding='utf-8')


def theme_list() -> List[Dict[str, str]]:
    """themes/ 裡的每個 .css 就是一個風格；第一行註解寫「名稱 | light 或 dark | 說明 | 排序」"""
    themes = []
    for path in THEMES.glob('*.css'):
        head = re.match(r'/\*\s*(.*?)\s*\*/', _read(path), re.S)
        parts = [p.strip() for p in head.group(1).split('|')] if head else []
        name, mode, about, order = (parts + ['', '', '', ''])[:4]
        themes.append({'id': path.stem, 'name': name or path.stem, 'mode': mode or 'light',
                       'about': about, 'order': order or '99'})
    return sorted(themes, key=lambda t: (int(t['order']) if t['order'].isdigit() else 99, t['id']))


def theme_css() -> str:
    return '\n'.join(_read(THEMES / f'{t["id"]}.css') for t in theme_list())


def slide_css() -> str:
    """基礎樣式加上所有風格；深色風格的清單在這裡填進去"""
    dark = ', '.join(f'[data-theme="{t["id"]}"]' for t in theme_list() if t['mode'] == 'dark')
    return _asset('slides.css').replace('__DARK__', dark or '.none') + theme_css()


# --- 圖片 ------------------------------------------------------------------

def image_path(url: str, base: Optional[Path]) -> Path:
    """找本機圖片：先照寫的路徑，再到 images 資料夾找，副檔名可以省略"""
    written = Path(unquote(url))
    base = base or Path.cwd()
    places = [written] if written.is_absolute() else [base / written, base / 'images' / written]
    for place in places:
        if place.is_file():
            return place
        for suffix in IMAGE_TYPES:
            if place.with_name(place.name + suffix).is_file():
                return place.with_name(place.name + suffix)
    return places[0]


def embed_image(url: str, base: Optional[Path]) -> Optional[str]:
    """本機圖片讀進來變成 data URI，讓輸出只有一個檔案"""
    path = image_path(url, base)
    if not path.is_file():
        return None
    kind = IMAGE_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
    return f'data:{kind};base64,{base64.b64encode(path.read_bytes()).decode("ascii")}'


# --- 渲染 ------------------------------------------------------------------

class DeckRenderer:
    """渲染整份簡報；link_image 可以改變本機圖片的處理方式（Studio 用網址，匯出時嵌入）"""

    def __init__(self, text: str, base: Optional[Path] = None, name: str = '簡報',
                 link_image: Optional[Callable[[str], Optional[str]]] = None):
        text, source_lines, self.converted = convert(text)   # 舊格式先換成 Markdown
        self.deck: Deck = parse_deck(text)
        self._source = source_lines
        self.base = base
        self.warnings = list(self.deck.warnings)
        self._link_image = link_image or (lambda url: embed_image(url, base))
        self.title = plain_text(self.deck.title(name))
        theme = self.deck.meta.get('theme', '')
        known = {t['id'] for t in theme_list()}
        if theme and theme not in known:
            self.warnings.append((1, f'沒有 {theme} 這個風格，改用 {DEFAULT_THEME}（可用：{"、".join(sorted(known))}）'))
        self.theme = theme if theme in known else DEFAULT_THEME

    def _image(self, url: str, line: int) -> Optional[str]:
        if re.match(r'(?:https?:|data:image/)', url, re.I):
            return url
        src = self._link_image(url)
        if src is None:
            self.warnings.append((line, f'找不到圖片：{url}'))
        elif image_path(url, self.base).stat().st_size > BIG_IMAGE:
            size = image_path(url, self.base).stat().st_size / BIG_IMAGE
            self.warnings.append((line, f'圖片 {url} 有 {size:.1f} MB，匯出的檔案會很大，建議先壓縮'))
        return src

    def slides(self) -> List[str]:
        return [self._slide(index, slide) for index, slide in enumerate(self.deck.slides)]

    def _slide(self, index: int, slide: Slide) -> str:
        blocks = BlockRenderer(self._image, lambda line, message: self.warnings.append((line, message)))
        lines = list(slide.lines)
        layout = slide.layout or self._guess_layout(index, slide)
        side = ''
        if layout in ('image-left', 'image-right'):
            side, lines = self._take_image(blocks, slide, lines)
            layout = layout if side else 'default'
        body = blocks.render(lines)
        head = ''
        if slide.title:
            subtitle = f'<p class="subtitle">{blocks.inline(slide.subtitle)}</p>' if slide.subtitle else ''
            head = f'<header class="head"><h2 class="title">{blocks.inline(slide.title)}</h2>{subtitle}</header>'
        extra = self._byline() if index == 0 and layout == 'cover' else ''
        classes = ['slide', f'layout-{layout}'] + ([] if head else ['no-head']) + ([] if body else ['no-body'])
        if layout in ('cover', 'section') and len(plain_text(slide.title)) <= 7:
            classes.append('short')
        background = self._background(slide)
        if background:
            classes.append('has-bg')
        footer = escape(self.deck.meta.get('footer', self.title))
        number = '' if self.deck.meta.get('page', '').lower() in ('off', 'no', 'false') else str(index + 1)
        return (f'<section class="{" ".join(classes)}" style="--p:{(index + 1) / len(self.deck.slides):.3f}">{background}<div class="deco"></div>{side}{head}'
                f'<div class="body"><div class="fit">{body}{extra}</div></div>'
                f'<footer class="foot"><span>{footer}</span><span class="page">{number}</span></footer></section>')

    @staticmethod
    def _guess_layout(index: int, slide: Slide) -> str:
        """第一張只有文字時是封面；只有標題時是章節頁；只有一段引言時是引言頁"""
        content = [line for line in slide.lines if line.directive or line.text.strip()]
        if not content and slide.title:
            return 'cover' if index == 0 else 'section'
        if not slide.title and content and all(not line.directive and re.match(r'^\s*>(?!\s*\[!)', line.text) for line in content):
            return 'quote'
        heavy = re.compile(r'^\s*(?:```|~~~|[-*+]\s|\d+[.)]\s|\||>|#|!\[)')
        light = len(content) <= 4 and not any(line.directive or heavy.match(line.text) for line in content)
        return 'cover' if index == 0 and slide.title and light else 'default'

    def _take_image(self, blocks: BlockRenderer, slide: Slide, lines):
        for k, line in enumerate(lines):
            match = re.match(r'^\s*!\[([^\]]*)\]\(\s*<?([^)">]+?)>?(?:\s+"[^"]*")?\s*\)(?:\{[^}]*\})?\s*$',
                             wiki_image(line.text))
            if match:
                src = self._image(match.group(2), line.number)
                picture = f'<img src="{escape(src)}" alt="{escape(match.group(1))}">' if src else \
                    f'<span class="missing">找不到圖片：{escape(match.group(2))}</span>'
                return f'<div class="side">{picture}</div>', lines[:k] + lines[k + 1:]
        self.warnings.append((slide.first_line, 'image-left / image-right 版面需要一張單獨一行的圖片'))
        return '', lines

    def _background(self, slide: Slide) -> str:
        """<!-- bg: 顏色或圖片 -->"""
        value = slide.bg
        if not value:
            return ''
        if HEX_RE.fullmatch(value) or FUNC_COLOR_RE.fullmatch(value):
            return f'<div class="bg" style="background:{escape(value)}"></div>'
        src = self._image(value, slide.first_line)
        return f'<div class="bg photo"><img src="{escape(src)}" alt=""></div>' if src else ''

    def _byline(self) -> str:
        parts = [self.deck.meta.get('author', ''), self.deck.meta.get('date', '')]
        text = '　'.join(escape(p) for p in parts if p)
        return f'<p class="byline">{text}</p>' if text else ''

    def deck_attrs(self) -> str:
        accent = self.deck.meta.get('accent', '')
        style = f' style="--accent-user:{escape(accent)}"' if accent else ''
        return f'data-theme="{self.theme}"{" data-accent" if accent else ""}{style}'

    def sorted_warnings(self) -> List[Dict]:
        unique = sorted(set(self.warnings))
        return [{'line': self.source_line(line), 'message': message} for line, message in unique]

    def source_line(self, line: int) -> int:
        """轉換舊格式後的行號換回原始檔的行號"""
        return self._source[line - 1] if 0 < line <= len(self._source) else line


@lru_cache(maxsize=None)
def _asset(name: str) -> str:
    return _read(WEB / name)


def render_page(deck: DeckRenderer, live: str = '') -> str:
    """完整的播放頁面：所有風格、播放器程式與圖片都放在同一個檔案裡"""
    slides = deck.slides()
    data = {
        'title': deck.title,
        'transition': deck.deck.meta.get('transition', 'fade'),
        'notes': [slide.notes for slide in deck.deck.slides],
        'themes': [{'id': t['id'], 'name': t['name']} for t in theme_list()],
        'live': live,
    }
    values = {
        'title': escape(deck.title),
        'styles': slide_css() + _asset('player.css'),
        'deck_attrs': deck.deck_attrs(),
        'slides': '\n'.join(slides),
        'data': json.dumps(data, ensure_ascii=False).replace('<', '\\u003c'),
        'script': _asset('fit.js') + _asset('player.js'),
    }
    return re.sub(r'\{\{(\w+)\}\}', lambda m: values[m.group(1)], _asset('player.html'))
