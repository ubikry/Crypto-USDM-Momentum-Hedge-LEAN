from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from .time_model import normalize_utc


@dataclass(frozen=True)
class CandidateSelection:
    long_symbols: list[str]
    short_symbols: list[str]
    diagnostics: dict[str, dict[str, Any]]
    exclusions: pd.DataFrame


class SplitLiquidityUniverseSelector:
    def __init__(self, snapshots: pd.DataFrame) -> None:
        self.snapshots = snapshots.copy()

    def select(self, signal_time: pd.Timestamp) -> CandidateSelection:
        if self.snapshots.empty:
            return CandidateSelection([], [], self._diagnostics("", [], []), self._empty_exclusions())

        frame = self.snapshots.copy()
        frame["snapshot_time"] = pd.to_datetime(frame["snapshot_time"], utc=True)
        timestamp = normalize_utc(signal_time)
        available_times = frame.loc[frame["snapshot_time"] <= timestamp, "snapshot_time"]
        if available_times.empty:
            return CandidateSelection([], [], self._diagnostics("", [], []), self._empty_exclusions())

        selected_time = available_times.max()
        selected = frame[frame["snapshot_time"] == selected_time].copy()
        selected["side"] = selected["side"].astype(str).str.lower()
        selected["symbol"] = selected["symbol"].astype(str).str.upper()
        selected["eligible"] = selected.get("eligible", True).fillna(True).astype(bool)

        eligible = selected[selected["eligible"]]
        long_symbols = eligible.loc[eligible["side"] == "long", "symbol"].tolist()
        short_symbols = eligible.loc[eligible["side"] == "short", "symbol"].tolist()
        exclusions = self._build_exclusions(selected[~selected["eligible"]])
        source = str(selected["source"].dropna().iloc[0]) if "source" in selected and not selected["source"].dropna().empty else ""

        return CandidateSelection(
            long_symbols=long_symbols,
            short_symbols=short_symbols,
            diagnostics=self._diagnostics(source, long_symbols, short_symbols),
            exclusions=exclusions,
        )

    @staticmethod
    def _diagnostics(source: str, long_symbols: list[str], short_symbols: list[str]) -> dict[str, dict[str, Any]]:
        return {
            "long": {"candidate_count": len(long_symbols), "source": source},
            "short": {"candidate_count": len(short_symbols), "source": source},
        }

    @staticmethod
    def _build_exclusions(frame: pd.DataFrame) -> pd.DataFrame:
        if frame.empty:
            return SplitLiquidityUniverseSelector._empty_exclusions()
        reason = frame["reason"] if "reason" in frame else "ineligible"
        exclusions = pd.DataFrame(
            {
                "symbol": frame["symbol"].astype(str).str.upper(),
                "side": frame["side"].astype(str).str.lower(),
                "reason": reason.fillna("ineligible").astype(str),
                "event_type": "candidate_ineligible",
            }
        )
        return exclusions.reset_index(drop=True)

    @staticmethod
    def _empty_exclusions() -> pd.DataFrame:
        return pd.DataFrame(columns=["symbol", "side", "reason", "event_type"])
