from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .strategy_runtime import V126BacktestRun, build_v1_26_runner


@dataclass(frozen=True)
class V126BacktestResult:
    weights: pd.DataFrame
    equity_curve: pd.DataFrame
    signal_weights: pd.DataFrame
    entry_filter_events: pd.DataFrame
    stop_events: pd.DataFrame


def run_v1_26_backtest(
    close: pd.DataFrame,
    quote_volume: pd.DataFrame,
    funding: pd.DataFrame,
    membership: pd.DataFrame,
    daily_quote_volume: pd.DataFrame | None = None,
    fee_bps: float = 5.0,
    market_top_n: int = 80,
    liquidity_window_days: int = 300,
    risk_start: pd.Timestamp | None = None,
    rebalance_timezone: str = "Asia/Shanghai",
    rebalance_anchor_hour: int = 9,
    rebalance_frequency_hours: int = 24,
) -> V126BacktestResult:
    run = build_v1_26_runner(
        fee_bps=fee_bps,
        market_top_n=market_top_n,
        liquidity_window_days=liquidity_window_days,
        rebalance_timezone=rebalance_timezone,
        rebalance_anchor_hour=rebalance_anchor_hour,
        rebalance_frequency_hours=rebalance_frequency_hours,
    ).run(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=membership,
        risk_start=risk_start,
        daily_quote_volume=daily_quote_volume,
    )
    return to_backtest_result(run)


def to_backtest_result(run: V126BacktestRun) -> V126BacktestResult:
    return V126BacktestResult(
        weights=run.weights,
        equity_curve=run.equity_curve,
        signal_weights=run.signal_weights,
        entry_filter_events=run.entry_filter_events,
        stop_events=run.stop_events,
    )
