"""信號引擎測試。"""

import time
from unittest.mock import patch

import pytest

from src.models.market_data import (
    ActionableSignal,
    CorrelationDirection,
    Direction,
    SignalCandidate,
)
from src.signals.detector import SignalDetector


class TestSignalDetector:
    def setup_method(self):
        self.detector = SignalDetector(
            min_confidence=0.5,
            cooldown_seconds=60,
            max_position_size_usd=5000.0,
            stop_loss_pct=0.02,
            take_profit_pct=0.04,
        )

    def _make_candidate(self, ticker="AAPL", confidence=0.8, direction=Direction.BUY):
        return SignalCandidate(
            ticker=ticker,
            direction=direction,
            confidence=confidence,
            odds_delta=0.08,
            price_delta_pct=0.001,
            market_slug="test-market",
            reasoning="測試信號",
        )

    @patch.object(SignalDetector, "is_market_hours", return_value=True)
    def test_filter_passes_good_signal(self, mock_hours):
        candidate = self._make_candidate()
        prices = {"AAPL": 150.0}
        signals = self.detector.filter_signals([candidate], prices)
        assert len(signals) == 1
        assert signals[0].ticker == "AAPL"
        assert signals[0].suggested_qty == 33  # 5000/150

    @patch.object(SignalDetector, "is_market_hours", return_value=True)
    def test_filter_rejects_low_confidence(self, mock_hours):
        candidate = self._make_candidate(confidence=0.2)
        prices = {"AAPL": 150.0}
        signals = self.detector.filter_signals([candidate], prices)
        assert len(signals) == 0

    @patch.object(SignalDetector, "is_market_hours", return_value=False)
    def test_filter_rejects_outside_market_hours(self, mock_hours):
        candidate = self._make_candidate()
        prices = {"AAPL": 150.0}
        signals = self.detector.filter_signals([candidate], prices)
        assert len(signals) == 0

    @patch.object(SignalDetector, "is_market_hours", return_value=True)
    def test_cooldown_blocks_duplicate(self, mock_hours):
        candidate = self._make_candidate()
        prices = {"AAPL": 150.0}
        # 第一次通過
        signals1 = self.detector.filter_signals([candidate], prices)
        assert len(signals1) == 1
        # 第二次被冷卻期阻擋
        signals2 = self.detector.filter_signals([candidate], prices)
        assert len(signals2) == 0

    @patch.object(SignalDetector, "is_market_hours", return_value=True)
    def test_sell_signal_stop_loss_above_price(self, mock_hours):
        candidate = self._make_candidate(direction=Direction.SELL)
        prices = {"AAPL": 100.0}
        signals = self.detector.filter_signals([candidate], prices)
        assert len(signals) == 1
        sig = signals[0]
        assert sig.stop_loss > sig.limit_price  # 賣出時停損在上方
        assert sig.take_profit < sig.limit_price  # 賣出時停利在下方

    @patch.object(SignalDetector, "is_market_hours", return_value=True)
    def test_missing_price_skips_ticker(self, mock_hours):
        candidate = self._make_candidate(ticker="XYZ")
        prices = {"AAPL": 150.0}  # XYZ 不在 prices 中
        signals = self.detector.filter_signals([candidate], prices)
        assert len(signals) == 0
