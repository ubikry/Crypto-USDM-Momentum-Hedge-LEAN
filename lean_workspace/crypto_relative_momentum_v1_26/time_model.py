from __future__ import annotations

import pandas as pd


def normalize_utc(value: object) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def signal_time_for_rebalance(scheduled_rebalance_time_utc: object) -> pd.Timestamp:
    return normalize_utc(scheduled_rebalance_time_utc) - pd.Timedelta(hours=1)


def next_scheduled_rebalance_after(
    current_time_utc: object,
    *,
    timezone: str = "Asia/Shanghai",
    anchor_hour: int = 9,
) -> pd.Timestamp:
    current_local = normalize_utc(current_time_utc).tz_convert(timezone)
    anchor = current_local.normalize() + pd.Timedelta(hours=anchor_hour)
    if current_local >= anchor:
        anchor += pd.Timedelta(days=1)
    return anchor.tz_convert("UTC")
