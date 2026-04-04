"""主迴圈：串接所有模組的非同步協調器。"""

from __future__ import annotations

import asyncio
import signal
import sys

from config.settings import settings
from src.datasources.ib_data import IBClient
from src.datasources.polymarket import PolymarketClient
from src.datasources.tradingview import TradingViewClient
from src.execution.confirmation import request_confirmation
from src.execution.order_manager import OrderManager
from src.execution.risk import RiskManager
from src.models.market_data import ActionableSignal
from src.signals.correlator import SignalCorrelator
from src.signals.detector import SignalDetector
from src.signals.registry import CorrelationRegistry
from src.utils.logging import logger

_shutdown = asyncio.Event()


def _handle_signal(sig: int, frame) -> None:
    logger.info(f"收到信號 {sig}，準備關閉...")
    _shutdown.set()


async def main() -> None:
    """主程式進入點。"""
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    logger.info("=" * 60)
    logger.info("交易控制系統啟動")
    logger.info(f"IB 連線: {settings.ib_host}:{settings.ib_port} (模擬={settings.ib_paper})")
    logger.info(f"輪詢間隔: {settings.poll_interval_seconds}秒")
    logger.info(f"手動確認: {settings.require_manual_confirmation}")
    logger.info("=" * 60)

    # 初始化客戶端
    ib_client = IBClient(settings.ib_host, settings.ib_port, settings.ib_client_id)
    poly_client = PolymarketClient(settings.polymarket_gamma_host, settings.polymarket_clob_host)
    tv_client = TradingViewClient(settings.tv_cli_path, settings.tradingview_cdp_port)

    # 初始化信號引擎
    registry = CorrelationRegistry()
    correlator = SignalCorrelator(
        registry=registry,
        poly_client=poly_client,
        ib_client=ib_client,
        odds_window_seconds=settings.odds_window_seconds,
        odds_threshold=settings.odds_change_threshold,
    )
    detector = SignalDetector(
        min_confidence=settings.min_confidence,
        cooldown_seconds=settings.signal_cooldown_seconds,
        max_position_size_usd=settings.max_position_size_usd,
        stop_loss_pct=settings.stop_loss_pct,
        take_profit_pct=settings.take_profit_pct,
    )
    risk_manager = RiskManager(
        ib_client=ib_client,
        max_position_size_usd=settings.max_position_size_usd,
        max_daily_loss_usd=settings.max_daily_loss_usd,
        max_open_positions=settings.max_open_positions,
    )
    order_manager = OrderManager(ib_client)

    try:
        # 連線 IB
        await ib_client.connect()

        # 解析 Polymarket token_id
        logger.info("解析 Polymarket 關聯映射...")
        await registry.resolve_token_ids(poly_client)
        logger.info(f"追蹤股票: {sorted(registry.get_all_tickers())}")
        logger.info(f"追蹤 Polymarket token: {len(registry.get_all_token_ids())} 個")

        # TradingView 健康檢查
        tv_ok = await tv_client.health_check()
        if tv_ok:
            logger.info("TradingView Desktop 已連線")
        else:
            logger.warning("TradingView Desktop 未連線（繼續執行，但無圖表資料）")

        # 主迴圈
        cycle = 0
        while not _shutdown.is_set():
            cycle += 1
            logger.info(f"--- 輪詢週期 #{cycle} ---")

            # 1. 輪詢 Polymarket 賠率
            for token_id, slug, question in registry.get_all_token_ids():
                await poly_client.poll_odds(token_id, slug, question)

            # 2. 產生信號候選
            candidates = await correlator.generate_signals()
            if not candidates:
                logger.info("本週期無信號候選")
                await _sleep_or_shutdown(settings.poll_interval_seconds)
                continue

            # 3. 取得目前價格（用於偵測器）
            current_prices: dict[str, float] = {}
            for ticker in registry.get_all_tickers():
                try:
                    quote = await ib_client.get_quote(ticker)
                    price = quote.mid or quote.last
                    if price:
                        current_prices[ticker] = price
                except Exception:
                    pass

            # 4. 過濾為可執行信號
            signals = detector.filter_signals(candidates, current_prices)
            if not signals:
                logger.info("本週期無可執行信號")
                await _sleep_or_shutdown(settings.poll_interval_seconds)
                continue

            # 5. 對每個信號：風控 → 確認 → 下單
            for sig in signals:
                await _process_signal(sig, risk_manager, order_manager)

            # 6. 檢查成交
            filled = await order_manager.check_fills()
            for result in filled:
                logger.info(f"成交通知: {result.ticker} @ {result.fill_price}")

            await _sleep_or_shutdown(settings.poll_interval_seconds)

    except Exception as e:
        logger.error(f"主迴圈異常: {e}", exc_info=True)
    finally:
        await poly_client.close()
        await ib_client.disconnect()
        logger.info("交易控制系統已關閉")


async def _process_signal(
    sig: ActionableSignal,
    risk_manager: RiskManager,
    order_manager: OrderManager,
) -> None:
    """處理單一可執行信號：風控 → 確認 → 下單。"""
    # 風控檢查
    approval = await risk_manager.check(sig)
    if not approval.approved:
        logger.info(f"風控拒絕 {sig.ticker}: {approval.reason}")
        return

    # 手動確認
    if settings.require_manual_confirmation:
        confirmed = await request_confirmation(sig, approval)
        if not confirmed:
            return

    # 下單
    result = await order_manager.execute(sig)
    logger.info(f"下單結果: {result.status.value} - {result.message}")


async def _sleep_or_shutdown(seconds: int) -> None:
    """等待指定秒數，或在收到關閉信號時立即返回。"""
    try:
        await asyncio.wait_for(_shutdown.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        pass


if __name__ == "__main__":
    asyncio.run(main())
