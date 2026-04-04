"""Polymarket 資料源：透過 Gamma API 搜尋市場，輪詢賠率變動。"""

from __future__ import annotations

import time
from collections import deque

import httpx

from src.models.market_data import OddsSnapshot
from src.utils.logging import logger


class OddsHistory:
    """環形緩衝區，儲存特定 token 的賠率歷史。"""

    def __init__(self, max_size: int = 360):
        self._buffer: deque[tuple[float, float]] = deque(maxlen=max_size)

    def add(self, odds: float, timestamp: float | None = None) -> None:
        ts = timestamp or time.time()
        self._buffer.append((ts, odds))

    def get_delta(self, window_seconds: int) -> float | None:
        """計算指定時間窗口內的賠率變化量。"""
        if len(self._buffer) < 2:
            return None
        now = self._buffer[-1][0]
        cutoff = now - window_seconds
        oldest_in_window = None
        for ts, odds in self._buffer:
            if ts >= cutoff:
                oldest_in_window = odds
                break
        if oldest_in_window is None:
            return None
        return self._buffer[-1][1] - oldest_in_window

    @property
    def latest(self) -> float | None:
        return self._buffer[-1][1] if self._buffer else None


class PolymarketClient:
    """Polymarket Gamma API + CLOB 輪詢客戶端。"""

    def __init__(self, gamma_host: str, clob_host: str):
        self.gamma_host = gamma_host.rstrip("/")
        self.clob_host = clob_host.rstrip("/")
        self._http = httpx.AsyncClient(timeout=15.0)
        self._odds_history: dict[str, OddsHistory] = {}

    async def search_markets(self, query: str, limit: int = 10) -> list[dict]:
        """搜尋 Polymarket 市場（Gamma API）。"""
        url = f"{self.gamma_host}/markets"
        params = {"search": query, "limit": limit, "active": "true"}
        try:
            resp = await self._http.get(url, params=params)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as e:
            logger.error(f"Polymarket 搜尋失敗: {e}")
            return []

    async def get_market(self, condition_id: str) -> dict | None:
        """取得單一市場詳情。"""
        url = f"{self.gamma_host}/markets/{condition_id}"
        try:
            resp = await self._http.get(url)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as e:
            logger.error(f"Polymarket 取得市場失敗: {e}")
            return None

    async def get_midpoint(self, token_id: str) -> float | None:
        """從 CLOB API 取得中間價（賠率）。"""
        url = f"{self.clob_host}/midpoint"
        params = {"token_id": token_id}
        try:
            resp = await self._http.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            return float(data.get("mid", 0))
        except (httpx.HTTPError, ValueError, KeyError) as e:
            logger.error(f"Polymarket midpoint 取得失敗 ({token_id}): {e}")
            return None

    async def poll_odds(self, token_id: str, market_slug: str = "", question: str = "") -> OddsSnapshot | None:
        """輪詢一次賠率，更新歷史緩衝區，回傳快照。"""
        odds = await self.get_midpoint(token_id)
        if odds is None:
            return None

        if token_id not in self._odds_history:
            self._odds_history[token_id] = OddsHistory()
        self._odds_history[token_id].add(odds)

        return OddsSnapshot(
            token_id=token_id,
            market_slug=market_slug,
            question=question,
            odds=odds,
        )

    def compute_odds_delta(self, token_id: str, window_seconds: int) -> float | None:
        """計算指定 token 在時間窗口內的賠率變化。"""
        history = self._odds_history.get(token_id)
        if history is None:
            return None
        return history.get_delta(window_seconds)

    async def close(self) -> None:
        await self._http.aclose()
