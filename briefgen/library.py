"""簡報資料夾、最近開啟的檔案、檔名與圖片存放。設定存在 ~/.briefgen/config.json。

測試用的環境變數：BRIEFGEN_HOME（取代家目錄）、BRIEFGEN_DOCUMENTS（取代「文件」資料夾）。
"""

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional

from briefgen.page import IMAGE_TYPES

RECENT_LIMIT = 12
DECK_LIMIT = 60
INVALID_CHARS = '\\/:*?"<>|'
RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
BACKUP_MARK = '.舊格式'


def _home() -> Path:
    return Path(os.environ.get('BRIEFGEN_HOME') or Path.home())


def _windows_documents() -> Optional[Path]:
    """「文件」的實際位置（OneDrive 或使用者搬移過也正確）"""
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [('a', wintypes.DWORD), ('b', wintypes.WORD), ('c', wintypes.WORD), ('d', ctypes.c_ubyte * 8)]

    documents = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
    path = ctypes.c_wchar_p()
    result = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(documents), 0, None, ctypes.byref(path))
    try:
        return Path(path.value) if result == 0 and path.value else None
    finally:
        ctypes.windll.ole32.CoTaskMemFree(path)


def documents_dir() -> Path:
    if os.environ.get('BRIEFGEN_DOCUMENTS'):
        return Path(os.environ['BRIEFGEN_DOCUMENTS'])
    try:
        found = _windows_documents() if os.name == 'nt' else None
    except (OSError, AttributeError):
        found = None
    return found or _home() / 'Documents'


# --- 設定 ------------------------------------------------------------------

def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_config() -> Dict:
    """第一次使用時，沿用舊版啟動器記住的資料夾和最近檔案"""
    config = _read_json(_home() / '.briefgen' / 'config.json')
    if not config:
        old = _read_json(_home() / '.briefgen' / 'launcher.json')
        config = {'folder': old.get('brief_dir', ''), 'recent': old.get('recent', [])}
    return {'folder': str(config.get('folder') or ''), 'recent': [str(p) for p in config.get('recent') or []]}


def save_config(config: Dict) -> None:
    path = _home() / '.briefgen' / 'config.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')


def deck_folder() -> Path:
    """放簡報的資料夾：使用者選的 → 程式旁邊的 Brief → 文件/brief"""
    chosen = load_config()['folder']
    if chosen and Path(chosen).is_dir():
        return Path(chosen)
    beside = Path(__file__).resolve().parent.parent / 'Brief'
    if beside.is_dir() and not os.environ.get('BRIEFGEN_HOME'):
        return beside
    return documents_dir() / 'brief'


def set_folder(folder: Path) -> None:
    save_config({**load_config(), 'folder': str(folder)})


def add_recent(path: Path) -> None:
    config = load_config()
    config['recent'] = [str(path)] + [p for p in config['recent'] if Path(p) != path][:RECENT_LIMIT - 1]
    save_config(config)


def list_decks() -> List[Path]:
    """資料夾（含一層子資料夾）裡的簡報，加上最近開過的其他檔案；新的在前"""
    folder = deck_folder()
    found = [*folder.glob('*.md'), *folder.glob('*/*.md')] if folder.is_dir() else []
    found += [Path(p) for p in load_config()['recent']]
    unique = {os.path.normcase(p.resolve()): p for p in found
              if p.is_file() and BACKUP_MARK not in p.name and not p.name.endswith('.bak.md')}
    return sorted(unique.values(), key=lambda p: p.stat().st_mtime, reverse=True)[:DECK_LIMIT]


# --- 檔名 ------------------------------------------------------------------

def name_error(name: str) -> Optional[str]:
    """簡報名稱不能用時回傳原因（所有系統都用 Windows 的規則）"""
    if not name:
        return '請輸入簡報名稱'
    if any(c in INVALID_CHARS or ord(c) < 32 for c in name):
        return f'名稱不能包含 {" ".join(INVALID_CHARS)}'
    if name.endswith('.'):
        return '名稱的結尾不能是句點'
    if name.split('.')[0].upper() in RESERVED:
        return f'「{name}」是系統保留的名稱，請換一個'
    return None


def free_path(path: Path) -> Path:
    """檔名已經有人用時加上 -2、-3…"""
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f'{path.stem}-{number}{path.suffix}')
        number += 1
    return candidate


def write_text(path: Path, text: str, newline: str = '\n') -> None:
    """用指定的換行寫檔；Path.write_text 的 newline 要 Python 3.10 才有"""
    with path.open('w', encoding='utf-8', newline=newline) as file:
        file.write(text)


def backup_path(md: Path) -> Path:
    return free_path(md.with_name(f'{md.stem}{BACKUP_MARK}{md.suffix}'))


def store_image(md: Path, name: str, data: bytes) -> str:
    """把圖片存進 .md 旁邊的 images/，回傳寫在 Markdown 裡的路徑；內容相同的圖片不重複存"""
    suffix = Path(name).suffix.lower()
    if suffix not in IMAGE_TYPES:
        raise ValueError(f'不支援的圖片格式（可用：{"、".join(s[1:] for s in IMAGE_TYPES)}）')
    stem = Path(name).stem
    # 貼上的截圖都叫 image.png，改用簡報名稱編號
    stem = md.stem if stem.lower() in ('', 'image') else stem
    stem = re.sub(r'[\s\\/:*?"<>|()\[\]#%{}]+', '-', stem).strip('-.') or '圖片'
    folder = md.parent / 'images'
    folder.mkdir(exist_ok=True)
    for old in folder.glob(f'*{suffix}'):
        if old.stat().st_size == len(data) and old.read_bytes() == data:
            return f'images/{old.name}' if not re.search(r'[\s()]', old.name) else f'<images/{old.name}>'
    target = free_path(folder / f'{stem}{suffix}')
    target.write_bytes(data)
    return f'images/{target.name}'
