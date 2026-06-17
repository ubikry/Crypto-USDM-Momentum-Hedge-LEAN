from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class StrategyProfile:
    profile_id: str
    market_top_n: int
    liquidity_window_hours: int
    momentum_lookback_hours: int
    entry_vol_window_hours: int
    entry_vol_quantile: float
    entry_block_hours: int
    long_count: int
    short_count: int
    long_gross: float
    short_gross: float
    short_stop_loss: float
    short_stop_cooldown_hours: int
    rebalance_timezone: str
    rebalance_anchor_hour: int

    def with_overrides(self, **values: object) -> "StrategyProfile":
        return replace(self, **values)


def get_strategy_profile(profile_id: str) -> StrategyProfile:
    normalized = profile_id.strip().lower()
    if normalized != "v1_26":
        raise ValueError(f"Unsupported strategy profile for this LEAN project: {profile_id}")
    return StrategyProfile(
        profile_id="v1_26",
        market_top_n=80,
        liquidity_window_hours=300 * 24,
        momentum_lookback_hours=14 * 24,
        entry_vol_window_hours=24,
        entry_vol_quantile=0.95,
        entry_block_hours=24,
        long_count=8,
        short_count=8,
        long_gross=0.5,
        short_gross=0.5,
        short_stop_loss=0.20,
        short_stop_cooldown_hours=24,
        rebalance_timezone="Asia/Shanghai",
        rebalance_anchor_hour=9,
    )
