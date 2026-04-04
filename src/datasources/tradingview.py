"""TradingView MCP 橋接：透過 tv CLI 呼叫 tradingview-mcp 工具。"""

from __future__ import annotations

import asyncio
import json

from src.models.market_data import Quote, OHLCV
from src.utils.logging import logger


class TradingViewClient:
    """透過 tv CLI（tradingview-mcp）與 TradingView Desktop 互動。"""

    def __init__(self, cli_path: str = "tv", cdp_port: int = 9222):
        self.cli_path = cli_path
        self.cdp_port = cdp_port

    async def _run_command(self, *args: str) -> dict | list | None:
        """執行 tv CLI 命令並解析 JSON 輸出。"""
        cmd = [self.cli_path, *args, "--port", str(self.cdp_port)]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=10.0)
            if proc.returncode != 0:
                logger.warning(f"tv CLI 錯誤: {stderr.decode().strip()}")
                return None
            return json.loads(stdout.decode())
        except asyncio.TimeoutError:
            logger.warning(f"tv CLI 逾時: {' '.join(cmd)}")
            return None
        except (json.JSONDecodeError, FileNotFoundError) as e:
            logger.warning(f"tv CLI 解析失敗: {e}")
            return None

    async def get_quote(self, symbol: str) -> Quote | None:
        """取得即時報價。"""
        data = await self._run_command("quote-get", "--symbol", symbol)
        if not data or not isinstance(data, dict):
            return None
        return Quote(
            symbol=symbol,
            bid=data.get("bid"),
            ask=data.get("ask"),
            last=data.get("last") or data.get("close"),
            volume=data.get("volume"),
        )

    async def get_ohlcv(self, symbol: str, timeframe: str = "5", bars: int = 50) -> list[OHLCV]:
        """取得 K 線資料。"""
        data = await self._run_command(
            "data-get-ohlcv",
            "--symbol", symbol,
            "--timeframe", timeframe,
            "--bars", str(bars),
        )
        if not data or not isinstance(data, list):
            return []
        results = []
        for bar in data:
            try:
                results.append(OHLCV(
                    symbol=symbol,
                    open=bar["open"],
                    high=bar["high"],
                    low=bar["low"],
                    close=bar["close"],
                    volume=bar.get("volume", 0),
                    timestamp=bar.get("time", ""),
                ))
            except (KeyError, ValueError):
                continue
        return results

    async def get_indicator_values(self, study_name: str) -> dict | None:
        """取得指標數值（例如 RSI、MACD）。"""
        data = await self._run_command("data-get-study-values", "--study", study_name)
        if not data or not isinstance(data, dict):
            return None
        return data

    async def change_symbol(self, symbol: str) -> bool:
        """切換圖表標的。"""
        result = await self._run_command("chart-set-symbol", "--symbol", symbol)
        return result is not None

    async def take_screenshot(self) -> str | None:
        """截取圖表截圖，回傳 base64 或檔案路徑。"""
        data = await self._run_command("chart-screenshot")
        if isinstance(data, dict):
            return data.get("path") or data.get("base64")
        return None

    async def health_check(self) -> bool:
        """檢查 TradingView Desktop 是否可連線。"""
        result = await self._run_command("status")
        return result is not None
