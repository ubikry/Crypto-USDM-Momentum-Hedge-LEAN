from __future__ import annotations

import pandas as pd

from lean_projects.crypto_relative_momentum_v1_26.backtest import run_v1_26_backtest
from lean_projects.crypto_relative_momentum_v1_26.signal_model import (
    V126SignalModel,
    write_signal_diagnostics,
)
from lean_workspace.crypto_relative_momentum_v1_26.profile import get_strategy_profile
from scripts.run_lean_af_target_alignment import write_expected_signal_diagnostics
from scripts.run_lean_af_target_alignment import write_expected_l4_events
from scripts.run_lean_af_target_alignment import write_expected_l4_weight_stages
from tests.helpers import synthetic_market_data


def test_lean_v1_26_backtest_produces_consistent_outputs_on_synthetic_data() -> None:
    data = synthetic_market_data()
    risk_start = pd.Timestamp(data.close.index[350])

    lean = run_v1_26_backtest(
        close=data.close,
        quote_volume=data.quote_volume,
        funding=data.funding,
        membership=data.membership,
        fee_bps=5.0,
        market_top_n=80,
        liquidity_window_days=1,
        risk_start=risk_start,
    )

    expected_index = data.close.loc[risk_start:].index
    assert lean.weights.index.equals(expected_index)
    assert lean.signal_weights.index.equals(data.close.index)
    assert lean.equity_curve.index.equals(expected_index)
    assert set(lean.weights.columns) == set(data.close.columns)
    assert set(lean.signal_weights.columns) == set(data.close.columns)
    assert lean.weights.abs().sum(axis=1).max() <= 1.0 + 1e-12
    assert lean.signal_weights.abs().sum(axis=1).max() <= 1.0 + 1e-12
    assert lean.equity_curve.notna().all().all()


def test_signal_model_exports_l1_l2_l3_oracle_diagnostics() -> None:
    data = synthetic_market_data()
    model = V126SignalModel(
        market_top_n=80,
        liquidity_window_days=1,
        lookback_hours=2,
        rebalance_hours=1,
        top_n=2,
        gross_exposure=1.0,
    )

    diagnostics = model.build_hourly_diagnostics(
        close=data.close,
        quote_volume=data.quote_volume,
        membership=data.membership,
    )
    targets = model.build_hourly_targets(
        close=data.close,
        quote_volume=data.quote_volume,
        membership=data.membership,
    )
    first_nonzero_time = targets.index[(targets.abs().sum(axis=1) > 0)][0]
    expected_long_symbols = set(targets.loc[first_nonzero_time][targets.loc[first_nonzero_time] > 0].index)
    expected_short_symbols = set(targets.loc[first_nonzero_time][targets.loc[first_nonzero_time] < 0].index)
    ranking_at_first_rebalance = diagnostics.rankings[
        diagnostics.rankings["调仓执行时间"] == first_nonzero_time.isoformat()
    ]

    assert {"调仓执行时间", "symbol", "是否候选", "候选原因", "排除原因"} <= set(diagnostics.candidates.columns)
    assert {"调仓执行时间", "symbol", "特征名称", "特征值"} <= set(diagnostics.features.columns)
    assert {"调仓执行时间", "symbol", "动量值", "排名", "分位", "方向"} <= set(diagnostics.rankings.columns)
    assert not diagnostics.candidates.empty
    assert not diagnostics.features.empty
    assert not diagnostics.rankings.empty
    long_bucket = set(ranking_at_first_rebalance.loc[ranking_at_first_rebalance["方向"] == "long", "symbol"])
    short_bucket = set(ranking_at_first_rebalance.loc[ranking_at_first_rebalance["方向"] == "short", "symbol"])
    assert expected_long_symbols <= long_bucket
    assert expected_short_symbols <= short_bucket


def test_write_signal_diagnostics_exports_expected_layer_inputs(tmp_path) -> None:
    data = synthetic_market_data()
    model = V126SignalModel(
        market_top_n=80,
        liquidity_window_days=1,
        lookback_hours=2,
        rebalance_hours=1,
        top_n=2,
        gross_exposure=1.0,
    )
    diagnostics = model.build_hourly_diagnostics(
        close=data.close,
        quote_volume=data.quote_volume,
        membership=data.membership,
    )

    outputs = write_signal_diagnostics(diagnostics, tmp_path)

    assert (tmp_path / "期望候选池.csv").exists()
    assert (tmp_path / "期望特征值.csv").exists()
    assert (tmp_path / "期望排名与分组.csv").exists()
    assert set(outputs) >= {"期望候选池", "期望特征值", "期望排名与分组"}


def test_af_target_alignment_script_exports_expected_signal_diagnostics(tmp_path) -> None:
    data = synthetic_market_data()
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=24,
        momentum_lookback_hours=2,
        long_count=2,
        short_count=2,
    )

    outputs = write_expected_signal_diagnostics(
        close=data.close,
        quote_volume=data.quote_volume,
        membership=data.membership,
        profile=profile,
        output_dir=tmp_path,
        rebalance_times=[pd.Timestamp("2026-01-02T01:00:00Z")],
    )

    assert (tmp_path / "期望候选池.csv").exists()
    assert (tmp_path / "期望特征值.csv").exists()
    assert (tmp_path / "期望排名与分组.csv").exists()
    assert set(outputs) >= {"期望候选池", "期望特征值", "期望排名与分组"}
    exported = pd.read_csv(tmp_path / "期望候选池.csv")
    assert exported["调仓执行时间"].unique().tolist() == ["2026-01-02T01:00:00+00:00"]


def test_af_target_alignment_script_exports_expected_l4_events(tmp_path) -> None:
    source_dir = tmp_path / "expected_report"
    source_dir.mkdir()
    pd.DataFrame(
        [{"时间": "2024-10-28T01:00:00Z", "合约": "AAAUSDT", "方向": "多头", "过滤原因": "开仓前波动率过高", "原目标权重": 0.0625}]
    ).to_csv(source_dir / "开仓过滤事件.csv", index=False)
    pd.DataFrame(
        [{"触发时间": "2024-11-01T00:00:00Z", "合约": "BBBUSDT", "方向": "空头", "冷静期结束时间": "2024-11-02T00:00:00Z"}]
    ).to_csv(source_dir / "止损事件.csv", index=False)

    outputs = write_expected_l4_events(source_dir, tmp_path)

    assert (tmp_path / "期望开仓过滤事件.csv").exists()
    assert (tmp_path / "期望止损事件.csv").exists()
    assert set(outputs) == {"期望开仓过滤事件", "期望止损事件"}


def test_af_target_alignment_script_exports_expected_l4_weight_stages(tmp_path) -> None:
    data = synthetic_market_data()
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=24,
        momentum_lookback_hours=2,
        long_count=2,
        short_count=2,
        rebalance_timezone="UTC",
        rebalance_anchor_hour=1,
    )

    outputs = write_expected_l4_weight_stages(
        close=data.close,
        quote_volume=data.quote_volume,
        funding=data.funding,
        membership=data.membership,
        profile=profile,
        output_dir=tmp_path,
        rebalance_times=[pd.Timestamp("2026-01-03T01:00:00Z")],
    )

    assert (tmp_path / "期望信号权重.csv").exists()
    assert (tmp_path / "期望调仓计划权重.csv").exists()
    assert (tmp_path / "期望开仓过滤后目标权重.csv").exists()
    assert set(outputs) == {"期望信号权重", "期望调仓计划权重", "期望开仓过滤后目标权重"}
    exported = pd.read_csv(tmp_path / "期望开仓过滤后目标权重.csv")
    assert exported["时间"].unique().tolist() == ["2026-01-03T01:00:00+00:00"]
