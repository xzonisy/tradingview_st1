#!/usr/bin/env python3
"""DRAI ETF 每日持股追蹤腳本。

用法：
    # 抓取今日持股並與前次比較
    python scripts/track_drai.py

    # 僅抓取並儲存（不比較）
    python scripts/track_drai.py --fetch-only

    # 比較兩個指定日期
    python scripts/track_drai.py --compare 2026-04-14 2026-04-15

    # 列出所有已儲存的快照
    python scripts/track_drai.py --list

    # 顯示指定日期的持股明細
    python scripts/track_drai.py --show 2026-04-15

自動排程（cron）：
    # 每個交易日下午 6 點抓取（美東時間）
    0 18 * * 1-5 cd /path/to/tradingview_st1 && python scripts/track_drai.py
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

# 將專案根目錄加入 Python path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.datasources.drai_holdings import (
    DRAIHoldingsTracker,
    format_diff_report,
)


async def cmd_fetch_and_compare(tracker: DRAIHoldingsTracker) -> int:
    """抓取今日持股，與前次快照比較，輸出變動報告。"""
    print(f"正在抓取 DRAI 最新持股資料...")
    snapshot = await tracker.fetch_and_save()
    if not snapshot:
        print("錯誤：無法取得持股資料，請稍後再試。", file=sys.stderr)
        return 1

    print(f"成功取得 {len(snapshot.holdings)} 筆持股（來源: {snapshot.source}）\n")

    # 顯示當前持股
    _print_holdings(snapshot)

    # 與前次比較
    previous = tracker.load_previous_snapshot(snapshot.snapshot_date)
    if previous is None:
        print("\n（首次抓取，無前次資料可比較）")
        return 0

    diff = tracker.compare(previous, snapshot)
    print()
    print(format_diff_report(diff))
    return 0


async def cmd_fetch_only(tracker: DRAIHoldingsTracker) -> int:
    """僅抓取並儲存。"""
    print(f"正在抓取 DRAI 最新持股資料...")
    snapshot = await tracker.fetch_and_save()
    if not snapshot:
        print("錯誤：無法取得持股資料。", file=sys.stderr)
        return 1
    print(f"成功取得 {len(snapshot.holdings)} 筆持股（來源: {snapshot.source}）")
    print(f"已儲存至: data/drai/{snapshot.etf_symbol}_{snapshot.snapshot_date}.json")
    return 0


def cmd_compare(tracker: DRAIHoldingsTracker, date1_str: str, date2_str: str) -> int:
    """比較兩個指定日期的快照。"""
    try:
        d1 = date.fromisoformat(date1_str)
        d2 = date.fromisoformat(date2_str)
    except ValueError:
        print("錯誤：日期格式不正確，請使用 YYYY-MM-DD。", file=sys.stderr)
        return 1

    snap1 = tracker.load_snapshot(d1)
    snap2 = tracker.load_snapshot(d2)

    if not snap1:
        print(f"錯誤：找不到 {d1} 的快照。", file=sys.stderr)
        return 1
    if not snap2:
        print(f"錯誤：找不到 {d2} 的快照。", file=sys.stderr)
        return 1

    diff = tracker.compare(snap1, snap2)
    print(format_diff_report(diff))
    return 0


def cmd_list(tracker: DRAIHoldingsTracker) -> int:
    """列出所有快照日期。"""
    dates = tracker.list_snapshots()
    if not dates:
        print("尚無任何快照資料。")
        return 0

    print(f"已儲存的 DRAI 快照 ({len(dates)} 筆):\n")
    for d in dates:
        print(f"  {d.isoformat()}")
    return 0


def cmd_show(tracker: DRAIHoldingsTracker, date_str: str) -> int:
    """顯示指定日期的持股明細。"""
    try:
        target = date.fromisoformat(date_str)
    except ValueError:
        print("錯誤：日期格式不正確，請使用 YYYY-MM-DD。", file=sys.stderr)
        return 1

    snapshot = tracker.load_snapshot(target)
    if not snapshot:
        print(f"錯誤：找不到 {target} 的快照。", file=sys.stderr)
        return 1

    _print_holdings(snapshot)
    return 0


def _print_holdings(snapshot) -> None:
    """格式化輸出持股明細。"""
    print(f"{'='*60}")
    print(f"  {snapshot.etf_symbol} 持股明細  |  {snapshot.snapshot_date}")
    print(f"  資料來源: {snapshot.source}  |  抓取時間: {snapshot.fetched_at:%Y-%m-%d %H:%M UTC}")
    print(f"{'='*60}")
    print(f"  {'#':<4s} {'代號':<10s} {'名稱':<28s} {'權重%':>8s}")
    print(f"  {'─'*4} {'─'*10} {'─'*28} {'─'*8}")

    for i, h in enumerate(
        sorted(snapshot.holdings, key=lambda x: x.weight_pct, reverse=True), 1
    ):
        name_display = h.name[:26] + ".." if len(h.name) > 28 else h.name
        print(f"  {i:<4d} {h.symbol:<10s} {name_display:<28s} {h.weight_pct:>7.2f}%")

    total_weight = sum(h.weight_pct for h in snapshot.holdings)
    print(f"  {'─'*4} {'─'*10} {'─'*28} {'─'*8}")
    print(f"  {'':4s} {'':10s} {'合計':<28s} {total_weight:>7.2f}%")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="DRAI ETF 每日持股追蹤",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--fetch-only", action="store_true",
        help="僅抓取並儲存，不做比較",
    )
    parser.add_argument(
        "--compare", nargs=2, metavar=("DATE1", "DATE2"),
        help="比較兩個指定日期的快照 (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--list", action="store_true",
        help="列出所有已儲存的快照日期",
    )
    parser.add_argument(
        "--show", metavar="DATE",
        help="顯示指定日期的持股明細 (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--data-dir", type=str, default=None,
        help="資料儲存目錄（預設: data/drai/）",
    )

    args = parser.parse_args()
    tracker = DRAIHoldingsTracker(data_dir=args.data_dir)

    if args.list:
        return cmd_list(tracker)
    elif args.show:
        return cmd_show(tracker, args.show)
    elif args.compare:
        return cmd_compare(tracker, args.compare[0], args.compare[1])
    elif args.fetch_only:
        return asyncio.run(_run_with_cleanup(cmd_fetch_only, tracker))
    else:
        return asyncio.run(_run_with_cleanup(cmd_fetch_and_compare, tracker))


async def _run_with_cleanup(coro_func, tracker: DRAIHoldingsTracker) -> int:
    """執行 async 函式並確保 HTTP client 正確關閉。"""
    try:
        return await coro_func(tracker)
    finally:
        await tracker.close()


if __name__ == "__main__":
    sys.exit(main())
