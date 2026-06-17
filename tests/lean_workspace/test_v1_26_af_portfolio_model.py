from __future__ import annotations

from types import SimpleNamespace

from lean_workspace.crypto_relative_momentum_v1_26.portfolio_model import (
    V126InsightWeightingPortfolioConstructionModel,
)
from lean_workspace.crypto_relative_momentum_v1_26.framework_models import (
    V126PortfolioConstructionModel,
)


def test_portfolio_construction_uses_insight_weight_and_direction() -> None:
    model = V126InsightWeightingPortfolioConstructionModel()
    insights = [
        SimpleNamespace(Symbol="AAAUSDT", Direction="Up", Weight=0.0625),
        SimpleNamespace(Symbol="BBBUSDT", Direction="Down", Weight=0.0625),
        SimpleNamespace(Symbol="CCCUSDT", Direction="Flat", Weight=0.0),
    ]

    targets = model.CreateTargets(SimpleNamespace(), insights)

    assert {(str(target.Symbol), float(target.Quantity)) for target in targets} == {
        ("AAAUSDT", 0.0625),
        ("BBBUSDT", -0.0625),
        ("CCCUSDT", 0.0),
    }


def test_af_portfolio_construction_uses_context_targets_not_active_insights() -> None:
    context = SimpleNamespace(
        previous_targets={"BTCUSDT": 0.05, "DOGEUSDT": -0.05},
        latest_targets={"BTCUSDT": 0.05, "ETHUSDT": -0.05},
        symbol_object=lambda symbol: symbol,
    )
    model = V126PortfolioConstructionModel(context)
    stale_insights = [
        SimpleNamespace(Symbol="XRPUSDT", Direction="Up", Weight=0.25),
        SimpleNamespace(Symbol="DOGEUSDT", Direction="Down", Weight=0.05),
    ]

    targets = model.CreateTargets(SimpleNamespace(), stale_insights)

    assert {(str(target.Symbol), float(target.Quantity)) for target in targets} == {
        ("BTCUSDT", 0.05),
        ("ETHUSDT", -0.05),
        ("DOGEUSDT", 0.0),
    }


def test_af_portfolio_construction_emits_each_rebalance_snapshot_once() -> None:
    context = SimpleNamespace(
        previous_targets={"PIXELUSDT": -0.0625},
        latest_targets={"DEGOUSDT": -0.0625},
        last_rebalance_now="2026-03-28T01:00:00+00:00",
        symbol_object=lambda symbol: symbol,
    )
    model = V126PortfolioConstructionModel(context)

    first_targets = model.CreateTargets(SimpleNamespace(), [])
    second_targets = model.CreateTargets(SimpleNamespace(), [])

    assert {(str(target.Symbol), float(target.Quantity)) for target in first_targets} == {
        ("DEGOUSDT", -0.0625),
        ("PIXELUSDT", 0.0),
    }
    assert second_targets == []
