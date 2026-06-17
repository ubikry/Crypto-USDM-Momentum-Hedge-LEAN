from __future__ import annotations

from pathlib import Path

import pandas as pd

from lean_projects.crypto_relative_momentum_v1_26.strategy_runtime import build_v1_26_runner
from lean_workspace.crypto_relative_momentum_v1_26.export_data import export_lean_custom_dataset
from lean_workspace.crypto_relative_momentum_v1_26.alignment_report import write_target_alignment_report
from lean_workspace.crypto_relative_momentum_v1_26.target_alignment import compare_target_frames, run_native_rebalance_loop
from tests.helpers import synthetic_market_data


def test_run_native_rebalance_loop_returns_targets_matching_parity_runner() -> None:
    data = synthetic_market_data()
    decision_time = pd.Timestamp("2026-01-16T01:00:00Z")

    native = run_native_rebalance_loop(
        close=data.close[data.close.index <= decision_time],
        quote_volume=data.quote_volume[data.quote_volume.index <= decision_time],
        funding=data.funding[data.funding.index <= decision_time],
        membership=data.membership,
        liquidity_window_hours=24,
        momentum_lookback_hours=14 * 24,
    )
    expected = build_v1_26_runner(
        fee_bps=5.0,
        market_top_n=80,
        liquidity_window_days=1,
    ).run(
        close=data.close[data.close.index <= decision_time],
        quote_volume=data.quote_volume[data.quote_volume.index <= decision_time],
        funding=data.funding[data.funding.index <= decision_time],
        membership=data.membership,
    ).weights.loc[[decision_time]]

    pd.testing.assert_frame_equal(native.targets.loc[[decision_time]], expected)


def test_export_lean_custom_dataset_writes_symbols_membership_and_hourly_files(tmp_path: Path) -> None:
    index = pd.date_range("2026-01-15T00:00:00Z", periods=2, freq="h")
    close = pd.DataFrame({"AAAUSDT": [100.0, 101.0], "BBBUSDT": [10.0, 10.5]}, index=index)
    quote_volume = pd.DataFrame({"AAAUSDT": [1_000.0, 1_100.0], "BBBUSDT": [2_000.0, 2_100.0]}, index=index)
    funding = pd.DataFrame({"AAAUSDT": [0.0001, 0.0002], "BBBUSDT": [0.0, 0.0003]}, index=index)
    membership = pd.DataFrame(
        [
            {
                "TopN": 80,
                "symbol": "AAAUSDT",
                "effective_start": "2026-01-01T00:00:00Z",
                "effective_end": "2026-02-01T00:00:00Z",
                "eligible": True,
            }
        ]
    )

    result = export_lean_custom_dataset(
        output_dir=tmp_path,
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=membership,
    )

    assert result.symbols_file.read_text(encoding="utf-8").splitlines() == ["symbol", "AAAUSDT", "BBBUSDT"]
    assert result.membership_file.exists()
    assert sorted(path.name for path in result.hourly_files) == ["AAAUSDT.csv", "BBBUSDT.csv"]
    assert (tmp_path / "usdm_hourly" / "AAAUSDT.csv").exists()


def test_compare_target_frames_reports_max_diff_and_mismatched_cells() -> None:
    index = pd.DatetimeIndex([pd.Timestamp("2026-01-16T01:00:00Z")])
    native = pd.DataFrame({"AAAUSDT": [0.1], "BBBUSDT": [0.0]}, index=index)
    expected = pd.DataFrame({"AAAUSDT": [0.1], "BBBUSDT": [0.2]}, index=index)

    comparison = compare_target_frames(native=native, expected=expected, tolerance=1e-12)

    assert comparison.max_abs_diff == 0.2
    assert comparison.mismatch_count == 1
    assert comparison.diff_rows.to_dict(orient="records") == [
        {
            "timestamp_utc": "2026-01-16T01:00:00+00:00",
            "symbol": "BBBUSDT",
            "native_weight": 0.0,
            "expected_weight": 0.2,
            "diff": -0.2,
            "abs_diff": 0.2,
        }
    ]


def test_write_target_alignment_report_outputs_chinese_readme_and_csv(tmp_path: Path) -> None:
    comparison = compare_target_frames(
        native=pd.DataFrame({"AAAUSDT": [0.1]}, index=[pd.Timestamp("2026-01-16T01:00:00Z")]),
        expected=pd.DataFrame({"AAAUSDT": [0.1]}, index=[pd.Timestamp("2026-01-16T01:00:00Z")]),
    )

    files = write_target_alignment_report(
        output_dir=tmp_path,
        native_targets=pd.DataFrame({"AAAUSDT": [0.1]}),
        expected_targets=pd.DataFrame({"AAAUSDT": [0.1]}),
        comparison=comparison,
        title="测试对齐",
    )

    assert {path.name for path in files} == {"README.md", "差异明细.csv", "对齐摘要.csv", "期望目标权重.csv", "原生目标权重.csv"}
    assert "测试对齐" in (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "最大绝对差异" in (tmp_path / "README.md").read_text(encoding="utf-8")
