from __future__ import annotations

import pandas as pd

from lean_projects.crypto_relative_momentum_v1_26.portfolio_model import V126PortfolioConstructionModel
from lean_projects.crypto_relative_momentum_v1_26.signal_model import V126SignalModel
from lean_workspace.crypto_relative_momentum_v1_26.af_target_alignment import (
    run_af_rebalance_loop,
    write_af_rebalance_diagnostics,
)
from lean_workspace.crypto_relative_momentum_v1_26.profile import get_strategy_profile
from tests.helpers import synthetic_market_data


def test_af_rebalance_loop_builds_target_frame_from_insights() -> None:
    symbols = [f"S{i:02d}USDT" for i in range(20)]
    index = pd.date_range("2024-01-01T00:00:00Z", periods=5, freq="h")
    close = pd.DataFrame(index=index, columns=symbols, dtype=float)
    quote_volume = pd.DataFrame(index=index, columns=symbols, dtype=float)
    funding = pd.DataFrame(0.0, index=index, columns=symbols)
    for hour, timestamp in enumerate(index):
        for symbol_index, symbol in enumerate(symbols):
            close.loc[timestamp, symbol] = 100 + symbol_index + hour * symbol_index
            quote_volume.loc[timestamp, symbol] = 1000 + symbol_index * 100

    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=2,
        entry_vol_window_hours=24,
        long_count=2,
        short_count=2,
        rebalance_timezone="UTC",
        rebalance_anchor_hour=5,
    )

    result = run_af_rebalance_loop(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=pd.DataFrame(),
        profile=profile,
    )

    assert list(result.targets.index) == [pd.Timestamp("2024-01-01T05:00:00Z")]
    assert (result.targets.loc[pd.Timestamp("2024-01-01T05:00:00Z")] != 0).sum() == 4
    assert result.rebalances.loc[0, "调仓时间"] == "2024-01-01T05:00:00+00:00"
    assert result.rebalances.loc[0, "信号时间"] == "2024-01-01T04:00:00+00:00"
    assert result.decisions.loc[0, "status"] == "ready"
    assert result.decisions.loc[0, "target_count"] == 4
    assert {"调仓执行时间", "symbol", "是否候选", "候选原因", "排除原因"} <= set(result.candidates.columns)
    assert {"调仓执行时间", "symbol", "特征名称", "特征值"} <= set(result.features.columns)
    assert {"调仓执行时间", "symbol", "动量值", "排名", "分位", "方向"} <= set(result.rankings.columns)
    assert result.candidates["是否候选"].any()
    assert (result.features["特征名称"] == "momentum").any()
    assert set(result.rankings["方向"]) >= {"long", "short"}


def test_af_rebalance_loop_exports_entry_filter_exclusions() -> None:
    symbols = [f"S{i:02d}USDT" for i in range(20)]
    index = pd.date_range("2024-01-01T00:00:00Z", periods=5, freq="h")
    close = pd.DataFrame(index=index, columns=symbols, dtype=float)
    quote_volume = pd.DataFrame(index=index, columns=symbols, dtype=float)
    funding = pd.DataFrame(0.0, index=index, columns=symbols)
    for hour, timestamp in enumerate(index):
        for symbol_index, symbol in enumerate(symbols):
            value = 100 + symbol_index + hour * symbol_index
            if symbol == "S19USDT":
                value = [100, 110, 70, 140, 200][hour]
            close.loc[timestamp, symbol] = value
            quote_volume.loc[timestamp, symbol] = 1000 + symbol_index * 100

    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=2,
        entry_vol_window_hours=2,
        long_count=2,
        short_count=2,
        rebalance_timezone="UTC",
        rebalance_anchor_hour=5,
    )

    result = run_af_rebalance_loop(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=pd.DataFrame(),
        profile=profile,
    )

    assert "S19USDT" not in result.targets.columns[result.targets.iloc[0] != 0].tolist()
    assert result.exclusions.loc[0, "symbol"] == "S19USDT"
    assert result.exclusions.loc[0, "reason"] == "trailing_volatility_top_5pct"


def test_af_rebalance_loop_applies_short_stop_cooldown_before_next_alpha() -> None:
    symbols = [f"S{i:02d}USDT" for i in range(20)]
    index = pd.date_range("2024-01-01T00:00:00Z", periods=7, freq="h")
    close = pd.DataFrame(index=index, columns=symbols, dtype=float)
    quote_volume = pd.DataFrame(index=index, columns=symbols, dtype=float)
    funding = pd.DataFrame(0.0, index=index, columns=symbols)
    for hour, timestamp in enumerate(index):
        for symbol_index, symbol in enumerate(symbols):
            value = 100 + symbol_index + hour * symbol_index
            if symbol == "S02USDT":
                value = [100, 98, 96, 94, 92, 120, 121][hour]
            close.loc[timestamp, symbol] = value
            quote_volume.loc[timestamp, symbol] = 1000 + symbol_index * 100

    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=2,
        entry_vol_window_hours=24,
        long_count=1,
        short_count=1,
        rebalance_timezone="UTC",
        rebalance_anchor_hour=5,
        short_stop_loss=0.20,
        short_stop_cooldown_hours=24,
    )

    result = run_af_rebalance_loop(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=pd.DataFrame(),
        profile=profile,
        rebalance_frequency_hours=1,
    )

    assert result.targets.loc[pd.Timestamp("2024-01-01T05:00:00Z"), "S02USDT"] == -0.5
    assert result.targets.loc[pd.Timestamp("2024-01-01T06:00:00Z"), "S02USDT"] == 0.0
    assert result.stop_events.loc[0, "symbol"] == "S02USDT"


def test_write_af_rebalance_diagnostics_exports_layer_inputs(tmp_path) -> None:
    symbols = [f"S{i:02d}USDT" for i in range(20)]
    index = pd.date_range("2024-01-01T00:00:00Z", periods=5, freq="h")
    close = pd.DataFrame(index=index, columns=symbols, dtype=float)
    quote_volume = pd.DataFrame(index=index, columns=symbols, dtype=float)
    funding = pd.DataFrame(0.0, index=index, columns=symbols)
    for hour, timestamp in enumerate(index):
        for symbol_index, symbol in enumerate(symbols):
            close.loc[timestamp, symbol] = 100 + symbol_index + hour * symbol_index
            quote_volume.loc[timestamp, symbol] = 1000 + symbol_index * 100
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=2,
        entry_vol_window_hours=24,
        long_count=2,
        short_count=2,
        rebalance_timezone="UTC",
        rebalance_anchor_hour=5,
    )
    result = run_af_rebalance_loop(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=pd.DataFrame(),
        profile=profile,
    )

    outputs = write_af_rebalance_diagnostics(result, tmp_path)

    assert (tmp_path / "AF候选池.csv").exists()
    assert (tmp_path / "AF特征值.csv").exists()
    assert (tmp_path / "AF排名与分组.csv").exists()
    assert (tmp_path / "AF信号决策.csv").exists()
    assert (tmp_path / "AF开仓过滤后目标权重.csv").exists()
    assert (tmp_path / "AF Framework对账.csv").exists()
    assert set(outputs) >= {"AF候选池", "AF特征值", "AF排名与分组", "AF信号决策"}
    exported_targets = pd.read_csv(tmp_path / "AF开仓过滤后目标权重.csv")
    assert exported_targets["时间"].tolist() == ["2024-01-01T05:00:00+00:00"]
    framework = pd.read_csv(tmp_path / "AF Framework对账.csv")
    assert {"调仓执行时间", "symbol", "目标权重", "Insight方向", "PortfolioTarget估算权重", "Risk是否修改", "是否一致"} <= set(framework.columns)
    assert framework["是否一致"].all()
    decisions = pd.read_csv(tmp_path / "AF信号决策.csv")
    assert {"调仓执行时间", "status", "message", "target_count"} <= set(decisions.columns)


def test_af_signal_diagnostics_use_legacy_target_source_time_and_label_scheduled_rebalance() -> None:
    data = synthetic_market_data()
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=24,
        momentum_lookback_hours=2,
        entry_vol_window_hours=24,
        long_count=2,
        short_count=2,
        rebalance_timezone="UTC",
        rebalance_anchor_hour=1,
    )

    af_result = run_af_rebalance_loop(
        close=data.close,
        quote_volume=data.quote_volume,
        funding=data.funding,
        membership=data.membership,
        profile=profile,
        rebalance_frequency_hours=24,
    )
    legacy = V126SignalModel(
        market_top_n=80,
        liquidity_window_days=1,
        lookback_hours=2,
        rebalance_hours=1,
        top_n=2,
        gross_exposure=1.0,
    ).build_hourly_diagnostics(
        close=data.close,
        quote_volume=data.quote_volume,
        membership=data.membership,
    )
    first_rebalance_time = af_result.targets.index[0].isoformat()
    legacy_target_source_time = (pd.Timestamp(first_rebalance_time) - pd.Timedelta(hours=1)).isoformat()
    expected_features = legacy.features[
        (legacy.features["调仓执行时间"] == legacy_target_source_time)
        & (legacy.features["特征名称"] == "momentum")
    ][["symbol", "特征值"]].rename(columns={"特征值": "旧版特征值"})
    af_features = af_result.features[
        (af_result.features["调仓执行时间"] == first_rebalance_time)
        & (af_result.features["特征名称"] == "momentum")
    ][["symbol", "特征值"]].rename(columns={"特征值": "AF特征值"})

    merged = expected_features.merge(af_features, on="symbol", how="inner")

    assert not merged.empty
    assert (merged["旧版特征值"] - merged["AF特征值"]).abs().max() <= 1e-12


def test_af_entry_filter_targets_match_legacy_planned_weight_stage() -> None:
    data = synthetic_market_data()
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=24,
        momentum_lookback_hours=2,
        entry_vol_window_hours=24,
        long_count=2,
        short_count=2,
        rebalance_timezone="UTC",
        rebalance_anchor_hour=1,
    )

    af_result = run_af_rebalance_loop(
        close=data.close,
        quote_volume=data.quote_volume,
        funding=data.funding,
        membership=data.membership,
        profile=profile,
        rebalance_frequency_hours=24,
    )
    signal_weights = V126SignalModel(
        market_top_n=80,
        liquidity_window_days=1,
        lookback_hours=2,
        rebalance_hours=1,
        top_n=2,
        gross_exposure=1.0,
    ).build_hourly_targets(
        close=data.close,
        quote_volume=data.quote_volume,
        membership=data.membership,
    )
    portfolio_model = V126PortfolioConstructionModel(
        rebalance_timezone="UTC",
        rebalance_anchor_hour=1,
        rebalance_frequency_hours=24,
        entry_vol_window_hours=24,
    )
    planned_weights = portfolio_model.build_planned_weights(signal_weights)
    expected_entry_targets, _ = portfolio_model.apply_entry_filter(
        close=data.close,
        base_weights=planned_weights,
    )
    expected = expected_entry_targets.reindex(
        index=af_result.entry_filter_targets.index,
        columns=af_result.entry_filter_targets.columns,
        fill_value=0.0,
    )

    pd.testing.assert_frame_equal(af_result.entry_filter_targets, expected)
