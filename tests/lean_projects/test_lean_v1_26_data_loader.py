from __future__ import annotations

import pandas as pd

from lean_projects.crypto_relative_momentum_v1_26.data_loader import load_project_market_data


def test_load_project_market_data_reads_isolated_raw_files(tmp_path) -> None:
    root = tmp_path
    (root / "data" / "processed").mkdir(parents=True)
    (root / "data" / "raw" / "klines" / "1h").mkdir(parents=True)
    (root / "data" / "raw" / "funding").mkdir(parents=True)
    report_dir = root / "reports" / "v1_point_in_time_market_cap_coincodex_historical_universe"
    report_dir.mkdir(parents=True)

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
                "合约": "AAAUSDT",
                "生效开始": "2026-01-01 00:00:00+00:00",
                "生效结束": "2026-07-01 00:00:00+00:00",
                "是否进入该半年交易池": True,
            }
        ]
    ).to_csv(report_dir / "半年度市值名单明细.csv", index=False)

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

    data = load_project_market_data(root, start=index[0], end=index[-1] + pd.Timedelta(hours=1))

    assert data.close.columns.tolist() == ["AAAUSDT"]
    assert data.close["AAAUSDT"].tolist() == [10.0, 11.0, 12.0]
    assert data.quote_volume["AAAUSDT"].tolist() == [1000.0, 1100.0, 1200.0]
    assert data.funding["AAAUSDT"].tolist() == [0.0, 0.0001, 0.0]
    assert data.membership["合约"].tolist() == ["AAAUSDT"]
