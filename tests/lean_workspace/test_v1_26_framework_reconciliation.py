from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.framework_models import (
    V126AlgorithmFrameworkContext,
    V126PortfolioConstructionModel,
)
from lean_workspace.crypto_relative_momentum_v1_26.framework_reconciliation import (
    reconcile_framework_outputs,
)


def test_framework_reconciliation_matches_insights_and_targets(tmp_path: Path) -> None:
    context = V126AlgorithmFrameworkContext(membership=pd.DataFrame(), symbols=["AAAUSDT", "BBBUSDT"])
    expected_targets = {"AAAUSDT": 0.25, "BBBUSDT": -0.25}
    context.latest_targets = expected_targets.copy()
    insights = [
        SimpleNamespace(Symbol="AAAUSDT", Direction="Up", Weight=0.25),
        SimpleNamespace(Symbol="BBBUSDT", Direction="Down", Weight=0.25),
    ]
    portfolio_model = V126PortfolioConstructionModel(context)
    portfolio_targets = portfolio_model.CreateTargets(SimpleNamespace(), insights)

    result = reconcile_framework_outputs(
        rebalance_time=pd.Timestamp("2024-10-28T01:00:00Z"),
        expected_target_weights=expected_targets,
        insights=insights,
        portfolio_targets=portfolio_targets,
        risk_targets=[],
        report_dir=tmp_path,
    )

    assert result.status == "passed"
    assert result.first_failed_symbol is None
    assert result.output_file == tmp_path / "06_Framework对账.csv"
    assert set(result.frame["symbol"]) == {"AAAUSDT", "BBBUSDT"}
    assert set(result.frame["是否一致"]) == {True}


def test_framework_reconciliation_flags_missing_insight(tmp_path: Path) -> None:
    context = V126AlgorithmFrameworkContext(membership=pd.DataFrame(), symbols=["AAAUSDT", "BBBUSDT"])
    context.latest_targets = {"AAAUSDT": 0.25, "BBBUSDT": -0.25}
    insights = [SimpleNamespace(Symbol="AAAUSDT", Direction="Up", Weight=0.25)]
    portfolio_targets = V126PortfolioConstructionModel(context).CreateTargets(SimpleNamespace(), insights)

    result = reconcile_framework_outputs(
        rebalance_time=pd.Timestamp("2024-10-28T01:00:00Z"),
        expected_target_weights={"AAAUSDT": 0.25, "BBBUSDT": -0.25},
        insights=insights,
        portfolio_targets=portfolio_targets,
        risk_targets=[],
        report_dir=tmp_path,
    )

    assert result.status == "failed"
    assert result.first_failed_symbol == "BBBUSDT"
    row = result.frame.loc[result.frame["symbol"] == "BBBUSDT"].iloc[0]
    assert row["差异类型"] == "缺少Insight"
    assert row["是否一致"] == False


def test_framework_reconciliation_records_risk_target_modification(tmp_path: Path) -> None:
    insights = [SimpleNamespace(Symbol="BBBUSDT", Direction="Down", Weight=0.25)]
    portfolio_targets = [SimpleNamespace(Symbol="BBBUSDT", Quantity=-0.25)]
    risk_targets = [SimpleNamespace(Symbol="BBBUSDT", Quantity=0.0)]

    result = reconcile_framework_outputs(
        rebalance_time=pd.Timestamp("2024-10-28T01:00:00Z"),
        expected_target_weights={"BBBUSDT": -0.25},
        insights=insights,
        portfolio_targets=portfolio_targets,
        risk_targets=risk_targets,
        report_dir=tmp_path,
    )

    row = result.frame.iloc[0]
    assert row["Risk是否修改"] == True
    assert row["Risk目标数量"] == 0.0
    assert row["是否一致"] == False
    assert row["差异类型"] == "Risk修改目标"
