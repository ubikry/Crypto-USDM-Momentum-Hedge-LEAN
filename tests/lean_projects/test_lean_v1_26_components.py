from __future__ import annotations

import pandas as pd

from lean_projects.crypto_relative_momentum_v1_26.candidates import SplitLiquidityUniverseSelector
from lean_projects.crypto_relative_momentum_v1_26.entry_filter import TrailingVolatilityEntryFilter
from lean_projects.crypto_relative_momentum_v1_26.engine import V126ParityEngine
from lean_projects.crypto_relative_momentum_v1_26.momentum import MomentumRanker
from lean_projects.crypto_relative_momentum_v1_26.profile import get_strategy_profile
from lean_projects.crypto_relative_momentum_v1_26.reporting import ParityReport
from lean_projects.crypto_relative_momentum_v1_26.risk_model import evaluate_hourly_weights
from lean_projects.crypto_relative_momentum_v1_26.risk_model import simulate_short_stop_weights
from lean_projects.crypto_relative_momentum_v1_26.signal_model import build_rolling_average_daily_quote_volume
from lean_projects.crypto_relative_momentum_v1_26.stops import ShortFixedStopModel
from lean_projects.crypto_relative_momentum_v1_26.targets import TargetBuilder
from lean_projects.crypto_relative_momentum_v1_26.time_model import normalize_utc, signal_time_for_rebalance


def test_v1_26_profile_freezes_core_parameters() -> None:
    profile = get_strategy_profile("v1_26")

    assert profile.profile_id == "v1_26"
    assert profile.long_count == 8
    assert profile.short_count == 8
    assert profile.long_gross == 0.5
    assert profile.short_gross == 0.5
    assert profile.candidate_selector_id == "split_liquidity"
    assert profile.stop_model_id == "short_fixed_20pct_1d"


def test_rolling_average_daily_quote_volume_can_use_1d_bars() -> None:
    hourly_index = pd.date_range("2026-01-01T00:00:00Z", periods=96, freq="h")
    hourly_quote_volume = pd.DataFrame({"BTCUSDT": 999.0}, index=hourly_index)
    daily_index = pd.date_range("2026-01-01T00:00:00Z", periods=4, freq="D")
    daily_quote_volume = pd.DataFrame({"BTCUSDT": [100.0, 200.0, 400.0, 800.0]}, index=daily_index)

    result = build_rolling_average_daily_quote_volume(
        quote_volume=hourly_quote_volume,
        window_days=2,
        daily_quote_volume=daily_quote_volume,
    )

    assert pd.isna(result.loc[pd.Timestamp("2026-01-02T23:00:00Z"), "BTCUSDT"])
    assert result.loc[pd.Timestamp("2026-01-03T00:00:00Z"), "BTCUSDT"] == 150.0
    assert result.loc[pd.Timestamp("2026-01-03T12:00:00Z"), "BTCUSDT"] == 150.0
    assert result.loc[pd.Timestamp("2026-01-04T12:00:00Z"), "BTCUSDT"] == 300.0


def test_signal_time_uses_previous_completed_hour_from_shanghai_anchor() -> None:
    scheduled = pd.Timestamp("2026-06-13 09:00:00", tz="Asia/Shanghai")

    assert normalize_utc(scheduled) == pd.Timestamp("2026-06-13 01:00:00", tz="UTC")
    assert signal_time_for_rebalance(scheduled) == pd.Timestamp("2026-06-13 00:00:00", tz="UTC")


def test_split_liquidity_selector_uses_latest_snapshot_not_after_signal_time() -> None:
    snapshots = pd.DataFrame(
        [
            {"snapshot_time": "2026-06-12 00:00:00+00:00", "symbol": "OLDUSDT", "side": "long", "eligible": True, "source": "old"},
            {"snapshot_time": "2026-06-13 00:00:00+00:00", "symbol": "AAAUSDT", "side": "long", "eligible": True, "source": "current"},
            {"snapshot_time": "2026-06-13 00:00:00+00:00", "symbol": "BBBUSDT", "side": "long", "eligible": True, "source": "current"},
            {"snapshot_time": "2026-06-13 00:00:00+00:00", "symbol": "CCCUSDT", "side": "long", "eligible": False, "source": "current", "reason": "inactive"},
            {"snapshot_time": "2026-06-13 00:00:00+00:00", "symbol": "XXXUSDT", "side": "short", "eligible": True, "source": "current"},
            {"snapshot_time": "2026-06-13 00:00:00+00:00", "symbol": "YYYUSDT", "side": "short", "eligible": True, "source": "current"},
            {"snapshot_time": "2026-06-13 01:00:00+00:00", "symbol": "FUTUREUSDT", "side": "long", "eligible": True, "source": "future"},
        ]
    )

    selection = SplitLiquidityUniverseSelector(snapshots).select(pd.Timestamp("2026-06-13 00:00:00", tz="UTC"))

    assert selection.long_symbols == ["AAAUSDT", "BBBUSDT"]
    assert selection.short_symbols == ["XXXUSDT", "YYYUSDT"]
    assert selection.diagnostics["long"]["candidate_count"] == 2
    assert selection.diagnostics["short"]["candidate_count"] == 2
    assert selection.exclusions.to_dict(orient="records") == [
        {"symbol": "CCCUSDT", "side": "long", "reason": "inactive", "event_type": "candidate_ineligible"}
    ]


def test_momentum_ranker_uses_14_day_close_to_close_return_and_stable_ties() -> None:
    index = pd.date_range("2026-05-30 00:00:00+00:00", "2026-06-13 00:00:00+00:00", freq="1h")
    close = pd.DataFrame(index=index)
    close["AAAUSDT"] = [100.0] + [100.0] * (len(index) - 2) + [120.0]
    close["CCCUSDT"] = [100.0] + [100.0] * (len(index) - 2) + [110.0]
    close["BBBUSDT"] = [100.0] + [100.0] * (len(index) - 2) + [110.0]

    ranks = MomentumRanker(lookback_days=14).rank(close, pd.Timestamp("2026-06-13 00:00:00", tz="UTC"))

    assert list(ranks.index) == ["AAAUSDT", "BBBUSDT", "CCCUSDT"]
    assert ranks.loc["AAAUSDT", "rank"] == 1
    assert ranks.loc["BBBUSDT", "rank"] == 2
    assert ranks.loc["CCCUSDT", "rank"] == 3
    assert ranks.loc["AAAUSDT", "momentum"] == 0.2
    assert ranks.loc["BBBUSDT", "momentum"] == 0.1


def test_entry_filter_blocks_new_top_5pct_volatility_without_removing_existing_position() -> None:
    volatility = pd.Series({f"S{i:02d}USDT": float(i) for i in range(38)})
    volatility.loc["HELDUSDT"] = 100.0
    volatility.loc["NEWUSDT"] = 99.0
    selected_long = ["HELDUSDT", "NEWUSDT", "KEEPUSDT"]
    selected_short: list[str] = []

    result = TrailingVolatilityEntryFilter(top_fraction=0.05).apply(
        long_symbols=selected_long,
        short_symbols=selected_short,
        volatility=volatility,
        existing_positions={("HELDUSDT", "long")},
        cooldowns={},
        signal_time=pd.Timestamp("2026-06-13 00:00:00", tz="UTC"),
    )

    assert result.long_symbols == ["HELDUSDT", "KEEPUSDT"]
    assert result.short_symbols == []
    assert result.exclusions.to_dict(orient="records") == [
        {
            "signal_time_utc": "2026-06-13T00:00:00+00:00",
            "symbol": "NEWUSDT",
            "side": "long",
            "event_type": "entry_filter",
            "reason": "trailing_volatility_top_5pct",
        }
    ]


def test_short_fixed_stop_triggers_at_20pct_adverse_move_and_sets_one_day_cooldown() -> None:
    positions = pd.DataFrame(
        [{"symbol": "AAAUSDT", "side": "short", "entry_price": 100.0}]
    )
    prices = pd.Series({"AAAUSDT": 120.0})
    timestamp = pd.Timestamp("2026-06-13 00:00:00", tz="UTC")

    result = ShortFixedStopModel(loss_threshold=0.2, cooldown=pd.Timedelta(days=1)).evaluate(
        positions=positions,
        prices=prices,
        timestamp=timestamp,
    )

    assert result.cooldowns == {("AAAUSDT", "short"): pd.Timestamp("2026-06-14 00:00:00", tz="UTC")}
    assert result.events.to_dict(orient="records") == [
        {
            "trigger_time_utc": "2026-06-13T00:00:00+00:00",
            "symbol": "AAAUSDT",
            "side": "short",
            "entry_price": 100.0,
            "trigger_price": 120.0,
            "loss_pct": 0.2,
            "cooldown_until_utc": "2026-06-14T00:00:00+00:00",
        }
    ]


def test_short_stop_cooldown_blocks_exact_cooldown_boundary_hour() -> None:
    index = pd.date_range("2026-01-01T00:00:00Z", periods=27, freq="h")
    close = pd.DataFrame({"AAAUSDT": [100.0, 121.0] + [100.0] * 25}, index=index)
    funding = pd.DataFrame(0.0, index=index, columns=close.columns)
    base_weights = pd.DataFrame(-0.5, index=index, columns=close.columns)

    realized, _ = simulate_short_stop_weights(
        close=close,
        funding=funding,
        base_weights=base_weights,
        fee_bps=0.0,
        symbol_stop_loss=-0.20,
        symbol_cooldown_hours=24,
    )

    assert realized.loc[index[25], "AAAUSDT"] == 0.0
    assert realized.loc[index[26], "AAAUSDT"] == -0.5


def test_hourly_equity_uses_previous_completed_position_for_bar_return() -> None:
    index = pd.date_range("2026-01-01T00:00:00Z", periods=3, freq="h")
    close = pd.DataFrame({"AAAUSDT": [100.0, 110.0, 121.0]}, index=index)
    funding = pd.DataFrame(0.0, index=index, columns=close.columns)
    weights = pd.DataFrame({"AAAUSDT": [0.0, 1.0, 1.0]}, index=index)

    equity = evaluate_hourly_weights(close=close, funding=funding, weights=weights, fee_bps=0.0)

    assert equity.loc[index[1], "price_return"] == 0.0
    assert equity.loc[index[1], "equity"] == 1.0
    assert round(float(equity.loc[index[2], "price_return"]), 10) == 0.1
    assert round(float(equity.loc[index[2], "equity"]), 10) == 1.1


def test_target_builder_keeps_original_slot_weight_when_filters_reduce_symbol_count() -> None:
    profile = get_strategy_profile("v1_26")

    targets = TargetBuilder(profile).build(long_symbols=["AAAUSDT", "BBBUSDT"], short_symbols=["XXXUSDT"])

    assert targets.to_dict() == {
        "AAAUSDT": 0.0625,
        "BBBUSDT": 0.0625,
        "XXXUSDT": -0.0625,
    }
    assert targets.abs().sum() == 0.1875


def test_v1_26_engine_builds_signal_from_isolated_components() -> None:
    profile = get_strategy_profile("v1_26")
    signal_time = pd.Timestamp("2026-06-13 00:00:00", tz="UTC")
    snapshots = pd.DataFrame(
        [
            {"snapshot_time": signal_time, "symbol": "AAAUSDT", "side": "long", "eligible": True, "source": "fixture"},
            {"snapshot_time": signal_time, "symbol": "BBBUSDT", "side": "long", "eligible": True, "source": "fixture"},
            {"snapshot_time": signal_time, "symbol": "XXXUSDT", "side": "short", "eligible": True, "source": "fixture"},
            {"snapshot_time": signal_time, "symbol": "YYYUSDT", "side": "short", "eligible": True, "source": "fixture"},
        ]
    )
    index = pd.date_range("2026-05-30 00:00:00+00:00", signal_time, freq="1h")
    close = pd.DataFrame(index=index)
    close["AAAUSDT"] = [100.0] + [100.0] * (len(index) - 2) + [120.0]
    close["BBBUSDT"] = [100.0] + [100.0] * (len(index) - 2) + [110.0]
    close["XXXUSDT"] = [100.0] + [100.0] * (len(index) - 2) + [90.0]
    close["YYYUSDT"] = [100.0] + [100.0] * (len(index) - 2) + [80.0]

    result = V126ParityEngine(
        profile=profile,
        candidate_selector=SplitLiquidityUniverseSelector(snapshots),
        momentum_ranker=MomentumRanker(profile.momentum_lookback_days),
        entry_filter=TrailingVolatilityEntryFilter(top_fraction=0.05),
        target_builder=TargetBuilder(profile),
    ).build_signal(
        close=close,
        signal_time=signal_time,
        volatility=pd.Series(dtype=float),
        existing_positions=set(),
        cooldowns={},
    )

    assert result.targets.to_dict() == {
        "AAAUSDT": 0.0625,
        "BBBUSDT": 0.0625,
        "YYYUSDT": -0.0625,
        "XXXUSDT": -0.0625,
    }
    assert result.signal_rows[["symbol", "side", "target_weight"]].to_dict(orient="records") == [
        {"symbol": "AAAUSDT", "side": "long", "target_weight": 0.0625},
        {"symbol": "BBBUSDT", "side": "long", "target_weight": 0.0625},
        {"symbol": "YYYUSDT", "side": "short", "target_weight": -0.0625},
        {"symbol": "XXXUSDT", "side": "short", "target_weight": -0.0625},
    ]
    assert result.candidate_diagnostics.to_dict(orient="records") == [
        {"side": "long", "candidate_count": 2, "source": "fixture"},
        {"side": "short", "candidate_count": 2, "source": "fixture"},
    ]


def test_parity_report_exports_required_frame_names() -> None:
    report = ParityReport(
        signal_rows=pd.DataFrame([{"symbol": "AAAUSDT"}]),
        candidate_diagnostics=pd.DataFrame([{"side": "long"}]),
        exclusions=pd.DataFrame(),
        stop_events=pd.DataFrame(),
        rebalances=pd.DataFrame([{"scheduled_rebalance_time_utc": "2026-06-13T01:00:00+00:00"}]),
        equity=pd.DataFrame([{"timestamp_utc": "2026-06-13T01:00:00+00:00", "equity": 1.0}]),
    )

    assert set(report.to_frames()) == {
        "signal_rows",
        "candidate_diagnostics",
        "exclusions",
        "stop_events",
        "rebalances",
        "equity",
    }
