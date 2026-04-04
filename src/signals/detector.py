"""偵測器：過濾信號候選，產生可執行信號。"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from src.models.market_data import ActionableSignal, Direction, SignalCandidate
from src.utils.logging import logger

ET = ZoneInfo("America/New_York")


class SignalDetector:
    """套用門檻、盤中時段、冷卻期等條件過濾信號。"""

    def __init__(
        self,
        min_confidence: float = 0.6,
        cooldown_seconds: int = 600,
        max_position_size_usd: float = 5000.0,
        stop_loss_pct: float = 0.02,
        take_profit_pct: float = 0.04,
    ):
        self.min_confidence = min_confidence
        self.cooldown_seconds = cooldown_seconds
        self.max_position_size_usd = max_position_size_usd
        self.stop_loss_pct = stop_loss_pct
        self.take_profit_pct = take_profit_pct
        self._last_signal_time: dict[str, float] = {}

    def is_market_hours(self) -> bool:
        """檢查是否在美股盤中時段（美東 9:30-16:00）。"""
        now_et = datetime.now(ET)
        if now_et.weekday() >= 5:  # 週六日
            return False
        market_open = now_et.replace(hour=9, minute=30, second=0, microsecond=0)
        market_close = now_et.replace(hour=16, minute=0, second=0, microsecond=0)
        return market_open <= now_et <= market_close

    def _is_cooled_down(self, ticker: str) -> bool:
        """檢查該標的是否已過冷卻期。"""
        last_time = self._last_signal_time.get(ticker)
        if last_time is None:
            return True
        return (time.time() - last_time) >= self.cooldown_seconds

    def filter_signals(
        self,
        candidates: list[SignalCandidate],
        current_prices: dict[str, float],
    ) -> list[ActionableSignal]:
        """過濾信號候選，回傳可執行信號。"""
        if not self.is_market_hours():
            logger.info("目前非盤中時段，略過所有信號")
            return []

        actionable = []
        for candidate in candidates:
            if candidate.confidence < self.min_confidence:
                continue

            if not self._is_cooled_down(candidate.ticker):
                logger.info(f"冷卻期中，略過 {candidate.ticker}")
                continue

            price = current_prices.get(candidate.ticker)
            if price is None or price <= 0:
                continue

            signal = self._build_signal(candidate, price)
            if signal:
                self._last_signal_time[candidate.ticker] = time.time()
                actionable.append(signal)

        return actionable

    def _build_signal(
        self, candidate: SignalCandidate, current_price: float
    ) -> ActionableSignal | None:
        """將信號候選轉換為可執行信號（含數量、停損停利）。"""
        qty = max(1, int(self.max_position_size_usd / current_price))

        if candidate.direction == Direction.BUY:
            stop_loss = round(current_price * (1 - self.stop_loss_pct), 2)
            take_profit = round(current_price * (1 + self.take_profit_pct), 2)
        else:
            stop_loss = round(current_price * (1 + self.stop_loss_pct), 2)
            take_profit = round(current_price * (1 - self.take_profit_pct), 2)

        logger.info(
            f"可執行信號: {candidate.direction.value} {qty}股 {candidate.ticker} "
            f"@ {current_price} | 停損={stop_loss} 停利={take_profit}"
        )

        return ActionableSignal(
            ticker=candidate.ticker,
            direction=candidate.direction,
            confidence=candidate.confidence,
            suggested_qty=qty,
            limit_price=current_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            reasoning=candidate.reasoning,
        )
