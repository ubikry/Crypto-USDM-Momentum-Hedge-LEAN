from __future__ import annotations

import json

import pandas as pd
import pytest

from scripts.write_lean_engine_report import (
    compare_period_returns,
    extract_equity_curve,
    find_lean_engine_files,
    period_returns,
    scan_logs,
    write_report,
)


def test_extract_equity_curve_reads_lean_ohlc_series() -> None:
    result = {
        "charts": {
            "Strategy Equity": {
                "series": {
                    "Equity": {
                        "values": [
                            [1704067200, 100.0, 101.0, 99.0, 100.0],
                            [1704153600, 100.0, 112.0, 98.0, 110.0],
                        ]
                    }
                }
            }
        }
    }

    equity = extract_equity_curve(result)

    assert list(equity["权益"]) == [100.0, 110.0]
    assert list(equity["净值"]) == [1.0, 1.1]
    assert equity.index[0] == pd.Timestamp("2024-01-01 08:00:00+08:00")


def test_period_returns_calculates_yearly_and_quarterly_returns() -> None:
    equity = pd.DataFrame(
        {"权益": [100.0, 120.0, 90.0, 99.0]},
        index=pd.to_datetime(
            [
                "2024-01-01T00:00:00Z",
                "2024-03-31T00:00:00Z",
                "2024-04-01T00:00:00Z",
                "2024-12-31T00:00:00Z",
            ],
            utc=True,
        ),
    )

    annual = period_returns(equity, "Y", "年份")
    quarterly = period_returns(equity, "Q", "季度")

    assert annual.loc[0, "年份"] == "2024"
    assert annual.loc[0, "收益率"] == pytest.approx(-0.01)
    assert quarterly.loc[0, "季度"] == "2024Q1"
    assert quarterly.loc[0, "收益率"] == pytest.approx(0.2)
    assert quarterly.loc[1, "季度"] == "2024Q2"


def test_compare_period_returns_aligns_legacy_and_lean_periods() -> None:
    legacy = pd.DataFrame(
        [
            {"年份": "2024", "收益": 0.24, "最大回撤": -0.06},
            {"年份": "2025", "收益": 0.88, "最大回撤": -0.13},
        ]
    )
    lean = pd.DataFrame(
        [
            {"年份": "2024", "收益率": 0.19, "最大回撤": -0.07},
            {"年份": "2025", "收益率": 0.90, "最大回撤": -0.17},
        ]
    )

    comparison = compare_period_returns(lean, legacy, "年份")

    assert comparison.loc[0, "年份"] == "2024"
    assert comparison.loc[0, "旧研究层收益"] == 0.24
    assert comparison.loc[0, "LEAN收益"] == 0.19
    assert comparison.loc[0, "收益差异"] == pytest.approx(-0.05)
    assert comparison.loc[1, "回撤差异"] == pytest.approx(-0.04)


def test_write_report_exports_chinese_markdown_and_csvs(tmp_path) -> None:
    backtest_dir = tmp_path / "backtest"
    report_dir = tmp_path / "report"
    backtest_dir.mkdir()
    result = {
        "charts": {
            "Strategy Equity": {
                "series": {
                    "Equity": {
                        "values": [
                            [1704067200, 2000.0, 2000.0, 2000.0, 2000.0],
                            [1711929600, 2000.0, 2100.0, 1990.0, 2100.0],
                            [1735603200, 2100.0, 2200.0, 1900.0, 2200.0],
                        ]
                    }
                }
            }
        },
        "statistics": {
            "Total Orders": "2",
            "Start Equity": "2000",
            "End Equity": "2200",
            "Net Profit": "10.000%",
            "Compounding Annual Return": "8.000%",
            "Drawdown": "5.000%",
            "Sharpe Ratio": "1.23",
            "Sortino Ratio": "1.50",
            "Total Fees": "$0.00",
        },
        "runtimeStatistics": {"Volume": "$1000"},
        "state": {"Status": "Completed", "StartTime": "run-start", "EndTime": "run-end"},
        "algorithmConfiguration": {
            "startDate": "2024-01-01T00:00:00Z",
            "endDate": "2024-12-31T00:00:00Z",
            "parameters": {"strategy-profile": "v1_26"},
        },
    }
    (backtest_dir / "123.json").write_text(json.dumps(result), encoding="utf-8")
    (backtest_dir / "123-order-events.json").write_text(
        json.dumps(
            [
                {"orderId": 1, "status": "submitted", "direction": "buy"},
                {"orderId": 1, "status": "filled", "direction": "buy"},
            ]
        ),
        encoding="utf-8",
    )
    (backtest_dir / "123-log.txt").write_text(
        "Warning: Portfolio rebalance result ignored as it resulted in a single share trade recommendation minimum order",
        encoding="utf-8",
    )
    baseline_dir = tmp_path / "baseline"
    baseline_dir.mkdir()
    pd.DataFrame([{"年份": "2024", "收益": 0.08, "最大回撤": -0.04}]).to_csv(
        baseline_dir / "年度表现.csv",
        index=False,
        encoding="utf-8-sig",
    )
    pd.DataFrame([{"季度": "2024Q1", "收益": 0.05, "最大回撤": -0.02}]).to_csv(
        baseline_dir / "季度表现.csv",
        index=False,
        encoding="utf-8-sig",
    )

    outputs = write_report(backtest_dir=backtest_dir, report_dir=report_dir, baseline_report_dir=baseline_dir)

    assert {path.name for path in outputs} >= {
        "README.md",
        "年度对比.csv",
        "季度对比.csv",
        "核心指标.csv",
        "年度表现.csv",
        "季度表现.csv",
        "权益曲线.csv",
        "订单事件摘要.csv",
        "日志诊断.csv",
    }
    readme = (report_dir / "README.md").read_text(encoding="utf-8")
    assert "年度对比" in readme
    annual_comparison = pd.read_csv(report_dir / "年度对比.csv")
    assert annual_comparison.loc[0, "旧研究层收益"] == pytest.approx(0.08)
    assert "# LEAN Algorithm Framework v1.26 回测报告" in readme
    assert "期末权益：2200" in readme
    diagnostics = pd.read_csv(report_dir / "日志诊断.csv")
    assert diagnostics.loc[diagnostics["项目"] == "最小订单提示", "次数"].iloc[0] == 1


def test_find_lean_engine_files_ignores_summary_and_order_event_json(tmp_path) -> None:
    (tmp_path / "100-summary.json").write_text("{}", encoding="utf-8")
    (tmp_path / "100-order-events.json").write_text("[]", encoding="utf-8")
    result = tmp_path / "100.json"
    result.write_text("{}", encoding="utf-8")

    files = find_lean_engine_files(tmp_path)

    assert files.result_json == result
    assert files.order_events_json == tmp_path / "100-order-events.json"


def test_scan_logs_counts_known_lean_warnings(tmp_path) -> None:
    log = tmp_path / "stdout.log"
    log.write_text(
        "Order Error\n"
        "Error running backtest analysis\n"
        "Failed to shutdown python\n"
        "interest-rate.csv\n",
        encoding="utf-8",
    )

    diagnostics = scan_logs([log])

    counts = dict(zip(diagnostics["项目"], diagnostics["次数"]))
    assert counts["订单错误"] == 1
    assert counts["LEAN分析器异常"] == 1
    assert counts["Python关闭超时"] == 1
    assert counts["利率文件缺失"] == 1
