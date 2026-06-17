from __future__ import annotations

import types

import pandas as pd

from lean_projects.crypto_relative_momentum_v1_26.lean_bridge import LeanMarketState, V126LeanBridge
from lean_projects.crypto_relative_momentum_v1_26.main import CryptoRelativeMomentumV126Algorithm
from lean_projects.crypto_relative_momentum_v1_26.strategy_runtime import build_v1_26_runner
from tests.helpers import synthetic_market_data


def test_lean_bridge_uses_accumulated_bars_to_emit_current_rebalance_targets() -> None:
    data = synthetic_market_data()
    runner = build_v1_26_runner(fee_bps=5.0, market_top_n=80, liquidity_window_days=1)
    decision_time = pd.Timestamp("2026-01-16T01:00:00Z")
    state = LeanMarketState()
    close = data.close[data.close.index <= decision_time]

    for timestamp, row in close.iterrows():
        for symbol, price in row.items():
            state.update_bar(
                symbol=symbol,
                timestamp=timestamp,
                close=float(price),
                quote_volume=float(data.quote_volume.loc[timestamp, symbol]),
                funding_rate=float(data.funding.loc[timestamp, symbol]),
            )

    decision = V126LeanBridge(runner=runner, membership=data.membership).build_decision(state, decision_time)
    expected = runner.run(
        close=data.close[data.close.index <= decision_time],
        quote_volume=data.quote_volume[data.quote_volume.index <= decision_time],
        funding=data.funding[data.funding.index <= decision_time],
        membership=data.membership,
    ).weights.loc[decision_time]

    assert decision.status == "ready"
    assert decision.algorithm_time_utc == decision_time
    assert decision.signal_time_utc == decision_time - pd.Timedelta(hours=1)
    pd.testing.assert_series_equal(decision.targets, expected)


def test_algorithm_ondata_rebalance_executes_changed_targets() -> None:
    data = synthetic_market_data()
    algorithm = CryptoRelativeMomentumV126Algorithm()
    orders: list[tuple[str, float]] = []
    algorithm.SetHoldings = lambda symbol, weight: orders.append((str(symbol), float(weight)))  # type: ignore[method-assign]
    algorithm.Time = pd.Timestamp("2026-01-16T01:00:00Z").to_pydatetime()  # type: ignore[attr-defined]

    algorithm.Initialize()
    algorithm.strategy_runner = build_v1_26_runner(fee_bps=5.0, market_top_n=80, liquidity_window_days=1)
    algorithm.SetMembership(data.membership)

    for timestamp, row in data.close[data.close.index <= pd.Timestamp(algorithm.Time)].iterrows():
        algorithm.Time = timestamp.to_pydatetime()  # type: ignore[attr-defined]
        bars = {
            symbol: types.SimpleNamespace(
                Symbol=symbol,
                EndTime=timestamp.to_pydatetime(),
                Close=float(price),
                QuoteVolume=float(data.quote_volume.loc[timestamp, symbol]),
                FundingRate=float(data.funding.loc[timestamp, symbol]),
            )
            for symbol, price in row.items()
        }
        algorithm.OnData(bars)

    algorithm.Time = pd.Timestamp("2026-01-16T01:00:00Z").to_pydatetime()  # type: ignore[attr-defined]
    algorithm.Rebalance()

    assert orders
    assert any(abs(weight) > 0 for _, weight in orders)
