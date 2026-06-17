from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import numpy as np

from .strategy_state import NativeTargetDecision, V126NativeStrategyState, normalize_utc


@dataclass(frozen=True)
class NativeRebalanceLoopResult:
    targets: pd.DataFrame
    decisions: pd.DataFrame
    exclusions: pd.DataFrame
    stop_events: pd.DataFrame


@dataclass(frozen=True)
class TargetFrameComparison:
    max_abs_diff: float
    mismatch_count: int
    summary: pd.DataFrame
    diff_rows: pd.DataFrame


def compare_target_frames(
    native: pd.DataFrame,
    expected: pd.DataFrame,
    tolerance: float = 1e-12,
) -> TargetFrameComparison:
    native = normalize_frame_index(native).sort_index()
    expected = normalize_frame_index(expected).sort_index()
    index = native.index.union(expected.index).sort_values()
    columns = native.columns.union(expected.columns)
    aligned_native = native.reindex(index=index, columns=columns, fill_value=0.0)
    aligned_expected = expected.reindex(index=index, columns=columns, fill_value=0.0)
    diff = aligned_native - aligned_expected
    abs_diff = diff.abs()
    max_abs_diff = float(abs_diff.max().max()) if not abs_diff.empty else 0.0
    mismatch_mask = abs_diff > tolerance
    rows: list[dict[str, object]] = []
    for timestamp in diff.index:
        mismatched_symbols = mismatch_mask.columns[mismatch_mask.loc[timestamp].to_numpy()]
        for symbol in mismatched_symbols:
            rows.append(
                {
                    "timestamp_utc": normalize_utc(timestamp).isoformat(),
                    "symbol": str(symbol),
                    "native_weight": float(aligned_native.loc[timestamp, symbol]),
                    "expected_weight": float(aligned_expected.loc[timestamp, symbol]),
                    "diff": float(diff.loc[timestamp, symbol]),
                    "abs_diff": float(abs_diff.loc[timestamp, symbol]),
                }
            )
    diff_rows = pd.DataFrame(rows)
    summary = pd.DataFrame(
        [
            {
                "max_abs_diff": max_abs_diff,
                "mismatch_count": len(rows),
                "timestamp_count": len(index),
                "symbol_count": len(columns),
                "tolerance": tolerance,
            }
        ]
    )
    return TargetFrameComparison(
        max_abs_diff=max_abs_diff,
        mismatch_count=len(rows),
        summary=summary,
        diff_rows=diff_rows,
    )


def run_native_rebalance_loop(
    close: pd.DataFrame,
    quote_volume: pd.DataFrame,
    funding: pd.DataFrame,
    membership: pd.DataFrame,
    market_top_n: int = 80,
    liquidity_window_hours: int = 300 * 24,
    momentum_lookback_hours: int = 14 * 24,
    rebalance_timezone: str = "Asia/Shanghai",
    rebalance_anchor_hour: int = 9,
    rebalance_frequency_hours: int = 24,
) -> NativeRebalanceLoopResult:
    close = normalize_frame_index(close).sort_index()
    quote_volume = normalize_frame_index(quote_volume).reindex(index=close.index, columns=close.columns)
    funding = normalize_frame_index(funding).reindex(index=close.index, columns=close.columns, fill_value=0.0)
    state = V126NativeStrategyState(
        market_top_n=market_top_n,
        liquidity_window_hours=liquidity_window_hours,
        momentum_lookback_hours=momentum_lookback_hours,
    )
    symbols = close.columns.tolist()
    close_values = close.to_numpy(dtype=float)
    quote_values = quote_volume.to_numpy(dtype=float)
    funding_values = funding.to_numpy(dtype=float)

    target_rows: list[pd.Series] = []
    decisions: list[dict[str, object]] = []
    exclusions: list[dict[str, object]] = []
    for row_index, timestamp in enumerate(close.index):
        valid_positions = np.where(np.isfinite(close_values[row_index]))[0]
        for symbol_position in valid_positions:
            symbol = symbols[symbol_position]
            state.update_normalized_bar(
                normalized_symbol=str(symbol),
                timestamp=timestamp,
                close=float(close_values[row_index, symbol_position]),
                quote_volume=float(quote_values[row_index, symbol_position]),
                funding_rate=float(funding_values[row_index, symbol_position]),
            )

        state.evaluate_stops(timestamp)
        algorithm_time = normalize_utc(timestamp) + pd.Timedelta(hours=1)
        if not is_scheduled_rebalance_time(
            algorithm_time,
            rebalance_timezone=rebalance_timezone,
            rebalance_anchor_hour=rebalance_anchor_hour,
            rebalance_frequency_hours=rebalance_frequency_hours,
        ):
            continue
        decision = state.build_rebalance_targets(algorithm_time, membership)
        decisions.append(decision_row(decision))
        exclusions.extend(decision.exclusions)
        if decision.status != "ready":
            continue
        target = pd.Series(0.0, index=close.columns, name=algorithm_time, dtype=float)
        for symbol, weight in decision.targets.items():
            if symbol in target.index:
                target.loc[symbol] = float(weight)
        target_rows.append(target)
        state.record_submitted_targets(
            decision.targets,
            decision.signal_time_utc,
            entry_filter_targets=decision.entry_filter_targets,
        )

    targets = pd.DataFrame(target_rows, columns=close.columns)
    if not targets.empty:
        targets.index = pd.DatetimeIndex(targets.index)
    return NativeRebalanceLoopResult(
        targets=targets,
        decisions=pd.DataFrame(decisions),
        exclusions=pd.DataFrame(exclusions),
        stop_events=pd.DataFrame(state.stop_events),
    )


def decision_row(decision: NativeTargetDecision) -> dict[str, object]:
    return {
        "status": decision.status,
        "algorithm_time_utc": decision.algorithm_time_utc.isoformat(),
        "signal_time_utc": decision.signal_time_utc.isoformat(),
        "message": decision.message,
        "target_count": len(decision.targets),
    }


def normalize_frame_index(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result.index = pd.DatetimeIndex([normalize_utc(value) for value in result.index])
    return result


def is_scheduled_rebalance_time(
    timestamp: pd.Timestamp,
    rebalance_timezone: str,
    rebalance_anchor_hour: int,
    rebalance_frequency_hours: int,
) -> bool:
    local = normalize_utc(timestamp).tz_convert(rebalance_timezone)
    if local.minute != 0 or local.second != 0 or local.microsecond != 0:
        return False
    anchor = local.normalize() + pd.Timedelta(hours=rebalance_anchor_hour)
    hours_from_anchor = int((local - anchor) / pd.Timedelta(hours=1))
    return hours_from_anchor % rebalance_frequency_hours == 0
