from __future__ import annotations

import pandas as pd


def test_build_membership_from_market_cap_export_filters_and_builds_windows() -> None:
    from lean_projects.crypto_relative_momentum_v1_26.membership_builder import (
        build_membership_from_market_cap_export,
    )

    market_caps = pd.DataFrame(
        [
            {
                "date": "2020-01-01",
                "symbol": "BTCUSDT",
                "market_cap_usd": 100.0,
                "market_cap_rank": 1,
                "universe_is_exact_for_date": True,
            },
            {
                "date": "2020-01-01",
                "symbol": "ETHUSDT",
                "market_cap_usd": 80.0,
                "market_cap_rank": 2,
                "universe_is_exact_for_date": True,
            },
            {
                "date": "2020-01-01",
                "symbol": "BAD-USDT",
                "market_cap_usd": 70.0,
                "market_cap_rank": 3,
                "universe_is_exact_for_date": True,
            },
            {
                "date": "2020-01-01",
                "symbol": "ZEROUSDT",
                "market_cap_usd": 0.0,
                "market_cap_rank": 4,
                "universe_is_exact_for_date": True,
            },
            {
                "date": "2020-07-01",
                "symbol": "BNBUSDT",
                "market_cap_usd": 90.0,
                "market_cap_rank": 1,
                "universe_is_exact_for_date": True,
            },
            {
                "date": "2020-07-01",
                "symbol": "ETHUSDT",
                "market_cap_usd": 80.0,
                "market_cap_rank": 2,
                "universe_is_exact_for_date": True,
            },
            {
                "date": "2020-07-01",
                "symbol": "BTCUSDT",
                "market_cap_usd": 70.0,
                "market_cap_rank": 3,
                "universe_is_exact_for_date": True,
            },
            {
                "date": "2021-01-01",
                "symbol": "FUTUREUSDT",
                "market_cap_usd": 120.0,
                "market_cap_rank": 1,
                "universe_is_exact_for_date": False,
            },
        ]
    )

    membership = build_membership_from_market_cap_export(
        market_caps,
        top_n=2,
        end=pd.Timestamp("2021-01-01T00:00:00Z"),
    )

    assert membership.columns.tolist() == [
        "symbol",
        "effective_start",
        "effective_end",
        "eligible",
        "TopN",
        "snapshot_time_utc",
        "market_cap_usd",
        "market_cap_rank",
    ]
    assert membership["symbol"].tolist() == ["BTCUSDT", "ETHUSDT", "BNBUSDT", "ETHUSDT"]
    assert membership["effective_start"].astype(str).tolist() == [
        "2020-01-01 00:00:00+00:00",
        "2020-01-01 00:00:00+00:00",
        "2020-07-01 00:00:00+00:00",
        "2020-07-01 00:00:00+00:00",
    ]
    assert membership["effective_end"].astype(str).tolist() == [
        "2020-07-01 00:00:00+00:00",
        "2020-07-01 00:00:00+00:00",
        "2021-01-01 00:00:00+00:00",
        "2021-01-01 00:00:00+00:00",
    ]
    assert membership["eligible"].tolist() == [True, True, True, True]
    assert membership["TopN"].tolist() == [2, 2, 2, 2]
    assert membership["market_cap_rank"].tolist() == [1, 2, 1, 2]


def test_fetch_market_cap_export_csv_uses_strategy_safe_defaults(monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26.membership_builder import (
        fetch_market_cap_export_csv,
    )

    requests_seen = []

    class Response:
        text = "date,symbol,market_cap_usd,market_cap_rank,universe_is_exact_for_date\n2020-01-01,BTCUSDT,100,1,True\n"

        def raise_for_status(self) -> None:
            return None

    def fake_get(url, params, timeout):
        requests_seen.append((url, params, timeout))
        return Response()

    monkeypatch.setattr(
        "lean_projects.crypto_relative_momentum_v1_26.membership_builder.requests.get",
        fake_get,
    )

    frame = fetch_market_cap_export_csv(
        base_url="http://market-data.local/",
        market="futures_usdt_perpetual",
        start="2020-01-01",
        end="2020-07-01",
        frequency="semiannual",
    )

    assert frame["symbol"].tolist() == ["BTCUSDT"]
    assert requests_seen == [
        (
            "http://market-data.local/api/v1/sources/binance/market-caps/export",
            {
                "market": "futures_usdt_perpetual",
                "start": "2020-01-01",
                "end": "2020-07-01",
                "frequency": "semiannual",
                "asset_scope": "pure_crypto",
                "data_status": "ok",
                "require_positive_market_cap": "true",
                "format": "csv",
            },
            180,
        )
    ]
