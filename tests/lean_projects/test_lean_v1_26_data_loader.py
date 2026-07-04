from __future__ import annotations

import pandas as pd

from lean_projects.crypto_relative_momentum_v1_26.data_loader import load_project_market_data


def test_load_project_market_data_reads_isolated_raw_files(tmp_path) -> None:
    root = tmp_path
    (root / "data" / "processed").mkdir(parents=True)
    (root / "data" / "raw" / "klines" / "1h").mkdir(parents=True)
    (root / "data" / "raw" / "funding").mkdir(parents=True)
    membership_file = root / "membership.csv"

    pd.DataFrame(
        [
            {"symbol": "AAAUSDT", "asset_filter_pass": True},
            {"symbol": "BBBUSDT", "asset_filter_pass": False},
        ]
    ).to_csv(root / "data" / "processed" / "asset_eligible_historical_data_universe_1h.csv", index=False)
    pd.DataFrame(
        [
            {
                "TopN": 80,
                "symbol": "AAAUSDT",
                "effective_start": "2026-01-01 00:00:00+00:00",
                "effective_end": "2026-07-01 00:00:00+00:00",
                "eligible": True,
            }
        ]
    ).to_csv(membership_file, index=False)

    index = pd.date_range("2026-01-01 00:00:00+00:00", periods=3, freq="h")
    pd.DataFrame(
        {
            "open_time": index,
            "close": [10.0, 11.0, 12.0],
            "quote_asset_volume": [1000.0, 1100.0, 1200.0],
        }
    ).to_parquet(root / "data" / "raw" / "klines" / "1h" / "AAAUSDT.parquet")
    pd.DataFrame(
        {
            "funding_time": [index[1] + pd.Timedelta(milliseconds=3)],
            "fundingRate": [0.0001],
        }
    ).to_parquet(root / "data" / "raw" / "funding" / "AAAUSDT.parquet")

    data = load_project_market_data(
        root,
        start=index[0],
        end=index[-1] + pd.Timedelta(hours=1),
        membership_file=membership_file,
    )

    assert data.close.columns.tolist() == ["AAAUSDT"]
    assert data.close["AAAUSDT"].tolist() == [10.0, 11.0, 12.0]
    assert data.quote_volume["AAAUSDT"].tolist() == [1000.0, 1100.0, 1200.0]
    assert data.funding["AAAUSDT"].tolist() == [0.0, 0.0001, 0.0]
    assert data.membership["symbol"].tolist() == ["AAAUSDT"]


def test_load_project_market_data_accepts_explicit_raw_klines_dir(tmp_path) -> None:
    root = tmp_path / "project"
    external_klines = tmp_path / "external-klines"
    (root / "data" / "processed").mkdir(parents=True)
    (root / "data" / "raw" / "funding").mkdir(parents=True)
    external_klines.mkdir(parents=True)
    membership_file = root / "membership.csv"

    pd.DataFrame([{"symbol": "AAAUSDT", "asset_filter_pass": True}]).to_csv(
        root / "data" / "processed" / "asset_eligible_historical_data_universe_1h.csv",
        index=False,
    )
    pd.DataFrame(
        [
            {
                "TopN": 80,
                "symbol": "AAAUSDT",
                "effective_start": "2026-01-01 00:00:00+00:00",
                "effective_end": "2026-07-01 00:00:00+00:00",
                "eligible": True,
            }
        ]
    ).to_csv(membership_file, index=False)

    index = pd.date_range("2026-01-01 00:00:00+00:00", periods=2, freq="h")
    pd.DataFrame(
        {
            "open_time": index,
            "close": [10.0, 11.0],
            "quote_asset_volume": [1000.0, 1100.0],
        }
    ).to_parquet(external_klines / "AAAUSDT.parquet")

    data = load_project_market_data(
        root,
        start=index[0],
        end=index[-1] + pd.Timedelta(hours=1),
        membership_file=membership_file,
        raw_klines_dir=external_klines,
    )

    assert data.close["AAAUSDT"].tolist() == [10.0, 11.0]
    assert data.quote_volume["AAAUSDT"].tolist() == [1000.0, 1100.0]


def test_load_project_market_data_accepts_partitioned_warehouse_klines(tmp_path) -> None:
    root = tmp_path / "project"
    external_klines = tmp_path / "lake" / "klines" / "interval=1h"
    symbol_dir = external_klines / "symbol=AAAUSDT" / "year=2026"
    (root / "data" / "processed").mkdir(parents=True)
    (root / "data" / "raw" / "funding").mkdir(parents=True)
    symbol_dir.mkdir(parents=True)
    membership_file = root / "membership.csv"

    pd.DataFrame([{"symbol": "AAAUSDT", "asset_filter_pass": True}]).to_csv(
        root / "data" / "processed" / "asset_eligible_historical_data_universe_1h.csv",
        index=False,
    )
    pd.DataFrame(
        [
            {
                "TopN": 80,
                "symbol": "AAAUSDT",
                "effective_start": "2026-01-01 00:00:00+00:00",
                "effective_end": "2026-07-01 00:00:00+00:00",
                "eligible": True,
            }
        ]
    ).to_csv(membership_file, index=False)

    index = pd.date_range("2026-01-01 00:00:00+00:00", periods=2, freq="h")
    pd.DataFrame(
        {
            "open_time_utc": index,
            "close": [10.0, 11.0],
            "quote_volume": [1000.0, 1100.0],
        }
    ).to_parquet(symbol_dir / "part.parquet")

    data = load_project_market_data(
        root,
        start=index[0],
        end=index[-1] + pd.Timedelta(hours=1),
        membership_file=membership_file,
        raw_klines_dir=external_klines,
    )

    assert data.close["AAAUSDT"].tolist() == [10.0, 11.0]
    assert data.quote_volume["AAAUSDT"].tolist() == [1000.0, 1100.0]


def test_load_project_market_data_accepts_comparison_package_csv_klines_and_membership(tmp_path) -> None:
    root = tmp_path / "project"
    external_klines = tmp_path / "comparison-package" / "input" / "usdm_hourly"
    (root / "data" / "processed").mkdir(parents=True)
    (root / "data" / "raw" / "funding").mkdir(parents=True)
    external_klines.mkdir(parents=True)
    universe_file = tmp_path / "comparison-package" / "input" / "symbols.csv"
    membership_file = tmp_path / "comparison-package" / "input" / "membership_normalized.csv"

    pd.DataFrame([{"symbol": "AAAUSDT"}, {"symbol": "OUTUSDT"}]).to_csv(universe_file, index=False)
    pd.DataFrame(
        [
            {
                "top_n": 80,
                "symbol": "AAAUSDT",
                "effective_start_utc": "2026-01-01T00:00:00Z",
                "effective_end_utc": "2026-07-01T00:00:00Z",
                "eligible": True,
            }
        ]
    ).to_csv(membership_file, index=False)

    index = pd.date_range("2026-01-01T00:00:00Z", periods=2, freq="h")
    for symbol, close in {"AAAUSDT": [10.0, 11.0], "OUTUSDT": [20.0, 21.0]}.items():
        pd.DataFrame(
            {
                "open_time_utc": index,
                "end_time_utc": index + pd.Timedelta(hours=1),
                "symbol": symbol,
                "close": close,
                "quote_volume": [1000.0, 1100.0],
                "funding_rate": [0.0, 0.0],
            }
        ).to_csv(external_klines / f"{symbol}.csv", index=False)

    data = load_project_market_data(
        root,
        start=index[0],
        end=index[-1] + pd.Timedelta(hours=1),
        universe_file=universe_file,
        membership_file=membership_file,
        raw_klines_dir=external_klines,
    )

    assert data.close.columns.tolist() == ["AAAUSDT", "OUTUSDT"]
    assert data.close["OUTUSDT"].tolist() == [20.0, 21.0]
    assert data.quote_volume["AAAUSDT"].tolist() == [1000.0, 1100.0]
    assert data.membership["TopN"].tolist() == [80]
    assert data.membership["effective_start"].tolist() == [pd.Timestamp("2026-01-01T00:00:00Z")]
