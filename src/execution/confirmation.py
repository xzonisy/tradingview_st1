"""手動確認模組：在終端提示使用者確認交易。"""

from __future__ import annotations

import asyncio
import sys

from src.models.market_data import ActionableSignal
from src.models.orders import RiskApproval
from src.utils.logging import logger


async def request_confirmation(
    signal: ActionableSignal,
    risk: RiskApproval,
) -> bool:
    """在終端顯示交易細節，等待使用者輸入 y/n。"""
    print("\n" + "=" * 60)
    print("  交易確認請求")
    print("=" * 60)
    print(f"  方向:   {signal.direction.value}")
    print(f"  標的:   {signal.ticker}")
    print(f"  數量:   {signal.suggested_qty} 股")
    print(f"  限價:   ${signal.limit_price}")
    print(f"  停損:   ${signal.stop_loss}")
    print(f"  停利:   ${signal.take_profit}")
    print(f"  信心:   {signal.confidence:.2f}")
    print(f"  理由:   {signal.reasoning}")
    print("-" * 60)
    print(f"  目前持倉: {risk.current_positions}")
    print(f"  當日損益: ${risk.daily_pnl:.2f}")
    print("=" * 60)

    loop = asyncio.get_event_loop()
    answer = await loop.run_in_executor(
        None,
        lambda: input("  確認執行? (y/n): ").strip().lower(),
    )

    approved = answer in ("y", "yes")
    if approved:
        logger.info(f"使用者確認: 執行 {signal.direction.value} {signal.ticker}")
    else:
        logger.info(f"使用者拒絕: {signal.direction.value} {signal.ticker}")
    return approved
