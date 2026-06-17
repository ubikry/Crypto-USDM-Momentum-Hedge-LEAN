from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

try:
    from .history_windows import normalize_symbol
    from .time_model import normalize_utc
except ImportError:  # pragma: no cover - LEAN project-local imports
    from history_windows import normalize_symbol
    from time_model import normalize_utc


@dataclass(frozen=True)
class UniverseDiagnostic:
    timestamp: pd.Timestamp
    active_count: int
    market_top_n: int


class StaticUniverseSelector:
    def __init__(self, symbols: list[str]) -> None:
        self._symbols = sorted({normalize_symbol(symbol) for symbol in symbols})

    def active_symbols(self, timestamp: object) -> list[str]:
        return list(self._symbols)


class MembershipUniverseSelector:
    def __init__(self, membership: pd.DataFrame, market_top_n: int) -> None:
        self.membership = membership.copy()
        self.market_top_n = int(market_top_n)
        self.latest_diagnostic: UniverseDiagnostic | None = None

    def active_symbols(self, timestamp: object) -> list[str]:
        if self.membership.empty:
            self.latest_diagnostic = UniverseDiagnostic(normalize_utc(timestamp), 0, self.market_top_n)
            return []
        frame = self.membership.copy()
        topn_column = find_column(frame, ["TopN"])
        symbol_column = find_column(frame, ["symbol", "合约"])
        start_column = find_column(frame, ["effective_start", "生效开始"])
        end_column = find_column(frame, ["effective_end", "生效结束"])
        eligible_column = find_column(frame, ["eligible", "是否进入该半年交易池", "是否属于TopN", "是否有本地K线"])
        normalized_time = normalize_utc(timestamp)
        topn = frame[topn_column].astype(int) == self.market_top_n
        starts = pd.to_datetime(frame[start_column], utc=True)
        ends = pd.to_datetime(frame[end_column], utc=True)
        eligible = parse_bool_series(frame[eligible_column])
        active = frame[topn & (starts <= normalized_time) & (normalized_time < ends) & eligible]
        symbols = sorted({normalize_symbol(symbol) for symbol in active[symbol_column]})
        self.latest_diagnostic = UniverseDiagnostic(normalized_time, len(symbols), self.market_top_n)
        return symbols


def parse_bool_series(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series.fillna(False)
    return series.fillna(False).astype(str).str.strip().str.lower().isin(["true", "1", "yes", "y"])


def find_column(frame: pd.DataFrame, names: list[str]) -> str:
    for name in names:
        if name in frame.columns:
            return name
    raise KeyError(f"Missing required column. Tried: {names}")
