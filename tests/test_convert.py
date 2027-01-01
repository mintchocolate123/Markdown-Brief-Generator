"""v2、v3 的舊語法自動換成標準 Markdown"""

import pytest

from briefgen.convert import convert


def new(text):
    return convert(text)[0].strip()


@pytest.mark.parametrize('old, expected', [
    ('<b>粗體', '**粗體**'),
    ('<color=red>紅', '紅 {red}'),
    ('<color<red>>紅', '紅 {red}'),
    ('<pivot=c size=5>大', '大 {center size=5}'),
    ('<imp>重點', '> [!重點] 重點'),
    ('- <b>項目', '- **項目**'),
    ('前面\n<cont color=red>後面', '前面[後面]{red}'),
    ('- 外\n  - <color=red>內\n<cont color=gray>後面', '- 外\n  - [內]{red}[後面]{gray}'),
    ('[table]\n欄\n[c]位\n一\n[c]二\n[/table]', '| 欄 | 位 |\n|---|---|\n| 一 | 二 |'),
    ('<img=a.png,300,auto>', '![](a.png){width=300}'),
])
def test_old_syntax(old, expected):
    assert new(old) == expected


def test_converting_twice_changes_nothing():
    once, _, changed = convert('# 標題\n\n<ct>小標\n- 項目\n<tab=1>• 子項\n<imp>重點\n')
    assert changed and convert(once)[2] is False


@pytest.mark.parametrize('text', ['# 標題\n\n**粗** <br> `<b>`\n', '```html\n<b>粗體\n```\n', '| a |\n|---|\n| <b>x</b> |\n'])
def test_standard_markdown_is_left_alone(text):
    assert convert(text)[0] == text and convert(text)[2] is False


def test_line_map_points_to_original_lines():
    text, lines, _ = convert('# 標題\n[table]\n欄\n[c]位\n一\n[c]二\n[/table]\n最後')
    converted = text.split('\n')
    assert len(lines) == len(converted)
    assert lines[converted.index('最後')] == 8
