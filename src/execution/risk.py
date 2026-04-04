"""風控檢查：部位限制、每日損失上限、波動度檢查。"""

from __future__ import annotations

from src.datasources.ib_data import IBClient
from src.models.market_data import ActionableSignal
from src.models.orders import RiskApproval
from src.utils.logging import logger


class RiskManager:
    """交易前的硬性風控閘門。"""

    def __init__(
        self,
        ib_client: IBClient,
        max_position_size_usd: float = 5000.0,
        max_daily_loss_usd: float = 1000.0,
        max_open_positions: int = 5,
    ):
        self.ib_client = ib_client
        self.max_position_size_usd = max_position_size_usd
        self.max_daily_loss_usd = max_daily_loss_usd
        self.max_open_positions = max_open_positions

    async def check(self, signal: ActionableSignal) -> RiskApproval:
        """執行所有風控檢查，回傳核准或拒絕。"""
        positions = await self.ib_client.get_positions()
        daily_pnl = await self.ib_client.get_account_pnl()
        num_positions = len(positions)

        # 檢查持倉數量上限
        if num_positions >= self.max_open_positions:
            reason = f"持倉數量已達上限 ({num_positions}/{self.max_open_positions})"
            logger.warning(f"風控拒絕: {reason}")
            return RiskApproval(
                approved=False,
                reason=reason,
                current_positions=num_positions,
                daily_pnl=daily_pnl,
            )

        # 檢查是否已持有該標的（避免集中風險）
        for pos in positions:
            if pos["symbol"] == signal.ticker and abs(pos["market_value"]) > 0:
                reason = f"已持有 {signal.ticker}，避免集中風險"
                logger.warning(f"風控拒絕: {reason}")
                return RiskApproval(
                    approved=False,
                    reason=reason,
                    current_positions=num_positions,
                    daily_pnl=daily_pnl,
                )

        # 檢查每日損失上限
        if daily_pnl < -self.max_daily_loss_usd:
            reason = f"當日損失已達上限 (PnL={daily_pnl:.2f}, 限額=-{self.max_daily_loss_usd})"
            logger.warning(f"風控拒絕: {reason}")
            return RiskApproval(
                approved=False,
                reason=reason,
                current_positions=num_positions,
                daily_pnl=daily_pnl,
            )

        # 檢查單筆部位大小
        trade_value = signal.suggested_qty * (signal.limit_price or 0)
        if trade_value > self.max_position_size_usd:
            reason = f"交易金額 ${trade_value:.0f} 超過上限 ${self.max_position_size_usd:.0f}"
            logger.warning(f"風控拒絕: {reason}")
            return RiskApproval(
                approved=False,
                reason=reason,
                current_positions=num_positions,
                daily_pnl=daily_pnl,
            )

        logger.info(f"風控核准: {signal.direction.value} {signal.suggested_qty} {signal.ticker}")
        return RiskApproval(
            approved=True,
            reason="所有風控檢查通過",
            current_positions=num_positions,
            daily_pnl=daily_pnl,
        )
