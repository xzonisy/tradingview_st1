"""Interactive Brokers 市場資料與交易連線（透過 ib_async）。"""

from __future__ import annotations

from datetime import datetime

from ib_async import IB, Contract, Stock, MarketOrder, LimitOrder, Order, Trade

from src.models.market_data import Quote, OHLCV
from src.utils.logging import logger


class IBClient:
    """封裝 ib_async 的連線、報價、下單功能。"""

    def __init__(self, host: str, port: int, client_id: int):
        self.host = host
        self.port = port
        self.client_id = client_id
        self.ib = IB()

    async def connect(self) -> None:
        """連線到 TWS / IB Gateway。"""
        await self.ib.connectAsync(self.host, self.port, clientId=self.client_id)
        logger.info(f"已連線 IB: {self.host}:{self.port} (clientId={self.client_id})")

    def is_connected(self) -> bool:
        return self.ib.isConnected()

    def _stock_contract(self, symbol: str) -> Stock:
        return Stock(symbol, "SMART", "USD")

    async def get_quote(self, symbol: str) -> Quote:
        """取得即時報價。"""
        contract = self._stock_contract(symbol)
        self.ib.qualifyContracts(contract)
        ticker = self.ib.reqMktData(contract, snapshot=True)
        # 等待資料回填
        await self.ib.sleepAsync(1.0)
        return Quote(
            symbol=symbol,
            bid=ticker.bid if ticker.bid > 0 else None,
            ask=ticker.ask if ticker.ask > 0 else None,
            last=ticker.last if ticker.last > 0 else None,
            volume=ticker.volume if ticker.volume >= 0 else None,
        )

    async def get_ohlcv(
        self, symbol: str, timeframe: str = "5 mins", bars: int = 50
    ) -> list[OHLCV]:
        """取得歷史 K 線。"""
        contract = self._stock_contract(symbol)
        self.ib.qualifyContracts(contract)
        duration = f"{bars * 5} S" if "min" in timeframe else f"{bars} D"
        hist = await self.ib.reqHistoricalDataAsync(
            contract,
            endDateTime="",
            durationStr=duration,
            barSizeSetting=timeframe,
            whatToShow="TRADES",
            useRTH=True,
        )
        return [
            OHLCV(
                symbol=symbol,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
                timestamp=bar.date if isinstance(bar.date, datetime) else datetime.now(),
            )
            for bar in hist
        ]

    async def get_positions(self) -> list[dict]:
        """取得目前所有持倉。"""
        positions = self.ib.positions()
        return [
            {
                "symbol": pos.contract.symbol,
                "quantity": pos.position,
                "avg_cost": pos.avgCost,
                "market_value": pos.position * pos.avgCost,
            }
            for pos in positions
        ]

    async def get_account_pnl(self) -> float:
        """取得當日損益。"""
        account_values = self.ib.accountSummary()
        for item in account_values:
            if item.tag == "RealizedPnL":
                return float(item.value)
        return 0.0

    def place_market_order(self, symbol: str, action: str, quantity: int) -> Trade:
        """下市價單。"""
        contract = self._stock_contract(symbol)
        order = MarketOrder(action, quantity)
        trade = self.ib.placeOrder(contract, order)
        logger.info(f"市價單已送出: {action} {quantity} {symbol}")
        return trade

    def place_limit_order(
        self, symbol: str, action: str, quantity: int, limit_price: float
    ) -> Trade:
        """下限價單。"""
        contract = self._stock_contract(symbol)
        order = LimitOrder(action, quantity, limit_price)
        trade = self.ib.placeOrder(contract, order)
        logger.info(f"限價單已送出: {action} {quantity} {symbol} @ {limit_price}")
        return trade

    def place_bracket_order(
        self,
        symbol: str,
        action: str,
        quantity: int,
        limit_price: float,
        stop_loss: float,
        take_profit: float,
    ) -> list[Trade]:
        """下括號單（進場 + 停損 + 停利）。"""
        contract = self._stock_contract(symbol)
        bracket = self.ib.bracketOrder(action, quantity, limit_price, take_profit, stop_loss)
        trades = []
        for order in bracket:
            trade = self.ib.placeOrder(contract, order)
            trades.append(trade)
        logger.info(
            f"括號單已送出: {action} {quantity} {symbol} "
            f"入場={limit_price} 停損={stop_loss} 停利={take_profit}"
        )
        return trades

    async def disconnect(self) -> None:
        """斷開 IB 連線。"""
        self.ib.disconnect()
        logger.info("已斷開 IB 連線")
