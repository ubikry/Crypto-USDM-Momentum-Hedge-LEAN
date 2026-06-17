from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class HourlyObservation:
    kline_open_time_utc: pd.Timestamp
    close: float
    quote_volume: float
    funding_rate: float = 0.0


@dataclass(frozen=True)
class NativeTargetDecision:
    status: str
    algorithm_time_utc: pd.Timestamp
    signal_time_utc: pd.Timestamp
    targets: dict[str, float]
    message: str = ""
    signal_rows: list[dict[str, object]] = field(default_factory=list)
    candidate_diagnostics: list[dict[str, object]] = field(default_factory=list)
    exclusions: list[dict[str, object]] = field(default_factory=list)
    entry_filter_targets: dict[str, float] = field(default_factory=dict)


class V126NativeStrategyState:
    """事件式 v1.26 策略状态，供 LEAN OnData/Rebalance 调用。"""

    def __init__(
        self,
        market_top_n: int = 80,
        liquidity_window_hours: int = 300 * 24,
        momentum_lookback_hours: int = 14 * 24,
        entry_vol_window_hours: int = 24,
        entry_vol_quantile: float = 0.95,
        entry_block_hours: int = 24,
        long_count: int = 8,
        short_count: int = 8,
        long_gross: float = 0.5,
        short_gross: float = 0.5,
        short_stop_loss: float = 0.20,
        short_stop_cooldown_hours: int = 24,
    ) -> None:
        self.market_top_n = market_top_n
        self.liquidity_window_hours = liquidity_window_hours
        self.momentum_lookback_hours = momentum_lookback_hours
        self.entry_vol_window_hours = entry_vol_window_hours
        self.entry_vol_quantile = entry_vol_quantile
        self.entry_block_hours = entry_block_hours
        self.long_count = long_count
        self.short_count = short_count
        self.long_gross = long_gross
        self.short_gross = short_gross
        self.short_stop_loss = short_stop_loss
        self.short_stop_cooldown_hours = short_stop_cooldown_hours
        self._bars: dict[str, dict[pd.Timestamp, HourlyObservation]] = {}
        self._bar_timestamps: dict[str, list[pd.Timestamp]] = {}
        self._bar_observations: dict[str, list[HourlyObservation]] = {}
        self._quote_prefix_sums: dict[str, list[float]] = {}
        self._quote_prefix_nan_counts: dict[str, list[int]] = {}
        self._return_prefix_sums: dict[str, list[float]] = {}
        self._return_square_prefix_sums: dict[str, list[float]] = {}
        self._return_prefix_nan_counts: dict[str, list[int]] = {}
        self.current_targets: dict[str, float] = {}
        self.entry_filter_targets: dict[str, float] = {}
        self.entry_prices: dict[str, float] = {}
        self.entry_cooldowns: dict[tuple[str, str], pd.Timestamp] = {}
        self.stop_cooldowns: dict[tuple[str, str], pd.Timestamp] = {}
        self.stop_events: list[dict[str, object]] = []

    def update_bar(
        self,
        symbol: str,
        kline_open_time_utc: pd.Timestamp,
        close: float,
        quote_volume: float,
        funding_rate: float = 0.0,
    ) -> None:
        normalized_symbol = normalize_symbol(symbol)
        timestamp = normalize_utc(kline_open_time_utc)
        self.update_normalized_bar(
            normalized_symbol=normalized_symbol,
            timestamp=timestamp,
            close=close,
            quote_volume=quote_volume,
            funding_rate=funding_rate,
        )

    def update_normalized_bar(
        self,
        normalized_symbol: str,
        timestamp: pd.Timestamp,
        close: float,
        quote_volume: float,
        funding_rate: float = 0.0,
    ) -> None:
        observation = HourlyObservation(
            kline_open_time_utc=timestamp,
            close=float(close),
            quote_volume=float(quote_volume),
            funding_rate=float(funding_rate),
        )
        self._bars.setdefault(normalized_symbol, {})[timestamp] = observation
        self._append_observation(normalized_symbol, observation)

    def update_custom_bar(self, bar: object) -> None:
        symbol = normalize_symbol(getattr(bar, "Symbol", ""))
        open_time = getattr(bar, "OpenTimeUtc", getattr(bar, "Time", None))
        if open_time is None:
            return
        self.update_bar(
            symbol=symbol,
            kline_open_time_utc=pd.Timestamp(open_time),
            close=float(getattr(bar, "Close", getattr(bar, "Value", 0.0))),
            quote_volume=float(getattr(bar, "QuoteVolume", 0.0)),
            funding_rate=float(getattr(bar, "FundingRate", 0.0)),
        )

    def build_rebalance_targets(
        self,
        algorithm_time_utc: pd.Timestamp,
        membership: pd.DataFrame,
    ) -> NativeTargetDecision:
        now = normalize_utc(algorithm_time_utc)
        signal_time = now - pd.Timedelta(hours=1)
        calculation_time = signal_time - pd.Timedelta(hours=1)
        if not self._has_any_bar_at(signal_time):
            return NativeTargetDecision("not_ready", now, signal_time, {}, "缺少计划调仓对应的信号 K 线")
        if membership.empty:
            return NativeTargetDecision("not_ready", now, signal_time, {}, "没有候选池 membership")

        active_symbols = active_membership_symbols(membership, calculation_time, self.market_top_n)
        if not active_symbols:
            return NativeTargetDecision("ready", now, signal_time, {}, "候选池为空")

        rolling_volume = {
            symbol: volume
            for symbol in self._bars
            if (volume := self._rolling_daily_quote_volume(symbol, calculation_time)) is not None
        }
        market_volume = {symbol: rolling_volume[symbol] for symbol in active_symbols if symbol in rolling_volume}
        if not market_volume:
            return NativeTargetDecision("ready", now, signal_time, {}, "成交额窗口尚未准备好")

        market_values = pd.Series(market_volume, dtype=float)
        p10 = float(market_values.quantile(0.10))
        p30 = float(market_values.quantile(0.30))
        p40 = float(market_values.quantile(0.40))
        long_candidates = [symbol for symbol, value in rolling_volume.items() if value >= p40]
        short_candidates = [symbol for symbol, value in rolling_volume.items() if value >= p10 and value < p30]
        diagnostics = [
            {"side": "long", "candidate_count": len(long_candidates), "source": "rolling_quote_volume_p40"},
            {"side": "short", "candidate_count": len(short_candidates), "source": "rolling_quote_volume_p10_p30"},
        ]

        momentum = self._momentum(calculation_time, sorted(set(long_candidates + short_candidates)))
        long_symbols = self._rank_long_symbols(momentum, long_candidates)
        if len(long_symbols) < self.long_count:
            return NativeTargetDecision("ready", now, signal_time, {}, "多头候选不足", candidate_diagnostics=diagnostics)
        short_symbols = self._rank_short_symbols(momentum, short_candidates, set(long_symbols))
        if len(short_symbols) < self.short_count:
            return NativeTargetDecision("ready", now, signal_time, {}, "空头候选不足", candidate_diagnostics=diagnostics)

        volatility = self._trailing_volatility(signal_time)
        filtered_long, filtered_short, exclusions = self._apply_entry_filter(
            long_symbols=long_symbols,
            short_symbols=short_symbols,
            volatility=volatility,
            timestamp=now,
        )
        entry_filter_targets = self._build_targets(filtered_long, filtered_short)
        targets = self._apply_stop_cooldown_filter(entry_filter_targets, now)
        signal_rows = self._signal_rows(signal_time, filtered_long, filtered_short, targets, momentum)
        return NativeTargetDecision(
            status="ready",
            algorithm_time_utc=now,
            signal_time_utc=signal_time,
            targets=targets,
            signal_rows=signal_rows,
            candidate_diagnostics=diagnostics,
            exclusions=exclusions,
            entry_filter_targets=entry_filter_targets,
        )

    def record_submitted_targets(
        self,
        targets: dict[str, float],
        signal_time_utc: pd.Timestamp,
        entry_filter_targets: dict[str, float] | None = None,
    ) -> None:
        signal_time = normalize_utc(signal_time_utc)
        prices = self.prices_at(signal_time)
        previous = self.current_targets.copy()
        normalized = {normalize_symbol(symbol): float(weight) for symbol, weight in targets.items() if abs(float(weight)) > 1e-12}
        planned = entry_filter_targets if entry_filter_targets is not None else targets
        self.entry_filter_targets = {
            normalize_symbol(symbol): float(weight) for symbol, weight in planned.items() if abs(float(weight)) > 1e-12
        }
        for symbol, weight in normalized.items():
            previous_weight = previous.get(symbol, 0.0)
            if np.sign(previous_weight) != np.sign(weight) and symbol in prices:
                self.entry_prices[symbol] = prices[symbol]
        for symbol in list(self.entry_prices):
            if symbol not in normalized:
                self.entry_prices.pop(symbol, None)
        self.current_targets = normalized

    def evaluate_stops(self, kline_open_time_utc: pd.Timestamp) -> list[str]:
        timestamp = normalize_utc(kline_open_time_utc)
        self._sync_current_targets_with_risk_base(timestamp)
        prices = self.prices_at(timestamp)
        stopped: list[str] = []
        for symbol, weight in list(self.current_targets.items()):
            if weight >= 0.0 or symbol not in prices or symbol not in self.entry_prices:
                continue
            entry_price = self.entry_prices[symbol]
            if entry_price <= 0:
                continue
            loss_pct = prices[symbol] / entry_price - 1.0
            if loss_pct + 1e-12 < self.short_stop_loss:
                continue
            cooldown_until = timestamp + pd.Timedelta(hours=self.short_stop_cooldown_hours)
            self.stop_cooldowns[(symbol, "short")] = cooldown_until
            self.current_targets.pop(symbol, None)
            self.entry_prices.pop(symbol, None)
            stopped.append(symbol)
            self.stop_events.append(
                {
                    "trigger_time_utc": timestamp.isoformat(),
                    "symbol": symbol,
                    "side": "short",
                    "entry_price": float(entry_price),
                    "trigger_price": float(prices[symbol]),
                    "loss_pct": float(loss_pct),
                    "cooldown_until_utc": cooldown_until.isoformat(),
                }
            )
        return stopped

    def _sync_current_targets_with_risk_base(self, timestamp: pd.Timestamp) -> None:
        desired = self._apply_stop_cooldown_filter(self.entry_filter_targets, timestamp)
        previous = self.current_targets.copy()
        previous_prices = self.prices_at(normalize_utc(timestamp) - pd.Timedelta(hours=1))
        current_prices = self.prices_at(timestamp)
        for symbol, weight in desired.items():
            previous_weight = previous.get(symbol, 0.0)
            if np.sign(previous_weight) == np.sign(weight):
                continue
            price = previous_prices.get(symbol, current_prices.get(symbol))
            if price is not None and np.isfinite(price) and price > 0.0:
                self.entry_prices[symbol] = float(price)
        for symbol in list(self.entry_prices):
            if symbol not in desired:
                self.entry_prices.pop(symbol, None)
        self.current_targets = desired.copy()

    def _apply_stop_cooldown_filter(self, targets: dict[str, float], timestamp: pd.Timestamp) -> dict[str, float]:
        filtered: dict[str, float] = {}
        normalized_time = normalize_utc(timestamp)
        for symbol, weight in targets.items():
            if weight < 0.0:
                cooldown_until = self.stop_cooldowns.get((symbol, "short"))
                if cooldown_until is not None and normalized_time < cooldown_until:
                    continue
            filtered[symbol] = weight
        return filtered

    def prices_at(self, timestamp: pd.Timestamp) -> dict[str, float]:
        normalized = normalize_utc(timestamp)
        prices: dict[str, float] = {}
        for symbol, rows in self._bars.items():
            observation = rows.get(normalized)
            if observation is not None:
                prices[symbol] = observation.close
        return prices

    @property
    def latest_kline_open_time_utc(self) -> pd.Timestamp | None:
        timestamps = [timestamp for rows in self._bars.values() for timestamp in rows]
        if not timestamps:
            return None
        return max(timestamps)

    def _has_any_bar_at(self, timestamp: pd.Timestamp) -> bool:
        return any(normalize_utc(timestamp) in rows for rows in self._bars.values())

    def _rolling_daily_quote_volume(self, symbol: str, signal_time: pd.Timestamp) -> float | None:
        normalized_symbol = normalize_symbol(symbol)
        normalized_time = normalize_utc(signal_time)
        timestamps = self._bar_timestamps.get(normalized_symbol, [])
        position = bisect_left(timestamps, normalized_time)
        if position < self.liquidity_window_hours:
            return None
        start = position - self.liquidity_window_hours
        if timestamps[position - 1] != normalized_time - pd.Timedelta(hours=1):
            return None
        if timestamps[start] != normalized_time - pd.Timedelta(hours=self.liquidity_window_hours):
            return None
        prefix_sums = self._quote_prefix_sums[normalized_symbol]
        prefix_nan_counts = self._quote_prefix_nan_counts[normalized_symbol]
        if prefix_nan_counts[position] - prefix_nan_counts[start] > 0:
            value = float("nan")
        else:
            value = (prefix_sums[position] - prefix_sums[start]) / self.liquidity_window_hours * 24.0
        return float(value)

    def _append_observation(self, symbol: str, observation: HourlyObservation) -> None:
        observations = self._bar_observations.setdefault(symbol, [])
        timestamps = self._bar_timestamps.setdefault(symbol, [])
        if timestamps and observation.kline_open_time_utc <= timestamps[-1]:
            position = bisect_left(timestamps, observation.kline_open_time_utc)
            if position < len(timestamps) and timestamps[position] == observation.kline_open_time_utc:
                observations[position] = observation
            else:
                timestamps.insert(position, observation.kline_open_time_utc)
                observations.insert(position, observation)
            self._rebuild_symbol_prefixes(symbol)
            return

        previous_close = observations[-1].close if observations else np.nan
        if np.isfinite(previous_close) and previous_close > 0.0:
            current_return = observation.close / previous_close - 1.0
        else:
            current_return = float("nan")
        timestamps.append(observation.kline_open_time_utc)
        observations.append(observation)
        prefix_sums = self._quote_prefix_sums.setdefault(symbol, [0.0])
        prefix_nan_counts = self._quote_prefix_nan_counts.setdefault(symbol, [0])
        quote_volume = observation.quote_volume
        if np.isfinite(quote_volume):
            prefix_sums.append(prefix_sums[-1] + quote_volume)
            prefix_nan_counts.append(prefix_nan_counts[-1])
        else:
            prefix_sums.append(prefix_sums[-1])
            prefix_nan_counts.append(prefix_nan_counts[-1] + 1)
        return_sums = self._return_prefix_sums.setdefault(symbol, [0.0])
        return_square_sums = self._return_square_prefix_sums.setdefault(symbol, [0.0])
        return_nan_counts = self._return_prefix_nan_counts.setdefault(symbol, [0])
        if np.isfinite(current_return):
            return_sums.append(return_sums[-1] + current_return)
            return_square_sums.append(return_square_sums[-1] + current_return * current_return)
            return_nan_counts.append(return_nan_counts[-1])
        else:
            return_sums.append(return_sums[-1])
            return_square_sums.append(return_square_sums[-1])
            return_nan_counts.append(return_nan_counts[-1] + 1)

    def _rebuild_symbol_prefixes(self, symbol: str) -> None:
        observations = self._bar_observations[symbol]
        quote_prefix_sums = [0.0]
        quote_prefix_nan_counts = [0]
        return_prefix_sums = [0.0]
        return_square_prefix_sums = [0.0]
        return_prefix_nan_counts = [0]
        previous_close = np.nan
        for observation in observations:
            quote_volume = observation.quote_volume
            if np.isfinite(quote_volume):
                quote_prefix_sums.append(quote_prefix_sums[-1] + quote_volume)
                quote_prefix_nan_counts.append(quote_prefix_nan_counts[-1])
            else:
                quote_prefix_sums.append(quote_prefix_sums[-1])
                quote_prefix_nan_counts.append(quote_prefix_nan_counts[-1] + 1)

            if np.isfinite(previous_close) and previous_close > 0.0:
                current_return = observation.close / previous_close - 1.0
            else:
                current_return = float("nan")
            if np.isfinite(current_return):
                return_prefix_sums.append(return_prefix_sums[-1] + current_return)
                return_square_prefix_sums.append(return_square_prefix_sums[-1] + current_return * current_return)
                return_prefix_nan_counts.append(return_prefix_nan_counts[-1])
            else:
                return_prefix_sums.append(return_prefix_sums[-1])
                return_square_prefix_sums.append(return_square_prefix_sums[-1])
                return_prefix_nan_counts.append(return_prefix_nan_counts[-1] + 1)
            previous_close = observation.close

        self._quote_prefix_sums[symbol] = quote_prefix_sums
        self._quote_prefix_nan_counts[symbol] = quote_prefix_nan_counts
        self._return_prefix_sums[symbol] = return_prefix_sums
        self._return_square_prefix_sums[symbol] = return_square_prefix_sums
        self._return_prefix_nan_counts[symbol] = return_prefix_nan_counts

    def _momentum(self, signal_time: pd.Timestamp, symbols: list[str]) -> pd.Series:
        values: dict[str, float] = {}
        lookback_time = normalize_utc(signal_time) - pd.Timedelta(hours=self.momentum_lookback_hours)
        for symbol in symbols:
            current = self._observation_at(symbol, signal_time)
            previous = self._observation_at(symbol, lookback_time)
            if current is None or previous is None or previous.close <= 0:
                continue
            values[symbol] = current.close / previous.close - 1.0
        return pd.Series(values, dtype=float)

    def _rank_long_symbols(self, momentum: pd.Series, candidates: list[str]) -> list[str]:
        valid = [(symbol, float(momentum[symbol])) for symbol in candidates if symbol in momentum.index]
        valid.sort(key=lambda item: (-item[1], item[0]))
        return [symbol for symbol, _ in valid[: self.long_count]]

    def _rank_short_symbols(self, momentum: pd.Series, candidates: list[str], excluded: set[str]) -> list[str]:
        valid = [(symbol, float(momentum[symbol])) for symbol in candidates if symbol in momentum.index and symbol not in excluded]
        valid.sort(key=lambda item: (item[1], item[0]))
        return [symbol for symbol, _ in valid[: self.short_count]]

    def _trailing_volatility(self, signal_time: pd.Timestamp) -> pd.Series:
        values: dict[str, float] = {}
        for symbol in self._bars:
            volatility = self._known_trailing_volatility(symbol, signal_time)
            if volatility is None:
                continue
            values[symbol] = volatility
        return pd.Series(values, dtype=float)

    def _known_trailing_volatility(self, symbol: str, signal_time: pd.Timestamp) -> float | None:
        normalized_symbol = normalize_symbol(symbol)
        normalized_time = normalize_utc(signal_time)
        timestamps = self._bar_timestamps.get(normalized_symbol, [])
        position = bisect_right(timestamps, normalized_time)
        if position < self.entry_vol_window_hours + 1:
            return None
        window_start_position = position - self.entry_vol_window_hours - 1
        if timestamps[position - 1] != normalized_time:
            return None
        if timestamps[window_start_position] != normalized_time - pd.Timedelta(hours=self.entry_vol_window_hours):
            return None
        start = position - self.entry_vol_window_hours
        return_sums = self._return_prefix_sums[normalized_symbol]
        return_square_sums = self._return_square_prefix_sums[normalized_symbol]
        return_nan_counts = self._return_prefix_nan_counts[normalized_symbol]
        if return_nan_counts[position] - return_nan_counts[start] > 0:
            return None
        count = float(self.entry_vol_window_hours)
        total = return_sums[position] - return_sums[start]
        total_square = return_square_sums[position] - return_square_sums[start]
        variance = (total_square - total * total / count) / (count - 1.0)
        return float(np.sqrt(max(variance, 0.0)))

    def _apply_entry_filter(
        self,
        long_symbols: list[str],
        short_symbols: list[str],
        volatility: pd.Series,
        timestamp: pd.Timestamp,
    ) -> tuple[list[str], list[str], list[dict[str, object]]]:
        high_vol_symbols: set[str] = set()
        if not volatility.empty:
            threshold = float(volatility.quantile(self.entry_vol_quantile))
            high_vol_symbols = {str(symbol).upper() for symbol, value in volatility.items() if float(value) >= threshold}

        exclusions: list[dict[str, object]] = []
        kept_long = self._filter_entry_side(long_symbols, "long", high_vol_symbols, timestamp, exclusions)
        kept_short = self._filter_entry_side(short_symbols, "short", high_vol_symbols, timestamp, exclusions)
        return kept_long, kept_short, exclusions

    def _filter_entry_side(
        self,
        symbols: list[str],
        side: str,
        high_vol_symbols: set[str],
        timestamp: pd.Timestamp,
        exclusions: list[dict[str, object]],
    ) -> list[str]:
        kept: list[str] = []
        desired_sign = 1.0 if side == "long" else -1.0
        for symbol in symbols:
            current_sign = np.sign(self.entry_filter_targets.get(symbol, 0.0))
            cooldown_until = self.entry_cooldowns.get((symbol, side))
            if cooldown_until is not None and timestamp < cooldown_until:
                exclusions.append(self._exclusion(timestamp, symbol, side, "cooldown_active"))
                continue
            is_new_entry = current_sign != desired_sign
            if is_new_entry and symbol in high_vol_symbols:
                self.entry_cooldowns[(symbol, side)] = timestamp + pd.Timedelta(hours=self.entry_block_hours)
                exclusions.append(self._exclusion(timestamp, symbol, side, "trailing_volatility_top_5pct"))
                continue
            kept.append(symbol)
        return kept

    def _build_targets(self, long_symbols: list[str], short_symbols: list[str]) -> dict[str, float]:
        targets: dict[str, float] = {}
        long_weight = round(self.long_gross / self.long_count, 12)
        short_weight = round(-self.short_gross / self.short_count, 12)
        for symbol in long_symbols:
            targets[symbol] = long_weight
        for symbol in short_symbols:
            targets[symbol] = short_weight
        return targets

    def _signal_rows(
        self,
        signal_time: pd.Timestamp,
        long_symbols: list[str],
        short_symbols: list[str],
        targets: dict[str, float],
        momentum: pd.Series,
    ) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        for rank, symbol in enumerate(long_symbols, start=1):
            rows.append(
                {
                    "signal_time_utc": normalize_utc(signal_time).isoformat(),
                    "symbol": symbol,
                    "side": "long",
                    "rank": rank,
                    "momentum": float(momentum[symbol]),
                    "target_weight": float(targets.get(symbol, 0.0)),
                }
            )
        for rank, symbol in enumerate(short_symbols, start=1):
            rows.append(
                {
                    "signal_time_utc": normalize_utc(signal_time).isoformat(),
                    "symbol": symbol,
                    "side": "short",
                    "rank": rank,
                    "momentum": float(momentum[symbol]),
                    "target_weight": float(targets.get(symbol, 0.0)),
                }
            )
        return rows

    def _sorted_observations_before(self, symbol: str, timestamp: pd.Timestamp) -> list[HourlyObservation]:
        normalized = normalize_utc(timestamp)
        rows = self._bars.get(normalize_symbol(symbol), {})
        return [row for key, row in rows.items() if key < normalized]

    def _sorted_observations_through(self, symbol: str, timestamp: pd.Timestamp) -> list[HourlyObservation]:
        normalized = normalize_utc(timestamp)
        rows = self._bars.get(normalize_symbol(symbol), {})
        return [row for key, row in rows.items() if key <= normalized]

    def _observation_at(self, symbol: str, timestamp: pd.Timestamp) -> HourlyObservation | None:
        return self._bars.get(normalize_symbol(symbol), {}).get(normalize_utc(timestamp))

    @staticmethod
    def _exclusion(timestamp: pd.Timestamp, symbol: str, side: str, reason: str) -> dict[str, object]:
        return {
            "signal_time_utc": normalize_utc(timestamp).isoformat(),
            "symbol": symbol,
            "side": side,
            "event_type": "entry_filter",
            "reason": reason,
        }


def active_membership_symbols(membership: pd.DataFrame, signal_time: pd.Timestamp, market_top_n: int) -> list[str]:
    if membership.empty:
        return []
    symbol_column = find_column(membership, ["symbol", "合约", "鍚堢害"])
    start_column = find_column(membership, ["effective_start", "生效开始", "鐢熸晥寮€濮?"])
    end_column = find_column(membership, ["effective_end", "生效结束", "鐢熸晥缁撴潫"])
    eligible_column = find_column(membership, ["eligible", "是否进入该半年交易池", "鏄惁杩涘叆璇ュ崐骞翠氦鏄撴睜"])
    frame = membership.copy()
    if "TopN" in frame.columns:
        frame = frame[frame["TopN"].astype(int) == market_top_n]
    timestamp = normalize_utc(signal_time)
    start = pd.to_datetime(frame[start_column], utc=True)
    end = pd.to_datetime(frame[end_column], utc=True)
    eligible = parse_bool_series(frame[eligible_column])
    active = frame[(start <= timestamp) & (timestamp < end) & eligible]
    return sorted({normalize_symbol(symbol) for symbol in active[symbol_column]})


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
    for column in ["effective_start", "effective_end", "生效开始", "生效结束"]:
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], utc=True)
    return frame


def resolve_data_file_path(path: str) -> Path:
    candidate = Path(path)
    if candidate.is_absolute() or candidate.exists():
        return candidate
    try:
        from QuantConnect import Globals  # type: ignore

        data_folder = Path(Globals.DataFolder)
        parts = candidate.parts
        if parts and parts[0].lower() == "data":
            return data_folder.joinpath(*parts[1:])
        return data_folder / candidate
    except Exception:
        return candidate


def parse_bool_series(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series.fillna(False)
    return series.fillna(False).astype(str).str.strip().str.lower().isin(["true", "1", "yes", "y"])


def find_column(frame: pd.DataFrame, names: list[str]) -> str:
    for name in names:
        if name in frame.columns:
            return name
    raise KeyError(f"Missing required column. Tried: {names}")


def normalize_utc(value: Any) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def normalize_symbol(symbol: Any) -> str:
    return str(getattr(symbol, "Value", symbol)).upper()
