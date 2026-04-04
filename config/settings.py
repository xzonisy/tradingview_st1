"""應用程式設定管理，透過 pydantic-settings 從 .env 載入。"""

from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    # --- Interactive Brokers ---
    ib_host: str = "127.0.0.1"
    ib_port: int = 7497  # 7497=模擬, 7496=實盤
    ib_client_id: int = 1
    ib_paper: bool = True

    # --- Polymarket ---
    polymarket_clob_host: str = "https://clob.polymarket.com"
    polymarket_gamma_host: str = "https://gamma-api.polymarket.com"

    # --- TradingView MCP ---
    tv_cli_path: str = "tv"
    tradingview_cdp_port: int = 9222

    # --- 信號參數 ---
    odds_change_threshold: float = 0.05
    odds_window_seconds: int = 300
    min_confidence: float = 0.6
    signal_cooldown_seconds: int = 600

    # --- 風控參數 ---
    max_position_size_usd: float = 5000.0
    max_daily_loss_usd: float = 1000.0
    max_open_positions: int = 5
    stop_loss_pct: float = 0.02
    take_profit_pct: float = 0.04

    # --- 執行 ---
    require_manual_confirmation: bool = True
    poll_interval_seconds: int = 10

    @field_validator("ib_port", mode="before")
    @classmethod
    def _enforce_paper_port(cls, v: int, info) -> int:
        """安全檢查：當 ib_paper=True 時強制使用模擬埠 7497。"""
        data = info.data
        if data.get("ib_paper", True) and v == 7496:
            return 7497
        return v


settings = Settings()
