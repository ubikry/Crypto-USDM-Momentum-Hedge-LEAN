from __future__ import annotations

import pandas as pd

from .time_model import normalize_utc


class MomentumRanker:
    def __init__(self, lookback_days: int) -> None:
        self.lookback_days = lookback_days

    def rank(self, close: pd.DataFrame, signal_time: pd.Timestamp) -> pd.DataFrame:
        if close.empty:
            return pd.DataFrame(columns=["symbol", "momentum", "rank"]).set_index("symbol")

        frame = close.copy()
        frame.index = pd.to_datetime(frame.index, utc=True)
        timestamp = normalize_utc(signal_time)
        start_time = timestamp - pd.Timedelta(days=self.lookback_days)
        if start_time not in frame.index or timestamp not in frame.index:
            raise ValueError(f"Missing close data for momentum window: {start_time} -> {timestamp}")

        start = frame.loc[start_time].astype(float)
        end = frame.loc[timestamp].astype(float)
        momentum = (end / start - 1.0).dropna()
        momentum = momentum.replace([float("inf"), float("-inf")], pd.NA).dropna()
        result = pd.DataFrame({"symbol": momentum.index.astype(str), "momentum": momentum.values})
        result["symbol"] = result["symbol"].str.upper()
        result["momentum"] = result["momentum"].astype(float).round(12)
        result = result.sort_values(["momentum", "symbol"], ascending=[False, True]).reset_index(drop=True)
        result["rank"] = range(1, len(result) + 1)
        return result.set_index("symbol")
