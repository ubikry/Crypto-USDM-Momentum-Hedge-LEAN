from __future__ import annotations

from types import SimpleNamespace

from lean_workspace.crypto_relative_momentum_v1_26.execution_model import V126BatchExecutionModel


def test_batch_execution_submits_only_when_targets_change() -> None:
    orders: list[tuple[str, float]] = []
    algorithm = SimpleNamespace(
        Portfolio=SimpleNamespace(TotalPortfolioValue=2000.0),
        Securities={
            "AAAUSDT": SimpleNamespace(Price=100.0, Holdings=SimpleNamespace(Quantity=0.0)),
        },
        MarketOrder=lambda symbol, quantity: orders.append((symbol, quantity)),
    )
    model = V126BatchExecutionModel()
    targets = [SimpleNamespace(Symbol="AAAUSDT", Quantity=10.0)]

    model.Execute(algorithm, targets)
    model.Execute(algorithm, targets)

    assert orders == [("AAAUSDT", 10.0)]


def test_batch_execution_skips_zero_delta_order() -> None:
    orders: list[tuple[str, float]] = []
    algorithm = SimpleNamespace(
        Portfolio=SimpleNamespace(TotalPortfolioValue=2000.0),
        Securities={
            "AAAUSDT": SimpleNamespace(Price=100.0, Holdings=SimpleNamespace(Quantity=10.0)),
        },
        MarketOrder=lambda symbol, quantity: orders.append((symbol, quantity)),
    )
    model = V126BatchExecutionModel()

    model.Execute(algorithm, [SimpleNamespace(Symbol="AAAUSDT", Quantity=10.0)])

    assert orders == []


def test_batch_execution_treats_portfolio_target_quantity_as_quantity_not_weight() -> None:
    orders: list[tuple[str, float]] = []
    algorithm = SimpleNamespace(
        Portfolio=SimpleNamespace(TotalPortfolioValue=2000.0),
        Securities={
            "AAAUSDT": SimpleNamespace(Price=100.0, Holdings=SimpleNamespace(Quantity=2.0)),
        },
        MarketOrder=lambda symbol, quantity: orders.append((symbol, quantity)),
    )
    model = V126BatchExecutionModel()

    model.Execute(algorithm, [SimpleNamespace(Symbol="AAAUSDT", Quantity=10.0)])

    assert orders == [("AAAUSDT", 8.0)]


def test_batch_execution_reduces_positions_before_increasing_exposure() -> None:
    orders: list[tuple[str, float]] = []
    algorithm = SimpleNamespace(
        Securities={
            "LONGUSDT": SimpleNamespace(Holdings=SimpleNamespace(Quantity=10.0)),
            "NEWUSDT": SimpleNamespace(Holdings=SimpleNamespace(Quantity=0.0)),
        },
        MarketOrder=lambda symbol, quantity: orders.append((symbol, quantity)),
    )
    model = V126BatchExecutionModel()

    model.Execute(
        algorithm,
        [
            SimpleNamespace(Symbol="NEWUSDT", Quantity=5.0),
            SimpleNamespace(Symbol="LONGUSDT", Quantity=0.0),
        ],
    )

    assert orders == [("LONGUSDT", -10.0), ("NEWUSDT", 5.0)]


def test_batch_execution_records_expected_order_rows_on_framework_context() -> None:
    orders: list[tuple[str, float]] = []
    context = SimpleNamespace(
        last_rebalance_now="2024-10-28T01:00:00+00:00",
        expected_order_rows=[],
    )
    algorithm = SimpleNamespace(
        framework_context=context,
        Securities={
            "AAAUSDT": SimpleNamespace(Holdings=SimpleNamespace(Quantity=2.0)),
        },
        MarketOrder=lambda symbol, quantity: orders.append((symbol, quantity)),
    )
    model = V126BatchExecutionModel()

    model.Execute(algorithm, [SimpleNamespace(Symbol="AAAUSDT", Quantity=10.0)])

    assert orders == [("AAAUSDT", 8.0)]
    assert context.expected_order_rows == [
        {
            "调仓执行时间": "2024-10-28T01:00:00+00:00",
            "symbol": "AAAUSDT",
            "当前持仓数量": 2.0,
            "目标持仓数量": 10.0,
            "应下单数量": 8.0,
        }
    ]


def test_batch_execution_records_expected_order_rows_with_injected_context() -> None:
    orders: list[tuple[str, float]] = []
    context = SimpleNamespace(
        last_rebalance_now="2024-10-28T01:00:00+00:00",
        expected_order_rows=[],
    )
    algorithm = SimpleNamespace(
        Securities={
            "AAAUSDT": SimpleNamespace(Holdings=SimpleNamespace(Quantity=2.0)),
        },
        MarketOrder=lambda symbol, quantity: orders.append((symbol, quantity)),
    )
    model = V126BatchExecutionModel(context=context)

    model.Execute(algorithm, [SimpleNamespace(Symbol="AAAUSDT", Quantity=10.0)])

    assert orders == [("AAAUSDT", 8.0)]
    assert context.expected_order_rows[0]["symbol"] == "AAAUSDT"
    assert context.expected_order_rows[0]["应下单数量"] == 8.0
