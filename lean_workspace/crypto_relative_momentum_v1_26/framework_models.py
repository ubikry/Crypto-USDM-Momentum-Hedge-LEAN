from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd

try:
    from AlgorithmImports import (
        AlphaModel,
        ExecutionModel,
        InsightDirection,
        ManualUniverseSelectionModel,
        PortfolioConstructionModel,
        PortfolioTarget,
        RiskManagementModel,
    )
except ImportError:  # pragma: no cover - local pytest fallback

    class AlphaModel:  # type: ignore[no-redef]
        pass

    class PortfolioConstructionModel:  # type: ignore[no-redef]
        pass

    class RiskManagementModel:  # type: ignore[no-redef]
        pass

    class ExecutionModel:  # type: ignore[no-redef]
        pass

    class InsightDirection:  # type: ignore[no-redef]
        Up = "Up"
        Down = "Down"
        Flat = "Flat"

    @dataclass(frozen=True)
    class PortfolioTarget:  # type: ignore[no-redef]
        Symbol: object
        Quantity: float

    @dataclass(frozen=True)
    class ManualUniverseSelectionModel:  # type: ignore[no-redef]
        symbols: list[object]

try:
    from .alpha_model import V126RelativeMomentumAlphaModel as CoreAlphaModel
    from .alpha_model import make_price_insight
    from .execution_model import V126BatchExecutionModel
    from .history_windows import HistoryWindowService, normalize_symbol
    from .portfolio_model import make_percent_target
    from .profile import StrategyProfile, get_strategy_profile
    from .risk_model import V126ShortFixedStopRiskManagementModel
    from .time_model import normalize_utc
    from .universe_model import MembershipUniverseSelector, StaticUniverseSelector, parse_bool_series
except ImportError:  # pragma: no cover - LEAN project-local imports
    from alpha_model import V126RelativeMomentumAlphaModel as CoreAlphaModel
    from alpha_model import make_price_insight
    from execution_model import V126BatchExecutionModel
    from history_windows import HistoryWindowService, normalize_symbol
    from portfolio_model import make_percent_target
    from profile import StrategyProfile, get_strategy_profile
    from risk_model import V126ShortFixedStopRiskManagementModel
    from time_model import normalize_utc
    from universe_model import MembershipUniverseSelector, StaticUniverseSelector, parse_bool_series


@dataclass
class V126AlgorithmFrameworkContext:
    membership: pd.DataFrame
    symbols: list[str]
    profile: StrategyProfile = field(default_factory=lambda: get_strategy_profile("v1_26"))
    symbol_objects: dict[str, object] = field(default_factory=dict)
    processed_signal_times: set[pd.Timestamp] = field(default_factory=set)
    bars_seen: int = 0
    rebalance_calls: int = 0
    ready_rebalances: int = 0
    submitted_changes: int = 0
    decision_status_counts: dict[str, int] = field(default_factory=dict)
    decision_message_counts: dict[str, int] = field(default_factory=dict)
    last_rebalance_now: pd.Timestamp | None = None
    last_rebalance_signal: pd.Timestamp | None = None
    previous_targets: dict[str, float] = field(default_factory=dict)
    latest_targets: dict[str, float] = field(default_factory=dict)
    latest_entry_filter_targets: dict[str, float] = field(default_factory=dict)
    pending_risk_liquidations: list[str] = field(default_factory=list)
    current_prices: dict[str, float] = field(default_factory=dict)
    previous_prices: dict[str, float] = field(default_factory=dict)
    expected_order_rows: list[dict[str, object]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.symbols = [normalize_symbol(symbol) for symbol in self.symbols]
        for symbol in self.symbols:
            self.symbol_objects.setdefault(symbol, symbol)
        self.history_windows = HistoryWindowService(
            liquidity_window_hours=self.profile.liquidity_window_hours,
            momentum_lookback_hours=self.profile.momentum_lookback_hours,
        )
        self.universe_selector = (
            MembershipUniverseSelector(self.membership, self.profile.market_top_n)
            if not self.membership.empty
            else StaticUniverseSelector(self.symbols)
        )
        self.core_alpha = CoreAlphaModel(
            profile=self.profile,
            universe_selector=self.universe_selector,
            history_windows=self.history_windows,
        )
        self.core_risk = V126ShortFixedStopRiskManagementModel(
            stop_loss=self.profile.short_stop_loss,
            cooldown_hours=self.profile.short_stop_cooldown_hours,
        )
        self.core_alpha.short_stop_cooldowns = self.core_risk.cooldowns

    def symbol_object(self, symbol: str) -> object:
        normalized = normalize_symbol(symbol)
        return self.symbol_objects.get(normalized, normalized)

    def update_bars(self, timestamp: pd.Timestamp, bars: list[object]) -> None:
        self.current_prices = {}
        for bar in bars:
            symbol = normalize_symbol(getattr(bar, "Symbol", ""))
            bar_time = normalize_utc(getattr(bar, "OpenTimeUtc", timestamp))
            price = float(getattr(bar, "Close", getattr(bar, "Value", 0.0)))
            quote_volume = float(getattr(bar, "QuoteVolume", 0.0))
            funding_rate = float(getattr(bar, "FundingRate", 0.0))
            self.history_windows.update(
                symbol=symbol,
                timestamp=bar_time,
                close=price,
                quote_volume=quote_volume,
                funding_rate=funding_rate,
            )
            self.current_prices[symbol] = price

    def scan_risk_before_alpha(self, timestamp: pd.Timestamp, algorithm: object) -> None:
        hourly_targets = apply_short_cooldowns(self.latest_entry_filter_targets, self.core_risk.cooldowns, timestamp)
        self.core_risk.sync_target_entries(
            target_weights=hourly_targets,
            prices=self.previous_prices or self.current_prices,
            entry_time_utc=timestamp,
        )
        for symbol, price in self.current_prices.items():
            self.core_risk.update_price(symbol, timestamp, price)
        risk_targets = self.core_risk.ManageRisk(
            SimpleNamespace(UtcTime=normalize_utc(timestamp).to_pydatetime()),
            [],
        )
        for target in risk_targets:
            self.pending_risk_liquidations.append(normalize_symbol(getattr(target, "Symbol", "")))

    def mark_hour_complete(self) -> None:
        self.previous_prices = self.current_prices.copy()

    def record_alpha_targets(self, scheduled_rebalance_time: pd.Timestamp, signal_time: pd.Timestamp) -> None:
        previous = self.latest_targets.copy()
        self.previous_targets = previous
        self.latest_targets = self.core_alpha.latest_targets.copy()
        self.latest_entry_filter_targets = self.core_alpha.latest_entry_filter_targets.copy()
        self.last_rebalance_now = scheduled_rebalance_time
        self.last_rebalance_signal = signal_time
        self.ready_rebalances += 1
        changed_symbols = sorted(set(previous) | set(self.latest_targets))
        self.submitted_changes += sum(
            1
            for symbol in changed_symbols
            if abs(float(previous.get(symbol, 0.0)) - float(self.latest_targets.get(symbol, 0.0))) > 1e-12
        )
        self.core_risk.sync_target_entries(
            target_weights=self.latest_targets,
            prices=self.current_prices,
            entry_time_utc=scheduled_rebalance_time,
        )


class V126RelativeMomentumAlphaModel(AlphaModel):
    def __init__(self, context: V126AlgorithmFrameworkContext) -> None:
        self.context = context

    def Update(self, algorithm: object, data: object) -> list[object]:  # noqa: N802 - LEAN API
        bars_by_time = group_bars_by_end_time(iter_usdm_hourly_bars(data))
        self.context.bars_seen += sum(len(bars) for bars in bars_by_time.values())
        insights: list[object] = []
        for timestamp, bars in sorted(bars_by_time.items()):
            self.context.update_bars(timestamp, bars)
            self.context.scan_risk_before_alpha(timestamp, algorithm)
            insights.extend(self._maybe_emit_rebalance_insights(timestamp, algorithm))
            self.context.mark_hour_complete()
        return insights

    def _maybe_emit_rebalance_insights(self, signal_time_utc: pd.Timestamp, algorithm: object) -> list[object]:
        scheduled_rebalance_time = normalize_utc(signal_time_utc)
        if not is_profile_rebalance_time(scheduled_rebalance_time, self.context.profile):
            return []
        signal_time = scheduled_rebalance_time - pd.Timedelta(hours=1)
        if signal_time in self.context.processed_signal_times:
            return []
        self.context.processed_signal_times.add(signal_time)
        self.context.rebalance_calls += 1
        core_insights = self.context.core_alpha.create_rebalance_insights(algorithm, scheduled_rebalance_time)
        if not core_insights:
            decision = getattr(self.context.core_alpha, "latest_decision", {})
            status = str(decision.get("status", "not_ready") or "not_ready")
            message = str(decision.get("message", "") or "no_insights")
            self.context.decision_status_counts[status] = self.context.decision_status_counts.get(status, 0) + 1
            self.context.decision_message_counts[message] = self.context.decision_message_counts.get(message, 0) + 1
            return []
        self.context.decision_status_counts["ready"] = self.context.decision_status_counts.get("ready", 0) + 1
        self.context.record_alpha_targets(scheduled_rebalance_time, signal_time)
        return core_insights


class V126PortfolioConstructionModel(PortfolioConstructionModel):
    def __init__(self, context: V126AlgorithmFrameworkContext) -> None:
        self.context = context
        self._last_emitted_rebalance_time: object | None = None

    def CreateTargets(self, algorithm: object, insights: object) -> list[object]:  # noqa: N802 - LEAN API
        rebalance_time = getattr(self.context, "last_rebalance_now", None)
        if rebalance_time is not None and rebalance_time == self._last_emitted_rebalance_time:
            return []
        previous_targets = getattr(self.context, "previous_targets", {}) or {}
        latest_targets = getattr(self.context, "latest_targets", {}) or {}
        symbols = sorted(set(previous_targets) | set(latest_targets))
        targets = [
            make_percent_target(
                algorithm,
                self.context.symbol_object(symbol),
                float(latest_targets.get(symbol, 0.0)),
            )
            for symbol in symbols
        ]
        if rebalance_time is not None:
            self._last_emitted_rebalance_time = rebalance_time
        return targets


class V126RiskManagementModel(RiskManagementModel):
    def __init__(self, context: V126AlgorithmFrameworkContext) -> None:
        self.context = context

    def ManageRisk(self, algorithm: object, targets: object) -> list[object]:  # noqa: N802 - LEAN API
        stopped = list(dict.fromkeys(self.context.pending_risk_liquidations))
        self.context.pending_risk_liquidations.clear()
        return [PortfolioTarget(self.context.symbol_object(symbol), 0.0) for symbol in stopped if symbol]


def add_flat_insights_for_removed_symbols(
    core_insights: list[object],
    previous_targets: dict[str, float],
    current_targets: dict[str, float],
    context: V126AlgorithmFrameworkContext,
    signal_time: pd.Timestamp,
) -> list[object]:
    insights = list(core_insights)
    for symbol in sorted(set(previous_targets) - set(current_targets)):
        insights.append(make_price_insight(context.symbol_object(symbol), 0.0, signal_time))
    return insights


def make_static_universe_model(symbols: list[object]) -> object:
    return ManualUniverseSelectionModel(symbols)


def make_execution_model(context: V126AlgorithmFrameworkContext | None = None) -> object:
    return V126BatchExecutionModel(context=context)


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


def is_profile_rebalance_time(timestamp: object, profile: StrategyProfile) -> bool:
    current = normalize_utc(timestamp)
    local = current.tz_convert(profile.rebalance_timezone)
    return (
        local.hour == int(profile.rebalance_anchor_hour)
        and local.minute == 0
        and local.second == 0
        and local.microsecond == 0
    )


def group_bars_by_open_time(bars: list[object]) -> dict[pd.Timestamp, list[object]]:
    grouped: dict[pd.Timestamp, list[object]] = {}
    for bar in bars:
        open_time = getattr(bar, "OpenTimeUtc", getattr(bar, "Time", None))
        if open_time is None:
            continue
        grouped.setdefault(normalize_utc(open_time), []).append(bar)
    return grouped


def group_bars_by_end_time(bars: list[object]) -> dict[pd.Timestamp, list[object]]:
    grouped: dict[pd.Timestamp, list[object]] = {}
    for bar in bars:
        end_time = getattr(bar, "EndTimeUtc", getattr(bar, "EndTime", None))
        if end_time is None:
            end_time = getattr(bar, "OpenTimeUtc", getattr(bar, "Time", None))
        if end_time is None:
            continue
        grouped.setdefault(normalize_utc(end_time), []).append(bar)
    return grouped


def iter_usdm_hourly_bars(data: object) -> list[object]:
    if data is None:
        return []
    if isinstance(data, dict):
        return [bar for bar in data.values() if is_usdm_hourly_bar(bar)]
    getter = getattr(data, "Get", None)
    if callable(getter):
        try:
            from custom_data import CrmUsdmHourlyBar  # type: ignore
        except Exception:
            try:
                from .custom_data import CrmUsdmHourlyBar  # type: ignore
            except Exception:
                CrmUsdmHourlyBar = object  # type: ignore
        custom = getter(CrmUsdmHourlyBar)
        bars = coerce_usdm_hourly_bars(custom)
        if bars:
            return bars
    return coerce_usdm_hourly_bars(data)


def coerce_usdm_hourly_bars(value: object) -> list[object]:
    if value is None:
        return []
    if isinstance(value, dict):
        return [bar for bar in value.values() if is_usdm_hourly_bar(bar)]
    values = getattr(value, "Values", None)
    if values is not None:
        if callable(values):
            values = values()
        return [bar for bar in list(values) if is_usdm_hourly_bar(bar)]
    items = getattr(value, "items", None)
    if callable(items):
        return [bar for _, bar in items() if is_usdm_hourly_bar(bar)]
    try:
        return [bar for bar in list(value) if is_usdm_hourly_bar(bar)]  # type: ignore[arg-type]
    except TypeError:
        return [value] if is_usdm_hourly_bar(value) else []


def is_usdm_hourly_bar(value: object) -> bool:
    return all(hasattr(value, name) for name in ["OpenTimeUtc", "Close", "QuoteVolume"])


def load_symbols_file(path: str | None) -> list[str]:
    if not path:
        return []
    frame = pd.read_csv(resolve_data_file_path(path))
    column = find_column(frame, ["symbol", "合约"])
    return [normalize_symbol(symbol) for symbol in frame[column].dropna()]


def load_membership_csv(path: str | None) -> pd.DataFrame:
    if not path:
        return pd.DataFrame()
    frame = pd.read_csv(resolve_data_file_path(path))
    for column in ["snapshot_date", "快照日期", "effective_start", "生效开始", "effective_end", "生效结束"]:
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], utc=True)
    for column in ["eligible", "是否进入该半年交易池", "是否属于TopN", "是否有本地K线"]:
        if column in frame.columns:
            frame[column] = parse_bool_series(frame[column])
    return frame


def resolve_data_file_path(path: str) -> Path:
    candidate = Path(path)
    if candidate.is_absolute() or candidate.exists():
        return candidate
    try:
        from QuantConnect import Globals  # type: ignore

        parts = candidate.parts
        if parts and parts[0].lower() == "data":
            candidate = Path(*parts[1:])
        return Path(Globals.DataFolder) / candidate
    except Exception:
        return candidate


def find_column(frame: pd.DataFrame, names: list[str]) -> str:
    for name in names:
        if name in frame.columns:
            return name
    raise KeyError(f"Missing required column. Tried: {names}")


def symbol_value(symbol: Any) -> str:
    return normalize_symbol(symbol)
