from __future__ import annotations

from dataclasses import dataclass
from math import ceil

import pandas as pd

from .time_model import normalize_utc


@dataclass(frozen=True)
class EntryFilterResult:
    long_symbols: list[str]
    short_symbols: list[str]
    exclusions: pd.DataFrame


class TrailingVolatilityEntryFilter:
    def __init__(self, top_fraction: float) -> None:
        self.top_fraction = top_fraction

    def apply(
        self,
        long_symbols: list[str],
        short_symbols: list[str],
        volatility: pd.Series,
        existing_positions: set[tuple[str, str]],
        cooldowns: dict[tuple[str, str], pd.Timestamp],
        signal_time: pd.Timestamp,
    ) -> EntryFilterResult:
        timestamp = normalize_utc(signal_time)
        high_vol_symbols = self._high_volatility_symbols(volatility)
        normalized_existing = {(symbol.upper(), side.lower()) for symbol, side in existing_positions}
        normalized_cooldowns = {
            (symbol.upper(), side.lower()): normalize_utc(until) for (symbol, side), until in cooldowns.items()
        }

        kept_long, long_exclusions = self._filter_side(
            long_symbols, "long", high_vol_symbols, normalized_existing, normalized_cooldowns, timestamp
        )
        kept_short, short_exclusions = self._filter_side(
            short_symbols, "short", high_vol_symbols, normalized_existing, normalized_cooldowns, timestamp
        )
        exclusions = pd.DataFrame(long_exclusions + short_exclusions)
        if exclusions.empty:
            exclusions = self._empty_exclusions()
        return EntryFilterResult(kept_long, kept_short, exclusions)

    def _filter_side(
        self,
        symbols: list[str],
        side: str,
        high_vol_symbols: set[str],
        existing_positions: set[tuple[str, str]],
        cooldowns: dict[tuple[str, str], pd.Timestamp],
        signal_time: pd.Timestamp,
    ) -> tuple[list[str], list[dict[str, str]]]:
        kept: list[str] = []
        exclusions: list[dict[str, str]] = []
        for raw_symbol in symbols:
            symbol = raw_symbol.upper()
            key = (symbol, side)
            cooldown_until = cooldowns.get(key)
            if cooldown_until is not None and signal_time < cooldown_until:
                exclusions.append(self._exclusion(signal_time, symbol, side, "cooldown_active"))
                continue
            if symbol in high_vol_symbols and key not in existing_positions:
                exclusions.append(self._exclusion(signal_time, symbol, side, "trailing_volatility_top_5pct"))
                continue
            kept.append(symbol)
        return kept, exclusions

    def _high_volatility_symbols(self, volatility: pd.Series) -> set[str]:
        if volatility.empty or self.top_fraction <= 0:
            return set()
        clean = volatility.dropna().astype(float)
        if clean.empty:
            return set()
        count = max(1, ceil(len(clean) * self.top_fraction))
        top = clean.sort_values(ascending=False).head(count)
        return {str(symbol).upper() for symbol in top.index}

    @staticmethod
    def _exclusion(signal_time: pd.Timestamp, symbol: str, side: str, reason: str) -> dict[str, str]:
        return {
            "signal_time_utc": normalize_utc(signal_time).isoformat(),
            "symbol": symbol,
            "side": side,
            "event_type": "entry_filter",
            "reason": reason,
        }

    @staticmethod
    def _empty_exclusions() -> pd.DataFrame:
        return pd.DataFrame(columns=["signal_time_utc", "symbol", "side", "event_type", "reason"])
