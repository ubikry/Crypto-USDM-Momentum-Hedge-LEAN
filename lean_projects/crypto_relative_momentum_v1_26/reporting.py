from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class ParityReport:
    signal_rows: pd.DataFrame
    candidate_diagnostics: pd.DataFrame
    exclusions: pd.DataFrame
    stop_events: pd.DataFrame
    rebalances: pd.DataFrame
    equity: pd.DataFrame

    def to_frames(self) -> dict[str, pd.DataFrame]:
        return {
            "signal_rows": self.signal_rows,
            "candidate_diagnostics": self.candidate_diagnostics,
            "exclusions": self.exclusions,
            "stop_events": self.stop_events,
            "rebalances": self.rebalances,
            "equity": self.equity,
        }
