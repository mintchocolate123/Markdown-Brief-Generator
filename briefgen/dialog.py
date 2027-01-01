"""開啟系統的選檔視窗：python -m briefgen.dialog file|folder <起始資料夾>，把選到的路徑印出來。

獨立成一個程序執行，因為 tkinter 只能在主執行緒使用。
"""

import sys


def main() -> int:
    kind, start = sys.argv[1:3]
    try:
        import tkinter
        from tkinter import filedialog
        root = tkinter.Tk()
    except Exception:   # 沒有 tkinter 或沒有螢幕
        return 3
    root.withdraw()
    root.attributes('-topmost', True)
    if kind == 'folder':
        chosen = filedialog.askdirectory(parent=root, initialdir=start, title='選擇放簡報的資料夾')
    else:
        chosen = filedialog.askopenfilename(parent=root, initialdir=start, title='開啟簡報',
                                            filetypes=[('Markdown 簡報', '*.md *.markdown'), ('所有檔案', '*.*')])
    root.destroy()
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stdout.write(str(chosen or ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
