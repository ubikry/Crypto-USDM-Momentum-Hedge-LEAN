from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

try:
    from .history_windows import normalize_symbol
except ImportError:  # pragma: no cover - LEAN project-local imports
    from history_windows import normalize_symbol


@dataclass(frozen=True)
class EngineOrderReconciliationResult:
    status: str
    first_failed_symbol: str | None
    frame: pd.DataFrame
    output_file: Path
    diagnostics: pd.DataFrame


def reconcile_engine_orders(
    expected_orders: pd.DataFrame,
    order_events: list[dict[str, object]],
    log_text: str,
    report_dir: str | Path,
) -> EngineOrderReconciliationResult:
    directory = Path(report_dir)
    directory.mkdir(parents=True, exist_ok=True)
    grouped_events = group_order_events(order_events)
    diagnostics = scan_engine_log(log_text)
    rows: list[dict[str, object]] = []
    event_cursors = {symbol: 0 for symbol in grouped_events}
    for _, expected in expected_orders.iterrows():
        symbol = normalize_symbol(expected["symbol"])
        symbol_orders = grouped_events.get(symbol, [])
        cursor = event_cursors.get(symbol, 0)
        events = symbol_orders[cursor] if cursor < len(symbol_orders) else []
        event_cursors[symbol] = cursor + 1
        submitted_or_filled = [event for event in events if str(event.get("status", "")).lower() in {"submitted", "filled", "rejected"}]
        filled_events = [event for event in events if str(event.get("status", "")).lower() == "filled"]
        rejected_events = [event for event in events if str(event.get("status", "")).lower() == "rejected"]
        representative = filled_events[-1] if filled_events else (submitted_or_filled[-1] if submitted_or_filled else {})
        expected_delta = float(expected["应下单数量"])
        actual_quantity = event_quantity(representative)
        fill_quantity = float(representative.get("fillQuantity", 0.0) or 0.0)
        diff_type, explainable, rejected_reason = classify_order_difference(
            expected_delta=expected_delta,
            actual_quantity=actual_quantity,
            events=events,
            rejected_events=rejected_events,
        )
        rows.append(
            {
                "调仓执行时间": expected["调仓执行时间"],
                "symbol": symbol,
                "当前持仓数量": float(expected["当前持仓数量"]),
                "目标持仓数量": float(expected["目标持仓数量"]),
                "应下单数量": expected_delta,
                "实际订单数量": actual_quantity,
                "订单方向": representative.get("direction", ""),
                "订单状态": order_status_summary(events),
                "成交数量": fill_quantity,
                "成交价格": representative.get("fillPrice", 0.0),
                "跳过原因": skip_reason(events, log_text),
                "拒绝原因": rejected_reason,
                "差异类型": diff_type,
                "是否可解释": bool(explainable),
            }
        )
    frame = pd.DataFrame(rows)
    output_file = directory / "07_订单与成交对账.csv"
    frame.to_csv(output_file, index=False, encoding="utf-8-sig")
    diagnostics.to_csv(directory / "07_订单日志诊断.csv", index=False, encoding="utf-8-sig")
    failures = frame.loc[~frame["是否可解释"]]
    return EngineOrderReconciliationResult(
        status="failed" if not failures.empty else "passed",
        first_failed_symbol=None if failures.empty else str(failures.iloc[0]["symbol"]),
        frame=frame,
        output_file=output_file,
        diagnostics=diagnostics,
    )


def group_order_events(order_events: list[dict[str, object]]) -> dict[str, list[list[dict[str, object]]]]:
    grouped_by_order: dict[str, dict[object, list[dict[str, object]]]] = {}
    for event in order_events:
        symbol = normalize_symbol(event.get("symbolValue") or event.get("symbol") or "")
        if symbol:
            order_id = event.get("orderId", len(grouped_by_order.get(symbol, {})))
            grouped_by_order.setdefault(symbol, {}).setdefault(order_id, []).append(event)
    grouped: dict[str, list[list[dict[str, object]]]] = {}
    for symbol, by_order_id in grouped_by_order.items():
        orders = list(by_order_id.values())
        grouped[symbol] = sorted(orders, key=order_event_sort_key)
    return grouped


def order_event_sort_key(events: list[dict[str, object]]) -> tuple[float, float]:
    times = [float(event.get("time") or 0.0) for event in events]
    order_ids = [float(event.get("orderId") or 0.0) for event in events]
    return (min(times) if times else 0.0, min(order_ids) if order_ids else 0.0)


def event_quantity(event: dict[str, object]) -> float:
    if not event:
        return 0.0
    if "quantity" in event:
        return float(event.get("quantity") or 0.0)
    return float(event.get("fillQuantity") or 0.0)


def order_status_summary(events: list[dict[str, object]]) -> str:
    if not events:
        return "missing"
    statuses = [str(event.get("status", "")).lower() for event in events if event.get("status")]
    if "rejected" in statuses:
        return "rejected"
    if "filled" in statuses:
        return "filled"
    if "submitted" in statuses:
        return "submitted"
    return ",".join(statuses)


def classify_order_difference(
    expected_delta: float,
    actual_quantity: float,
    events: list[dict[str, object]],
    rejected_events: list[dict[str, object]],
) -> tuple[str, bool, str]:
    if rejected_events:
        return "订单被拒绝", False, "order_event_rejected"
    if not events and abs(expected_delta) > 1e-12:
        return "缺少订单", False, ""
    if expected_delta * actual_quantity < 0:
        return "订单方向相反", False, ""
    if abs(expected_delta) > 1e-12 and abs(actual_quantity) <= 1e-12:
        return "未成交", False, ""
    return "一致", True, ""


def skip_reason(events: list[dict[str, object]], log_text: str) -> str:
    if events:
        return ""
    if re.search(r"minimum\s+order|single\s+share\s+trade", log_text, flags=re.IGNORECASE):
        return "minimum_order"
    return ""


def scan_engine_log(log_text: str) -> pd.DataFrame:
    patterns = {
        "最小订单提示": r"minimum\s+order|single\s+share\s+trade",
        "订单错误": r"Order\s+Error",
        "买力不足": r"Insufficient\s+buying\s+power",
        "无法提交订单": r"Unable\s+to\s+submit\s+order",
    }
    return pd.DataFrame(
        [{"项目": label, "次数": count_matching_lines(log_text, pattern)} for label, pattern in patterns.items()]
    )


def count_matching_lines(log_text: str, pattern: str) -> int:
    regex = re.compile(pattern, flags=re.IGNORECASE)
    return sum(1 for line in log_text.splitlines() if regex.search(line))
