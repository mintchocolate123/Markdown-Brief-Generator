"""Markdown → 投影片 HTML"""

from pathlib import Path

import pytest

from briefgen.page import DeckRenderer, render_page, theme_list

ROOT = Path(__file__).parent.parent
PNG = bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63fccfc0500f0004850180a5a2'
                    '9f8b0000000049454e44ae426082')


def deck(text, base=None):
    return DeckRenderer(text, base)


def body(text, base=None):
    """只有一頁內容時的 HTML（前面補一頁封面，避免第一頁的特殊規則）"""
    return deck('# 封面\n\n---\n\n# 標題\n\n' + text, base).slides()[1]


def messages(text, base=None):
    made = deck(text, base)
    made.slides()
    return [(w['line'], w['message']) for w in made.sorted_warnings()]


# --- 分頁與標題 ---

def test_slides_split_on_rule_outside_code():
    made = deck('# 一\n\n---\n\n# 二\n\n```\n---\n# 註解\n```\n')
    assert [s.title for s in made.deck.slides] == ['一', '二']


def test_front_matter_sets_theme_and_title():
    made = deck('---\ntheme: chalk\ntitle: "講義: 一"\n---\n# 封面\n')
    assert (made.theme, made.title, len(made.deck.slides)) == ('chalk', '講義: 一', 1)


def test_rule_at_top_without_settings_is_not_front_matter():
    assert [s.title for s in deck('---\n\n# 一\n\n---\n\n# 二\n').deck.slides] == ['一', '二']


def test_unknown_theme_falls_back_with_warning():
    made = deck('---\ntheme: nope\n---\n# a\n')
    assert made.theme == 'night' and '沒有 nope 這個風格' in made.sorted_warnings()[0]['message']


@pytest.mark.parametrize('text, layout', [
    ('# 章節', 'section'), ('> 一句話\n> — 某人', 'quote'), ('# 標題\n\n- a', 'default'),
    ('<!-- layout: center -->\n# 標題\n\n字', 'center'),
])
def test_layout_is_guessed(text, layout):
    assert f'layout-{layout}' in deck('# 封面\n\n---\n\n' + text).slides()[1]


def test_first_text_slide_is_cover():
    assert 'layout-cover' in deck('# 標題\n## 副標題\n\n講者').slides()[0]


# --- 文字 ---

@pytest.mark.parametrize('source, expected', [
    ('**粗**', '<strong>粗</strong>'), ('*斜*', '<em>斜</em>'), ('~~刪~~', '<s>刪</s>'), ('==標==', '<mark>標</mark>'),
    ('`**a**`', '<code>**a**</code>'), ('[字]{red}', 'c-red'), ('一行 {center}', 'ta-c'), ('2 * 3 * 4', '2 * 3 * 4'),
])
def test_inline(source, expected):
    assert expected in body(source)


@pytest.mark.parametrize('source', ['<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '[a](javascript:alert(1))',
                                    '[a](https://a.com/"onmouseover=alert(1))', '<b onclick=alert(1)>a</b>'])
def test_markdown_cannot_run_scripts(source):
    html = body(source)
    for bad in ('<script', '<img', 'href="javascript', '" onmouseover', '"onmouseover', '<b onclick'):
        assert bad not in html


# --- 清單、表格、程式碼、特殊區塊 ---

def test_star_list_appears_step_by_step_and_dash_list_does_not():
    assert body('* a\n* b').count('class="step"') == 2
    assert 'step' not in body('- a\n- b')


def test_short_name_list_becomes_cards_unless_plain():
    source = '- 分頁：三個減號\n- 標題：井字號'
    assert 'class="cards"' in body(source)
    assert 'class="cards"' not in body('<!-- plain -->\n' + source)


def test_table_alignment():
    assert '<td class="ta-r">' in body('| a | b |\n|---|--:|\n| 1 | 2 |')


def test_code_is_escaped_and_highlighted():
    html = body('```py\nif a < b: pass  # 註解\n```')
    assert 'class="k-kw"' in html and '&lt;' in html and 'class="k-com"' in html


def test_callout_and_quote():
    assert 'class="callout' in body('> [!重點] 記住')
    assert '<blockquote' in body('字\n\n> 引言')


def test_chart_draws_svg_and_falls_back_to_table():
    table = '| a | b |\n|---|---|\n| x | {} |'
    assert '<svg' in body('<!-- chart: bar -->\n' + table.format(3))
    assert '<table' in body('<!-- chart: bar -->\n' + table.format('沒有數字'))


@pytest.mark.parametrize('kind', ['bar', 'hbar', 'line', 'pie'])
def test_every_chart_kind(kind):
    assert 'NaN' not in body(f'<!-- chart: {kind} -->\n| a | b |\n|---|---|\n| x | 3 |\n| y | 5 |')


def test_blueprint_is_drawn_as_graph():
    nodes = ('Begin Object Class=/Script/BlueprintGraph.K2Node_CallFunction Name="N"\n'
             '   FunctionReference=(MemberName="PrintString")\n   NodePosX=0\n   NodePosY=0\nEnd Object')
    assert 'class="graph' in body(f'```BP\n{nodes}\n```')


# --- 圖片 ---

@pytest.fixture
def pictures(tmp_path):
    (tmp_path / 'images').mkdir()
    for name in ('貓.png', '狗.png'):
        (tmp_path / 'images' / name).write_bytes(PNG)
    return tmp_path


@pytest.mark.parametrize('source', ['![](貓.png)', '![](images/貓.png)', '![](貓)', '![[貓.png]]', '![說明|300](貓.png)'])
def test_image_is_found_and_embedded(pictures, source):
    assert 'src="data:image/png;base64,' in body(source, pictures)


def test_image_with_text_sits_side_by_side(pictures):
    assert 'class="cols"' in body('- 一\n- 二\n\n![](貓.png)', pictures)


def test_images_in_a_row_become_gallery(pictures):
    assert body('![](貓.png)\n\n![](狗.png)', pictures).count('<figure class="image">') == 2
    assert 'class="gallery"' in body('![](貓.png)\n![](狗.png)', pictures)


def test_missing_image_warns_with_line_number():
    assert messages('# a\n\n![](沒有.png)\n') == [(3, '找不到圖片：沒有.png')]


# --- 警告與整頁輸出 ---

def test_directive_typo_is_hinted():
    assert any('layout' in message for _, message in messages('<!-- layuot: cover -->\n# a\n'))


def test_example_has_no_warnings():
    path = ROOT / 'examples' / 'example.md'
    assert messages(path.read_text(encoding='utf-8'), path.parent) == []


def test_page_is_self_contained():
    html = render_page(deck('# a\n\n---\n\n<!-- note: </script><b> -->\n# b\n'))
    assert html.count('<section class="slide') == 2
    assert 'src="http' not in html and '<link' not in html and '{{' not in html
    assert '</script><b>' not in html   # 講稿不能提早結束 script


def test_every_theme_has_name_and_description():
    themes = theme_list()
    assert len(themes) == 12
    assert all(t['name'] and t['about'] and t['mode'] in ('light', 'dark') for t in themes)


def test_syntax_doc_samples_have_no_warnings():
    """說明文件裡的每段範例都要能用"""
    import re
    text = (ROOT / 'docs' / '語法.md').read_text(encoding='utf-8')
    samples = re.findall(r'^(`{3,})md\n(.*?)^\1$', text, re.S | re.M)
    assert len(samples) >= 7
    for _, sample in samples:
        found = [m for _, m in messages('# 標題\n\n' + sample if not sample.startswith('---') else sample) if '找不到圖片' not in m]
        assert found == []
