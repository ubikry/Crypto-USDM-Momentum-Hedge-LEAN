from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class SyntheticMarketData:
    close: pd.DataFrame
    quote_volume: pd.DataFrame
    funding: pd.DataFrame
    universe: pd.DataFrame
    membership: pd.DataFrame


def synthetic_market_data() -> SyntheticMarketData:
    index = pd.date_range("2026-01-01T00:00:00Z", periods=420, freq="h")
    symbols = [f"S{i:03d}USDT" for i in range(100)]
    hour = np.arange(len(index), dtype=float)
    close_columns: dict[str, pd.Series] = {}
    volume_columns: dict[str, pd.Series] = {}
    for position, symbol in enumerate(symbols):
        slope = (position - 49.5) * 0.00004
        seasonal = np.sin(hour / (position + 4.0)) * 0.01
        close = 10.0 + position + hour * slope + seasonal
        close_columns[symbol] = pd.Series(np.maximum(close, 1.0), index=index)
        volume = 1_000_000.0 + position * 50_000.0 + (hour % 24) * 100.0
        volume_columns[symbol] = pd.Series(volume, index=index)

    close_frame = pd.DataFrame(close_columns, index=index)
    quote_volume = pd.DataFrame(volume_columns, index=index)
    funding = pd.DataFrame(0.00001, index=index, columns=symbols)
    membership = pd.DataFrame(
        [
            {
                "TopN": 80,
                "symbol": symbol,
                "effective_start": index[0],
                "effective_end": index[-1] + pd.Timedelta(hours=1),
                "eligible": True,
            }
            for symbol in symbols
        ]
    )
    return SyntheticMarketData(
        close=close_frame,
        quote_volume=quote_volume,
        funding=funding,
        universe=pd.DataFrame({"symbol": symbols}),
        membership=membership,
    )
