"""行內 Markdown：粗體、斜體、刪除線、螢光筆、程式碼、連結、圖片，以及 {顏色 大小} 屬性。"""

import re
from html import escape
from typing import Callable, Dict, List, Optional, Tuple

COLORS = ('red', 'orange', 'yellow', 'green', 'cyan', 'blue', 'purple', 'pink', 'gray', 'white', 'black')
SIZE_NAMES = {'small': '2', 'big': '5', 'huge': '6'}
ALIGNS = {'left': 'l', 'center': 'c', 'right': 'r'}
HEX_RE = re.compile(r'#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})')
FUNC_COLOR_RE = re.compile(r'(?:rgb|hsl)a?\([\d.,%\s/]+\)')

# 可以直接寫的 HTML 標籤（不帶屬性），其他標籤一律當文字
HTML_TAGS = {'b': 'strong', 'strong': 'strong', 'i': 'em', 'em': 'em', 'u': 'u', 's': 's', 'del': 's',
             'mark': 'mark', 'kbd': 'kbd', 'sub': 'sub', 'sup': 'sup', 'small': 'small', 'code': 'code'}

# 成對符號 -> 標籤；長的先比對
PAIRS = (('***', ('strong', 'em')), ('**', ('strong',)), ('__', ('strong',)), ('~~', ('s',)),
         ('==', ('mark',)), ('*', ('em',)), ('_', ('em',)))

ESCAPABLE = set('\\`*_{}[]()#+-.!|<>~=:"\'')
URL_RE = re.compile(r'https?://[^\s<>"\u3000-\u303f\uff00-\uffef]+')
SAFE_LINK_RE = re.compile(r'^(?:https?:|mailto:|#|\.{0,2}/|[^:]*$)', re.I)

ImageFunc = Callable[[str, str, str, Dict[str, str]], str]


class Attrs:
    """解析後的 {…}：CSS class、inline style 與 width/height"""

    def __init__(self):
        self.classes: List[str] = []
        self.styles: List[str] = []
        self.values: Dict[str, str] = {}

    def html(self, *extra: str) -> str:
        classes = [c for c in extra if c] + self.classes
        result = f' class="{" ".join(classes)}"' if classes else ''
        if self.styles:
            result += f' style="{escape(";".join(self.styles))}"'
        return result


def parse_attrs(text: str) -> Optional[Attrs]:
    """解析 {…} 內的文字；只要有一項不認識就回傳 None（整段當普通文字）"""
    attrs = Attrs()
    tokens = re.findall(r'(?:rgb|hsl)a?\([^)]*\)|\S+', text)
    if not tokens:
        return None
    for token in tokens:
        name = token.lstrip('.')
        key, sep, value = token.partition('=')
        value = value.strip('"')
        if name in COLORS:
            attrs.classes.append(f'c-{name}')
        elif name in SIZE_NAMES:
            attrs.classes.append(f's{SIZE_NAMES[name]}')
        elif name in ALIGNS:
            attrs.classes.append(f'ta-{ALIGNS[name]}')
        elif name in ('u', 'underline'):
            attrs.classes.append('u')
        elif HEX_RE.fullmatch(token) or FUNC_COLOR_RE.fullmatch(token):
            attrs.styles.append(f'color:{token}')
        elif sep and key == 'size' and re.fullmatch('[1-7]', value):
            attrs.classes.append(f's{value}')
        elif sep and key in ('width', 'height') and re.fullmatch(r'\d+(?:px|%)?', value):
            attrs.values[key] = value
        else:
            return None
    return attrs


LINE_ATTRS_RE = re.compile(r'^(.*\S)\s+\{([^{}]+)\}\s*$')


def split_line_attrs(text: str) -> Tuple[str, Optional[Attrs]]:
    """行尾的 {…} 作用於整行，前面要有空白；不合法時原樣保留"""
    match = LINE_ATTRS_RE.match(text)
    attrs = parse_attrs(match.group(2)) if match else None
    return (match.group(1), attrs) if attrs else (text, None)


def _skip_code(text: str, i: int) -> int:
    """text[i] 是反引號時，回傳整段行內程式碼的結尾位置；沒有結尾時回傳 i"""
    run = len(text) - i - len(text[i:].lstrip('`'))
    for match in re.finditer('`+', text[i + run:]):
        if len(match.group()) == run:
            return i + run + match.end()
    return i


def _find_bracket(text: str, i: int, opener: str, closer: str) -> int:
    """從 text[i] == opener 開始找成對的 closer，找不到回傳 -1"""
    depth = 0
    while i < len(text):
        c = text[i]
        if c == '\\':
            i += 2
            continue
        if c == '`' and opener == '[':
            i = max(_skip_code(text, i), i + 1)
            continue
        if c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _is_word(c: str) -> bool:
    return c.isascii() and (c.isalnum() or c == '_')


def _find_pair(text: str, i: int, mark: str) -> int:
    """成對符號的結尾。比 CommonMark 寬鬆：緊鄰中文或全形標點也能用"""
    after = i + len(mark)
    if after >= len(text) or text[after].isspace() or text[after] == mark[0]:
        return -1
    if mark in ('*', '_', '__') and i > 0 and _is_word(text[i - 1]):
        return -1  # a*b、snake_case
    j = after
    while j < len(text):
        if text[j] == '\\':
            j += 2
        elif text[j] == '`':
            j = max(_skip_code(text, j), j + 1)
        elif text.startswith(mark, j):
            run = len(text[j:]) - len(text[j:].lstrip(mark[0]))
            if len(mark) == 1 and run == 2:
                j += 2  # 裡面的 **粗體**，不是單一 * 的結尾
                continue
            end = j + run - len(mark) if run > len(mark) else j
            closes_word = mark[0] == '_' and end + len(mark) < len(text) and _is_word(text[end + len(mark)])
            if not text[j - 1].isspace() and not closes_word:
                return end
            j += run
        else:
            j += 1
    return -1


def _image_title(target: str) -> Tuple[str, str]:
    """(網址 "說明") -> (網址, 說明)"""
    match = re.fullmatch(r'\s*<?(.*?)>?(?:\s+"([^"]*)")?\s*', target)
    return match.group(1), match.group(2) or ''


def _attrs_at(text: str, i: int) -> Tuple[Optional[Attrs], int]:
    if i < len(text) and text[i] == '{':
        end = text.find('}', i)
        attrs = parse_attrs(text[i + 1:end]) if end != -1 else None
        if attrs:
            return attrs, end + 1
    return None, i


WIKI_IMAGE_RE = re.compile(r'!\[\[([^\]|]+)(?:\|(\d+(?:x\d+)?))?\]\]')


def wiki_image(text: str) -> str:
    """Obsidian 貼圖的寫法 ![[圖.png|400]] 換成標準的 ![|400](圖.png)"""
    return WIKI_IMAGE_RE.sub(lambda m: f'![{"|" + m.group(2) if m.group(2) else ""}]({m.group(1).strip()})', text)


def render_inline(text: str, image: ImageFunc) -> str:
    """把一行 Markdown 轉成 HTML；image(網址, 替代文字, 說明, 尺寸) 負責產生圖片"""
    out: List[str] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c == '\\' and i + 1 < len(text) and text[i + 1] in ESCAPABLE:
            out.append(escape(text[i + 1]))
            i += 2
            continue

        if c == '`':
            end = _skip_code(text, i)
            if end > i:
                code = text[i:end].strip('`')
                if len(code) > 2 and code[0] == code[-1] == ' ' and code.strip():
                    code = code[1:-1]
                out.append(f'<code>{escape(code)}</code>')
                i = end
                continue

        if c == '!' and text.startswith('![', i) or c == '[':
            html, end = _render_bracket(text, i, image)
            if end > i:
                out.append(html)
                i = end
                continue

        if c == '<':
            html, end = _render_tag(text, i, image)
            if end > i:
                out.append(html)
                i = end
                continue

        if c == 'h' and (i == 0 or not _is_word(text[i - 1])):
            match = URL_RE.match(text, i)
            if match:
                url = match.group().rstrip('.,;:!?)')
                out.append(f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(url)}</a>')
                i += len(url)
                continue

        if c in '*_~=':
            for mark, tags in PAIRS:
                if text.startswith(mark, i):
                    end = _find_pair(text, i, mark)
                    if end != -1:
                        inner = render_inline(text[i + len(mark):end], image)
                        out.append(''.join(f'<{t}>' for t in tags) + inner
                                   + ''.join(f'</{t}>' for t in reversed(tags)))
                        i = end + len(mark)
                        break
            else:
                run = len(text[i:]) - len(text[i:].lstrip(c))
                out.append(escape(text[i:i + run]))
                i += run
            continue

        out.append(escape(c))
        i += 1
    return ''.join(out)


def _render_bracket(text: str, i: int, image: ImageFunc) -> Tuple[str, int]:
    """![圖](網址)、[文字](網址)、[文字]{屬性}；都不是時回傳 ('', i)"""
    is_image = text[i] == '!'
    start = i + 1 if is_image else i
    close = _find_bracket(text, start, '[', ']')
    if close == -1:
        return '', i
    label = text[start + 1:close]
    after = close + 1

    if after < len(text) and text[after] == '(':
        end = _find_bracket(text, after, '(', ')')
        if end == -1:
            return '', i
        url, title = _image_title(text[after + 1:end])
        attrs, stop = _attrs_at(text, end + 1)
        if is_image:
            return image(url, label, title, attrs.values if attrs else {}), stop
        inner = render_inline(label, image)
        if not SAFE_LINK_RE.match(url):
            return inner, stop
        extra = attrs.html() if attrs else ''
        return f'<a href="{escape(url)}" target="_blank" rel="noopener"{extra}>{inner}</a>', stop

    if not is_image:
        attrs, stop = _attrs_at(text, after)
        if attrs:
            return f'<span{attrs.html()}>{render_inline(label, image)}</span>', stop
    return '', i


def _render_tag(text: str, i: int, image: ImageFunc) -> Tuple[str, int]:
    """白名單內的成對 HTML 標籤與 <br>；<https://…> 為自動連結"""
    match = re.compile(r'<br\s*/?>', re.I).match(text, i)
    if match:
        return '<br>', match.end()
    match = re.compile(r'<(https?://[^\s<>]+)>').match(text, i)
    if match:
        url = escape(match.group(1))
        return f'<a href="{url}" target="_blank" rel="noopener">{url}</a>', match.end()
    match = re.compile(r'<([A-Za-z]+)>').match(text, i)
    if not match or match.group(1).lower() not in HTML_TAGS:
        return '', i
    close = re.compile(f'</{match.group(1)}>', re.I).search(text, match.end())
    if not close:
        return '', i
    tag = HTML_TAGS[match.group(1).lower()]
    inner = text[match.end():close.start()]
    body = escape(inner) if tag == 'code' else render_inline(inner, image)
    return f'<{tag}>{body}</{tag}>', close.end()


def plain_text(text: str) -> str:
    """去掉格式，只留文字（用在 <title>、圖表標籤等）"""
    html = render_inline(text, lambda url, alt, title, size: escape(alt))
    return re.sub(r'<[^>]+>', '', html).replace('&lt;', '<').replace('&gt;', '>') \
        .replace('&quot;', '"').replace('&#x27;', "'").replace('&amp;', '&')
