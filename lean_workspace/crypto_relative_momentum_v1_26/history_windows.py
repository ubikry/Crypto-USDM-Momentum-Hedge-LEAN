from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

import numpy as np
import pandas as pd

try:
    from .time_model import normalize_utc
except ImportError:  # pragma: no cover - LEAN project-local imports
    from time_model import normalize_utc


@dataclass(frozen=True)
class HourlyWindowObservation:
    timestamp: pd.Timestamp
    close: float
    quote_volume: float
    funding_rate: float


@dataclass(frozen=True)
class WindowDiagnostic:
    symbol: str
    timestamp: pd.Timestamp
    ready: bool
    reason: str
    timestamp_count: int
    expected_start: pd.Timestamp
    expected_previous: pd.Timestamp
    actual_start: pd.Timestamp | None
    actual_previous: pd.Timestamp | None
    first_missing_timestamp: pd.Timestamp | None = None


class HistoryWindowService:
    def __init__(self, liquidity_window_hours: int, momentum_lookback_hours: int) -> None:
        self.liquidity_window_hours = int(liquidity_window_hours)
        self.momentum_lookback_hours = int(momentum_lookback_hours)
        self._observations: dict[str, list[HourlyWindowObservation]] = {}
        self._timestamps: dict[str, list[pd.Timestamp]] = {}
        self._quote_prefix_sums: dict[str, list[float]] = {}
        self._quote_prefix_nan_counts: dict[str, list[int]] = {}

    def update(
        self,
        symbol: str,
        timestamp: object,
        close: float,
        quote_volume: float,
        funding_rate: float,
    ) -> None:
        normalized_symbol = normalize_symbol(symbol)
        normalized_time = normalize_utc(timestamp)
        observation = HourlyWindowObservation(
            timestamp=normalized_time,
            close=float(close),
            quote_volume=float(quote_volume),
            funding_rate=float(funding_rate),
        )
        timestamps = self._timestamps.setdefault(normalized_symbol, [])
        observations = self._observations.setdefault(normalized_symbol, [])
        if not timestamps or normalized_time > timestamps[-1]:
            timestamps.append(normalized_time)
            observations.append(observation)
            self._append_quote_prefix(normalized_symbol, observation.quote_volume)
            return

        position = bisect_left(timestamps, normalized_time)
        if position < len(timestamps) and timestamps[position] == normalized_time:
            observations[position] = observation
        else:
            timestamps.insert(position, normalized_time)
            observations.insert(position, observation)
        self._rebuild_quote_prefixes(normalized_symbol)

    def rolling_daily_quote_volume(self, symbol: str, timestamp: object) -> float | None:
        diagnostic = self.window_diagnostic(symbol, timestamp)
        if not diagnostic.ready:
            return None
        normalized_symbol = normalize_symbol(symbol)
        normalized_time = normalize_utc(timestamp)
        timestamps = self._timestamps[normalized_symbol]
        position = bisect_left(timestamps, normalized_time)
        start = position - self.liquidity_window_hours
        prefix_sums = self._quote_prefix_sums[normalized_symbol]
        prefix_nan_counts = self._quote_prefix_nan_counts[normalized_symbol]
        if prefix_nan_counts[position] - prefix_nan_counts[start] > 0:
            return None
        return float((prefix_sums[position] - prefix_sums[start]) / self.liquidity_window_hours * 24.0)

    def momentum(self, symbol: str, timestamp: object) -> float | None:
        normalized_time = normalize_utc(timestamp)
        current = self.observation_at(symbol, normalized_time)
        previous = self.observation_at(symbol, normalized_time - pd.Timedelta(hours=self.momentum_lookback_hours))
        if current is None or previous is None or previous.close <= 0:
            return None
        return float(current.close / previous.close - 1.0)

    def trailing_volatility(self, symbol: str, timestamp: object, window_hours: int) -> float | None:
        normalized_symbol = normalize_symbol(symbol)
        normalized_time = normalize_utc(timestamp)
        timestamps = self._timestamps.get(normalized_symbol, [])
        observations = self._observations.get(normalized_symbol, [])
        position = bisect_right(timestamps, normalized_time)
        start = position - int(window_hours) - 1
        if start < 0 or position == 0:
            return None
        if timestamps[position - 1] != normalized_time:
            return None
        if timestamps[start] != normalized_time - pd.Timedelta(hours=window_hours):
            return None
        closes = [observation.close for observation in observations[start:position]]
        returns = [
            closes[index] / closes[index - 1] - 1.0
            for index in range(1, len(closes))
            if closes[index - 1] > 0
        ]
        if len(returns) != int(window_hours):
            return None
        return float(np.std(returns, ddof=1))

    def observation_at(self, symbol: str, timestamp: object) -> HourlyWindowObservation | None:
        normalized_symbol = normalize_symbol(symbol)
        normalized_time = normalize_utc(timestamp)
        timestamps = self._timestamps.get(normalized_symbol, [])
        position = bisect_left(timestamps, normalized_time)
        if position < len(timestamps) and timestamps[position] == normalized_time:
            return self._observations[normalized_symbol][position]
        return None

    def symbols(self) -> list[str]:
        return sorted(self._timestamps)

    def window_diagnostic(
        self,
        symbol: str,
        timestamp: object,
        include_missing_timestamp: bool = False,
    ) -> WindowDiagnostic:
        normalized_symbol = normalize_symbol(symbol)
        normalized_time = normalize_utc(timestamp)
        timestamps = self._timestamps.get(normalized_symbol, [])
        position = bisect_left(timestamps, normalized_time)
        expected_previous = normalized_time - pd.Timedelta(hours=1)
        expected_start = normalized_time - pd.Timedelta(hours=self.liquidity_window_hours)
        start = position - self.liquidity_window_hours
        actual_previous = timestamps[position - 1] if 0 < position <= len(timestamps) else None
        actual_start = timestamps[start] if 0 <= start < len(timestamps) else None
        if position < self.liquidity_window_hours:
            reason = "insufficient_history"
        elif actual_previous != expected_previous or actual_start != expected_start:
            reason = "missing_contiguous_hours"
        else:
            reason = "ready"
        first_missing_timestamp = None
        if include_missing_timestamp and reason == "missing_contiguous_hours":
            first_missing_timestamp = find_first_missing_hour(
                timestamps=timestamps,
                start=expected_start,
                end=expected_previous,
            )
        return WindowDiagnostic(
            symbol=normalized_symbol,
            timestamp=normalized_time,
            ready=reason == "ready",
            reason=reason,
            timestamp_count=len(timestamps),
            expected_start=expected_start,
            expected_previous=expected_previous,
            actual_start=actual_start,
            actual_previous=actual_previous,
            first_missing_timestamp=first_missing_timestamp,
        )

    def _rebuild_quote_prefixes(self, symbol: str) -> None:
        prefix_sums = [0.0]
        prefix_nan_counts = [0]
        for observation in self._observations[symbol]:
            quote_volume = observation.quote_volume
            if np.isfinite(quote_volume):
                prefix_sums.append(prefix_sums[-1] + quote_volume)
                prefix_nan_counts.append(prefix_nan_counts[-1])
            else:
                prefix_sums.append(prefix_sums[-1])
                prefix_nan_counts.append(prefix_nan_counts[-1] + 1)
        self._quote_prefix_sums[symbol] = prefix_sums
        self._quote_prefix_nan_counts[symbol] = prefix_nan_counts

    def _append_quote_prefix(self, symbol: str, quote_volume: float) -> None:
        prefix_sums = self._quote_prefix_sums.setdefault(symbol, [0.0])
        prefix_nan_counts = self._quote_prefix_nan_counts.setdefault(symbol, [0])
        if np.isfinite(quote_volume):
            prefix_sums.append(prefix_sums[-1] + float(quote_volume))
            prefix_nan_counts.append(prefix_nan_counts[-1])
        else:
            prefix_sums.append(prefix_sums[-1])
            prefix_nan_counts.append(prefix_nan_counts[-1] + 1)


def normalize_symbol(symbol: object) -> str:
    return str(getattr(symbol, "Value", symbol)).upper()


def find_first_missing_hour(
    timestamps: list[pd.Timestamp],
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.Timestamp | None:
    available = {timestamp for timestamp in timestamps if start <= timestamp <= end}
    current = start
    while current <= end:
        if current not in available:
            return current
        current += pd.Timedelta(hours=1)
    return None
