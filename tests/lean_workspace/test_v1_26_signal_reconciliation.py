from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from lean_workspace.crypto_relative_momentum_v1_26.signal_reconciliation import (
    SignalLayerSnapshots,
    reconcile_signal_snapshots,
)


def make_snapshots(
    *,
    data_symbols: list[str] | None = None,
    candidate_symbols: list[str] | None = None,
    feature_bbb: float = 0.2,
    rank_bbb: int = 2,
    target_bbb: float = -0.5,
) -> SignalLayerSnapshots:
    rebalance_time = "2024-10-28T01:00:00+00:00"
    signal_time = "2024-10-28T00:00:00+00:00"
    data_symbol_list = data_symbols or ["AAAUSDT", "BBBUSDT"]
    candidate_symbol_list = candidate_symbols or ["AAAUSDT", "BBBUSDT"]
    data_rows = [
        {
            "调仓执行时间": rebalance_time,
            "信号K线时间": signal_time,
            "symbol": symbol,
            "最后K线时间": signal_time,
            "可用K线数": 400,
            "close": 10.0 if symbol == "AAAUSDT" else 20.0,
            "quote_volume": 1000.0,
            "funding": 0.0,
        }
        for symbol in data_symbol_list
    ]
    candidate_rows = [
        {
            "调仓执行时间": rebalance_time,
            "symbol": symbol,
            "是否候选": True,
            "候选原因": "eligible",
            "排除原因": "",
        }
        for symbol in candidate_symbol_list
    ]
    feature_rows = [
        {
            "调仓执行时间": rebalance_time,
            "symbol": "AAAUSDT",
            "特征名称": "momentum",
            "特征值": 0.5,
        },
        {
            "调仓执行时间": rebalance_time,
            "symbol": "BBBUSDT",
            "特征名称": "momentum",
            "特征值": feature_bbb,
        },
    ]
    ranking_rows = [
        {
            "调仓执行时间": rebalance_time,
            "symbol": "AAAUSDT",
            "动量值": 0.5,
            "排名": 1,
            "分位": 0.9,
            "方向": "long",
        },
        {
            "调仓执行时间": rebalance_time,
            "symbol": "BBBUSDT",
            "动量值": feature_bbb,
            "排名": rank_bbb,
            "分位": 0.2,
            "方向": "short",
        },
    ]
    filter_rows = [
        {
            "调仓执行时间": rebalance_time,
            "symbol": symbol,
            "方向": "long" if symbol == "AAAUSDT" else "short",
            "原始目标状态": "selected",
            "过滤后状态": "selected",
            "过滤原因": "",
            "止损状态": "",
            "冷静期结束时间": "",
        }
        for symbol in candidate_symbol_list
    ]
    target_rows = [
        {
            "调仓执行时间": rebalance_time,
            "信号K线时间": signal_time,
            "symbol": "AAAUSDT",
            "目标权重": 0.5,
        },
        {
            "调仓执行时间": rebalance_time,
            "信号K线时间": signal_time,
            "symbol": "BBBUSDT",
            "目标权重": target_bbb,
        },
    ]
    return SignalLayerSnapshots(
        data=pd.DataFrame(data_rows),
        candidates=pd.DataFrame(candidate_rows),
        features=pd.DataFrame(feature_rows),
        rankings=pd.DataFrame(ranking_rows),
        filters=pd.DataFrame(filter_rows),
        targets=pd.DataFrame(target_rows),
    )


def test_identical_signal_snapshots_pass_all_layers(tmp_path: Path) -> None:
    old = make_snapshots()
    lean = make_snapshots()

    result = reconcile_signal_snapshots(old=old, lean=lean, report_dir=tmp_path)

    assert result.first_failed_layer is None
    assert all(status == "passed" for status in result.layer_status.values())
    assert result.max_target_weight_diff == 0.0
    assert (tmp_path / "00_时间与数据对账.csv").exists()
    assert (tmp_path / "05_目标权重对账.csv").exists()


def test_candidate_missing_in_lean_fails_l1(tmp_path: Path) -> None:
    old = make_snapshots()
    lean = make_snapshots(candidate_symbols=["AAAUSDT"])

    result = reconcile_signal_snapshots(old=old, lean=lean, report_dir=tmp_path)

    assert result.first_failed_layer == "L1"
    candidates = pd.read_csv(tmp_path / "01_候选池对账.csv")
    row = candidates.loc[candidates["symbol"] == "BBBUSDT"].iloc[0]
    assert row["差异类型"] == "旧版独有"
    assert result.layer_status["L0"] == "passed"
    assert result.layer_status["L1"] == "failed"


def test_feature_difference_fails_l2_and_records_absolute_diff(tmp_path: Path) -> None:
    old = make_snapshots()
    lean = make_snapshots(feature_bbb=0.25)

    result = reconcile_signal_snapshots(old=old, lean=lean, report_dir=tmp_path)

    assert result.first_failed_layer == "L2"
    features = pd.read_csv(tmp_path / "02_特征值对账.csv")
    row = features.loc[
        (features["symbol"] == "BBBUSDT") & (features["特征名称"] == "momentum")
    ].iloc[0]
    assert row["绝对差异"] == pytest.approx(0.05)
    assert row["是否一致"] == False


def test_rank_difference_fails_l3(tmp_path: Path) -> None:
    old = make_snapshots()
    lean = make_snapshots(rank_bbb=1)

    result = reconcile_signal_snapshots(old=old, lean=lean, report_dir=tmp_path)

    assert result.first_failed_layer == "L3"
    rankings = pd.read_csv(tmp_path / "03_排名与分组对账.csv")
    row = rankings.loc[rankings["symbol"] == "BBBUSDT"].iloc[0]
    assert row["旧版排名"] == 2
    assert row["LEAN排名"] == 1
    assert row["是否一致"] == False


def test_target_weight_difference_fails_l5(tmp_path: Path) -> None:
    old = make_snapshots()
    lean = make_snapshots(target_bbb=-0.4)

    result = reconcile_signal_snapshots(old=old, lean=lean, report_dir=tmp_path)

    assert result.first_failed_layer == "L5"
    assert result.max_target_weight_diff == pytest.approx(0.1)
    targets = pd.read_csv(tmp_path / "05_目标权重对账.csv")
    row = targets.loc[targets["symbol"] == "BBBUSDT"].iloc[0]
    assert row["绝对差异"] == pytest.approx(0.1)
    assert row["是否一致"] == False
