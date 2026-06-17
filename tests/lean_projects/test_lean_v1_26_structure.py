from __future__ import annotations

import inspect

from lean_projects.crypto_relative_momentum_v1_26.main import CryptoRelativeMomentumV126Algorithm
from lean_projects.crypto_relative_momentum_v1_26.portfolio_model import V126PortfolioConstructionModel
from lean_projects.crypto_relative_momentum_v1_26.risk_model import V126RiskModel
from lean_projects.crypto_relative_momentum_v1_26.signal_model import V126SignalModel
from lean_projects.crypto_relative_momentum_v1_26.strategy_runtime import V126BacktestRunner, build_v1_26_runner


def test_strategy_runtime_composes_lean_style_models() -> None:
    runner = build_v1_26_runner(fee_bps=5.0, market_top_n=80, liquidity_window_days=300)

    assert isinstance(runner, V126BacktestRunner)
    assert isinstance(runner.signal_model, V126SignalModel)
    assert isinstance(runner.portfolio_model, V126PortfolioConstructionModel)
    assert isinstance(runner.risk_model, V126RiskModel)
    assert runner.profile.profile_id == "v1_26"


def test_algorithm_initializes_shared_strategy_runner() -> None:
    algorithm = CryptoRelativeMomentumV126Algorithm()

    algorithm.Initialize()

    assert isinstance(algorithm.strategy_runner, V126BacktestRunner)
    assert algorithm.strategy_runner.profile.profile_id == "v1_26"


def test_report_cli_stays_thin_and_delegates_report_writing() -> None:
    import lean_projects.crypto_relative_momentum_v1_26.report_cli as report_cli

    source = inspect.getsource(report_cli)

    assert "from .report_writer import BacktestReportInput, write_backtest_report" in source
    assert "def build_metrics" not in source
    assert "def build_readme" not in source
