from __future__ import annotations

from types import SimpleNamespace

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.risk_model import V126ShortFixedStopRiskManagementModel


def test_short_fixed_stop_liquidates_short_and_records_cooldown() -> None:
    model = V126ShortFixedStopRiskManagementModel(stop_loss=0.20, cooldown_hours=24)
    model.record_entry(
        "AAAUSDT",
        side="short",
        entry_price=100.0,
        entry_time_utc=pd.Timestamp("2024-01-01T00:00:00Z"),
    )
    model.update_price("AAAUSDT", pd.Timestamp("2024-01-01T12:00:00Z"), 120.0)

    algorithm = SimpleNamespace(UtcTime=pd.Timestamp("2024-01-01T12:00:00Z").to_pydatetime())
    targets = model.ManageRisk(algorithm, [])

    assert [(str(target.Symbol), float(target.Quantity)) for target in targets] == [("AAAUSDT", 0.0)]
    assert model.stop_events[0]["symbol"] == "AAAUSDT"
    assert model.stop_events[0]["side"] == "short"
    assert model.stop_events[0]["entry_price"] == 100.0
    assert model.stop_events[0]["trigger_price"] == 120.0
    assert model.is_in_cooldown("AAAUSDT", "short", pd.Timestamp("2024-01-02T00:00:00Z"))


def test_short_fixed_stop_does_not_trigger_before_threshold() -> None:
    model = V126ShortFixedStopRiskManagementModel(stop_loss=0.20, cooldown_hours=24)
    model.record_entry(
        "AAAUSDT",
        side="short",
        entry_price=100.0,
        entry_time_utc=pd.Timestamp("2024-01-01T00:00:00Z"),
    )
    model.update_price("AAAUSDT", pd.Timestamp("2024-01-01T12:00:00Z"), 119.99)

    targets = model.ManageRisk(SimpleNamespace(UtcTime=pd.Timestamp("2024-01-01T12:00:00Z").to_pydatetime()), [])

    assert targets == []
    assert model.stop_events == []


def test_short_fixed_stop_syncs_entries_from_target_weights() -> None:
    model = V126ShortFixedStopRiskManagementModel(stop_loss=0.20, cooldown_hours=24)

    model.sync_target_entries(
        target_weights={"AAAUSDT": -0.0625, "BBBUSDT": 0.0625},
        prices={"AAAUSDT": 100.0, "BBBUSDT": 50.0},
        entry_time_utc=pd.Timestamp("2024-01-01T01:00:00Z"),
    )

    assert model.entry_prices[("AAAUSDT", "short")] == 100.0
    assert model.entry_prices[("BBBUSDT", "long")] == 50.0

    model.sync_target_entries(
        target_weights={"BBBUSDT": 0.0625},
        prices={"BBBUSDT": 51.0},
        entry_time_utc=pd.Timestamp("2024-01-02T01:00:00Z"),
    )

    assert ("AAAUSDT", "short") not in model.entry_prices
    assert model.entry_prices[("BBBUSDT", "long")] == 50.0
