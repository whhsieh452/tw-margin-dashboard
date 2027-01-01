# 台股融資餘額・維持率與法人轉折儀表板 (`tw-margin-dashboard`)

互動式台股籌碼監控儀表板，部署於 **GitHub Pages** 提供固定網址，並透過 **GitHub Actions** 於台灣時間每週一至週五 **21:30** 自動抓取臺灣證券交易所（TWSE）與櫃買中心（TPEx）最新盤後數據並更新網頁。

## 檔案結構

- `index.html`：儀表板主頁面（含 90 日滾動數據、圖表、量化訊號、整戶健檢與壓力測試）。
- `data/margin_data.json`：近 90 個交易日籌碼資料檔。
- `scripts/update_data.py`：純 Python 標準函式庫撰寫的自動更新腳本（免額外安裝套件）。
- `.github/workflows/daily_update.yml`：GitHub Actions 每日定時排程與自動部署設定。

## 手動測試更新

1. 進入 Repository 的 **Actions** 分頁。
2. 點選左側 **Daily TWSE Margin Dashboard Update**。
3. 點擊右上角 **Run workflow** 即可立即執行一次更新。

## 說明

- 證交所官方每日公布「融資／融券餘額」與「三大法人買賣超」，但**大盤融資維持率（含／不含 ETF）**並非直接由 `MI_MARGN` 提供；腳本會自動依前一日維持率基準與當日指數漲跌幅估算並標記為 `推估`。若需校正為券商／玩股網官方定案數值，可於網頁右上角點選「**快速更新**」覆蓋，或直接更新 `data/margin_data.json`。
