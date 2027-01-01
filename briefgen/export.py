"""匯出：單一 HTML 檔，或用電腦裡的 Edge / Chrome 存成 PDF。"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

from briefgen.page import DeckRenderer, render_page


class ExportError(Exception):
    """匯出失敗，訊息可以直接給使用者看"""


def read_deck(path: Path) -> str:
    try:
        return path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        raise ExportError(f'{path.name} 不是 UTF-8 編碼，請用編輯器另存成 UTF-8')


def write_html(deck: DeckRenderer, output: Path) -> Path:
    output.write_text(render_page(deck), encoding='utf-8')
    return output


def find_browser() -> Optional[str]:
    """Edge、Chrome 或 Chromium 的執行檔"""
    if os.environ.get('BRIEFGEN_BROWSER'):
        return os.environ['BRIEFGEN_BROWSER']
    for name in ('msedge', 'google-chrome', 'chrome', 'chromium', 'chromium-browser', 'microsoft-edge'):
        if shutil.which(name):
            return shutil.which(name)
    if os.name == 'nt':
        roots = [os.environ.get(k) for k in ('ProgramFiles(x86)', 'ProgramFiles', 'LocalAppData')]
        parts = ['Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe']
    elif sys.platform == 'darwin':
        roots = ['/Applications']
        parts = ['Google Chrome.app/Contents/MacOS/Google Chrome', 'Microsoft Edge.app/Contents/MacOS/Microsoft Edge']
    else:
        return None
    for part in parts:
        for root in roots:
            if root and (Path(root) / part).is_file():
                return str(Path(root) / part)
    return None


def write_pdf(deck: DeckRenderer, output: Path) -> Path:
    browser = find_browser()
    if not browser:
        raise ExportError('存成 PDF 需要 Edge 或 Chrome，這台電腦找不到。可以先匯出 HTML，再用瀏覽器按 Ctrl+P 存成 PDF')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory() as temp:
        page, made = Path(temp) / 'deck.html', Path(temp) / 'deck.pdf'
        page.write_text(render_page(deck), encoding='utf-8')
        command = [browser, '--headless=new', '--disable-gpu', '--no-first-run', '--no-pdf-header-footer',
                   '--virtual-time-budget=4000', f'--user-data-dir={Path(temp) / "profile"}',
                   f'--print-to-pdf={made}', page.as_uri() + '?print']
        try:
            subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ExportError(f'瀏覽器沒有完成 PDF：{error}')
        if not made.is_file() or not made.stat().st_size:
            raise ExportError('瀏覽器沒有產生 PDF。可以先匯出 HTML，再用瀏覽器按 Ctrl+P 存成 PDF')
        try:
            shutil.copyfile(made, output)
        except PermissionError:
            raise ExportError(f'無法寫入 {output.name}，可能正被其他程式開著，關掉後再試一次')
    return output


def reveal(path: Path) -> None:
    """在檔案總管裡顯示檔案"""
    if os.name == 'nt':
        subprocess.Popen(f'explorer /select,"{path}"')
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', '-R', str(path)])
    else:
        subprocess.Popen(['xdg-open', str(path.parent)])
