from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .portfolio_model import V126PortfolioConstructionModel
from .profile import StrategyProfile, get_strategy_profile
from .risk_model import V126RiskModel
from .signal_model import V126SignalModel


@dataclass(frozen=True)
class V126BacktestRun:
    weights: pd.DataFrame
    equity_curve: pd.DataFrame
    signal_weights: pd.DataFrame
    entry_filter_events: pd.DataFrame
    stop_events: pd.DataFrame


@dataclass(frozen=True)
class V126BacktestRunner:
    profile: StrategyProfile
    signal_model: V126SignalModel
    portfolio_model: V126PortfolioConstructionModel
    risk_model: V126RiskModel

    def run(
        self,
        close: pd.DataFrame,
        quote_volume: pd.DataFrame,
        funding: pd.DataFrame,
        membership: pd.DataFrame,
        risk_start: pd.Timestamp | None = None,
        daily_quote_volume: pd.DataFrame | None = None,
    ) -> V126BacktestRun:
        aligned_close, aligned_quote_volume, aligned_funding = align_market_data_to_rebalance_anchor(
            close=close,
            quote_volume=quote_volume,
            funding=funding,
            rebalance_timezone=self.portfolio_model.rebalance_timezone,
            rebalance_anchor_hour=self.portfolio_model.rebalance_anchor_hour,
            rebalance_frequency_hours=self.portfolio_model.rebalance_frequency_hours,
        )
        signal_weights = self.signal_model.build_hourly_targets(
            close=aligned_close,
            quote_volume=aligned_quote_volume,
            membership=membership,
            daily_quote_volume=daily_quote_volume,
        )
        scheduled_weights = self.portfolio_model.build_planned_weights(signal_weights)
        filtered_weights, entry_events = self.portfolio_model.apply_entry_filter(
            close=aligned_close,
            base_weights=scheduled_weights,
        )
        risk_close, risk_funding, risk_weights = slice_risk_window(
            close=aligned_close,
            funding=aligned_funding,
            weights=filtered_weights,
            risk_start=risk_start,
        )
        realized_weights, stop_events = self.risk_model.apply(
            close=risk_close,
            funding=risk_funding,
            base_weights=risk_weights,
        )
        equity_curve = self.risk_model.evaluate(
            close=risk_close,
            funding=risk_funding,
            weights=realized_weights,
        )
        return V126BacktestRun(
            weights=realized_weights,
            equity_curve=equity_curve,
            signal_weights=signal_weights,
            entry_filter_events=entry_events,
            stop_events=stop_events,
        )


@dataclass(frozen=True)
class V126AsOfDecisionEngine:
    runner: V126BacktestRunner
    membership: pd.DataFrame

    def required_history_hours(self, use_daily_quote_volume: bool = False) -> int:
        signal_model = self.runner.signal_model
        portfolio_model = self.runner.portfolio_model
        risk_model = self.runner.risk_model
        liquidity_hours = 0
        if not use_daily_quote_volume:
            liquidity_hours = signal_model.liquidity_window_days * 24 + 1
        return int(
            max(
                liquidity_hours,
                signal_model.lookback_hours + portfolio_model.rebalance_frequency_hours + 1,
                portfolio_model.entry_vol_window_hours + 2,
                portfolio_model.entry_block_hours + 1,
                portfolio_model.rebalance_frequency_hours + 2,
                risk_model.symbol_cooldown_hours + 1,
            )
        )

    def history_window(
        self,
        algorithm_time: pd.Timestamp,
        lookback_hours: int | None = None,
    ) -> tuple[pd.Timestamp, pd.Timestamp]:
        now = normalize_utc(pd.Timestamp(algorithm_time))
        hours = int(lookback_hours) if lookback_hours is not None else self.required_history_hours()
        return now - pd.Timedelta(hours=hours), now + pd.Timedelta(hours=1)

    def targets_at(
        self,
        close: pd.DataFrame,
        quote_volume: pd.DataFrame,
        funding: pd.DataFrame,
        algorithm_time: pd.Timestamp,
        risk_start: pd.Timestamp | None = None,
        daily_quote_volume: pd.DataFrame | None = None,
    ) -> pd.Series:
        now = normalize_utc(pd.Timestamp(algorithm_time))
        signal_time = now - pd.Timedelta(hours=1)
        normalized_close = normalize_frame_index(close).sort_index()
        normalized_quote_volume = normalize_frame_index(quote_volume).sort_index().reindex(
            index=normalized_close.index,
            columns=normalized_close.columns,
        )
        normalized_funding = normalize_frame_index(funding).sort_index().reindex(
            index=normalized_close.index,
            columns=normalized_close.columns,
            fill_value=0.0,
        )
        normalized_close = normalized_close[normalized_close.index <= now]
        normalized_quote_volume = normalized_quote_volume.reindex(
            index=normalized_close.index,
            columns=normalized_close.columns,
        )
        normalized_funding = normalized_funding.reindex(
            index=normalized_close.index,
            columns=normalized_close.columns,
            fill_value=0.0,
        )
        normalized_daily_quote_volume = None
        if daily_quote_volume is not None and not daily_quote_volume.empty:
            normalized_daily_quote_volume = normalize_frame_index(daily_quote_volume).sort_index()
            normalized_daily_quote_volume = normalized_daily_quote_volume[
                normalized_daily_quote_volume.index <= now
            ].reindex(columns=normalized_close.columns)
        if normalized_close.empty:
            raise ValueError("no framework history was available")
        if self.membership.empty:
            raise ValueError("membership is empty")
        if signal_time not in normalized_close.index:
            raise ValueError(f"missing signal bar at {signal_time.isoformat()}")

        run = self.runner.run(
            close=normalized_close,
            quote_volume=normalized_quote_volume,
            funding=normalized_funding,
            membership=self.membership,
            risk_start=risk_start,
            daily_quote_volume=normalized_daily_quote_volume,
        )
        if now not in run.weights.index:
            raise ValueError(f"no target weights generated at {now.isoformat()}")
        return run.weights.loc[now]


def build_v1_26_runner(
    fee_bps: float = 5.0,
    market_top_n: int = 80,
    liquidity_window_days: int = 300,
    rebalance_timezone: str = "Asia/Shanghai",
    rebalance_anchor_hour: int = 9,
    rebalance_frequency_hours: int = 24,
) -> V126BacktestRunner:
    profile = get_strategy_profile("v1_26")
    return V126BacktestRunner(
        profile=profile,
        signal_model=V126SignalModel(
            market_top_n=market_top_n,
            liquidity_window_days=liquidity_window_days,
        ),
        portfolio_model=V126PortfolioConstructionModel(
            rebalance_timezone=rebalance_timezone,
            rebalance_anchor_hour=rebalance_anchor_hour,
            rebalance_frequency_hours=rebalance_frequency_hours,
        ),
        risk_model=V126RiskModel(fee_bps=fee_bps),
    )


def align_market_data_to_rebalance_anchor(
    close: pd.DataFrame,
    quote_volume: pd.DataFrame,
    funding: pd.DataFrame,
    rebalance_timezone: str,
    rebalance_anchor_hour: int,
    rebalance_frequency_hours: int,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    close = normalize_frame_index(close).sort_index()
    quote_volume = normalize_frame_index(quote_volume).sort_index().reindex(index=close.index, columns=close.columns)
    funding = normalize_frame_index(funding).sort_index().reindex(index=close.index, columns=close.columns, fill_value=0.0)
    aligned_index = [
        timestamp
        for timestamp in close.index
        if is_signal_kline_time_for_rebalance(
            timestamp,
            rebalance_timezone=rebalance_timezone,
            rebalance_anchor_hour=rebalance_anchor_hour,
            rebalance_frequency_hours=rebalance_frequency_hours,
        )
    ]
    if not aligned_index:
        raise ValueError(
            "No signal K-line found for rebalance anchor "
            f"{rebalance_anchor_hour}:00 {rebalance_timezone}"
        )
    start = pd.Timestamp(aligned_index[0])
    return close.loc[start:].copy(), quote_volume.loc[start:].copy(), funding.loc[start:].copy()


def slice_risk_window(
    close: pd.DataFrame,
    funding: pd.DataFrame,
    weights: pd.DataFrame,
    risk_start: pd.Timestamp | None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if risk_start is None:
        return close, funding, weights
    start = normalize_utc(pd.Timestamp(risk_start))
    risk_close = close[close.index >= start]
    risk_funding = funding.reindex(index=risk_close.index, columns=risk_close.columns, fill_value=0.0)
    risk_weights = weights.reindex(index=risk_close.index, columns=risk_close.columns, fill_value=0.0)
    return risk_close, risk_funding, risk_weights


def normalize_frame_index(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    index = pd.DatetimeIndex(result.index)
    if index.tz is None:
        result.index = index.tz_localize("UTC")
    else:
        result.index = index.tz_convert("UTC")
    return result


def is_signal_kline_time_for_rebalance(
    signal_time: pd.Timestamp,
    rebalance_timezone: str,
    rebalance_anchor_hour: int,
    rebalance_frequency_hours: int,
    signal_lag_hours: int = 1,
) -> bool:
    execution_time = normalize_utc(signal_time) + pd.Timedelta(hours=signal_lag_hours)
    return is_scheduled_rebalance_time(
        execution_time,
        rebalance_timezone=rebalance_timezone,
        rebalance_anchor_hour=rebalance_anchor_hour,
        rebalance_frequency_hours=rebalance_frequency_hours,
    )


def is_scheduled_rebalance_time(
    timestamp: pd.Timestamp,
    rebalance_timezone: str,
    rebalance_anchor_hour: int,
    rebalance_frequency_hours: int,
) -> bool:
    local = normalize_utc(timestamp).tz_convert(rebalance_timezone)
    if local.minute != 0 or local.second != 0 or local.microsecond != 0:
        return False
    anchor = local.normalize() + pd.Timedelta(hours=rebalance_anchor_hour)
    hours_from_anchor = int((local - anchor) / pd.Timedelta(hours=1))
    return hours_from_anchor % rebalance_frequency_hours == 0


def normalize_utc(value: pd.Timestamp) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")
