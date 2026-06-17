from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.custom_data import CrmUsdmHourlyBar, select_utc_timezone
from lean_workspace.crypto_relative_momentum_v1_26.export_data import export_hourly_bars


def test_usdm_hourly_custom_data_reader_preserves_kline_times_and_values() -> None:
    line = "2026-01-15T00:00:00Z,2026-01-15T01:00:00Z,AAAUSDT,101.25,123456.7,0.0001"
    config = SimpleNamespace(Symbol=SimpleNamespace(Value="AAAUSDT"))

    bar = CrmUsdmHourlyBar().Reader(config, line, None, False)

    assert bar.Symbol.Value == "AAAUSDT"
    assert bar.OpenTimeUtc == pd.Timestamp("2026-01-15T00:00:00Z")
    assert bar.EndTimeUtc == pd.Timestamp("2026-01-15T01:00:00Z")
    assert pd.Timestamp(bar.Time, tz="UTC") == pd.Timestamp("2026-01-15T01:00:00Z")
    assert pd.Timestamp(bar.EndTime, tz="UTC") == pd.Timestamp("2026-01-15T01:00:00Z")
    assert bar.Close == 101.25
    assert bar.Value == 101.25
    assert bar.QuoteVolume == 123456.7
    assert bar.FundingRate == 0.0001


def test_usdm_hourly_custom_data_declares_utc_data_timezone() -> None:
    assert str(CrmUsdmHourlyBar().DataTimeZone()).upper() == "UTC"


def test_usdm_hourly_custom_data_reader_preserves_utc_time_around_dst() -> None:
    line = "2024-03-10T01:00:00Z,2024-03-10T02:00:00Z,AAAUSDT,101.25,123456.7,0.0001"
    config = SimpleNamespace(Symbol=SimpleNamespace(Value="AAAUSDT"))

    bar = CrmUsdmHourlyBar().Reader(config, line, None, False)

    assert bar.OpenTimeUtc == pd.Timestamp("2024-03-10T01:00:00Z")
    assert bar.EndTimeUtc == pd.Timestamp("2024-03-10T02:00:00Z")
    assert pd.Timestamp(bar.Time, tz="UTC") == pd.Timestamp("2024-03-10T02:00:00Z")
    assert pd.Timestamp(bar.EndTime, tz="UTC") == pd.Timestamp("2024-03-10T02:00:00Z")


def test_select_utc_timezone_uses_lean_utc_property_without_evaluating_missing_uppercase_name() -> None:
    assert select_utc_timezone(SimpleNamespace(Utc="LEAN_UTC")) == "LEAN_UTC"


def test_usdm_hourly_custom_data_reader_skips_header_and_blank_lines() -> None:
    assert CrmUsdmHourlyBar().Reader(None, "", None, False) is None
    assert CrmUsdmHourlyBar().Reader(None, "open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate", None, False) is None


def test_export_hourly_bars_writes_one_csv_per_symbol_for_add_data(tmp_path: Path) -> None:
    index = pd.date_range("2026-01-15T00:00:00Z", periods=2, freq="h")
    close = pd.DataFrame({"AAAUSDT": [100.0, 101.0], "BBBUSDT": [10.0, 10.5]}, index=index)
    quote_volume = pd.DataFrame({"AAAUSDT": [1_000.0, 1_100.0], "BBBUSDT": [2_000.0, 2_100.0]}, index=index)
    funding = pd.DataFrame({"AAAUSDT": [0.0001, 0.0002], "BBBUSDT": [0.0, 0.0003]}, index=index)

    written = export_hourly_bars(
        output_dir=tmp_path,
        close=close,
        quote_volume=quote_volume,
        funding=funding,
    )

    assert sorted(path.name for path in written) == ["AAAUSDT.csv", "BBBUSDT.csv"]
    assert (tmp_path / "AAAUSDT.csv").read_text(encoding="utf-8").splitlines() == [
        "open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate",
        "2026-01-15T00:00:00Z,2026-01-15T01:00:00Z,AAAUSDT,100.0,1000.0,0.0001",
        "2026-01-15T01:00:00Z,2026-01-15T02:00:00Z,AAAUSDT,101.0,1100.0,0.0002",
    ]
