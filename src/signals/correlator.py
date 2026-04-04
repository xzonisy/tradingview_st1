"""關聯器：合併 Polymarket 賠率變化與股價資料，產生信號候選。"""

from __future__ import annotations

from src.datasources.ib_data import IBClient
from src.datasources.polymarket import PolymarketClient
from src.models.market_data import (
    CorrelationDirection,
    Direction,
    SignalCandidate,
)
from src.signals.registry import CorrelationEntry, CorrelationRegistry
from src.utils.logging import logger


class SignalCorrelator:
    """根據賠率變動與股價反應差異，評估交易機會。"""

    def __init__(
        self,
        registry: CorrelationRegistry,
        poly_client: PolymarketClient,
        ib_client: IBClient,
        odds_window_seconds: int = 300,
        odds_threshold: float = 0.05,
    ):
        self.registry = registry
        self.poly_client = poly_client
        self.ib_client = ib_client
        self.odds_window = odds_window_seconds
        self.odds_threshold = odds_threshold
        self._price_cache: dict[str, float] = {}

    async def _get_price_change_pct(self, symbol: str) -> float:
        """取得股票近期價格變化百分比。"""
        try:
            quote = await self.ib_client.get_quote(symbol)
            current = quote.mid or quote.last
            if current is None:
                return 0.0

            prev = self._price_cache.get(symbol)
            self._price_cache[symbol] = current

            if prev is None or prev == 0:
                return 0.0
            return (current - prev) / prev
        except Exception as e:
            logger.warning(f"取得 {symbol} 價格變化失敗: {e}")
            return 0.0

    async def generate_signals(self) -> list[SignalCandidate]:
        """遍歷所有關聯映射，產生信號候選。"""
        candidates = []

        for entry in self.registry.entries:
            if not entry.token_ids:
                continue

            odds_deltas = []
            for tid in entry.token_ids:
                delta = self.poly_client.compute_odds_delta(tid, self.odds_window)
                if delta is not None:
                    odds_deltas.append(delta)

            if not odds_deltas:
                continue

            avg_odds_delta = sum(odds_deltas) / len(odds_deltas)

            if abs(avg_odds_delta) < self.odds_threshold:
                continue

            for ticker in entry.tickers:
                price_pct = await self._get_price_change_pct(ticker)
                candidate = self._evaluate(entry, ticker, avg_odds_delta, price_pct)
                if candidate:
                    candidates.append(candidate)

        return candidates

    def _evaluate(
        self,
        entry: CorrelationEntry,
        ticker: str,
        odds_delta: float,
        price_delta_pct: float,
    ) -> SignalCandidate | None:
        """評估單一標的是否為交易機會。"""
        # 判斷預期方向
        if entry.direction == CorrelationDirection.DIRECT:
            expected_direction = Direction.BUY if odds_delta > 0 else Direction.SELL
        else:
            expected_direction = Direction.SELL if odds_delta > 0 else Direction.BUY

        # 計算信心分數
        # 賠率變化越大 + 股價反應越小 = 信心越高
        odds_strength = min(abs(odds_delta) / self.odds_threshold, 3.0) / 3.0
        price_lag = max(0, 1.0 - abs(price_delta_pct) / 0.02)  # 股價變化 <2% 視為未反應
        confidence = odds_strength * 0.7 + price_lag * 0.3

        if confidence < 0.3:
            return None

        slug = entry.market_slugs[0] if entry.market_slugs else ""
        reasoning = (
            f"{entry.description} | "
            f"賠率變化: {odds_delta:+.3f} ({self.odds_window}秒) | "
            f"{ticker} 價格變化: {price_delta_pct:+.2%} | "
            f"信心: {confidence:.2f}"
        )

        logger.info(f"信號候選: {expected_direction.value} {ticker} | {reasoning}")

        return SignalCandidate(
            ticker=ticker,
            direction=expected_direction,
            confidence=confidence,
            odds_delta=odds_delta,
            price_delta_pct=price_delta_pct,
            market_slug=slug,
            reasoning=reasoning,
        )
