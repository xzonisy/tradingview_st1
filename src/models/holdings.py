"""ETF 持股追蹤相關的 Pydantic 模型。"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class Holding(BaseModel):
    """單一持股。"""
    symbol: str           # ETF / 股票代號
    name: str             # 名稱
    weight_pct: float     # 權重百分比 (e.g. 15.3 = 15.3%)
    shares: int | None = None  # 持股數量（若有）
    market_value: float | None = None  # 市值（若有）


class DailySnapshot(BaseModel):
    """某日的完整持股快照。"""
    etf_symbol: str
    snapshot_date: date
    fetched_at: datetime
    source: str           # 資料來源標識
    holdings: list[Holding]

    @property
    def symbols(self) -> set[str]:
        return {h.symbol for h in self.holdings}

    def weight_map(self) -> dict[str, float]:
        return {h.symbol: h.weight_pct for h in self.holdings}


class HoldingChange(BaseModel):
    """單一持股的變動紀錄。"""
    symbol: str
    name: str
    change_type: str      # "added" | "removed" | "weight_changed"
    old_weight: float | None = None
    new_weight: float | None = None
    weight_diff: float | None = None


class DailyDiff(BaseModel):
    """兩天持股快照之間的差異。"""
    etf_symbol: str
    from_date: date
    to_date: date
    changes: list[HoldingChange]
    added_count: int = 0
    removed_count: int = 0
    weight_changed_count: int = 0

    @property
    def has_changes(self) -> bool:
        return len(self.changes) > 0
