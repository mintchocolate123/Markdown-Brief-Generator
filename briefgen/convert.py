"""把舊版的格式（v2 的 <size<5>>、v3 的 <size=5>、[table]、[tree]）換成標準 Markdown。

生成與預覽時會自動先轉一次，所以舊檔不必改也能用；已經是 Markdown 的內容不會被動到。
"""

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from briefgen.deck import protected_lines

FLAGS = {'b': 'b', 'bold': 'b', 'i': 'i', 'italic': 'i', 'u': 'u', 'underline': 'u', 's': 's', 'strike': 's',
         'ct': 'ct', 'imp': 'imp', 'cont': 'cont'}
VALUES = {'tab': r'\d+', 'pivot': '[lcr]', 'size': '[1-7]', 'color': '.+', 'link': '.+', 'img': '[^,]+,[^,]+,[^,]+'}
ALIGN = {'l': 'left', 'c': 'center', 'r': 'right'}
LIST_RE = re.compile(r'^(\s*(?:[-+*]|\d+[.)])\s+)(.*)$')
WIDTH_RE = re.compile(r'^\s*\[width(?:=([^\]]+)|<([^>]+)>)\]\s*$')


@dataclass
class Out:
    text: str
    source: int                   # 來自原始檔的第幾行（1 起算）
    level: Optional[int] = None   # 舊的 <tab> 縮排，之後整理成清單層級
    spaced: bool = False          # 原本行尾有空白，接續時要保留


def _tag_end(text: str, start: int) -> int:
    """從 < 開始找成對的 >；引號裡的不算"""
    depth, quoted = 0, False
    for i in range(start, len(text)):
        c = text[i]
        if c == '"':
            quoted = not quoted
        elif not quoted and c == '<':
            depth += 1
        elif not quoted and c == '>':
            depth -= 1
            if depth == 0:
                return i
    return -1


def _parse_tag(body: str) -> Optional[Dict[str, str]]:
    """解析標籤內容；只要有一項不是舊格式就回傳 None"""
    items, current, depth, quoted = [], '', 0, False
    for c in body + ' ':
        if c == '"':
            quoted = not quoted
        elif not quoted:
            depth += {'<': 1, '>': -1}.get(c, 0)
            if c.isspace() and depth == 0:
                if current:
                    items.append(current)
                current = ''
                continue
        current += c
    result = {}
    for item in items:
        match = re.fullmatch(r'(\w+)(?:<(.*)>|=(.*))', item, re.S)
        if item in FLAGS:
            result[FLAGS[item]] = ''
        elif match and match.group(1) in VALUES:
            value = (match.group(2) if match.group(2) is not None else match.group(3)).strip('"')
            if not re.fullmatch(VALUES[match.group(1)], value):
                return None
            result[match.group(1)] = value
        else:
            return None
    return result or None


def _is_legacy(line: str) -> bool:
    """這一行有沒有舊標籤；成對的 <b>…</b> 是合法的 Markdown，不算"""
    for match in re.finditer('<(?=[a-z])', line):
        end = _tag_end(line, match.start())
        tag = _parse_tag(line[match.start() + 1:end]) if end != -1 else None
        if tag and not (set(tag) <= set('bius') and re.search(r'</\w+>', line[end:])):
            return True
    return False


def _segments(line: str) -> List[Tuple[Dict[str, str], str]]:
    """把一行切成 (格式, 文字)；行中間的標籤從那裡開始新的一段"""
    parts: List[Tuple[Dict[str, str], str]] = []
    formats: Dict[str, str] = {}
    text = ''
    i = 0
    while i < len(line):
        if line[i] == '\\' and line[i + 1:i + 2] == '<' and i == 0:
            text, i = '\\<', 2
            continue
        if line[i] == '`':                       # 行內程式碼裡的 < 不是標籤
            end = line.find('`', i + 1)
            if end != -1:
                text += line[i:end + 1]
                i = end + 1
                continue
        closing = re.compile(r'</(\w+)>').match(line, i)
        if closing and FLAGS.get(closing.group(1)) in formats:
            parts.append((formats, text))
            formats, text = {k: v for k, v in formats.items() if k != FLAGS[closing.group(1)]}, ''
            i = closing.end()
            continue
        end = _tag_end(line, i) if line[i] == '<' else -1
        tag = _parse_tag(line[i + 1:end]) if end != -1 else None
        if tag is None:
            text += line[i]
            i += 1
            continue
        if text.strip():
            parts.append((formats, text))
            paired = set(tag) <= set('bius') and re.search(r'</\w+>', line[end:])
            formats, text = ({**formats} if paired else {}), ''
        formats = {**formats, **tag}
        i = end + 1
        if text.strip() == '' and 'cont' not in formats:
            i += len(line[i:]) - len(line[i:].lstrip())
    parts.append((formats, text))
    return [(f, t) for f, t in parts if t or 'img' in f]


def _wrap(text: str, mark: str) -> str:
    """把符號貼著文字放，前後空白留在外面"""
    core = text.strip()
    if not core:
        return text
    lead = text[:len(text) - len(text.lstrip())]
    return f'{lead}{mark}{core}{mark}{text[len(text.rstrip()):]}'


def _attrs(formats: Dict[str, str]) -> List[str]:
    found = []
    if formats.get('size', '3') != '3':
        found.append(f'size={formats["size"]}')
    if 'color' in formats:
        found.append(formats['color'])
    if 'u' in formats:
        found.append('u')
    return found


def _segment_md(formats: Dict[str, str], text: str, with_attrs: bool) -> str:
    if 'img' in formats:
        url, width, height = (p.strip() for p in formats['img'].split(','))
        size = ' '.join(f'{k}={v}' for k, v in (('width', width), ('height', height)) if v.isdigit())
        return f'![]({url})' + (f'{{{size}}}' if size else '')
    for name, mark in (('s', '~~'), ('i', '*'), ('b', '**')):
        if name in formats:
            text = _wrap(text, mark)
    attrs = _attrs(formats) if with_attrs else []
    if 'link' in formats:
        text = f'[{text.strip()}]({formats["link"]})'
        return text + (f'{{{" ".join(attrs)}}}' if attrs else '')
    if attrs and text.strip():
        lead, tail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
        text = f'{lead}[{text.strip()}]{{{" ".join(attrs)}}}{tail}'
    return text


def _convert_text(line: str, inline: bool = False) -> Tuple[str, Dict[str, str]]:
    """回傳 (Markdown 文字, 整行的格式)；inline 表示要接在別的文字後面，屬性只能包住自己"""
    parts = _segments(line)
    if not parts:
        return '', {}
    block = {k: v for k, v in parts[0][0].items() if k in ('ct', 'imp', 'tab', 'pivot', 'cont')}
    single = not inline and len(parts) == 1 and 'link' not in parts[0][0] and 'img' not in parts[0][0]
    text = ''.join(_segment_md(f, t, not single) for f, t in parts).rstrip()
    attrs = ([ALIGN[block['pivot']]] if 'pivot' in block else []) + (_attrs(parts[0][0]) if single else [])
    if attrs and text:
        text += f' {{{" ".join(attrs)}}}'
    return text, block


def _convert_line(line: str, number: int, out: List[Out]) -> None:
    item = LIST_RE.match(line)
    prefix, rest = item.groups() if item else ('', line.strip())
    text, block = _convert_text(rest)
    previous = out[-1] if out else None
    if 'cont' in block and previous and previous.text.strip() and not previous.text.startswith(('```', '<!--', '|')):
        # 接在上一行後面；整行屬性要留在最後
        tail = re.search(r'\s\{[^{}]+\}$', previous.text)
        body = previous.text[:tail.start()] if tail else previous.text
        if tail and tail.group() not in (' {center}', ' {left}', ' {right}'):
            head = re.match(r'^(\s*(?:#+ |> (?:\[![^\]]+\] )?|[-*] |\d+\. )?)(.*)$', body)
            body, tail = f'{head.group(1) or ""}[{head.group(2)}]{tail.group().strip()}', None
        gap = ' ' if previous.spaced and not body.endswith(' ') else ''
        previous.text = body + gap + _convert_text(rest, inline=True)[0] + (tail.group() if tail else '')
        previous.spaced = line.endswith(' ')
        return
    if item:
        out.append(Out(prefix + text, number))
        return
    bullet = re.match(r'^(?:\[(\d{1,3})\.\]\{[^}]*\}|(\d{1,3})\.(?=\s)|[•·●▪◦])\s*(.*)$', text)
    if 'ct' in block:
        out.append(Out(f'### {text}', number))
    elif 'imp' in block:
        out.append(Out(f'> [!重點] {text}', number))
    elif bullet and ('tab' in block or not bullet.group(2)):
        mark = f'{bullet.group(1) or bullet.group(2)}.' if bullet.group(1) or bullet.group(2) else '-'
        out.append(Out(f'{mark} {bullet.group(3)}', number, int(block.get('tab', 1))))
    elif int(block.get('tab', 0)) > 0:
        out.append(Out(f'- {text}', number, int(block['tab'])))
    else:
        out.append(Out(text, number))


def _table(lines: List[Tuple[int, str]], out: List[Out]) -> None:
    rows: List[Tuple[int, List[str]]] = []
    for number, line in lines:
        text = line.strip()
        if not text or WIDTH_RE.match(text):
            continue
        cell = text[3:] if text.startswith('[c]') else text
        cell = (_convert_text(cell)[0] if _is_legacy(cell) else cell).replace('|', '\\|').strip()
        if text.startswith('[c]') and rows:
            rows[-1][1].append(cell)
        else:
            rows.append((number, [cell]))
    if not rows:
        return
    width = max(len(cells) for _, cells in rows)
    for k, (number, cells) in enumerate(rows):
        out.append(Out('| ' + ' | '.join(cells + [''] * (width - len(cells))) + ' |', number))
        if k == 0:
            out.append(Out('|' + '---|' * width, number))


def _tree(lines: List[Tuple[int, str]], start: int, out: List[Out]) -> None:
    nodes, children = {}, {}
    for number, line in lines:
        match = re.match(r'^\s*\[((?:[^\[\]])*)\]\s*(.*)$', line)
        if not match or WIDTH_RE.match(line):
            continue
        find = lambda key: re.search(r'(?:^|\s)' + key + r'(?:<([^>]*)>|=(\S+))', match.group(1))
        ids = [next((g for g in m.groups() if g), '') if m else '' for m in (find('id'), find('p'))]
        text = match.group(2)
        nodes[ids[0] or f'line{number}'] = (number, _convert_text(text)[0] if _is_legacy(text) else text)
        children.setdefault(ids[1], []).append(ids[0] or f'line{number}')
    out.append(Out('<!-- tree -->', start))

    def walk(parent: str, depth: int, seen: frozenset) -> None:
        for name in children.get(parent, []):
            if name not in seen:
                out.append(Out(f'{"  " * depth}- {nodes[name][1]}', nodes[name][0]))
                walk(name, depth + 1, seen | {name})
    walk('', 0, frozenset())


def _tidy_lists(out: List[Out]) -> List[Out]:
    """<tab> 變成的清單：層級從 0 起算，項目之間的空行拿掉"""
    result: List[Out] = []
    i = 0
    while i < len(out):
        if out[i].level is None:
            result.append(out[i])
            i += 1
            continue
        run = [out[i]]
        j = i + 1
        while j < len(out):
            if out[j].level is not None:
                run.append(out[j])
            elif out[j].text.strip():
                break
            j += 1
        base = min(line.level for line in run)
        for line in run:
            result.append(Out('  ' * (line.level - base) + line.text, line.source))
        if j > i + len(run) and j < len(out):
            result.append(Out('', out[j - 1].source))
        i = j
    return result


def convert(text: str) -> Tuple[str, List[int], bool]:
    """回傳 (轉換後的文字, 每行對應的原始行號, 有沒有改變)"""
    lines = text.replace('\r\n', '\n').split('\n')
    code, comment = protected_lines(lines)
    out: List[Out] = []
    changed = False
    i = 0
    while i < len(lines):
        line, number = lines[i], i + 1
        stripped = line.strip()
        if i in code:
            # 程式碼區塊裡只處理第一行的 [width=…]
            width = WIDTH_RE.match(lines[i + 1]) if i + 1 in code and stripped.startswith('```') and len(stripped) > 3 else None
            if width:
                value = (width.group(1) or width.group(2)).strip()
                if value != 'full':
                    out.append(Out(f'<!-- width: {value} -->', number))
                out.append(Out(line, number))
                changed = True
                i += 2
                continue
            out.append(Out(line, number))
            i += 1
            continue
        if i not in comment and stripped in ('[table]', '[tree]'):
            closer = stripped.replace('[', '[/')
            end = next((j for j in range(i + 1, len(lines)) if lines[j].strip() == closer), None)
            if end is not None:
                block = [(j + 1, lines[j]) for j in range(i + 1, end)]
                if out and out[-1].text.strip():
                    out.append(Out('', number))
                _table(block, out) if stripped == '[table]' else _tree(block, number, out)
                if end + 1 < len(lines) and lines[end + 1].strip():
                    out.append(Out('', end + 1))
                changed = True
                i = end + 1
                continue
        if i not in comment and not stripped.startswith('#') and _is_legacy(line):
            before = len(out)
            _convert_line(line, number, out)
            if len(out) > before:
                out[-1].spaced = line.endswith(' ')
            changed = True
        else:
            out.append(Out(line, number))
        i += 1
    if not changed:
        return text, list(range(1, len(lines) + 1)), False
    out = _tidy_lists(out)
    result = '\n'.join(line.text for line in out)
    return result, [line.source for line in out], result != '\n'.join(lines)
