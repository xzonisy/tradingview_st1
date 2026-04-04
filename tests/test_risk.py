"""風控檢查測試。"""

from unittest.mock import AsyncMock, patch

import pytest

from src.execution.risk import RiskManager
from src.models.market_data import ActionableSignal, Direction


def _make_signal(ticker="AAPL", qty=10, price=150.0):
    return ActionableSignal(
        ticker=ticker,
        direction=Direction.BUY,
        confidence=0.8,
        suggested_qty=qty,
        limit_price=price,
        stop_loss=147.0,
        take_profit=156.0,
        reasoning="測試",
    )


@pytest.fixture
def mock_ib():
    ib = AsyncMock()
    ib.get_positions = AsyncMock(return_value=[])
    ib.get_account_pnl = AsyncMock(return_value=0.0)
    return ib


@pytest.mark.asyncio
async def test_approve_when_all_clear(mock_ib):
    rm = RiskManager(mock_ib, max_position_size_usd=5000, max_daily_loss_usd=1000, max_open_positions=5)
    result = await rm.check(_make_signal(qty=10, price=150.0))
    assert result.approved


@pytest.mark.asyncio
async def test_reject_max_positions(mock_ib):
    mock_ib.get_positions = AsyncMock(return_value=[
        {"symbol": f"S{i}", "quantity": 10, "avg_cost": 100, "market_value": 1000}
        for i in range(5)
    ])
    rm = RiskManager(mock_ib, max_open_positions=5)
    result = await rm.check(_make_signal())
    assert not result.approved
    assert "持倉數量" in result.reason


@pytest.mark.asyncio
async def test_reject_duplicate_position(mock_ib):
    mock_ib.get_positions = AsyncMock(return_value=[
        {"symbol": "AAPL", "quantity": 10, "avg_cost": 140, "market_value": 1400}
    ])
    rm = RiskManager(mock_ib)
    result = await rm.check(_make_signal(ticker="AAPL"))
    assert not result.approved
    assert "集中風險" in result.reason


@pytest.mark.asyncio
async def test_reject_daily_loss_exceeded(mock_ib):
    mock_ib.get_account_pnl = AsyncMock(return_value=-1500.0)
    rm = RiskManager(mock_ib, max_daily_loss_usd=1000)
    result = await rm.check(_make_signal())
    assert not result.approved
    assert "損失" in result.reason


@pytest.mark.asyncio
async def test_reject_oversized_trade(mock_ib):
    rm = RiskManager(mock_ib, max_position_size_usd=1000)
    # 10 shares * $150 = $1500 > $1000
    result = await rm.check(_make_signal(qty=10, price=150.0))
    assert not result.approved
    assert "超過上限" in result.reason
