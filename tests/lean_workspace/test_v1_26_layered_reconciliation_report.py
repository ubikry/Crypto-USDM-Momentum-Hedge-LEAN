from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import json

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.artifact_reconciliation import (
    reconcile_engine_backtest_artifact,
    reconcile_target_alignment_artifact,
    summarize_order_events,
)
from lean_workspace.crypto_relative_momentum_v1_26.reconciliation_report import (
    ReconciliationReportInput,
    write_reconciliation_report,
)
from scripts.run_lean_v1_26_layered_reconciliation import (
    first_failed_layer,
    main as reconciliation_cli_main,
    next_action_for_first_failed_layer,
)


def test_write_reconciliation_report_exports_readme_breakpoint_and_diff_files(tmp_path: Path) -> None:
    report_input = ReconciliationReportInput(
        report_dir=tmp_path,
        layer_status={
            "L0": "passed",
            "L1": "passed",
            "L2": "passed",
            "L3": "passed",
            "L4": "passed",
            "L5": "passed",
            "L6": "failed",
            "L7": "pending",
            "L8": "pending",
        },
        first_failed_layer="L6",
        breakpoint_message="L5 通过，L6 失败：PortfolioConstruction 未生成 PortfolioTarget。",
        next_action="检查 PortfolioConstructionModel 的 target 生成语义。",
        evidence_files={"L5": tmp_path / "05_目标权重对账.csv", "L6": tmp_path / "06_Framework对账.csv"},
        diff_rows=pd.DataFrame(
            [
                {
                    "层级": "L6",
                    "symbol": "AAAUSDT",
                    "差异类型": "缺少PortfolioTarget",
                }
            ]
        ),
    )

    outputs = write_reconciliation_report(report_input)

    assert outputs["README"].exists()
    assert outputs["断点摘要"].exists()
    assert outputs["差异清单"].exists()
    readme = outputs["README"].read_text(encoding="utf-8")
    assert "每层状态" in readme
    assert "第一失败层级：`L6`" in readme
    assert "2024Q4 exposure 为 0" in readme
    assert "PortfolioConstruction 未生成 PortfolioTarget" in readme
    breakpoint = pd.read_csv(outputs["断点摘要"])
    assert breakpoint.loc[0, "第一失败层级"] == "L6"
    diffs = pd.read_csv(outputs["差异清单"])
    assert diffs.loc[0, "差异类型"] == "缺少PortfolioTarget"


def test_layered_reconciliation_cli_writes_initial_report(tmp_path: Path) -> None:
    reconciliation_cli_main(["--project-root", ".", "--report-dir", str(tmp_path)])

    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "LEAN v1.26 分层对账报告" in readme
    assert "第一失败层级：`L0`" in readme
    breakpoint = pd.read_csv(tmp_path / "断点摘要.csv")
    assert breakpoint.loc[0, "第一失败层级"] == "L0"


def test_first_failed_layer_ignores_diagnostic_layers() -> None:
    assert (
        first_failed_layer(
            {
                "L0": "passed",
                "L1": "passed",
                "L2": "passed",
                "L3": "passed",
                "L4": "passed",
                "L5": "passed",
                "L6": "passed",
                "L7": "diagnostic",
                "L8": "failed",
            }
        )
        == "L8"
    )


def test_next_action_moves_to_full_report_when_all_layers_pass() -> None:
    assert "全样本" in next_action_for_first_failed_layer(None)
    assert "年度/季度" in next_action_for_first_failed_layer(None)


def test_layered_reconciliation_cli_runs_as_script(tmp_path: Path) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "scripts/run_lean_v1_26_layered_reconciliation.py",
            "--project-root",
            ".",
            "--report-dir",
            str(tmp_path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert (tmp_path / "README.md").exists()


def test_layered_reconciliation_cli_uses_target_alignment_artifact(tmp_path: Path) -> None:
    target_alignment_dir = tmp_path / "target_alignment"
    target_alignment_dir.mkdir()
    (target_alignment_dir / "对齐摘要.csv").write_text(
        "max_abs_diff,mismatch_count,timestamp_count,symbol_count,tolerance\n"
        "0.0,0,584,653,1e-12\n",
        encoding="utf-8",
    )
    (target_alignment_dir / "差异明细.csv").write_text("", encoding="utf-8")
    pd.DataFrame(
        [{"调仓执行时间": "2024-10-28T01:00:00+00:00", "symbol": "AAAUSDT", "是否候选": True}]
    ).to_csv(target_alignment_dir / "AF候选池.csv", index=False)
    pd.DataFrame(
        [{"调仓执行时间": "2024-10-28T01:00:00+00:00", "symbol": "AAAUSDT", "特征名称": "momentum", "特征值": 0.1}]
    ).to_csv(target_alignment_dir / "AF特征值.csv", index=False)
    pd.DataFrame(
        [{"调仓执行时间": "2024-10-28T01:00:00+00:00", "symbol": "AAAUSDT", "动量值": 0.1, "排名": 1, "分位": 1.0, "方向": "long"}]
    ).to_csv(target_alignment_dir / "AF排名与分组.csv", index=False)

    report_dir = tmp_path / "report"
    reconciliation_cli_main(
        [
            "--project-root",
            ".",
            "--report-dir",
            str(report_dir),
            "--target-alignment-dir",
            str(target_alignment_dir),
        ]
    )

    readme = (report_dir / "README.md").read_text(encoding="utf-8")
    assert "# LEAN v1.26 分层对账报告" in readme
    assert "| L5 | 目标权重 | passed |" in readme
    assert "| L1 | 候选池 | diagnostic |" in readme
    assert "| L2 | 特征值 | diagnostic |" in readme
    assert "| L3 | 排名与分组 | diagnostic |" in readme
    assert "目标权重最大绝对差异 0.0" in readme
    assert "AF 单边诊断已接入 L1-L3" in readme
    assert (report_dir / "01_候选池对账.csv").exists()
    assert (report_dir / "02_特征值对账.csv").exists()
    assert (report_dir / "03_排名与分组对账.csv").exists()
    assert (report_dir / "05_目标权重对账.csv").exists()
    breakpoint = pd.read_csv(report_dir / "断点摘要.csv")
    assert breakpoint.loc[0, "第一失败层级"] == "L0"


def test_layered_reconciliation_cli_uses_engine_backtest_artifact(tmp_path: Path) -> None:
    engine_dir = tmp_path / "engine"
    engine_dir.mkdir()
    (engine_dir / "123-order-events.json").write_text(
        json.dumps(
            [
                {
                    "symbolValue": "AAAUSDT",
                    "time": 1736056800.0,
                    "status": "submitted",
                    "direction": "buy",
                    "quantity": 1.0,
                    "fillQuantity": 0.0,
                },
                {
                    "symbolValue": "AAAUSDT",
                    "time": 1736056800.0,
                    "status": "filled",
                    "direction": "buy",
                    "quantity": 1.0,
                    "fillQuantity": 1.0,
                    "fillPrice": 10.0,
                },
            ]
        ),
        encoding="utf-8",
    )
    (engine_dir / "123-log.txt").write_text("minimum order warning\n", encoding="utf-8")
    (engine_dir / "123.json").write_text(
        json.dumps(
            {
                "charts": {
                    "Exposure": {
                        "series": {
                            "Base - Long Ratio": {
                                "values": [[1735689600, 0.0], [1736121600, 0.5]]
                            },
                            "Base - Short Ratio": {
                                "values": [[1735689600, 0.0], [1736121600, 0.0]]
                            },
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    report_dir = tmp_path / "report"
    reconciliation_cli_main(
        [
            "--project-root",
            ".",
            "--report-dir",
            str(report_dir),
            "--engine-backtest-dir",
            str(engine_dir),
        ]
    )

    readme = (report_dir / "README.md").read_text(encoding="utf-8")
    assert "Engine exposure 首次非零时间 2025-01-06T00:00:00+00:00" in readme
    assert "| L7 | 订单与成交 | passed |" in readme
    assert "| L8 | 持仓与PNL | failed |" in readme
    assert (report_dir / "07_订单与成交对账.csv").exists()
    exposure = pd.read_csv(report_dir / "08_持仓与PNL对账.csv")
    assert exposure.loc[0, "检查项"] == "首次非零 exposure"


def test_engine_backtest_artifact_uses_filled_order_time_as_execution_fact(tmp_path: Path) -> None:
    engine_dir = tmp_path / "engine"
    engine_dir.mkdir()
    (engine_dir / "123-order-events.json").write_text(
        json.dumps(
            [
                {
                    "symbolValue": "AAAUSDT",
                    "time": 1730073600.0,
                    "status": "submitted",
                    "direction": "buy",
                    "quantity": 1.0,
                    "fillQuantity": 0.0,
                },
                {
                    "symbolValue": "AAAUSDT",
                    "time": 1730073600.0,
                    "status": "filled",
                    "direction": "buy",
                    "quantity": 1.0,
                    "fillQuantity": 1.0,
                    "fillPrice": 10.0,
                },
            ]
        ),
        encoding="utf-8",
    )
    (engine_dir / "123-log.txt").write_text("", encoding="utf-8")
    (engine_dir / "123.json").write_text(
        json.dumps(
            {
                "charts": {
                    "Exposure": {
                        "series": {
                            "Base - Long Ratio": {
                                "values": [[1730073600, 0.0], [1730131200, 0.5]]
                            }
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    result = reconcile_engine_backtest_artifact(
        engine_dir,
        tmp_path / "report",
        expected_first_rebalance_utc="2024-10-28T01:00:00+00:00",
    )

    assert result.layer_status["L8"] == "passed"
    assert result.diff_rows.empty
    assert any("首批成交时间" in note for note in result.breakpoint_notes)
    l8_frame = pd.read_csv(tmp_path / "report" / "08_持仓与PNL对账.csv")
    exposure_row = l8_frame.loc[l8_frame["检查项"] == "首次非零 exposure"].iloc[0]
    assert exposure_row["差异分类"] == "Exposure图表采样延迟，首批成交时间已覆盖"
    fill_row = l8_frame.loc[l8_frame["检查项"] == "首批成交时间"].iloc[0]
    assert fill_row["是否一致"] == True


def test_engine_backtest_artifact_marks_clean_order_events_as_passed(tmp_path: Path) -> None:
    engine_dir = tmp_path / "engine"
    engine_dir.mkdir()
    (engine_dir / "123-order-events.json").write_text(
        json.dumps(
            [
                {"orderId": 1, "time": 1730073600.0, "status": "submitted", "quantity": 1.0},
                {
                    "orderId": 1,
                    "time": 1730073600.0,
                    "status": "filled",
                    "quantity": 1.0,
                    "fillQuantity": 1.0,
                    "fillPrice": 10.0,
                },
            ]
        ),
        encoding="utf-8",
    )
    (engine_dir / "123-log.txt").write_text("", encoding="utf-8")
    (engine_dir / "123.json").write_text(
        json.dumps({"charts": {"Exposure": {"series": {"Base": {"values": [[1730073600, 0.5]]}}}}}),
        encoding="utf-8",
    )

    result = reconcile_engine_backtest_artifact(
        engine_dir,
        tmp_path / "report",
        expected_first_rebalance_utc="2024-10-28T01:00:00+00:00",
    )

    assert result.layer_status["L7"] == "passed"


def test_engine_backtest_artifact_uses_expected_order_artifact_when_present(tmp_path: Path) -> None:
    engine_dir = tmp_path / "engine"
    engine_dir.mkdir()
    (engine_dir / "123-order-events.json").write_text(
        json.dumps(
            [
                {
                    "orderId": 1,
                    "symbolValue": "AAAUSDT",
                    "time": 1730073600.0,
                    "status": "submitted",
                    "quantity": 10.0,
                    "direction": "buy",
                },
                {
                    "orderId": 1,
                    "symbolValue": "AAAUSDT",
                    "time": 1730073600.0,
                    "status": "filled",
                    "quantity": 10.0,
                    "fillQuantity": 10.0,
                    "fillPrice": 12.0,
                    "direction": "buy",
                },
            ]
        ),
        encoding="utf-8",
    )
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "当前持仓数量": 0.0,
                "目标持仓数量": 10.0,
                "应下单数量": 10.0,
            }
        ]
    ).to_csv(engine_dir / "expected-orders.csv", index=False)
    (engine_dir / "123-log.txt").write_text("", encoding="utf-8")
    (engine_dir / "123.json").write_text(
        json.dumps({"charts": {"Exposure": {"series": {"Base": {"values": [[1730073600, 0.5]]}}}}}),
        encoding="utf-8",
    )

    result = reconcile_engine_backtest_artifact(
        engine_dir,
        tmp_path / "report",
        expected_first_rebalance_utc="2024-10-28T01:00:00+00:00",
    )

    assert result.layer_status["L7"] == "passed"
    order_frame = pd.read_csv(tmp_path / "report" / "07_订单与成交对账.csv")
    assert order_frame.loc[0, "symbol"] == "AAAUSDT"
    assert order_frame.loc[0, "差异类型"] == "一致"


def test_engine_backtest_artifact_keeps_l7_diffs_when_l8_passes(tmp_path: Path) -> None:
    engine_dir = tmp_path / "engine"
    engine_dir.mkdir()
    (engine_dir / "123-order-events.json").write_text(
        json.dumps(
            [
                {
                    "orderId": 1,
                    "symbolValue": "AAAUSDT",
                    "time": 1730073600.0,
                    "status": "filled",
                    "quantity": -10.0,
                    "fillQuantity": -10.0,
                    "fillPrice": 12.0,
                    "direction": "sell",
                }
            ]
        ),
        encoding="utf-8",
    )
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "当前持仓数量": 0.0,
                "目标持仓数量": 10.0,
                "应下单数量": 10.0,
            }
        ]
    ).to_csv(engine_dir / "expected-orders.csv", index=False)
    (engine_dir / "123-log.txt").write_text("", encoding="utf-8")
    (engine_dir / "123.json").write_text(
        json.dumps({"charts": {"Exposure": {"series": {"Base": {"values": [[1730073600, 0.5]]}}}}}),
        encoding="utf-8",
    )

    result = reconcile_engine_backtest_artifact(
        engine_dir,
        tmp_path / "report",
        expected_first_rebalance_utc="2024-10-28T01:00:00+00:00",
    )

    assert result.layer_status["L7"] == "failed"
    assert result.layer_status["L8"] == "passed"
    assert "L7" in set(result.diff_rows["层级"])
    assert "订单方向相反" in set(result.diff_rows["差异类型"])


def test_engine_backtest_artifact_appends_l8_equity_accounting_attribution(tmp_path: Path) -> None:
    engine_dir = tmp_path / "engine"
    engine_dir.mkdir()
    t0 = pd.Timestamp("2024-10-28T00:00:00Z").timestamp()
    t1 = pd.Timestamp("2024-10-28T01:00:00Z").timestamp()
    (engine_dir / "123-order-events.json").write_text(
        json.dumps(
            [
                {"orderId": 1, "time": t0, "status": "submitted", "quantity": 1.0},
                {"orderId": 1, "time": t0, "status": "filled", "quantity": 1.0, "fillQuantity": 1.0, "fillPrice": 10.0},
            ]
        ),
        encoding="utf-8",
    )
    (engine_dir / "123-log.txt").write_text("", encoding="utf-8")
    (engine_dir / "123.json").write_text(
        json.dumps(
            {
                "charts": {
                    "Strategy Equity": {
                        "series": {
                            "Equity": {
                                "values": [[t0, 2000.0], [t1, 2200.0]]
                            }
                        }
                    },
                    "Exposure": {
                        "series": {
                            "Base": {"values": [[t0, 0.5], [t1, 0.5]]}
                        }
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    pd.DataFrame(
        [
            {"时间": "2024-10-28T00:00:00+00:00", "equity": 1.0},
            {"时间": "2024-10-28T01:00:00+00:00", "equity": 1.05},
        ]
    ).to_csv(legacy_dir / "净值曲线.csv", index=False)

    result = reconcile_engine_backtest_artifact(
        engine_dir,
        tmp_path / "report",
        expected_first_rebalance_utc="2024-10-28T01:00:00+00:00",
        legacy_report_dir=legacy_dir,
    )

    assert result.layer_status["L8"] == "passed"
    l8_frame = pd.read_csv(tmp_path / "report" / "08_持仓与PNL对账.csv")
    assert "最终净值差异" in set(l8_frame["检查项"])
    assert "最大绝对净值差异" in set(l8_frame["检查项"])
    final_row = l8_frame.loc[l8_frame["检查项"] == "最终净值差异"].iloc[0]
    assert final_row["差异分类"] == "执行与会计口径差异"
    assert final_row["是否一致"] == True


def test_layered_reconciliation_cli_passes_legacy_report_dir_to_l8(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    engine_dir = tmp_path / "engine"
    engine_dir.mkdir()
    t0 = pd.Timestamp("2024-10-28T00:00:00Z").timestamp()
    t1 = pd.Timestamp("2024-10-28T01:00:00Z").timestamp()
    (engine_dir / "123-order-events.json").write_text(
        json.dumps(
            [
                {"orderId": 1, "time": t0, "status": "submitted", "quantity": 1.0},
                {"orderId": 1, "time": t0, "status": "filled", "quantity": 1.0, "fillQuantity": 1.0, "fillPrice": 10.0},
            ]
        ),
        encoding="utf-8",
    )
    (engine_dir / "123-log.txt").write_text("", encoding="utf-8")
    (engine_dir / "123.json").write_text(
        json.dumps(
            {
                "charts": {
                    "Strategy Equity": {"series": {"Equity": {"values": [[t0, 2000.0], [t1, 2200.0]]}}},
                    "Exposure": {"series": {"Base": {"values": [[t0, 0.5], [t1, 0.5]]}}},
                }
            }
        ),
        encoding="utf-8",
    )
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    pd.DataFrame(
        [
            {"时间": "2024-10-28T00:00:00+00:00", "equity": 1.0},
            {"时间": "2024-10-28T01:00:00+00:00", "equity": 1.05},
        ]
    ).to_csv(legacy_dir / "净值曲线.csv", index=False)

    report_dir = tmp_path / "report"
    reconciliation_cli_main(
        [
            "--project-root",
            str(project_root),
            "--report-dir",
            str(report_dir),
            "--engine-backtest-dir",
            str(engine_dir),
            "--legacy-report-dir",
            str(legacy_dir),
        ]
    )

    l8_frame = pd.read_csv(report_dir / "08_持仓与PNL对账.csv")
    assert "最终净值差异" in set(l8_frame["检查项"])


def test_layered_reconciliation_cli_uses_l0_data_artifact(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    raw_kline_dir = project_root / "data" / "raw" / "klines" / "1h"
    raw_funding_dir = project_root / "data" / "raw" / "funding"
    raw_kline_dir.mkdir(parents=True)
    raw_funding_dir.mkdir(parents=True)
    index = pd.to_datetime(["2024-10-28T00:00:00Z", "2024-10-28T01:00:00Z"])
    later_index = pd.to_datetime(["2024-11-01T00:00:00Z"])
    pd.DataFrame(
        {
            "open_time": index,
            "close": [10.0, 11.0],
            "quote_asset_volume": [1000.0, 1100.0],
        }
    ).to_parquet(raw_kline_dir / "AAAUSDT.parquet")
    pd.DataFrame(
        {
            "funding_time": index,
            "fundingRate": [0.001, 0.0],
        }
    ).to_parquet(raw_funding_dir / "AAAUSDT.parquet")
    pd.DataFrame(
        {
            "open_time": later_index,
            "close": [20.0],
            "quote_asset_volume": [2000.0],
        }
    ).to_parquet(raw_kline_dir / "BBBUSDT.parquet")

    lean_data_dir = tmp_path / "lean_data"
    hourly_dir = lean_data_dir / "usdm_hourly"
    hourly_dir.mkdir(parents=True)
    (lean_data_dir / "symbols.csv").write_text("symbol\nAAAUSDT\nBBBUSDT\n", encoding="utf-8")
    (hourly_dir / "AAAUSDT.csv").write_text(
        "open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate\n"
        "2024-10-28T00:00:00Z,2024-10-28T01:00:00Z,AAAUSDT,10.0,1000.0,0.001\n",
        encoding="utf-8",
    )
    (hourly_dir / "BBBUSDT.csv").write_text(
        "open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate\n"
        "2024-11-01T00:00:00Z,2024-11-01T01:00:00Z,BBBUSDT,20.0,2000.0,0.0\n",
        encoding="utf-8",
    )

    report_dir = tmp_path / "report"
    reconciliation_cli_main(
        [
            "--project-root",
            str(project_root),
            "--report-dir",
            str(report_dir),
            "--lean-data-dir",
            str(lean_data_dir),
        ]
    )

    readme = (report_dir / "README.md").read_text(encoding="utf-8")
    assert "| L0 | 时间与数据 | passed |" in readme
    assert (report_dir / "00_时间与数据对账.csv").exists()
    data = pd.read_csv(report_dir / "00_时间与数据对账.csv")
    assert data["是否一致"].tolist() == [True, True]
    assert data.loc[data["symbol"] == "BBBUSDT", "差异类型"].iloc[0] == "双方均无信号K线"
    breakpoint = pd.read_csv(report_dir / "断点摘要.csv")
    assert breakpoint.loc[0, "第一失败层级"] == "L1"


def test_l0_data_artifact_uses_target_alignment_rebalance_times(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    raw_kline_dir = project_root / "data" / "raw" / "klines" / "1h"
    raw_kline_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "open_time": pd.to_datetime(["2024-10-28T00:00:00Z", "2024-10-29T00:00:00Z"]),
            "close": [10.0, 11.0],
            "quote_asset_volume": [1000.0, 1100.0],
        }
    ).to_parquet(raw_kline_dir / "AAAUSDT.parquet")

    lean_data_dir = tmp_path / "lean_data"
    hourly_dir = lean_data_dir / "usdm_hourly"
    hourly_dir.mkdir(parents=True)
    (lean_data_dir / "symbols.csv").write_text("symbol\nAAAUSDT\n", encoding="utf-8")
    (hourly_dir / "AAAUSDT.csv").write_text(
        "open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate\n"
        "2024-10-28T00:00:00Z,2024-10-28T01:00:00Z,AAAUSDT,10.0,1000.0,0.0\n"
        "2024-10-29T00:00:00Z,2024-10-29T01:00:00Z,AAAUSDT,11.0,1100.0,0.0\n",
        encoding="utf-8",
    )

    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [
            {"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.25},
            {"时间": "2024-10-29T01:00:00Z", "AAAUSDT": 0.25},
        ]
    ).to_csv(target_alignment_dir / "期望目标权重.csv", index=False)
    pd.DataFrame(
        [
            {"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.25},
            {"时间": "2024-10-29T01:00:00Z", "AAAUSDT": 0.25},
        ]
    ).to_csv(target_alignment_dir / "原生目标权重.csv", index=False)

    report_dir = tmp_path / "report"
    reconciliation_cli_main(
        [
            "--project-root",
            str(project_root),
            "--report-dir",
            str(report_dir),
            "--lean-data-dir",
            str(lean_data_dir),
            "--target-alignment-dir",
            str(target_alignment_dir),
        ]
    )

    data = pd.read_csv(report_dir / "00_时间与数据对账.csv")
    assert set(data["调仓执行时间"]) == {
        "2024-10-28T01:00:00+00:00",
        "2024-10-29T01:00:00+00:00",
    }
    assert data["是否一致"].all()


def test_layered_reconciliation_cli_auto_uses_default_lean_data_dir(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    raw_kline_dir = project_root / "data" / "raw" / "klines" / "1h"
    raw_funding_dir = project_root / "data" / "raw" / "funding"
    raw_kline_dir.mkdir(parents=True)
    raw_funding_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "open_time": pd.to_datetime(["2024-10-28T00:00:00Z"]),
            "close": [10.0],
            "quote_asset_volume": [1000.0],
        }
    ).to_parquet(raw_kline_dir / "AAAUSDT.parquet")
    pd.DataFrame(
        {
            "funding_time": pd.to_datetime(["2024-10-28T00:00:00Z"]),
            "fundingRate": [0.001],
        }
    ).to_parquet(raw_funding_dir / "AAAUSDT.parquet")

    lean_data_dir = project_root / "lean_workspace" / "data" / "custom" / "crypto-relative-momentum-v1-26"
    hourly_dir = lean_data_dir / "usdm_hourly"
    hourly_dir.mkdir(parents=True)
    (lean_data_dir / "symbols.csv").write_text("symbol\nAAAUSDT\n", encoding="utf-8")
    (hourly_dir / "AAAUSDT.csv").write_text(
        "open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate\n"
        "2024-10-28T00:00:00Z,2024-10-28T01:00:00Z,AAAUSDT,10.0,1000.0,0.001\n",
        encoding="utf-8",
    )

    report_dir = tmp_path / "report"
    reconciliation_cli_main(
        [
            "--project-root",
            str(project_root),
            "--report-dir",
            str(report_dir),
        ]
    )

    assert (report_dir / "00_时间与数据对账.csv").exists()
    breakpoint = pd.read_csv(report_dir / "断点摘要.csv")
    assert breakpoint.loc[0, "第一失败层级"] == "L1"


def test_layered_reconciliation_cli_does_not_auto_l0_without_legacy_raw_data(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    lean_data_dir = project_root / "lean_workspace" / "data" / "custom" / "crypto-relative-momentum-v1-26"
    hourly_dir = lean_data_dir / "usdm_hourly"
    hourly_dir.mkdir(parents=True)
    (lean_data_dir / "symbols.csv").write_text("symbol\nAAAUSDT\n", encoding="utf-8")
    (hourly_dir / "AAAUSDT.csv").write_text(
        "open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate\n"
        "2024-10-28T00:00:00Z,2024-10-28T01:00:00Z,AAAUSDT,10.0,1000.0,0.001\n",
        encoding="utf-8",
    )

    report_dir = tmp_path / "report"
    reconciliation_cli_main(
        [
            "--project-root",
            str(project_root),
            "--report-dir",
            str(report_dir),
        ]
    )

    assert not (report_dir / "00_时间与数据对账.csv").exists()
    breakpoint = pd.read_csv(report_dir / "断点摘要.csv")
    assert breakpoint.loc[0, "第一失败层级"] == "L0"


def test_order_summary_includes_first_and_last_filled_times() -> None:
    frame = summarize_order_events(
        [
            {"status": "submitted", "time": 1720000000.0},
            {"status": "filled", "time": 1736056800.0},
            {"status": "filled", "time": 1736143200.0},
        ],
        "Order Error: ids: [1], Insufficient buying power to complete orders",
    )

    row = frame.iloc[0]
    assert row["首次成交时间"] == "2025-01-05T06:00:00+00:00"
    assert row["最后成交时间"] == "2025-01-06T06:00:00+00:00"
    assert row["买力不足日志次数"] == 1


def test_target_alignment_artifact_fails_l1_when_expected_and_af_candidates_differ(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "是否候选": True,
                "候选原因": "long_candidate",
                "排除原因": "",
            }
        ]
    ).to_csv(target_alignment_dir / "期望候选池.csv", index=False)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "是否候选": False,
                "候选原因": "",
                "排除原因": "未进入流动性候选分组",
            }
        ]
    ).to_csv(target_alignment_dir / "AF候选池.csv", index=False)

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert result.layer_status["L1"] == "failed"
    assert result.evidence_files["L1"].name == "01_候选池对账.csv"
    assert result.diff_rows.loc[result.diff_rows["层级"] == "L1", "差异类型"].iloc[0] == "候选池差异"


def test_target_alignment_artifact_fails_l2_when_feature_value_diff_exceeds_tolerance(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "特征名称": "momentum",
                "特征值": 0.1,
            }
        ]
    ).to_csv(target_alignment_dir / "期望特征值.csv", index=False)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "特征名称": "momentum",
                "特征值": 0.2,
            }
        ]
    ).to_csv(target_alignment_dir / "AF特征值.csv", index=False)

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert result.layer_status["L2"] == "failed"
    assert result.evidence_files["L2"].name == "02_特征值对账.csv"
    assert result.diff_rows.loc[result.diff_rows["层级"] == "L2", "差异类型"].iloc[0] == "特征值差异"


def test_target_alignment_artifact_allows_tiny_relative_l2_feature_diff(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "特征名称": "rolling_daily_quote_volume",
                "特征值": 100_000_000.0000001,
            }
        ]
    ).to_csv(target_alignment_dir / "期望特征值.csv", index=False)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "特征名称": "rolling_daily_quote_volume",
                "特征值": 100_000_000.0000002,
            }
        ]
    ).to_csv(target_alignment_dir / "AF特征值.csv", index=False)

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert result.layer_status["L2"] == "passed"
    assert result.diff_rows.empty


def test_target_alignment_artifact_fails_l4_when_entry_filter_events_differ(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [
            {
                "时间": "2024-10-28T01:00:00+00:00",
                "合约": "AAAUSDT",
                "方向": "多头",
                "过滤原因": "开仓前波动率过高",
                "原目标权重": 0.0625,
            }
        ]
    ).to_csv(target_alignment_dir / "期望开仓过滤事件.csv", index=False)
    pd.DataFrame(columns=["signal_time_utc", "symbol", "side", "event_type", "reason"]).to_csv(
        target_alignment_dir / "AF开仓过滤事件.csv",
        index=False,
    )

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert result.layer_status["L4"] == "failed"
    assert result.evidence_files["L4"].name == "04_过滤与风控对账.csv"
    assert result.diff_rows.loc[result.diff_rows["层级"] == "L4", "差异类型"].iloc[0] == "开仓过滤事件差异"


def test_target_alignment_artifact_fails_l4_when_entry_filter_target_weights_differ(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [{"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.0}]
    ).to_csv(target_alignment_dir / "期望开仓过滤后目标权重.csv", index=False)
    pd.DataFrame(
        [{"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.0625}]
    ).to_csv(target_alignment_dir / "AF开仓过滤后目标权重.csv", index=False)

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert result.layer_status["L4"] == "failed"
    assert "开仓过滤后目标权重差异" in set(result.diff_rows["差异类型"])


def test_target_alignment_artifact_scopes_l4_entry_filter_targets_to_final_target_times(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [{"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.0625}]
    ).to_csv(target_alignment_dir / "期望目标权重.csv", index=False)
    pd.DataFrame(
        [{"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.0625}]
    ).to_csv(target_alignment_dir / "原生目标权重.csv", index=False)
    pd.DataFrame(
        [
            {"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.0625},
            {"时间": "2024-10-29T01:00:00Z", "AAAUSDT": 0.0},
        ]
    ).to_csv(target_alignment_dir / "期望开仓过滤后目标权重.csv", index=False)
    pd.DataFrame(
        [
            {"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.0625},
            {"时间": "2024-10-29T01:00:00Z", "AAAUSDT": -0.0625},
        ]
    ).to_csv(target_alignment_dir / "AF开仓过滤后目标权重.csv", index=False)

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert result.layer_status["L4"] == "passed"
    assert result.diff_rows.empty


def test_target_alignment_artifact_uses_framework_reconciliation_artifact(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "目标权重": 0.25,
                "Insight方向": "Up",
                "Insight权重": 0.25,
                "PortfolioTarget数量": 0.25,
                "PortfolioTarget估算权重": 0.25,
                "Risk是否修改": False,
                "Risk目标数量": "",
                "Risk修改原因": "",
                "差异类型": "一致",
                "是否一致": True,
            }
        ]
    ).to_csv(target_alignment_dir / "AF Framework对账.csv", index=False)

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert result.layer_status["L6"] == "passed"
    assert result.evidence_files["L6"].name == "06_Framework对账.csv"
    assert (tmp_path / "report" / "06_Framework对账.csv").exists()


def test_target_alignment_artifact_copies_signal_decision_diagnostics(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-27T01:00:00+00:00",
                "status": "not_ready",
                "message": "成交额窗口尚未准备好",
                "target_count": 0,
            },
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "status": "ready",
                "message": "",
                "target_count": 14,
            },
        ]
    ).to_csv(target_alignment_dir / "AF信号决策.csv", index=False)

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert (tmp_path / "report" / "06_信号决策诊断.csv").exists()
    assert "AF 信号决策诊断：not_ready/成交额窗口尚未准备好=1，ready/空=1。" in result.breakpoint_notes[0]


def test_target_alignment_artifact_scopes_l6_framework_rows_to_final_target_times(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [{"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.0625}]
    ).to_csv(target_alignment_dir / "期望目标权重.csv", index=False)
    pd.DataFrame(
        [{"时间": "2024-10-28T01:00:00Z", "AAAUSDT": 0.0625}]
    ).to_csv(target_alignment_dir / "原生目标权重.csv", index=False)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "目标权重": 0.0625,
                "Insight方向": "Up",
                "Insight权重": 0.0625,
                "PortfolioTarget数量": 0.0625,
                "PortfolioTarget估算权重": 0.0625,
                "Risk是否修改": False,
                "Risk目标数量": "",
                "Risk修改原因": "",
                "差异类型": "一致",
                "是否一致": True,
            },
            {
                "调仓执行时间": "2024-10-29T01:00:00+00:00",
                "symbol": "BBBUSDT",
                "目标权重": -0.0625,
                "Insight方向": "",
                "Insight权重": "",
                "PortfolioTarget数量": "",
                "PortfolioTarget估算权重": "",
                "Risk是否修改": False,
                "Risk目标数量": "",
                "Risk修改原因": "",
                "差异类型": "缺少Insight",
                "是否一致": False,
            },
        ]
    ).to_csv(target_alignment_dir / "AF Framework对账.csv", index=False)

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert result.layer_status["L6"] == "passed"
    assert result.diff_rows.empty


def test_target_alignment_artifact_fails_l3_when_ranking_or_side_differs(tmp_path: Path) -> None:
    target_alignment_dir = write_target_alignment_summary(tmp_path)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "动量值": 0.1,
                "排名": 1,
                "分位": 1.0,
                "方向": "long",
            }
        ]
    ).to_csv(target_alignment_dir / "期望排名与分组.csv", index=False)
    pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "动量值": 0.1,
                "排名": 2,
                "分位": 0.0,
                "方向": "short",
            }
        ]
    ).to_csv(target_alignment_dir / "AF排名与分组.csv", index=False)

    result = reconcile_target_alignment_artifact(target_alignment_dir, tmp_path / "report")

    assert result.layer_status["L3"] == "failed"
    assert result.evidence_files["L3"].name == "03_排名与分组对账.csv"
    assert result.diff_rows.loc[result.diff_rows["层级"] == "L3", "差异类型"].iloc[0] == "排名与分组差异"


def write_target_alignment_summary(tmp_path: Path) -> Path:
    target_alignment_dir = tmp_path / "target_alignment"
    target_alignment_dir.mkdir()
    (target_alignment_dir / "对齐摘要.csv").write_text(
        "max_abs_diff,mismatch_count,timestamp_count,symbol_count,tolerance\n"
        "0.0,0,1,1,1e-12\n",
        encoding="utf-8",
    )
    (target_alignment_dir / "差异明细.csv").write_text("", encoding="utf-8")
    return target_alignment_dir
