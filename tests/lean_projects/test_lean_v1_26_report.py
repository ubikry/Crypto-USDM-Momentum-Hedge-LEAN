from __future__ import annotations

import pandas as pd

from lean_projects.crypto_relative_momentum_v1_26.report_cli import BacktestReportInput, write_backtest_report


def test_write_backtest_report_exports_chinese_summary_and_csvs(tmp_path) -> None:
    index = pd.date_range("2026-01-01 00:00:00+00:00", periods=3, freq="h")
    equity = pd.DataFrame(
        {
            "net_return": [0.0, 0.01, -0.005],
            "turnover": [0.0, 0.5, 0.0],
            "gross_exposure": [0.0, 1.0, 1.0],
            "net_exposure": [0.0, 0.0, 0.0],
            "fee_cost": [0.0, 0.00025, 0.0],
            "funding_return": [0.0, -0.0001, 0.0002],
            "equity": [1.0, 1.01, 1.00495],
        },
        index=index,
    )
    weights = pd.DataFrame({"AAAUSDT": [0.0, 0.0625, 0.0625]}, index=index)

    files = write_backtest_report(
        BacktestReportInput(
            report_dir=tmp_path,
            start=index[0],
            end=index[-1] + pd.Timedelta(hours=1),
            close_shape=(3, 1),
            equity_curve=equity,
            weights=weights,
            signal_weights=weights,
            entry_filter_events=pd.DataFrame([{"合约": "AAAUSDT"}]),
            stop_events=pd.DataFrame([{"合约": "AAAUSDT"}]),
            data_root="fixture-root",
        )
    )

    assert {path.name for path in files} >= {
        "README.md",
        "回测指标.csv",
        "分段表现.csv",
        "年度表现.csv",
        "季度表现.csv",
        "月度表现.csv",
        "净值曲线.csv",
        "目标权重.csv",
        "信号权重.csv",
        "开仓过滤事件.csv",
        "止损事件.csv",
    }
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "# LEAN v1.26 回测报告" in readme
    assert "fixture-root" in readme
    assert "最终净值" in readme
    assert "年度摘要" in readme
    assert "季度摘要" in readme
    metrics = pd.read_csv(tmp_path / "回测指标.csv")
    assert metrics.loc[0, "最终净值"] == 1.00495
    assert metrics.loc[0, "开仓过滤次数"] == 1
    assert metrics.loc[0, "止损次数"] == 1
    annual = pd.read_csv(tmp_path / "年度表现.csv")
    quarterly = pd.read_csv(tmp_path / "季度表现.csv")
    assert annual.loc[0, "年份"] == 2026
    assert quarterly.loc[0, "季度"] == "2026Q1"
