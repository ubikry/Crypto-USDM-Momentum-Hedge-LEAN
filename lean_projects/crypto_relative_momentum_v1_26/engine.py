from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .candidates import SplitLiquidityUniverseSelector
from .entry_filter import TrailingVolatilityEntryFilter
from .momentum import MomentumRanker
from .profile import StrategyProfile
from .targets import TargetBuilder
from .time_model import normalize_utc


@dataclass(frozen=True)
class SignalBuildResult:
    targets: pd.Series
    signal_rows: pd.DataFrame
    candidate_diagnostics: pd.DataFrame
    exclusions: pd.DataFrame


class V126ParityEngine:
    def __init__(
        self,
        profile: StrategyProfile,
        candidate_selector: SplitLiquidityUniverseSelector,
        momentum_ranker: MomentumRanker,
        entry_filter: TrailingVolatilityEntryFilter,
        target_builder: TargetBuilder,
    ) -> None:
        self.profile = profile
        self.candidate_selector = candidate_selector
        self.momentum_ranker = momentum_ranker
        self.entry_filter = entry_filter
        self.target_builder = target_builder

    def build_signal(
        self,
        close: pd.DataFrame,
        signal_time: pd.Timestamp,
        volatility: pd.Series,
        existing_positions: set[tuple[str, str]],
        cooldowns: dict[tuple[str, str], pd.Timestamp],
    ) -> SignalBuildResult:
        timestamp = normalize_utc(signal_time)
        candidates = self.candidate_selector.select(timestamp)
        ranks = self.momentum_ranker.rank(close, timestamp)
        long_symbols = self._select_long_symbols(candidates.long_symbols, ranks)
        short_symbols = self._select_short_symbols(candidates.short_symbols, ranks)
        filtered = self.entry_filter.apply(
            long_symbols=long_symbols,
            short_symbols=short_symbols,
            volatility=volatility,
            existing_positions=existing_positions,
            cooldowns=cooldowns,
            signal_time=timestamp,
        )
        targets = self.target_builder.build(filtered.long_symbols, filtered.short_symbols)
        return SignalBuildResult(
            targets=targets,
            signal_rows=self._build_signal_rows(timestamp, filtered.long_symbols, filtered.short_symbols, ranks, targets),
            candidate_diagnostics=self._build_candidate_diagnostics(candidates.diagnostics),
            exclusions=self._combine_exclusions(candidates.exclusions, filtered.exclusions),
        )

    def _select_long_symbols(self, symbols: list[str], ranks: pd.DataFrame) -> list[str]:
        available = ranks[ranks.index.isin([symbol.upper() for symbol in symbols])]
        selected = available.sort_values("rank", ascending=True).head(self.profile.long_count)
        return selected.index.astype(str).tolist()

    def _select_short_symbols(self, symbols: list[str], ranks: pd.DataFrame) -> list[str]:
        available = ranks[ranks.index.isin([symbol.upper() for symbol in symbols])]
        selected = available.sort_values("rank", ascending=False).head(self.profile.short_count)
        return selected.index.astype(str).tolist()

    def _build_signal_rows(
        self,
        signal_time: pd.Timestamp,
        long_symbols: list[str],
        short_symbols: list[str],
        ranks: pd.DataFrame,
        targets: pd.Series,
    ) -> pd.DataFrame:
        rows: list[dict[str, object]] = []
        for symbol in long_symbols:
            rows.append(self._signal_row(signal_time, symbol, "long", ranks, targets))
        for symbol in short_symbols:
            rows.append(self._signal_row(signal_time, symbol, "short", ranks, targets))
        return pd.DataFrame(rows)

    def _signal_row(
        self,
        signal_time: pd.Timestamp,
        symbol: str,
        side: str,
        ranks: pd.DataFrame,
        targets: pd.Series,
    ) -> dict[str, object]:
        return {
            "profile_id": self.profile.profile_id,
            "signal_time_utc": signal_time.isoformat(),
            "symbol": symbol,
            "side": side,
            "rank": int(ranks.loc[symbol, "rank"]),
            "momentum": float(ranks.loc[symbol, "momentum"]),
            "target_weight": float(targets.loc[symbol]),
        }

    @staticmethod
    def _build_candidate_diagnostics(diagnostics: dict[str, dict[str, object]]) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {"side": side, **values}
                for side, values in diagnostics.items()
            ]
        )

    @staticmethod
    def _combine_exclusions(candidate_exclusions: pd.DataFrame, entry_exclusions: pd.DataFrame) -> pd.DataFrame:
        frames = [frame for frame in [candidate_exclusions, entry_exclusions] if not frame.empty]
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True, sort=False)
