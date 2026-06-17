from __future__ import annotations

import pandas as pd

from .profile import StrategyProfile


class TargetBuilder:
    def __init__(self, profile: StrategyProfile) -> None:
        self.profile = profile

    def build(self, long_symbols: list[str], short_symbols: list[str]) -> pd.Series:
        weights: dict[str, float] = {}
        long_weight = self.profile.long_gross / self.profile.long_count if self.profile.long_count else 0.0
        short_weight = -self.profile.short_gross / self.profile.short_count if self.profile.short_count else 0.0
        for symbol in long_symbols:
            weights[str(symbol).upper()] = round(long_weight, 12)
        for symbol in short_symbols:
            weights[str(symbol).upper()] = round(short_weight, 12)
        return pd.Series(weights, dtype=float)
