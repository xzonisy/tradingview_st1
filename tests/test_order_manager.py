"""訂單管理器測試。"""

from unittest.mock import MagicMock, AsyncMock

import pytest

from src.execution.order_manager import OrderManager
from src.models.market_data import ActionableSignal, Direction
from src.models.orders import OrderStatus


def _make_signal():
    return ActionableSignal(
        ticker="AAPL",
        direction=Direction.BUY,
        confidence=0.8,
        suggested_qty=10,
        limit_price=150.0,
        stop_loss=147.0,
        take_profit=156.0,
        reasoning="測試訂單",
    )


@pytest.fixture
def mock_ib():
    ib = MagicMock()
    # 模擬 bracket order 回傳
    mock_trade = MagicMock()
    mock_trade.order.orderId = 123
    ib.place_bracket_order = MagicMock(return_value=[mock_trade, MagicMock(), MagicMock()])
    ib.place_limit_order = MagicMock(return_value=mock_trade)
    ib.place_market_order = MagicMock(return_value=mock_trade)
    return ib


@pytest.mark.asyncio
async def test_execute_bracket_order(mock_ib):
    om = OrderManager(mock_ib)
    signal = _make_signal()
    result = await om.execute(signal)
    assert result.status == OrderStatus.SUBMITTED
    assert result.order_id == 123
    assert result.ticker == "AAPL"
    mock_ib.place_bracket_order.assert_called_once()


@pytest.mark.asyncio
async def test_execute_handles_exception(mock_ib):
    mock_ib.place_bracket_order = MagicMock(side_effect=Exception("連線中斷"))
    om = OrderManager(mock_ib)
    result = await om.execute(_make_signal())
    assert result.status == OrderStatus.REJECTED
    assert "連線中斷" in result.message
