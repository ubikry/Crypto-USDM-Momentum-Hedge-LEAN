from __future__ import annotations

import pandas as pd

from lean_projects.crypto_relative_momentum_v1_26.strategy_runtime import (
    build_v1_26_runner,
    is_scheduled_rebalance_time,
)
from lean_workspace.crypto_relative_momentum_v1_26.strategy_state import V126NativeStrategyState
from tests.helpers import synthetic_market_data


def test_native_state_targets_match_parity_runner_at_rebalance_time() -> None:
    data = synthetic_market_data()
    decision_time = pd.Timestamp("2026-01-16T01:00:00Z")
    state = V126NativeStrategyState(
        market_top_n=80,
        liquidity_window_hours=24,
        momentum_lookback_hours=14 * 24,
        entry_vol_window_hours=24,
    )

    observed_targets: dict[pd.Timestamp, dict[str, float]] = {}
    for timestamp, row in data.close[data.close.index <= decision_time].iterrows():
        for symbol, close in row.items():
            state.update_bar(
                symbol=symbol,
                kline_open_time_utc=timestamp,
                close=float(close),
                quote_volume=float(data.quote_volume.loc[timestamp, symbol]),
                funding_rate=float(data.funding.loc[timestamp, symbol]),
            )

        algorithm_time = pd.Timestamp(timestamp) + pd.Timedelta(hours=1)
        if not is_scheduled_rebalance_time(
            algorithm_time,
            rebalance_timezone="Asia/Shanghai",
            rebalance_anchor_hour=9,
            rebalance_frequency_hours=24,
        ):
            continue
        decision = state.build_rebalance_targets(algorithm_time, data.membership)
        if decision.status == "ready":
            state.record_submitted_targets(decision.targets, decision.signal_time_utc)
            observed_targets[algorithm_time] = state.current_targets.copy()

    expected = build_v1_26_runner(
        fee_bps=5.0,
        market_top_n=80,
        liquidity_window_days=1,
    ).run(
        close=data.close[data.close.index <= decision_time],
        quote_volume=data.quote_volume[data.quote_volume.index <= decision_time],
        funding=data.funding[data.funding.index <= decision_time],
        membership=data.membership,
    ).weights.loc[decision_time]
    expected_targets = {
        str(symbol): round(float(weight), 12)
        for symbol, weight in expected.items()
        if abs(float(weight)) > 1e-12
    }

    assert observed_targets[decision_time] == expected_targets
