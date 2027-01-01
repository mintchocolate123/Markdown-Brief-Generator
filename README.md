# briefgen：用 Markdown 寫簡報

專心打字，排版交給程式。同一份 `.md` 可以套十二種風格，不用調位置和大小；輸出是單一 HTML 檔，用瀏覽器就能播放，也能存成 PDF。

![十二種風格](docs/images/themes.png)

## 開始使用

需要 Python 3.9 以上，不用安裝其他套件。

雙擊 `start.bat`，會打開編輯畫面 Studio。把 `.md` 檔拖到 `start.bat` 上，就直接打開那一份。

![Studio](docs/images/studio.png)

- 左邊是縮圖，可以拖曳換順序；中間寫 Markdown；右邊立刻看到結果
- 按「風格」挑選外觀，每個風格都用你自己的內容預覽
- 圖片直接按 Ctrl+V 貼上，或拖進視窗，會自動存進 `.md` 旁邊的 `images` 資料夾
- 試算表的儲存格貼上後變成表格，Unreal 的藍圖節點貼上後變成節點圖
- 也可以繼續用自己的編輯器，存檔後 Studio 會自動跟上

## 怎麼寫

```markdown
---
theme: mint
---
# 第一份簡報
## 副標題

---

# 第二頁

- 一行三個減號就是換頁
- **粗體**、`程式碼`、表格都是標準 Markdown

![](截圖.png)
```

全部的寫法在[語法](docs/語法.md)，[範例簡報](examples/example.md)可以直接打開來看。

## 命令列

想在任何資料夾使用 `briefgen` 指令，先在這個資料夾執行一次 `pip install -e .`。

```bash
briefgen                      # 打開 Studio
briefgen 講義.md              # 用 Studio 打開這份簡報
briefgen watch 講義.md        # 用自己的編輯器寫，存檔後瀏覽器自動更新
briefgen html 講義.md         # 匯出 講義.html（加 -t chalk 可以換風格）
briefgen pdf 講義.md          # 匯出 講義.pdf，需要電腦裡有 Edge 或 Chrome
briefgen convert 講義.md      # 把舊格式換成標準 Markdown，會留下備份
briefgen themes               # 列出所有風格
```

## 播放

| 按鍵 | 功能 |
|---|---|
| → ← 空白 | 下一步、上一步（翻頁器也可以用） |
| P | 講者模式：講稿、下一頁、計時 |
| O | 總覽所有投影片 |
| D、C | 畫筆、清除筆跡 |
| L | 雷射筆 |
| T | 臨時換風格 |
| B | 黑畫面 |
| F | 全螢幕 |
| 數字 Enter | 跳到那一頁 |

圖片和節點圖點一下可以放大。按 `?` 會列出全部按鍵。

## 舊的簡報

v2、v3 的寫法（`<b>`、`<color=red>`、`[table]`…）仍然可以直接播放。用 Studio 打開時會換成標準 Markdown，按下儲存前不會動到原本的檔案，儲存時另外留一份備份。

[更新紀錄](CHANGELOG.md)・授權：[MIT](LICENSE)
