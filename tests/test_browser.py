"""在真的瀏覽器裡操作播放器和 Studio"""

import re
import shutil
import threading
from pathlib import Path
from urllib.parse import quote

import pytest

from briefgen import cli, export
from briefgen.page import DeckRenderer, render_page, theme_list
from tests.test_format import PNG, ROOT

EXAMPLE = ROOT / 'examples' / 'example.md'
DECK = '''# 封面
## 副標題

---

# 步驟

* 一
* 二

<!-- note: 這是講稿 -->

---

# 程式

```py
print("嗨")
```

---

# 最後
'''


# --- 播放器 ---

@pytest.fixture
def play(page, tmp_path):
    def open_deck(text=DECK, query=''):
        path = tmp_path / 'deck.html'
        path.write_text(render_page(DeckRenderer(text, tmp_path)), encoding='utf-8')
        page.goto(path.as_uri() + query)
        return page
    return open_deck


def active(page):
    return page.evaluate("[...document.querySelectorAll('#deck > .slide')].findIndex(s => s.classList.contains('active')) + 1")


def test_keys_walk_through_steps_and_slides(play):
    page = play()
    shown = lambda: page.locator('.active .step.shown').count()
    page.keyboard.press('ArrowRight')
    assert (active(page), shown()) == (2, 0)
    page.keyboard.press('ArrowRight')
    page.keyboard.press('Space')
    assert (active(page), shown()) == (2, 2)
    page.keyboard.press('PageDown')
    assert active(page) == 3
    page.keyboard.press('ArrowLeft')
    assert (active(page), shown()) == (2, 2)   # 往回翻時，內容是全部出現的
    page.keyboard.press('4')
    page.keyboard.press('Enter')
    assert active(page) == 4 and page.url.endswith('#4')


def test_overview_black_screen_and_theme(play):
    page = play()
    page.keyboard.press('o')
    page.locator('#deck > .slide').nth(2).click()
    assert active(page) == 3 and not page.evaluate("document.documentElement.classList.contains('overviewing')")
    page.keyboard.press('b')
    assert page.locator('#black').is_visible()
    page.keyboard.press('ArrowRight')   # 黑畫面時翻頁鍵只恢復畫面
    assert not page.locator('#black').is_visible() and active(page) == 3
    page.keyboard.press('t')
    page.click('[data-theme-id="chalk"]')
    assert page.get_attribute('#deck', 'data-theme') == 'chalk'


def test_pen_draws_and_clears(play):
    page = play()
    page.keyboard.press('d')
    page.mouse.move(300, 300)
    page.mouse.down()
    page.mouse.move(600, 400, steps=5)
    page.mouse.up()
    inked = "c => c.getContext('2d').getImageData(0, 0, c.width, c.height).data.some(v => v)"
    assert page.locator('.active .ink').evaluate(inked)
    page.keyboard.press('c')
    assert page.locator('.active .ink').count() == 0


def test_copy_button_copies_code(play):
    page = play(query='#3')
    page.click('.active .copy')
    page.wait_for_function("document.querySelector('.active .copy').textContent === '已複製'")
    assert page.evaluate('navigator.clipboard.readText()') == 'print("嗨")'


def test_presenter_window_stays_in_sync(page, server):
    server.shows['x'] = render_page(DeckRenderer(DECK))
    page.goto(server.url + 'play/x')
    with page.expect_popup() as popup:
        page.keyboard.press('p')
    desk = popup.value
    desk.wait_for_selector('.presenting .notes')
    desk.keyboard.press('ArrowRight')
    page.wait_for_function("location.hash === '#2'")
    assert desk.inner_text('#notes') == '這是講稿'
    desk.keyboard.press('ArrowRight')
    page.wait_for_function("document.querySelectorAll('.active .step.shown').length === 1")
    page.keyboard.press('End')
    desk.wait_for_function("document.getElementById('where').textContent.startsWith('4 / 4')")


def test_crowded_slide_fits_without_touching_anything(play):
    """不用手動調整：內容再多也不會被切掉"""
    page = play('# 封面\n\n---\n\n# 很多\n\n' + '\n'.join(f'- 第 {k} 點，這一行有一點長度' for k in range(18)), '#2')
    box = page.evaluate("""() => { const b = document.querySelector('.active .body');
        return [b.scrollHeight - b.clientHeight, b.scrollWidth - b.clientWidth, b.classList.contains('scrolls')]; }""")
    assert box[0] <= 1 and box[1] <= 1 and box[2] is False


@pytest.mark.parametrize('theme', [t['id'] for t in theme_list()])
def test_example_fits_in_every_theme(page, tmp_path, theme):
    deck = DeckRenderer(EXAMPLE.read_text(encoding='utf-8'), EXAMPLE.parent)
    deck.theme = theme
    path = tmp_path / 'deck.html'
    path.write_text(render_page(deck), encoding='utf-8')
    page.goto(path.as_uri() + '?print')
    problems = page.evaluate("""() => [...document.querySelectorAll('#deck > .slide')].flatMap((slide, k) => {
        const result = fitSlide(slide), frame = slide.getBoundingClientRect();
        const out = [...slide.querySelectorAll('.head, .fit > *')].some(el => {
            const r = el.getBoundingClientRect();
            return r.width && (r.left < frame.left || r.right > frame.right + 1 || r.top < frame.top || r.bottom > frame.bottom + 1);
        });
        return result.overflow || out ? [k + 1] : [];
    })""")
    assert problems == []


def test_pdf_has_one_page_per_slide(tmp_path, browser):
    if not export.find_browser():
        pytest.skip('沒有 Edge 或 Chrome')
    output = export.write_pdf(DeckRenderer(DECK), tmp_path / 'a.pdf')
    assert len(re.findall(rb'/Type\s*/Page\b', output.read_bytes())) == 4


def test_watch_reloads_on_save_and_stays_on_slide(page, tmp_path, monkeypatch, capsys):
    md = tmp_path / 'a.md'
    md.write_text(DECK, encoding='utf-8')
    made = []
    real = cli.ThreadingHTTPServer
    monkeypatch.setattr(cli, 'ThreadingHTTPServer', lambda *args: made.append(real(*args)) or made[-1])
    thread = threading.Thread(target=cli.main, args=(['watch', str(md), '--no-open'],), daemon=True)
    thread.start()
    while not made:
        thread.join(.05)
    page.goto(f'http://127.0.0.1:{made[0].server_address[1]}/#4')
    page.wait_for_timeout(900)   # 先讓頁面記住目前的版本
    md.write_text(DECK.replace('# 最後', '# 改過了'), encoding='utf-8')
    page.wait_for_function("document.querySelector('.active .title')?.textContent === '改過了'")
    assert active(page) == 4
    made[0].shutdown()


# --- Studio ---

@pytest.fixture
def edit(page, server, home):
    """用 Studio 打開一份簡報，回傳 (頁面, .md 路徑)"""
    def open_deck(text=DECK):
        md = home / '講義.md'
        md.write_text(text, encoding='utf-8')
        page.goto(f'{server.url}#{quote(str(md))}')
        page.wait_for_selector('.s-thumb')
        return page, md
    return open_deck


def test_studio_works_under_its_own_security_policy(browser, server, home):
    md = home / '範例.md'
    md.write_text('# 一\n\n- a\n- b\n\n![](a.png)\n', encoding='utf-8')
    (home / 'a.png').write_bytes(PNG)
    context = browser.new_context()
    page, problems = context.new_page(), []
    page.set_default_timeout(8000)
    page.on('console', lambda message: message.type == 'error' and problems.append(message.text))
    page.goto(f'{server.url}#{quote(str(md))}')
    page.wait_for_selector('#stage .cols img')
    page.click('#look')
    page.wait_for_selector('.s-pick .slide')
    context.close()
    assert problems == []


def value(page):
    return page.input_value('.e-text')


def put_cursor(page, text):
    page.evaluate("""text => { const a = editor.area, at = a.value.indexOf(text) + text.length; a.focus(); a.setSelectionRange(at, at); }""", text)


def titles(page):
    return page.locator('.s-thumb .title').all_text_contents()


def test_typing_updates_preview_and_saves(edit):
    page, md = edit()
    put_cursor(page, '# 最後')
    page.keyboard.type('一頁')
    page.wait_for_function("document.querySelector('#stage .title')?.textContent === '最後一頁'")
    assert page.inner_text('#where') == '4 / 4' and page.inner_text('#saved') == '還沒儲存'
    page.keyboard.press('Control+s')
    page.wait_for_function("document.getElementById('saved').textContent === '已儲存'")
    assert md.read_text(encoding='utf-8') == DECK.replace('# 最後', '# 最後一頁')


def test_painted_text_lines_up_with_textarea(edit):
    page, _ = edit(EXAMPLE.read_text(encoding='utf-8') + '\n' + '很長的一行文字 with English words ' * 12)
    assert page.evaluate("document.querySelector('.e-paint').textContent === editor.value.replaceAll('\\n', '')")
    heights = page.evaluate("""() => { const a = editor.area; a.style.height = '0'; const h = a.scrollHeight; a.style.height = '';
        return [h, editor.paint.offsetHeight]; }""")
    assert abs(heights[0] - heights[1]) <= 2


def test_choosing_theme_writes_front_matter(edit):
    page, _ = edit()
    page.click('#look')
    page.click('.s-pick[data-id="chalk"]')
    page.wait_for_function("document.getElementById('look-name').textContent === '黑板'")
    assert value(page).startswith('---\ntheme: chalk\n---\n# 封面')
    page.click('.s-pick[data-id="ink"]')
    page.wait_for_function("document.getElementById('look-name').textContent === '水墨'")
    assert value(page).startswith('---\ntheme: ink\n---\n# 封面')
    page.select_option('#transition', 'slide')
    assert 'transition: slide' in value(page)


def test_slides_can_be_moved_copied_and_deleted(edit):
    page, _ = edit('---\ntheme: ink\n---\n' + DECK)
    page.locator('.s-thumb').nth(3).drag_to(page.locator('.s-thumb').nth(1), target_position={'x': 60, 'y': 6})
    page.wait_for_function("document.querySelectorAll('.s-thumb .title')[1].textContent === '最後'")
    assert titles(page) == ['封面', '最後', '步驟', '程式']
    assert value(page).startswith('---\ntheme: ink\n---\n# 封面')
    page.locator('.s-item').nth(1).hover()
    page.locator('.s-more').nth(1).click()
    page.click('#menu >> text=刪除')
    page.wait_for_function("document.querySelectorAll('.s-thumb').length === 3")
    page.click('#toast >> text=復原')
    page.wait_for_function("document.querySelectorAll('.s-thumb').length === 4")
    assert titles(page) == ['封面', '最後', '步驟', '程式']


def test_add_slide_and_change_layout(edit):
    page, _ = edit()
    page.click('#add-slide')
    page.click('#menu >> text=章節')
    page.wait_for_function("document.querySelectorAll('.s-thumb').length === 5")
    assert titles(page)[1] == '章節名稱' and page.inner_text('#where') == '2 / 5'
    page.select_option('#layout', 'center')
    page.wait_for_selector('#stage .layout-center')
    page.select_option('#layout', '')
    page.wait_for_selector('#stage .layout-section')
    assert 'layout' not in value(page)


def test_paste_screenshot(edit):
    page, md = edit()
    put_cursor(page, '# 最後')
    page.evaluate("""bytes => { const data = new DataTransfer();
        data.items.add(new File([new Uint8Array(bytes)], 'image.png', {type: 'image/png'}));
        editor.area.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true, cancelable: true})); }""", list(PNG))
    page.wait_for_selector('#stage .image img')
    assert value(page).endswith('# 最後\n\n![](images/講義.png)\n')
    assert (md.parent / 'images' / '講義.png').read_bytes() == PNG
    assert page.evaluate("document.querySelector('#stage .image img').naturalWidth") == 1


def test_drop_and_pick_images(edit, tmp_path):
    page, md = edit()
    put_cursor(page, '# 最後')
    page.evaluate("""bytes => { const data = new DataTransfer();
        for (const name of ['甲.png', '乙.png']) data.items.add(new File([new Uint8Array([...bytes, name.charCodeAt(0) % 256])], name, {type: 'image/png'}));
        for (const type of ['dragover', 'drop']) document.querySelector('#stage').dispatchEvent(new DragEvent(type, {dataTransfer: data, bubbles: true, cancelable: true})); }""", list(PNG))
    page.wait_for_selector('#stage .gallery')
    assert '![](images/甲.png)\n![](images/乙.png)' in value(page) and not page.locator('#drop').is_visible()
    (tmp_path / '丙.png').write_bytes(PNG + b'3')
    page.set_input_files('#image-file', str(tmp_path / '丙.png'))
    page.wait_for_function("editor.value.includes('![](images/丙.png)')")


def test_paste_spreadsheet_and_blueprint(edit):
    page, _ = edit()
    paste = """([plain, html]) => { const data = new DataTransfer(); data.setData('text/plain', plain); if (html) data.setData('text/html', html);
        editor.area.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true, cancelable: true})); }"""
    put_cursor(page, '# 最後')
    page.evaluate(paste, ['月份\t數量\r\n一月\t3\r\n', '<table></table>'])
    assert '| 月份 | 數量 |\n|---|---|\n| 一月 | 3 |' in value(page)
    page.evaluate(paste, ['Begin Object Class=/Script/BlueprintGraph.K2Node_Knot Name="K"\nEnd Object', ''])
    assert '```BP\nBegin Object' in value(page)


def test_enter_continues_list_and_ends_on_empty_item(edit):
    page, _ = edit('# 一\n\n1. 甲')
    put_cursor(page, '甲')
    page.keyboard.press('Enter')
    page.keyboard.type('乙')
    page.keyboard.press('Enter')
    page.keyboard.press('Enter')
    page.keyboard.type('結束')
    assert value(page) == '# 一\n\n1. 甲\n2. 乙\n結束'


def test_wrap_and_undo(edit):
    page, _ = edit('# 一\n\n重要')
    page.evaluate("editor.area.focus(); editor.area.setSelectionRange(5, 7)")
    page.keyboard.press('Control+b')
    assert value(page) == '# 一\n\n**重要**'
    page.keyboard.press('Control+b')
    assert value(page) == '# 一\n\n重要'
    page.keyboard.press('Control+z')
    assert value(page) == '# 一\n\n**重要**'


def test_edits_from_another_editor_show_up(edit):
    page, md = edit()
    md.write_text(DECK.replace('# 最後', '# 外面改的'), encoding='utf-8')
    page.wait_for_function("editor.value.includes('外面改的')")
    assert page.inner_text('#saved') == '已儲存'


def test_conflict_asks_before_overwriting(edit):
    page, md = edit()
    put_cursor(page, '# 最後')
    page.keyboard.type('（我的）')
    md.write_text('# 別人的版本\n', encoding='utf-8')
    page.wait_for_selector('#banner:not([hidden])')
    page.keyboard.press('Control+s')
    page.wait_for_timeout(300)
    assert md.read_text(encoding='utf-8') == '# 別人的版本\n'
    page.click('#banner >> text=用這裡的內容蓋過去')
    page.wait_for_function("document.getElementById('saved').textContent === '已儲存'")
    assert '（我的）' in md.read_text(encoding='utf-8')


def test_unsaved_draft_can_be_recovered(edit):
    page, md = edit()
    put_cursor(page, '# 最後')
    page.keyboard.type('草稿')
    page.wait_for_function("document.querySelector('#stage .title')?.textContent === '最後草稿'")
    page.on('dialog', lambda dialog: dialog.accept())
    page.reload()
    page.click('#banner >> text=復原那些修改')
    assert '# 最後草稿' in value(page)


def test_legacy_deck_is_offered_as_markdown(edit):
    page, md = edit('# 一\n\n<b>粗體\n')
    assert '**粗體**' in value(page) and '舊格式' in page.inner_text('#banner')
    page.keyboard.press('Control+s')
    page.wait_for_function("document.getElementById('saved').textContent === '已儲存'")
    assert (md.parent / '講義.舊格式.md').is_file() and '**粗體**' in md.read_text(encoding='utf-8')


def test_play_opens_current_slide_with_unsaved_text(edit):
    page, _ = edit()
    put_cursor(page, '# 最後')
    page.keyboard.type('！')
    with page.expect_popup() as popup:
        page.click('#play')
    popup.value.wait_for_function("document.querySelector('.active .title')?.textContent === '最後！'")


def test_export_html(edit):
    page, md = edit()
    page.click('#export')
    page.click('#menu >> text=網頁檔')
    page.wait_for_selector('#toast:not([hidden])')
    assert md.with_suffix('.html').is_file()


def test_create_deck_from_home(page, server, home):
    shutil.copy(EXAMPLE, home / '範例.md')
    page.goto(server.url)
    page.wait_for_selector('.s-open')
    assert page.locator('.s-open').count() == 1
    page.click('#new-deck')
    page.fill('#new-name', '範例')
    page.click('#new-form >> text=建立')
    page.wait_for_function("document.getElementById('new-error').textContent.includes('已經有')")
    page.fill('#new-name', '第二堂')
    page.click('#new-gallery [data-id="comic"]')
    page.click('#new-form >> text=建立')
    page.wait_for_selector('.s-thumb')
    assert 'theme: comic' in value(page) and (home / '第二堂.md').is_file()
    page.click('#go-home')
    page.wait_for_function("document.querySelectorAll('.s-open').length === 2")


def test_too_long_slide_is_reported(edit):
    page, _ = edit('# 一\n\n---\n\n# 太長\n\n' + '\n\n'.join('很長的段落' * 30 for _ in range(16)))
    page.wait_for_selector('#problems >> text=第 2 頁內容太多')
