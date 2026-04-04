# 對話紀錄：交易控制系統建構過程

**日期**: 2026-04-04  
**分支**: `claude/trading-order-control-2KTUW`

---

## 起因

使用者分享了一則推文 ([tradesdontlie](https://x.com/tradesdontlie/status/2039080409581891890))，提到 [tradingview-mcp](https://github.com/tradesdontlie/tradingview-mcp) 這個工具可以讓 Claude Code 連接 TradingView Desktop 進行圖表分析和工作流程自動化。

使用者提出：**「好像可以讓你去控制下單跟盯盤欸」**

---

## 需求釐清

### 使用者想做什麼？
- 結合 **Polymarket 預測市場賠率變動** 與 **美股盤勢** 來做交易決策
- 不只是盯盤，還要能 **自動/半自動下單**

### 使用者的券商
- **Charles Schwab** (CS)
- **Interactive Brokers** (IB)
- **Firstrade** (FT)

### 技術決策
- **IB** 被選為主要下單管道（`ib_async` 套件，最成熟的程式交易 API）
- **Firstrade** 無公開 API，不納入
- **Charles Schwab** 有 API（`schwab-trader`），留作備選

---

## 研究發現

### tradingview-mcp
- 透過 Chrome DevTools Protocol 連接 TradingView Desktop
- 提供 78 個 MCP 工具：報價、K 線、指標、截圖、串流
- **不支援下單** — 只能讀取和操控圖表介面
- 需要 TradingView Desktop 以 `--remote-debugging-port=9222` 啟動

### Polymarket API
- Gamma API（公開讀取）搜尋市場
- CLOB API 取得中間價（賠率）
- 支援 REST + WebSocket，但 py-clob-client 僅支援 REST 輪詢

### Interactive Brokers API
- `ib_async`（ib_insync 繼任者，原作者 2024 年過世後由社群維護）
- 需要 TWS 或 IB Gateway 在背景執行
- 模擬交易埠 7497，實盤 7496
- 支援 Market / Limit / Bracket 訂單

### Alpaca（被排除）
- 使用者問「Alpaca 是啥東西」→ 解釋後確認使用者已有 IB 帳戶
- 改用 IB 作為主要下單管道

---

## 系統架構

```
TradingView MCP (盯盤) + Polymarket API (賠率) → 信號引擎 → IB API (下單)
```

核心邏輯：Polymarket 賠率反映群眾預期，通常比股價調整更快。  
賠率大幅變動但對應股票尚未反應 = 交易機會。

### 預設關聯映射範例
| Polymarket 市場 | 方向 | 對應股票 |
|----------------|------|---------|
| 中國關稅 | 反向 | FXI, BABA, PDD |
| Fed 降息 | 正向 | TLT, XLU, SCHD |
| 2026 衰退 | 反向 | SPY, QQQ, IWM |
| 川普關稅 | 反向 | EEM, FXI, KWEB |

---

## 實作結果

### 專案結構
```
tradingview_st1/
├── config/settings.py          # 設定管理
├── src/
│   ├── datasources/
│   │   ├── polymarket.py       # Polymarket Gamma API + CLOB
│   │   ├── ib_data.py          # IB 交易 + 即時資料
│   │   └── tradingview.py      # TradingView MCP CLI 橋接
│   ├── signals/
│   │   ├── registry.py         # 關聯映射
│   │   ├── correlator.py       # 信號生成
│   │   └── detector.py         # 信號過濾
│   ├── execution/
│   │   ├── risk.py             # 風控檢查
│   │   ├── confirmation.py     # 手動確認
│   │   └── order_manager.py    # 訂單管理
│   └── main.py                 # 主迴圈
└── tests/                      # 18 個測試全通過
```

### 安全設計
- 預設模擬交易（IB Paper Trading, 埠 7497）
- 預設手動確認（每筆交易需使用者在終端輸入 y/n）
- 風控硬性閘門：部位上限、每日損失上限、集中風險檢查
- 設定檔安全檢查：paper=True 時強制使用模擬埠

### 測試結果
```
18 passed in 0.23s
- test_polymarket.py: 5 tests (賠率歷史、環形緩衝區)
- test_signals.py: 6 tests (信號過濾、冷卻期、盤中時段)
- test_risk.py: 5 tests (風控各種拒絕情境)
- test_order_manager.py: 2 tests (括號單、異常處理)
```

---

## 下一步

1. 在本機設定 `.env`（複製 `.env.example`）
2. 安裝 tradingview-mcp（`npm install -g tradingview-mcp`）
3. 啟動 TWS 模擬交易 + TradingView Desktop
4. 執行 `python -m src.main` 測試
5. 觀察信號品質，調整門檻參數
6. 確認穩定後考慮開啟自動確認
