from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

try:
    from .history_windows import normalize_symbol
    from .time_model import normalize_utc
except ImportError:  # pragma: no cover - LEAN project-local imports
    from history_windows import normalize_symbol
    from time_model import normalize_utc


@dataclass
class AlignmentDiagnostics:
    rebalances: list[dict[str, object]] = field(default_factory=list)
    target_rows: list[dict[str, object]] = field(default_factory=list)

    def record_rebalance(
        self,
        scheduled_rebalance_time_utc: object,
        signal_time_utc: object,
        targets: dict[str, float],
    ) -> None:
        scheduled = normalize_utc(scheduled_rebalance_time_utc)
        signal_time = normalize_utc(signal_time_utc)
        normalized_targets = {normalize_symbol(symbol): float(weight) for symbol, weight in targets.items()}
        self.rebalances.append(
            {
                "调仓时间": scheduled.isoformat(),
                "信号时间": signal_time.isoformat(),
                "目标总仓位": float(sum(abs(weight) for weight in normalized_targets.values())),
                "目标净仓位": float(sum(normalized_targets.values())),
                "目标持仓数": int(sum(1 for weight in normalized_targets.values() if abs(weight) > 1e-12)),
                "权重变化绝对值": None,
            }
        )
        row: dict[str, object] = {"时间": signal_time.isoformat()}
        row.update(normalized_targets)
        self.target_rows.append(row)

    def rebalances_frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rebalances)

    def targets_frame(self) -> pd.DataFrame:
        if not self.target_rows:
            return pd.DataFrame()
        frame = pd.DataFrame(self.target_rows).fillna(0.0)
        symbol_columns = sorted(column for column in frame.columns if column != "时间")
        return frame[["时间", *symbol_columns]]
