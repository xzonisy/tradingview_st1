"""市場資料相關的 Pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class Direction(str, Enum):
    """信號方向。"""
    BUY = "BUY"
    SELL = "SELL"


class CorrelationDirection(str, Enum):
    """Polymarket 賠率與股價的關聯方向。"""
    DIRECT = "direct"    # 賠率上升 → 股價上升
    INVERSE = "inverse"  # 賠率上升 → 股價下跌


class Quote(BaseModel):
    """即時報價快照。"""
    symbol: str
    bid: float | None = None
    ask: float | None = None
    last: float | None = None
    volume: float | None = None
    timestamp: datetime = datetime.now()

    @property
    def mid(self) -> float | None:
        if self.bid is not None and self.ask is not None:
            return (self.bid + self.ask) / 2
        return self.last


class OHLCV(BaseModel):
    """K 線資料。"""
    symbol: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    timestamp: datetime


class OddsSnapshot(BaseModel):
    """Polymarket 賠率快照。"""
    token_id: str
    market_slug: str
    question: str
    odds: float  # 0.0 ~ 1.0
    timestamp: datetime = datetime.now()


class SignalCandidate(BaseModel):
    """關聯器產生的信號候選。"""
    ticker: str
    direction: Direction
    confidence: float  # 0.0 ~ 1.0
    odds_delta: float
    price_delta_pct: float
    market_slug: str
    reasoning: str
    timestamp: datetime = datetime.now()


class ActionableSignal(BaseModel):
    """偵測器過濾後的可執行信號。"""
    ticker: str
    direction: Direction
    confidence: float
    suggested_qty: int
    limit_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    reasoning: str
    timestamp: datetime = datetime.now()
