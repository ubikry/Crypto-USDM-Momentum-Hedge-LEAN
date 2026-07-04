from __future__ import annotations

import importlib
from types import SimpleNamespace

import pandas as pd
import pytest

from lean_projects.crypto_relative_momentum_v1_26.portfolio_model import V126PortfolioConstructionModel
from lean_projects.crypto_relative_momentum_v1_26.profile import get_strategy_profile
from lean_projects.crypto_relative_momentum_v1_26.risk_model import V126RiskModel
from lean_projects.crypto_relative_momentum_v1_26.signal_model import V126SignalModel
from lean_projects.crypto_relative_momentum_v1_26.strategy_runtime import build_v1_26_runner
from lean_projects.crypto_relative_momentum_v1_26.strategy_runtime import V126AsOfDecisionEngine
from lean_projects.crypto_relative_momentum_v1_26.strategy_runtime import V126BacktestRunner
from tests.helpers import synthetic_market_data


def load_validation_module():
    try:
        return importlib.import_module("lean_projects.crypto_relative_momentum_v1_26.nautilus_validation")
    except ModuleNotFoundError as exc:  # pragma: no cover - RED phase assertion
        raise AssertionError("nautilus_validation module is missing") from exc


def load_daily_volume_module():
    try:
        return importlib.import_module("lean_projects.crypto_relative_momentum_v1_26.daily_top_volume_strategy")
    except ModuleNotFoundError as exc:  # pragma: no cover - RED phase assertion
        raise AssertionError("daily_top_volume_strategy module is missing") from exc


def build_fast_v126_runner() -> V126BacktestRunner:
    return V126BacktestRunner(
        profile=get_strategy_profile("v1_26"),
        signal_model=V126SignalModel(
            market_top_n=80,
            liquidity_window_days=1,
            lookback_hours=2,
            top_n=2,
        ),
        portfolio_model=V126PortfolioConstructionModel(
            rebalance_timezone="UTC",
            rebalance_anchor_hour=1,
            rebalance_frequency_hours=24,
            entry_vol_window_hours=2,
            entry_block_hours=2,
        ),
        risk_model=V126RiskModel(
            fee_bps=5.0,
            symbol_cooldown_hours=2,
        ),
    )


def test_bar_batch_coordinator_emits_once_when_expected_bars_are_complete() -> None:
    module = load_validation_module()
    coordinator = module.BarBatchCoordinator(expected_symbols=["BTCUSDT", "ETHUSDT"])
    signal_time = pd.Timestamp("2026-01-15T00:00:00Z")

    first = coordinator.add_bar(
        module.BarSnapshot(
            symbol="BTCUSDT",
            signal_time_utc=signal_time,
            close=100.0,
            quote_volume=1_000_000.0,
            funding_rate=0.0,
        )
    )
    second = coordinator.add_bar(
        module.BarSnapshot(
            symbol="ETHUSDT",
            signal_time_utc=signal_time,
            close=10.0,
            quote_volume=500_000.0,
            funding_rate=0.0,
        )
    )
    duplicate = coordinator.add_bar(
        module.BarSnapshot(
            symbol="ETHUSDT",
            signal_time_utc=signal_time,
            close=10.1,
            quote_volume=600_000.0,
            funding_rate=0.0,
        )
    )

    assert first is None
    assert second is not None
    assert second.batch_id == "2026-01-15T00:00:00+00:00"
    assert second.signal_time_utc == signal_time
    assert set(second.bars) == {"BTCUSDT", "ETHUSDT"}
    assert second.missing_symbols == []
    assert duplicate is None


def test_bar_batch_coordinator_deadline_closes_incomplete_batch_for_audit() -> None:
    module = load_validation_module()
    coordinator = module.BarBatchCoordinator(expected_symbols=["BTCUSDT", "ETHUSDT"])
    signal_time = pd.Timestamp("2026-01-15T00:00:00Z")

    coordinator.add_bar(
        module.BarSnapshot(
            symbol="BTCUSDT",
            signal_time_utc=signal_time,
            close=100.0,
            quote_volume=1_000_000.0,
            funding_rate=0.0,
        )
    )

    incomplete = coordinator.close_batch(signal_time)
    late = coordinator.add_bar(
        module.BarSnapshot(
            symbol="ETHUSDT",
            signal_time_utc=signal_time,
            close=10.0,
            quote_volume=500_000.0,
            funding_rate=0.0,
        )
    )

    assert incomplete is not None
    assert incomplete.is_complete is False
    assert set(incomplete.bars) == {"BTCUSDT"}
    assert incomplete.missing_symbols == ["ETHUSDT"]
    assert late is None


def test_bar_batch_coordinator_uses_time_varying_expected_symbols() -> None:
    module = load_validation_module()

    def expected_for_time(timestamp: pd.Timestamp) -> list[str]:
        if timestamp < pd.Timestamp("2020-07-01T00:00:00Z"):
            return ["BTCUSDT", "ETHUSDT"]
        return ["BTCUSDT", "ETHUSDT", "BNBUSDT"]

    coordinator = module.BarBatchCoordinator(
        expected_symbols=["BTCUSDT", "ETHUSDT", "BNBUSDT"],
        expected_symbols_for_time=expected_for_time,
    )
    early = pd.Timestamp("2020-01-01T00:00:00Z")
    later = pd.Timestamp("2020-07-01T00:00:00Z")

    assert coordinator.add_bar(module.BarSnapshot("BTCUSDT", early, 100.0)) is None
    early_batch = coordinator.add_bar(module.BarSnapshot("ETHUSDT", early, 10.0))
    assert early_batch is not None
    assert set(early_batch.bars) == {"BTCUSDT", "ETHUSDT"}
    assert early_batch.missing_symbols == []

    assert coordinator.add_bar(module.BarSnapshot("BTCUSDT", later, 101.0)) is None
    assert coordinator.add_bar(module.BarSnapshot("ETHUSDT", later, 11.0)) is None
    later_batch = coordinator.add_bar(module.BarSnapshot("BNBUSDT", later, 20.0))
    assert later_batch is not None
    assert set(later_batch.bars) == {"BTCUSDT", "ETHUSDT", "BNBUSDT"}


def test_bar_batch_coordinator_caches_expected_symbols_per_timestamp() -> None:
    module = load_validation_module()
    calls: list[pd.Timestamp] = []

    def expected_for_time(timestamp: pd.Timestamp) -> list[str]:
        calls.append(timestamp)
        return ["AAAUSDT", "BBBUSDT"]

    coordinator = module.BarBatchCoordinator(
        expected_symbols=["AAAUSDT", "BBBUSDT"],
        expected_symbols_for_time=expected_for_time,
    )
    timestamp = pd.Timestamp("2026-01-01T00:00:00Z")

    coordinator.add_bar(module.BarSnapshot("AAAUSDT", timestamp, 1.0))
    coordinator.add_bar(module.BarSnapshot("BBBUSDT", timestamp, 2.0))

    assert calls == [timestamp]


def test_build_expected_symbols_for_membership_uses_effective_windows() -> None:
    module = load_validation_module()
    membership = pd.DataFrame(
        [
            {
                "symbol": "BTCUSDT",
                "effective_start": "2020-01-01T00:00:00Z",
                "effective_end": "2020-07-01T00:00:00Z",
                "eligible": True,
            },
            {
                "symbol": "ETHUSDT",
                "effective_start": "2020-01-01T00:00:00Z",
                "effective_end": "2021-01-01T00:00:00Z",
                "eligible": True,
            },
            {
                "symbol": "BNBUSDT",
                "effective_start": "2020-07-01T00:00:00Z",
                "effective_end": "2021-01-01T00:00:00Z",
                "eligible": True,
            },
            {
                "symbol": "BADUSDT",
                "effective_start": "2020-01-01T00:00:00Z",
                "effective_end": "2021-01-01T00:00:00Z",
                "eligible": False,
            },
        ]
    )

    expected_for_time = module.build_expected_symbols_for_membership(
        membership,
        fallback_symbols=["BTCUSDT", "ETHUSDT", "BNBUSDT", "BADUSDT"],
    )

    assert expected_for_time(pd.Timestamp("2020-01-01T00:00:00Z")) == ["BTCUSDT", "ETHUSDT"]
    assert expected_for_time(pd.Timestamp("2020-07-01T00:00:00Z")) == ["BNBUSDT", "ETHUSDT"]
    assert expected_for_time(pd.Timestamp("2021-01-01T00:00:00Z")) == [
        "BADUSDT",
        "BNBUSDT",
        "BTCUSDT",
        "ETHUSDT",
    ]


def test_mask_market_data_to_membership_keeps_only_active_symbols_by_time() -> None:
    module = load_validation_module()
    index = pd.date_range("2026-01-01T00:00:00Z", periods=3, freq="h")
    close = pd.DataFrame(
        {
            "AAAUSDT": [1.0, 2.0, 3.0],
            "BBBUSDT": [10.0, 11.0, 12.0],
            "CCCUSDT": [20.0, 21.0, 22.0],
        },
        index=index,
    )
    membership = pd.DataFrame(
        [
            {
                "symbol": "AAAUSDT",
                "effective_start": index[0],
                "effective_end": index[1],
                "eligible": True,
            },
            {
                "symbol": "BBBUSDT",
                "effective_start": index[1],
                "effective_end": index[-1] + pd.Timedelta(hours=1),
                "eligible": True,
            },
        ]
    )

    masked = module.mask_market_data_to_membership(close, membership)

    assert masked.loc[index[0], "AAAUSDT"] == 1.0
    assert pd.isna(masked.loc[index[1], "AAAUSDT"])
    assert pd.isna(masked.loc[index[2], "AAAUSDT"])
    assert pd.isna(masked.loc[index[0], "BBBUSDT"])
    assert masked.loc[index[1], "BBBUSDT"] == 11.0
    assert masked.loc[index[2], "BBBUSDT"] == 12.0
    assert "CCCUSDT" not in masked.columns


def test_daily_top_volume_selector_uses_previous_local_day_quote_volume() -> None:
    module = load_daily_volume_module()
    index = pd.date_range("2026-01-01T00:00:00Z", periods=72, freq="h")
    symbols = [f"S{i}USDT" for i in range(6)]
    quote_volume = pd.DataFrame(
        {
            "S0USDT": 10.0,
            "S1USDT": 60.0,
            "S2USDT": 50.0,
            "S3USDT": 40.0,
            "S4USDT": 30.0,
            "S5USDT": 20.0,
        },
        index=index,
    )
    close = pd.DataFrame(1.0, index=index, columns=symbols)
    source = module.InMemoryFrameworkHistorySource(
        close=close,
        quote_volume=quote_volume,
    )
    selector = module.DailyTopVolumeSelector(
        history_source=source,
        symbols=symbols,
        top_n=5,
        rebalance_timezone="Asia/Shanghai",
    )

    selection = selector.select(pd.Timestamp("2026-01-03T01:00:00Z"))

    assert selection.volume_window_start_utc == pd.Timestamp("2026-01-01T16:00:00Z")
    assert selection.volume_window_end_utc == pd.Timestamp("2026-01-02T16:00:00Z")
    assert selection.top_symbols == ["S1USDT", "S2USDT", "S3USDT", "S4USDT", "S5USDT"]
    assert selection.average_quote_volume.loc["S1USDT"] == 60.0


def test_daily_top_volume_selection_builds_equal_weight_rebalance_targets() -> None:
    module = load_daily_volume_module()
    selection = module.DailyTopVolumeSelection(
        selection_time_utc=pd.Timestamp("2026-01-03T01:00:00Z"),
        volume_window_start_utc=pd.Timestamp("2026-01-01T16:00:00Z"),
        volume_window_end_utc=pd.Timestamp("2026-01-02T16:00:00Z"),
        top_symbols=["S1USDT", "S2USDT", "S3USDT", "S4USDT", "S5USDT"],
        average_quote_volume=pd.Series(
            {
                "S1USDT": 60.0,
                "S2USDT": 50.0,
                "S3USDT": 40.0,
                "S4USDT": 30.0,
                "S5USDT": 20.0,
            }
        ),
    )

    targets = module.equal_weight_targets(
        selection=selection,
        symbols=["S0USDT", "S1USDT", "S2USDT", "S3USDT", "S4USDT", "S5USDT"],
        gross_exposure=1.0,
    )

    assert targets.to_dict() == {
        "S0USDT": 0.0,
        "S1USDT": 0.2,
        "S2USDT": 0.2,
        "S3USDT": 0.2,
        "S4USDT": 0.2,
        "S5USDT": 0.2,
    }


def test_daily_top_volume_flow_triggers_once_without_storing_market_history() -> None:
    module = load_validation_module()
    daily_module = load_daily_volume_module()
    decision_time = pd.Timestamp("2026-01-16T01:00:00Z")
    calls: list[pd.Timestamp] = []

    class SpySelector:
        def select(self, algorithm_time: pd.Timestamp) -> object:
            calls.append(algorithm_time)
            return daily_module.DailyTopVolumeSelection(
                selection_time_utc=algorithm_time,
                volume_window_start_utc=algorithm_time - pd.Timedelta(days=1),
                volume_window_end_utc=algorithm_time,
                top_symbols=["BTCUSDT", "ETHUSDT"],
                average_quote_volume=pd.Series({"BTCUSDT": 2.0, "ETHUSDT": 1.0}),
            )

    flow = module.DailyTopVolumeFlow(
        expected_symbols=["BTCUSDT", "ETHUSDT"],
        membership=pd.DataFrame(
            [
                {
                    "symbol": "BTCUSDT",
                    "effective_start": "2026-01-01T00:00:00Z",
                    "effective_end": "2026-02-01T00:00:00Z",
                    "eligible": True,
                },
                {
                    "symbol": "ETHUSDT",
                    "effective_start": "2026-01-01T00:00:00Z",
                    "effective_end": "2026-02-01T00:00:00Z",
                    "eligible": True,
                },
            ]
        ),
        selector=SpySelector(),
        rebalance_timezone="UTC",
        rebalance_anchor_hour=1,
    )

    first = flow.on_bar(module.BarSnapshot("BTCUSDT", decision_time, 100.0))
    second = flow.on_bar(module.BarSnapshot("ETHUSDT", decision_time, 10.0))

    assert first is None
    assert second is not None
    assert calls == [decision_time]
    assert not hasattr(flow, "market_state")
    assert not hasattr(flow, "bridge")
    assert second.top_symbols == ["BTCUSDT", "ETHUSDT"]


def test_daily_top_volume_flow_batch_entry_matches_single_bar_entry() -> None:
    module = load_validation_module()
    daily_module = load_daily_volume_module()
    decision_time = pd.Timestamp("2026-01-16T01:00:00Z")

    class FixedSelector:
        def select(self, algorithm_time: pd.Timestamp) -> object:
            return daily_module.DailyTopVolumeSelection(
                selection_time_utc=algorithm_time,
                volume_window_start_utc=algorithm_time - pd.Timedelta(days=1),
                volume_window_end_utc=algorithm_time,
                top_symbols=["BTCUSDT", "ETHUSDT"],
                average_quote_volume=pd.Series({"BTCUSDT": 2.0, "ETHUSDT": 1.0}),
            )

    membership = pd.DataFrame(
        [
            {
                "symbol": symbol,
                "effective_start": "2026-01-01T00:00:00Z",
                "effective_end": "2026-02-01T00:00:00Z",
                "eligible": True,
            }
            for symbol in ["BTCUSDT", "ETHUSDT"]
        ]
    )
    single_flow = module.DailyTopVolumeFlow(
        expected_symbols=["BTCUSDT", "ETHUSDT"],
        membership=membership,
        selector=FixedSelector(),
        rebalance_timezone="UTC",
        rebalance_anchor_hour=1,
    )
    batch_flow = module.DailyTopVolumeFlow(
        expected_symbols=["BTCUSDT", "ETHUSDT"],
        membership=membership,
        selector=FixedSelector(),
        rebalance_timezone="UTC",
        rebalance_anchor_hour=1,
    )
    single_decision = None
    batch_decision = None
    bars = [
        module.BarSnapshot("BTCUSDT", decision_time, 100.0, quote_volume=2.0),
        module.BarSnapshot("ETHUSDT", decision_time, 10.0, quote_volume=1.0),
    ]
    for bar in bars:
        single_decision = single_flow.on_bar(bar) or single_decision
    batch_decision = batch_flow.on_bar_batch(bars) or batch_decision

    assert batch_decision is not None
    assert single_decision is not None
    assert batch_decision.top_symbols == single_decision.top_symbols


def test_v126_asof_decision_engine_matches_batch_runner_for_same_history() -> None:
    data = synthetic_market_data()
    runner = build_fast_v126_runner()
    decision_time = pd.Timestamp("2026-01-03T01:00:00Z")
    symbols = data.close.columns.tolist()
    close = data.close[data.close.index <= decision_time]
    quote_volume = data.quote_volume[data.quote_volume.index <= decision_time]
    funding = data.funding[data.funding.index <= decision_time]

    target = V126AsOfDecisionEngine(
        runner=runner,
        membership=data.membership,
    ).targets_at(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        algorithm_time=decision_time,
    )
    expected = runner.run(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=data.membership,
    ).weights.loc[decision_time]

    pd.testing.assert_series_equal(target, expected)
    assert float(target.abs().sum()) == pytest.approx(1.0)


def test_v126_signal_model_uses_active_membership_only_for_liquidity_thresholds() -> None:
    index = pd.date_range("2026-01-01T00:00:00Z", periods=28, freq="h")
    active_symbols = [f"A{i}USDT" for i in range(10)]
    symbols = active_symbols + ["OUTUSDT"]
    close = pd.DataFrame(100.0, index=index, columns=symbols)
    close.loc[index[-2], "OUTUSDT"] = 200.0
    close.loc[index[-2], "A9USDT"] = 110.0
    close.loc[index[-2], "A2USDT"] = 90.0
    quote_volume = pd.DataFrame(
        {
            **{symbol: 100.0 + index * 10.0 for index, symbol in enumerate(active_symbols)},
            "OUTUSDT": 1000.0,
        },
        index=index,
    )
    membership = pd.DataFrame(
        [
            {
                "symbol": symbol,
                "effective_start": index[0],
                "effective_end": index[-1] + pd.Timedelta(hours=1),
                "eligible": True,
                "TopN": 80,
            }
            for symbol in active_symbols
        ]
    )
    targets = V126SignalModel(
        market_top_n=80,
        liquidity_window_days=1,
        lookback_hours=1,
        rebalance_hours=1,
        top_n=1,
    ).build_hourly_targets(
        close=close,
        quote_volume=quote_volume,
        membership=membership,
    )

    final_targets = targets.loc[index[-1]]

    assert final_targets["OUTUSDT"] == pytest.approx(0.5)
    assert final_targets["A9USDT"] == 0.0
    assert final_targets["A2USDT"] == pytest.approx(-0.5)


def test_validation_backtest_keeps_base_tradeable_symbols_outside_membership() -> None:
    module = load_validation_module()
    index = pd.date_range("2026-01-01T00:00:00Z", periods=3, freq="h")
    close = pd.DataFrame(
        {
            "AAAUSDT": [10.0, 11.0, 12.0],
            "OUTUSDT": [20.0, 10.0, 22.0],
        },
        index=index,
    )
    quote_volume = pd.DataFrame(1000.0, index=index, columns=close.columns)
    funding = pd.DataFrame(0.0, index=index, columns=close.columns)
    membership = pd.DataFrame(
        [
            {
                "symbol": "AAAUSDT",
                "effective_start": index[0],
                "effective_end": index[-1] + pd.Timedelta(hours=1),
                "eligible": True,
            }
        ]
    )

    class Runner:
        portfolio_model = SimpleNamespace(
            rebalance_timezone="UTC",
            rebalance_anchor_hour=1,
            rebalance_frequency_hours=24,
        )

        def run(self, close, quote_volume, funding, membership):
            weights = pd.DataFrame(0.0, index=close.index, columns=close.columns)
            if "OUTUSDT" in weights.columns:
                weights.loc[index[1] :, "OUTUSDT"] = 0.5
            return SimpleNamespace(weights=weights)

    result = module.run_validation_backtest(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=membership,
        runner=Runner(),
        initial_equity=1000.0,
    )

    orders = module.validation_orders_frame(result.executions)
    assert orders["symbol"].tolist() == ["OUTUSDT"]
    assert orders["quantity"].tolist() == [24.0]
    assert orders["price"].tolist() == [20.0]


def test_lean_like_executor_uses_integer_target_quantity_with_free_cash_buffer() -> None:
    module = load_validation_module()
    executor = module.LeanLikeTargetExecutor(initial_equity=2_000.0)

    result = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2024-10-28T01:00:00Z"),
        targets=pd.Series({"BLZUSDT": -0.0625, "BCHUSDT": 0.0625, "DOGEUSDT": 0.0625}),
        prices={"BLZUSDT": 0.10520, "BCHUSDT": 350.98, "DOGEUSDT": 0.14214},
    )

    assert [(order.symbol, order.side, order.quantity) for order in result.orders] == [
        ("BLZUSDT", "sell", 1185.0),
        ("DOGEUSDT", "buy", 877.0),
    ]

    rebalanced = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2024-10-29T01:00:00Z"),
        targets=pd.Series({"BLZUSDT": -0.0625, "BCHUSDT": 0.0625, "DOGEUSDT": 0.0625}),
        prices={"BLZUSDT": 0.10320, "BCHUSDT": 352.12, "DOGEUSDT": 0.16791},
    )

    assert [(order.symbol, order.side, order.quantity) for order in rebalanced.orders] == [
        ("DOGEUSDT", "sell", 126.0),
    ]

    closed = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2024-10-30T01:00:00Z"),
        targets=pd.Series(dtype=float),
        prices={"BLZUSDT": 0.10100, "BCHUSDT": 351.00, "DOGEUSDT": 0.16000},
    )

    assert [(order.symbol, order.side, order.quantity) for order in closed.orders] == [
        ("BLZUSDT", "buy", 1185.0),
        ("DOGEUSDT", "sell", 751.0),
    ]


def test_lean_like_executor_can_size_from_external_portfolio_value() -> None:
    module = load_validation_module()
    executor = module.LeanLikeTargetExecutor(
        initial_equity=1_000.0,
        portfolio_values={
            pd.Timestamp("2026-01-01T01:00:00Z"): 1_000.0,
            pd.Timestamp("2026-01-02T01:00:00Z"): 2_000.0,
        },
        minimum_order_margin_portfolio_percentage=0.0,
        leverage=1.0,
    )

    first = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-01T01:00:00Z"),
        targets=pd.Series({"AAAUSDT": 0.5}),
        prices={"AAAUSDT": 10.0},
    )

    second = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-02T01:00:00Z"),
        targets=pd.Series({"AAAUSDT": 0.5}),
        prices={"AAAUSDT": 10.0},
    )

    assert [(order.symbol, order.side, order.quantity) for order in first.orders] == [
        ("AAAUSDT", "buy", 49.0),
    ]
    assert [(order.symbol, order.side, order.quantity) for order in second.orders] == [
        ("AAAUSDT", "buy", 50.0),
    ]


def test_lean_like_executor_exports_sizing_audit_fields() -> None:
    module = load_validation_module()
    executor = module.LeanLikeTargetExecutor(
        initial_equity=1_000.0,
        portfolio_values={pd.Timestamp("2026-01-01T01:00:00Z"): 1_000.0},
        minimum_order_margin_portfolio_percentage=0.0,
    )

    result = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-01T01:00:00Z"),
        targets=pd.Series({"AAAUSDT": 0.5}),
        prices={"AAAUSDT": 10.0},
    )

    orders = module.validation_orders_frame([result])

    assert orders.loc[0, "current_quantity"] == 0.0
    assert orders.loc[0, "target_quantity"] == 49.0
    assert orders.loc[0, "order_quantity"] == 49.0
    assert orders.loc[0, "portfolio_value"] == 1_000.0
    assert orders.loc[0, "deployable_value"] == 997.5


def test_lean_like_executor_filters_on_raw_margin_difference_before_rounding() -> None:
    module = load_validation_module()
    executor = module.LeanLikeTargetExecutor(
        initial_equity=2_000.0,
        free_portfolio_value_percentage=0.0,
        minimum_order_margin_portfolio_percentage=0.001,
        leverage=5.0,
        portfolio_values={
            pd.Timestamp("2026-01-01T01:00:00Z"): 2_000.0,
            pd.Timestamp("2026-01-02T01:00:00Z"): 2_000.0,
        },
    )

    first = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-01T01:00:00Z"),
        targets=pd.Series({"AAAUSDT": 0.045}),
        prices={"AAAUSDT": 9.0},
    )
    second = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-02T01:00:00Z"),
        targets=pd.Series({"AAAUSDT": 0.0504}),
        prices={"AAAUSDT": 9.0},
    )

    assert [(order.symbol, order.side, order.quantity) for order in first.orders] == [
        ("AAAUSDT", "buy", 10.0),
    ]
    assert [(order.symbol, order.side, order.quantity) for order in second.orders] == [
        ("AAAUSDT", "buy", 1.0),
    ]


def test_lean_like_executor_partial_targets_leave_other_positions_unchanged() -> None:
    module = load_validation_module()
    executor = module.LeanLikeTargetExecutor(
        initial_equity=1_000.0,
        minimum_order_margin_portfolio_percentage=0.0,
    )
    executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-01T01:00:00Z"),
        targets=pd.Series({"AAAUSDT": 0.25, "BBBUSDT": -0.25}),
        prices={"AAAUSDT": 10.0, "BBBUSDT": 10.0},
    )

    result = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-01T11:00:00Z"),
        targets=pd.Series({"BBBUSDT": 0.0}),
        prices={"AAAUSDT": 10.0, "BBBUSDT": 10.0},
        full_rebalance=False,
    )

    assert [(order.symbol, order.side, order.quantity) for order in result.orders] == [
        ("BBBUSDT", "buy", 24.0),
    ]
    assert executor.current_quantities.to_dict() == {"AAAUSDT": 24.0}


def test_validation_backtest_sizes_from_current_completed_equity() -> None:
    module = load_validation_module()
    index = pd.to_datetime(
        [
            "2026-01-01T00:00:00Z",
            "2026-01-01T01:00:00Z",
            "2026-01-02T00:00:00Z",
            "2026-01-02T01:00:00Z",
        ]
    )
    close = pd.DataFrame({"AAAUSDT": [10.0, 10.0, 10.0, 10.0]}, index=index)
    quote_volume = pd.DataFrame(1_000.0, index=index, columns=close.columns)
    funding = pd.DataFrame(0.0, index=index, columns=close.columns)
    membership = pd.DataFrame()

    class Runner:
        portfolio_model = SimpleNamespace(
            rebalance_timezone="UTC",
            rebalance_anchor_hour=1,
            rebalance_frequency_hours=24,
        )

        def run(self, close, quote_volume, funding, membership):
            weights = pd.DataFrame(0.0, index=close.index, columns=close.columns)
            weights.loc[pd.Timestamp("2026-01-01T01:00:00Z") :, "AAAUSDT"] = 0.5
            equity_curve = pd.DataFrame(
                {"equity": [1.0, 1.0, 1.0, 2.0]},
                index=close.index,
            )
            return SimpleNamespace(weights=weights, equity_curve=equity_curve)

    result = module.run_validation_backtest(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=membership,
        runner=Runner(),
        initial_equity=1_000.0,
    )

    orders = module.validation_orders_frame(result.executions)

    assert orders[["timestamp_utc", "symbol", "side", "quantity", "target_quantity"]].to_dict(
        orient="records"
    ) == [
        {
            "timestamp_utc": "2026-01-01T01:00:00+00:00",
            "symbol": "AAAUSDT",
            "side": "buy",
            "quantity": 49.0,
            "target_quantity": 49.0,
        },
        {
            "timestamp_utc": "2026-01-02T01:00:00+00:00",
            "symbol": "AAAUSDT",
            "side": "buy",
            "quantity": 50.0,
            "target_quantity": 99.0,
        },
    ]


def test_validation_backtest_executes_intraday_risk_reduction_as_partial_target() -> None:
    module = load_validation_module()
    index = pd.to_datetime(
        [
            "2026-01-01T00:00:00Z",
            "2026-01-01T01:00:00Z",
            "2026-01-01T10:00:00Z",
            "2026-01-01T11:00:00Z",
            "2026-01-01T12:00:00Z",
        ]
    )
    close = pd.DataFrame(
        {
            "AAAUSDT": [10.0, 10.0, 10.0, 10.0, 10.0],
            "BBBUSDT": [10.0, 10.0, 10.0, 10.0, 10.0],
        },
        index=index,
    )
    quote_volume = pd.DataFrame(1_000.0, index=index, columns=close.columns)
    funding = pd.DataFrame(0.0, index=index, columns=close.columns)
    membership = pd.DataFrame()

    class Runner:
        portfolio_model = SimpleNamespace(
            rebalance_timezone="UTC",
            rebalance_anchor_hour=1,
            rebalance_frequency_hours=24,
        )

        def run(self, close, quote_volume, funding, membership):
            weights = pd.DataFrame(0.0, index=close.index, columns=close.columns)
            weights.loc[pd.Timestamp("2026-01-01T01:00:00Z") :, "AAAUSDT"] = 0.25
            weights.loc[pd.Timestamp("2026-01-01T01:00:00Z") :, "BBBUSDT"] = -0.25
            weights.loc[pd.Timestamp("2026-01-01T11:00:00Z") :, "BBBUSDT"] = 0.0
            weights.loc[pd.Timestamp("2026-01-01T12:00:00Z") :, "BBBUSDT"] = -0.25
            return SimpleNamespace(weights=weights, equity_curve=pd.DataFrame())

    result = module.run_validation_backtest(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=membership,
        runner=Runner(),
        initial_equity=1_000.0,
    )

    orders = module.validation_orders_frame(result.executions)

    assert orders[["timestamp_utc", "symbol", "side", "quantity"]].to_dict(orient="records") == [
        {
            "timestamp_utc": "2026-01-01T01:00:00+00:00",
            "symbol": "AAAUSDT",
            "side": "buy",
            "quantity": 24.0,
        },
        {
            "timestamp_utc": "2026-01-01T01:00:00+00:00",
            "symbol": "BBBUSDT",
            "side": "sell",
            "quantity": 24.0,
        },
        {
            "timestamp_utc": "2026-01-01T11:00:00+00:00",
            "symbol": "BBBUSDT",
            "side": "buy",
            "quantity": 24.0,
        },
    ]


def test_v126_nautilus_flow_requests_base_tradeable_history_not_membership_only() -> None:
    module = load_validation_module()
    daily_module = load_daily_volume_module()
    decision_time = pd.Timestamp("2026-01-03T01:00:00Z")
    symbols = ["AAAUSDT", "OUTUSDT"]
    membership = pd.DataFrame(
        [
            {
                "symbol": "AAAUSDT",
                "effective_start": "2026-01-01T00:00:00Z",
                "effective_end": "2026-07-01T00:00:00Z",
                "eligible": True,
            }
        ]
    )

    class SpyHistorySource:
        def __init__(self) -> None:
            self.calls: list[list[str]] = []

        def history(self, symbols: list[str], start: pd.Timestamp, end: pd.Timestamp) -> object:
            self.calls.append(symbols)
            index = pd.date_range(start, end - pd.Timedelta(hours=1), freq="h")
            return daily_module.MarketHistoryFrame(
                close=pd.DataFrame(1.0, index=index, columns=symbols),
                quote_volume=pd.DataFrame(1.0, index=index, columns=symbols),
            )

    source = SpyHistorySource()
    flow = module.V126NautilusFlow(
        expected_symbols=symbols,
        runner=build_fast_v126_runner(),
        membership=membership,
        history_source=source,
        history_lookback_hours=2,
    )

    flow.on_bar_batch(
        [
            module.BarSnapshot(symbol="AAAUSDT", signal_time_utc=decision_time, close=1.0),
            module.BarSnapshot(symbol="OUTUSDT", signal_time_utc=decision_time, close=1.0),
        ]
    )

    assert source.calls == [symbols]


def test_v126_flow_skips_runner_until_required_history_is_available() -> None:
    module = load_validation_module()
    daily_module = load_daily_volume_module()
    data = synthetic_market_data()
    runner = build_fast_v126_runner()
    decision_time = pd.Timestamp("2026-01-03T01:00:00Z")
    symbols = data.close.columns.tolist()

    class ShortHistorySource:
        def history(self, symbols: list[str], start: pd.Timestamp, end: pd.Timestamp) -> object:
            index = pd.date_range(decision_time - pd.Timedelta(hours=2), periods=2, freq="h")
            return daily_module.MarketHistoryFrame(
                close=pd.DataFrame(1.0, index=index, columns=symbols),
                quote_volume=pd.DataFrame(1.0, index=index, columns=symbols),
            )

    flow = module.V126NautilusFlow(
        expected_symbols=symbols,
        runner=runner,
        membership=data.membership,
        history_source=ShortHistorySource(),
        history_lookback_hours=80,
    )

    decision = None
    for symbol in symbols:
        decision = flow.on_bar(module.BarSnapshot(symbol, decision_time, 100.0)) or decision

    assert decision is not None
    assert decision.status == "not_ready"
    assert decision.message.startswith("insufficient framework history")


def test_v126_nautilus_flow_uses_framework_history_without_storing_market_state() -> None:
    module = load_validation_module()
    daily_module = load_daily_volume_module()
    data = synthetic_market_data()
    runner = build_fast_v126_runner()
    decision_time = pd.Timestamp("2026-01-03T01:00:00Z")
    symbols = data.close.columns.tolist()

    class SpyHistorySource:
        def __init__(self) -> None:
            self.calls: list[tuple[list[str], pd.Timestamp, pd.Timestamp]] = []
            self.last_history: object | None = None

        def history(
            self,
            symbols: list[str],
            start: pd.Timestamp,
            end: pd.Timestamp,
        ) -> object:
            self.calls.append((symbols, start, end))
            mask = (data.close.index >= start) & (data.close.index < end)
            self.last_history = daily_module.MarketHistoryFrame(
                close=data.close.loc[mask, symbols],
                quote_volume=data.quote_volume.loc[mask, symbols],
            )
            return self.last_history

    source = SpyHistorySource()
    flow = module.V126NautilusFlow(
        expected_symbols=symbols,
        runner=runner,
        membership=data.membership,
        history_source=source,
        history_lookback_hours=48,
    )
    bars = [
        module.BarSnapshot(
            symbol=symbol,
            signal_time_utc=decision_time,
            close=float(data.close.loc[decision_time, symbol]),
            quote_volume=float(data.quote_volume.loc[decision_time, symbol]),
            funding_rate=float(data.funding.loc[decision_time, symbol]),
        )
        for symbol in symbols
    ]

    decision = flow.on_bar_batch(bars)

    assert decision is not None
    assert decision.status == "ready"
    assert decision.algorithm_time_utc == decision_time
    assert decision.signal_time_utc == decision_time - pd.Timedelta(hours=1)
    assert source.calls == [
        (
            symbols,
            decision_time - pd.Timedelta(hours=48),
            decision_time + pd.Timedelta(hours=1),
        )
    ]
    assert not hasattr(flow, "market_state")
    assert not hasattr(flow, "bridge")
    expected_history = source.last_history
    assert expected_history is not None
    expected = V126AsOfDecisionEngine(
        runner=runner,
        membership=data.membership,
    ).targets_at(
        close=expected_history.close,
        quote_volume=expected_history.quote_volume,
        funding=pd.DataFrame(
            0.0,
            index=expected_history.close.index,
            columns=expected_history.close.columns,
        ),
        algorithm_time=decision_time,
    )
    pd.testing.assert_series_equal(decision.targets, expected)


def test_nautilus_cache_history_source_reads_bars_from_framework_cache() -> None:
    module = load_validation_module()
    daily_module = load_daily_volume_module()

    class Value:
        def __init__(self, value: float) -> None:
            self.value = value

        def as_double(self) -> float:
            return self.value

    class FakeCache:
        def __init__(self, bars: list[object]) -> None:
            self.bars_calls: list[object] = []
            self._bars = bars

        def bars(self, bar_type: object) -> list[object]:
            self.bars_calls.append(bar_type)
            return self._bars

    bar_type = type("BarType", (), {"instrument_id": "BTCUSDT-PERP.BINANCE"})()
    bars = [
        type(
            "Bar",
            (),
            {
                "bar_type": bar_type,
                "ts_event": pd.Timestamp("2026-01-01T00:00:00Z").value,
                "close": Value(100.0),
                "volume": Value(1_000.0),
            },
        )(),
        type(
            "Bar",
            (),
            {
                "bar_type": bar_type,
                "ts_event": pd.Timestamp("2026-01-02T00:00:00Z").value,
                "close": Value(101.0),
                "volume": Value(2_000.0),
            },
        )(),
    ]
    cache = FakeCache(bars)
    source = module.NautilusCacheHistorySource(cache=cache, bar_types=[bar_type])

    history = source.history(
        symbols=["BTCUSDT"],
        start=pd.Timestamp("2026-01-01T12:00:00Z"),
        end=pd.Timestamp("2026-01-02T12:00:00Z"),
    )

    assert isinstance(history, daily_module.MarketHistoryFrame)
    assert cache.bars_calls == [bar_type]
    assert history.quote_volume.index.tolist() == [pd.Timestamp("2026-01-02T00:00:00Z")]
    assert history.quote_volume.loc[pd.Timestamp("2026-01-02T00:00:00Z"), "BTCUSDT"] == 2_000.0


def test_nautilus_cache_history_source_reads_daily_quote_volume_from_daily_bars() -> None:
    module = load_validation_module()

    class Value:
        def __init__(self, value: float) -> None:
            self.value = value

        def as_double(self) -> float:
            return self.value

    class FakeCache:
        def __init__(self, bars_by_type: dict[object, list[object]]) -> None:
            self.bars_calls: list[object] = []
            self._bars_by_type = bars_by_type

        def bars(self, bar_type: object) -> list[object]:
            self.bars_calls.append(bar_type)
            return self._bars_by_type.get(bar_type, [])

    hourly_bar_type = type("BarType", (), {"instrument_id": "BTCUSDT-PERP.BINANCE"})()
    daily_bar_type = type("BarType", (), {"instrument_id": "BTCUSDT-PERP.BINANCE"})()
    hourly_bar = type(
        "Bar",
        (),
        {
            "bar_type": hourly_bar_type,
            "ts_event": pd.Timestamp("2026-01-02T01:00:00Z").value,
            "close": Value(101.0),
            "volume": Value(1_000.0),
        },
    )()
    daily_bars = [
        type(
            "Bar",
            (),
            {
                "bar_type": daily_bar_type,
                "ts_event": pd.Timestamp("2026-01-01T00:00:00Z").value,
                "close": Value(100.0),
                "volume": Value(24_000.0),
            },
        )(),
        type(
            "Bar",
            (),
            {
                "bar_type": daily_bar_type,
                "ts_event": pd.Timestamp("2026-01-02T00:00:00Z").value,
                "close": Value(101.0),
                "volume": Value(48_000.0),
            },
        )(),
    ]
    cache = FakeCache(
        {
            hourly_bar_type: [hourly_bar],
            daily_bar_type: daily_bars,
        }
    )
    source = module.NautilusCacheHistorySource(
        cache=cache,
        bar_types=[hourly_bar_type],
        daily_bar_types=[daily_bar_type],
    )

    history = source.history(
        symbols=["BTCUSDT"],
        start=pd.Timestamp("2026-01-01T00:00:00Z"),
        end=pd.Timestamp("2026-01-03T00:00:00Z"),
    )

    assert cache.bars_calls == [hourly_bar_type, daily_bar_type]
    assert history.quote_volume.loc[pd.Timestamp("2026-01-02T01:00:00Z"), "BTCUSDT"] == 1_000.0
    assert history.daily_quote_volume is not None
    assert history.daily_quote_volume.index.tolist() == [
        pd.Timestamp("2026-01-01T00:00:00Z"),
        pd.Timestamp("2026-01-02T00:00:00Z"),
    ]
    assert history.daily_quote_volume.loc[pd.Timestamp("2026-01-02T00:00:00Z"), "BTCUSDT"] == 48_000.0


def test_nautilus_cache_history_source_limits_bars_per_symbol() -> None:
    module = load_validation_module()

    class Value:
        def __init__(self, value: float) -> None:
            self.value = value

        def as_double(self) -> float:
            return self.value

    class FakeCache:
        def __init__(self, bars: list[object]) -> None:
            self._bars = bars

        def bars(self, bar_type: object) -> list[object]:
            return self._bars

    bar_type = type("BarType", (), {"instrument_id": "BTCUSDT-PERP.BINANCE"})()
    bars = [
        type(
            "Bar",
            (),
            {
                "bar_type": bar_type,
                "ts_event": pd.Timestamp(f"2026-01-0{day}T00:00:00Z").value,
                "close": Value(100.0 + day),
                "volume": Value(1_000.0 + day),
            },
        )()
        for day in [1, 2, 3]
    ]
    source = module.NautilusCacheHistorySource(
        cache=FakeCache(bars),
        bar_types=[bar_type],
        max_bars_per_symbol=1,
    )

    history = source.history(
        symbols=["BTCUSDT"],
        start=pd.Timestamp("2026-01-01T00:00:00Z"),
        end=pd.Timestamp("2026-01-04T00:00:00Z"),
    )

    assert history.close.index.tolist() == [pd.Timestamp("2026-01-03T00:00:00Z")]
    assert history.close.loc[pd.Timestamp("2026-01-03T00:00:00Z"), "BTCUSDT"] == 103.0


def test_nautilus_cache_history_source_uses_latest_bars_when_cache_is_descending() -> None:
    module = load_validation_module()

    class Value:
        def __init__(self, value: float) -> None:
            self.value = value

        def as_double(self) -> float:
            return self.value

    class FakeCache:
        def __init__(self, bars: list[object]) -> None:
            self._bars = bars

        def bars(self, bar_type: object) -> list[object]:
            return self._bars

    bar_type = type("BarType", (), {"instrument_id": "BTCUSDT-PERP.BINANCE"})()
    ascending_bars = [
        type(
            "Bar",
            (),
            {
                "bar_type": bar_type,
                "ts_event": pd.Timestamp(f"2026-01-0{day}T00:00:00Z").value,
                "close": Value(100.0 + day),
                "volume": Value(1_000.0 + day),
            },
        )()
        for day in [1, 2, 3]
    ]
    descending_bars = list(reversed(ascending_bars))
    source = module.NautilusCacheHistorySource(
        cache=FakeCache(descending_bars),
        bar_types=[bar_type],
        max_bars_per_symbol=2,
    )

    history = source.history(
        symbols=["BTCUSDT"],
        start=pd.Timestamp("2026-01-01T00:00:00Z"),
        end=pd.Timestamp("2026-01-04T00:00:00Z"),
    )

    assert history.close.index.tolist() == [
        pd.Timestamp("2026-01-02T00:00:00Z"),
        pd.Timestamp("2026-01-03T00:00:00Z"),
    ]
    assert history.close.loc[pd.Timestamp("2026-01-03T00:00:00Z"), "BTCUSDT"] == 103.0


def test_nautilus_cache_history_source_uses_latest_daily_bars_when_cache_is_descending() -> None:
    module = load_validation_module()

    class Value:
        def __init__(self, value: float) -> None:
            self.value = value

        def as_double(self) -> float:
            return self.value

    class FakeCache:
        def __init__(self, bars_by_type: dict[object, list[object]]) -> None:
            self._bars_by_type = bars_by_type

        def bars(self, bar_type: object) -> list[object]:
            return self._bars_by_type.get(bar_type, [])

    hourly_bar_type = type("BarType", (), {"instrument_id": "BTCUSDT-PERP.BINANCE"})()
    daily_bar_type = type("BarType", (), {"instrument_id": "BTCUSDT-PERP.BINANCE"})()
    hourly_bar = type(
        "Bar",
        (),
        {
            "bar_type": hourly_bar_type,
            "ts_event": pd.Timestamp("2026-01-03T01:00:00Z").value,
            "close": Value(103.0),
            "volume": Value(1_003.0),
        },
    )()
    daily_bars_ascending = [
        type(
            "Bar",
            (),
            {
                "bar_type": daily_bar_type,
                "ts_event": pd.Timestamp(f"2026-01-0{day}T00:00:00Z").value,
                "close": Value(100.0 + day),
                "volume": Value(10_000.0 + day),
            },
        )()
        for day in [1, 2, 3]
    ]
    source = module.NautilusCacheHistorySource(
        cache=FakeCache(
            {
                hourly_bar_type: [hourly_bar],
                daily_bar_type: list(reversed(daily_bars_ascending)),
            }
        ),
        bar_types=[hourly_bar_type],
        daily_bar_types=[daily_bar_type],
        max_daily_bars_per_symbol=2,
    )

    history = source.history(
        symbols=["BTCUSDT"],
        start=pd.Timestamp("2026-01-01T00:00:00Z"),
        end=pd.Timestamp("2026-01-04T00:00:00Z"),
    )

    assert history.daily_quote_volume is not None
    assert history.daily_quote_volume.index.tolist() == [
        pd.Timestamp("2026-01-02T00:00:00Z"),
        pd.Timestamp("2026-01-03T00:00:00Z"),
    ]
    assert history.daily_quote_volume.loc[pd.Timestamp("2026-01-03T00:00:00Z"), "BTCUSDT"] == 10_003.0


def test_nautilus_daily_top_volume_backtest_node_writes_top5_report(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")

    symbols = [f"S{i:03d}USDT" for i in range(6)]
    index = pd.date_range("2025-12-31T16:00:00Z", periods=80, freq="h")
    close = pd.DataFrame(1.0, index=index, columns=symbols)
    quote_volume = pd.DataFrame(
        {
            "S000USDT": 10.0,
            "S001USDT": 60.0,
            "S002USDT": 50.0,
            "S003USDT": 40.0,
            "S004USDT": 30.0,
            "S005USDT": 20.0,
        },
        index=index,
    )
    catalog_path = tmp_path / "catalog"
    membership_file = tmp_path / "membership.csv"
    pd.DataFrame(
        [
            {
                "TopN": 6,
                "symbol": symbol,
                "effective_start": index[0],
                "effective_end": index[-1] + pd.Timedelta(hours=1),
                "eligible": True,
            }
            for symbol in symbols
        ]
    ).to_csv(membership_file, index=False)
    module.write_bars_to_nautilus_catalog(
        catalog_path=catalog_path,
        close=close,
        quote_volume=quote_volume,
        price_precision=4,
        volume_precision=3,
    )
    module.write_instruments_to_nautilus_catalog(
        catalog_path=catalog_path,
        instruments=[module.create_binance_usdt_perpetual_instrument(symbol) for symbol in symbols],
    )
    report_dir = tmp_path / "top-volume-report"
    execution_audit_dir = tmp_path / "execution-audit"
    bar_types = [f"{symbol}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL" for symbol in symbols]
    config = module.build_daily_top_volume_backtest_run_config(
        catalog_path=str(catalog_path.resolve()),
        expected_symbols=symbols,
        bar_types=bar_types,
        membership_file=str(membership_file),
        start=index[0].isoformat(),
        end=(index[-1] + pd.Timedelta(hours=1)).isoformat(),
        selection_report_dir=str(report_dir),
        top_n=5,
        rebalance_timezone="Asia/Shanghai",
        rebalance_anchor_hour=9,
        oms_type="HEDGING",
        execution_audit_dir=str(execution_audit_dir),
    )

    results = module.run_nautilus_backtest_node([config])

    assert len(results) == 1
    exported = pd.read_csv(report_dir / "daily-top-volume-selections.csv")
    latest = exported[exported["selection_time_utc"] == exported["selection_time_utc"].max()]
    assert latest["symbol"].tolist() == ["S001USDT", "S002USDT", "S003USDT", "S004USDT", "S005USDT"]
    orders = pd.read_csv(report_dir / "daily-top-volume-orders.csv")
    first_rebalance_orders = orders[orders["timestamp_utc"] == orders["timestamp_utc"].min()]
    assert first_rebalance_orders["side"].tolist() == ["buy", "buy", "buy", "buy", "buy"]
    assert first_rebalance_orders["symbol"].tolist() == [
        "S001USDT",
        "S002USDT",
        "S003USDT",
        "S004USDT",
        "S005USDT",
    ]
    assert first_rebalance_orders["target_weight"].tolist() == [0.2, 0.2, 0.2, 0.2, 0.2]
    order_events = pd.read_csv(execution_audit_dir / "order_events.csv")
    position_events = pd.read_csv(execution_audit_dir / "position_events.csv")
    assert "OrderFilled" in set(order_events["event_type"])
    assert "PositionOpened" in set(position_events["event_type"])


def test_write_nautilus_framework_reports_exports_official_result_files(tmp_path) -> None:
    module = load_validation_module()

    class FakeResult:
        run_config_id = "run-001"
        run_id = "bt-001"
        elapsed_time = 1.25
        iterations = 7
        total_events = 20
        total_orders = 2
        total_positions = 1
        summary = {"Total Orders": "2", "Total Positions": "1"}
        stats_returns = {"Sharpe Ratio": 1.5, "Max Drawdown": -0.03}
        stats_pnls = {"USDT": {"PnL": 42.0, "Return": 0.021}}

    class FakeTrader:
        def __init__(self) -> None:
            self.account_report_venue = None

        def generate_orders_report(self) -> pd.DataFrame:
            return pd.DataFrame([{"client_order_id": "O-1", "instrument_id": "BTCUSDT-PERP.BINANCE"}])

        def generate_order_fills_report(self) -> pd.DataFrame:
            return pd.DataFrame([{"client_order_id": "O-1", "filled_qty": 2.0}])

        def generate_fills_report(self) -> pd.DataFrame:
            return pd.DataFrame([{"client_order_id": "O-1", "last_qty": 2.0}])

        def generate_positions_report(self) -> pd.DataFrame:
            return pd.DataFrame([{"position_id": "P-1", "instrument_id": "BTCUSDT-PERP.BINANCE"}])

        def generate_account_report(self, venue=None, account_id=None) -> pd.DataFrame:
            self.account_report_venue = venue
            return pd.DataFrame([{"currency": "USDT", "total": 2042.0}])

    class FakeEngine:
        def __init__(self) -> None:
            self.trader = FakeTrader()

    report_dir = tmp_path / "framework"
    outputs = module.write_nautilus_framework_reports(
        results=[FakeResult()],
        engines=[FakeEngine()],
        output_dir=report_dir,
        include_tearsheet=False,
    )

    assert outputs["backtest_summary"] == report_dir / "backtest-summary.csv"
    assert outputs["stats_returns"] == report_dir / "stats-returns.csv"
    assert outputs["stats_pnls"] == report_dir / "stats-pnls.csv"
    assert outputs["orders"] == report_dir / "orders.csv"
    assert outputs["order_fills"] == report_dir / "order-fills.csv"
    assert outputs["fills"] == report_dir / "fills.csv"
    assert outputs["positions"] == report_dir / "positions.csv"
    assert outputs["account"] == report_dir / "account.csv"

    summary = pd.read_csv(outputs["backtest_summary"])
    returns = pd.read_csv(outputs["stats_returns"])
    pnls = pd.read_csv(outputs["stats_pnls"])
    orders = pd.read_csv(outputs["orders"])
    account = pd.read_csv(outputs["account"])

    assert int(summary.loc[0, "total_orders"]) == 2
    assert set(returns["metric"]) == {"Sharpe Ratio", "Max Drawdown"}
    assert set(pnls["metric"]) == {"PnL", "Return"}
    assert orders.loc[0, "client_order_id"] == "O-1"
    assert account.loc[0, "currency"] == "USDT"


def test_daily_top_volume_backtest_config_passes_native_execution_flags(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")

    config = module.build_daily_top_volume_backtest_run_config(
        catalog_path=str((tmp_path / "catalog").resolve()),
        expected_symbols=["BTCUSDT"],
        bar_types=["BTCUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"],
        membership_file=str(tmp_path / "membership.csv"),
        start="2026-01-01T00:00:00Z",
        end="2026-01-02T00:00:00Z",
        selection_report_dir=str(tmp_path / "report"),
    )

    strategy_config = config.engine.strategies[0]
    assert strategy_config.config["execution_mode"] == "native"
    assert strategy_config.config["submit_native_orders"] is True


def test_simulated_executor_generates_orders_and_updates_target_weights() -> None:
    module = load_validation_module()
    executor = module.SimulatedTargetExecutor(initial_equity=2_000.0)
    timestamp = pd.Timestamp("2026-01-15T01:00:00Z")
    targets = pd.Series({"BTCUSDT": 0.10, "ETHUSDT": -0.20})

    result = executor.reconcile_and_submit(
        timestamp=timestamp,
        targets=targets,
        prices={"BTCUSDT": 100.0, "ETHUSDT": 10.0},
    )
    unchanged = executor.reconcile_and_submit(
        timestamp=timestamp + pd.Timedelta(hours=1),
        targets=targets,
        prices={"BTCUSDT": 110.0, "ETHUSDT": 9.0},
    )

    assert [order.symbol for order in result.orders] == ["BTCUSDT", "ETHUSDT"]
    assert [order.side for order in result.orders] == ["buy", "sell"]
    assert result.orders[0].quantity == 2.0
    assert result.orders[1].quantity == 40.0
    assert result.target_weights.to_dict() == {"BTCUSDT": 0.10, "ETHUSDT": -0.20}
    assert unchanged.orders == []


def test_simulated_executor_skips_targets_without_prices() -> None:
    module = load_validation_module()
    executor = module.SimulatedTargetExecutor(initial_equity=2_000.0)

    result = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-15T01:00:00Z"),
        targets=pd.Series({"BTCUSDT": 0.10, "MISSINGUSDT": -0.10}),
        prices={"BTCUSDT": 100.0},
    )

    assert [order.symbol for order in result.orders] == ["BTCUSDT"]
    assert result.target_weights.to_dict() == {"BTCUSDT": 0.10}
    assert executor.current_weights.to_dict() == {"BTCUSDT": 0.10}


def test_nautilus_native_executor_builds_market_orders_without_submission_by_default() -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.model.enums import OrderSide
    from nautilus_trader.test_kit.providers import TestInstrumentProvider

    class FakeOrderFactory:
        def __init__(self) -> None:
            self.requests = []

        def market(self, *, instrument_id, order_side, quantity):
            order = {
                "instrument_id": instrument_id,
                "order_side": order_side,
                "quantity": quantity,
            }
            self.requests.append(order)
            return order

    submitted = []
    factory = FakeOrderFactory()
    instrument = TestInstrumentProvider.btcusdt_perp_binance()
    executor = module.NautilusTargetExecutor(
        initial_equity=2_000.0,
        instruments_by_symbol={"BTCUSDT": instrument},
        order_factory=factory,
        submit_order=lambda order, position_id=None: submitted.append((order, position_id)),
    )

    result = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-15T01:00:00Z"),
        targets=pd.Series({"BTCUSDT": 0.10}),
        prices={"BTCUSDT": 100.0},
    )

    assert submitted == []
    assert [order.side for order in result.orders] == ["buy"]
    assert result.orders[0].quantity == 2.0
    assert len(result.submissions) == 1
    assert factory.requests[0]["instrument_id"] == instrument.id
    assert factory.requests[0]["order_side"] == OrderSide.BUY
    assert str(factory.requests[0]["quantity"]) == "2.000"
    assert str(result.submissions[0].position_id) == "BTCUSDT-PERP.BINANCE-LONG"


def test_nautilus_native_executor_submits_only_when_explicitly_enabled() -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.model.enums import OrderSide
    from nautilus_trader.test_kit.providers import TestInstrumentProvider

    class FakeOrderFactory:
        def market(self, *, instrument_id, order_side, quantity):
            return {
                "instrument_id": instrument_id,
                "order_side": order_side,
                "quantity": quantity,
            }

    submitted = []
    instrument = TestInstrumentProvider.ethusdt_perp_binance()
    executor = module.NautilusTargetExecutor(
        initial_equity=2_000.0,
        instruments_by_symbol={"ETHUSDT": instrument},
        order_factory=FakeOrderFactory(),
        submit_order=lambda order, position_id=None: submitted.append((order, position_id)),
        submit_native_orders=True,
    )

    result = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-15T01:00:00Z"),
        targets=pd.Series({"ETHUSDT": -0.20}),
        prices={"ETHUSDT": 10.0},
    )

    assert len(submitted) == 1
    assert submitted[0][0]["order_side"] == OrderSide.SELL
    assert str(submitted[0][1]) == "ETHUSDT-PERP.BINANCE-SHORT"
    assert result.orders[0].side == "sell"
    assert result.orders[0].quantity == 40.0


def test_current_weights_from_nautilus_positions_uses_open_cache_positions() -> None:
    module = load_validation_module()

    class FakePosition:
        def __init__(self, signed_qty: float) -> None:
            self.signed_qty = signed_qty

    class FakeCache:
        def __init__(self) -> None:
            self.calls = []

        def positions_open(self, *, instrument_id, strategy_id):
            self.calls.append((instrument_id, strategy_id))
            return {
                "BTCUSDT-PERP.BINANCE": [FakePosition(2.0)],
                "ETHUSDT-PERP.BINANCE": [FakePosition(-5.0), FakePosition(-15.0)],
            }.get(instrument_id, [])

    cache = FakeCache()

    weights = module.current_weights_from_nautilus_positions(
        cache=cache,
        instrument_ids_by_symbol={
            "BTCUSDT": "BTCUSDT-PERP.BINANCE",
            "ETHUSDT": "ETHUSDT-PERP.BINANCE",
        },
        strategy_id="strategy-001",
        prices={"BTCUSDT": 100.0, "ETHUSDT": 10.0},
        equity=2_000.0,
    )

    assert cache.calls == [
        ("BTCUSDT-PERP.BINANCE", "strategy-001"),
        ("ETHUSDT-PERP.BINANCE", "strategy-001"),
    ]
    assert weights.to_dict() == {"BTCUSDT": 0.10, "ETHUSDT": -0.10}


def test_current_weights_from_nautilus_positions_allows_missing_prices_for_flat_symbols() -> None:
    module = load_validation_module()

    class FakePosition:
        def __init__(self, signed_qty: float) -> None:
            self.signed_qty = signed_qty

    class FakeCache:
        def positions_open(self, *, instrument_id, strategy_id):
            if instrument_id == "BTCUSDT-PERP.BINANCE":
                return [FakePosition(2.0)]
            return []

    weights = module.current_weights_from_nautilus_positions(
        cache=FakeCache(),
        instrument_ids_by_symbol={
            "BTCUSDT": "BTCUSDT-PERP.BINANCE",
            "ETHUSDT": "ETHUSDT-PERP.BINANCE",
        },
        strategy_id="strategy-001",
        prices={"BTCUSDT": 100.0},
        equity=2_000.0,
    )

    assert weights.to_dict() == {"BTCUSDT": 0.10, "ETHUSDT": 0.0}


def test_nautilus_native_executor_uses_position_weight_provider_for_deltas() -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.test_kit.providers import TestInstrumentProvider

    class FakeOrderFactory:
        def market(self, *, instrument_id, order_side, quantity):
            return {
                "instrument_id": instrument_id,
                "order_side": order_side,
                "quantity": quantity,
            }

    instrument = TestInstrumentProvider.btcusdt_perp_binance()
    executor = module.NautilusTargetExecutor(
        initial_equity=2_000.0,
        instruments_by_symbol={"BTCUSDT": instrument},
        order_factory=FakeOrderFactory(),
        submit_order=lambda order, position_id=None: None,
        current_weights_provider=lambda prices: pd.Series({"BTCUSDT": 0.04}),
    )

    result = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-15T01:00:00Z"),
        targets=pd.Series({"BTCUSDT": 0.10}),
        prices={"BTCUSDT": 100.0},
    )

    assert len(result.orders) == 1
    assert result.orders[0].quantity == pytest.approx(1.2)
    assert result.orders[0].previous_weight == 0.04


def test_nautilus_native_executor_reduces_existing_long_with_long_position_id() -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.model.enums import OrderSide
    from nautilus_trader.test_kit.providers import TestInstrumentProvider

    class FakeOrderFactory:
        def market(self, *, instrument_id, order_side, quantity):
            return {
                "instrument_id": instrument_id,
                "order_side": order_side,
                "quantity": quantity,
            }

    submitted = []
    instrument = TestInstrumentProvider.btcusdt_perp_binance()
    executor = module.NautilusTargetExecutor(
        initial_equity=2_000.0,
        instruments_by_symbol={"BTCUSDT": instrument},
        order_factory=FakeOrderFactory(),
        submit_order=lambda order, position_id=None: submitted.append((order, position_id)),
        submit_native_orders=True,
        current_weights_provider=lambda prices: pd.Series({"BTCUSDT": 0.20}),
    )

    result = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-15T01:00:00Z"),
        targets=pd.Series({"BTCUSDT": 0.10}),
        prices={"BTCUSDT": 100.0},
    )

    assert len(submitted) == 1
    assert submitted[0][0]["order_side"] == OrderSide.SELL
    assert str(submitted[0][1]) == "BTCUSDT-PERP.BINANCE-LONG"
    assert result.orders[0].side == "sell"
    assert result.orders[0].quantity == pytest.approx(2.0)


def test_nautilus_native_executor_skips_quantity_rounded_to_zero() -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.test_kit.providers import TestInstrumentProvider

    class FakeOrderFactory:
        def market(self, *, instrument_id, order_side, quantity):
            return {
                "instrument_id": instrument_id,
                "order_side": order_side,
                "quantity": quantity,
            }

    instrument = TestInstrumentProvider.btcusdt_perp_binance()
    submitted = []
    executor = module.NautilusTargetExecutor(
        initial_equity=2_000.0,
        instruments_by_symbol={"BTCUSDT": instrument},
        order_factory=FakeOrderFactory(),
        submit_order=lambda order, position_id=None: submitted.append((order, position_id)),
        submit_native_orders=True,
        current_weights_provider=lambda prices: pd.Series({"BTCUSDT": 0.10}),
    )

    result = executor.reconcile_and_submit(
        timestamp=pd.Timestamp("2026-01-15T01:00:00Z"),
        targets=pd.Series({"BTCUSDT": 0.100025}),
        prices={"BTCUSDT": 100.0},
    )

    assert submitted == []
    assert result.orders == []
    assert result.submissions == []


def test_validation_backtest_replays_bars_generates_targets_and_simulated_orders() -> None:
    module = load_validation_module()
    data = synthetic_market_data()
    decision_time = pd.Timestamp("2026-01-16T01:00:00Z")
    runner = build_v1_26_runner(fee_bps=5.0, market_top_n=80, liquidity_window_days=1)

    result = module.run_validation_backtest(
        close=data.close[data.close.index <= decision_time],
        quote_volume=data.quote_volume[data.quote_volume.index <= decision_time],
        funding=data.funding[data.funding.index <= decision_time],
        membership=data.membership,
        runner=runner,
        initial_equity=2_000.0,
    )

    assert result.mode == "backtest"
    assert result.decisions
    assert result.executions
    assert result.decisions[-1].algorithm_time_utc == decision_time
    assert result.executions[-1].orders
    pd.testing.assert_series_equal(result.executions[-1].target_weights, result.decisions[-1].targets.dropna().sort_index())


def test_live_runtime_gate_requires_explicit_safety_controls() -> None:
    module = load_validation_module()

    sandbox_blocked = module.ValidationRuntimeConfig(
        mode="sandbox",
        symbol_whitelist=["BTCUSDT"],
        max_notional_usdt=25.0,
        api_key_env="BINANCE_SANDBOX_KEY",
        api_secret_env="BINANCE_SANDBOX_SECRET",
    ).evaluate(environment={})
    sandbox_ready = module.ValidationRuntimeConfig(
        mode="sandbox",
        symbol_whitelist=["BTCUSDT"],
        max_notional_usdt=25.0,
        api_key_env="BINANCE_SANDBOX_KEY",
        api_secret_env="BINANCE_SANDBOX_SECRET",
    ).evaluate(
        environment={
            "BINANCE_SANDBOX_KEY": "key",
            "BINANCE_SANDBOX_SECRET": "secret",
        }
    )
    blocked = module.ValidationRuntimeConfig(mode="live").evaluate(environment={})
    ready = module.ValidationRuntimeConfig(
        mode="live",
        allow_live=True,
        symbol_whitelist=["BTCUSDT"],
        max_notional_usdt=25.0,
        api_key_env="BINANCE_API_KEY",
        api_secret_env="BINANCE_API_SECRET",
    ).evaluate(
        environment={
            "BINANCE_API_KEY": "key",
            "BINANCE_API_SECRET": "secret",
        }
    )

    assert sandbox_blocked.is_ready is False
    assert set(sandbox_blocked.reasons) == {
        "sandbox mode missing env BINANCE_SANDBOX_KEY",
        "sandbox mode missing env BINANCE_SANDBOX_SECRET",
    }
    assert sandbox_ready.is_ready is True
    assert sandbox_ready.reasons == []
    assert blocked.is_ready is False
    assert set(blocked.reasons) >= {
        "live mode requires allow_live=True",
        "live mode requires symbol_whitelist",
        "live mode requires max_notional_usdt",
        "live mode requires api_key_env",
        "live mode requires api_secret_env",
    }
    assert ready.is_ready is True
    assert ready.reasons == []


def test_nautilus_bar_snapshot_adapter_reads_real_nautilus_bar() -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.model.data import Bar, BarType

    timestamp = pd.Timestamp("2026-01-15T00:00:00Z")
    bar = Bar.from_raw(
        bar_type=BarType.from_str("BTCUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"),
        open=100_000_000_000,
        high=101_000_000_000,
        low=99_000_000_000,
        close=100_500_000_000,
        price_prec=2,
        volume=1_250_000_000_000_000,
        size_prec=2,
        ts_event=timestamp.value,
        ts_init=timestamp.value,
    )

    snapshot = module.bar_snapshot_from_nautilus_bar(bar)

    assert snapshot.symbol == "BTCUSDT"
    assert snapshot.signal_time_utc == timestamp
    assert snapshot.close == 100.5
    assert snapshot.quote_volume == 1_250_000.0


def test_nautilus_strategy_wrapper_uses_framework_history_flow(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")

    data = synthetic_market_data()
    membership_file = tmp_path / "membership.csv"
    data.membership.to_csv(membership_file, index=False)
    config = module.NautilusMomentumHedgeConfig(
        expected_symbols=data.close.columns.tolist(),
        bar_types=[
            f"{symbol}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"
            for symbol in data.close.columns.tolist()
        ],
        membership_file=str(membership_file),
        initial_equity=2_000.0,
        market_top_n=80,
        liquidity_window_days=1,
        subscribe_on_start=False,
    )
    strategy = module.NautilusMomentumHedgeStrategy(config)

    strategy.on_start()

    assert isinstance(strategy.validation_flow, module.V126NautilusFlow)
    assert isinstance(strategy.validation_flow.history_source, module.NautilusCacheHistorySource)
    assert not hasattr(strategy.validation_flow, "market_state")
    assert not hasattr(strategy.validation_flow, "bridge")


def test_build_nautilus_backtest_run_config_points_to_strategy_and_catalog(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    catalog_path = tmp_path / "catalog"
    membership_file = tmp_path / "membership.csv"
    membership_file.write_text("symbol,effective_start,effective_end,eligible,TopN\nBTCUSDT,2026-01-01,2026-01-02,true,80\n")

    config = module.build_nautilus_backtest_run_config(
        catalog_path=str(catalog_path),
        expected_symbols=["BTCUSDT"],
        bar_types=["BTCUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"],
        membership_file=str(membership_file),
        start="2026-01-01T00:00:00Z",
        end="2026-01-02T00:00:00Z",
        initial_equity=2_000.0,
    )

    assert config.venues[0].name == "BINANCE"
    assert config.data[0].catalog_path == str(catalog_path)
    assert config.data[0].data_cls == module.CryptoPerpetual.fully_qualified_name()
    assert config.data[0].instrument_ids == ["BTCUSDT-PERP.BINANCE"]
    assert config.data[1].catalog_path == str(catalog_path)
    assert config.data[1].data_cls is module.Bar
    assert config.data[1].instrument_ids == ["BTCUSDT-PERP.BINANCE"]
    assert config.data[1].bar_spec == "1-HOUR-LAST"
    assert config.data[2].catalog_path == str(catalog_path)
    assert config.data[2].data_cls is module.Bar
    assert config.data[2].instrument_ids == ["BTCUSDT-PERP.BINANCE"]
    assert config.data[2].bar_spec == "1-DAY-LAST"
    assert config.engine.strategies[0].strategy_path.endswith("NautilusMomentumHedgeStrategy")
    assert config.engine.strategies[0].config["membership_file"] == str(membership_file)
    assert config.engine.strategies[0].config["daily_bar_types"] == [
        "BTCUSDT-PERP.BINANCE-1-DAY-LAST-EXTERNAL"
    ]
    assert config.engine.strategies[0].config["execution_mode"] == "simulated"
    assert config.engine.strategies[0].config["submit_native_orders"] is False


def test_build_nautilus_backtest_run_config_can_select_native_execution_without_submission(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    catalog_path = tmp_path / "catalog"
    membership_file = tmp_path / "membership.csv"
    membership_file.write_text("symbol,effective_start,effective_end,eligible,TopN\nBTCUSDT,2026-01-01,2026-01-02,true,80\n")

    config = module.build_nautilus_backtest_run_config(
        catalog_path=str(catalog_path),
        expected_symbols=["BTCUSDT"],
        bar_types=["BTCUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"],
        membership_file=str(membership_file),
        start="2026-01-01T00:00:00Z",
        end="2026-01-02T00:00:00Z",
        initial_equity=2_000.0,
        execution_mode="native",
        submit_native_orders=False,
        oms_type="HEDGING",
    )

    assert config.engine.strategies[0].config["execution_mode"] == "native"
    assert config.engine.strategies[0].config["submit_native_orders"] is False
    assert config.venues[0].oms_type == "HEDGING"


def test_build_binance_live_node_config_for_sandbox_uses_nautilus_client_configs(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.adapters.binance.common.enums import BinanceAccountType
    from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment
    from nautilus_trader.adapters.binance.config import BinanceDataClientConfig
    from nautilus_trader.adapters.binance.config import BinanceExecClientConfig
    from nautilus_trader.live.config import TradingNodeConfig

    membership_file = tmp_path / "membership.csv"
    membership_file.write_text(
        "symbol,effective_start,effective_end,eligible,TopN\n"
        "BTCUSDT,2026-01-01,2026-01-02,true,80\n",
        encoding="utf-8",
    )

    config = module.build_binance_usdt_futures_live_node_config(
        runtime_mode="sandbox",
        expected_symbols=["btcusdt", "ethusdt"],
        bar_types=[
            "BTCUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL",
            "ETHUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL",
        ],
        membership_file=str(membership_file),
        api_key="public-key-value",
        api_secret="very-secret-value",
        max_notional_usdt=25.0,
        initial_equity=2_000.0,
        fee_bps=5.0,
        market_top_n=40,
        liquidity_window_days=1,
        trader_id="TRADER-TEST",
    )

    assert isinstance(config, TradingNodeConfig)
    assert isinstance(config.data_clients["BINANCE"], BinanceDataClientConfig)
    assert isinstance(config.exec_clients["BINANCE"], BinanceExecClientConfig)
    assert config.data_clients["BINANCE"].environment == BinanceEnvironment.TESTNET
    assert config.exec_clients["BINANCE"].environment == BinanceEnvironment.TESTNET
    assert config.data_clients["BINANCE"].account_type == BinanceAccountType.USDT_FUTURES
    assert config.exec_clients["BINANCE"].account_type == BinanceAccountType.USDT_FUTURES
    assert config.exec_clients["BINANCE"].use_position_ids is True
    assert config.exec_clients["BINANCE"].use_reduce_only is True
    assert config.risk_engine.max_notional_per_order == {
        "BTCUSDT-PERP.BINANCE": 25,
        "ETHUSDT-PERP.BINANCE": 25,
    }
    strategy = config.strategies[0]
    assert strategy.strategy_path.endswith("NautilusMomentumHedgeStrategy")
    assert strategy.config["expected_symbols"] == ["BTCUSDT", "ETHUSDT"]
    assert strategy.config["execution_mode"] == "native"
    assert strategy.config["submit_native_orders"] is True
    assert strategy.config["membership_file"] == str(membership_file)


def test_build_binance_live_trading_node_registers_factories_without_building(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.live.node import TradingNode

    membership_file = tmp_path / "membership.csv"
    membership_file.write_text(
        "symbol,effective_start,effective_end,eligible,TopN\n"
        "BTCUSDT,2026-01-01,2026-01-02,true,80\n",
        encoding="utf-8",
    )
    config = module.build_binance_usdt_futures_live_node_config(
        runtime_mode="sandbox",
        expected_symbols=["BTCUSDT"],
        bar_types=["BTCUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"],
        membership_file=str(membership_file),
        api_key="key",
        api_secret="secret",
        max_notional_usdt=25.0,
        initial_equity=2_000.0,
    )

    node = module.build_binance_usdt_futures_trading_node(config)

    assert isinstance(node, TradingNode)
    assert node.is_built() is False


def test_write_validation_report_exports_decisions_orders_and_summary(tmp_path) -> None:
    module = load_validation_module()
    data = synthetic_market_data()
    decision_time = pd.Timestamp("2026-01-16T01:00:00Z")
    result = module.run_validation_backtest(
        close=data.close[data.close.index <= decision_time],
        quote_volume=data.quote_volume[data.quote_volume.index <= decision_time],
        funding=data.funding[data.funding.index <= decision_time],
        membership=data.membership,
        runner=build_v1_26_runner(fee_bps=5.0, market_top_n=80, liquidity_window_days=1),
        initial_equity=2_000.0,
    )

    outputs = module.write_validation_report(result, tmp_path)

    assert (tmp_path / "validation-summary.csv").exists()
    assert (tmp_path / "validation-decisions.csv").exists()
    assert (tmp_path / "validation-orders.csv").exists()
    assert (tmp_path / "README.md").exists()
    assert set(outputs) == {"summary", "decisions", "orders", "readme"}
    summary = pd.read_csv(tmp_path / "validation-summary.csv")
    assert int(summary.loc[0, "decision_count"]) == len(result.decisions)
    assert int(summary.loc[0, "order_count"]) == sum(len(execution.orders) for execution in result.executions)


def test_write_bars_to_nautilus_catalog_round_trips_bar_data(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog

    index = pd.date_range("2026-01-01T00:00:00Z", periods=2, freq="h")
    close = pd.DataFrame({"BTCUSDT": [100.5, 101.25]}, index=index)
    quote_volume = pd.DataFrame({"BTCUSDT": [1_000_000.0, 1_250_000.0]}, index=index)
    catalog_path = tmp_path / "catalog"

    written = module.write_bars_to_nautilus_catalog(
        catalog_path=catalog_path,
        close=close,
        quote_volume=quote_volume,
        venue="BINANCE",
        price_precision=2,
        volume_precision=2,
    )
    catalog = ParquetDataCatalog(str(catalog_path.resolve()))
    bars = catalog.bars(bar_types=["BTCUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"])

    assert written == 2
    assert len(bars) == 2
    assert bars[0].close.as_double() == 100.5
    assert (
        module.bar_snapshot_from_nautilus_bar(
            bars[1],
            quote_volume_scale=module.NAUTILUS_QUOTE_VOLUME_SCALE,
        ).quote_volume
        == 1_250_000.0
    )


def test_create_binance_usdt_perpetual_instrument_for_synthetic_symbols() -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")

    instrument = module.create_binance_usdt_perpetual_instrument("S000USDT")

    assert str(instrument.id) == "S000USDT-PERP.BINANCE"
    assert str(instrument.raw_symbol) == "S000USDT"
    assert str(instrument.make_qty(1.23456)) == "1.235"


def test_nautilus_backtest_node_smoke_runs_strategy_from_catalog(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.test_kit.providers import TestInstrumentProvider

    index = pd.date_range("2026-01-01T00:00:00Z", periods=30, freq="h")
    close = pd.DataFrame({"BTCUSDT": [100.0 + i for i in range(len(index))]}, index=index)
    quote_volume = pd.DataFrame({"BTCUSDT": [1_000_000.0 for _ in index]}, index=index)
    catalog_path = tmp_path / "catalog"
    membership_file = tmp_path / "membership.csv"
    pd.DataFrame(
        [
            {
                "TopN": 1,
                "symbol": "BTCUSDT",
                "effective_start": index[0],
                "effective_end": index[-1] + pd.Timedelta(hours=1),
                "eligible": True,
            }
        ]
    ).to_csv(membership_file, index=False)

    module.write_bars_to_nautilus_catalog(
        catalog_path=catalog_path,
        close=close,
        quote_volume=quote_volume,
        price_precision=1,
        volume_precision=3,
    )
    module.write_instruments_to_nautilus_catalog(
        catalog_path=catalog_path,
        instruments=[TestInstrumentProvider.btcusdt_perp_binance()],
    )
    validation_report_dir = tmp_path / "validation-report"
    config = module.build_nautilus_backtest_run_config(
        catalog_path=str(catalog_path.resolve()),
        expected_symbols=["BTCUSDT"],
        bar_types=["BTCUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"],
        membership_file=str(membership_file),
        start=index[0].isoformat(),
        end=(index[-1] + pd.Timedelta(hours=1)).isoformat(),
        initial_equity=2_000.0,
        market_top_n=1,
        liquidity_window_days=1,
        validation_report_dir=str(validation_report_dir),
    )

    results = module.run_nautilus_backtest_node([config])

    assert len(results) == 1
    assert results[0].iterations == 30
    decisions = pd.read_csv(validation_report_dir / "validation-decisions.csv")
    orders = pd.read_csv(validation_report_dir / "validation-orders.csv")
    summary = pd.read_csv(validation_report_dir / "validation-summary.csv")
    assert int(summary.loc[0, "decision_count"]) > 0
    assert not decisions.empty
    assert orders.columns.tolist() == [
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
    ]


def test_nautilus_backtest_node_native_execution_submits_orders_and_opens_positions(tmp_path) -> None:
    module = load_validation_module()
    pytest.importorskip("nautilus_trader")

    data = synthetic_market_data()
    symbols = data.close.columns[:40].tolist()
    end = pd.Timestamp("2026-01-16T02:00:00Z")
    close = data.close.loc[data.close.index < end, symbols]
    quote_volume = data.quote_volume.loc[data.quote_volume.index < end, symbols]
    catalog_path = tmp_path / "catalog"
    membership_file = tmp_path / "membership.csv"
    data.membership[data.membership["symbol"].isin(symbols)].assign(TopN=40).to_csv(
        membership_file,
        index=False,
    )

    module.write_bars_to_nautilus_catalog(
        catalog_path=catalog_path,
        close=close,
        quote_volume=quote_volume,
        price_precision=4,
        volume_precision=3,
    )
    daily_close = close.resample("1D").last().dropna(how="all")
    daily_quote_volume = quote_volume.resample("1D").sum(min_count=1).reindex(
        index=daily_close.index,
        columns=daily_close.columns,
        fill_value=0.0,
    )
    module.write_bars_to_nautilus_catalog(
        catalog_path=catalog_path,
        close=daily_close,
        quote_volume=daily_quote_volume,
        bar_spec="1-DAY",
        price_precision=4,
        volume_precision=3,
    )
    module.write_instruments_to_nautilus_catalog(
        catalog_path=catalog_path,
        instruments=[
            module.create_binance_usdt_perpetual_instrument(symbol)
            for symbol in symbols
        ],
    )
    execution_audit_dir = tmp_path / "execution-audit"
    config = module.build_nautilus_backtest_run_config(
        catalog_path=str(catalog_path.resolve()),
        expected_symbols=symbols,
        bar_types=[
            f"{symbol}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"
            for symbol in symbols
        ],
        membership_file=str(membership_file),
        start=close.index[0].isoformat(),
        end=end.isoformat(),
        initial_equity=2_000.0,
        market_top_n=40,
        liquidity_window_days=1,
        execution_mode="native",
        submit_native_orders=True,
        oms_type="HEDGING",
        execution_audit_dir=str(execution_audit_dir),
    )

    results = module.run_nautilus_backtest_node([config])

    assert len(results) == 1
    assert results[0].iterations == (len(close.index) + len(daily_close.index)) * len(symbols)
    order_events = pd.read_csv(execution_audit_dir / "order_events.csv")
    position_events = pd.read_csv(execution_audit_dir / "position_events.csv")
    assert "OrderFilled" in set(order_events["event_type"])
    assert "PositionOpened" in set(position_events["event_type"])
