from __future__ import annotations

from types import SimpleNamespace

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.alpha_model import V126RelativeMomentumAlphaModel
from lean_workspace.crypto_relative_momentum_v1_26.history_windows import HistoryWindowService
from lean_workspace.crypto_relative_momentum_v1_26.profile import get_strategy_profile
from lean_workspace.crypto_relative_momentum_v1_26.universe_model import StaticUniverseSelector


def test_alpha_emits_weighted_long_and_short_insights() -> None:
    symbols = [f"S{i:02d}USDT" for i in range(20)]
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=2,
        long_count=2,
        short_count=2,
    )
    windows = HistoryWindowService(profile.liquidity_window_hours, profile.momentum_lookback_hours)
    for hour in range(5):
        timestamp = pd.Timestamp("2024-01-01T00:00:00Z") + pd.Timedelta(hours=hour)
        for index, symbol in enumerate(symbols):
            close = 100 + index + hour * (index - 10)
            windows.update(symbol, timestamp, close=close, quote_volume=1000 + index * 100, funding_rate=0.0)

    alpha = V126RelativeMomentumAlphaModel(
        profile=profile,
        universe_selector=StaticUniverseSelector(symbols),
        history_windows=windows,
    )

    insights = alpha.create_rebalance_insights(
        algorithm=SimpleNamespace(UtcTime=pd.Timestamp("2024-01-01T05:00:00Z").to_pydatetime()),
        scheduled_rebalance_time_utc=pd.Timestamp("2024-01-01T05:00:00Z"),
    )

    directions = [str(getattr(insight, "Direction", "")) for insight in insights]
    weights = [float(getattr(insight, "Weight", 0.0)) for insight in insights]
    assert len(insights) == 4
    assert sum("Up" in direction for direction in directions) == 2
    assert sum("Down" in direction for direction in directions) == 2
    assert set(weights) == {0.25}
    assert alpha.latest_decision["status"] == "ready"
    assert alpha.latest_decision["message"] == ""
    assert alpha.latest_decision["target_count"] == 4


def test_alpha_returns_no_insights_when_liquidity_window_is_not_ready() -> None:
    symbols = ["AAAUSDT", "BBBUSDT", "CCCUSDT", "DDDUSDT"]
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=1,
        long_count=1,
        short_count=1,
    )
    windows = HistoryWindowService(profile.liquidity_window_hours, profile.momentum_lookback_hours)
    for symbol in symbols:
        windows.update(symbol, pd.Timestamp("2024-01-01T00:00:00Z"), close=100, quote_volume=1000, funding_rate=0)

    alpha = V126RelativeMomentumAlphaModel(
        profile=profile,
        universe_selector=StaticUniverseSelector(symbols),
        history_windows=windows,
    )

    assert alpha.create_rebalance_insights(SimpleNamespace(), pd.Timestamp("2024-01-01T02:00:00Z")) == []
    assert alpha.latest_decision["status"] == "not_ready"
    assert alpha.latest_decision["message"] == "成交额窗口尚未准备好"
    assert alpha.latest_decision["active_symbols"] == 4
    assert alpha.latest_decision["rolling_ready"] == 0
    assert alpha.latest_decision["active_and_rolling"] == 0
    assert alpha.latest_decision["sample_symbol"] == "AAAUSDT"
    assert alpha.latest_decision["sample_window_reason"] == "insufficient_history"
    assert alpha.latest_decision["sample_expected_start"] == "2023-12-31T21:00:00+00:00"


def test_alpha_uses_active_membership_only_for_liquidity_thresholds() -> None:
    symbols = [f"S{i:02d}USDT" for i in range(20)]
    active_symbols = symbols[:10]
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=2,
        entry_vol_window_hours=24,
        long_count=2,
        short_count=2,
    )
    windows = HistoryWindowService(profile.liquidity_window_hours, profile.momentum_lookback_hours)
    for hour in range(5):
        timestamp = pd.Timestamp("2024-01-01T00:00:00Z") + pd.Timedelta(hours=hour)
        for index, symbol in enumerate(symbols):
            close = 100 + index + hour * index
            windows.update(symbol, timestamp, close=close, quote_volume=1000 + index * 100, funding_rate=0.0)

    alpha = V126RelativeMomentumAlphaModel(
        profile=profile,
        universe_selector=StaticUniverseSelector(active_symbols),
        history_windows=windows,
    )

    insights = alpha.create_rebalance_insights(SimpleNamespace(), pd.Timestamp("2024-01-01T05:00:00Z"))

    insight_symbols = {str(insight.Symbol) for insight in insights}
    assert not insight_symbols <= set(active_symbols)
    assert "S19USDT" in insight_symbols


def test_alpha_diagnostics_do_not_mark_symbol_without_signal_close_as_candidate() -> None:
    symbols = [f"S{i:02d}USDT" for i in range(20)]
    missing_signal_symbol = "S19USDT"
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=2,
        entry_vol_window_hours=24,
        long_count=2,
        short_count=2,
    )
    windows = HistoryWindowService(profile.liquidity_window_hours, profile.momentum_lookback_hours)
    for hour in range(5):
        timestamp = pd.Timestamp("2024-01-01T00:00:00Z") + pd.Timedelta(hours=hour)
        for index, symbol in enumerate(symbols):
            if symbol == missing_signal_symbol and hour == 3:
                continue
            close = 100 + index + hour * index
            windows.update(symbol, timestamp, close=close, quote_volume=1000 + index * 100, funding_rate=0.0)

    alpha = V126RelativeMomentumAlphaModel(
        profile=profile,
        universe_selector=StaticUniverseSelector(symbols),
        history_windows=windows,
    )

    alpha.create_rebalance_insights(SimpleNamespace(), pd.Timestamp("2024-01-01T05:00:00Z"))
    candidate = [
        row
        for row in alpha.latest_candidates
        if row["symbol"] == missing_signal_symbol
    ][0]

    assert candidate["是否候选"] is False


def test_alpha_blocks_new_high_volatility_entries_and_records_cooldown() -> None:
    symbols = [f"S{i:02d}USDT" for i in range(20)]
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=2,
        entry_vol_window_hours=2,
        long_count=2,
        short_count=2,
        entry_vol_quantile=0.95,
    )
    windows = HistoryWindowService(profile.liquidity_window_hours, profile.momentum_lookback_hours)
    for hour in range(5):
        timestamp = pd.Timestamp("2024-01-01T00:00:00Z") + pd.Timedelta(hours=hour)
        for index, symbol in enumerate(symbols):
            close = 100 + index + hour * index
            if symbol == "S19USDT":
                close = [100, 110, 70, 140, 200][hour]
            windows.update(symbol, timestamp, close=close, quote_volume=1000 + index * 100, funding_rate=0.0)

    alpha = V126RelativeMomentumAlphaModel(
        profile=profile,
        universe_selector=StaticUniverseSelector(symbols),
        history_windows=windows,
    )

    insights = alpha.create_rebalance_insights(SimpleNamespace(), pd.Timestamp("2024-01-01T05:00:00Z"))

    assert "S19USDT" not in {str(insight.Symbol) for insight in insights}
    assert alpha.entry_cooldowns[("S19USDT", "long")] == pd.Timestamp("2024-01-02T05:00:00Z")
    assert alpha.latest_exclusions == [
        {
            "signal_time_utc": "2024-01-01T05:00:00+00:00",
            "symbol": "S19USDT",
            "side": "long",
            "event_type": "entry_filter",
            "reason": "trailing_volatility_top_5pct",
        }
    ]
