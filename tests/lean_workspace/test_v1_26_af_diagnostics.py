from __future__ import annotations

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.diagnostics import AlignmentDiagnostics


def test_alignment_diagnostics_exports_rebalances_and_targets() -> None:
    diagnostics = AlignmentDiagnostics()
    diagnostics.record_rebalance(
        scheduled_rebalance_time_utc=pd.Timestamp("2024-10-28T01:00:00Z"),
        signal_time_utc=pd.Timestamp("2024-10-28T00:00:00Z"),
        targets={"AAAUSDT": 0.0625, "BBBUSDT": -0.0625},
    )

    rebalances = diagnostics.rebalances_frame()
    targets = diagnostics.targets_frame()

    assert rebalances.loc[0, "调仓时间"] == "2024-10-28T01:00:00+00:00"
    assert rebalances.loc[0, "信号时间"] == "2024-10-28T00:00:00+00:00"
    assert rebalances.loc[0, "目标总仓位"] == 0.125
    assert rebalances.loc[0, "目标净仓位"] == 0.0
    assert rebalances.loc[0, "目标持仓数"] == 2
    assert list(targets.columns) == ["时间", "AAAUSDT", "BBBUSDT"]
    assert targets.loc[0, "AAAUSDT"] == 0.0625
    assert targets.loc[0, "BBBUSDT"] == -0.0625
