#!/usr/bin/env bash
# 以 CDP 除錯模式啟動 TradingView Desktop
# 用法: ./scripts/launch_tradingview.sh

set -euo pipefail

PORT="${TRADINGVIEW_CDP_PORT:-9222}"

case "$(uname -s)" in
    Darwin)
        open -a "TradingView" --args --remote-debugging-port="$PORT"
        ;;
    Linux)
        tradingview --remote-debugging-port="$PORT" &
        ;;
    MINGW*|MSYS*|CYGWIN*)
        start "" "%LOCALAPPDATA%\\TradingView\\TradingView.exe" --remote-debugging-port="$PORT"
        ;;
    *)
        echo "不支援的作業系統: $(uname -s)"
        exit 1
        ;;
esac

echo "TradingView Desktop 已啟動，CDP 埠: $PORT"
