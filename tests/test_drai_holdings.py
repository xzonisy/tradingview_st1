"""DRAI 持股追蹤模組測試。"""

from __future__ import annotations

import json
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest
import respx

from src.datasources.drai_holdings import (
    DRAIHoldingsTracker,
    _parse_float,
    _parse_int,
    _parse_percentage,
    format_diff_report,
)
from src.models.holdings import DailyDiff, DailySnapshot, Holding, HoldingChange


# ------------------------------------------------------------------
# 工具函式測試
# ------------------------------------------------------------------

class TestParseHelpers:
    def test_parse_percentage_normal(self):
        assert _parse_percentage("15.3%") == 15.3

    def test_parse_percentage_no_sign(self):
        assert _parse_percentage("15.3") == 15.3

    def test_parse_percentage_with_comma(self):
        assert _parse_percentage("1,234.5%") == 1234.5

    def test_parse_percentage_empty(self):
        assert _parse_percentage("") == 0.0

    def test_parse_percentage_invalid(self):
        assert _parse_percentage("N/A") == 0.0

    def test_parse_int_normal(self):
        assert _parse_int("1,234") == 1234

    def test_parse_int_invalid(self):
        assert _parse_int("N/A") is None

    def test_parse_float_with_dollar(self):
        assert _parse_float("$1,234.56") == 1234.56

    def test_parse_float_invalid(self):
        assert _parse_float("—") is None


# ------------------------------------------------------------------
# 模型測試
# ------------------------------------------------------------------

class TestModels:
    def _make_snapshot(self, holdings: list[Holding], snap_date: date) -> DailySnapshot:
        return DailySnapshot(
            etf_symbol="DRAI",
            snapshot_date=snap_date,
            fetched_at=datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc),
            source="test",
            holdings=holdings,
        )

    def test_snapshot_symbols(self):
        snap = self._make_snapshot(
            [
                Holding(symbol="GLD", name="SPDR Gold", weight_pct=20.0),
                Holding(symbol="SPY", name="SPDR S&P 500", weight_pct=15.0),
            ],
            date(2026, 4, 15),
        )
        assert snap.symbols == {"GLD", "SPY"}

    def test_snapshot_weight_map(self):
        snap = self._make_snapshot(
            [Holding(symbol="GLD", name="SPDR Gold", weight_pct=20.0)],
            date(2026, 4, 15),
        )
        assert snap.weight_map() == {"GLD": 20.0}

    def test_snapshot_json_roundtrip(self):
        snap = self._make_snapshot(
            [Holding(symbol="GLD", name="SPDR Gold", weight_pct=20.0)],
            date(2026, 4, 15),
        )
        raw = snap.model_dump_json()
        restored = DailySnapshot.model_validate_json(raw)
        assert restored.etf_symbol == "DRAI"
        assert len(restored.holdings) == 1
        assert restored.holdings[0].symbol == "GLD"


# ------------------------------------------------------------------
# 比較邏輯測試
# ------------------------------------------------------------------

class TestCompare:
    def _make_snap(self, holdings_map: dict[str, float], snap_date: date) -> DailySnapshot:
        return DailySnapshot(
            etf_symbol="DRAI",
            snapshot_date=snap_date,
            fetched_at=datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc),
            source="test",
            holdings=[
                Holding(symbol=sym, name=sym, weight_pct=wt)
                for sym, wt in holdings_map.items()
            ],
        )

    def test_no_changes(self):
        old = self._make_snap({"GLD": 20.0, "SPY": 15.0}, date(2026, 4, 14))
        new = self._make_snap({"GLD": 20.0, "SPY": 15.0}, date(2026, 4, 15))
        diff = DRAIHoldingsTracker.compare(old, new)
        assert not diff.has_changes
        assert diff.added_count == 0
        assert diff.removed_count == 0

    def test_added_holding(self):
        old = self._make_snap({"GLD": 20.0}, date(2026, 4, 14))
        new = self._make_snap({"GLD": 20.0, "TLT": 10.0}, date(2026, 4, 15))
        diff = DRAIHoldingsTracker.compare(old, new)
        assert diff.has_changes
        assert diff.added_count == 1
        assert diff.changes[0].symbol == "TLT"
        assert diff.changes[0].change_type == "added"

    def test_removed_holding(self):
        old = self._make_snap({"GLD": 20.0, "TLT": 10.0}, date(2026, 4, 14))
        new = self._make_snap({"GLD": 20.0}, date(2026, 4, 15))
        diff = DRAIHoldingsTracker.compare(old, new)
        assert diff.has_changes
        assert diff.removed_count == 1
        assert diff.changes[0].symbol == "TLT"
        assert diff.changes[0].change_type == "removed"

    def test_weight_changed(self):
        old = self._make_snap({"GLD": 20.0, "SPY": 15.0}, date(2026, 4, 14))
        new = self._make_snap({"GLD": 25.0, "SPY": 15.0}, date(2026, 4, 15))
        diff = DRAIHoldingsTracker.compare(old, new)
        assert diff.has_changes
        assert diff.weight_changed_count == 1
        changed = [c for c in diff.changes if c.change_type == "weight_changed"]
        assert len(changed) == 1
        assert changed[0].symbol == "GLD"
        assert changed[0].weight_diff == 5.0

    def test_ignore_tiny_weight_change(self):
        """權重變化 < 0.01% 應被忽略。"""
        old = self._make_snap({"GLD": 20.0}, date(2026, 4, 14))
        new = self._make_snap({"GLD": 20.005}, date(2026, 4, 15))
        diff = DRAIHoldingsTracker.compare(old, new)
        assert not diff.has_changes

    def test_mixed_changes(self):
        old = self._make_snap({"GLD": 20.0, "TLT": 10.0}, date(2026, 4, 14))
        new = self._make_snap({"GLD": 25.0, "QQQ": 8.0}, date(2026, 4, 15))
        diff = DRAIHoldingsTracker.compare(old, new)
        assert diff.added_count == 1    # QQQ
        assert diff.removed_count == 1  # TLT
        assert diff.weight_changed_count == 1  # GLD


# ------------------------------------------------------------------
# 本地儲存測試
# ------------------------------------------------------------------

class TestStorage:
    def test_save_and_load(self, tmp_path: Path):
        tracker = DRAIHoldingsTracker(data_dir=tmp_path)
        snap = DailySnapshot(
            etf_symbol="DRAI",
            snapshot_date=date(2026, 4, 15),
            fetched_at=datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc),
            source="test",
            holdings=[Holding(symbol="GLD", name="SPDR Gold", weight_pct=20.0)],
        )
        tracker.save_snapshot(snap)
        loaded = tracker.load_snapshot(date(2026, 4, 15))
        assert loaded is not None
        assert loaded.etf_symbol == "DRAI"
        assert len(loaded.holdings) == 1

    def test_load_nonexistent(self, tmp_path: Path):
        tracker = DRAIHoldingsTracker(data_dir=tmp_path)
        assert tracker.load_snapshot(date(2026, 1, 1)) is None

    def test_load_latest(self, tmp_path: Path):
        tracker = DRAIHoldingsTracker(data_dir=tmp_path)
        for d in [date(2026, 4, 13), date(2026, 4, 14), date(2026, 4, 15)]:
            snap = DailySnapshot(
                etf_symbol="DRAI",
                snapshot_date=d,
                fetched_at=datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc),
                source="test",
                holdings=[Holding(symbol="GLD", name="Gold", weight_pct=20.0)],
            )
            tracker.save_snapshot(snap)
        latest = tracker.load_latest_snapshot()
        assert latest is not None
        assert latest.snapshot_date == date(2026, 4, 15)

    def test_load_previous(self, tmp_path: Path):
        tracker = DRAIHoldingsTracker(data_dir=tmp_path)
        for d in [date(2026, 4, 13), date(2026, 4, 14), date(2026, 4, 15)]:
            snap = DailySnapshot(
                etf_symbol="DRAI",
                snapshot_date=d,
                fetched_at=datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc),
                source="test",
                holdings=[Holding(symbol="GLD", name="Gold", weight_pct=20.0)],
            )
            tracker.save_snapshot(snap)
        prev = tracker.load_previous_snapshot(date(2026, 4, 15))
        assert prev is not None
        assert prev.snapshot_date == date(2026, 4, 14)

    def test_list_snapshots(self, tmp_path: Path):
        tracker = DRAIHoldingsTracker(data_dir=tmp_path)
        for d in [date(2026, 4, 13), date(2026, 4, 15)]:
            snap = DailySnapshot(
                etf_symbol="DRAI",
                snapshot_date=d,
                fetched_at=datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc),
                source="test",
                holdings=[Holding(symbol="GLD", name="Gold", weight_pct=20.0)],
            )
            tracker.save_snapshot(snap)
        dates = tracker.list_snapshots()
        assert dates == [date(2026, 4, 13), date(2026, 4, 15)]


# ------------------------------------------------------------------
# 報告格式化測試
# ------------------------------------------------------------------

class TestFormatReport:
    def test_no_changes_report(self):
        diff = DailyDiff(
            etf_symbol="DRAI",
            from_date=date(2026, 4, 14),
            to_date=date(2026, 4, 15),
            changes=[],
        )
        report = format_diff_report(diff)
        assert "無變動" in report

    def test_changes_report(self):
        diff = DailyDiff(
            etf_symbol="DRAI",
            from_date=date(2026, 4, 14),
            to_date=date(2026, 4, 15),
            changes=[
                HoldingChange(
                    symbol="QQQ", name="Invesco QQQ",
                    change_type="added", new_weight=10.0,
                ),
                HoldingChange(
                    symbol="TLT", name="iShares 20+ Year",
                    change_type="removed", old_weight=8.0,
                ),
                HoldingChange(
                    symbol="GLD", name="SPDR Gold",
                    change_type="weight_changed",
                    old_weight=20.0, new_weight=25.0, weight_diff=5.0,
                ),
            ],
            added_count=1,
            removed_count=1,
            weight_changed_count=1,
        )
        report = format_diff_report(diff)
        assert "新增持股" in report
        assert "移除持股" in report
        assert "權重變動" in report
        assert "QQQ" in report
        assert "TLT" in report
        assert "GLD" in report
