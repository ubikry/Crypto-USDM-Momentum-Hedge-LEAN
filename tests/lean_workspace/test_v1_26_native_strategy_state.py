from __future__ import annotations

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.strategy_state import V126NativeStrategyState


def test_native_state_uses_previous_hour_kline_at_scheduled_rebalance() -> None:
    state = V126NativeStrategyState(
        market_top_n=80,
        liquidity_window_hours=1,
        momentum_lookback_hours=2,
        entry_vol_window_hours=24,
    )
    membership = _membership(_symbols())

    _feed_prices(
        state,
        pd.Timestamp("2026-01-15T21:00:00Z"),
        {symbol: 100.0 for symbol in _symbols()},
    )
    _feed_prices(
        state,
        pd.Timestamp("2026-01-15T22:00:00Z"),
        {symbol: 100.0 for symbol in _symbols()},
    )
    _feed_prices(
        state,
        pd.Timestamp("2026-01-15T23:00:00Z"),
        _final_prices(),
    )
    _feed_prices(
        state,
        pd.Timestamp("2026-01-16T00:00:00Z"),
        {symbol: 100.0 for symbol in _symbols()},
    )

    decision = state.build_rebalance_targets(
        algorithm_time_utc=pd.Timestamp("2026-01-16T01:00:00Z"),
        membership=membership,
    )

    assert decision.status == "ready"
    assert decision.algorithm_time_utc == pd.Timestamp("2026-01-16T01:00:00Z")
    assert decision.signal_time_utc == pd.Timestamp("2026-01-16T00:00:00Z")
    assert decision.targets == {
        "S97USDT": 0.0625,
        "S96USDT": 0.0625,
        "S95USDT": 0.0625,
        "S94USDT": 0.0625,
        "S93USDT": 0.0625,
        "S92USDT": 0.0625,
        "S91USDT": 0.0625,
        "S90USDT": 0.0625,
        "S10USDT": -0.0625,
        "S11USDT": -0.0625,
        "S12USDT": -0.0625,
        "S13USDT": -0.0625,
        "S14USDT": -0.0625,
        "S15USDT": -0.0625,
        "S16USDT": -0.0625,
        "S17USDT": -0.0625,
    }


def test_native_state_returns_not_ready_when_signal_kline_is_missing() -> None:
    state = V126NativeStrategyState(liquidity_window_hours=1, momentum_lookback_hours=1)
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-15T23:00:00Z"), 100.0, 1_000.0, 0.0)

    decision = state.build_rebalance_targets(
        algorithm_time_utc=pd.Timestamp("2026-01-16T01:00:00Z"),
        membership=_membership(["AAAUSDT"]),
    )

    assert decision.status == "not_ready"
    assert decision.signal_time_utc == pd.Timestamp("2026-01-16T00:00:00Z")
    assert decision.message == "缺少计划调仓对应的信号 K 线"


def test_native_state_uses_membership_only_for_liquidity_thresholds() -> None:
    state = V126NativeStrategyState(
        market_top_n=80,
        liquidity_window_hours=1,
        momentum_lookback_hours=2,
        entry_vol_window_hours=24,
        long_count=1,
        short_count=1,
    )
    active_symbols = [f"A{i}USDT" for i in range(10)]
    symbols = active_symbols + ["OUTUSDT"]
    membership = _membership(active_symbols)
    quote_volumes = {
        **{symbol: 100.0 + index * 10.0 for index, symbol in enumerate(active_symbols)},
        "OUTUSDT": 1000.0,
    }

    _feed_prices(
        state,
        pd.Timestamp("2026-01-15T21:00:00Z"),
        {symbol: 100.0 for symbol in symbols},
        quote_volumes=quote_volumes,
    )
    _feed_prices(
        state,
        pd.Timestamp("2026-01-15T22:00:00Z"),
        {symbol: 100.0 for symbol in symbols},
        quote_volumes=quote_volumes,
    )
    _feed_prices(
        state,
        pd.Timestamp("2026-01-15T23:00:00Z"),
        {
            **{symbol: 100.0 for symbol in symbols},
            "A9USDT": 110.0,
            "A2USDT": 90.0,
            "OUTUSDT": 200.0,
        },
        quote_volumes=quote_volumes,
    )
    _feed_prices(
        state,
        pd.Timestamp("2026-01-16T00:00:00Z"),
        {symbol: 100.0 for symbol in symbols},
        quote_volumes=quote_volumes,
    )

    decision = state.build_rebalance_targets(
        algorithm_time_utc=pd.Timestamp("2026-01-16T01:00:00Z"),
        membership=membership,
    )

    assert decision.status == "ready"
    assert decision.targets == {
        "OUTUSDT": 0.5,
        "A2USDT": -0.5,
    }


def test_native_trailing_volatility_requires_contiguous_hourly_window() -> None:
    state = V126NativeStrategyState(entry_vol_window_hours=3)
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T00:00:00Z"), 100.0, 1_000.0, 0.0)
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T01:00:00Z"), 105.0, 1_000.0, 0.0)
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T03:00:00Z"), 120.0, 1_000.0, 0.0)
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T04:00:00Z"), 130.0, 1_000.0, 0.0)

    volatility = state._trailing_volatility(pd.Timestamp("2026-01-01T04:00:00Z"))

    assert "AAAUSDT" not in volatility.index


def test_native_rolling_quote_volume_requires_contiguous_hourly_window() -> None:
    state = V126NativeStrategyState(liquidity_window_hours=3)
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T00:00:00Z"), 100.0, 1_000.0, 0.0)
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T01:00:00Z"), 100.0, 1_100.0, 0.0)
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T03:00:00Z"), 100.0, 1_200.0, 0.0)

    rolling_volume = state._rolling_daily_quote_volume("AAAUSDT", pd.Timestamp("2026-01-01T04:00:00Z"))

    assert rolling_volume is None


def test_native_entry_filter_uses_previous_planned_side_after_risk_stop() -> None:
    state = V126NativeStrategyState(entry_vol_quantile=0.50)
    state.entry_filter_targets = {"AAAUSDT": -0.5}
    state.current_targets = {}

    _, short_symbols, exclusions = state._apply_entry_filter(
        long_symbols=[],
        short_symbols=["AAAUSDT"],
        volatility=pd.Series({"AAAUSDT": 10.0, "BBBUSDT": 1.0}),
        timestamp=pd.Timestamp("2026-01-02T01:00:00Z"),
    )

    assert short_symbols == ["AAAUSDT"]
    assert exclusions == []


def test_native_signal_rows_tolerate_targets_removed_by_risk_cooldown() -> None:
    state = V126NativeStrategyState()

    rows = state._signal_rows(
        signal_time=pd.Timestamp("2026-01-02T00:00:00Z"),
        long_symbols=[],
        short_symbols=["AAAUSDT"],
        targets={},
        momentum=pd.Series({"AAAUSDT": -0.10}),
    )

    assert rows[0]["target_weight"] == 0.0


def test_native_risk_reenters_after_stop_cooldown_when_base_target_persists() -> None:
    state = V126NativeStrategyState(short_stop_cooldown_hours=1)
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T00:00:00Z"), 100.0, 1_000.0, 0.0)
    state.record_submitted_targets(
        {"AAAUSDT": -0.5},
        pd.Timestamp("2026-01-01T00:00:00Z"),
        entry_filter_targets={"AAAUSDT": -0.5},
    )
    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T01:00:00Z"), 130.0, 1_000.0, 0.0)

    stopped = state.evaluate_stops(pd.Timestamp("2026-01-01T01:00:00Z"))

    assert stopped == ["AAAUSDT"]
    assert state.current_targets == {}

    state.update_bar("AAAUSDT", pd.Timestamp("2026-01-01T02:00:00Z"), 100.0, 1_000.0, 0.0)
    state.evaluate_stops(pd.Timestamp("2026-01-01T02:00:00Z"))

    assert state.current_targets == {"AAAUSDT": -0.5}
    assert state.entry_prices["AAAUSDT"] == 130.0


def test_native_state_does_not_import_previous_batch_runner() -> None:
    import inspect
    import lean_workspace.crypto_relative_momentum_v1_26.strategy_state as strategy_state

    source = inspect.getsource(strategy_state)

    assert "V126BacktestRunner" not in source
    assert "lean_bridge" not in source
    assert "data_loader" not in source


def test_native_state_keeps_symbol_timestamps_sorted_for_lean_event_order() -> None:
    state = V126NativeStrategyState(liquidity_window_hours=3, momentum_lookback_hours=1)
    for timestamp, volume in [
        ("2024-01-01T02:00:00Z", 30.0),
        ("2024-01-01T00:00:00Z", 10.0),
        ("2024-01-01T01:00:00Z", 20.0),
    ]:
        state.update_bar("AAAUSDT", pd.Timestamp(timestamp), close=100.0, quote_volume=volume)

    assert state._bar_timestamps["AAAUSDT"] == [
        pd.Timestamp("2024-01-01T00:00:00Z"),
        pd.Timestamp("2024-01-01T01:00:00Z"),
        pd.Timestamp("2024-01-01T02:00:00Z"),
    ]
    assert state._rolling_daily_quote_volume("AAAUSDT", pd.Timestamp("2024-01-01T03:00:00Z")) == 480.0


def _symbols() -> list[str]:
    return [f"S{i:02d}USDT" for i in range(100)]


def _final_prices() -> dict[str, float]:
    prices = {symbol: 100.0 for symbol in _symbols()}
    for index in range(90, 98):
        prices[f"S{index:02d}USDT"] = 120.0 + index
    for index in range(10, 18):
        prices[f"S{index:02d}USDT"] = 80.0 + index
    return prices


def _membership(symbols: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "TopN": 80,
                "symbol": symbol,
                "effective_start": pd.Timestamp("2026-01-01T00:00:00Z"),
                "effective_end": pd.Timestamp("2026-02-01T00:00:00Z"),
                "eligible": True,
            }
            for symbol in symbols
        ]
    )


def _feed_prices(
    state: V126NativeStrategyState,
    timestamp: pd.Timestamp,
    prices: dict[str, float],
    quote_volumes: dict[str, float] | None = None,
) -> None:
    for index, (symbol, close) in enumerate(prices.items()):
        state.update_bar(
            symbol=symbol,
            kline_open_time_utc=timestamp,
            close=close,
            quote_volume=quote_volumes[symbol] if quote_volumes is not None else 1_000.0 + index * 100.0,
            funding_rate=0.0,
        )
