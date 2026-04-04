"""Polymarket 資料源測試。"""

import time

import pytest

from src.datasources.polymarket import OddsHistory


class TestOddsHistory:
    def test_add_and_latest(self):
        h = OddsHistory()
        h.add(0.5, timestamp=100.0)
        assert h.latest == 0.5

    def test_get_delta_insufficient_data(self):
        h = OddsHistory()
        assert h.get_delta(300) is None
        h.add(0.5)
        assert h.get_delta(300) is None

    def test_get_delta_within_window(self):
        h = OddsHistory()
        now = time.time()
        h.add(0.40, timestamp=now - 200)
        h.add(0.45, timestamp=now - 100)
        h.add(0.55, timestamp=now)
        delta = h.get_delta(300)
        assert delta is not None
        assert abs(delta - 0.15) < 1e-9

    def test_get_delta_outside_window(self):
        h = OddsHistory()
        now = time.time()
        h.add(0.30, timestamp=now - 600)  # 超出 300 秒窗口
        h.add(0.40, timestamp=now - 200)
        h.add(0.55, timestamp=now)
        delta = h.get_delta(300)
        assert delta is not None
        # 應該從 now-200 開始計算，不是 now-600
        assert abs(delta - 0.15) < 1e-9

    def test_ring_buffer_max_size(self):
        h = OddsHistory(max_size=5)
        for i in range(10):
            h.add(float(i), timestamp=float(i))
        assert h.latest == 9.0
        # 緩衝區只保留最後 5 筆
        assert h.get_delta(100) is not None
