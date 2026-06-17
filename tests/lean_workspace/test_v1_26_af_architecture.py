from __future__ import annotations

from pathlib import Path
import subprocess
import sys


PROJECT = Path("lean_workspace") / "crypto_relative_momentum_v1_26"


def test_main_uses_algorithm_framework_without_direct_strategy_orders() -> None:
    source = (PROJECT / "main.py").read_text(encoding="utf-8")

    assert "AddAlpha" in source or "SetAlpha" in source
    assert "SetPortfolioConstruction" in source or "AddPortfolioConstruction" in source
    assert "SetExecution" in source or "AddExecution" in source
    assert "SetHoldings(" not in source
    assert "Liquidate(" not in source
    assert ".MarketOrder(" not in source


def test_framework_models_do_not_bridge_targets_through_pending_context() -> None:
    source = (PROJECT / "framework_models.py").read_text(encoding="utf-8")

    assert "pending_targets" not in source
    assert "has_pending_rebalance" not in source
    assert "consume_rebalance_targets" not in source


def test_main_and_framework_runtime_do_not_depend_on_legacy_strategy_state() -> None:
    main_source = (PROJECT / "main.py").read_text(encoding="utf-8")
    runtime_source = (PROJECT / "framework_models.py").read_text(encoding="utf-8")

    assert "strategy_state" not in main_source
    assert "V126NativeStrategyState" not in runtime_source


def test_framework_runtime_imports_when_lean_loads_project_as_top_level_modules() -> None:
    project_path = str(PROJECT.resolve())
    script = (
        "import sys;"
        f"sys.path.insert(0, {project_path!r});"
        "import main;"
        "import framework_models;"
        "import alpha_model;"
        "import risk_model;"
        "import universe_model"
    )

    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
