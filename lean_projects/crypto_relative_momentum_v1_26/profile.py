from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StrategyProfile:
    profile_id: str
    momentum_lookback_days: int
    rebalance_frequency_hours: int
    rebalance_timezone: str
    rebalance_anchor_hour: int
    long_count: int
    short_count: int
    long_gross: float
    short_gross: float
    candidate_selector_id: str
    entry_filter_id: str
    stop_model_id: str


V1_26_PROFILE = StrategyProfile(
    profile_id="v1_26",
    momentum_lookback_days=14,
    rebalance_frequency_hours=24,
    rebalance_timezone="Asia/Shanghai",
    rebalance_anchor_hour=9,
    long_count=8,
    short_count=8,
    long_gross=0.5,
    short_gross=0.5,
    candidate_selector_id="split_liquidity",
    entry_filter_id="trailing_volatility_top_5pct",
    stop_model_id="short_fixed_20pct_1d",
)


def get_strategy_profile(profile_id: str) -> StrategyProfile:
    if profile_id == V1_26_PROFILE.profile_id:
        return V1_26_PROFILE
    raise ValueError(f"Unsupported strategy profile: {profile_id}")
