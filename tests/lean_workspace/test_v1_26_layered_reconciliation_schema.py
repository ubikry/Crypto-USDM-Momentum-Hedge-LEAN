from __future__ import annotations

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.reconciliation_schema import (
    DEFAULT_RECONCILIATION_WINDOW,
    DEFAULT_TOLERANCES,
    FOCUS_REBALANCE_TIMES,
    RECONCILIATION_LAYERS,
    ReconciliationLayer,
    layer_by_code,
)


def test_reconciliation_layers_are_ordered_from_l0_to_l8() -> None:
    assert [layer.code for layer in RECONCILIATION_LAYERS] == [
        "L0",
        "L1",
        "L2",
        "L3",
        "L4",
        "L5",
        "L6",
        "L7",
        "L8",
    ]
    assert [layer.name for layer in RECONCILIATION_LAYERS] == [
        "时间与数据",
        "候选池",
        "特征值",
        "排名与分组",
        "过滤与风控",
        "目标权重",
        "Algorithm Framework",
        "订单与成交",
        "持仓与PNL",
    ]


def test_default_reconciliation_window_matches_the_plan() -> None:
    assert DEFAULT_RECONCILIATION_WINDOW.start == pd.Timestamp(
        "2024-10-25T00:00:00Z"
    )
    assert DEFAULT_RECONCILIATION_WINDOW.end == pd.Timestamp("2025-01-10T00:00:00Z")


def test_focus_rebalance_times_include_first_expected_rebalance() -> None:
    assert pd.Timestamp("2024-10-28 09:00:00", tz="Asia/Shanghai") in FOCUS_REBALANCE_TIMES


def test_default_tolerances_are_strict_for_weights_and_features() -> None:
    assert DEFAULT_TOLERANCES.weight == 1e-12
    assert DEFAULT_TOLERANCES.feature == 1e-10
    assert DEFAULT_TOLERANCES.price == 1e-10


def test_layer_by_code_returns_layer_metadata() -> None:
    layer = layer_by_code("L5")

    assert isinstance(layer, ReconciliationLayer)
    assert layer.code == "L5"
    assert layer.name == "目标权重"
