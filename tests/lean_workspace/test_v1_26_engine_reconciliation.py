from __future__ import annotations

from pathlib import Path

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.engine_reconciliation import (
    reconcile_engine_orders,
    scan_engine_log,
)


def expected_orders() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "当前持仓数量": 0.0,
                "目标持仓数量": 10.0,
                "应下单数量": 10.0,
            },
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "BBBUSDT",
                "当前持仓数量": 0.0,
                "目标持仓数量": -5.0,
                "应下单数量": -5.0,
            },
        ]
    )


def test_engine_orders_pass_when_submitted_and_filled_quantities_match(tmp_path: Path) -> None:
    order_events = [
        {"orderId": 1, "symbolValue": "AAAUSDT", "status": "submitted", "quantity": 10.0, "direction": "buy"},
        {
            "orderId": 1,
            "symbolValue": "AAAUSDT",
            "status": "filled",
            "quantity": 10.0,
            "fillQuantity": 10.0,
            "fillPrice": 12.0,
            "direction": "buy",
        },
        {"orderId": 2, "symbolValue": "BBBUSDT", "status": "submitted", "quantity": -5.0, "direction": "sell"},
        {
            "orderId": 2,
            "symbolValue": "BBBUSDT",
            "status": "filled",
            "quantity": -5.0,
            "fillQuantity": -5.0,
            "fillPrice": 20.0,
            "direction": "sell",
        },
    ]

    result = reconcile_engine_orders(expected_orders(), order_events, "", tmp_path)

    assert result.status == "passed"
    assert result.first_failed_symbol is None
    assert result.output_file == tmp_path / "07_订单与成交对账.csv"
    assert set(result.frame["是否可解释"]) == {True}


def test_engine_orders_flag_rejected_order(tmp_path: Path) -> None:
    order_events = [
        {"orderId": 1, "symbolValue": "AAAUSDT", "status": "rejected", "quantity": 10.0, "direction": "buy"}
    ]

    result = reconcile_engine_orders(expected_orders().iloc[[0]], order_events, "", tmp_path)

    assert result.status == "failed"
    assert result.first_failed_symbol == "AAAUSDT"
    row = result.frame.iloc[0]
    assert row["订单状态"] == "rejected"
    assert row["拒绝原因"] == "order_event_rejected"
    assert row["是否可解释"] == False


def test_engine_orders_flag_opposite_order_direction(tmp_path: Path) -> None:
    order_events = [
        {
            "orderId": 1,
            "symbolValue": "AAAUSDT",
            "status": "filled",
            "quantity": -10.0,
            "fillQuantity": -10.0,
            "fillPrice": 12.0,
            "direction": "sell",
        }
    ]

    result = reconcile_engine_orders(expected_orders().iloc[[0]], order_events, "", tmp_path)

    assert result.status == "failed"
    row = result.frame.iloc[0]
    assert row["差异类型"] == "订单方向相反"
    assert row["是否可解释"] == False


def test_engine_orders_match_repeated_symbol_orders_in_sequence(tmp_path: Path) -> None:
    expected = pd.DataFrame(
        [
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "当前持仓数量": 0.0,
                "目标持仓数量": 10.0,
                "应下单数量": 10.0,
            },
            {
                "调仓执行时间": "2024-10-29T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "当前持仓数量": 10.0,
                "目标持仓数量": -5.0,
                "应下单数量": -15.0,
            },
        ]
    )
    order_events = [
        {"orderId": 1, "symbolValue": "AAAUSDT", "status": "submitted", "quantity": 10.0, "direction": "buy", "time": 1.0},
        {
            "orderId": 1,
            "symbolValue": "AAAUSDT",
            "status": "filled",
            "quantity": 10.0,
            "fillQuantity": 10.0,
            "fillPrice": 12.0,
            "direction": "buy",
            "time": 1.0,
        },
        {"orderId": 2, "symbolValue": "AAAUSDT", "status": "submitted", "quantity": -15.0, "direction": "sell", "time": 2.0},
        {
            "orderId": 2,
            "symbolValue": "AAAUSDT",
            "status": "filled",
            "quantity": -15.0,
            "fillQuantity": -15.0,
            "fillPrice": 11.0,
            "direction": "sell",
            "time": 2.0,
        },
    ]

    result = reconcile_engine_orders(expected, order_events, "", tmp_path)

    assert result.status == "passed"
    assert result.frame["实际订单数量"].tolist() == [10.0, -15.0]
    assert set(result.frame["差异类型"]) == {"一致"}


def test_scan_engine_log_counts_minimum_order_and_buying_power_messages() -> None:
    diagnostics = scan_engine_log(
        "Warning: Portfolio rebalance result ignored as it resulted in a single share trade recommendation minimum order\n"
        "Order Error: ids: [1], Insufficient buying power to complete orders"
    )

    counts = dict(zip(diagnostics["项目"], diagnostics["次数"]))
    assert counts["最小订单提示"] == 1
    assert counts["订单错误"] == 1
    assert counts["买力不足"] == 1
