"""Studio 的本機伺服器：存取限制、儲存不會弄丟資料；以及命令列"""

import json
import urllib.error
import urllib.request

import pytest

from briefgen import cli, library
from tests.test_format import PNG


def call(server, name, data=None, url=None, host=None):
    body = data if isinstance(data, bytes) else json.dumps(data or {}).encode()
    request = urllib.request.Request((url or server.url) + name, body, {'Host': host} if host else {})
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        raw = error.read()
        return error.code, json.loads(raw) if raw[:1] == b'{' else raw


@pytest.fixture
def md(home):
    path = home / '講義.md'
    path.write_text('# 一\n\n---\n\n# 二\n', encoding='utf-8')
    return path


def opened(server, path):
    return call(server, 'api/open', {'path': str(path)})[1]


def test_requires_token_and_local_host(server, md):
    data = {'path': str(md)}
    wrong = server.url.replace(server.token, 'x' * 24)
    assert call(server, 'api/open', data, url=wrong)[0] == 403
    assert call(server, 'api/open', data, host='evil.example')[0] == 403
    assert call(server, 'api/open', data)[0] == 200


def test_only_opens_markdown_and_images(server, home):
    secret = home / 'secret.txt'
    secret.write_text('x')
    assert call(server, 'api/open', {'path': str(secret)})[0] == 400
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(f'{server.url}image?path={urllib.request.quote(str(secret))}')


def test_save_writes_text(server, md):
    data = opened(server, md)
    status, _ = call(server, 'api/save', {'path': str(md), 'text': '# 新\n', 'stamp': data['stamp']})
    assert status == 200 and md.read_text(encoding='utf-8') == '# 新\n'
    assert [p.name for p in md.parent.iterdir()] == ['講義.md']   # 沒有留下暫存檔


def test_save_refuses_when_file_changed_elsewhere(server, md):
    data = opened(server, md)
    md.write_text('# 別人改的，長度不同\n', encoding='utf-8')
    body = {'path': str(md), 'text': '# 我的\n', 'stamp': data['stamp']}
    assert call(server, 'api/save', body)[0] == 409
    assert '別人改的' in md.read_text(encoding='utf-8')
    assert call(server, 'api/save', {**body, 'force': True})[0] == 200


def test_save_keeps_windows_line_endings(server, md):
    md.write_bytes(b'# a\r\n\r\n- b\r\n')
    data = opened(server, md)
    assert data['text'] == '# a\n\n- b\n'
    call(server, 'api/save', {'path': str(md), 'text': data['text'] + '- c\n', 'stamp': data['stamp']})
    assert md.read_bytes() == b'# a\r\n\r\n- b\r\n- c\r\n'


def test_legacy_file_is_converted_in_memory_and_backed_up_on_save(server, md):
    md.write_text('<b>粗\n', encoding='utf-8')
    data = opened(server, md)
    assert data['text'].strip() == '**粗**' and data['legacy'] == '<b>粗\n'
    assert md.read_text(encoding='utf-8') == '<b>粗\n'   # 打開不會動到檔案
    call(server, 'api/save', {'path': str(md), 'text': data['text'], 'stamp': data['stamp'], 'backup': True})
    assert (md.parent / '講義.舊格式.md').read_text(encoding='utf-8') == '<b>粗\n'
    assert library.list_decks() == [md]


def test_not_utf8_is_reported_instead_of_garbled(server, md):
    md.write_bytes('# 中文'.encode('cp950'))
    status, data = call(server, 'api/open', {'path': str(md)})
    assert status == 500 and 'UTF-8' in data['error']


def test_render_returns_line_ranges(server, md):
    data = call(server, 'api/render', {'path': str(md), 'text': '---\ntheme: ink\n---\n# 一\n\n---\n\n# 二\n'})[1]
    assert data['ranges'] == [[4, 5], [7, 9]] and data['theme'] == 'ink' and len(data['slides']) == 2


def test_images_are_stored_once_with_safe_names(server, md):
    def put(name, data):
        return call(server, f'api/image?path={urllib.request.quote(str(md))}&name={urllib.request.quote(name)}', data)
    assert put('image.png', PNG)[1]['path'] == 'images/講義.png'
    assert put('image.png', PNG)[1]['path'] == 'images/講義.png'        # 內容相同
    assert put('image.png', PNG + b'1')[1]['path'] == 'images/講義-2.png'
    assert put('../我的 圖(1).png', PNG + b'2')[1]['path'] == 'images/我的-圖-1.png'
    assert put('a.exe', b'x')[0] == 500
    assert sorted(p.name for p in (md.parent / 'images').iterdir()) == ['我的-圖-1.png', '講義-2.png', '講義.png']


def test_new_deck_validates_name_and_never_overwrites(server, md):
    assert call(server, 'api/new', {'name': '講義'})[0] == 400
    assert call(server, 'api/new', {'name': 'a/b'})[0] == 400
    data = call(server, 'api/new', {'name': '第二堂', 'theme': 'chalk'})[1]
    assert 'theme: chalk' in data['text'] and '# 第二堂' in data['text']


def test_home_lists_decks(server, md):
    data = call(server, 'api/home')[1]
    assert [d['name'] for d in data['decks']] == ['講義'] and len(data['themes']) == 12


def test_old_launcher_settings_are_kept(home, tmp_path):
    other = tmp_path / '別的'
    other.mkdir()
    config = home.parent.parent / '.briefgen' / 'launcher.json'
    config.parent.mkdir()
    config.write_text(json.dumps({'brief_dir': str(other), 'recent': []}), encoding='utf-8')
    assert library.deck_folder() == other


# --- 命令列 ---

def test_cli_html(md, capsys):
    assert cli.main(['html', str(md), '-t', 'ink']) == 0
    assert 'data-theme="ink"' in md.with_suffix('.html').read_text(encoding='utf-8')


def test_cli_convert_keeps_backup(md):
    md.write_text('<b>粗\n', encoding='utf-8')
    assert cli.main(['convert', str(md)]) == 0
    assert md.read_text(encoding='utf-8').strip() == '**粗**'
    assert (md.parent / '講義.舊格式.md').read_text(encoding='utf-8') == '<b>粗\n'


@pytest.mark.parametrize('args', [['html', '沒有.md'], ['html', 'a.txt'], ['nope']])
def test_cli_rejects_bad_arguments(args):
    with pytest.raises(SystemExit) as error:
        cli.main(args)
    assert error.value.code == 2
