from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from .alpha_model import V126RelativeMomentumAlphaModel
from .diagnostics import AlignmentDiagnostics
from .framework_reconciliation import build_framework_reconciliation_frame
from .history_windows import HistoryWindowService, normalize_symbol
from .portfolio_model import V126InsightWeightingPortfolioConstructionModel
from .profile import StrategyProfile, get_strategy_profile
from .risk_model import V126ShortFixedStopRiskManagementModel
from .time_model import normalize_utc, signal_time_for_rebalance
from .universe_model import MembershipUniverseSelector, StaticUniverseSelector


@dataclass(frozen=True)
class AFRebalanceLoopResult:
    targets: pd.DataFrame
    entry_filter_targets: pd.DataFrame
    framework: pd.DataFrame
    decisions: pd.DataFrame
    rebalances: pd.DataFrame
    exclusions: pd.DataFrame
    stop_events: pd.DataFrame
    candidates: pd.DataFrame
    features: pd.DataFrame
    rankings: pd.DataFrame


def run_af_rebalance_loop(
    close: pd.DataFrame,
    quote_volume: pd.DataFrame,
    funding: pd.DataFrame,
    membership: pd.DataFrame,
    profile: StrategyProfile | None = None,
    rebalance_frequency_hours: int = 24,
) -> AFRebalanceLoopResult:
    active_profile = profile or get_strategy_profile("v1_26")
    close = normalize_frame_index(close).sort_index()
    quote_volume = normalize_frame_index(quote_volume).reindex(index=close.index, columns=close.columns)
    funding = normalize_frame_index(funding).reindex(index=close.index, columns=close.columns, fill_value=0.0)

    history_windows = HistoryWindowService(
        liquidity_window_hours=active_profile.liquidity_window_hours,
        momentum_lookback_hours=active_profile.momentum_lookback_hours,
    )
    universe_selector = (
        MembershipUniverseSelector(membership, active_profile.market_top_n)
        if not membership.empty
        else StaticUniverseSelector([str(column) for column in close.columns])
    )
    alpha = V126RelativeMomentumAlphaModel(
        profile=active_profile,
        universe_selector=universe_selector,
        history_windows=history_windows,
    )
    risk = V126ShortFixedStopRiskManagementModel(
        stop_loss=active_profile.short_stop_loss,
        cooldown_hours=active_profile.short_stop_cooldown_hours,
    )
    alpha.short_stop_cooldowns = risk.cooldowns
    portfolio = V126InsightWeightingPortfolioConstructionModel()
    diagnostics = AlignmentDiagnostics()
    target_rows: list[pd.Series] = []
    entry_filter_target_rows: list[pd.Series] = []
    exclusions: list[dict[str, object]] = []
    candidate_rows: list[dict[str, object]] = []
    feature_rows: list[dict[str, object]] = []
    ranking_rows: list[dict[str, object]] = []
    decision_rows: list[dict[str, object]] = []
    framework_frames: list[pd.DataFrame] = []
    risk_base_targets: dict[str, float] = {}
    previous_prices: dict[str, float] = {}

    close_values = close.to_numpy(dtype=float)
    quote_values = quote_volume.to_numpy(dtype=float)
    funding_values = funding.to_numpy(dtype=float)
    symbols = [normalize_symbol(column) for column in close.columns]

    for row_index, timestamp in enumerate(close.index):
        update_history_windows(
            history_windows=history_windows,
            timestamp=timestamp,
            symbols=symbols,
            close_values=close_values[row_index],
            quote_values=quote_values[row_index],
            funding_values=funding_values[row_index],
        )
        current_prices = price_map(symbols, close_values[row_index])
        hourly_risk_targets = apply_short_cooldowns(risk_base_targets, risk.cooldowns, timestamp)
        risk.sync_target_entries(
            target_weights=hourly_risk_targets,
            prices=previous_prices or current_prices,
            entry_time_utc=timestamp,
        )
        for symbol, price in current_prices.items():
            risk.update_price(symbol, timestamp, price)
        risk.ManageRisk(SimpleNamespace(UtcTime=normalize_utc(timestamp).to_pydatetime()), [])

        scheduled_rebalance_time = normalize_utc(timestamp) + pd.Timedelta(hours=1)
        if not is_scheduled_rebalance_time(
            scheduled_rebalance_time,
            rebalance_timezone=active_profile.rebalance_timezone,
            rebalance_anchor_hour=active_profile.rebalance_anchor_hour,
            rebalance_frequency_hours=rebalance_frequency_hours,
        ):
            previous_prices = current_prices
            continue

        algorithm = SimpleNamespace(UtcTime=scheduled_rebalance_time.to_pydatetime())
        insights = alpha.create_rebalance_insights(algorithm, scheduled_rebalance_time)
        if alpha.latest_decision:
            decision_rows.append(alpha.latest_decision.copy())
        candidate_rows.extend(alpha.latest_candidates)
        feature_rows.extend(alpha.latest_features)
        ranking_rows.extend(alpha.latest_rankings)
        if alpha.latest_entry_filter_targets:
            entry_filter_row = pd.Series(0.0, index=symbols, name=scheduled_rebalance_time, dtype=float)
            for symbol, weight in alpha.latest_entry_filter_targets.items():
                if symbol in entry_filter_row.index:
                    entry_filter_row.loc[symbol] = float(weight)
            entry_filter_target_rows.append(entry_filter_row)
        targets = portfolio.CreateTargets(algorithm, insights)
        target_weights = target_weights_from_portfolio_targets(targets)
        framework_frames.append(
            build_framework_reconciliation_frame(
                rebalance_time=scheduled_rebalance_time,
                expected_target_weights=alpha.latest_targets,
                insights=insights,
                portfolio_targets=targets,
                risk_targets=[],
            )
        )
        if not target_weights:
            previous_prices = current_prices
            continue

        row = pd.Series(0.0, index=symbols, name=scheduled_rebalance_time, dtype=float)
        for symbol, weight in target_weights.items():
            if symbol in row.index:
                row.loc[symbol] = float(weight)
        target_rows.append(row)
        diagnostics.record_rebalance(
            scheduled_rebalance_time_utc=scheduled_rebalance_time,
            signal_time_utc=signal_time_for_rebalance(scheduled_rebalance_time),
            targets=target_weights,
        )
        exclusions.extend(alpha.latest_exclusions)
        risk_base_targets = alpha.latest_entry_filter_targets.copy()
        risk.sync_target_entries(
            target_weights=target_weights,
            prices=current_prices,
            entry_time_utc=scheduled_rebalance_time,
        )
        previous_prices = current_prices

    targets_frame = pd.DataFrame(target_rows, columns=symbols)
    if not targets_frame.empty:
        targets_frame.index = pd.DatetimeIndex(targets_frame.index)
    entry_filter_targets_frame = pd.DataFrame(entry_filter_target_rows, columns=symbols)
    if not entry_filter_targets_frame.empty:
        entry_filter_targets_frame.index = pd.DatetimeIndex(entry_filter_targets_frame.index)
    return AFRebalanceLoopResult(
        targets=targets_frame,
        entry_filter_targets=entry_filter_targets_frame,
        framework=pd.concat(framework_frames, ignore_index=True, sort=False) if framework_frames else empty_framework_frame(),
        decisions=pd.DataFrame(decision_rows) if decision_rows else empty_decisions_frame(),
        rebalances=diagnostics.rebalances_frame(),
        exclusions=pd.DataFrame(exclusions) if exclusions else empty_exclusions_frame(),
        stop_events=pd.DataFrame(risk.stop_events),
        candidates=pd.DataFrame(candidate_rows) if candidate_rows else empty_candidates_frame(),
        features=pd.DataFrame(feature_rows) if feature_rows else empty_features_frame(),
        rankings=pd.DataFrame(ranking_rows) if ranking_rows else empty_rankings_frame(),
    )


def update_history_windows(
    history_windows: HistoryWindowService,
    timestamp: object,
    symbols: list[str],
    close_values: np.ndarray,
    quote_values: np.ndarray,
    funding_values: np.ndarray,
) -> None:
    valid_positions = np.where(np.isfinite(close_values))[0]
    for position in valid_positions:
        history_windows.update(
            symbol=symbols[position],
            timestamp=timestamp,
            close=float(close_values[position]),
            quote_volume=float(quote_values[position]),
            funding_rate=float(funding_values[position]),
        )


def target_weights_from_portfolio_targets(targets: object) -> dict[str, float]:
    weights: dict[str, float] = {}
    try:
        iterable = list(targets)  # type: ignore[arg-type]
    except TypeError:
        iterable = [targets]
    for target in iterable:
        symbol = normalize_symbol(getattr(target, "Symbol", ""))
        if not symbol:
            continue
        weights[symbol] = float(getattr(target, "Quantity", 0.0) or 0.0)
    return weights


def price_map(symbols: list[str], values: np.ndarray) -> dict[str, float]:
    prices: dict[str, float] = {}
    for position in np.where(np.isfinite(values))[0]:
        prices[symbols[position]] = float(values[position])
    return prices


def apply_short_cooldowns(
    targets: dict[str, float],
    cooldowns: dict[tuple[str, str], pd.Timestamp],
    timestamp: object,
) -> dict[str, float]:
    current_time = normalize_utc(timestamp)
    filtered: dict[str, float] = {}
    for symbol, weight in targets.items():
        normalized_symbol = normalize_symbol(symbol)
        if weight < 0:
            cooldown_until = cooldowns.get((normalized_symbol, "short"))
            if cooldown_until is not None and current_time < cooldown_until:
                continue
        filtered[normalized_symbol] = float(weight)
    return filtered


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


def empty_exclusions_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=["signal_time_utc", "symbol", "side", "event_type", "reason"])


def empty_candidates_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=["调仓执行时间", "symbol", "是否候选", "候选原因", "排除原因"])


def empty_features_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=["调仓执行时间", "symbol", "特征名称", "特征值"])


def empty_rankings_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=["调仓执行时间", "symbol", "动量值", "排名", "分位", "方向"])


def empty_framework_frame() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "层级",
            "调仓执行时间",
            "symbol",
            "目标权重",
            "Insight方向",
            "Insight权重",
            "PortfolioTarget数量",
            "PortfolioTarget估算权重",
            "Risk是否修改",
            "Risk目标数量",
            "Risk修改原因",
            "差异类型",
            "是否一致",
        ]
    )


def empty_decisions_frame() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "调仓执行时间",
            "信号时间",
            "计算时间",
            "status",
            "message",
            "active_symbols",
            "rolling_ready",
            "active_and_rolling",
            "long_count",
            "short_count",
            "target_count",
            "sample_symbol",
            "sample_window_reason",
            "sample_timestamp_count",
            "sample_expected_start",
            "sample_actual_start",
            "sample_expected_previous",
            "sample_actual_previous",
        ]
    )


def write_af_rebalance_diagnostics(result: AFRebalanceLoopResult, output_dir: str | Path) -> dict[str, Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    outputs = {
        "AF候选池": directory / "AF候选池.csv",
        "AF特征值": directory / "AF特征值.csv",
        "AF排名与分组": directory / "AF排名与分组.csv",
        "AF信号决策": directory / "AF信号决策.csv",
        "AF开仓过滤后目标权重": directory / "AF开仓过滤后目标权重.csv",
        "AF Framework对账": directory / "AF Framework对账.csv",
    }
    result.candidates.to_csv(outputs["AF候选池"], index=False)
    result.features.to_csv(outputs["AF特征值"], index=False)
    result.rankings.to_csv(outputs["AF排名与分组"], index=False)
    result.decisions.to_csv(outputs["AF信号决策"], index=False)
    with_timestamp_column(result.entry_filter_targets).to_csv(outputs["AF开仓过滤后目标权重"], index=False)
    result.framework.to_csv(outputs["AF Framework对账"], index=False)
    return outputs


def with_timestamp_column(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    if result.empty:
        return pd.DataFrame(columns=["时间"])
    result.insert(0, "时间", pd.DatetimeIndex(result.index).map(lambda value: normalize_utc(value).isoformat()))
    return result
