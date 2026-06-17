from __future__ import annotations

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.profile import get_strategy_profile
from lean_workspace.crypto_relative_momentum_v1_26.time_model import (
    next_scheduled_rebalance_after,
    normalize_utc,
    signal_time_for_rebalance,
)
from lean_workspace.crypto_relative_momentum_v1_26.history_windows import HistoryWindowService


def test_v1_26_profile_is_fixed_named_profile() -> None:
    profile = get_strategy_profile("v1_26")

    assert profile.profile_id == "v1_26"
    assert profile.market_top_n == 80
    assert profile.liquidity_window_hours == 300 * 24
    assert profile.momentum_lookback_hours == 14 * 24
    assert profile.entry_vol_window_hours == 24
    assert profile.entry_vol_quantile == 0.95
    assert profile.entry_block_hours == 24
    assert profile.long_count == 8
    assert profile.short_count == 8
    assert profile.long_gross == 0.5
    assert profile.short_gross == 0.5
    assert profile.short_stop_loss == 0.20
    assert profile.short_stop_cooldown_hours == 24
    assert profile.rebalance_timezone == "Asia/Shanghai"
    assert profile.rebalance_anchor_hour == 9


def test_unknown_profile_is_rejected() -> None:
    try:
        get_strategy_profile("v1_25")
    except ValueError as exc:
        assert "Unsupported strategy profile" in str(exc)
    else:
        raise AssertionError("unknown profile should be rejected")


def test_shanghai_9am_rebalance_uses_previous_completed_utc_hour() -> None:
    scheduled = pd.Timestamp("2024-10-28T01:00:00Z")

    assert signal_time_for_rebalance(scheduled) == pd.Timestamp("2024-10-28T00:00:00Z")


def test_next_scheduled_rebalance_after_uses_shanghai_anchor() -> None:
    current = pd.Timestamp("2024-10-27T23:30:00Z")

    assert next_scheduled_rebalance_after(current) == pd.Timestamp("2024-10-28T01:00:00Z")


def test_normalize_utc_handles_shanghai_timestamp() -> None:
    timestamp = pd.Timestamp("2024-10-28 09:00:00", tz="Asia/Shanghai")

    assert normalize_utc(timestamp) == pd.Timestamp("2024-10-28T01:00:00Z")


def test_liquidity_window_is_ready_at_300_day_boundary() -> None:
    service = HistoryWindowService(liquidity_window_hours=300 * 24, momentum_lookback_hours=14 * 24)
    symbol = "AAAUSDT"
    start = pd.Timestamp("2024-01-01T00:00:00Z")
    for index in range(300 * 24 + 24):
        timestamp = start + pd.Timedelta(hours=index)
        service.update(symbol, timestamp, close=100 + index * 0.01, quote_volume=1000 + index, funding_rate=0.0)

    signal_time = pd.Timestamp("2024-10-28T00:00:00Z")
    calculation_time = signal_time - pd.Timedelta(hours=1)

    assert service.rolling_daily_quote_volume(symbol, calculation_time) is not None


def test_liquidity_window_reports_gap_when_required_hour_is_missing() -> None:
    service = HistoryWindowService(liquidity_window_hours=3, momentum_lookback_hours=1)
    service.update("AAAUSDT", pd.Timestamp("2024-01-01T00:00:00Z"), 100, 1000, 0)
    service.update("AAAUSDT", pd.Timestamp("2024-01-01T02:00:00Z"), 101, 1000, 0)
    service.update("AAAUSDT", pd.Timestamp("2024-01-01T03:00:00Z"), 102, 1000, 0)

    diagnostic = service.window_diagnostic(
        "AAAUSDT",
        pd.Timestamp("2024-01-01T04:00:00Z"),
        include_missing_timestamp=True,
    )

    assert diagnostic.ready is False
    assert diagnostic.reason == "missing_contiguous_hours"
    assert diagnostic.first_missing_timestamp == pd.Timestamp("2024-01-01T01:00:00Z")
