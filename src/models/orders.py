"""訂單相關的 Pydantic 模型。"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class OrderType(str, Enum):
    MARKET = "MKT"
    LIMIT = "LMT"


class OrderStatus(str, Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class TradeRequest(BaseModel):
    """下單請求。"""
    ticker: str
    action: str  # "BUY" or "SELL"
    quantity: int
    order_type: OrderType = OrderType.LIMIT
    limit_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    reasoning: str = ""


class TradeResult(BaseModel):
    """下單結果。"""
    order_id: int
    ticker: str
    action: str
    quantity: int
    status: OrderStatus
    fill_price: float | None = None
    fill_time: datetime | None = None
    message: str = ""


class RiskApproval(BaseModel):
    """風控審核結果。"""
    approved: bool
    reason: str
    current_positions: int = 0
    daily_pnl: float = 0.0
