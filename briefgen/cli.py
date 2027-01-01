"""命令列介面。什麼都不加就開啟 Studio。"""

import argparse
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List, Optional

from briefgen import __version__, export, library, studio
from briefgen.convert import convert
from briefgen.export import ExportError, read_deck
from briefgen.page import DeckRenderer, render_page, theme_list


def _markdown(text: str) -> Path:
    path = Path(text)
    if path.suffix.lower() not in ('.md', '.markdown'):
        raise argparse.ArgumentTypeError(f'只接受 .md 檔案：{text}')
    if not path.is_file():
        raise argparse.ArgumentTypeError(f'找不到檔案：{text}')
    return path.resolve()


def _render(path: Path, theme: str = '') -> DeckRenderer:
    deck = DeckRenderer(read_deck(path), path.parent, path.stem)
    if theme:
        deck.theme = theme
    return deck


def _print_warnings(deck: DeckRenderer, path: Path) -> None:
    for warning in deck.sorted_warnings():
        print(f'[注意] {path.name}:{warning["line"]}：{warning["message"]}', file=sys.stderr)


def _build(args: argparse.Namespace) -> int:
    for path in args.input:
        deck = _render(path, args.theme)
        output = Path(args.output) if args.output else path.with_suffix(f'.{args.command}')
        (export.write_pdf if args.command == 'pdf' else export.write_html)(deck, output)
        _print_warnings(deck, path)
        print(f'[OK] {output}')
    return 0


def _convert(args: argparse.Namespace) -> int:
    for path in args.input:
        text, _, changed = convert(read_deck(path))
        if not changed:
            print(f'[OK] {path.name} 已經是新格式，沒有改動')
            continue
        backup = library.backup_path(path)
        backup.write_bytes(path.read_bytes())
        path.write_text(text, encoding='utf-8', newline='\n')
        print(f'[OK] 已轉換 {path.name}，原本的檔案留在 {backup.name}')
    return 0


def _watch(args: argparse.Namespace) -> int:
    """用自己的編輯器寫，瀏覽器跟著更新；不會產生任何檔案"""
    path: Path = args.input

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def do_GET(self) -> None:
            port = self.server.server_address[1]
            if self.headers.get('Host') not in (f'127.0.0.1:{port}', f'localhost:{port}'):
                self.send_error(403)
                return
            kind = 'text/html'
            if self.path.split('?')[0] == '/version':
                kind, body = 'application/json', f'{{"version": "{studio.file_stamp(path)}"}}'
            else:
                try:
                    deck = _render(path, args.theme)
                    body = render_page(deck, live='/version')
                    _print_warnings(deck, path)
                except (OSError, ExportError) as error:
                    print(f'[注意] {error}', file=sys.stderr)
                    body = '<meta charset="utf-8"><meta http-equiv="refresh" content="1">檔案暫時讀不到，等一下會自動重試'
            data = body.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', f'{kind}; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    server.daemon_threads = True
    url = f'http://127.0.0.1:{server.server_address[1]}/'
    print(f'即時預覽：{url}\n存檔後會自動更新，按 Ctrl+C 結束。', flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _themes(_args: argparse.Namespace) -> int:
    for theme in theme_list():
        print(f'{theme["id"]:<11}{theme["name"]}：{theme["about"]}')
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):   # 不受 Windows 主控台的編碼影響
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0].lower().endswith(('.md', '.markdown')):
        argv.insert(0, 'studio')   # 直接給檔案（或把檔案拖到 start.bat）就用 Studio 打開

    parser = argparse.ArgumentParser(prog='briefgen', description='用 Markdown 寫簡報')
    parser.add_argument('--version', action='version', version=__version__)
    commands = parser.add_subparsers(dest='command', required=True, metavar='指令')
    themes = [t['id'] for t in theme_list()]

    command = commands.add_parser('studio', help='開啟圖形介面（預設）')
    command.add_argument('input', nargs='?', type=_markdown, help='要打開的 .md')
    command.add_argument('--port', type=int, default=0)
    command.add_argument('--no-open', action='store_true', help='只啟動，不要開視窗')
    command.set_defaults(run=lambda a: studio.run(a.input, a.port, not a.no_open))

    for name, text in (('html', '匯出成一個 HTML 檔'), ('pdf', '匯出成 PDF（需要 Edge 或 Chrome）')):
        command = commands.add_parser(name, help=text)
        command.add_argument('input', nargs='+', type=_markdown, help='.md 檔案')
        command.add_argument('-o', '--output', help='輸出檔案（預設放在 .md 旁邊）')
        command.add_argument('-t', '--theme', choices=themes, help='改用這個風格', metavar='風格')
        command.set_defaults(run=_build)

    command = commands.add_parser('watch', help='邊寫邊看：存檔後瀏覽器自動更新')
    command.add_argument('input', type=_markdown, help='.md 檔案')
    command.add_argument('-t', '--theme', choices=themes, help='改用這個風格', metavar='風格')
    command.add_argument('--port', type=int, default=0)
    command.add_argument('--no-open', action='store_true', help='不要自動開啟瀏覽器')
    command.set_defaults(run=_watch)

    command = commands.add_parser('convert', help='把舊格式的 .md 換成標準 Markdown（會備份）')
    command.add_argument('input', nargs='+', type=_markdown, help='.md 檔案')
    command.set_defaults(run=_convert)
    commands.add_parser('themes', help='列出所有風格').set_defaults(run=_themes)

    args = parser.parse_args(argv)
    if getattr(args, 'output', None) and len(args.input) > 1:
        parser.error('一次轉多個檔案時不能用 -o')
    try:
        return args.run(args)
    except (ExportError, OSError) as error:
        print(f'[FAIL] {error}', file=sys.stderr)
        return 1
