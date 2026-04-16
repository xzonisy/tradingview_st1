"""DRAI ETF 持股追蹤：從公開資料源抓取每日持股明細並追蹤變動。"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from src.models.holdings import (
    DailyDiff,
    DailySnapshot,
    Holding,
    HoldingChange,
)
from src.utils.logging import logger

# 預設儲存路徑
DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "drai"

# HTTP 請求標頭（模擬一般瀏覽器）
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/json",
    "Accept-Language": "en-US,en;q=0.9",
}


class DRAIHoldingsTracker:
    """DRAI ETF 持股抓取與變動追蹤。

    資料來源優先順序：
    1. stockanalysis.com JSON API
    2. etfdb.com HTML 頁面
    """

    ETF_SYMBOL = "DRAI"

    def __init__(self, data_dir: Path | str | None = None):
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._http = httpx.AsyncClient(
            timeout=30.0,
            headers=_HEADERS,
            follow_redirects=True,
        )

    # ------------------------------------------------------------------
    # 公開 API
    # ------------------------------------------------------------------

    async def fetch_holdings(self) -> DailySnapshot | None:
        """從網路抓取最新持股，依序嘗試多個資料源。"""
        fetchers = [
            ("stockanalysis", self._fetch_stockanalysis),
            ("yahoo_finance", self._fetch_yahoo_finance),
            ("etfdb", self._fetch_etfdb),
        ]
        for source_name, fetcher in fetchers:
            try:
                holdings = await fetcher()
                if holdings:
                    snapshot = DailySnapshot(
                        etf_symbol=self.ETF_SYMBOL,
                        snapshot_date=date.today(),
                        fetched_at=datetime.now(timezone.utc),
                        source=source_name,
                        holdings=holdings,
                    )
                    logger.info(
                        f"成功從 {source_name} 取得 {len(holdings)} 筆 {self.ETF_SYMBOL} 持股"
                    )
                    return snapshot
            except Exception as e:
                logger.warning(f"{source_name} 抓取失敗: {e}")
                continue

        logger.error("所有資料源均抓取失敗")
        return None

    async def fetch_and_save(self) -> DailySnapshot | None:
        """抓取最新持股並儲存到本地。"""
        snapshot = await self.fetch_holdings()
        if snapshot:
            self.save_snapshot(snapshot)
        return snapshot

    def save_snapshot(self, snapshot: DailySnapshot) -> Path:
        """將快照儲存為 JSON 檔案。"""
        filename = f"{snapshot.etf_symbol}_{snapshot.snapshot_date.isoformat()}.json"
        filepath = self.data_dir / filename
        filepath.write_text(
            snapshot.model_dump_json(indent=2),
            encoding="utf-8",
        )
        logger.info(f"持股快照已儲存: {filepath}")
        return filepath

    def load_snapshot(self, target_date: date) -> DailySnapshot | None:
        """從本地載入指定日期的快照。"""
        filename = f"{self.ETF_SYMBOL}_{target_date.isoformat()}.json"
        filepath = self.data_dir / filename
        if not filepath.exists():
            return None
        raw = filepath.read_text(encoding="utf-8")
        return DailySnapshot.model_validate_json(raw)

    def load_latest_snapshot(self) -> DailySnapshot | None:
        """載入最新的本地快照。"""
        files = sorted(self.data_dir.glob(f"{self.ETF_SYMBOL}_*.json"), reverse=True)
        if not files:
            return None
        raw = files[0].read_text(encoding="utf-8")
        return DailySnapshot.model_validate_json(raw)

    def load_previous_snapshot(self, before_date: date) -> DailySnapshot | None:
        """載入指定日期之前最近的一筆快照。"""
        files = sorted(self.data_dir.glob(f"{self.ETF_SYMBOL}_*.json"), reverse=True)
        for f in files:
            # 從檔名解析日期：DRAI_2026-04-15.json
            date_str = f.stem.replace(f"{self.ETF_SYMBOL}_", "")
            try:
                file_date = date.fromisoformat(date_str)
            except ValueError:
                continue
            if file_date < before_date:
                raw = f.read_text(encoding="utf-8")
                return DailySnapshot.model_validate_json(raw)
        return None

    def list_snapshots(self) -> list[date]:
        """列出所有已儲存的快照日期。"""
        dates = []
        for f in sorted(self.data_dir.glob(f"{self.ETF_SYMBOL}_*.json")):
            date_str = f.stem.replace(f"{self.ETF_SYMBOL}_", "")
            try:
                dates.append(date.fromisoformat(date_str))
            except ValueError:
                continue
        return dates

    @staticmethod
    def compare(old: DailySnapshot, new: DailySnapshot) -> DailyDiff:
        """比較兩個快照，產生變動報告。"""
        old_map = old.weight_map()
        new_map = new.weight_map()
        old_names = {h.symbol: h.name for h in old.holdings}
        new_names = {h.symbol: h.name for h in new.holdings}
        all_names = {**old_names, **new_names}

        old_syms = set(old_map.keys())
        new_syms = set(new_map.keys())

        changes: list[HoldingChange] = []

        # 新增的持股
        for sym in sorted(new_syms - old_syms):
            changes.append(HoldingChange(
                symbol=sym,
                name=all_names.get(sym, sym),
                change_type="added",
                new_weight=new_map[sym],
            ))

        # 移除的持股
        for sym in sorted(old_syms - new_syms):
            changes.append(HoldingChange(
                symbol=sym,
                name=all_names.get(sym, sym),
                change_type="removed",
                old_weight=old_map[sym],
            ))

        # 權重變動
        for sym in sorted(old_syms & new_syms):
            diff = round(new_map[sym] - old_map[sym], 4)
            if abs(diff) >= 0.01:  # 忽略微小變動（< 0.01%）
                changes.append(HoldingChange(
                    symbol=sym,
                    name=all_names.get(sym, sym),
                    change_type="weight_changed",
                    old_weight=old_map[sym],
                    new_weight=new_map[sym],
                    weight_diff=diff,
                ))

        return DailyDiff(
            etf_symbol=old.etf_symbol,
            from_date=old.snapshot_date,
            to_date=new.snapshot_date,
            changes=changes,
            added_count=sum(1 for c in changes if c.change_type == "added"),
            removed_count=sum(1 for c in changes if c.change_type == "removed"),
            weight_changed_count=sum(1 for c in changes if c.change_type == "weight_changed"),
        )

    # ------------------------------------------------------------------
    # 資料源實作
    # ------------------------------------------------------------------

    async def _fetch_stockanalysis(self) -> list[Holding] | None:
        """從 stockanalysis.com 取得持股資料。

        嘗試 JSON API 端點，回傳解析後的持股清單。
        """
        api_url = f"https://stockanalysis.com/api/symbol/e/DRAI/holdings"
        try:
            resp = await self._http.get(api_url)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, json.JSONDecodeError):
            # API 失敗時改抓 HTML 頁面
            return await self._fetch_stockanalysis_html()

        holdings: list[Holding] = []
        # stockanalysis API 回傳格式: {"data": {"holdings": [...]}}
        raw_holdings = (
            data.get("data", {}).get("holdings")
            or data.get("holdings")
            or data.get("data", [])
        )
        if not raw_holdings:
            return None

        for item in raw_holdings:
            symbol = item.get("symbol") or item.get("ticker") or ""
            name = item.get("name") or item.get("holding") or symbol
            weight = item.get("weight") or item.get("weightPercentage") or 0
            # weight 可能是 0.153 (小數) 或 15.3 (百分比)
            weight_pct = weight * 100 if isinstance(weight, (int, float)) and weight < 1 else weight
            shares = item.get("shares") or item.get("sharesHeld")
            market_val = item.get("marketValue") or item.get("value")

            if symbol:
                holdings.append(Holding(
                    symbol=symbol.upper(),
                    name=name,
                    weight_pct=round(float(weight_pct), 4),
                    shares=int(shares) if shares else None,
                    market_value=float(market_val) if market_val else None,
                ))

        return holdings if holdings else None

    async def _fetch_stockanalysis_html(self) -> list[Holding] | None:
        """從 stockanalysis.com HTML 頁面解析持股表格。"""
        url = "https://stockanalysis.com/etf/DRAI/holdings/"
        resp = await self._http.get(url)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")
        table = soup.find("table")
        if not table:
            return None

        holdings: list[Holding] = []
        rows = table.find_all("tr")[1:]  # 跳過表頭

        for row in rows:
            cols = row.find_all("td")
            if len(cols) < 3:
                continue

            # 常見欄位順序: # | Symbol/Name | Weight% | Shares | Value
            symbol_col = cols[1].get_text(strip=True) if len(cols) > 1 else ""
            # 有時 symbol 和 name 在同一個 cell 裡
            symbol_link = cols[1].find("a")
            if symbol_link:
                symbol = symbol_link.get_text(strip=True)
            else:
                symbol = symbol_col.split()[0] if symbol_col else ""

            name = symbol_col.replace(symbol, "").strip() if symbol else symbol_col

            weight_text = cols[2].get_text(strip=True) if len(cols) > 2 else "0"
            weight_pct = _parse_percentage(weight_text)

            shares = _parse_int(cols[3].get_text(strip=True)) if len(cols) > 3 else None
            market_val = _parse_float(cols[4].get_text(strip=True)) if len(cols) > 4 else None

            if symbol:
                holdings.append(Holding(
                    symbol=symbol.upper(),
                    name=name or symbol,
                    weight_pct=weight_pct,
                    shares=shares,
                    market_value=market_val,
                ))

        return holdings if holdings else None

    async def _fetch_yahoo_finance(self) -> list[Holding] | None:
        """從 Yahoo Finance 取得持股資料。

        Yahoo Finance 的 HTML 頁面內嵌了 JSON 資料，
        我們從中提取 topHoldings 區塊。
        """
        import re

        url = "https://finance.yahoo.com/quote/DRAI/holdings/"
        resp = await self._http.get(url)
        resp.raise_for_status()

        # Yahoo Finance 頁面通常內嵌 JSON 資料於 script 標籤中
        soup = BeautifulSoup(resp.text, "lxml")

        # 方法 1：尋找內嵌的 JSON 資料（root.App.main 或類似結構）
        for script in soup.find_all("script"):
            text = script.string or ""
            if "topHoldings" in text or "holdings" in text:
                # 嘗試解析整個 JSON
                json_match = re.search(r'\{.*"topHoldings".*\}', text, re.DOTALL)
                if json_match:
                    try:
                        data = json.loads(json_match.group())
                        return self._parse_yahoo_json(data)
                    except json.JSONDecodeError:
                        pass

        # 方法 2：解析 HTML 表格
        table = soup.find("table")
        if not table:
            return None

        holdings: list[Holding] = []
        rows = table.find_all("tr")[1:]

        for row in rows:
            cols = row.find_all("td")
            if len(cols) < 3:
                continue
            symbol = cols[0].get_text(strip=True)
            name = cols[1].get_text(strip=True) if len(cols) > 1 else symbol
            weight_text = cols[2].get_text(strip=True) if len(cols) > 2 else "0"
            weight_pct = _parse_percentage(weight_text)

            if symbol and symbol != "N/A":
                holdings.append(Holding(
                    symbol=symbol.upper(),
                    name=name,
                    weight_pct=weight_pct,
                ))

        return holdings if holdings else None

    def _parse_yahoo_json(self, data: dict) -> list[Holding] | None:
        """解析 Yahoo Finance 內嵌 JSON 中的持股資料。"""
        # 可能的路徑結構
        top_holdings = (
            data.get("topHoldings", {}).get("holdings")
            or data.get("quoteSummary", {}).get("result", [{}])[0]
            .get("topHoldings", {}).get("holdings")
        )
        if not top_holdings:
            return None

        holdings: list[Holding] = []
        for item in top_holdings:
            symbol = item.get("symbol") or item.get("holdingName", "")
            name = item.get("holdingName") or symbol
            weight = item.get("holdingPercent", {})
            if isinstance(weight, dict):
                weight_pct = weight.get("raw", 0) * 100
            else:
                weight_pct = float(weight) * 100 if weight and float(weight) < 1 else float(weight or 0)

            if symbol:
                holdings.append(Holding(
                    symbol=symbol.upper(),
                    name=name,
                    weight_pct=round(weight_pct, 4),
                ))

        return holdings if holdings else None

    async def _fetch_etfdb(self) -> list[Holding] | None:
        """從 etfdb.com 取得持股資料。"""
        url = "https://etfdb.com/etf/DRAI/#holdings"
        resp = await self._http.get(url)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")
        # etfdb 的持股表格通常有 data-table class
        table = soup.find("table", {"id": "holdings"}) or soup.find(
            "table", class_=lambda c: c and "holdings" in c.lower() if c else False
        )
        if not table:
            # 嘗試找所有表格中含持股相關內容的
            tables = soup.find_all("table")
            for t in tables:
                header_text = t.get_text().lower()
                if "holding" in header_text or "weight" in header_text:
                    table = t
                    break
            if not table:
                return None

        holdings: list[Holding] = []
        rows = table.find_all("tr")[1:]

        for row in rows:
            cols = row.find_all("td")
            if len(cols) < 2:
                continue

            symbol_link = cols[0].find("a")
            symbol = symbol_link.get_text(strip=True) if symbol_link else cols[0].get_text(strip=True)
            name = cols[1].get_text(strip=True) if len(cols) > 1 else symbol
            weight_text = cols[2].get_text(strip=True) if len(cols) > 2 else "0"
            weight_pct = _parse_percentage(weight_text)

            if symbol and not symbol.startswith("—"):
                holdings.append(Holding(
                    symbol=symbol.upper().strip(),
                    name=name,
                    weight_pct=weight_pct,
                ))

        return holdings if holdings else None

    async def close(self) -> None:
        await self._http.aclose()


# ------------------------------------------------------------------
# 工具函式
# ------------------------------------------------------------------

def _parse_percentage(text: str) -> float:
    """解析百分比文字，例如 '15.3%' → 15.3。"""
    cleaned = text.replace("%", "").replace(",", "").strip()
    try:
        return round(float(cleaned), 4)
    except ValueError:
        return 0.0


def _parse_int(text: str) -> int | None:
    """解析整數文字，支援千分位逗號。"""
    cleaned = text.replace(",", "").strip()
    try:
        return int(float(cleaned))
    except ValueError:
        return None


def _parse_float(text: str) -> float | None:
    """解析浮點數文字，支援千分位逗號和 $ 前綴。"""
    cleaned = text.replace(",", "").replace("$", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def format_diff_report(diff: DailyDiff) -> str:
    """將變動報告格式化為人類可讀的文字。"""
    lines: list[str] = []
    lines.append(f"{'='*60}")
    lines.append(f"  {diff.etf_symbol} 持股變動報告")
    lines.append(f"  {diff.from_date} → {diff.to_date}")
    lines.append(f"{'='*60}")

    if not diff.has_changes:
        lines.append("\n  ✦ 持股無變動")
        return "\n".join(lines)

    if diff.added_count > 0:
        lines.append(f"\n  【新增持股】({diff.added_count} 筆)")
        for c in diff.changes:
            if c.change_type == "added":
                lines.append(f"    + {c.symbol:<8s} {c.name:<30s} 權重: {c.new_weight:.2f}%")

    if diff.removed_count > 0:
        lines.append(f"\n  【移除持股】({diff.removed_count} 筆)")
        for c in diff.changes:
            if c.change_type == "removed":
                lines.append(f"    - {c.symbol:<8s} {c.name:<30s} 原權重: {c.old_weight:.2f}%")

    if diff.weight_changed_count > 0:
        lines.append(f"\n  【權重變動】({diff.weight_changed_count} 筆)")
        for c in diff.changes:
            if c.change_type == "weight_changed":
                arrow = "↑" if c.weight_diff > 0 else "↓"
                lines.append(
                    f"    {arrow} {c.symbol:<8s} {c.name:<30s} "
                    f"{c.old_weight:.2f}% → {c.new_weight:.2f}% "
                    f"({c.weight_diff:+.2f}%)"
                )

    lines.append(f"\n{'='*60}")
    return "\n".join(lines)
