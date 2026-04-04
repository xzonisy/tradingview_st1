"""訂單管理器：透過 IB 下單、追蹤成交狀態。"""

from __future__ import annotations

from src.datasources.ib_data import IBClient
from src.models.market_data import ActionableSignal
from src.models.orders import OrderStatus, OrderType, TradeRequest, TradeResult
from src.utils.logging import logger


class OrderManager:
    """管理訂單的建立、送出與追蹤。"""

    def __init__(self, ib_client: IBClient):
        self.ib_client = ib_client
        self._active_trades: dict[int, TradeResult] = {}

    def _build_request(self, signal: ActionableSignal) -> TradeRequest:
        """從可執行信號建立下單請求。"""
        return TradeRequest(
            ticker=signal.ticker,
            action=signal.direction.value,
            quantity=signal.suggested_qty,
            order_type=OrderType.LIMIT if signal.limit_price else OrderType.MARKET,
            limit_price=signal.limit_price,
            stop_loss=signal.stop_loss,
            take_profit=signal.take_profit,
            reasoning=signal.reasoning,
        )

    async def execute(self, signal: ActionableSignal) -> TradeResult:
        """執行交易信號。"""
        request = self._build_request(signal)
        logger.info(
            f"送出訂單: {request.action} {request.quantity} {request.ticker} "
            f"({request.order_type.value})"
        )

        try:
            if request.stop_loss and request.take_profit and request.limit_price:
                trades = self.ib_client.place_bracket_order(
                    symbol=request.ticker,
                    action=request.action,
                    quantity=request.quantity,
                    limit_price=request.limit_price,
                    stop_loss=request.stop_loss,
                    take_profit=request.take_profit,
                )
                main_trade = trades[0]
            elif request.limit_price and request.order_type == OrderType.LIMIT:
                main_trade = self.ib_client.place_limit_order(
                    symbol=request.ticker,
                    action=request.action,
                    quantity=request.quantity,
                    limit_price=request.limit_price,
                )
            else:
                main_trade = self.ib_client.place_market_order(
                    symbol=request.ticker,
                    action=request.action,
                    quantity=request.quantity,
                )

            order_id = main_trade.order.orderId
            result = TradeResult(
                order_id=order_id,
                ticker=request.ticker,
                action=request.action,
                quantity=request.quantity,
                status=OrderStatus.SUBMITTED,
                message=f"訂單已送出 (ID: {order_id})",
            )
            self._active_trades[order_id] = result

            logger.info(f"訂單已送出: ID={order_id} {request.action} {request.ticker}")
            return result

        except Exception as e:
            logger.error(f"下單失敗: {e}")
            return TradeResult(
                order_id=-1,
                ticker=request.ticker,
                action=request.action,
                quantity=request.quantity,
                status=OrderStatus.REJECTED,
                message=f"下單失敗: {e}",
            )

    async def check_fills(self) -> list[TradeResult]:
        """檢查所有活躍訂單的成交狀態。"""
        filled = []
        for order_id, result in list(self._active_trades.items()):
            trades = self.ib_client.ib.trades()
            for trade in trades:
                if trade.order.orderId == order_id:
                    if trade.orderStatus.status == "Filled":
                        result.status = OrderStatus.FILLED
                        result.fill_price = trade.orderStatus.avgFillPrice
                        result.message = f"已成交 @ {result.fill_price}"
                        filled.append(result)
                        del self._active_trades[order_id]
                        logger.info(
                            f"訂單成交: ID={order_id} {result.ticker} @ {result.fill_price}"
                        )
                    elif trade.orderStatus.status == "Cancelled":
                        result.status = OrderStatus.CANCELLED
                        result.message = "訂單已取消"
                        del self._active_trades[order_id]
                    break
        return filled
