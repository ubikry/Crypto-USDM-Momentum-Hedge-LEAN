from __future__ import annotations

import pandas as pd


def test_build_data_readiness_report_flags_membership_catalog_gaps() -> None:
    from lean_projects.crypto_relative_momentum_v1_26.data_readiness import (
        build_data_readiness_report,
    )

    membership = pd.DataFrame(
        [
            {
                "symbol": "BTCUSDT",
                "effective_start": "2020-01-01T00:00:00Z",
                "effective_end": "2020-07-01T00:00:00Z",
                "eligible": True,
                "TopN": 80,
            },
            {
                "symbol": "ETHUSDT",
                "effective_start": "2020-01-01T00:00:00Z",
                "effective_end": "2020-07-01T00:00:00Z",
                "eligible": True,
                "TopN": 80,
            },
            {
                "symbol": "BAD-USDT",
                "effective_start": "2020-01-01T00:00:00Z",
                "effective_end": "2020-07-01T00:00:00Z",
                "eligible": True,
                "TopN": 80,
            },
            {
                "symbol": "BNBUSDT",
                "effective_start": "2020-07-01T00:00:00Z",
                "effective_end": "2021-01-01T00:00:00Z",
                "eligible": False,
                "TopN": 80,
            },
        ]
    )
    catalog_manifest = pd.DataFrame(
        [
            {
                "symbol": "BTCUSDT",
                "first_timestamp_utc": "2020-01-01T00:00:00+00:00",
                "last_timestamp_utc": "2020-06-30T23:00:00+00:00",
                "bar_count": 4368,
            },
            {
                "symbol": "ETHUSDT",
                "first_timestamp_utc": "2020-02-01T00:00:00+00:00",
                "last_timestamp_utc": "2020-06-30T23:00:00+00:00",
                "bar_count": 3624,
            },
        ]
    )

    readiness = build_data_readiness_report(membership, catalog_manifest)

    assert readiness["symbol"].tolist() == ["BTCUSDT", "ETHUSDT", "BAD-USDT"]
    by_symbol = readiness.set_index("symbol")
    assert by_symbol.loc["BTCUSDT", "status"] == "ready"
    assert by_symbol.loc["BTCUSDT", "has_catalog_bars"] == True
    assert by_symbol.loc["BTCUSDT", "is_standard_symbol"] == True
    assert by_symbol.loc["ETHUSDT", "status"] == "insufficient_history"
    assert by_symbol.loc["ETHUSDT", "coverage_starts_late"] == True
    assert by_symbol.loc["BAD-USDT", "status"] == "non_standard_symbol"
    assert by_symbol.loc["BAD-USDT", "has_catalog_bars"] == False


def test_write_data_readiness_report_writes_csv_and_summary(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26.data_readiness import (
        write_data_readiness_report,
    )

    membership = pd.DataFrame(
        [
            {
                "symbol": "BTCUSDT",
                "effective_start": "2020-01-01T00:00:00Z",
                "effective_end": "2020-07-01T00:00:00Z",
                "eligible": True,
                "TopN": 80,
            }
        ]
    )
    catalog_manifest = pd.DataFrame(
        [
            {
                "symbol": "BTCUSDT",
                "first_timestamp_utc": "2020-01-01T00:00:00+00:00",
                "last_timestamp_utc": "2020-06-30T23:00:00+00:00",
                "bar_count": 4368,
            }
        ]
    )

    outputs = write_data_readiness_report(
        membership=membership,
        catalog_manifest=catalog_manifest,
        report_dir=tmp_path,
    )

    assert outputs["data_readiness"].exists()
    assert outputs["data_readiness_summary"].exists()
    report = pd.read_csv(outputs["data_readiness"])
    summary = pd.read_json(outputs["data_readiness_summary"], typ="series")
    assert report["status"].tolist() == ["ready"]
    assert int(summary["rows"]) == 1
    assert int(summary["ready"]) == 1
