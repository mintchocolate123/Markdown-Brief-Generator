"""區塊層級的 Markdown：把投影片內容轉成 HTML。"""

import re
from dataclasses import dataclass, field
from html import escape
from typing import Callable, Dict, List, Optional, Tuple

from briefgen import blueprint, chart, highlight
from briefgen.deck import FENCE_RE, Line
from briefgen.inline import Attrs, plain_text, render_inline, split_line_attrs, wiki_image

HEADING_RE = re.compile(r'^\s{0,3}(#{1,6})\s+(.*?)\s*#*$')
LIST_RE = re.compile(r'^(\s*)([-+*]|\d{1,4}[.)])\s+(.*)$')
TASK_RE = re.compile(r'^\[([ xX])\]\s+(.*)$')
QUOTE_RE = re.compile(r'^\s{0,3}>\s?(.*)$')
CALLOUT_RE = re.compile(r'^\[!([^\]\s]+)\]\s*(.*)$')
TABLE_RULE_RE = re.compile(r'^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$')
RULE_RE = re.compile(r'^\s*(?:\*\s*){3,}$|^\s*(?:_\s*){3,}$')
CITE_RE = re.compile(r'^\s*(?:—+|--+|－+)\s*(.+)$')
BOLD_LINE_RE = re.compile(r'<strong>(?:(?!</?strong>).)*</strong>')
ONLY_IMAGE_RE = re.compile(r'^!\[[^\]]*\]\([^)]*\)(?:\{[^}]*\})?$')
# 「標題：說明」或「**標題** 說明」，用在卡片、流程、時間軸
LEAD_RE = re.compile(r'^(\*\*.+?\*\*)[\s：:]*(.*)$|^([^：:`]{1,24})[：:](?!//)\s*(.+)$')

# 提示框類型 -> (樣式, 預設標題)；GitHub 的五種加上中文寫法
CALLOUTS = {
    'note': ('note', '說明'), 'tip': ('tip', '提示'), 'important': ('key', '重點'),
    'warning': ('warn', '注意'), 'caution': ('danger', '小心'),
    '說明': ('note', '說明'), '補充': ('note', '補充'), '提示': ('tip', '提示'), '技巧': ('tip', '技巧'),
    '重點': ('key', '重點'), '重要': ('key', '重要'), '注意': ('warn', '注意'), '警告': ('danger', '警告'),
    '小心': ('danger', '小心'), '練習': ('task', '練習'), '範例': ('note', '範例'), '作業': ('task', '作業'),
    'example': ('note', '範例'), 'exercise': ('task', '練習'),
}

WarnFunc = Callable[[int, str], None]


@dataclass
class Item:
    """清單項目：第一行文字、接續行，以及底下的其他內容（巢狀清單等）"""
    text: str
    number: int
    task: Optional[bool] = None
    lines: List[Line] = field(default_factory=list)


class BlockRenderer:
    def __init__(self, image: Callable[[str, int], Optional[str]], warn: WarnFunc):
        self._resolve_image = image   # (路徑或網址, 行號) -> 可用的 src，找不到時回傳 None
        self._warn = warn
        self._only_list = False       # 這一頁只有一份適合變成卡片的清單
        self._narrow = False          # 內容放在分欄裡
        self._line = 0                # 目前處理的行號，供警告使用

    # --- 進入點 ------------------------------------------------------------

    def render(self, lines: List[Line]) -> str:
        """一張投影片的內容；<!-- col --> 切成多欄，<!-- step --> 之後的內容按一下才出現"""
        columns: List[List[Line]] = [[]]
        for line in lines:
            if line.directive and line.directive[0] == 'col':
                columns.append([])
            else:
                columns[-1].append(line)
        if len(columns) == 1:
            columns = self._beside_image(lines) or columns
        if len(columns) == 1:
            self._only_list = self._is_only_list(lines)
            return self._render_steps(columns[0])
        # 第一欄之前沒有內容時，允許用 col 開頭
        if not any(line.text.strip() or line.directive for line in columns[0]):
            columns = columns[1:]
        self._narrow = len(columns) > 1
        cells = ''.join(f'<div class="col">{self._render_steps(column)}</div>' for column in columns)
        return f'<div class="cols" style="--cols:{len(columns)}">{cells}</div>'

    # --- 自動排版：沒有寫任何指令時也要好看 ---------------------------------

    @staticmethod
    def _beside_image(lines: List[Line]) -> Optional[List[List[Line]]]:
        """一張圖加上文字或清單時左右並排；圖在文字前面就放左邊"""
        if any(line.directive for line in lines):
            return None
        filled = [k for k, line in enumerate(lines) if line.text.strip()]
        images = [k for k in filled if ONLY_IMAGE_RE.match(wiki_image(lines[k].text).strip())]
        texts = [line.text for line in lines if line.text.strip()]
        if len(images) != 1 or len(filled) < 3 or any(FENCE_RE.match(t) or TABLE_RULE_RE.match(t) for t in texts):
            return None
        at = images[0]
        before, image, after = lines[:at], [lines[at]], lines[at + 1:]
        has = lambda part: any(line.text.strip() for line in part)
        if has(before) and has(after):
            return None
        return [image, after] if has(after) else [before, image]

    @staticmethod
    def _is_only_list(lines: List[Line]) -> bool:
        """整頁只有一份 2～4 項、每項都是「名稱：說明」的清單，適合自動變成卡片"""
        texts = [line.text for line in lines if line.text.strip()]
        items = [LIST_RE.match(text) for text in texts]
        return (2 <= len(texts) <= 4 and not any(line.directive for line in lines)
                and all(m and not m.group(1) and m.group(2) in '-+' and not TASK_RE.match(m.group(3)) and LEAD_RE.match(m.group(3))
                        and (LEAD_RE.match(m.group(3)).group(2) or LEAD_RE.match(m.group(3)).group(4)) for m in items))

    def _render_steps(self, lines: List[Line]) -> str:
        parts: List[List[Line]] = [[]]
        for line in lines:
            if line.directive and line.directive[0] == 'step':
                parts.append([])
            else:
                parts[-1].append(line)
        html = self.blocks(parts[0])
        for part in parts[1:]:
            html += f'<div class="step">{self.blocks(part)}</div>'
        return html

    def inline(self, text: str) -> str:
        return render_inline(text, self._image)

    # --- 區塊 --------------------------------------------------------------

    def blocks(self, lines: List[Line]) -> str:
        out: List[str] = []
        pending: Dict[str, str] = {}   # 還沒套用的裝飾指令
        pending_line = 0
        i = 0
        while i < len(lines):
            line = lines[i]
            self._line = line.number
            if line.directive:
                name, value = line.directive
                pending[name] = value
                pending_line = line.number
                i += 1
                continue
            if not line.text.strip():
                i += 1
                continue
            html, i = self._block(lines, i, pending)
            if pending:
                self._unused(pending, pending_line)
                pending = {}
            out.append(html)
        if pending:
            self._unused(pending, pending_line)
        return '\n'.join(out)

    def _unused(self, pending: Dict[str, str], number: int) -> None:
        needs = {'chart': '表格', 'width': '程式碼、表格或圖片'}
        for name in pending:
            self._warn(number, f'{name} 後面要接{needs.get(name, "清單")}，這個指令沒有作用')

    def _block(self, lines: List[Line], i: int, pending: Dict[str, str]) -> Tuple[str, int]:
        text = lines[i].text
        fence = FENCE_RE.match(text)
        if fence:
            end = self._fence_end(lines, i, fence.group(1))
            if end is not None:
                return self._code(lines[i + 1:end], fence.group(2).strip(), self._width(pending)), end + 1
        heading = HEADING_RE.match(text)
        if heading:
            content, attrs = split_line_attrs(heading.group(2))
            level = max(3, min(4, len(heading.group(1))))
            return f'<h{level}{(attrs or Attrs()).html()}>{self.inline(content)}</h{level}>', i + 1
        if RULE_RE.match(text):
            return '<hr>', i + 1
        if QUOTE_RE.match(text):
            return self._quote(lines, i)
        if LIST_RE.match(text):
            return self._list(lines, i, pending)
        if '|' in text and i + 1 < len(lines) and '|' in lines[i + 1].text and TABLE_RULE_RE.match(lines[i + 1].text):
            return self._table(lines, i, pending)
        return self._paragraph(lines, i, pending)

    @staticmethod
    def _width(pending: Dict[str, str]) -> str:
        """取用 <!-- width: 60% -->，回傳 style 屬性"""
        value = pending.pop('width', '')
        if re.fullmatch(r'\d+', value):
            value += 'px'
        return f' style="width:{value}"' if re.fullmatch(r'\d+(?:px|%)', value) else ''

    def _starts_block(self, lines: List[Line], i: int) -> bool:
        text = lines[i].text
        return bool(lines[i].directive or HEADING_RE.match(text) or FENCE_RE.match(text) or QUOTE_RE.match(text)
                    or LIST_RE.match(text) or RULE_RE.match(text)
                    or ('|' in text and i + 1 < len(lines) and '|' in lines[i + 1].text
                        and TABLE_RULE_RE.match(lines[i + 1].text)))

    # --- 段落與圖片 --------------------------------------------------------

    def _paragraph(self, lines: List[Line], i: int, pending: Dict[str, str]) -> Tuple[str, int]:
        """連續的行是同一段，換行照原樣保留；行尾有 {…} 的行自成一段"""
        groups: List[Tuple[Optional[Attrs], List[str]]] = []
        start = i
        while i < len(lines) and lines[i].text.strip() and (i == start or not self._starts_block(lines, i)):
            self._line = lines[i].number
            text = wiki_image(lines[i].text).strip()
            if ONLY_IMAGE_RE.match(text):
                pictures, i = self._images(lines, i)
                groups.append((None, [self._figures(pictures, self._width(pending))]))
                groups.append((None, []))
                continue
            else:
                text, attrs = split_line_attrs(text)
                if attrs or not groups or groups[-1][0]:
                    groups.append((attrs, []))
                groups[-1][1].append(self.inline(text))
            i += 1
        html = ''
        for attrs, parts in groups:
            if parts and parts[0].startswith(('<figure class="image"', '<div class="gallery"')):
                html += parts[0]
            elif parts:
                text = '<br>'.join(parts)
                tag = f'p{attrs.html() if attrs else ""}'
                if BOLD_LINE_RE.fullmatch(text):   # 整行粗體是小標題，分欄時要跟後面的內容在一起
                    tag = re.sub(r' class="', ' class="lead ', tag) if ' class="' in tag else tag + ' class="lead"'
                html += f'<{tag}>{text}</p>'
        return html, i

    def _images(self, lines: List[Line], i: int) -> Tuple[List[str], int]:
        """從第 i 行開始，連續的圖片（中間可以空行）"""
        found, end = [], i
        while i < len(lines) and not lines[i].directive:
            text = wiki_image(lines[i].text).strip()
            if ONLY_IMAGE_RE.match(text):
                self._line = lines[i].number
                found.append(self.inline(text))
                end = i + 1
            elif text:
                break
            i += 1
        return found, end

    @staticmethod
    def _figures(pictures: List[str], style: str) -> str:
        """一張圖置中；連續好幾張自動排成一列"""
        if len(pictures) == 1:
            return f'<figure class="image"{style}>{pictures[0]}</figure>'
        columns = 2 if len(pictures) == 4 else min(len(pictures), 3)
        rows = -(-len(pictures) // columns)
        cells = ''.join(f'<figure class="image">{picture}</figure>' for picture in pictures)
        return f'<div class="gallery" style="--cols:{columns};--rows:{rows}">{cells}</div>'

    def _image(self, url: str, alt: str, title: str, size: Dict[str, str]) -> str:
        # Obsidian 的寫法：![說明|400](圖.png)
        match = re.fullmatch(r'(.*)\|(\d+)(?:x(\d+))?', alt)
        if match:
            alt = match.group(1)
            size = {'width': match.group(2), **({'height': match.group(3)} if match.group(3) else {}), **size}
        src = self._resolve_image(url, self._line)
        if src is None:
            return f'<span class="missing">找不到圖片：{escape(url)}</span>'
        css = ';'.join(f'{key}:{value}{"" if value[-1] in "x%" else "px"}' for key, value in size.items())
        style = f' style="{css}"' if css else ''
        caption = f'<figcaption>{escape(title)}</figcaption>' if title else ''
        return f'<img src="{escape(src)}" alt="{escape(alt)}"{style}>{caption}'

    # --- 引言與提示框 ------------------------------------------------------

    def _quote(self, lines: List[Line], i: int) -> Tuple[str, int]:
        inner: List[Line] = []
        while i < len(lines) and not lines[i].directive:
            match = QUOTE_RE.match(lines[i].text)
            if not match:
                break
            inner.append(Line(lines[i].number, match.group(1)))
            i += 1
        callout = CALLOUT_RE.match(inner[0].text.strip())
        if callout:
            return self._callout(callout.group(1), callout.group(2), inner), i
        cite = CITE_RE.match(inner[-1].text) if len(inner) > 1 else None
        body = self.blocks(inner[:-1] if cite else inner)
        footer = f'<cite>{self.inline(cite.group(1))}</cite>' if cite else ''
        return f'<blockquote>{body}{footer}</blockquote>', i

    def _callout(self, kind: str, rest: str, inner: List[Line]) -> str:
        key = kind.lower()
        if key not in CALLOUTS:
            self._warn(inner[0].number, f'沒有 [!{kind}] 這種提示框，當作一般說明')
        style, label = CALLOUTS.get(key, ('note', kind))
        body = inner[1:]
        if rest and not any(line.text.strip() for line in body):
            body = [Line(inner[0].number, rest)]   # > [!重點] 直接寫在同一行
        elif rest:
            label = rest                           # 有內文時，同一行的文字是自訂標題
        return (f'<aside class="callout {style}"><div class="callout-label">{self.inline(label)}</div>'
                f'<div class="callout-body">{self.blocks(body)}</div></aside>')

    # --- 清單 --------------------------------------------------------------

    def _collect_list(self, lines: List[Line], i: int) -> Tuple[List[Item], re.Match, int]:
        """收集同一層的項目；縮排比項目符號深的行都屬於上一個項目"""
        first = LIST_RE.match(lines[i].text.expandtabs(4))
        base = len(first.group(1))
        ordered = first.group(2)[0].isdigit()
        items: List[Item] = []
        while i < len(lines):
            line = lines[i]
            text = line.text.expandtabs(4)
            if line.directive:
                # 縮排裡的裝飾指令不支援，遇到就結束清單
                break
            if not text.strip():
                j = i
                while j < len(lines) and not lines[j].directive and not lines[j].text.strip():
                    j += 1
                if j >= len(lines) or lines[j].directive:
                    break
                following = lines[j].text.expandtabs(4)
                indent = len(following) - len(following.lstrip())
                match = LIST_RE.match(following)
                if indent > base or (match and indent == base and match.group(2)[0].isdigit() == ordered):
                    if indent > base and items:
                        items[-1].lines.extend(lines[i:j])
                    i = j
                    continue
                break
            indent = len(text) - len(text.lstrip())
            match = LIST_RE.match(text)
            if match and indent <= base:
                if indent < base or match.group(2)[0].isdigit() != ordered:
                    break
                task = TASK_RE.match(match.group(3))
                items.append(Item(task.group(2) if task else match.group(3), line.number,
                                  None if not task else task.group(1) != ' '))
            elif indent > base and items:
                items[-1].lines.append(Line(line.number, text))
            else:
                break
            i += 1
        for item in items:
            indents = [len(l.text) - len(l.text.lstrip()) for l in item.lines if l.text.strip()]
            cut = min(indents, default=0)
            item.lines = [Line(l.number, l.text[cut:]) for l in item.lines]
        return items, first, i

    def _list(self, lines: List[Line], i: int, pending: Dict[str, str]) -> Tuple[str, int]:
        items, first, end = self._collect_list(lines, i)
        pending.pop('plain', None)    # <!-- plain --> 只是用來關掉自動卡片
        if self._only_list:
            pending.setdefault('cards', '')
        for name in ('tree', 'cards', 'flow', 'timeline'):
            if name in pending:
                value = pending.pop(name)
                if name == 'tree':
                    return f'<div class="tree shrink">{self._tree(items)}</div>', end
                return self._deco_list(name, items, value), end
        marker = first.group(2)
        ordered = marker[0].isdigit()
        # Marp 的慣例：* 與 1) 開頭的清單逐項出現
        step = ' class="step"' if marker == '*' or marker.endswith(')') else ''
        html = ''
        for item in items:
            self._line = item.number
            text, attrs = split_line_attrs(item.text)
            body = self.inline(text)
            nested = self.blocks(item.lines)
            if item.task is not None:
                mark = f'<span class="box{" done" if item.task else ""}"></span>'
                body = f'{mark}<span>{body}</span>'
            css = attrs.html() if attrs else ''
            task = ' class="task"' if item.task is not None else ''
            content = f'<div{css or task}>{body}</div>' if css or task else body
            html += f'<li{step}>{content}{nested}</li>'
        tag = 'ol' if ordered else 'ul'
        start = f' start="{int(marker[:-1])}"' if ordered and int(marker[:-1]) != 1 else ''
        return f'<{tag}{start}>{html}</{tag}>', end

    def _sub_items(self, item: Item) -> List[Item]:
        """項目底下的巢狀清單"""
        index = next((k for k, line in enumerate(item.lines) if LIST_RE.match(line.text)), None)
        return self._collect_list(item.lines, index)[0] if index is not None else []

    def _tree(self, items: List[Item]) -> str:
        html = ''
        for item in items:
            self._line = item.number
            text, attrs = split_line_attrs(item.text)
            children = self._sub_items(item)
            html += (f'<li><span{(attrs or Attrs()).html("node")}>{self.inline(text)}</span>'
                     f'{self._tree(children) if children else ""}</li>')
        return f'<ul>{html}</ul>'

    def _deco_list(self, name: str, items: List[Item], value: str) -> str:
        """卡片、流程、時間軸：同一種結構，樣子由 CSS 決定"""
        cells = ''
        for item in items:
            self._line = item.number
            text, attrs = split_line_attrs(item.text)
            lead = LEAD_RE.match(text)
            head, rest = text, ''
            if lead:
                head, rest = (lead.group(1), lead.group(2)) if lead.group(1) else (lead.group(3), lead.group(4))
            body = (f'<p>{self.inline(rest)}</p>' if rest else '') + self.blocks(item.lines)
            body = f'<div class="item-body">{body}</div>' if body else ''
            css = (attrs or Attrs()).html('item')
            cells += f'<div{css}><div class="item-head">{self.inline(head)}</div>{body}</div>'
        count = len(items)
        columns = int(value) if re.fullmatch('[1-6]', value) else (count if count <= 4 else 3 if count in (5, 6, 9) else 4)
        return f'<div class="{name}" style="--n:{count};--cols:{columns}">{cells}</div>'

    # --- 表格與圖表 --------------------------------------------------------

    @staticmethod
    def _split_row(text: str) -> List[str]:
        """以 | 切開，略過 \\| 與行內程式碼裡的 |"""
        text = text.strip()
        text = text[1:] if text.startswith('|') else text
        cells, current, in_code, i = [], '', False, 0
        while i < len(text):
            c = text[i]
            if c == '\\' and text[i + 1:i + 2] == '|':
                current += '|'
                i += 2
                continue
            if c == '`':
                in_code = not in_code
            if c == '|' and not in_code:
                cells.append(current.strip())
                current = ''
            else:
                current += c
            i += 1
        if current.strip():
            cells.append(current.strip())
        return cells

    def _table(self, lines: List[Line], i: int, pending: Dict[str, str]) -> Tuple[str, int]:
        header = self._split_row(lines[i].text)
        rule = self._split_row(lines[i + 1].text)
        aligns = ['c' if r.startswith(':') and r.endswith(':') else 'r' if r.endswith(':') else
                  'l' if r.startswith(':') else '' for r in rule]
        rows, numbers = [], []
        j = i + 2
        while j < len(lines) and '|' in lines[j].text and not lines[j].directive:
            rows.append(self._split_row(lines[j].text))
            numbers.append(lines[j].number)
            j += 1
        if 'chart' in pending:
            kind = pending.pop('chart') or 'bar'
            html, problem = chart.render(kind, [plain_text(c) for c in header],
                                         [[plain_text(c) for c in row] for row in rows], self._narrow)
            if html:
                return html, j
            self._warn(lines[i].number, problem)

        def cells(row: List[str], tag: str) -> str:
            html = ''
            for k in range(len(header)):
                text, attrs = split_line_attrs(row[k] if k < len(row) else '')
                align = f'ta-{aligns[k]}' if k < len(aligns) and aligns[k] else ''
                html += f'<{tag}{(attrs or Attrs()).html(align)}>{self.inline(text)}</{tag}>'
            return f'<tr>{html}</tr>'

        self._line = lines[i].number
        head = f'<thead>{cells(header, "th")}</thead>' if any(header) else ''
        body = ''
        for row, number in zip(rows, numbers):
            self._line = number
            body += cells(row, 'td')
        return f'<table{self._width(pending)}>{head}<tbody>{body}</tbody></table>', j

    # --- 程式碼 ------------------------------------------------------------

    @staticmethod
    def _fence_end(lines: List[Line], i: int, marker: str) -> Optional[int]:
        closer = re.compile(r'^\s*' + re.escape(marker[0]) + '{%d,}\\s*$' % len(marker))
        return next((j for j in range(i + 1, len(lines)) if closer.match(lines[j].text)), None)

    def _code(self, lines: List[Line], info: str, width: str) -> str:
        """``` 後面可以寫：語言 {要強調的行} 檔名，例如 ```py {2,4-5} main.py"""
        code = '\n'.join(line.text for line in lines)
        marked = re.search(r'\{([\d,\s-]+)\}', info)
        info = re.sub(r'\{[^}]*\}', ' ', info)
        lang, _, name = info.strip().partition(' ')
        lang = highlight.normalize(lang)
        if lang == 'bp' or (lang == 'text' and code.lstrip().startswith('Begin Object Class=')):
            graph = blueprint.render(code)
            if graph:
                return graph
            lang = 'text'
        hot = self._line_set(marked.group(1)) if marked else set()
        rows = ''.join(f'<span class="ln{" hot" if number in hot else ""}">{html}\n</span>'
                       for number, html in enumerate(highlight.highlight_lines(code, lang), 1))
        label = highlight.label(lang)
        head = (f'<span class="lang">{escape(name.strip() or label)}</span>'
                '<button class="copy" type="button">複製</button>')
        focus = ' focus' if hot else ''
        return (f'<figure class="code{focus}"{width}><figcaption>{head}</figcaption>'
                f'<pre><code>{rows}</code></pre></figure>')

    @staticmethod
    def _line_set(text: str) -> set:
        result = set()
        for part in text.replace(' ', '').split(','):
            first, _, last = part.partition('-')
            if first.isdigit():
                result.update(range(int(first), int(last if last.isdigit() else first) + 1))
        return result
