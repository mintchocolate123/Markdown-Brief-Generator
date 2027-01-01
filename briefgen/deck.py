"""把 Markdown 切成投影片：檔頭設定、分頁、標題，以及寫在 HTML 註解裡的指令。

簡報專用的設定一律寫成 HTML 註解（<!-- layout: cover -->），
所以同一份 .md 在 GitHub、VS Code、Obsidian 打開時仍是乾淨的文件。
"""

import difflib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# 檔頭（front matter）可用的設定
META_KEYS = ('title', 'author', 'date', 'theme', 'accent', 'transition', 'footer', 'page')
LAYOUTS = ('default', 'cover', 'section', 'center', 'quote', 'image-left', 'image-right')
TRANSITIONS = ('fade', 'slide', 'none')

# 指令分三種：整頁、切開內容、裝飾緊接在後的區塊
SLIDE_DIRECTIVES = ('layout', 'bg', 'note')
BREAK_DIRECTIVES = ('col', 'step')
BLOCK_DIRECTIVES = ('tree', 'cards', 'flow', 'timeline', 'chart', 'width', 'plain')
DIRECTIVES = SLIDE_DIRECTIVES + BREAK_DIRECTIVES + BLOCK_DIRECTIVES

COMMENT_RE = re.compile(r'<!--(.*?)-->', re.S)
META_RE = re.compile(r'^([A-Za-z][\w-]*)\s*:\s*(.*)$')
FENCE_RE = re.compile(r'^\s*(`{3,}|~{3,})(.*)$')


@dataclass
class Line:
    """一行內容；directive 不是 None 時，這一行是指令而不是文字"""
    number: int                                  # 在原始檔的行號（1 起算）
    text: str
    directive: Optional[Tuple[str, str]] = None  # (名稱, 值)


@dataclass
class Slide:
    title: str = ''
    subtitle: str = ''
    lines: List[Line] = field(default_factory=list)
    layout: str = ''
    bg: str = ''
    notes: str = ''
    first_line: int = 1   # 這張投影片在原始檔的行範圍（含頭含尾）
    last_line: int = 1


@dataclass
class Deck:
    meta: Dict[str, str] = field(default_factory=dict)
    slides: List[Slide] = field(default_factory=list)
    warnings: List[Tuple[int, str]] = field(default_factory=list)  # (行號, 訊息)

    def title(self, fallback: str = '簡報') -> str:
        first = self.slides[0] if self.slides else Slide()
        return self.meta.get('title') or first.title or fallback


def _split_front_matter(lines: List[str]) -> Tuple[List[Tuple[int, str]], int]:
    """回傳 (檔頭各行, 內容開始的行索引)；第一行不是 --- 或格式不像設定時視為沒有檔頭"""
    if not lines or lines[0].strip() != '---':
        return [], 0
    for end in range(1, len(lines)):
        text = lines[end].strip()
        if text == '---':
            header = [(i + 1, lines[i]) for i in range(1, end)]
            # 一行設定都沒有時是普通的分隔線，不能把中間的內容當成檔頭吃掉
            return (header, end + 1) if any(META_RE.match(line.strip()) for _, line in header) else ([], 0)
        if text and not text.startswith('#') and not META_RE.match(text):
            break
    return [], 0


def protected_lines(lines: List[str], start: int = 0) -> Tuple[set, set]:
    """回傳 (程式碼區塊的行, 多行註解的行)；這些行裡的 --- 與 # 都不算分頁和標題"""
    code, comment = set(), set()
    i = start
    while i < len(lines):
        fence = FENCE_RE.match(lines[i])
        if fence:
            marker = fence.group(1)
            closer = re.compile(r'^\s*' + re.escape(marker[0]) + '{%d,}\\s*$' % len(marker))
            end = next((j for j in range(i + 1, len(lines)) if closer.match(lines[j])), None)
            if end is not None:
                code.update(range(i, end + 1))
                i = end + 1
                continue
        opening = lines[i].rfind('<!--')
        if opening != -1 and '-->' not in lines[i][opening:]:
            end = next((j for j in range(i + 1, len(lines)) if '-->' in lines[j]), None)
            if end is not None:
                comment.update(range(i, end + 1))
                i = end + 1
                continue
        i += 1
    return code, comment


def slide_ranges(lines: List[str], start: int = 0) -> List[Tuple[int, int]]:
    """每張投影片的行範圍 [start, stop)，不含分隔線"""
    code, comment = protected_lines(lines, start)
    ranges = []
    begin = start
    for i in range(start, len(lines)):
        if lines[i].rstrip() == '---' and i not in code and i not in comment:
            ranges.append((begin, i))
            begin = i + 1
    ranges.append((begin, len(lines)))
    return ranges


def parse_deck(text: str) -> Deck:
    lines = text.replace('\r\n', '\n').split('\n')
    if lines:
        lines[0] = lines[0].lstrip('\ufeff')
    deck = Deck()
    header, start = _split_front_matter(lines)
    _read_meta(deck, header)
    code, _ = protected_lines(lines, start)
    for begin, stop in slide_ranges(lines, start):
        if any(line.strip() for line in lines[begin:stop]):
            deck.slides.append(_parse_slide(deck, lines, begin, stop, code))
    return deck


def _read_meta(deck: Deck, header: List[Tuple[int, str]]) -> None:
    for number, line in header:
        match = META_RE.match(line.strip())
        if not match:
            continue
        key, value = match.group(1).lower(), match.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        if key not in META_KEYS:
            deck.warnings.append((number, f'不認識的設定 {key}{_suggest(key, META_KEYS)}'))
        elif key == 'transition' and value and value not in TRANSITIONS:
            deck.warnings.append((number, f'transition 只能是 {"、".join(TRANSITIONS)}'))
        elif key == 'accent' and value and not re.fullmatch(r'#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?', value):
            deck.warnings.append((number, f'accent 要寫成色碼，例如 "#3a7bd5"（目前是 {value}）'))
        else:
            deck.meta[key] = value


def _suggest(name: str, known) -> str:
    close = difflib.get_close_matches(name, known, n=1, cutoff=0.6)
    return f'，是不是想寫 {close[0]}？' if close else ''


def _parse_slide(deck: Deck, lines: List[str], begin: int, stop: int, code: set) -> Slide:
    slide = Slide(first_line=begin + 1, last_line=max(stop, begin + 1))
    i = begin
    while i < stop:
        if i in code or '<!--' not in lines[i]:
            slide.lines.append(Line(i + 1, lines[i]))
            i += 1
            continue
        # 註解可以跨行：先接到含有 --> 的那一行
        end = i
        if '-->' not in lines[i][lines[i].rfind('<!--'):]:
            end = next((j for j in range(i + 1, stop) if '-->' in lines[j]), None)
            if end is None:
                slide.lines.append(Line(i + 1, lines[i]))
                i += 1
                continue
        block = '\n'.join(lines[i:end + 1])
        rest = COMMENT_RE.sub('', block)
        for match in COMMENT_RE.finditer(block):
            _apply_comment(deck, slide, i + 1, match.group(1).strip())
        if rest.strip():
            slide.lines.append(Line(i + 1, rest.replace('\n', ' ').rstrip()))
        i = end + 1
    _take_headings(slide, code)
    return slide


def _apply_comment(deck: Deck, slide: Slide, number: int, body: str) -> None:
    name, _, value = body.partition(':')
    name, value = name.strip().lower(), value.strip()
    if name not in DIRECTIVES:
        # 一般註解不處理；長得像指令的才提醒，抓打錯字
        if re.fullmatch(r'[a-z-]{2,12}', name):
            hint = _suggest(name, DIRECTIVES)
            if hint:
                deck.warnings.append((number, f'不認識的指令 {name}{hint}'))
        return
    if name == 'note':
        slide.notes = f'{slide.notes}\n{value}'.strip()
    elif name == 'bg':
        slide.bg = value
    elif name == 'layout':
        if value in LAYOUTS:
            slide.layout = value
        else:
            deck.warnings.append((number, f'沒有 {value or "（空白）"} 這種版面，可用：{"、".join(LAYOUTS)}'))
    else:
        slide.lines.append(Line(number, '', (name, value)))


def _take_headings(slide: Slide, code: set) -> None:
    """內容之前的 # 是標題、## 是副標題；只有 ## 時它就是標題。之後才出現的標題留在內文"""
    kept = []
    done = False
    for line in slide.lines:
        text = line.text.strip()
        if done or line.directive or not text or (line.number - 1) in code:
            done = done or bool(text)
            kept.append(line)
        elif text.startswith('# ') and not slide.title:
            slide.title = text[2:].strip()
        elif text.startswith('## ') and not slide.subtitle:
            slide.subtitle = text[3:].strip()
        else:
            done = True
            kept.append(line)
    slide.lines = kept
    if slide.subtitle and not slide.title:
        slide.title, slide.subtitle = slide.subtitle, ''
    if not slide.title:
        _promote_heading(slide)


def _promote_heading(slide: Slide) -> None:
    """沒寫標題，但內容以唯一的 ### 開頭時，把它當成這一頁的標題"""
    filled = [line for line in slide.lines if line.text.strip() or line.directive]
    headings = [line for line in filled if re.match(r'^### \S', line.text)]
    if len(headings) == 1 and filled[0] is headings[0] and len(filled) > 1:
        slide.title = headings[0].text[4:].strip()
        slide.lines = [line for line in slide.lines if line is not headings[0]]
