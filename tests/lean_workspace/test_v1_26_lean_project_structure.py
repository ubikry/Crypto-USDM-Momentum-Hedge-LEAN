from __future__ import annotations

import json
from pathlib import Path


PROJECT_DIR = Path("lean_workspace") / "crypto_relative_momentum_v1_26"


def test_lean_native_project_has_quantconnect_python_config() -> None:
    config = json.loads((PROJECT_DIR / "config.json").read_text(encoding="utf-8"))

    assert config["algorithm-language"] == "Python"
    assert config["parameters"]["strategy-profile"] == "v1_26"
    assert "membership-file" in config["parameters"]
    assert "symbols-file" in config["parameters"]


def test_lean_workspace_has_local_cli_config_for_offline_backtests() -> None:
    config = json.loads((Path("lean_workspace") / "lean.local.json").read_text(encoding="utf-8"))

    assert config["data-folder"] == "data"
    assert config["job-organization-id"] == "00000000000000000000000000000000"


def test_lean_native_main_does_not_use_previous_batch_bridge() -> None:
    source = (PROJECT_DIR / "main.py").read_text(encoding="utf-8")

    forbidden = [
        "lean_bridge",
        "V126BacktestRunner",
        "run_v1_26_backtest",
        "data_loader",
        "crm_live",
        "crm_hedge",
    ]
    assert all(token not in source for token in forbidden)


def test_lean_native_readme_declares_engine_driven_boundary() -> None:
    readme = (PROJECT_DIR / "README.md").read_text(encoding="utf-8")

    assert "LEAN Engine" in readme
    assert "QCAlgorithm" in readme
    assert "Algorithm Framework" in readme
    assert "不是 pandas batch runner" in readme
