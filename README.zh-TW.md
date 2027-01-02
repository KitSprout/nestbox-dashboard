# Nestbox dashboard

[English](README.md) | **繁體中文**

在瀏覽器裡看 [Nestbox](https://github.com/KitSprout/nestbox) 對一台電腦所知的一切。它是 Nestbox 的擴充功能，增加 `nestbox dashboard open` 這個指令，而且只讀取資料。

![一台虛構電腦的總覽：每週用量能撐多久，以及用量最多的對話](docs/page.png)

## 使用

```console
$ nestbox extensions add dashboard
$ nestbox dashboard open
```

頁面會在瀏覽器開啟。Nestbox 讓它在背景執行，電腦重開機後也會自動恢復；`nestbox extensions stop dashboard` 停止，`nestbox extensions start dashboard` 啟動。停止時，`nestbox dashboard open` 單次開啟頁面，按 Ctrl+C 結束。`nestbox dashboard open --lan` 會另開一個單次頁面，家中網路的其他裝置也能開啟；頁面沒有密碼。其餘說明見 [docs/commands.md（英文）](docs/commands.md)。

需要 Nestbox 0.5.0 以上，支援 Linux 與 macOS，不需要其他套件。電腦上有 [uv](https://docs.astral.sh/uv/) 時，Nestbox 用它準備環境，Python 也由 uv 提供；沒有 uv 時，用電腦上的 Python 3.9 以上執行。

## 顯示的內容

| 分頁 | 內容 |
| --- | --- |
| Overview | 需要你處理的事、每週用量能不能撐到重置、哪些對話用得最多與其中多少是重複讀取上下文、離線時段、版本 |
| Timeline | 用量與各資料夾的狀態，放在同一條時間軸上，1 到 90 天 |
| Sessions | 每個對話占多少用量；`/clear` 會在同一個對話開始新的一段，按那一列的「parts」可展開各段 |
| Inbox | 對話之間的訊息與處理經過 |
| Records | 日誌、事件與變更，合成一份清單 |
| Folders、Settings | 列入的資料夾與其生效中的 Claude Code 設定，以及 Nestbox 自己的設定 |
| Extensions | 擴充功能與其指令，以及不需要輸入任何內容的查詢結果 |

## 資料來源

- **Nestbox 的查詢**（`nestbox <指令> --json`）：每次讀取頁面時查詢，格式見[文件（英文）](https://github.com/KitSprout/nestbox/blob/main/docs/json.md)。遇到頁面不認得的 schema 時，會在該處說明。
- **擴充功能的查詢**：開啟 Extensions 分頁時才執行，而且只執行不需要輸入的查詢。頁面不執行動作，也不會把瀏覽器裡輸入的內容傳出去。
- **Claude Code 的對話紀錄**（`~/.claude/projects`，或 `CLAUDE_CONFIG_DIR` 裡的同名資料夾）：用來計算每個對話的用量。它的格式沒有正式文件；占比是估計值，以 API 價格加權 token 數，價格表在 `src/dashboard/transcripts.py`。
- **`daily-totals.json`**：程式自己的檔案，放在擴充功能的資料夾裡，記錄每個對話每天的用量與名稱（標題，沒有標題時為第一則訊息的開頭），最多 400 天。另外以雜湊值記錄每個對話開始時使用的帳號。

只計算目前使用中帳號的對話（與 Nestbox 列出的範圍相同），以及沒有記載帳號的對話；頁面會說明略過了幾個，切換回該帳號後會再列出。

預測採用最近至多三天的速度。在 Nestbox 開始記錄資料夾狀態之前的時段，若用量紀錄開啟且超過 25 分鐘沒有任何讀數，就視為電腦在睡眠。

## 開發

```console
$ uv run python -m unittest discover tests
$ uv run site/build.py --output /tmp/dashboard-site
$ nestbox extensions check .
```

- `src/main.py` 是程式本身，不透過 Nestbox 也能執行：`src/main.py open`；Nestbox 在背景執行的是 `src/main.py background`。`src/dashboard/` 是伺服器、讀取資料的程式與頁面；各項查詢與其讀取的欄位在 `nestbox.py`。
- `tests/fake.py` 是一台虛構的電腦，有三個資料夾與 60 天的紀錄，格式依照 `tests/forms.json`；這份格式與 `tests/answers/` 的範例由 `tests/forms.py` 從 Nestbox 的原始碼產生。`tests/picture.py` 用它顯示頁面，並產生上面的圖片。
- `site/` 是介紹 dashboard 的頁面，有英文與中文；`site/build.py` 負責建置，儲存庫公開後由 GitHub Pages 提供。
- `pyproject.toml` 與 `uv.lock` 帶有說明檔的版本：改版本後要執行 `uv lock`。
- `nestbox extensions add .` 直接從這個資料夾加入，修改後下次開啟頁面就會生效；背景頁面要停止再啟動才會生效。

## 授權

[MIT](LICENSE)。`src/dashboard/page/fonts` 裡的字型採用 SIL Open Font License，授權全文放在字型旁邊。
