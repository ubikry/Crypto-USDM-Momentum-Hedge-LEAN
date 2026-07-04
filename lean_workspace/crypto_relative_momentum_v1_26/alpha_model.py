from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd

try:
    from .history_windows import HistoryWindowService, normalize_symbol
    from .profile import StrategyProfile
    from .time_model import normalize_utc, signal_time_for_rebalance
    from .universe_model import StaticUniverseSelector
except ImportError:  # pragma: no cover - LEAN project-local imports
    from history_windows import HistoryWindowService, normalize_symbol
    from profile import StrategyProfile
    from time_model import normalize_utc, signal_time_for_rebalance
    from universe_model import StaticUniverseSelector

try:
    from AlgorithmImports import AlphaModel, Insight, InsightDirection
except ImportError:  # pragma: no cover - local pytest fallback

    class AlphaModel:  # type: ignore[no-redef]
        pass

    class InsightDirection:  # type: ignore[no-redef]
        Up = "Up"
        Down = "Down"
        Flat = "Flat"

    class Insight:  # type: ignore[no-redef]
        @staticmethod
        def Price(symbol: object, period: object, direction: object, *args: object) -> object:  # noqa: N802
            weight = args[-1] if args else None
            return SimpleNamespace(Symbol=symbol, Period=period, Direction=direction, Weight=weight)


class V126RelativeMomentumAlphaModel(AlphaModel):
    def __init__(
        self,
        profile: StrategyProfile,
        universe_selector: StaticUniverseSelector,
        history_windows: HistoryWindowService,
    ) -> None:
        self.profile = profile
        self.universe_selector = universe_selector
        self.history_windows = history_windows
        self.latest_targets: dict[str, float] = {}
        self.latest_signal_time_utc: pd.Timestamp | None = None
        self.entry_filter_targets: dict[str, float] = {}
        self.entry_cooldowns: dict[tuple[str, str], pd.Timestamp] = {}
        self.short_stop_cooldowns: dict[tuple[str, str], pd.Timestamp] = {}
        self.latest_entry_filter_targets: dict[str, float] = {}
        self.latest_exclusions: list[dict[str, object]] = []
        self.latest_candidates: list[dict[str, object]] = []
        self.latest_features: list[dict[str, object]] = []
        self.latest_rankings: list[dict[str, object]] = []
        self.latest_decision: dict[str, object] = {}

    def create_rebalance_insights(self, algorithm: object, scheduled_rebalance_time_utc: object) -> list[object]:
        scheduled = normalize_utc(scheduled_rebalance_time_utc)
        signal_time = signal_time_for_rebalance(scheduled)
        calculation_time = signal_time - pd.Timedelta(hours=1)
        active_symbols = self.universe_selector.active_symbols(calculation_time)
        active_set = {normalize_symbol(symbol) for symbol in active_symbols}
        sample_window = sample_window_diagnostic(self.history_windows, active_symbols, calculation_time)
        rolling_volume = {
            symbol: volume
            for symbol in self.history_windows.symbols()
            if (volume := self.history_windows.rolling_daily_quote_volume(symbol, calculation_time)) is not None
        }
        market_volume = {
            symbol: rolling_volume[symbol]
            for symbol in active_set
            if symbol in rolling_volume and np.isfinite(rolling_volume[symbol])
        }
        if not market_volume:
            self._clear_latest_diagnostics()
            self.latest_decision = signal_decision(
                scheduled_rebalance_time=scheduled,
                signal_time=signal_time,
                calculation_time=calculation_time,
                status="not_ready",
                message="候选池为空" if not active_symbols else "成交额窗口尚未准备好",
                active_symbols=len(active_symbols),
                rolling_ready=len(rolling_volume),
                active_and_rolling=len(market_volume),
                long_count=0,
                short_count=0,
                target_count=0,
                sample_window=sample_window,
            )
            return []

        market_values = pd.Series(market_volume, dtype=float)
        p10 = float(market_values.quantile(0.10))
        p30 = float(market_values.quantile(0.30))
        p40 = float(market_values.quantile(0.40))
        signal_ready_symbols = {
            symbol
            for symbol in rolling_volume
            if self.history_windows.observation_at(symbol, calculation_time) is not None
        }
        long_candidates = [
            symbol
            for symbol, value in rolling_volume.items()
            if symbol in signal_ready_symbols and value >= p40
        ]
        short_candidates = [
            symbol
            for symbol, value in rolling_volume.items()
            if symbol in signal_ready_symbols and p10 <= value < p30
        ]
        momentum = {
            symbol: value
            for symbol in sorted(set(long_candidates) | set(short_candidates))
            if (value := self.history_windows.momentum(symbol, calculation_time)) is not None
        }
        self._record_signal_diagnostics(
            scheduled_rebalance_time=scheduled,
            active_symbols=active_symbols,
            rolling_volume=rolling_volume,
            momentum=momentum,
            long_candidates=long_candidates,
            short_candidates=short_candidates,
        )
        long_symbols = sorted(
            [symbol for symbol in long_candidates if symbol in momentum],
            key=lambda symbol: (-momentum[symbol], symbol),
        )[: self.profile.long_count]
        short_symbols = sorted(
            [symbol for symbol in short_candidates if symbol in momentum and symbol not in set(long_symbols)],
            key=lambda symbol: (momentum[symbol], symbol),
        )[: self.profile.short_count]
        if len(long_symbols) < self.profile.long_count or len(short_symbols) < self.profile.short_count:
            self.latest_decision = signal_decision(
                scheduled_rebalance_time=scheduled,
                signal_time=signal_time,
                calculation_time=calculation_time,
                status="not_ready",
                message="多空候选不足",
                active_symbols=len(active_symbols),
                rolling_ready=len(rolling_volume),
                active_and_rolling=len(market_volume),
                long_count=len(long_symbols),
                short_count=len(short_symbols),
                target_count=0,
                sample_window=sample_window,
            )
            return []

        filtered_long, filtered_short, exclusions = self._apply_entry_filter(
            long_symbols=long_symbols,
            short_symbols=short_symbols,
            volatility_time_utc=signal_time,
            filter_time_utc=scheduled,
        )
        entry_filter_targets = self._build_targets(filtered_long, filtered_short)
        targets = self._apply_stop_cooldown_filter(entry_filter_targets, scheduled)
        self.entry_filter_targets = entry_filter_targets
        self.latest_entry_filter_targets = entry_filter_targets
        self.latest_exclusions = exclusions
        self.latest_targets = targets
        self.latest_signal_time_utc = signal_time
        self.latest_decision = signal_decision(
            scheduled_rebalance_time=scheduled,
            signal_time=signal_time,
            calculation_time=calculation_time,
            status="ready",
            message="",
            active_symbols=len(active_symbols),
            rolling_ready=len(rolling_volume),
            active_and_rolling=len(market_volume),
            long_count=len(long_symbols),
            short_count=len(short_symbols),
            target_count=len(targets),
            sample_window=sample_window,
        )
        return [make_price_insight(symbol, weight, signal_time) for symbol, weight in targets.items()]

    def _clear_latest_diagnostics(self) -> None:
        self.latest_candidates = []
        self.latest_features = []
        self.latest_rankings = []

    def _record_signal_diagnostics(
        self,
        scheduled_rebalance_time: pd.Timestamp,
        active_symbols: list[str],
        rolling_volume: dict[str, float],
        momentum: dict[str, float],
        long_candidates: list[str],
        short_candidates: list[str],
    ) -> None:
        rebalance_time = normalize_utc(scheduled_rebalance_time).isoformat()
        long_set = {normalize_symbol(symbol) for symbol in long_candidates}
        short_set = {normalize_symbol(symbol) for symbol in short_candidates}
        candidate_symbols = sorted(long_set | short_set)
        active_set = {normalize_symbol(symbol) for symbol in active_symbols}
        self.latest_candidates = [
            {
                "调仓执行时间": rebalance_time,
                "symbol": symbol,
                "是否候选": symbol in candidate_symbols,
                "候选原因": candidate_reason(symbol, long_set, short_set),
                "排除原因": "" if symbol in candidate_symbols else "未进入流动性候选分组",
            }
            for symbol in sorted(set(rolling_volume) | active_set)
        ]
        feature_rows: list[dict[str, object]] = []
        for symbol in candidate_symbols:
            if symbol in rolling_volume:
                feature_rows.append(
                    {
                        "调仓执行时间": rebalance_time,
                        "symbol": symbol,
                        "特征名称": "rolling_daily_quote_volume",
                        "特征值": float(rolling_volume[symbol]),
                    }
                )
            if symbol in momentum:
                feature_rows.append(
                    {
                        "调仓执行时间": rebalance_time,
                        "symbol": symbol,
                        "特征名称": "momentum",
                        "特征值": float(momentum[symbol]),
                    }
                )
        self.latest_features = feature_rows
        ranked_symbols = sorted(momentum, key=lambda symbol: (-momentum[symbol], symbol))
        rank_map = {symbol: index + 1 for index, symbol in enumerate(ranked_symbols)}
        denominator = max(len(ranked_symbols) - 1, 1)
        self.latest_rankings = [
            {
                "调仓执行时间": rebalance_time,
                "symbol": symbol,
                "动量值": float(momentum[symbol]),
                "排名": rank_map[symbol],
                "分位": float(1.0 - (rank_map[symbol] - 1) / denominator),
                "方向": ranking_side(symbol, long_set, short_set),
            }
            for symbol in ranked_symbols
        ]

    def _build_targets(self, long_symbols: list[str], short_symbols: list[str]) -> dict[str, float]:
        long_weight = round(self.profile.long_gross / self.profile.long_count, 12)
        short_weight = round(-self.profile.short_gross / self.profile.short_count, 12)
        targets: dict[str, float] = {}
        for symbol in long_symbols:
            targets[normalize_symbol(symbol)] = long_weight
        for symbol in short_symbols:
            targets[normalize_symbol(symbol)] = short_weight
        return targets

    def _apply_entry_filter(
        self,
        long_symbols: list[str],
        short_symbols: list[str],
        volatility_time_utc: pd.Timestamp,
        filter_time_utc: pd.Timestamp,
    ) -> tuple[list[str], list[str], list[dict[str, object]]]:
        volatility = self._trailing_volatility(volatility_time_utc)
        high_vol_symbols: set[str] = set()
        if not volatility.empty:
            threshold = float(volatility.quantile(self.profile.entry_vol_quantile))
            high_vol_symbols = {
                normalize_symbol(symbol)
                for symbol, value in volatility.items()
                if np.isfinite(value) and float(value) >= threshold
            }

        exclusions: list[dict[str, object]] = []
        kept_long = self._filter_entry_side(long_symbols, "long", high_vol_symbols, filter_time_utc, exclusions)
        kept_short = self._filter_entry_side(short_symbols, "short", high_vol_symbols, filter_time_utc, exclusions)
        return kept_long, kept_short, exclusions

    def _filter_entry_side(
        self,
        symbols: list[str],
        side: str,
        high_vol_symbols: set[str],
        signal_time_utc: pd.Timestamp,
        exclusions: list[dict[str, object]],
    ) -> list[str]:
        kept: list[str] = []
        timestamp = normalize_utc(signal_time_utc)
        desired_sign = 1.0 if side == "long" else -1.0
        for raw_symbol in symbols:
            symbol = normalize_symbol(raw_symbol)
            current_sign = np.sign(self.entry_filter_targets.get(symbol, 0.0))
            cooldown_until = self.entry_cooldowns.get((symbol, side))
            if cooldown_until is not None and timestamp < cooldown_until:
                exclusions.append(entry_filter_exclusion(timestamp, symbol, side, "cooldown_active"))
                continue
            if current_sign != desired_sign and symbol in high_vol_symbols:
                self.entry_cooldowns[(symbol, side)] = timestamp + pd.Timedelta(hours=self.profile.entry_block_hours)
                exclusions.append(entry_filter_exclusion(timestamp, symbol, side, "trailing_volatility_top_5pct"))
                continue
            kept.append(symbol)
        return kept

    def _trailing_volatility(self, signal_time_utc: pd.Timestamp) -> pd.Series:
        values: dict[str, float] = {}
        for symbol in self.history_windows.symbols():
            volatility = self.history_windows.trailing_volatility(
                symbol,
                signal_time_utc,
                self.profile.entry_vol_window_hours,
            )
            if volatility is not None:
                values[symbol] = float(volatility)
        return pd.Series(values, dtype=float)

    def _apply_stop_cooldown_filter(self, targets: dict[str, float], timestamp_utc: pd.Timestamp) -> dict[str, float]:
        timestamp = normalize_utc(timestamp_utc)
        filtered: dict[str, float] = {}
        for symbol, weight in targets.items():
            if weight < 0:
                cooldown_until = self.short_stop_cooldowns.get((normalize_symbol(symbol), "short"))
                if cooldown_until is not None and timestamp < cooldown_until:
                    continue
            filtered[symbol] = weight
        return filtered


def entry_filter_exclusion(timestamp: pd.Timestamp, symbol: str, side: str, reason: str) -> dict[str, object]:
    return {
        "signal_time_utc": normalize_utc(timestamp).isoformat(),
        "symbol": normalize_symbol(symbol),
        "side": side,
        "event_type": "entry_filter",
        "reason": reason,
    }


def signal_decision(
    scheduled_rebalance_time: pd.Timestamp,
    signal_time: pd.Timestamp,
    calculation_time: pd.Timestamp,
    status: str,
    message: str,
    active_symbols: int,
    rolling_ready: int,
    active_and_rolling: int,
    long_count: int,
    short_count: int,
    target_count: int,
    sample_window: dict[str, object] | None = None,
) -> dict[str, object]:
    row = {
        "调仓执行时间": normalize_utc(scheduled_rebalance_time).isoformat(),
        "信号时间": normalize_utc(signal_time).isoformat(),
        "计算时间": normalize_utc(calculation_time).isoformat(),
        "status": status,
        "message": message,
        "active_symbols": int(active_symbols),
        "rolling_ready": int(rolling_ready),
        "active_and_rolling": int(active_and_rolling),
        "long_count": int(long_count),
        "short_count": int(short_count),
        "target_count": int(target_count),
    }
    if sample_window:
        row.update(sample_window)
    return row


def sample_window_diagnostic(
    history_windows: HistoryWindowService,
    active_symbols: list[str],
    calculation_time: pd.Timestamp,
) -> dict[str, object]:
    history_symbols = set(history_windows.symbols())
    for raw_symbol in active_symbols:
        symbol = normalize_symbol(raw_symbol)
        if symbol in history_symbols:
            diagnostic = history_windows.window_diagnostic(
                symbol,
                calculation_time,
                include_missing_timestamp=True,
            )
            return {
                "sample_symbol": symbol,
                "sample_window_reason": diagnostic.reason,
                "sample_timestamp_count": diagnostic.timestamp_count,
                "sample_expected_start": diagnostic.expected_start.isoformat(),
                "sample_actual_start": diagnostic.actual_start.isoformat() if diagnostic.actual_start is not None else "",
                "sample_expected_previous": diagnostic.expected_previous.isoformat(),
                "sample_actual_previous": diagnostic.actual_previous.isoformat() if diagnostic.actual_previous is not None else "",
                "sample_first_missing": (
                    diagnostic.first_missing_timestamp.isoformat()
                    if diagnostic.first_missing_timestamp is not None
                    else ""
                ),
            }
    if active_symbols:
        symbol = normalize_symbol(active_symbols[0])
        diagnostic = history_windows.window_diagnostic(
            symbol,
            calculation_time,
            include_missing_timestamp=True,
        )
        return {
            "sample_symbol": symbol,
            "sample_window_reason": diagnostic.reason,
            "sample_timestamp_count": diagnostic.timestamp_count,
            "sample_expected_start": diagnostic.expected_start.isoformat(),
            "sample_actual_start": diagnostic.actual_start.isoformat() if diagnostic.actual_start is not None else "",
            "sample_expected_previous": diagnostic.expected_previous.isoformat(),
            "sample_actual_previous": diagnostic.actual_previous.isoformat() if diagnostic.actual_previous is not None else "",
            "sample_first_missing": (
                diagnostic.first_missing_timestamp.isoformat()
                if diagnostic.first_missing_timestamp is not None
                else ""
            ),
        }
    return {}


def make_price_insight(symbol: str, weight: float, signal_time_utc: pd.Timestamp) -> object:
    if weight > 0:
        direction = InsightDirection.Up
    elif weight < 0:
        direction = InsightDirection.Down
    else:
        direction = InsightDirection.Flat
    try:
        insight = Insight.Price(symbol, timedelta(hours=24), direction, None, None, "v1_26", abs(float(weight)))
    except TypeError:
        insight = Insight.Price(symbol, timedelta(hours=24), direction)
    setattr(insight, "Weight", abs(float(weight)))
    setattr(insight, "GeneratedSignalTimeUtc", normalize_utc(signal_time_utc))
    return insight


def candidate_reason(symbol: str, long_set: set[str], short_set: set[str]) -> str:
    if symbol in long_set and symbol in short_set:
        return "long_candidate,short_candidate"
    if symbol in long_set:
        return "long_candidate"
    if symbol in short_set:
        return "short_candidate"
    return ""


def ranking_side(symbol: str, long_set: set[str], short_set: set[str]) -> str:
    if symbol in long_set:
        return "long"
    if symbol in short_set:
        return "short"
    return "neutral"
