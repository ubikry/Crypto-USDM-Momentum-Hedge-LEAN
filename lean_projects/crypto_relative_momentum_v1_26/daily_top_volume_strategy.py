from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import pandas as pd


@dataclass(frozen=True)
class MarketHistoryFrame:
    close: pd.DataFrame
    quote_volume: pd.DataFrame
    daily_quote_volume: pd.DataFrame | None = None


@dataclass(frozen=True)
class DailyTopVolumeSelection:
    selection_time_utc: pd.Timestamp
    volume_window_start_utc: pd.Timestamp
    volume_window_end_utc: pd.Timestamp
    top_symbols: list[str]
    average_quote_volume: pd.Series


class FrameworkHistorySource(Protocol):
    def history(
        self,
        symbols: list[str],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> MarketHistoryFrame:
        """Return framework-provided K-line history for [start, end)."""


@dataclass
class InMemoryFrameworkHistorySource:
    close: pd.DataFrame
    quote_volume: pd.DataFrame

    def history(
        self,
        symbols: list[str],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> MarketHistoryFrame:
        normalized_start = normalize_utc(start)
        normalized_end = normalize_utc(end)
        columns = [normalize_symbol(symbol) for symbol in symbols]
        close = normalize_frame_index(self.close)
        quote_volume = normalize_frame_index(self.quote_volume)
        row_mask = (close.index >= normalized_start) & (close.index < normalized_end)
        return MarketHistoryFrame(
            close=close.loc[row_mask, columns],
            quote_volume=quote_volume.loc[row_mask, columns],
        )


@dataclass(frozen=True)
class DailyTopVolumeSelector:
    history_source: FrameworkHistorySource
    symbols: list[str]
    top_n: int = 5
    rebalance_timezone: str = "Asia/Shanghai"

    def select(self, selection_time: pd.Timestamp) -> DailyTopVolumeSelection:
        selection_time_utc = normalize_utc(selection_time)
        start, end = previous_local_day_window(selection_time_utc, self.rebalance_timezone)
        normalized_symbols = [normalize_symbol(symbol) for symbol in self.symbols]
        history = self.history_source.history(
            symbols=normalized_symbols,
            start=start,
            end=end,
        )
        quote_volume = normalize_frame_index(history.quote_volume).reindex(columns=normalized_symbols)
        average = quote_volume.mean(axis=0, skipna=True).dropna().astype(float)
        ranked = average.sort_values(ascending=False, kind="mergesort")
        ranked = ranked.loc[sorted(ranked.index, key=lambda symbol: (-ranked.loc[symbol], symbol))]
        top = ranked.head(self.top_n)
        return DailyTopVolumeSelection(
            selection_time_utc=selection_time_utc,
            volume_window_start_utc=start,
            volume_window_end_utc=end,
            top_symbols=top.index.astype(str).tolist(),
            average_quote_volume=top,
        )


def equal_weight_targets(
    selection: DailyTopVolumeSelection,
    symbols: list[str],
    gross_exposure: float = 1.0,
) -> pd.Series:
    normalized_symbols = [normalize_symbol(symbol) for symbol in symbols]
    top_symbols = [normalize_symbol(symbol) for symbol in selection.top_symbols]
    targets = pd.Series(0.0, index=normalized_symbols, dtype=float)
    if not top_symbols:
        return targets
    weight = float(gross_exposure) / len(top_symbols)
    for symbol in top_symbols:
        if symbol in targets.index:
            targets.loc[symbol] = weight
    return targets


def previous_local_day_window(
    selection_time_utc: pd.Timestamp,
    timezone: str,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    local_time = normalize_utc(selection_time_utc).tz_convert(timezone)
    local_end = local_time.normalize()
    local_start = local_end - pd.Timedelta(days=1)
    return local_start.tz_convert("UTC"), local_end.tz_convert("UTC")


def normalize_frame_index(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    index = pd.DatetimeIndex(result.index)
    if index.tz is None:
        result.index = index.tz_localize("UTC")
    else:
        result.index = index.tz_convert("UTC")
    result.columns = [normalize_symbol(symbol) for symbol in result.columns]
    return result.sort_index()


def normalize_utc(value: pd.Timestamp) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def normalize_symbol(symbol: object) -> str:
    value = getattr(symbol, "Value", symbol)
    return str(value).upper()
