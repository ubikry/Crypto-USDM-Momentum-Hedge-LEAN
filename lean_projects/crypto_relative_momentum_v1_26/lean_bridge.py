from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from .strategy_runtime import V126BacktestRunner, normalize_utc


@dataclass(frozen=True)
class LeanTargetDecision:
    status: str
    algorithm_time_utc: pd.Timestamp
    signal_time_utc: pd.Timestamp
    targets: pd.Series
    message: str = ""


@dataclass
class LeanMarketState:
    _close: dict[str, dict[pd.Timestamp, float]] = field(default_factory=dict)
    _quote_volume: dict[str, dict[pd.Timestamp, float]] = field(default_factory=dict)
    _funding: dict[str, dict[pd.Timestamp, float]] = field(default_factory=dict)

    def update_bar(
        self,
        symbol: str,
        timestamp: pd.Timestamp,
        close: float,
        quote_volume: float = 0.0,
        funding_rate: float = 0.0,
    ) -> None:
        normalized_symbol = normalize_symbol(symbol)
        normalized_time = normalize_utc(pd.Timestamp(timestamp))
        self._close.setdefault(normalized_symbol, {})[normalized_time] = float(close)
        self._quote_volume.setdefault(normalized_symbol, {})[normalized_time] = float(quote_volume)
        self._funding.setdefault(normalized_symbol, {})[normalized_time] = float(funding_rate)

    def update_from_slice(self, data: object, algorithm_time: pd.Timestamp) -> None:
        for symbol, bar in iter_slice_bars(data):
            timestamp = extract_timestamp(bar, algorithm_time)
            close = extract_number(bar, ["Close", "close", "Value", "value", "Price", "price"])
            if close is None:
                continue
            quote_volume = extract_number(
                bar,
                ["QuoteVolume", "quote_volume", "QuoteAssetVolume", "quote_asset_volume", "Volume", "volume"],
                default=0.0,
            )
            funding_rate = extract_number(bar, ["FundingRate", "funding_rate"], default=0.0)
            self.update_bar(
                symbol=symbol,
                timestamp=timestamp,
                close=close,
                quote_volume=quote_volume or 0.0,
                funding_rate=funding_rate or 0.0,
            )

    def frames(self) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        close = frame_from_symbol_rows(self._close)
        quote_volume = frame_from_symbol_rows(self._quote_volume).reindex(index=close.index, columns=close.columns)
        funding = frame_from_symbol_rows(self._funding).reindex(index=close.index, columns=close.columns, fill_value=0.0)
        return close, quote_volume, funding

    @property
    def latest_time(self) -> pd.Timestamp | None:
        all_times = [timestamp for rows in self._close.values() for timestamp in rows]
        if not all_times:
            return None
        return max(all_times)


@dataclass(frozen=True)
class V126LeanBridge:
    runner: V126BacktestRunner
    membership: pd.DataFrame

    def build_decision(self, state: LeanMarketState, algorithm_time: pd.Timestamp) -> LeanTargetDecision:
        now = normalize_utc(pd.Timestamp(algorithm_time))
        signal_time = now - pd.Timedelta(hours=1)
        close, quote_volume, funding = state.frames()
        empty_targets = pd.Series(dtype=float)
        if close.empty:
            return LeanTargetDecision("not_ready", now, signal_time, empty_targets, "没有可用 K 线")
        if self.membership.empty:
            return LeanTargetDecision("not_ready", now, signal_time, empty_targets, "没有候选池 membership")
        if signal_time not in close.index:
            return LeanTargetDecision("not_ready", now, signal_time, empty_targets, "缺少计划调仓对应的信号 K 线")

        run = self.runner.run(
            close=close[close.index <= now],
            quote_volume=quote_volume[quote_volume.index <= now],
            funding=funding[funding.index <= now],
            membership=self.membership,
        )
        if now not in run.weights.index:
            return LeanTargetDecision("not_ready", now, signal_time, empty_targets, "尚未生成当前调仓目标")
        return LeanTargetDecision(
            status="ready",
            algorithm_time_utc=now,
            signal_time_utc=signal_time,
            targets=run.weights.loc[now],
        )


@dataclass
class LeanTargetExecutor:
    change_threshold: float = 1e-12
    previous_targets: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))

    def execute(self, algorithm: object, targets: pd.Series) -> int:
        if targets.empty or not hasattr(algorithm, "SetHoldings"):
            return 0
        aligned_previous = self.previous_targets.reindex(targets.index, fill_value=0.0)
        changed = (targets - aligned_previous).abs() > self.change_threshold
        submitted = 0
        for symbol, weight in targets[changed].items():
            if not np.isfinite(float(weight)):
                continue
            getattr(algorithm, "SetHoldings")(str(symbol), float(weight))
            submitted += 1
        self.previous_targets = targets.copy()
        return submitted


def iter_slice_bars(data: object) -> list[tuple[str, object]]:
    if data is None:
        return []
    if isinstance(data, dict):
        return [(normalize_symbol(symbol), bar) for symbol, bar in data.items()]
    bars = getattr(data, "Bars", None)
    if bars is not None:
        if isinstance(bars, dict):
            return [(normalize_symbol(symbol), bar) for symbol, bar in bars.items()]
        items = getattr(bars, "items", None)
        if callable(items):
            return [(normalize_symbol(symbol), bar) for symbol, bar in items()]
    return []


def extract_timestamp(bar: object, fallback: pd.Timestamp) -> pd.Timestamp:
    for name in ["EndTime", "end_time", "Time", "time"]:
        if hasattr(bar, name):
            return normalize_utc(pd.Timestamp(getattr(bar, name)))
    return normalize_utc(pd.Timestamp(fallback))


def extract_number(bar: object, names: list[str], default: float | None = None) -> float | None:
    for name in names:
        if hasattr(bar, name):
            value = getattr(bar, name)
            if value is not None:
                return float(value)
        if isinstance(bar, dict) and name in bar and bar[name] is not None:
            return float(bar[name])
    return default


def frame_from_symbol_rows(rows: dict[str, dict[pd.Timestamp, float]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    columns = {symbol: pd.Series(values, dtype=float) for symbol, values in rows.items()}
    return pd.DataFrame(columns).sort_index().dropna(how="all")


def normalize_symbol(symbol: Any) -> str:
    value = getattr(symbol, "Value", symbol)
    return str(value).upper()
