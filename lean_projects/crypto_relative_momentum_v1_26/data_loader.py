from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd


@dataclass(frozen=True)
class ProjectMarketData:
    close: pd.DataFrame
    quote_volume: pd.DataFrame
    funding: pd.DataFrame
    universe: pd.DataFrame
    membership: pd.DataFrame


def load_project_market_data(
    project_root: str | Path,
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    interval: str = "1h",
    universe_file: str | Path | None = None,
    membership_file: str | Path | None = None,
) -> ProjectMarketData:
    root = Path(project_root)
    universe_path = Path(universe_file) if universe_file is not None else root / "data" / "processed" / "asset_eligible_historical_data_universe_1h.csv"
    membership_path = (
        Path(membership_file)
        if membership_file is not None
        else root / "reports" / "v1_point_in_time_market_cap_coincodex_historical_universe" / "半年度市值名单明细.csv"
    )
    if not universe_path.exists():
        raise RuntimeError(f"Universe file not found: {universe_path}")
    if not membership_path.exists():
        raise RuntimeError(f"Market-cap membership file not found: {membership_path}")

    universe = pd.read_csv(universe_path)
    if "asset_filter_pass" in universe.columns:
        universe = universe[parse_bool_series(universe["asset_filter_pass"])].copy()
    symbols = universe["symbol"].astype(str).str.upper().tolist()
    membership = read_membership(membership_path)
    close, quote_volume = load_hourly_klines(
        symbols=symbols,
        raw_dir=root / "data" / "raw",
        interval=interval,
    )
    start_utc = normalize_optional_timestamp(start)
    end_utc = normalize_optional_timestamp(end)
    if start_utc is not None:
        close = close[close.index >= start_utc]
    if end_utc is not None:
        close = close[close.index < end_utc]
    quote_volume = quote_volume.reindex(index=close.index, columns=close.columns)
    funding = load_hourly_funding(
        symbols=close.columns.tolist(),
        index=close.index,
        raw_dir=root / "data" / "raw",
    )
    return ProjectMarketData(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        universe=universe,
        membership=membership,
    )


def read_membership(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    for column in ["快照日期", "生效开始", "生效结束", "市值数据时间", "首根K线时间"]:
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], utc=True)
    for column in ["是否属于TopN", "是否有本地K线", "是否半年度开始前已上市", "是否进入该半年交易池"]:
        if column in frame.columns:
            frame[column] = parse_bool_series(frame[column])
    return frame


def load_hourly_klines(
    symbols: list[str],
    raw_dir: Path,
    interval: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    close_columns: dict[str, pd.Series] = {}
    quote_volume_columns: dict[str, pd.Series] = {}
    for symbol in symbols:
        path = raw_dir / "klines" / interval / f"{symbol}.parquet"
        if not path.exists():
            continue
        frame = pd.read_parquet(path)
        if frame.empty or "close" not in frame.columns or "quote_asset_volume" not in frame.columns:
            continue
        open_time = load_time_column(frame, "open_time", "open_time_ms")
        indexed = frame.assign(open_time=open_time).set_index("open_time")
        close_columns[symbol] = indexed["close"].astype(float)
        quote_volume_columns[symbol] = indexed["quote_asset_volume"].astype(float)

    if not close_columns:
        raise RuntimeError(f"No {interval} kline files found")
    close = pd.DataFrame(close_columns).sort_index().dropna(how="all")
    quote_volume = pd.DataFrame(quote_volume_columns).sort_index().reindex(index=close.index, columns=close.columns)
    return close, quote_volume


def load_hourly_funding(
    symbols: list[str],
    index: pd.DatetimeIndex,
    raw_dir: Path,
) -> pd.DataFrame:
    funding = pd.DataFrame(0.0, index=index, columns=symbols)
    for symbol in symbols:
        path = raw_dir / "funding" / f"{symbol}.parquet"
        if not path.exists():
            continue
        frame = pd.read_parquet(path)
        if frame.empty or "fundingRate" not in frame.columns:
            continue
        funding_time = load_time_column(frame, "funding_time", "fundingTime")
        hourly_rate = frame.assign(funding_time=funding_time).groupby(funding_time.dt.floor("h"))["fundingRate"].sum()
        funding[symbol] = hourly_rate.reindex(index, fill_value=0.0)
    return funding


def load_time_column(frame: pd.DataFrame, timestamp_column: str, millisecond_column: str) -> pd.Series:
    if timestamp_column in frame.columns:
        return pd.to_datetime(frame[timestamp_column], utc=True)
    if millisecond_column in frame.columns:
        return pd.to_datetime(frame[millisecond_column], unit="ms", utc=True)
    raise KeyError(f"Missing time column: {timestamp_column} or {millisecond_column}")


def parse_bool_series(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series.fillna(False)
    normalized = series.fillna(False).astype(str).str.strip().str.lower()
    return normalized.isin(["true", "1", "yes", "y"])


def normalize_optional_timestamp(value: pd.Timestamp | str | None) -> pd.Timestamp | None:
    if value is None:
        return None
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")
