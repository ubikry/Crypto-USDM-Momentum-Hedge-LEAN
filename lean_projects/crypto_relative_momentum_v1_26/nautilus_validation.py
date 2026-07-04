from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pandas as pd

from .data_loader import parse_bool_series, read_membership
from .daily_top_volume_strategy import (
    DailyTopVolumeSelection,
    DailyTopVolumeSelector,
    MarketHistoryFrame,
    equal_weight_targets,
)
from .lean_bridge import LeanTargetDecision
from .strategy_runtime import (
    V126AsOfDecisionEngine,
    V126BacktestRunner,
    build_v1_26_runner,
    is_scheduled_rebalance_time,
)

try:  # pragma: no cover - optional dependency boundary
    from nautilus_trader.backtest.node import BacktestNode
    from nautilus_trader.adapters.binance.common.enums import BinanceAccountType
    from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment
    from nautilus_trader.adapters.binance.config import BinanceDataClientConfig
    from nautilus_trader.adapters.binance.config import BinanceExecClientConfig
    from nautilus_trader.adapters.binance.config import BinanceInstrumentProviderConfig
    from nautilus_trader.adapters.binance.factories import BinanceLiveDataClientFactory
    from nautilus_trader.adapters.binance.factories import BinanceLiveExecClientFactory
    from nautilus_trader.config import BacktestDataConfig
    from nautilus_trader.config import BacktestEngineConfig
    from nautilus_trader.config import BacktestRunConfig
    from nautilus_trader.config import CacheConfig
    from nautilus_trader.config import BacktestVenueConfig
    from nautilus_trader.live.config import LiveExecEngineConfig
    from nautilus_trader.live.config import LiveRiskEngineConfig
    from nautilus_trader.live.config import TradingNodeConfig
    from nautilus_trader.live.node import TradingNode
    from nautilus_trader.model.data import Bar
    from nautilus_trader.model.data import BarType
    from nautilus_trader.model.currencies import USDT
    from nautilus_trader.model.enums import OrderSide
    from nautilus_trader.model.identifiers import PositionId
    from nautilus_trader.model.identifiers import InstrumentId
    from nautilus_trader.model.identifiers import Symbol
    from nautilus_trader.model.identifiers import Venue
    from nautilus_trader.model.instruments import CryptoPerpetual
    from nautilus_trader.model.objects import Currency
    from nautilus_trader.model.objects import Money
    from nautilus_trader.model.objects import Price
    from nautilus_trader.model.objects import Quantity
    from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog
    from nautilus_trader.execution.config import ExecEngineConfig
    from nautilus_trader.trading.config import ImportableStrategyConfig
    from nautilus_trader.trading.config import StrategyConfig
    from nautilus_trader.trading.strategy import Strategy

    HAS_NAUTILUS = True
except ModuleNotFoundError:  # pragma: no cover - optional dependency boundary
    BacktestNode = None  # type: ignore[assignment]
    BinanceAccountType = None  # type: ignore[assignment]
    BinanceEnvironment = None  # type: ignore[assignment]
    BinanceDataClientConfig = None  # type: ignore[assignment]
    BinanceExecClientConfig = None  # type: ignore[assignment]
    BinanceInstrumentProviderConfig = None  # type: ignore[assignment]
    BinanceLiveDataClientFactory = None  # type: ignore[assignment]
    BinanceLiveExecClientFactory = None  # type: ignore[assignment]
    BacktestDataConfig = None  # type: ignore[assignment]
    BacktestEngineConfig = None  # type: ignore[assignment]
    BacktestRunConfig = None  # type: ignore[assignment]
    CacheConfig = None  # type: ignore[assignment]
    BacktestVenueConfig = None  # type: ignore[assignment]
    LiveExecEngineConfig = None  # type: ignore[assignment]
    LiveRiskEngineConfig = None  # type: ignore[assignment]
    TradingNodeConfig = None  # type: ignore[assignment]
    TradingNode = None  # type: ignore[assignment]
    Bar = None  # type: ignore[assignment]
    BarType = None  # type: ignore[assignment]
    USDT = None  # type: ignore[assignment]
    OrderSide = None  # type: ignore[assignment]
    PositionId = None  # type: ignore[assignment]
    InstrumentId = None  # type: ignore[assignment]
    Symbol = None  # type: ignore[assignment]
    Venue = None  # type: ignore[assignment]
    CryptoPerpetual = None  # type: ignore[assignment]
    Currency = None  # type: ignore[assignment]
    Money = None  # type: ignore[assignment]
    Price = None  # type: ignore[assignment]
    Quantity = None  # type: ignore[assignment]
    ParquetDataCatalog = None  # type: ignore[assignment]
    ExecEngineConfig = None  # type: ignore[assignment]
    ImportableStrategyConfig = None  # type: ignore[assignment]
    StrategyConfig = object  # type: ignore[assignment,misc]
    Strategy = object  # type: ignore[assignment,misc]
    HAS_NAUTILUS = False


NAUTILUS_QUOTE_VOLUME_SCALE = 1_000.0


@dataclass(frozen=True)
class BarSnapshot:
    symbol: str
    signal_time_utc: pd.Timestamp
    close: float
    quote_volume: float = 0.0
    funding_rate: float = 0.0

    def normalized(self) -> "BarSnapshot":
        return BarSnapshot(
            symbol=normalize_symbol(self.symbol),
            signal_time_utc=normalize_utc(self.signal_time_utc),
            close=float(self.close),
            quote_volume=float(self.quote_volume),
            funding_rate=float(self.funding_rate),
        )


@dataclass(frozen=True)
class BarBatch:
    batch_id: str
    signal_time_utc: pd.Timestamp
    bars: dict[str, BarSnapshot]
    missing_symbols: list[str]

    @property
    def is_complete(self) -> bool:
        return not self.missing_symbols


@dataclass(frozen=True)
class OrderIntent:
    timestamp_utc: pd.Timestamp
    symbol: str
    side: str
    quantity: float
    target_weight: float
    previous_weight: float
    price: float
    position_side: str | None = None
    current_quantity: float | None = None
    target_quantity: float | None = None
    order_quantity: float | None = None
    portfolio_value: float | None = None
    deployable_value: float | None = None
    minimum_order_margin: float | None = None
    order_margin_difference: float | None = None


@dataclass(frozen=True)
class ExecutionResult:
    timestamp_utc: pd.Timestamp
    orders: list[OrderIntent]
    target_weights: pd.Series


@dataclass(frozen=True)
class NativeOrderSubmission:
    intent: OrderIntent
    instrument_id: object
    order: object
    position_id: object
    submitted: bool


@dataclass(frozen=True)
class NativeExecutionResult(ExecutionResult):
    submissions: list[NativeOrderSubmission]


@dataclass(frozen=True)
class ValidationRunResult:
    mode: str
    decisions: list[LeanTargetDecision]
    executions: list[ExecutionResult]


@dataclass(frozen=True)
class NautilusBacktestRun:
    results: list[object]
    engines: list[object]


@dataclass(frozen=True)
class RuntimeGate:
    is_ready: bool
    reasons: list[str]


EVENT_AUDIT_COLUMNS = [
    "event_type",
    "instrument_id",
    "client_order_id",
    "venue_order_id",
    "position_id",
    "order_side",
    "side",
    "last_qty",
    "quantity",
    "last_px",
    "price",
    "liquidity_side",
    "commission",
    "realized_return",
    "realized_pnl",
    "reason",
    "ts_event",
    "ts_init",
]


def event_audit_row(event: object) -> dict[str, str]:
    row = {"event_type": type(event).__name__}
    for attribute in EVENT_AUDIT_COLUMNS[1:]:
        if not hasattr(event, attribute):
            continue
        value = getattr(event, attribute)
        if value is not None:
            row[attribute] = str(value)
    return row


def write_event_audit_csv(path: Path, rows: list[dict[str, str]]) -> None:
    frame = pd.DataFrame(rows)
    for column in EVENT_AUDIT_COLUMNS:
        if column not in frame.columns:
            frame[column] = pd.Series(dtype=str)
    extra_columns = sorted(column for column in frame.columns if column not in EVENT_AUDIT_COLUMNS)
    frame = frame[EVENT_AUDIT_COLUMNS + extra_columns]
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def write_nautilus_framework_reports(
    results: list[object],
    engines: list[object],
    output_dir: str | Path,
    account_venue: str = "BINANCE",
    include_tearsheet: bool = True,
) -> dict[str, Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, Path] = {}

    summary_path = directory / "backtest-summary.csv"
    _write_readable_csv(summary_path, _backtest_result_summary_frame(results))
    outputs["backtest_summary"] = summary_path

    returns_path = directory / "stats-returns.csv"
    _write_readable_csv(returns_path, _stats_returns_frame(results))
    outputs["stats_returns"] = returns_path

    pnls_path = directory / "stats-pnls.csv"
    _write_readable_csv(pnls_path, _stats_pnls_frame(results))
    outputs["stats_pnls"] = pnls_path

    report_specs = [
        ("orders", "orders.csv", lambda trader: trader.generate_orders_report()),
        ("order_fills", "order-fills.csv", lambda trader: trader.generate_order_fills_report()),
        ("fills", "fills.csv", lambda trader: trader.generate_fills_report()),
        ("positions", "positions.csv", lambda trader: trader.generate_positions_report()),
        (
            "account",
            "account.csv",
            lambda trader: trader.generate_account_report(venue=_nautilus_venue(account_venue)),
        ),
    ]
    for key, filename, reporter in report_specs:
        path = directory / filename
        _write_readable_csv(path, _combined_trader_report(results, engines, reporter))
        outputs[key] = path

    if include_tearsheet and engines:
        tearsheet_path = directory / "tearsheet.html"
        try:
            from nautilus_trader.analysis import create_tearsheet

            create_tearsheet(engines[0], output_path=str(tearsheet_path))
            outputs["tearsheet"] = tearsheet_path
        except Exception as exc:  # pragma: no cover - optional visualization dependency boundary
            error_path = directory / "tearsheet-error.txt"
            error_path.write_text(str(exc), encoding="utf-8")
            outputs["tearsheet_error"] = error_path
    return outputs


def _write_readable_csv(path: Path, frame: pd.DataFrame) -> None:
    output = frame.copy()
    if output.empty and len(output.columns) == 0:
        output = pd.DataFrame(columns=["empty"])
    path.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(path, index=False)


def _backtest_result_summary_frame(results: list[object]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for result in results:
        row: dict[str, object] = {
            "run_config_id": getattr(result, "run_config_id", ""),
            "run_id": getattr(result, "run_id", ""),
            "elapsed_time": getattr(result, "elapsed_time", ""),
            "iterations": getattr(result, "iterations", 0),
            "total_events": getattr(result, "total_events", 0),
            "total_orders": getattr(result, "total_orders", 0),
            "total_positions": getattr(result, "total_positions", 0),
        }
        for key, value in dict(getattr(result, "summary", {}) or {}).items():
            row[f"summary.{key}"] = value
        rows.append(row)
    return pd.DataFrame(rows)


def _stats_returns_frame(results: list[object]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for result in results:
        run_config_id = getattr(result, "run_config_id", "")
        for metric, value in dict(getattr(result, "stats_returns", {}) or {}).items():
            rows.append(
                {
                    "run_config_id": run_config_id,
                    "metric": metric,
                    "value": value,
                }
            )
    return pd.DataFrame(rows, columns=["run_config_id", "metric", "value"])


def _stats_pnls_frame(results: list[object]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for result in results:
        run_config_id = getattr(result, "run_config_id", "")
        stats_pnls = dict(getattr(result, "stats_pnls", {}) or {})
        for currency, metrics in stats_pnls.items():
            if isinstance(metrics, Mapping):
                for metric, value in metrics.items():
                    rows.append(
                        {
                            "run_config_id": run_config_id,
                            "currency": currency,
                            "metric": metric,
                            "value": value,
                        }
                    )
            else:
                rows.append(
                    {
                        "run_config_id": run_config_id,
                        "currency": "",
                        "metric": currency,
                        "value": metrics,
                    }
                )
    return pd.DataFrame(rows, columns=["run_config_id", "currency", "metric", "value"])


def _combined_trader_report(
    results: list[object],
    engines: list[object],
    reporter: Callable[[object], pd.DataFrame],
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for index, engine in enumerate(engines):
        trader = getattr(engine, "trader", None)
        if trader is None:
            continue
        frame = reporter(trader)
        normalized = _normalize_report_frame(frame)
        run_config_id = (
            getattr(results[index], "run_config_id", "")
            if index < len(results)
            else getattr(engine, "run_config_id", "")
        )
        if "run_config_id" not in normalized.columns:
            normalized.insert(0, "run_config_id", run_config_id)
        frames.append(normalized)
    if not frames:
        return pd.DataFrame(columns=["run_config_id"])
    return pd.concat(frames, ignore_index=True, sort=False)


def _normalize_report_frame(frame: pd.DataFrame | None) -> pd.DataFrame:
    if frame is None:
        return pd.DataFrame()
    normalized = frame.copy()
    if normalized.index.name is not None:
        normalized = normalized.reset_index()
    elif not isinstance(normalized.index, pd.RangeIndex):
        normalized = normalized.reset_index().rename(columns={"index": "index"})
    return normalized


def _nautilus_venue(value: str) -> object:
    if Venue is None:
        return value
    return Venue(value)


@dataclass(frozen=True)
class ValidationRuntimeConfig:
    mode: str
    allow_live: bool = False
    symbol_whitelist: list[str] | None = None
    max_notional_usdt: float | None = None
    api_key_env: str | None = None
    api_secret_env: str | None = None

    def evaluate(self, environment: Mapping[str, str]) -> RuntimeGate:
        reasons: list[str] = []
        if self.mode not in {"backtest", "sandbox", "live"}:
            reasons.append(f"unsupported mode: {self.mode}")
        if self.mode in {"sandbox", "live"}:
            reasons.extend(self._connected_runtime_reasons(environment))
        if self.mode == "live":
            reasons.extend(self._live_reasons(environment))
        return RuntimeGate(is_ready=not reasons, reasons=reasons)

    def _connected_runtime_reasons(self, environment: Mapping[str, str]) -> list[str]:
        reasons: list[str] = []
        if not self.symbol_whitelist:
            reasons.append(f"{self.mode} mode requires symbol_whitelist")
        if self.max_notional_usdt is None or self.max_notional_usdt <= 0:
            reasons.append(f"{self.mode} mode requires max_notional_usdt")
        if not self.api_key_env:
            reasons.append(f"{self.mode} mode requires api_key_env")
        elif not environment.get(self.api_key_env):
            reasons.append(f"{self.mode} mode missing env {self.api_key_env}")
        if not self.api_secret_env:
            reasons.append(f"{self.mode} mode requires api_secret_env")
        elif not environment.get(self.api_secret_env):
            reasons.append(f"{self.mode} mode missing env {self.api_secret_env}")
        return reasons

    def _live_reasons(self, environment: Mapping[str, str]) -> list[str]:
        reasons: list[str] = []
        if not self.allow_live:
            reasons.append("live mode requires allow_live=True")
        return reasons


class BarBatchCoordinator:
    def __init__(
        self,
        expected_symbols: list[str],
        expected_symbols_for_time: Callable[[pd.Timestamp], list[str]] | None = None,
    ) -> None:
        self.expected_symbols = sorted({normalize_symbol(symbol) for symbol in expected_symbols})
        self.expected_symbols_for_time = expected_symbols_for_time
        self._bars_by_time: dict[pd.Timestamp, dict[str, BarSnapshot]] = {}
        self._emitted_times: set[pd.Timestamp] = set()
        self._expected_symbols_cache: dict[pd.Timestamp, list[str]] = {}

    def add_bar(self, bar: BarSnapshot) -> BarBatch | None:
        normalized = bar.normalized()
        if normalized.signal_time_utc in self._emitted_times:
            return None
        expected_symbols = self._expected_symbols(normalized.signal_time_utc)
        if normalized.symbol not in expected_symbols:
            return None
        bars = self._bars_by_time.setdefault(normalized.signal_time_utc, {})
        bars.setdefault(normalized.symbol, normalized)
        missing = [symbol for symbol in expected_symbols if symbol not in bars]
        if missing:
            return None
        self._emitted_times.add(normalized.signal_time_utc)
        return BarBatch(
            batch_id=normalized.signal_time_utc.isoformat(),
            signal_time_utc=normalized.signal_time_utc,
            bars={symbol: bars[symbol] for symbol in expected_symbols},
            missing_symbols=[],
        )

    def close_batch(self, signal_time_utc: pd.Timestamp) -> BarBatch:
        timestamp = normalize_utc(signal_time_utc)
        bars = self._bars_by_time.setdefault(timestamp, {})
        expected_symbols = self._expected_symbols(timestamp)
        missing = [symbol for symbol in expected_symbols if symbol not in bars]
        self._emitted_times.add(timestamp)
        return BarBatch(
            batch_id=timestamp.isoformat(),
            signal_time_utc=timestamp,
            bars={symbol: bars[symbol] for symbol in expected_symbols if symbol in bars},
            missing_symbols=missing,
        )

    def _expected_symbols(self, signal_time_utc: pd.Timestamp) -> list[str]:
        timestamp = normalize_utc(signal_time_utc)
        if timestamp in self._expected_symbols_cache:
            return self._expected_symbols_cache[timestamp]
        if self.expected_symbols_for_time is None:
            expected = self.expected_symbols
        else:
            dynamic = self.expected_symbols_for_time(timestamp)
            expected = sorted({normalize_symbol(symbol) for symbol in dynamic})
        self._expected_symbols_cache[timestamp] = expected
        return expected


def build_expected_symbols_for_membership(
    membership: pd.DataFrame,
    fallback_symbols: list[str],
) -> Callable[[pd.Timestamp], list[str]]:
    fallback = sorted({normalize_symbol(symbol) for symbol in fallback_symbols})
    if membership.empty:
        return lambda _timestamp: fallback

    symbol_column = find_membership_column(membership, ["symbol"])
    start_column = find_membership_column(membership, ["effective_start", "effective_start_utc"])
    end_column = find_membership_column(membership, ["effective_end", "effective_end_utc"])
    active_column = find_membership_column(membership, ["eligible"])

    normalized = membership.copy()
    normalized["_symbol"] = normalized[symbol_column].astype(str).map(normalize_symbol)
    normalized["_start"] = pd.to_datetime(normalized[start_column], utc=True)
    normalized["_end"] = pd.to_datetime(normalized[end_column], utc=True)
    normalized["_eligible"] = parse_bool_series(normalized[active_column])
    active = normalized[normalized["_eligible"]].copy()
    if active.empty:
        return lambda _timestamp: fallback

    def expected_for_time(timestamp: pd.Timestamp) -> list[str]:
        current = normalize_utc(timestamp)
        rows = active[(active["_start"] <= current) & (current < active["_end"])]
        if rows.empty:
            return fallback
        return sorted(rows["_symbol"].dropna().astype(str).unique().tolist())

    return expected_for_time


def mask_market_data_to_membership(frame: pd.DataFrame, membership: pd.DataFrame) -> pd.DataFrame:
    if frame.empty or membership.empty:
        return frame.copy()
    expected_for_time = build_expected_symbols_for_membership(
        membership=membership,
        fallback_symbols=frame.columns.astype(str).tolist(),
    )
    active_by_time = {
        timestamp: [
            symbol
            for symbol in expected_for_time(timestamp)
            if symbol in frame.columns
        ]
        for timestamp in frame.index
    }
    active_symbols = sorted({symbol for symbols in active_by_time.values() for symbol in symbols})
    if not active_symbols:
        return frame.iloc[:, 0:0].copy()
    masked = pd.DataFrame(float("nan"), index=frame.index, columns=active_symbols, dtype="float64")
    for timestamp, symbols in active_by_time.items():
        if symbols:
            masked.loc[timestamp, symbols] = frame.loc[timestamp, symbols]
    return masked


def find_membership_column(frame: pd.DataFrame, candidates: list[str]) -> str:
    for candidate in candidates:
        if candidate in frame.columns:
            return candidate
    raise KeyError(f"Missing required membership column. Tried: {candidates}")


class V126NautilusFlow:
    def __init__(
        self,
        expected_symbols: list[str],
        runner: V126BacktestRunner,
        membership: pd.DataFrame,
        history_source: object,
        history_lookback_hours: int | None = None,
    ) -> None:
        self.coordinator = BarBatchCoordinator(
            expected_symbols=expected_symbols,
        )
        self.runner = runner
        self.membership = membership
        self.history_source = history_source
        self.decision_engine = V126AsOfDecisionEngine(
            runner=runner,
            membership=membership,
        )
        self.history_lookback_hours = history_lookback_hours

    def on_bar(self, bar: BarSnapshot) -> LeanTargetDecision | None:
        batch = self.coordinator.add_bar(bar)
        if batch is None or not batch.is_complete:
            return None
        return self._handle_complete_batch(batch)

    def on_bar_batch(self, bars: list[BarSnapshot]) -> LeanTargetDecision | None:
        if not bars:
            return None
        normalized = [bar.normalized() for bar in bars]
        timestamp = normalized[0].signal_time_utc
        if any(bar.signal_time_utc != timestamp for bar in normalized):
            raise ValueError("all bars in a batch must have the same signal_time_utc")
        expected_symbols = self.coordinator._expected_symbols(timestamp)
        bars_by_symbol = {
            bar.symbol: bar
            for bar in normalized
            if bar.symbol in expected_symbols
        }
        missing = [symbol for symbol in expected_symbols if symbol not in bars_by_symbol]
        batch = BarBatch(
            batch_id=timestamp.isoformat(),
            signal_time_utc=timestamp,
            bars={symbol: bars_by_symbol[symbol] for symbol in expected_symbols if symbol in bars_by_symbol},
            missing_symbols=missing,
        )
        if not batch.is_complete:
            return None
        return self._handle_complete_batch(batch)

    def _handle_complete_batch(self, batch: BarBatch) -> LeanTargetDecision | None:
        algorithm_time = batch.signal_time_utc
        if not is_scheduled_rebalance_time(
            algorithm_time,
            rebalance_timezone=self.runner.portfolio_model.rebalance_timezone,
            rebalance_anchor_hour=self.runner.portfolio_model.rebalance_anchor_hour,
            rebalance_frequency_hours=self.runner.portfolio_model.rebalance_frequency_hours,
        ):
            return None
        signal_time = algorithm_time - pd.Timedelta(hours=1)
        symbols = self.coordinator._expected_symbols(algorithm_time)
        start, end = self.decision_engine.history_window(
            algorithm_time=algorithm_time,
            lookback_hours=self.history_lookback_hours,
        )
        history = self.history_source.history(
            symbols=symbols,
            start=start,
            end=end,
        )
        close = normalize_frame_index(history.close).reindex(columns=symbols)
        quote_volume = normalize_frame_index(history.quote_volume).reindex(
            index=close.index,
            columns=close.columns,
        )
        daily_quote_volume = None
        if getattr(history, "daily_quote_volume", None) is not None:
            daily_quote_volume = normalize_frame_index(history.daily_quote_volume).reindex(
                columns=symbols,
            )
        if (
            getattr(self.history_source, "requires_daily_quote_volume", False)
            and (daily_quote_volume is None or daily_quote_volume.empty)
        ):
            return LeanTargetDecision(
                status="not_ready",
                algorithm_time_utc=algorithm_time,
                signal_time_utc=signal_time,
                targets=pd.Series(dtype=float),
                message="missing framework daily quote volume history",
            )
        required_history_hours = (
            int(self.history_lookback_hours)
            if self.history_lookback_hours is not None
            else self.decision_engine.required_history_hours()
        )
        required_rows = required_history_hours + 1
        if len(close.index) < required_rows:
            return LeanTargetDecision(
                status="not_ready",
                algorithm_time_utc=algorithm_time,
                signal_time_utc=signal_time,
                targets=pd.Series(dtype=float),
                message=(
                    "insufficient framework history: "
                    f"{len(close.index)} rows available, {required_rows} required"
                ),
            )
        funding = pd.DataFrame(0.0, index=close.index, columns=close.columns)
        try:
            targets = self.decision_engine.targets_at(
                close=close,
                quote_volume=quote_volume,
                funding=funding,
                algorithm_time=algorithm_time,
                daily_quote_volume=daily_quote_volume,
            )
        except ValueError as exc:
            return LeanTargetDecision(
                status="not_ready",
                algorithm_time_utc=algorithm_time,
                signal_time_utc=signal_time,
                targets=pd.Series(dtype=float),
                message=str(exc),
            )
        return LeanTargetDecision(
            status="ready",
            algorithm_time_utc=algorithm_time,
            signal_time_utc=signal_time,
            targets=targets,
        )


class DailyTopVolumeFlow:
    def __init__(
        self,
        expected_symbols: list[str],
        membership: pd.DataFrame,
        selector: object,
        rebalance_timezone: str = "Asia/Shanghai",
        rebalance_anchor_hour: int = 9,
        rebalance_frequency_hours: int = 24,
    ) -> None:
        self.coordinator = BarBatchCoordinator(
            expected_symbols=expected_symbols,
            expected_symbols_for_time=build_expected_symbols_for_membership(
                membership=membership,
                fallback_symbols=expected_symbols,
            ),
        )
        self.selector = selector
        self.rebalance_timezone = rebalance_timezone
        self.rebalance_anchor_hour = rebalance_anchor_hour
        self.rebalance_frequency_hours = rebalance_frequency_hours

    def on_bar(self, bar: BarSnapshot) -> DailyTopVolumeSelection | None:
        batch = self.coordinator.add_bar(bar)
        if batch is None or not batch.is_complete:
            return None
        return self._handle_complete_batch(batch)

    def on_bar_batch(self, bars: list[BarSnapshot]) -> DailyTopVolumeSelection | None:
        if not bars:
            return None
        normalized = [bar.normalized() for bar in bars]
        timestamp = normalized[0].signal_time_utc
        if any(bar.signal_time_utc != timestamp for bar in normalized):
            raise ValueError("all bars in a batch must have the same signal_time_utc")
        expected_symbols = self.coordinator._expected_symbols(timestamp)
        bars_by_symbol = {
            bar.symbol: bar
            for bar in normalized
            if bar.symbol in expected_symbols
        }
        missing = [symbol for symbol in expected_symbols if symbol not in bars_by_symbol]
        batch = BarBatch(
            batch_id=timestamp.isoformat(),
            signal_time_utc=timestamp,
            bars={symbol: bars_by_symbol[symbol] for symbol in expected_symbols if symbol in bars_by_symbol},
            missing_symbols=missing,
        )
        if not batch.is_complete:
            return None
        return self._handle_complete_batch(batch)

    def _handle_complete_batch(self, batch: BarBatch) -> DailyTopVolumeSelection | None:
        if not is_scheduled_rebalance_time(
            batch.signal_time_utc,
            rebalance_timezone=self.rebalance_timezone,
            rebalance_anchor_hour=self.rebalance_anchor_hour,
            rebalance_frequency_hours=self.rebalance_frequency_hours,
        ):
            return None
        return self.selector.select(batch.signal_time_utc)


class NautilusCacheHistorySource:
    def __init__(
        self,
        cache: object,
        bar_types: list[object],
        daily_bar_types: list[object] | None = None,
        max_bars_per_symbol: int | None = None,
        max_daily_bars_per_symbol: int | None = None,
        quote_volume_scale: float = 1.0,
    ) -> None:
        self.cache = cache
        self.bar_types_by_symbol = {
            normalize_symbol(symbol_from_instrument_id(bar_type.instrument_id)): bar_type
            for bar_type in bar_types
        }
        self.daily_bar_types_by_symbol = {
            normalize_symbol(symbol_from_instrument_id(bar_type.instrument_id)): bar_type
            for bar_type in (daily_bar_types or [])
        }
        self.requires_daily_quote_volume = bool(self.daily_bar_types_by_symbol)
        self.max_bars_per_symbol = max_bars_per_symbol
        self.max_daily_bars_per_symbol = max_daily_bars_per_symbol
        self.quote_volume_scale = float(quote_volume_scale)

    @staticmethod
    def _bars_in_chronological_order(bars: list[object]) -> list[object]:
        ordered = list(bars)
        if len(ordered) <= 1:
            return ordered
        if getattr(ordered[0], "ts_event", 0) > getattr(ordered[-1], "ts_event", 0):
            ordered.reverse()
        return ordered

    def history(
        self,
        symbols: list[str],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> MarketHistoryFrame:
        normalized_start = normalize_utc(start)
        normalized_end = normalize_utc(end)
        close_rows: dict[str, dict[pd.Timestamp, float]] = {}
        volume_rows: dict[str, dict[pd.Timestamp, float]] = {}
        daily_volume_rows: dict[str, dict[pd.Timestamp, float]] = {}
        for symbol in [normalize_symbol(value) for value in symbols]:
            bar_type = self.bar_types_by_symbol.get(symbol)
            if bar_type is not None:
                bars = self._bars_in_chronological_order(self.cache.bars(bar_type) or [])
                if self.max_bars_per_symbol is not None and self.max_bars_per_symbol > 0:
                    bars = bars[-self.max_bars_per_symbol:]
                for bar in bars:
                    snapshot = bar_snapshot_from_nautilus_bar(
                        bar,
                        quote_volume_scale=self.quote_volume_scale,
                    )
                    timestamp = snapshot.signal_time_utc
                    if timestamp < normalized_start or timestamp >= normalized_end:
                        continue
                    close_rows.setdefault(symbol, {})[timestamp] = snapshot.close
                    volume_rows.setdefault(symbol, {})[timestamp] = snapshot.quote_volume
            daily_bar_type = self.daily_bar_types_by_symbol.get(symbol)
            if daily_bar_type is None:
                continue
            daily_start = normalized_start
            if self.max_daily_bars_per_symbol is not None and self.max_daily_bars_per_symbol > 0:
                daily_start = min(
                    daily_start,
                    normalized_end - pd.Timedelta(days=int(self.max_daily_bars_per_symbol)),
                )
            daily_bars = self._bars_in_chronological_order(self.cache.bars(daily_bar_type) or [])
            if self.max_daily_bars_per_symbol is not None and self.max_daily_bars_per_symbol > 0:
                daily_bars = daily_bars[-self.max_daily_bars_per_symbol:]
            for bar in daily_bars:
                snapshot = bar_snapshot_from_nautilus_bar(
                    bar,
                    quote_volume_scale=self.quote_volume_scale,
                )
                timestamp = snapshot.signal_time_utc
                if timestamp < daily_start or timestamp >= normalized_end:
                    continue
                daily_volume_rows.setdefault(symbol, {})[timestamp] = snapshot.quote_volume
        close = pd.DataFrame(
            {symbol: pd.Series(values, dtype=float) for symbol, values in close_rows.items()}
        ).sort_index()
        quote_volume = pd.DataFrame(
            {symbol: pd.Series(values, dtype=float) for symbol, values in volume_rows.items()}
        ).sort_index()
        daily_quote_volume = None
        if daily_volume_rows:
            daily_quote_volume = pd.DataFrame(
                {symbol: pd.Series(values, dtype=float) for symbol, values in daily_volume_rows.items()}
            ).sort_index()
        return MarketHistoryFrame(
            close=close,
            quote_volume=quote_volume,
            daily_quote_volume=daily_quote_volume,
        )


if HAS_NAUTILUS:

    class NautilusMomentumHedgeConfig(StrategyConfig, frozen=True):
        expected_symbols: list[str]
        bar_types: list[str]
        membership_file: str
        daily_bar_types: list[str] = []
        initial_equity: float = 2_000.0
        fee_bps: float = 5.0
        market_top_n: int = 80
        liquidity_window_days: int = 300
        subscribe_on_start: bool = True
        execution_mode: str = "simulated"
        submit_native_orders: bool = False
        execution_audit_dir: str | None = None
        validation_report_dir: str | None = None


    class NautilusMomentumHedgeStrategy(Strategy):
        def __init__(self, config: NautilusMomentumHedgeConfig) -> None:
            super().__init__(config)
            if config.execution_mode not in {"simulated", "native"}:
                raise ValueError(f"unsupported execution_mode: {config.execution_mode}")
            if config.submit_native_orders and config.execution_mode != "native":
                raise ValueError("submit_native_orders requires execution_mode='native'")
            self.validation_flow: V126NautilusFlow | None = None
            self.executor = SimulatedTargetExecutor(initial_equity=config.initial_equity)
            self.native_executor: NautilusTargetExecutor | None = None
            self.latest_prices: dict[str, float] = {}
            self.decisions: list[LeanTargetDecision] = []
            self.executions: list[ExecutionResult] = []
            self.order_event_audit_rows: list[dict[str, str]] = []
            self.position_event_audit_rows: list[dict[str, str]] = []

        def on_start(self) -> None:
            self._ensure_validation_flow()
            if self.config.subscribe_on_start:
                for bar_type in self._bar_types() + self._daily_bar_types():
                    self.subscribe_bars(bar_type)

        def on_stop(self) -> None:
            self._write_execution_audit()
            self._write_validation_report()

        def on_bar(self, bar: object) -> None:
            if str(getattr(bar, "bar_type", "")) in set(self.config.daily_bar_types):
                return
            self._ensure_validation_flow()
            snapshot = bar_snapshot_from_nautilus_bar(
                bar,
                quote_volume_scale=NAUTILUS_QUOTE_VOLUME_SCALE,
            )
            self.latest_prices[snapshot.symbol] = snapshot.close
            decision = self.validation_flow.on_bar(snapshot) if self.validation_flow is not None else None
            if decision is None:
                return
            self.decisions.append(decision)
            execution = self._execute_decision(decision)
            if execution is not None:
                self.executions.append(execution)

        def on_order_event(self, event: object) -> None:
            self.order_event_audit_rows.append(event_audit_row(event))

        def on_position_event(self, event: object) -> None:
            self.position_event_audit_rows.append(event_audit_row(event))

        def _execute_decision(self, decision: LeanTargetDecision) -> ExecutionResult | None:
            if decision.status != "ready":
                return None
            executor = self.executor
            if self.config.execution_mode == "native":
                executor = self._ensure_native_executor()
                if executor is None:
                    return None
            return executor.reconcile_and_submit(
                timestamp=decision.algorithm_time_utc,
                targets=decision.targets.dropna(),
                prices=self.latest_prices,
            )

        def _ensure_native_executor(self) -> NautilusTargetExecutor | None:
            if self.native_executor is not None:
                return self.native_executor
            instruments_by_symbol: dict[str, object] = {}
            for bar_type in self._bar_types():
                instrument = self.cache.instrument(bar_type.instrument_id)
                if instrument is None:
                    self.log.error(f"Could not find instrument for {bar_type.instrument_id}")
                    return None
                instruments_by_symbol[symbol_from_instrument_id(instrument.id)] = instrument
            self.native_executor = NautilusTargetExecutor(
                initial_equity=self.config.initial_equity,
                instruments_by_symbol=instruments_by_symbol,
                order_factory=self.order_factory,
                submit_order=self.submit_order,
                submit_native_orders=self.config.submit_native_orders,
                current_weights_provider=lambda prices: current_weights_from_nautilus_positions(
                    cache=self.cache,
                    instrument_ids_by_symbol={
                        symbol: getattr(instrument, "id")
                        for symbol, instrument in instruments_by_symbol.items()
                    },
                    strategy_id=self.id,
                    prices=prices,
                    equity=self.config.initial_equity,
                ),
            )
            return self.native_executor

        def _ensure_validation_flow(self) -> None:
            if self.validation_flow is not None:
                return
            membership = read_membership(Path(self.config.membership_file))
            runner = build_v1_26_runner(
                fee_bps=self.config.fee_bps,
                market_top_n=self.config.market_top_n,
                liquidity_window_days=self.config.liquidity_window_days,
            )
            daily_bar_types = self._daily_bar_types()
            history_lookback_hours = V126AsOfDecisionEngine(
                runner=runner,
                membership=membership,
            ).required_history_hours(use_daily_quote_volume=bool(daily_bar_types))
            self.validation_flow = V126NautilusFlow(
                expected_symbols=self.config.expected_symbols,
                runner=runner,
                membership=membership,
                history_source=NautilusCacheHistorySource(
                    cache=self.cache,
                    bar_types=self._bar_types(),
                    daily_bar_types=daily_bar_types,
                    max_bars_per_symbol=history_lookback_hours + 2,
                    max_daily_bars_per_symbol=self.config.liquidity_window_days + 2,
                    quote_volume_scale=NAUTILUS_QUOTE_VOLUME_SCALE,
                ),
                history_lookback_hours=history_lookback_hours,
            )

        def _bar_types(self) -> list[object]:
            return [BarType.from_str(value) for value in self.config.bar_types]

        def _daily_bar_types(self) -> list[object]:
            return [BarType.from_str(value) for value in self.config.daily_bar_types]

        def _write_execution_audit(self) -> None:
            if self.config.execution_audit_dir is None:
                return
            audit_dir = Path(self.config.execution_audit_dir)
            write_event_audit_csv(
                audit_dir / "order_events.csv",
                self.order_event_audit_rows,
            )
            write_event_audit_csv(
                audit_dir / "position_events.csv",
                self.position_event_audit_rows,
            )

        def _write_validation_report(self) -> None:
            if self.config.validation_report_dir is None:
                return
            write_validation_report(
                ValidationRunResult(
                    mode="nautilus",
                    decisions=self.decisions,
                    executions=self.executions,
                ),
                self.config.validation_report_dir,
            )


    class NautilusDailyTopVolumeConfig(StrategyConfig, frozen=True):
        expected_symbols: list[str]
        bar_types: list[str]
        membership_file: str
        initial_equity: float = 2_000.0
        top_n: int = 5
        gross_exposure: float = 1.0
        rebalance_timezone: str = "Asia/Shanghai"
        rebalance_anchor_hour: int = 9
        rebalance_frequency_hours: int = 24
        subscribe_on_start: bool = True
        execution_mode: str = "native"
        submit_native_orders: bool = True
        selection_report_dir: str | None = None
        execution_audit_dir: str | None = None


    class NautilusDailyTopVolumeStrategy(Strategy):
        def __init__(self, config: NautilusDailyTopVolumeConfig) -> None:
            super().__init__(config)
            if config.execution_mode not in {"simulated", "native"}:
                raise ValueError(f"unsupported execution_mode: {config.execution_mode}")
            if config.submit_native_orders and config.execution_mode != "native":
                raise ValueError("submit_native_orders requires execution_mode='native'")
            self.flow: DailyTopVolumeFlow | None = None
            self.executor = SimulatedTargetExecutor(initial_equity=config.initial_equity)
            self.native_executor: NautilusTargetExecutor | None = None
            self.latest_prices: dict[str, float] = {}
            self.selections: list[DailyTopVolumeSelection] = []
            self.executions: list[ExecutionResult] = []
            self.order_event_audit_rows: list[dict[str, str]] = []
            self.position_event_audit_rows: list[dict[str, str]] = []

        def on_start(self) -> None:
            self._ensure_flow()
            if self.config.subscribe_on_start:
                for bar_type in self._bar_types():
                    self.subscribe_bars(bar_type)

        def on_bar(self, bar: object) -> None:
            self._ensure_flow()
            snapshot = bar_snapshot_from_nautilus_bar(
                bar,
                quote_volume_scale=NAUTILUS_QUOTE_VOLUME_SCALE,
            )
            self.latest_prices[snapshot.symbol] = snapshot.close
            selection = self.flow.on_bar(snapshot) if self.flow is not None else None
            if selection is not None:
                self.selections.append(selection)
                targets = equal_weight_targets(
                    selection=selection,
                    symbols=self.config.expected_symbols,
                    gross_exposure=self.config.gross_exposure,
                )
                execution = self._execute_targets(
                    timestamp=selection.selection_time_utc,
                    targets=targets,
                )
                if execution is not None:
                    self.executions.append(execution)

        def on_stop(self) -> None:
            self._write_execution_audit()
            if self.config.selection_report_dir is None:
                return
            write_daily_top_volume_report(
                selections=self.selections,
                output_dir=self.config.selection_report_dir,
                executions=self.executions,
            )

        def on_order_event(self, event: object) -> None:
            self.order_event_audit_rows.append(event_audit_row(event))

        def on_position_event(self, event: object) -> None:
            self.position_event_audit_rows.append(event_audit_row(event))

        def _ensure_flow(self) -> None:
            if self.flow is not None:
                return
            membership = read_membership(Path(self.config.membership_file))
            selector = DailyTopVolumeSelector(
                history_source=NautilusCacheHistorySource(
                    cache=self.cache,
                    bar_types=self._bar_types(),
                    quote_volume_scale=NAUTILUS_QUOTE_VOLUME_SCALE,
                ),
                symbols=self.config.expected_symbols,
                top_n=self.config.top_n,
                rebalance_timezone=self.config.rebalance_timezone,
            )
            self.flow = DailyTopVolumeFlow(
                expected_symbols=self.config.expected_symbols,
                membership=membership,
                selector=selector,
                rebalance_timezone=self.config.rebalance_timezone,
                rebalance_anchor_hour=self.config.rebalance_anchor_hour,
                rebalance_frequency_hours=self.config.rebalance_frequency_hours,
            )

        def _execute_targets(self, timestamp: pd.Timestamp, targets: pd.Series) -> ExecutionResult | None:
            executor = self.executor
            if self.config.execution_mode == "native":
                native_executor = self._ensure_native_executor()
                if native_executor is None:
                    return None
                executor = native_executor
            return executor.reconcile_and_submit(
                timestamp=timestamp,
                targets=targets,
                prices=self.latest_prices,
            )

        def _ensure_native_executor(self) -> NautilusTargetExecutor | None:
            if self.native_executor is not None:
                return self.native_executor
            instruments_by_symbol: dict[str, object] = {}
            for bar_type in self._bar_types():
                instrument = self.cache.instrument(bar_type.instrument_id)
                if instrument is None:
                    self.log.error(f"Could not find instrument for {bar_type.instrument_id}")
                    return None
                instruments_by_symbol[symbol_from_instrument_id(instrument.id)] = instrument
            self.native_executor = NautilusTargetExecutor(
                initial_equity=self.config.initial_equity,
                instruments_by_symbol=instruments_by_symbol,
                order_factory=self.order_factory,
                submit_order=self.submit_order,
                submit_native_orders=self.config.submit_native_orders,
                current_weights_provider=lambda prices: current_weights_from_nautilus_positions(
                    cache=self.cache,
                    instrument_ids_by_symbol={
                        symbol: getattr(instrument, "id")
                        for symbol, instrument in instruments_by_symbol.items()
                    },
                    strategy_id=self.id,
                    prices=prices,
                    equity=self.config.initial_equity,
                ),
            )
            return self.native_executor

        def _write_execution_audit(self) -> None:
            if self.config.execution_audit_dir is None:
                return
            audit_dir = Path(self.config.execution_audit_dir)
            write_event_audit_csv(
                audit_dir / "order_events.csv",
                self.order_event_audit_rows,
            )
            write_event_audit_csv(
                audit_dir / "position_events.csv",
                self.position_event_audit_rows,
            )

        def _bar_types(self) -> list[object]:
            return [BarType.from_str(value) for value in self.config.bar_types]


    def instrument_ids_from_bar_types(bar_types: list[str]) -> list[str]:
        instrument_ids: list[str] = []
        seen: set[str] = set()
        for bar_type in bar_types:
            instrument_id = str(BarType.from_str(bar_type).instrument_id)
            if instrument_id not in seen:
                instrument_ids.append(instrument_id)
                seen.add(instrument_id)
        return instrument_ids


    def daily_bar_types_from_bar_types(bar_types: list[str]) -> list[str]:
        daily_bar_types: list[str] = []
        seen: set[str] = set()
        for bar_type in bar_types:
            instrument_id = str(BarType.from_str(bar_type).instrument_id)
            daily_bar_type = f"{instrument_id}-1-DAY-LAST-EXTERNAL"
            if daily_bar_type in seen:
                continue
            daily_bar_types.append(daily_bar_type)
            seen.add(daily_bar_type)
        return daily_bar_types


    def build_nautilus_backtest_run_config(
        catalog_path: str,
        expected_symbols: list[str],
        bar_types: list[str],
        membership_file: str,
        start: str,
        end: str,
        initial_equity: float,
        fee_bps: float = 5.0,
        market_top_n: int = 80,
        liquidity_window_days: int = 300,
        execution_mode: str = "simulated",
        submit_native_orders: bool = False,
        oms_type: str = "NETTING",
        execution_audit_dir: str | None = None,
        validation_report_dir: str | None = None,
        daily_bar_types: list[str] | None = None,
    ) -> object:
        if execution_mode not in {"simulated", "native"}:
            raise ValueError(f"unsupported execution_mode: {execution_mode}")
        if oms_type not in {"NETTING", "HEDGING"}:
            raise ValueError(f"unsupported oms_type: {oms_type}")
        resolved_daily_bar_types = (
            daily_bar_types
            if daily_bar_types is not None
            else daily_bar_types_from_bar_types(bar_types)
        )
        instrument_ids = instrument_ids_from_bar_types(bar_types)
        daily_instrument_ids = instrument_ids_from_bar_types(resolved_daily_bar_types)
        bar_capacity = max(int(liquidity_window_days) * 24 + 72, 512)
        strategy_config = ImportableStrategyConfig(
            strategy_path=(
                "lean_projects.crypto_relative_momentum_v1_26.nautilus_validation:"
                "NautilusMomentumHedgeStrategy"
            ),
            config_path=(
                "lean_projects.crypto_relative_momentum_v1_26.nautilus_validation:"
                "NautilusMomentumHedgeConfig"
            ),
            config={
                "expected_symbols": [normalize_symbol(symbol) for symbol in expected_symbols],
                "bar_types": bar_types,
                "daily_bar_types": resolved_daily_bar_types,
                "membership_file": membership_file,
                "initial_equity": float(initial_equity),
                "fee_bps": float(fee_bps),
                "market_top_n": int(market_top_n),
                "liquidity_window_days": int(liquidity_window_days),
                "subscribe_on_start": True,
                "execution_mode": execution_mode,
                "submit_native_orders": bool(submit_native_orders),
                "execution_audit_dir": execution_audit_dir,
                "validation_report_dir": validation_report_dir,
            },
        )
        return BacktestRunConfig(
            venues=[
                BacktestVenueConfig(
                    name="BINANCE",
                    oms_type=oms_type,
                    account_type="MARGIN",
                    starting_balances=[f"{float(initial_equity):.2f} USDT"],
                    base_currency="USDT",
                )
            ],
            data=[
                BacktestDataConfig(
                    catalog_path=catalog_path,
                    data_cls=CryptoPerpetual.fully_qualified_name(),
                    instrument_ids=instrument_ids,
                ),
                BacktestDataConfig(
                    catalog_path=catalog_path,
                    data_cls=Bar,
                    instrument_ids=instrument_ids,
                    bar_spec="1-HOUR-LAST",
                    start_time=start,
                    end_time=end,
                ),
                BacktestDataConfig(
                    catalog_path=catalog_path,
                    data_cls=Bar,
                    instrument_ids=daily_instrument_ids,
                    bar_spec="1-DAY-LAST",
                    start_time=start,
                    end_time=end,
                ),
            ],
            engine=BacktestEngineConfig(
                cache=CacheConfig(bar_capacity=bar_capacity),
                exec_engine=ExecEngineConfig(
                    snapshot_orders=True,
                    snapshot_positions=True,
                ),
                strategies=[strategy_config],
            ),
            start=start,
            end=end,
        )


    def build_daily_top_volume_backtest_run_config(
        catalog_path: str,
        expected_symbols: list[str],
        bar_types: list[str],
        membership_file: str,
        start: str,
        end: str,
        selection_report_dir: str,
        top_n: int = 5,
        gross_exposure: float = 1.0,
        rebalance_timezone: str = "Asia/Shanghai",
        rebalance_anchor_hour: int = 9,
        rebalance_frequency_hours: int = 24,
        initial_equity: float = 2_000.0,
        oms_type: str = "HEDGING",
        execution_mode: str = "native",
        submit_native_orders: bool = True,
        execution_audit_dir: str | None = None,
    ) -> object:
        if oms_type not in {"NETTING", "HEDGING"}:
            raise ValueError(f"unsupported oms_type: {oms_type}")
        if execution_mode not in {"simulated", "native"}:
            raise ValueError(f"unsupported execution_mode: {execution_mode}")
        if submit_native_orders and execution_mode != "native":
            raise ValueError("submit_native_orders requires execution_mode='native'")
        strategy_config = ImportableStrategyConfig(
            strategy_path=(
                "lean_projects.crypto_relative_momentum_v1_26.nautilus_validation:"
                "NautilusDailyTopVolumeStrategy"
            ),
            config_path=(
                "lean_projects.crypto_relative_momentum_v1_26.nautilus_validation:"
                "NautilusDailyTopVolumeConfig"
            ),
            config={
                "expected_symbols": [normalize_symbol(symbol) for symbol in expected_symbols],
                "bar_types": bar_types,
                "membership_file": membership_file,
                "initial_equity": float(initial_equity),
                "top_n": int(top_n),
                "gross_exposure": float(gross_exposure),
                "rebalance_timezone": rebalance_timezone,
                "rebalance_anchor_hour": int(rebalance_anchor_hour),
                "rebalance_frequency_hours": int(rebalance_frequency_hours),
                "subscribe_on_start": True,
                "execution_mode": execution_mode,
                "submit_native_orders": bool(submit_native_orders),
                "selection_report_dir": selection_report_dir,
                "execution_audit_dir": execution_audit_dir,
            },
        )
        return BacktestRunConfig(
            venues=[
                BacktestVenueConfig(
                    name="BINANCE",
                    oms_type=oms_type,
                    account_type="MARGIN",
                    starting_balances=[f"{float(initial_equity):.2f} USDT"],
                    base_currency="USDT",
                )
            ],
            data=[
                BacktestDataConfig(
                    catalog_path=catalog_path,
                    data_cls=CryptoPerpetual.fully_qualified_name(),
                    instrument_ids=instrument_ids_from_bar_types(bar_types),
                ),
                BacktestDataConfig(
                    catalog_path=catalog_path,
                    data_cls=Bar.fully_qualified_name(),
                    bar_types=bar_types,
                    start_time=start,
                    end_time=end,
                )
            ],
            engine=BacktestEngineConfig(
                cache=CacheConfig(bar_capacity=20_000),
                strategies=[strategy_config],
            ),
            start=start,
            end=end,
        )


    def write_bars_to_nautilus_catalog(
        catalog_path: str | Path,
        close: pd.DataFrame,
        quote_volume: pd.DataFrame,
        venue: str = "BINANCE",
        bar_spec: str = "1-HOUR",
        price_precision: int = 8,
        volume_precision: int = 8,
    ) -> int:
        path = Path(catalog_path).resolve()
        path.mkdir(parents=True, exist_ok=True)
        normalized_close = normalize_frame_index(close).sort_index()
        normalized_quote_volume = normalize_frame_index(quote_volume).reindex(
            index=normalized_close.index,
            columns=normalized_close.columns,
            fill_value=0.0,
        )
        bars: list[object] = []
        for timestamp, row in normalized_close.iterrows():
            for symbol, close_value in row.dropna().items():
                volume = float(normalized_quote_volume.loc[timestamp, symbol])
                bars.append(
                    Bar.from_raw(
                        bar_type=BarType.from_str(
                            f"{normalize_symbol(str(symbol))}-PERP.{venue}-{bar_spec}-LAST-EXTERNAL"
                        ),
                        open=to_nautilus_raw(float(close_value), price_precision),
                        high=to_nautilus_raw(float(close_value), price_precision),
                        low=to_nautilus_raw(float(close_value), price_precision),
                        close=to_nautilus_raw(float(close_value), price_precision),
                        price_prec=price_precision,
                        volume=to_nautilus_raw(scale_quote_volume_for_nautilus(volume)),
                        size_prec=volume_precision,
                        ts_event=pd.Timestamp(timestamp).value,
                        ts_init=pd.Timestamp(timestamp).value,
                    )
                )
        if bars:
            catalog = ParquetDataCatalog(str(path))
            catalog.write_data(bars)
        return len(bars)


    def write_ohlcv_bars_to_nautilus_catalog(
        catalog_path: str | Path,
        bars_frame: pd.DataFrame,
        venue: str = "BINANCE",
        bar_spec: str = "1-HOUR",
        price_precision: int = 8,
        volume_precision: int = 8,
    ) -> int:
        path = Path(catalog_path).resolve()
        path.mkdir(parents=True, exist_ok=True)
        required_columns = {"timestamp", "symbol", "open", "high", "low", "close", "volume"}
        missing_columns = sorted(required_columns - set(bars_frame.columns))
        if missing_columns:
            raise ValueError(f"bars_frame missing columns: {', '.join(missing_columns)}")

        bars: list[object] = []
        normalized = bars_frame.copy()
        normalized["timestamp"] = pd.to_datetime(normalized["timestamp"], utc=True)
        normalized["symbol"] = normalized["symbol"].astype(str).map(normalize_symbol)
        normalized = normalized.sort_values(["timestamp", "symbol"])
        for row in normalized.itertuples(index=False):
            timestamp = pd.Timestamp(row.timestamp)
            bars.append(
                Bar.from_raw(
                    bar_type=BarType.from_str(
                        f"{normalize_symbol(str(row.symbol))}-PERP.{venue}-{bar_spec}-LAST-EXTERNAL"
                    ),
                    open=to_nautilus_raw(float(row.open), price_precision),
                    high=to_nautilus_raw(float(row.high), price_precision),
                    low=to_nautilus_raw(float(row.low), price_precision),
                    close=to_nautilus_raw(float(row.close), price_precision),
                    price_prec=price_precision,
                    volume=to_nautilus_raw(scale_quote_volume_for_nautilus(float(row.volume))),
                    size_prec=volume_precision,
                    ts_event=timestamp.value,
                    ts_init=timestamp.value,
                )
            )
        if bars:
            catalog = ParquetDataCatalog(str(path))
            catalog.write_data(bars)
        return len(bars)


    def write_instruments_to_nautilus_catalog(catalog_path: str | Path, instruments: list[object]) -> int:
        path = Path(catalog_path).resolve()
        path.mkdir(parents=True, exist_ok=True)
        if instruments:
            catalog = ParquetDataCatalog(str(path))
            catalog.write_data(instruments)
        return len(instruments)


    def create_binance_usdt_perpetual_instrument(
        symbol: str,
        price_precision: int = 4,
        size_precision: int = 3,
    ) -> object:
        normalized = normalize_symbol(symbol)
        base_symbol = normalized.removesuffix("USDT")
        price_increment = "0." + ("0" * (price_precision - 1)) + "1"
        size_increment = "0." + ("0" * (size_precision - 1)) + "1"
        return CryptoPerpetual(
            instrument_id=InstrumentId(
                symbol=Symbol(f"{normalized}-PERP"),
                venue=Venue("BINANCE"),
            ),
            raw_symbol=Symbol(normalized),
            base_currency=Currency.from_str(base_symbol),
            quote_currency=USDT,
            settlement_currency=USDT,
            is_inverse=False,
            price_precision=price_precision,
            price_increment=Price.from_str(price_increment),
            size_precision=size_precision,
            size_increment=Quantity.from_str(size_increment),
            max_quantity=Quantity.from_str(f"{1_000_000:.{size_precision}f}"),
            min_quantity=Quantity.from_str(size_increment),
            max_notional=None,
            min_notional=Money(1.00, USDT),
            max_price=Price.from_str(f"{1_000_000:.{price_precision}f}"),
            min_price=Price.from_str(price_increment),
            margin_init=Decimal("0.05"),
            margin_maint=Decimal("0.025"),
            maker_fee=Decimal("0.0002"),
            taker_fee=Decimal("0.0005"),
            ts_event=0,
            ts_init=0,
        )


    def run_nautilus_backtest_node_with_engines(configs: list[object]) -> NautilusBacktestRun:
        from msgspec.structs import replace as replace_msgspec_struct

        run_configs = [
            replace_msgspec_struct(config, dispose_on_completion=False)
            for config in configs
        ]
        node = BacktestNode(run_configs)
        # Nautilus 1.228.0 on Windows/Python 3.13 can terminate the process when a
        # disposed BacktestNode is followed by another BacktestNode in-process.
        results = node.run()
        engines: list[object] = []
        for result in results:
            run_config_id = getattr(result, "run_config_id", None)
            engine = node.get_engine(run_config_id) if run_config_id is not None else None
            if engine is not None:
                engines.append(engine)
        if len(engines) < len(results):
            known = {id(engine) for engine in engines}
            for engine in node.get_engines():
                if id(engine) not in known:
                    engines.append(engine)
                if len(engines) >= len(results):
                    break
        return NautilusBacktestRun(results=results, engines=engines)


    def run_nautilus_backtest_node(configs: list[object]) -> list[object]:
        return run_nautilus_backtest_node_with_engines(configs).results


    def build_binance_usdt_futures_live_node_config(
        runtime_mode: str,
        expected_symbols: list[str],
        bar_types: list[str] | None,
        membership_file: str,
        api_key: str,
        api_secret: str,
        max_notional_usdt: float,
        initial_equity: float,
        fee_bps: float = 5.0,
        market_top_n: int = 80,
        liquidity_window_days: int = 300,
        trader_id: str = "TRADER-001",
        execution_audit_dir: str | None = None,
    ) -> object:
        if runtime_mode not in {"sandbox", "live"}:
            raise ValueError("runtime_mode must be 'sandbox' or 'live'")
        normalized_symbols = [normalize_symbol(symbol) for symbol in expected_symbols]
        resolved_bar_types = bar_types or [
            f"{symbol}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"
            for symbol in normalized_symbols
        ]
        instrument_ids = [
            InstrumentId(Symbol(f"{symbol}-PERP"), Venue("BINANCE"))
            for symbol in normalized_symbols
        ]
        instrument_provider = BinanceInstrumentProviderConfig(
            load_all=False,
            load_ids=frozenset(instrument_ids),
        )
        binance_environment = (
            BinanceEnvironment.TESTNET
            if runtime_mode == "sandbox"
            else BinanceEnvironment.LIVE
        )
        data_client = BinanceDataClientConfig(
            api_key=api_key,
            api_secret=api_secret,
            account_type=BinanceAccountType.USDT_FUTURES,
            environment=binance_environment,
            instrument_provider=instrument_provider,
        )
        exec_client = BinanceExecClientConfig(
            api_key=api_key,
            api_secret=api_secret,
            account_type=BinanceAccountType.USDT_FUTURES,
            environment=binance_environment,
            instrument_provider=instrument_provider,
            use_position_ids=True,
            use_reduce_only=True,
        )
        strategy_config = ImportableStrategyConfig(
            strategy_path=(
                "lean_projects.crypto_relative_momentum_v1_26.nautilus_validation:"
                "NautilusMomentumHedgeStrategy"
            ),
            config_path=(
                "lean_projects.crypto_relative_momentum_v1_26.nautilus_validation:"
                "NautilusMomentumHedgeConfig"
            ),
            config={
                "expected_symbols": normalized_symbols,
                "bar_types": resolved_bar_types,
                "membership_file": membership_file,
                "initial_equity": float(initial_equity),
                "fee_bps": float(fee_bps),
                "market_top_n": int(market_top_n),
                "liquidity_window_days": int(liquidity_window_days),
                "subscribe_on_start": True,
                "execution_mode": "native",
                "submit_native_orders": True,
                "execution_audit_dir": execution_audit_dir,
            },
        )
        max_notional_by_instrument = {
            str(instrument_id): int(max_notional_usdt)
            for instrument_id in instrument_ids
        }
        return TradingNodeConfig(
            trader_id=trader_id,
            exec_engine=LiveExecEngineConfig(
                snapshot_orders=True,
                snapshot_positions=True,
                reconciliation=True,
            ),
            risk_engine=LiveRiskEngineConfig(
                max_notional_per_order=max_notional_by_instrument,
            ),
            data_clients={"BINANCE": data_client},
            exec_clients={"BINANCE": exec_client},
            strategies=[strategy_config],
        )


    def build_binance_usdt_futures_trading_node(config: object) -> object:
        node = TradingNode(config)
        node.add_data_client_factory("BINANCE", BinanceLiveDataClientFactory)
        node.add_exec_client_factory("BINANCE", BinanceLiveExecClientFactory)
        return node


class SimulatedTargetExecutor:
    def __init__(self, initial_equity: float, change_threshold: float = 1e-12) -> None:
        self.initial_equity = float(initial_equity)
        self.change_threshold = float(change_threshold)
        self.current_weights = pd.Series(dtype=float)

    def reconcile_and_submit(
        self,
        timestamp: pd.Timestamp,
        targets: pd.Series,
        prices: dict[str, float],
        full_rebalance: bool = True,
    ) -> ExecutionResult:
        timestamp_utc = normalize_utc(timestamp)
        normalized_targets = normalize_target_series(targets)
        normalized_prices = {
            normalize_symbol(symbol): float(price)
            for symbol, price in prices.items()
        }
        normalized_targets = normalized_targets[
            [symbol for symbol in normalized_targets.index if normalize_symbol(symbol) in normalized_prices]
        ]
        previous = self.current_weights.reindex(normalized_targets.index, fill_value=0.0)
        orders: list[OrderIntent] = []
        for symbol, target_weight in normalized_targets.items():
            prior_weight = float(previous.loc[symbol])
            delta = float(target_weight) - prior_weight
            if abs(delta) <= self.change_threshold:
                continue
            price = normalized_prices[normalize_symbol(symbol)]
            quantity = abs(delta) * self.initial_equity / price
            orders.append(
                OrderIntent(
                    timestamp_utc=timestamp_utc,
                    symbol=normalize_symbol(symbol),
                    side="buy" if delta > 0 else "sell",
                    quantity=quantity,
                    target_weight=float(target_weight),
                    previous_weight=prior_weight,
                    price=price,
                )
            )
        self.current_weights = normalized_targets.copy()
        return ExecutionResult(
            timestamp_utc=timestamp_utc,
            orders=orders,
            target_weights=self.current_weights.copy(),
        )


class LeanLikeTargetExecutor:
    def __init__(
        self,
        initial_equity: float,
        free_portfolio_value_percentage: float = 0.0025,
        minimum_order_margin_portfolio_percentage: float = 0.001,
        leverage: float = 5.0,
        portfolio_values: Mapping[object, float] | None = None,
        change_threshold: float = 1e-12,
    ) -> None:
        self.initial_equity = float(initial_equity)
        self.cash = float(initial_equity)
        self.free_portfolio_value_percentage = float(free_portfolio_value_percentage)
        self.minimum_order_margin_portfolio_percentage = float(minimum_order_margin_portfolio_percentage)
        self.leverage = float(leverage)
        self.portfolio_values = {
            normalize_utc(timestamp): float(value)
            for timestamp, value in (portfolio_values or {}).items()
        }
        self.change_threshold = float(change_threshold)
        self.current_quantities = pd.Series(dtype=float)
        self.current_weights = pd.Series(dtype=float)

    def reconcile_and_submit(
        self,
        timestamp: pd.Timestamp,
        targets: pd.Series,
        prices: dict[str, float],
        full_rebalance: bool = True,
    ) -> ExecutionResult:
        timestamp_utc = normalize_utc(timestamp)
        normalized_targets = normalize_target_series(targets)
        normalized_prices = {
            normalize_symbol(symbol): float(price)
            for symbol, price in prices.items()
        }
        if full_rebalance:
            symbols = sorted(
                set(normalized_targets.index)
                | set(self.current_weights.index)
                | set(self.current_quantities.index)
            )
        else:
            symbols = sorted(set(normalized_targets.index))
        symbols = [symbol for symbol in symbols if symbol in normalized_prices]
        if not symbols:
            if full_rebalance:
                self.current_weights = normalized_targets.copy()
            return ExecutionResult(timestamp_utc=timestamp_utc, orders=[], target_weights=self.current_weights.copy())

        prices_series = pd.Series({symbol: normalized_prices[symbol] for symbol in symbols}, dtype=float)
        previous_quantities = self.current_quantities.reindex(symbols, fill_value=0.0)
        portfolio_value = self._portfolio_value(timestamp_utc, prices_series)
        deployable_value = portfolio_value * (1.0 - self.free_portfolio_value_percentage)
        minimum_order_margin = abs(portfolio_value) * self.minimum_order_margin_portfolio_percentage

        target_quantities = pd.Series(0.0, index=symbols, dtype=float)
        order_margin_differences = pd.Series(0.0, index=symbols, dtype=float)
        for symbol in symbols:
            target_weight = float(normalized_targets.get(symbol, 0.0))
            price = float(prices_series.loc[symbol])
            previous_quantity = float(previous_quantities.loc[symbol])
            if price <= 0.0:
                continue
            current_margin = previous_quantity * price / self.leverage
            target_margin = target_weight * deployable_value / self.leverage
            order_margin_differences.loc[symbol] = abs(target_margin - current_margin)
            if abs(target_weight) > self.change_threshold:
                raw_quantity = abs(target_weight) * deployable_value / price
                quantity = float(int(raw_quantity))
                target_quantities.loc[symbol] = quantity if target_weight > 0.0 else -quantity

        order_rows: list[tuple[str, float, float, float, bool]] = []
        for symbol in symbols:
            previous_quantity = float(previous_quantities.loc[symbol])
            target_quantity = float(target_quantities.loc[symbol])
            order_quantity = target_quantity - previous_quantity
            if abs(order_quantity) <= self.change_threshold:
                continue
            price = float(prices_series.loc[symbol])
            order_margin_difference = float(order_margin_differences.loc[symbol])
            if order_margin_difference < minimum_order_margin:
                continue
            reduces_exposure = abs(target_quantity) < abs(previous_quantity)
            order_rows.append(
                (
                    symbol,
                    previous_quantity,
                    target_quantity,
                    order_quantity,
                    reduces_exposure,
                )
            )
        order_rows.sort(key=lambda row: (not row[4], row[0]))

        orders: list[OrderIntent] = []
        for symbol, previous_quantity, target_quantity, order_quantity, _ in order_rows:
            price = float(prices_series.loc[symbol])
            side = "buy" if order_quantity > 0.0 else "sell"
            prior_weight = previous_quantity * price / portfolio_value if portfolio_value else 0.0
            target_weight = float(normalized_targets.get(symbol, 0.0))
            order_margin_difference = float(order_margin_differences.loc[symbol])
            orders.append(
                OrderIntent(
                    timestamp_utc=timestamp_utc,
                    symbol=normalize_symbol(symbol),
                    side=side,
                    quantity=abs(float(order_quantity)),
                    target_weight=target_weight,
                    previous_weight=prior_weight,
                    price=price,
                    current_quantity=previous_quantity,
                    target_quantity=target_quantity,
                    order_quantity=order_quantity,
                    portfolio_value=portfolio_value,
                    deployable_value=deployable_value,
                    minimum_order_margin=minimum_order_margin,
                    order_margin_difference=order_margin_difference,
                )
            )
            self.cash -= float(order_quantity) * price
            self.current_quantities.loc[symbol] = target_quantity

        self.current_quantities = self.current_quantities[self.current_quantities.abs() > self.change_threshold]
        if full_rebalance:
            self.current_weights = normalized_targets.copy()
        else:
            current_weights = self.current_weights.copy()
            for symbol, target_weight in normalized_targets.items():
                if abs(float(target_weight)) > self.change_threshold:
                    current_weights.loc[symbol] = float(target_weight)
                elif symbol in current_weights.index:
                    current_weights = current_weights.drop(index=symbol)
            self.current_weights = current_weights[current_weights.abs() > self.change_threshold]
        return ExecutionResult(
            timestamp_utc=timestamp_utc,
            orders=orders,
            target_weights=self.current_weights.copy(),
        )

    def _portfolio_value(self, timestamp_utc: pd.Timestamp, prices: pd.Series) -> float:
        external_value = self.portfolio_values.get(normalize_utc(timestamp_utc))
        if external_value is not None:
            return float(external_value)
        quantities = self.current_quantities.reindex(prices.index, fill_value=0.0)
        return float(self.cash + (quantities * prices).sum())


class NautilusTargetExecutor:
    def __init__(
        self,
        initial_equity: float,
        instruments_by_symbol: Mapping[str, object],
        order_factory: object,
        submit_order: object,
        submit_native_orders: bool = False,
        current_weights_provider: Callable[[dict[str, float]], pd.Series] | None = None,
        change_threshold: float = 1e-12,
    ) -> None:
        if not HAS_NAUTILUS:
            raise RuntimeError("NautilusTargetExecutor requires nautilus_trader")
        self.initial_equity = float(initial_equity)
        self.instruments_by_symbol = {
            normalize_symbol(symbol): instrument
            for symbol, instrument in instruments_by_symbol.items()
        }
        self.order_factory = order_factory
        self.submit_order = submit_order
        self.submit_native_orders = bool(submit_native_orders)
        self.current_weights_provider = current_weights_provider
        self.change_threshold = float(change_threshold)
        self.current_weights = pd.Series(dtype=float)

    def reconcile_and_submit(
        self,
        timestamp: pd.Timestamp,
        targets: pd.Series,
        prices: dict[str, float],
    ) -> NativeExecutionResult:
        timestamp_utc = normalize_utc(timestamp)
        normalized_targets = normalize_target_series(targets)
        normalized_prices = {
            normalize_symbol(symbol): float(price)
            for symbol, price in prices.items()
        }
        previous = self._current_weights(normalized_prices).reindex(
            normalized_targets.index,
            fill_value=0.0,
        )
        orders: list[OrderIntent] = []
        submissions: list[NativeOrderSubmission] = []
        for symbol, target_weight in normalized_targets.items():
            prior_weight = float(previous.loc[symbol])
            delta = float(target_weight) - prior_weight
            if abs(delta) <= self.change_threshold:
                continue
            for intent in self._build_intents(
                timestamp_utc=timestamp_utc,
                symbol=symbol,
                target_weight=float(target_weight),
                prior_weight=prior_weight,
                delta=delta,
                prices=normalized_prices,
            ):
                try:
                    order, position_id, instrument_id = self._build_market_order(intent)
                except ValueError as exc:
                    if is_quantity_rounded_to_zero_error(exc):
                        continue
                    raise
                if self.submit_native_orders:
                    self.submit_order(order, position_id=position_id)
                orders.append(intent)
                submissions.append(
                    NativeOrderSubmission(
                        intent=intent,
                        instrument_id=instrument_id,
                        order=order,
                        position_id=position_id,
                        submitted=self.submit_native_orders,
                    )
                )
        self.current_weights = normalized_targets.copy()
        return NativeExecutionResult(
            timestamp_utc=timestamp_utc,
            orders=orders,
            target_weights=self.current_weights.copy(),
            submissions=submissions,
        )

    def _current_weights(self, prices: dict[str, float]) -> pd.Series:
        if self.current_weights_provider is None:
            return self.current_weights
        return normalize_target_series(self.current_weights_provider(prices))

    def _build_intents(
        self,
        timestamp_utc: pd.Timestamp,
        symbol: str,
        target_weight: float,
        prior_weight: float,
        delta: float,
        prices: dict[str, float],
    ) -> list[OrderIntent]:
        normalized_symbol = normalize_symbol(symbol)
        price = float(prices[normalized_symbol])
        if prior_weight > 0.0 and target_weight < 0.0:
            return [
                self._build_intent(
                    timestamp_utc=timestamp_utc,
                    symbol=normalized_symbol,
                    side="sell",
                    weight_delta=-prior_weight,
                    target_weight=0.0,
                    prior_weight=prior_weight,
                    price=price,
                    position_side="LONG",
                ),
                self._build_intent(
                    timestamp_utc=timestamp_utc,
                    symbol=normalized_symbol,
                    side="sell",
                    weight_delta=target_weight,
                    target_weight=target_weight,
                    prior_weight=0.0,
                    price=price,
                    position_side="SHORT",
                ),
            ]
        if prior_weight < 0.0 and target_weight > 0.0:
            return [
                self._build_intent(
                    timestamp_utc=timestamp_utc,
                    symbol=normalized_symbol,
                    side="buy",
                    weight_delta=-prior_weight,
                    target_weight=0.0,
                    prior_weight=prior_weight,
                    price=price,
                    position_side="SHORT",
                ),
                self._build_intent(
                    timestamp_utc=timestamp_utc,
                    symbol=normalized_symbol,
                    side="buy",
                    weight_delta=target_weight,
                    target_weight=target_weight,
                    prior_weight=0.0,
                    price=price,
                    position_side="LONG",
                ),
            ]
        position_side = self._position_side_for_same_direction_change(
            prior_weight=prior_weight,
            target_weight=target_weight,
            delta=delta,
        )
        return [
            self._build_intent(
                timestamp_utc=timestamp_utc,
                symbol=normalized_symbol,
                side="buy" if delta > 0 else "sell",
                weight_delta=delta,
                target_weight=target_weight,
                prior_weight=prior_weight,
                price=price,
                position_side=position_side,
            )
        ]

    def _build_intent(
        self,
        timestamp_utc: pd.Timestamp,
        symbol: str,
        side: str,
        weight_delta: float,
        target_weight: float,
        prior_weight: float,
        price: float,
        position_side: str,
    ) -> OrderIntent:
        quantity = abs(weight_delta) * self.initial_equity / price
        return OrderIntent(
            timestamp_utc=timestamp_utc,
            symbol=symbol,
            side=side,
            quantity=quantity,
            target_weight=target_weight,
            previous_weight=prior_weight,
            price=price,
            position_side=position_side,
        )

    @staticmethod
    def _position_side_for_same_direction_change(
        prior_weight: float,
        target_weight: float,
        delta: float,
    ) -> str:
        if delta > 0.0:
            if prior_weight < 0.0 or target_weight < 0.0:
                return "SHORT"
            return "LONG"
        if prior_weight > 0.0 or target_weight > 0.0:
            return "LONG"
        return "SHORT"

    def _build_market_order(self, intent: OrderIntent) -> tuple[object, object, object]:
        instrument = self.instruments_by_symbol.get(intent.symbol)
        if instrument is None:
            raise KeyError(f"missing Nautilus instrument for {intent.symbol}")
        instrument_id = getattr(instrument, "id")
        quantity = instrument.make_qty(intent.quantity)
        order_side = OrderSide.BUY if intent.side == "buy" else OrderSide.SELL
        position_suffix = intent.position_side or ("LONG" if intent.side == "buy" else "SHORT")
        position_id = PositionId(f"{instrument_id}-{position_suffix}")
        order = self.order_factory.market(
            instrument_id=instrument_id,
            order_side=order_side,
            quantity=quantity,
        )
        return order, position_id, instrument_id


def is_quantity_rounded_to_zero_error(error: ValueError) -> bool:
    message = str(error)
    return "rounded to zero" in message and "size increment" in message


def current_weights_from_nautilus_positions(
    cache: object,
    instrument_ids_by_symbol: Mapping[str, object],
    strategy_id: object,
    prices: dict[str, float],
    equity: float,
) -> pd.Series:
    normalized_prices = {
        normalize_symbol(symbol): float(price)
        for symbol, price in prices.items()
    }
    weights: dict[str, float] = {}
    for symbol, instrument_id in sorted(
        (normalize_symbol(symbol), instrument_id)
        for symbol, instrument_id in instrument_ids_by_symbol.items()
    ):
        positions = cache.positions_open(
            instrument_id=instrument_id,
            strategy_id=strategy_id,
        )
        signed_qty = sum(float(getattr(position, "signed_qty")) for position in positions)
        if signed_qty == 0.0:
            weights[symbol] = 0.0
            continue
        if symbol not in normalized_prices:
            raise KeyError(f"missing price for open Nautilus position: {symbol}")
        weights[symbol] = signed_qty * normalized_prices[symbol] / float(equity)
    return pd.Series(weights, dtype=float).sort_index()


def run_validation_backtest(
    close: pd.DataFrame,
    quote_volume: pd.DataFrame,
    funding: pd.DataFrame,
    membership: pd.DataFrame,
    runner: V126BacktestRunner,
    initial_equity: float,
    portfolio_values: Mapping[object, float] | None = None,
) -> ValidationRunResult:
    normalized_close = normalize_frame_index(close).sort_index()
    normalized_quote_volume = normalize_frame_index(quote_volume).reindex(
        index=normalized_close.index,
        columns=normalized_close.columns,
    )
    normalized_funding = normalize_frame_index(funding).reindex(
        index=normalized_close.index,
        columns=normalized_close.columns,
        fill_value=0.0,
    )
    decisions: list[LeanTargetDecision] = []
    executions: list[ExecutionResult] = []

    run = runner.run(
        close=normalized_close,
        quote_volume=normalized_quote_volume,
        funding=normalized_funding,
        membership=membership,
    )
    external_portfolio_values = {
        normalize_utc(timestamp): float(value)
        for timestamp, value in (portfolio_values or {}).items()
    }
    equity_curve = getattr(run, "equity_curve", pd.DataFrame())
    if external_portfolio_values:
        executor_portfolio_values = external_portfolio_values
    elif not equity_curve.empty and "equity" in equity_curve:
        equity = equity_curve["equity"].dropna()
        executor_portfolio_values = {
            normalize_utc(timestamp): initial_equity * float(value)
            for timestamp, value in equity.items()
        }
    else:
        executor_portfolio_values = {}
    executor = LeanLikeTargetExecutor(initial_equity=initial_equity, portfolio_values=executor_portfolio_values)
    previous_targets = pd.Series(0.0, index=normalized_close.columns, dtype=float)
    for timestamp, targets in run.weights.iterrows():
        timestamp_utc = normalize_utc(timestamp)
        normalized_targets = normalize_target_series(targets.dropna())
        scheduled_rebalance = is_scheduled_rebalance_time(
            timestamp_utc,
            rebalance_timezone=runner.portfolio_model.rebalance_timezone,
            rebalance_anchor_hour=runner.portfolio_model.rebalance_anchor_hour,
            rebalance_frequency_hours=runner.portfolio_model.rebalance_frequency_hours,
        )
        if scheduled_rebalance:
            execution_targets = normalized_targets
            full_rebalance = True
        else:
            aligned_targets = normalized_targets.reindex(previous_targets.index, fill_value=0.0)
            reduced = aligned_targets.abs() < previous_targets.abs() - 1e-12
            execution_targets = aligned_targets[reduced]
            full_rebalance = False
        previous_targets = normalized_targets.reindex(normalized_close.columns, fill_value=0.0)
        if execution_targets.empty:
            continue
        if timestamp_utc not in normalized_close.index:
            continue
        decision = LeanTargetDecision(
            status="ready",
            algorithm_time_utc=timestamp_utc,
            signal_time_utc=timestamp_utc - pd.Timedelta(hours=1),
            targets=execution_targets,
        )
        decisions.append(decision)
        price_time = (
            decision.signal_time_utc
            if decision.signal_time_utc in normalized_close.index
            else decision.algorithm_time_utc
        )
        prices = normalized_close.loc[price_time].dropna().astype(float).to_dict()
        executions.append(
            executor.reconcile_and_submit(
                timestamp=decision.algorithm_time_utc,
                targets=decision.targets.dropna(),
                prices={normalize_symbol(symbol): float(price) for symbol, price in prices.items()},
                full_rebalance=full_rebalance,
            )
        )
    return ValidationRunResult(mode="backtest", decisions=decisions, executions=executions)


def write_validation_report(result: ValidationRunResult, output_dir: str | Path) -> dict[str, Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    summary_path = directory / "validation-summary.csv"
    decisions_path = directory / "validation-decisions.csv"
    orders_path = directory / "validation-orders.csv"
    readme_path = directory / "README.md"

    decisions = validation_decisions_frame(result.decisions)
    orders = validation_orders_frame(result.executions)
    summary = pd.DataFrame(
        [
            {
                "mode": result.mode,
                "decision_count": len(result.decisions),
                "execution_count": len(result.executions),
                "order_count": len(orders),
                "first_decision_time_utc": ""
                if decisions.empty
                else str(decisions["algorithm_time_utc"].iloc[0]),
                "last_decision_time_utc": ""
                if decisions.empty
                else str(decisions["algorithm_time_utc"].iloc[-1]),
            }
        ]
    )
    summary.to_csv(summary_path, index=False)
    decisions.to_csv(decisions_path, index=False)
    orders.to_csv(orders_path, index=False)
    readme_path.write_text(
        "# Nautilus Validation Report\n\n"
        f"- Mode: {result.mode}\n"
        f"- Decisions: {len(result.decisions)}\n"
        f"- Executions: {len(result.executions)}\n"
        f"- Orders: {len(orders)}\n",
        encoding="utf-8",
    )
    return {
        "summary": summary_path,
        "decisions": decisions_path,
        "orders": orders_path,
        "readme": readme_path,
    }


def write_daily_top_volume_report(
    selections: list[DailyTopVolumeSelection],
    output_dir: str | Path,
    executions: list[ExecutionResult] | None = None,
) -> dict[str, Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    selections_path = directory / "daily-top-volume-selections.csv"
    orders_path = directory / "daily-top-volume-orders.csv"
    rows: list[dict[str, object]] = []
    for selection in selections:
        for rank, (symbol, average_volume) in enumerate(selection.average_quote_volume.items(), start=1):
            rows.append(
                {
                    "selection_time_utc": selection.selection_time_utc.isoformat(),
                    "volume_window_start_utc": selection.volume_window_start_utc.isoformat(),
                    "volume_window_end_utc": selection.volume_window_end_utc.isoformat(),
                    "rank": rank,
                    "symbol": symbol,
                    "average_quote_volume": float(average_volume),
                }
            )
    pd.DataFrame(
        rows,
        columns=[
            "selection_time_utc",
            "volume_window_start_utc",
            "volume_window_end_utc",
            "rank",
            "symbol",
            "average_quote_volume",
        ],
    ).to_csv(selections_path, index=False)
    validation_orders_frame(executions or []).to_csv(orders_path, index=False)
    return {"selections": selections_path, "orders": orders_path}


def validation_decisions_frame(decisions: list[LeanTargetDecision]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "status": decision.status,
                "algorithm_time_utc": decision.algorithm_time_utc.isoformat(),
                "signal_time_utc": decision.signal_time_utc.isoformat(),
                "target_count": int((decision.targets.abs() > 1e-12).sum()),
                "gross_exposure": float(decision.targets.abs().sum()),
                "net_exposure": float(decision.targets.sum()),
                "message": decision.message,
            }
            for decision in decisions
        ]
    )


def validation_orders_frame(executions: list[ExecutionResult]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for execution in executions:
        for order in execution.orders:
            rows.append(
                {
                    "timestamp_utc": order.timestamp_utc.isoformat(),
                    "symbol": order.symbol,
                    "side": order.side,
                    "quantity": order.quantity,
                    "target_weight": order.target_weight,
                    "previous_weight": order.previous_weight,
                    "price": order.price,
                    "position_side": order.position_side or "",
                    "current_quantity": order.current_quantity,
                    "target_quantity": order.target_quantity,
                    "order_quantity": order.order_quantity,
                    "portfolio_value": order.portfolio_value,
                    "deployable_value": order.deployable_value,
                    "minimum_order_margin": order.minimum_order_margin,
                    "order_margin_difference": order.order_margin_difference,
                }
            )
    return pd.DataFrame(
        rows,
        columns=[
            "timestamp_utc",
            "symbol",
            "side",
            "quantity",
            "target_weight",
            "previous_weight",
            "price",
            "position_side",
            "current_quantity",
            "target_quantity",
            "order_quantity",
            "portfolio_value",
            "deployable_value",
            "minimum_order_margin",
            "order_margin_difference",
        ],
    )


def bar_snapshot_from_nautilus_bar(bar: object, quote_volume_scale: float = 1.0) -> BarSnapshot:
    bar_type = getattr(bar, "bar_type")
    instrument_id = getattr(bar_type, "instrument_id")
    return BarSnapshot(
        symbol=symbol_from_instrument_id(instrument_id),
        signal_time_utc=pd.Timestamp(getattr(bar, "ts_event"), unit="ns", tz="UTC"),
        close=object_as_float(getattr(bar, "close")),
        quote_volume=restore_quote_volume_from_nautilus(
            object_as_float(getattr(bar, "volume")),
            quote_volume_scale=quote_volume_scale,
        ),
        funding_rate=0.0,
    )


def normalize_utc(value: pd.Timestamp) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def normalize_symbol(symbol: str) -> str:
    return str(symbol).upper()


def symbol_from_instrument_id(instrument_id: object) -> str:
    instrument = str(instrument_id).split(".", maxsplit=1)[0]
    return normalize_symbol(instrument.replace("-PERP", ""))


def object_as_float(value: object) -> float:
    as_double = getattr(value, "as_double", None)
    if callable(as_double):
        return float(as_double())
    return float(value)


def to_nautilus_raw(value: float, precision: int = 9) -> int:
    return int(round(float(value) * 1_000_000_000))


def scale_quote_volume_for_nautilus(value: float) -> float:
    return float(value) / NAUTILUS_QUOTE_VOLUME_SCALE


def restore_quote_volume_from_nautilus(value: float, quote_volume_scale: float = NAUTILUS_QUOTE_VOLUME_SCALE) -> float:
    return float(value) * float(quote_volume_scale)


def normalize_target_series(targets: pd.Series) -> pd.Series:
    normalized = pd.Series(
        {normalize_symbol(symbol): float(weight) for symbol, weight in targets.items()},
        dtype=float,
    )
    normalized.name = targets.name
    return normalized.sort_index()


def normalize_frame_index(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    index = pd.DatetimeIndex(result.index)
    if index.tz is None:
        result.index = index.tz_localize("UTC")
    else:
        result.index = index.tz_convert("UTC")
    return result
