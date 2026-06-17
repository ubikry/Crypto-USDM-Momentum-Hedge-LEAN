from __future__ import annotations

import pandas as pd


def normalize_utc(timestamp: pd.Timestamp) -> pd.Timestamp:
    value = pd.Timestamp(timestamp)
    if value.tzinfo is None:
        return value.tz_localize("UTC")
    return value.tz_convert("UTC")


def signal_time_for_rebalance(scheduled_rebalance_time: pd.Timestamp) -> pd.Timestamp:
    return normalize_utc(scheduled_rebalance_time) - pd.Timedelta(hours=1)
