from __future__ import annotations

import io
import re

import pandas as pd
import requests


STANDARD_USDT_SYMBOL = re.compile(r"^[A-Z0-9]+USDT$")
MEMBERSHIP_COLUMNS = [
    "symbol",
    "effective_start",
    "effective_end",
    "eligible",
    "TopN",
    "snapshot_time_utc",
    "market_cap_usd",
    "market_cap_rank",
]


def build_membership_from_market_cap_export(
    market_caps: pd.DataFrame,
    top_n: int,
    end: pd.Timestamp | str,
) -> pd.DataFrame:
    if top_n <= 0:
        raise ValueError("top_n must be positive")
    end_utc = normalize_utc(end)
    frame = normalize_market_cap_frame(market_caps)
    filtered = frame[
        frame["symbol"].str.match(STANDARD_USDT_SYMBOL)
        & frame["market_cap_usd"].gt(0.0)
        & frame["market_cap_rank"].notna()
        & frame["universe_is_exact_for_date"]
        & frame["market_cap_rank"].le(top_n)
    ].copy()
    if filtered.empty:
        return pd.DataFrame(columns=MEMBERSHIP_COLUMNS)

    snapshot_dates = sorted(filtered["snapshot_time_utc"].drop_duplicates())
    next_by_snapshot = {
        snapshot: next_snapshot
        for snapshot, next_snapshot in zip(snapshot_dates, snapshot_dates[1:])
    }
    rows = []
    for row in filtered.sort_values(["snapshot_time_utc", "market_cap_rank"]).itertuples(index=False):
        effective_start = pd.Timestamp(row.snapshot_time_utc)
        effective_end = next_by_snapshot.get(effective_start, end_utc)
        if effective_end <= effective_start:
            continue
        rows.append(
            {
                "symbol": row.symbol,
                "effective_start": effective_start,
                "effective_end": effective_end,
                "eligible": True,
                "TopN": int(top_n),
                "snapshot_time_utc": effective_start,
                "market_cap_usd": float(row.market_cap_usd),
                "market_cap_rank": int(row.market_cap_rank),
            }
        )
    return pd.DataFrame(rows, columns=MEMBERSHIP_COLUMNS)


def fetch_market_cap_export_csv(
    base_url: str,
    market: str,
    start: str,
    end: str,
    frequency: str,
    timeout_seconds: int = 180,
) -> pd.DataFrame:
    url = f"{base_url.rstrip('/')}/api/v1/sources/binance/market-caps/export"
    params = {
        "market": market,
        "start": start,
        "end": end,
        "frequency": frequency,
        "asset_scope": "pure_crypto",
        "data_status": "ok",
        "require_positive_market_cap": "true",
        "format": "csv",
    }
    response = requests.get(url, params=params, timeout=timeout_seconds)
    response.raise_for_status()
    return pd.read_csv(io.StringIO(response.text))


def normalize_market_cap_frame(market_caps: pd.DataFrame) -> pd.DataFrame:
    required = {
        "date",
        "symbol",
        "market_cap_usd",
        "market_cap_rank",
        "universe_is_exact_for_date",
    }
    missing = sorted(required - set(market_caps.columns))
    if missing:
        raise ValueError(f"market caps missing columns: {', '.join(missing)}")
    frame = market_caps.copy()
    frame["symbol"] = frame["symbol"].astype(str).str.upper()
    frame["snapshot_time_utc"] = pd.to_datetime(frame["date"], utc=True)
    frame["market_cap_usd"] = pd.to_numeric(frame["market_cap_usd"], errors="coerce")
    frame["market_cap_rank"] = pd.to_numeric(frame["market_cap_rank"], errors="coerce")
    frame["universe_is_exact_for_date"] = parse_bool_series(frame["universe_is_exact_for_date"])
    return frame


def parse_bool_series(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series.fillna(False)
    normalized = series.fillna(False).astype(str).str.strip().str.lower()
    return normalized.isin(["true", "1", "yes", "y"])


def normalize_utc(value: pd.Timestamp | str) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")
