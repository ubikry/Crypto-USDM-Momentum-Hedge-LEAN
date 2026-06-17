from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.main import CryptoRelativeMomentumV126LeanAlgorithm
from lean_workspace.crypto_relative_momentum_v1_26.profile import get_strategy_profile


PROJECT_DIR = Path("lean_workspace") / "crypto_relative_momentum_v1_26"


def test_main_assembles_algorithm_framework_models_without_direct_orders(tmp_path: Path) -> None:
    symbols_file = tmp_path / "symbols.csv"
    membership_file = tmp_path / "membership.csv"
    symbols_file.write_text("symbol\nAAAUSDT\nBBBUSDT\n", encoding="utf-8")
    membership_file.write_text(
        "TopN,symbol,effective_start,effective_end,eligible\n"
        "80,AAAUSDT,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,true\n"
        "80,BBBUSDT,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,true\n",
        encoding="utf-8",
    )

    algorithm = CryptoRelativeMomentumV126LeanAlgorithm()
    calls: list[tuple[str, object]] = []
    algorithm.GetParameter = lambda name: {  # type: ignore[method-assign]
        "symbols-file": str(symbols_file),
        "membership-file": str(membership_file),
        "strategy-profile": "v1_26",
    }.get(name, "")
    add_data_calls: list[tuple[object, str, object, object]] = []

    def add_data(data_type: object, symbol: str, resolution: object = None, time_zone: object = None) -> object:
        add_data_calls.append((data_type, symbol, resolution, time_zone))
        return SimpleNamespace(Symbol=symbol)

    algorithm.AddData = add_data  # type: ignore[method-assign]
    algorithm.SetTimeZone = lambda value: None  # type: ignore[method-assign]
    algorithm.SetCash = lambda value: None  # type: ignore[method-assign]
    algorithm.AddUniverseSelection = lambda model: calls.append(("universe", model))  # type: ignore[method-assign]
    algorithm.AddAlpha = lambda model: calls.append(("alpha", model))  # type: ignore[method-assign]
    algorithm.SetPortfolioConstruction = lambda model: calls.append(("portfolio", model))  # type: ignore[method-assign]
    algorithm.AddRiskManagement = lambda model: calls.append(("risk", model))  # type: ignore[method-assign]
    algorithm.SetExecution = lambda model: calls.append(("execution", model))  # type: ignore[method-assign]

    algorithm.Initialize()

    assert [name for name, _ in calls] == ["universe", "alpha", "portfolio", "risk", "execution"]
    assert hasattr(algorithm, "framework_context")
    assert all(str(time_zone).upper() == "UTC" for _, _, _, time_zone in add_data_calls)

    source = (PROJECT_DIR / "main.py").read_text(encoding="utf-8")
    assert "SetHoldings(" not in source
    assert "Liquidate(" not in source


def test_initialize_applies_configured_security_leverage(tmp_path: Path) -> None:
    symbols_file = tmp_path / "symbols.csv"
    membership_file = tmp_path / "membership.csv"
    symbols_file.write_text("symbol\nAAAUSDT\nBBBUSDT\n", encoding="utf-8")
    membership_file.write_text(
        "TopN,symbol,effective_start,effective_end,eligible\n"
        "80,AAAUSDT,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,true\n"
        "80,BBBUSDT,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,true\n",
        encoding="utf-8",
    )
    leverage_calls: list[tuple[str, float]] = []

    def add_data(data_type: object, symbol: str, resolution: object = None, time_zone: object = None) -> object:
        assert str(time_zone).upper() == "UTC"
        return SimpleNamespace(
            Symbol=symbol,
            SetLeverage=lambda value, symbol=symbol: leverage_calls.append((symbol, float(value))),
        )

    algorithm = CryptoRelativeMomentumV126LeanAlgorithm()
    algorithm.GetParameter = lambda name: {  # type: ignore[method-assign]
        "symbols-file": str(symbols_file),
        "membership-file": str(membership_file),
        "strategy-profile": "v1_26",
        "security-leverage": "5",
    }.get(name, "")
    algorithm.AddData = add_data  # type: ignore[method-assign]
    algorithm.SetTimeZone = lambda value: None  # type: ignore[method-assign]
    algorithm.SetCash = lambda value: None  # type: ignore[method-assign]

    algorithm.Initialize()

    assert leverage_calls == [("AAAUSDT", 5.0), ("BBBUSDT", 5.0)]


def test_on_end_logs_latest_alpha_decision() -> None:
    algorithm = CryptoRelativeMomentumV126LeanAlgorithm()
    messages: list[str] = []
    algorithm.Log = messages.append  # type: ignore[method-assign]
    algorithm.framework_context = SimpleNamespace(
        bars_seen=10,
        rebalance_calls=1,
        ready_rebalances=0,
        submitted_changes=0,
        last_rebalance_now=None,
        last_rebalance_signal=None,
        latest_targets={},
        core_risk=SimpleNamespace(stop_events=[]),
        decision_status_counts={"not_ready": 1},
        decision_message_counts={"成交额窗口尚未准备好": 1},
        core_alpha=SimpleNamespace(
            latest_decision={
                "status": "not_ready",
                "message": "成交额窗口尚未准备好",
                "sample_window_reason": "missing_contiguous_hours",
            }
        ),
    )

    algorithm.OnEndOfAlgorithm()

    assert "latest_decision={'status': 'not_ready'" in messages[0]
    assert "sample_window_reason" in messages[0]


def test_on_end_exports_expected_orders_when_output_dir_configured(tmp_path: Path) -> None:
    algorithm = CryptoRelativeMomentumV126LeanAlgorithm()
    messages: list[str] = []
    algorithm.Log = messages.append  # type: ignore[method-assign]
    algorithm.GetParameter = lambda name: str(tmp_path) if name == "expected-orders-output-dir" else ""  # type: ignore[method-assign]
    algorithm.framework_context = SimpleNamespace(
        bars_seen=10,
        rebalance_calls=1,
        ready_rebalances=1,
        submitted_changes=1,
        last_rebalance_now="2024-10-28T01:00:00+00:00",
        last_rebalance_signal="2024-10-28T00:00:00+00:00",
        latest_targets={"AAAUSDT": 10.0},
        expected_order_rows=[
            {
                "调仓执行时间": "2024-10-28T01:00:00+00:00",
                "symbol": "AAAUSDT",
                "当前持仓数量": 2.0,
                "目标持仓数量": 10.0,
                "应下单数量": 8.0,
            }
        ],
        core_risk=SimpleNamespace(stop_events=[]),
        decision_status_counts={"ready": 1},
        decision_message_counts={},
        core_alpha=SimpleNamespace(latest_decision={"status": "ready"}),
    )

    algorithm.OnEndOfAlgorithm()

    output = tmp_path / "expected-orders.csv"
    assert output.exists()
    frame = pd.read_csv(output)
    assert frame.loc[0, "symbol"] == "AAAUSDT"
    assert frame.loc[0, "应下单数量"] == 8.0
    assert any("expected orders exported" in message for message in messages)


def test_alpha_model_updates_state_and_publishes_rebalance_decision() -> None:
    from lean_workspace.crypto_relative_momentum_v1_26.framework_models import (
        V126AlgorithmFrameworkContext,
        V126RelativeMomentumAlphaModel,
    )

    context = V126AlgorithmFrameworkContext(
        membership=_membership(_symbols()),
        symbols=_symbols(),
        profile=get_strategy_profile("v1_26").with_overrides(
            liquidity_window_hours=1,
            momentum_lookback_hours=2,
            entry_vol_window_hours=24,
        ),
    )
    alpha = V126RelativeMomentumAlphaModel(context)

    emitted_insights: list[object] = []
    for timestamp, prices in [
        (pd.Timestamp("2026-01-15T21:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
        (pd.Timestamp("2026-01-15T22:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
        (pd.Timestamp("2026-01-15T23:00:00Z"), _final_prices()),
        (pd.Timestamp("2026-01-16T00:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
    ]:
        emitted_insights.extend(
            alpha.Update(SimpleNamespace(UtcTime=(timestamp + pd.Timedelta(hours=1)).to_pydatetime()), _slice(timestamp, prices))
        )

    assert context.latest_targets
    assert emitted_insights
    assert any(getattr(insight, "Direction", None) == "Up" for insight in emitted_insights)
    assert any(getattr(insight, "Direction", None) == "Down" for insight in emitted_insights)


def test_alpha_model_uses_completed_bar_end_time_as_signal_event_time() -> None:
    from lean_workspace.crypto_relative_momentum_v1_26.framework_models import (
        V126AlgorithmFrameworkContext,
        V126RelativeMomentumAlphaModel,
    )

    context = V126AlgorithmFrameworkContext(
        membership=_membership(_symbols()),
        symbols=_symbols(),
        profile=get_strategy_profile("v1_26").with_overrides(
            liquidity_window_hours=3,
            momentum_lookback_hours=1,
            entry_vol_window_hours=24,
        ),
    )
    alpha = V126RelativeMomentumAlphaModel(context)

    for timestamp, prices in [
        (pd.Timestamp("2026-01-15T20:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
        (pd.Timestamp("2026-01-15T21:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
        (pd.Timestamp("2026-01-15T22:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
    ]:
        assert alpha.Update(SimpleNamespace(UtcTime=(timestamp + pd.Timedelta(hours=1)).to_pydatetime()), _slice(timestamp, prices)) == []

    signal_hour_insights = alpha.Update(
        SimpleNamespace(UtcTime=pd.Timestamp("2026-01-16T00:00:00Z").to_pydatetime()),
        _slice(pd.Timestamp("2026-01-15T23:00:00Z"), _final_prices()),
    )
    insights = alpha.Update(
        SimpleNamespace(UtcTime=pd.Timestamp("2026-01-16T01:00:00Z").to_pydatetime()),
        _slice(pd.Timestamp("2026-01-16T00:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
    )

    assert signal_hour_insights == []
    assert insights
    assert context.last_rebalance_now == pd.Timestamp("2026-01-16T01:00:00Z")
    assert context.last_rebalance_signal == pd.Timestamp("2026-01-16T00:00:00Z")
    assert context.core_alpha.latest_decision["计算时间"] == "2026-01-15T23:00:00+00:00"
    assert context.core_alpha.latest_decision["sample_window_reason"] == "ready"


def test_portfolio_and_risk_models_convert_context_to_portfolio_targets() -> None:
    from lean_workspace.crypto_relative_momentum_v1_26.framework_models import (
        V126AlgorithmFrameworkContext,
        V126PortfolioConstructionModel,
        V126RiskManagementModel,
    )

    context = V126AlgorithmFrameworkContext(membership=pd.DataFrame(), symbols=["AAAUSDT", "BBBUSDT"])
    context.latest_targets = {"AAAUSDT": 0.25, "BBBUSDT": -0.25}
    insights = [
        SimpleNamespace(Symbol="AAAUSDT", Direction="Up", Weight=0.25),
        SimpleNamespace(Symbol="BBBUSDT", Direction="Down", Weight=0.25),
    ]

    portfolio_targets = V126PortfolioConstructionModel(context).CreateTargets(SimpleNamespace(), insights)

    assert {(str(target.Symbol), float(target.Quantity)) for target in portfolio_targets} == {
        ("AAAUSDT", 0.25),
        ("BBBUSDT", -0.25),
    }

    context.pending_risk_liquidations = ["BBBUSDT"]
    risk_targets = V126RiskManagementModel(context).ManageRisk(SimpleNamespace(), portfolio_targets)

    assert [(str(target.Symbol), float(target.Quantity)) for target in risk_targets] == [("BBBUSDT", 0.0)]


def test_resolve_data_file_path_strips_data_prefix_inside_lean_container(monkeypatch) -> None:
    from lean_workspace.crypto_relative_momentum_v1_26.framework_models import resolve_data_file_path

    monkeypatch.setitem(
        sys.modules,
        "QuantConnect",
        SimpleNamespace(Globals=SimpleNamespace(DataFolder="/Lean/Data")),
    )

    path = resolve_data_file_path("data/custom/crypto-relative-momentum-v1-26/membership.csv")

    assert path.as_posix() == "/Lean/Data/custom/crypto-relative-momentum-v1-26/membership.csv"


def _symbols() -> list[str]:
    return [f"S{i:02d}USDT" for i in range(100)]


def _final_prices() -> dict[str, float]:
    prices = {symbol: 100.0 for symbol in _symbols()}
    for index in range(90, 98):
        prices[f"S{index:02d}USDT"] = 120.0 + index
    for index in range(10, 18):
        prices[f"S{index:02d}USDT"] = 80.0 + index
    return prices


def _membership(symbols: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "TopN": 80,
                "symbol": symbol,
                "effective_start": pd.Timestamp("2026-01-01T00:00:00Z"),
                "effective_end": pd.Timestamp("2026-02-01T00:00:00Z"),
                "eligible": True,
            }
            for symbol in symbols
        ]
    )


def _slice(timestamp: pd.Timestamp, prices: dict[str, float]) -> dict[str, object]:
    return {
        symbol: SimpleNamespace(
            Symbol=SimpleNamespace(Value=symbol),
            OpenTimeUtc=timestamp,
            EndTimeUtc=timestamp + pd.Timedelta(hours=1),
            Close=close,
            QuoteVolume=1_000.0 + index * 100.0,
            FundingRate=0.0,
        )
        for index, (symbol, close) in enumerate(prices.items())
    }
