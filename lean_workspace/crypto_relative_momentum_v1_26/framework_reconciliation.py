from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

try:
    from .history_windows import normalize_symbol
    from .reconciliation_schema import DEFAULT_TOLERANCES
except ImportError:  # pragma: no cover - LEAN project-local imports
    from history_windows import normalize_symbol
    from reconciliation_schema import DEFAULT_TOLERANCES


@dataclass(frozen=True)
class FrameworkReconciliationResult:
    status: str
    first_failed_symbol: str | None
    frame: pd.DataFrame
    output_file: Path


def reconcile_framework_outputs(
    rebalance_time: object,
    expected_target_weights: dict[str, float],
    insights: object,
    portfolio_targets: object,
    risk_targets: object,
    report_dir: str | Path,
) -> FrameworkReconciliationResult:
    directory = Path(report_dir)
    directory.mkdir(parents=True, exist_ok=True)
    frame = build_framework_reconciliation_frame(
        rebalance_time=rebalance_time,
        expected_target_weights=expected_target_weights,
        insights=insights,
        portfolio_targets=portfolio_targets,
        risk_targets=risk_targets,
    )
    output_file = directory / "06_Framework对账.csv"
    frame.to_csv(output_file, index=False, encoding="utf-8-sig")
    failures = frame.loc[~frame["是否一致"]]
    return FrameworkReconciliationResult(
        status="failed" if not failures.empty else "passed",
        first_failed_symbol=None if failures.empty else str(failures.iloc[0]["symbol"]),
        frame=frame,
        output_file=output_file,
    )


def build_framework_reconciliation_frame(
    rebalance_time: object,
    expected_target_weights: dict[str, float],
    insights: object,
    portfolio_targets: object,
    risk_targets: object,
) -> pd.DataFrame:
    insight_weights = signed_insight_weights(insights)
    insight_directions = insight_direction_map(insights)
    target_quantities = target_quantity_map(portfolio_targets)
    risk_quantities = target_quantity_map(risk_targets)

    symbols = sorted(
        set(normalize_symbol(symbol) for symbol in expected_target_weights)
        | set(insight_weights)
        | set(target_quantities)
        | set(risk_quantities)
    )
    rows: list[dict[str, object]] = []
    for symbol in symbols:
        expected = float(expected_target_weights.get(symbol, 0.0))
        insight_weight = insight_weights.get(symbol)
        target_quantity = target_quantities.get(symbol)
        risk_quantity = risk_quantities.get(symbol)
        risk_modified = risk_quantity is not None
        diff_type = framework_diff_type(
            expected=expected,
            insight_weight=insight_weight,
            portfolio_target=target_quantity,
            risk_modified=risk_modified,
        )
        consistent = diff_type == "一致"
        rows.append(
            {
                "层级": "L6",
                "调仓执行时间": normalize_timestamp(rebalance_time),
                "symbol": symbol,
                "目标权重": expected,
                "Insight方向": insight_directions.get(symbol),
                "Insight权重": insight_weight,
                "PortfolioTarget数量": target_quantity,
                "PortfolioTarget估算权重": target_quantity,
                "Risk是否修改": bool(risk_modified),
                "Risk目标数量": risk_quantity,
                "Risk修改原因": "risk_target" if risk_modified else "",
                "差异类型": diff_type,
                "是否一致": bool(consistent),
            }
        )
    return pd.DataFrame(rows)


def signed_insight_weights(insights: object) -> dict[str, float]:
    weights: dict[str, float] = {}
    for insight in coerce_iterable(insights):
        symbol = normalize_symbol(getattr(insight, "Symbol", ""))
        if not symbol:
            continue
        direction = str(getattr(insight, "Direction", "")).lower()
        weight = abs(float(getattr(insight, "Weight", 0.0) or 0.0))
        if "down" in direction:
            weights[symbol] = -weight
        elif "flat" in direction:
            weights[symbol] = 0.0
        else:
            weights[symbol] = weight
    return weights


def insight_direction_map(insights: object) -> dict[str, str]:
    directions: dict[str, str] = {}
    for insight in coerce_iterable(insights):
        symbol = normalize_symbol(getattr(insight, "Symbol", ""))
        if symbol:
            directions[symbol] = str(getattr(insight, "Direction", ""))
    return directions


def target_quantity_map(targets: object) -> dict[str, float]:
    quantities: dict[str, float] = {}
    for target in coerce_iterable(targets):
        symbol = normalize_symbol(getattr(target, "Symbol", ""))
        if symbol:
            quantities[symbol] = float(getattr(target, "Quantity", 0.0) or 0.0)
    return quantities


def coerce_iterable(value: object) -> list[object]:
    if value is None:
        return []
    values = getattr(value, "Values", None)
    if values is not None:
        if callable(values):
            values = values()
        return list(values)
    try:
        return list(value)  # type: ignore[arg-type]
    except TypeError:
        return [value]


def framework_diff_type(
    expected: float,
    insight_weight: float | None,
    portfolio_target: float | None,
    risk_modified: bool,
) -> str:
    if risk_modified:
        return "Risk修改目标"
    if abs(expected) > DEFAULT_TOLERANCES.weight and insight_weight is None:
        return "缺少Insight"
    if insight_weight is not None and abs(insight_weight - expected) > DEFAULT_TOLERANCES.weight:
        return "Insight权重差异"
    if abs(expected) > DEFAULT_TOLERANCES.weight and portfolio_target is None:
        return "缺少PortfolioTarget"
    if portfolio_target is not None and abs(portfolio_target - expected) > DEFAULT_TOLERANCES.weight:
        return "PortfolioTarget差异"
    return "一致"


def normalize_timestamp(value: object) -> str:
    return pd.Timestamp(value).tz_convert("UTC").isoformat() if pd.Timestamp(value).tzinfo else pd.Timestamp(value).tz_localize("UTC").isoformat()
