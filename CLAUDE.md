# CLAUDE.md

用 Markdown 寫簡報，輸出單一 HTML 檔。最重要的驗收標準：**使用者只打字、完全不調整，畫面就要好看**。

```bash
python -m briefgen                                  # 打開 Studio
pip install -e ".[dev]" && python -m playwright install chromium
python -m pytest                                    # 沒有 Chromium 時改用 Edge / Chrome
```

## 架構

資料流：`.md` → `convert.py`（舊語法換成 Markdown，附行號對照）→ `deck.py`（切頁、檔頭、指令）→ `blocks.py` + `inline.py`（HTML）→ `page.py`（版面、圖片、組成頁面）。

| 檔案 | 內容 |
|---|---|
| `highlight.py`、`chart.py`、`blueprint.py` | 程式碼上色、圖表、Unreal 節點圖 |
| `studio.py`、`library.py`、`dialog.py` | 本機伺服器與 API、簡報資料夾與設定、系統選檔視窗（獨立程序） |
| `export.py`、`cli.py` | HTML / PDF 匯出、命令列 |
| `web/slides.css`、`web/fit.js` | 投影片樣式與自動縮放，播放器和 Studio 共用 |
| `web/player.*`、`web/studio.*`、`web/editor.js` | 播放器、Studio 介面 |
| `themes/*.css` | 一個檔案一種風格，第一行註解是「名稱 \| light 或 dark \| 說明 \| 排序」 |

## 原則

- 語法往標準 Markdown 靠攏。簡報專用的東西寫成 `<!-- 指令 -->`，檔案在 GitHub、VS Code 裡要保持乾淨
- `.md` 是唯一的資料來源，Studio 的每個設定都要寫回 `.md`，不另外存狀態
- 不加執行期相依套件；輸出的 HTML 不能連到外部資源
- 投影片畫布固定 1280×720，由 `fit.js` 縮放。風格只改變數或覆寫，不能改變內容結構
- `studio.css` 的類別用 `s-`、`e-` 開頭，避免影響投影片；`slides.css` 的規則都放在 `.deck` 底下
- 漸層的透明端要寫同色的 `rgba(…, 0)`，寫 `transparent` 存成 PDF 時會有黑邊
- 絕不弄丟使用者的內容：存檔先寫暫存檔再取代，檔案被別人改過要先問，轉換舊格式要備份
- Studio 只監聽 127.0.0.1，網址含隨機 token 並檢查 Host；使用者輸入一律跳脫
- 測試用 `BRIEFGEN_HOME`、`BRIEFGEN_DOCUMENTS` 隔離，不能碰真正的使用者資料夾
- `Brief/` 是使用者自己的簡報，不提交、不修改
- 說明文件用繁體中文，不用 emoji。語法改了要同步更新 `docs/語法.md`

改了樣式後，用瀏覽器把 `examples/example.md` 的每種風格都看過一遍；測試只能抓到超出畫面，抓不到難看。
