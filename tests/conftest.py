import os
import threading

import pytest

from briefgen import studio


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """設定檔和「文件」都換成暫存資料夾，測試不會碰到真正的使用者檔案"""
    folder = tmp_path / 'home'
    (folder / 'docs' / 'brief').mkdir(parents=True)
    monkeypatch.setenv('BRIEFGEN_HOME', str(folder))
    monkeypatch.setenv('BRIEFGEN_DOCUMENTS', str(folder / 'docs'))
    return folder / 'docs' / 'brief'


@pytest.fixture
def server():
    server = studio.Studio(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture(scope='session')
def browser():
    """Playwright 的 Chromium，沒有安裝時用電腦裡的 Edge 或 Chrome"""
    required = os.environ.get('BRIEFGEN_REQUIRE_BROWSER') == '1'
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        if required:
            raise
        pytest.skip('沒有安裝 playwright')
    with sync_playwright() as playwright:
        for channel in (None, 'msedge', 'chrome'):
            try:
                found = playwright.chromium.launch(channel=channel)
                break
            except Error:
                continue
        else:
            assert not required, '找不到可以測試的瀏覽器'
            pytest.skip('找不到可以測試的瀏覽器')
        yield found
        found.close()


@pytest.fixture
def page(browser):
    """測試結束時檢查頁面沒有出現 JavaScript 錯誤"""
    # Playwright 的 wait_for_function 要用 eval，會被 Studio 的安全政策擋下；政策本身另外有測試
    context = browser.new_context(viewport={'width': 1280, 'height': 720}, bypass_csp=True)
    context.grant_permissions(['clipboard-read', 'clipboard-write'])
    page = context.new_page()
    page.set_default_timeout(8000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    yield page
    context.close()
    assert not errors
