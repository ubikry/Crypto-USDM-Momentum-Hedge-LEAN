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
    raw_klines_dir: str | Path | None = None,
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
        raw_klines_dir=raw_klines_dir,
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
    frame = normalize_membership_schema(frame)
    for column in [
        "快照日期",
        "生效开始",
        "生效结束",
        "市值数据时间",
        "首根K线时间",
        "effective_start",
        "effective_end",
        "effective_start_utc",
        "effective_end_utc",
    ]:
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], utc=True)
    for column in ["是否属于TopN", "是否有本地K线", "是否半年度开始前已上市", "是否进入该半年交易池"]:
        if column in frame.columns:
            frame[column] = parse_bool_series(frame[column])
    if "eligible" in frame.columns:
        frame["eligible"] = parse_bool_series(frame["eligible"])
    if "TopN" in frame.columns:
        frame["TopN"] = pd.to_numeric(frame["TopN"], errors="coerce").astype("Int64")
    return frame


def normalize_membership_schema(frame: pd.DataFrame) -> pd.DataFrame:
    normalized = frame.copy()
    aliases = {
        "TopN": ["top_n"],
        "effective_start": ["effective_start_utc"],
        "effective_end": ["effective_end_utc"],
    }
    for target, candidates in aliases.items():
        if target in normalized.columns:
            continue
        for candidate in candidates:
            if candidate in normalized.columns:
                normalized[target] = normalized[candidate]
                break
    return normalized


def load_hourly_klines(
    symbols: list[str],
    raw_dir: Path,
    interval: str,
    raw_klines_dir: str | Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    close_columns: dict[str, pd.Series] = {}
    quote_volume_columns: dict[str, pd.Series] = {}
    kline_dir = Path(raw_klines_dir) if raw_klines_dir is not None else raw_dir / "klines" / interval
    for symbol in symbols:
        frame = read_symbol_kline_frame(kline_dir, symbol)
        if frame is None:
            continue
        volume_column = select_quote_volume_column(frame)
        if frame.empty or "close" not in frame.columns or volume_column is None:
            continue
        open_time = (
            pd.to_datetime(frame["open_time_utc"], utc=True)
            if "open_time_utc" in frame.columns
            else load_time_column(frame, "open_time", "open_time_ms")
        )
        indexed = frame.assign(open_time=open_time).set_index("open_time")
        close_columns[symbol] = indexed["close"].astype(float)
        quote_volume_columns[symbol] = indexed[volume_column].astype(float)

    if not close_columns:
        raise RuntimeError(f"No {interval} kline files found")
    close = pd.DataFrame(close_columns).sort_index().dropna(how="all")
    quote_volume = pd.DataFrame(quote_volume_columns).sort_index().reindex(index=close.index, columns=close.columns)
    return close, quote_volume


def read_symbol_kline_frame(kline_dir: Path, symbol: str) -> pd.DataFrame | None:
    flat_file = kline_dir / f"{symbol}.parquet"
    if flat_file.exists():
        return pd.read_parquet(flat_file)
    flat_csv = kline_dir / f"{symbol}.csv"
    if flat_csv.exists():
        return pd.read_csv(flat_csv)
    part_files = sorted((kline_dir / f"symbol={symbol}").glob("year=*/part.parquet"))
    if not part_files:
        return None
    return pd.concat((pd.read_parquet(path) for path in part_files), ignore_index=True)


def select_quote_volume_column(frame: pd.DataFrame) -> str | None:
    for column in ["quote_asset_volume", "quote_volume"]:
        if column in frame.columns:
            return column
    return None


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
