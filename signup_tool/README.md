# Google 表單批次報名工具

一支讓你**事前填好所有報名者資料、連結一開就秒速批次送出**的小程式。
專為「連結只開幾分鐘、每週換新連結」的報名情境設計。

- 程式會**自動偵測當週連結的欄位**（即使每週 `entry.xxx` 代碼都變，只要題目文字一樣就能用）。
- **只用 Python 內建套件**，不用安裝任何東西。電腦有 Python 3 就能跑。

## 使用流程（每週重複）

### 步驟 1：連結一開，先讀欄位並產生 CSV 範本

```bash
python3 gform_signup.py inspect "https://forms.gle/本週連結"
```

這會印出表單所有要填的欄位，並產生 `people_template.csv`。

> 第一次用時建議先做這步，看看欄位長怎樣。之後若每週欄位都一樣，CSV 可重複用。

### 步驟 2：填資料

把 `people_template.csv` 改名成 `people.csv`，用 Excel / 試算表打開，
**每位報名者填成一列**（第一列是欄位標題，不要動）。

- 可複選/核取方塊的欄位要填多個值時，用 `|` 分隔，例如：`披薩|可樂`
- 日期欄位填 `YYYY-MM-DD`，時間填 `HH:MM`
- 整列空白會自動略過

### 步驟 3：連結還開著時，批次送出

先用 `--dry-run` 確認資料組得對（不會真的送出）：

```bash
python3 gform_signup.py submit "https://forms.gle/本週連結" --csv people.csv --dry-run
```

沒問題就正式送：

```bash
python3 gform_signup.py submit "https://forms.gle/本週連結" --csv people.csv
```

程式會逐筆送出並顯示每筆 ✓成功 / ✗失敗，最後給總數。

## 進階：自己建一個「測試表單」+ 後台檢查

不想拿正式報名表來試（怕送錯、或連結只開幾分鐘）？
可以建一個**欄位一模一樣的測試表單**，回覆連到一張 Google 試算表當「後台」，
這樣用本工具送進去後，打開試算表就能逐欄檢查內容對不對。

用的是 Google Apps Script，**不用申請任何 API 金鑰**：

1. 連結一開時，先跑 inspect（它會多產生一個 `test_form_fields.js`）：
   ```bash
   python3 gform_signup.py inspect "https://forms.gle/本週連結"
   ```
2. 打開 <https://script.google.com> → 新增專案，把 `make_test_form.gs` 整段貼進去。
3. 用 `test_form_fields.js` 的內容，**取代** `make_test_form.gs` 裡的 `var FIELDS = [...]` 那一段。
4. 上方選 `createTestForm` → 執行（第一次會要授權，按允許）。
5. 看「執行紀錄 (Logs)」，會印出：
   - **測試表單填寫網址** ← 拿這個網址給本工具的 `submit` 用
   - **後台試算表網址** ← 打開它檢查送進來的每一欄
6. 對著測試表單批次送，再開試算表核對：
   ```bash
   python3 gform_signup.py submit "測試表單填寫網址" --csv people.csv
   ```

確認資料都正確後，正式報名時再把網址換成當週真正的報名連結即可。

## 小提醒

- 連結只開幾分鐘，建議**步驟 1、2 事前做好**，連結一開直接跑步驟 3。
- 如果某週表單「題目文字」改了，CSV 欄位標題也要跟著改（程式會提示對不上的欄位）。
- 送完到表單的「回覆」或你的試算表確認筆數。
- 支援題型：簡答、段落、單選、下拉、可複選、日期、時間。
  方格(grid)、檔案上傳等特殊題型未必支援。

## 它怎麼運作（簡述）

Google 公開表單的送出，其實就是對 `.../formResponse` 送一個 POST，
參數是 `entry.欄位代碼=值`。程式會：
1. 解析連結，抓表單 HTML 裡的 `FB_PUBLIC_LOAD_DATA_`（含所有題目與代碼）
2. 把你 CSV 的欄位標題對應到表單的 `entry.xxx`
3. 逐筆 POST 出去
