"""把 Markdown 表格畫成圖表（SVG）：第一欄是分類，其餘每欄是一組數列。顏色由 CSS 變數決定。"""

import math
import re
from html import escape
from typing import List, Optional, Tuple

KINDS = ('bar', 'hbar', 'line', 'pie')
WIDE, NARROW, HEIGHT = 1100, 600, 430   # 放在分欄裡時畫窄一點，字才不會太小
MAX_SERIES = 8
MAX_SLICES = 6

NUMBER_RE = re.compile(r'-?\d[\d,]*(?:\.\d+)?|-?\.\d+')


def _number(text: str) -> Optional[float]:
    match = NUMBER_RE.search(text)
    return float(match.group().replace(',', '')) if match else None


def _format(value: float) -> str:
    return f'{value:,.0f}' if value == int(value) else f'{value:,.2f}'.rstrip('0').rstrip('.')


def text_width(text: str, size: float) -> float:
    """估計文字寬度：中日韓字元一個字寬，其他約 0.56 個字寬"""
    return sum(1.0 if ord(c) > 0x2e7f else 0.56 for c in text) * size


def _nice_step(span: float, count: int = 5) -> float:
    raw = span / count or 1
    power = 10 ** math.floor(math.log10(raw))
    return next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw * 0.999)


def _scale(values: List[float]) -> Tuple[float, float, List[float]]:
    low, high = min(0, *values), max(0, *values)
    if low == high:
        high = 1
    step = _nice_step(high - low)
    low, high = math.floor(low / step) * step, math.ceil(high / step - 1e-9) * step
    return low, high, [low + step * k for k in range(round((high - low) / step) + 1)]


def _label(x: float, y: float, text: str, cls: str = '', anchor: str = 'middle') -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" class="{cls}">{escape(text)}</text>'


def _legend(names: List[str]) -> str:
    keys = ''.join(f'<span><i style="background:var(--series-{k})"></i>{escape(n)}</span>' for k, n in enumerate(names, 1))
    return f'<div class="legend">{keys}</div>'


def _bar_path(x: float, y: float, w: float, h: float, side: str) -> str:
    """長條：靠近數值的那一端是圓角，基準線那一端是直角"""
    r = min(6, w / 2, h / 2) if side in 'tb' else min(6, h / 2, w / 2)
    if side == 't':
        return f'M{x:.1f} {y + h:.1f}V{y + r:.1f}q0-{r} {r}-{r}H{x + w - r:.1f}q{r} 0 {r} {r}V{y + h:.1f}Z'
    if side == 'b':
        return f'M{x:.1f} {y:.1f}V{y + h - r:.1f}q0 {r} {r} {r}H{x + w - r:.1f}q{r} 0 {r}-{r}V{y:.1f}Z'
    if side == 'r':
        return f'M{x:.1f} {y:.1f}H{x + w - r:.1f}q{r} 0 {r} {r}V{y + h - r:.1f}q0 {r}-{r} {r}H{x:.1f}Z'
    return f'M{x + w:.1f} {y:.1f}H{x + r:.1f}q-{r} 0-{r} {r}V{y + h - r:.1f}q0 {r} {r} {r}H{x + w:.1f}Z'


def render(kind: str, header: List[str], rows: List[List[str]], narrow: bool = False) -> Tuple[str, str]:
    """回傳 (HTML, 問題)；畫不出來時 HTML 是空字串，由呼叫端改畫表格"""
    if kind not in KINDS:
        return '', f'chart 只能是 {"、".join(KINDS)}（目前是 {kind}），先顯示成表格'
    rows = [row for row in rows if row]
    wide = NARROW if narrow else WIDE
    names = header[1:1 + MAX_SERIES]
    if not rows or not names:
        return '', 'chart 的表格至少要有一欄分類和一欄數字，先顯示成表格'
    labels = [row[0] for row in rows]
    texts = [[row[k] if k < len(row) else '' for k in range(1, len(names) + 1)] for row in rows]
    data = [[_number(cell) for cell in row] for row in texts]
    values = [v for row in data for v in row if v is not None]
    if not values:
        return '', 'chart 的表格裡找不到數字，先顯示成表格'

    if kind == 'pie':
        if any(v < 0 for v in values) or sum(row[0] or 0 for row in data) <= 0:
            return '', 'pie 的數字不能是負的或全部為零，先顯示成表格'
        svg = _pie(labels, [row[0] or 0 for row in data], [row[0] for row in texts], wide)
    elif kind == 'hbar':
        svg = _hbar(labels, names, data, texts, values, wide)
    else:
        svg = _xy(kind, labels, names, data, texts, values, wide)
    legend = _legend(names) if len(names) > 1 and kind != 'pie' else ''
    title = f'<div class="chart-title">{escape(names[0])}</div>' if len(names) == 1 and names[0] and kind != 'pie' else ''
    solo = ' solo' if len(names) == 1 and kind != 'pie' else ''   # 只有一組數列時用風格的主色
    return f'<figure class="chart{solo}">{title}{legend}{svg}</figure>', ''


def _svg(body: str, wide: int, height: float, name: str) -> str:
    return (f'<svg viewBox="0 0 {wide} {height:.0f}" role="img" aria-label="{escape(name)}" '
            f'xmlns="http://www.w3.org/2000/svg">{body}</svg>')


def _xy(kind, labels, names, data, texts, values, wide) -> str:
    low, high, ticks = _scale(values)
    left = max(text_width(_format(t), 20) for t in ticks) + 22
    top, bottom, right = 34, HEIGHT - 44, wide - 10
    y_of = lambda v: bottom - (v - low) / (high - low) * (bottom - top)
    out = ''.join(f'<path class="{"axis" if t == 0 else "grid"}" d="M{left:.1f} {y_of(t):.1f}H{right}"/>'
                  + _label(left - 12, y_of(t) + 7, _format(t), 'tick', 'end') for t in ticks)
    band = (right - left) / len(labels)
    every = max(1, math.ceil(max(text_width(l, 21) for l in labels) / max(band - 8, 1)))
    out += ''.join(_label(left + band * (k + .5), HEIGHT - 12, l, 'cat') for k, l in enumerate(labels) if k % every == 0)
    few = len(labels) * len(names) <= 16

    if kind == 'bar':
        width = min(64, (band * .72 - 2 * (len(names) - 1)) / len(names))
        for k, row in enumerate(data):
            x = left + band * (k + .5) - (width * len(names) + 2 * (len(names) - 1)) / 2
            for s, value in enumerate(row):
                if value is not None:
                    y0, y1 = y_of(0), y_of(value)
                    path = _bar_path(x, min(y0, y1), width, abs(y1 - y0), 't' if value >= 0 else 'b')
                    out += (f'<path class="mark" style="fill:var(--series-{s + 1})" d="{path}">'
                            f'<title>{escape(labels[k])} {escape(names[s])}：{escape(texts[k][s])}</title></path>')
                    if few:
                        out += _label(x + width / 2, y1 - 9 if value >= 0 else y1 + 24, texts[k][s], 'value')
                x += width + 2
    else:
        for s, name in enumerate(names):
            points = [(left + band * (k + .5), y_of(row[s]), k) for k, row in enumerate(data) if row[s] is not None]
            line = 'M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y, _ in points)
            if len(names) == 1 and points:
                out += (f'<path class="area" style="fill:var(--series-1)" '
                        f'd="{line}L{points[-1][0]:.1f} {y_of(0):.1f}L{points[0][0]:.1f} {y_of(0):.1f}Z"/>')
            out += f'<path class="line" style="stroke:var(--series-{s + 1})" d="{line}"/>'
            for x, y, k in points:
                out += (f'<circle class="dot" style="fill:var(--series-{s + 1})" cx="{x:.1f}" cy="{y:.1f}" r="6">'
                        f'<title>{escape(labels[k])} {escape(name)}：{escape(texts[k][s])}</title></circle>')
            if len(names) == 1 and few:
                out += ''.join(_label(x, y - 15, texts[k][s], 'value') for x, y, k in points)
    return _svg(out, wide, HEIGHT, '、'.join(names))


def _hbar(labels, names, data, texts, values, wide) -> str:
    low, high, _ = _scale(values)
    thick = 30 if len(names) == 1 else 22
    row_height = thick * len(names) + 2 * (len(names) - 1) + 22
    left = min(wide / 3, max(text_width(l, 21) for l in labels) + 18)
    right = wide - max(text_width(t, 20) for row in texts for t in row) - 24
    x_of = lambda v: left + (v - low) / (high - low) * (right - left)
    out = ''
    for k, row in enumerate(data):
        y = k * row_height + 8
        out += _label(left - 14, y + (row_height - 22) / 2 + 7, labels[k], 'cat', 'end')
        for s, value in enumerate(row):
            if value is not None:
                x0, x1 = x_of(0), x_of(value)
                path = _bar_path(min(x0, x1), y, abs(x1 - x0), thick, 'r' if value >= 0 else 'l')
                out += f'<path class="mark" style="fill:var(--series-{s + 1})" d="{path}"/>'
                out += _label(max(x0, x1) + 10, y + thick / 2 + 7, texts[k][s], 'value', 'start')
            y += thick + 2
    height = len(labels) * row_height
    out += f'<path class="axis" d="M{x_of(0):.1f} 0V{height}"/>'
    return _svg(out, wide, height, '、'.join(names))


def _pie(labels: List[str], values: List[float], texts: List[str], wide: int) -> str:
    if len(labels) > MAX_SLICES:   # 太多塊時把後面的併成「其他」
        rest = sum(values[MAX_SLICES - 1:])
        labels = labels[:MAX_SLICES - 1] + ['其他']
        values = values[:MAX_SLICES - 1] + [rest]
        texts = texts[:MAX_SLICES - 1] + [_format(rest)]
    total = sum(values)
    cy = HEIGHT / 2
    cx, outer, inner, key = (300, 195, 112, 600) if wide == WIDE else (136, 130, 74, 300)
    out, angle = '', -math.pi / 2
    for k, value in enumerate(values):
        span = value / total * 2 * math.pi
        if span <= 0:
            continue
        gap = 1.5 if value < total else 0
        a0, a1 = angle + gap / outer, angle + span - gap / outer
        b0, b1 = angle + gap / inner, angle + span - gap / inner
        angle += span
        if value == total:
            a1 = b1 = a0 + 2 * math.pi - 1e-4
        big = int(a1 - a0 > math.pi)
        point = lambda r, a: f'{cx + r * math.cos(a):.2f} {cy + r * math.sin(a):.2f}'
        out += (f'<path class="mark" style="fill:var(--series-{k + 1})" d="M{point(outer, a0)}A{outer} {outer} 0 {big} 1 '
                f'{point(outer, a1)}L{point(inner, b1)}A{inner} {inner} 0 {big} 0 {point(inner, b0)}Z"/>')
    y = cy - len(labels) * 48 / 2 + 24
    for k, label in enumerate(labels):
        out += f'<rect x="{key}" y="{y - 11:.1f}" width="20" height="20" rx="5" style="fill:var(--series-{k + 1})"/>'
        out += _label(key + 32, y + 7, label, 'cat', 'start')
        out += _label(min(key + 410, wide - 2), y + 7, f'{texts[k]}（{values[k] / total:.0%}）' if '%' not in texts[k] else texts[k], 'value', 'end')
        y += 48
    return _svg(out, wide, HEIGHT, '圓餅圖')
