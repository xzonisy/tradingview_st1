"""關聯映射：定義 Polymarket 市場與股票代碼的對應關係。"""

from __future__ import annotations

from dataclasses import dataclass, field

from src.datasources.polymarket import PolymarketClient
from src.models.market_data import CorrelationDirection
from src.utils.logging import logger


@dataclass
class CorrelationEntry:
    """一筆 Polymarket 市場 → 股票的關聯。"""
    polymarket_query: str
    direction: CorrelationDirection
    tickers: list[str]
    description: str
    token_ids: list[str] = field(default_factory=list)
    market_slugs: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)


# 預設關聯映射表（可自行新增/修改）
DEFAULT_CORRELATIONS: list[CorrelationEntry] = [
    CorrelationEntry(
        polymarket_query="tariff china",
        direction=CorrelationDirection.INVERSE,
        tickers=["FXI", "BABA", "PDD"],
        description="中國關稅升級 → 中概股下跌",
    ),
    CorrelationEntry(
        polymarket_query="fed rate cut",
        direction=CorrelationDirection.DIRECT,
        tickers=["TLT", "XLU", "SCHD"],
        description="Fed 降息機率上升 → 債券/公用事業上漲",
    ),
    CorrelationEntry(
        polymarket_query="recession 2026",
        direction=CorrelationDirection.INVERSE,
        tickers=["SPY", "QQQ", "IWM"],
        description="衰退機率上升 → 大盤指數下跌",
    ),
    CorrelationEntry(
        polymarket_query="trump tariff",
        direction=CorrelationDirection.INVERSE,
        tickers=["EEM", "FXI", "KWEB"],
        description="川普關稅政策 → 新興市場下跌",
    ),
]


class CorrelationRegistry:
    """管理所有 Polymarket ↔ 股票的關聯映射。"""

    def __init__(self, entries: list[CorrelationEntry] | None = None):
        self.entries = entries or list(DEFAULT_CORRELATIONS)

    async def resolve_token_ids(self, poly_client: PolymarketClient) -> None:
        """啟動時從 Gamma API 查詢並填入 token_id。"""
        for entry in self.entries:
            if entry.token_ids:
                continue
            markets = await poly_client.search_markets(entry.polymarket_query, limit=3)
            for market in markets:
                tokens = market.get("tokens", [])
                slug = market.get("slug", "")
                question = market.get("question", "")
                for token in tokens:
                    token_id = token.get("token_id", "")
                    if token_id and token.get("outcome", "").lower() == "yes":
                        entry.token_ids.append(token_id)
                        entry.market_slugs.append(slug)
                        entry.questions.append(question)
            if entry.token_ids:
                logger.info(
                    f"已解析 '{entry.polymarket_query}' → "
                    f"{len(entry.token_ids)} 個 token, "
                    f"對應股票: {entry.tickers}"
                )
            else:
                logger.warning(f"找不到 '{entry.polymarket_query}' 的 Polymarket 市場")

    def get_all_tickers(self) -> set[str]:
        """取得所有需要追蹤的股票代碼。"""
        tickers = set()
        for entry in self.entries:
            tickers.update(entry.tickers)
        return tickers

    def get_all_token_ids(self) -> list[tuple[str, str, str]]:
        """取得所有需要追蹤的 (token_id, market_slug, question)。"""
        result = []
        for entry in self.entries:
            for i, tid in enumerate(entry.token_ids):
                slug = entry.market_slugs[i] if i < len(entry.market_slugs) else ""
                question = entry.questions[i] if i < len(entry.questions) else ""
                result.append((tid, slug, question))
        return result
