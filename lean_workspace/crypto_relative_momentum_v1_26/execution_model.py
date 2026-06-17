from __future__ import annotations

try:
    from AlgorithmImports import ExecutionModel
except ImportError:  # pragma: no cover - local pytest fallback

    class ExecutionModel:  # type: ignore[no-redef]
        pass


class V126BatchExecutionModel(ExecutionModel):
    def __init__(self, context: object | None = None) -> None:
        self._last_fingerprint: tuple[tuple[str, float], ...] | None = None
        self._context = context

    def Execute(self, algorithm: object, targets: object) -> None:  # noqa: N802
        normalized_targets = normalize_targets(targets)
        fingerprint = tuple(sorted(normalized_targets.items()))
        if fingerprint == self._last_fingerprint:
            return
        self._last_fingerprint = fingerprint
        securities = getattr(algorithm, "Securities", {})
        orders: list[tuple[str, float, float, float]] = []
        for symbol, target_quantity in normalized_targets.items():
            security = securities.get(symbol) if hasattr(securities, "get") else securities[symbol]
            holdings = getattr(security, "Holdings", object())
            current_quantity = float(getattr(holdings, "Quantity", 0.0))
            delta = target_quantity - current_quantity
            if abs(delta) <= 1e-12:
                continue
            orders.append((symbol, delta, current_quantity, target_quantity))

        sorted_orders = sorted(orders, key=execution_priority)
        record_expected_orders(algorithm, sorted_orders, context=self._context)
        for symbol, delta, _, _ in sorted_orders:
            getattr(algorithm, "MarketOrder")(symbol, delta)


def execution_priority(order: tuple[str, float, float, float]) -> tuple[int, str]:
    symbol, delta, current_quantity, target_quantity = order
    reduces_exposure = abs(target_quantity) < abs(current_quantity)
    return (0 if reduces_exposure else 1, symbol)


def normalize_targets(targets: object) -> dict[str, float]:
    if targets is None:
        return {}
    normalized: dict[str, float] = {}
    for target in list(targets):  # type: ignore[arg-type]
        symbol = str(getattr(target, "Symbol"))
        quantity = float(getattr(target, "Quantity"))
        normalized[symbol] = quantity
    return normalized


def record_expected_orders(
    algorithm: object,
    orders: list[tuple[str, float, float, float]],
    context: object | None = None,
) -> None:
    context = context or getattr(algorithm, "framework_context", None)
    if context is None or not hasattr(context, "expected_order_rows"):
        return
    rebalance_time = getattr(context, "last_rebalance_now", "")
    for symbol, delta, current_quantity, target_quantity in orders:
        context.expected_order_rows.append(
            {
                "调仓执行时间": str(rebalance_time),
                "symbol": str(symbol),
                "当前持仓数量": float(current_quantity),
                "目标持仓数量": float(target_quantity),
                "应下单数量": float(delta),
            }
        )
