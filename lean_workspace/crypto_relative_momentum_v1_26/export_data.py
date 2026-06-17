from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class LeanCustomDatasetExport:
    root_dir: Path
    symbols_file: Path
    membership_file: Path
    hourly_files: list[Path]


def export_lean_custom_dataset(
    output_dir: str | Path,
    close: pd.DataFrame,
    quote_volume: pd.DataFrame,
    funding: pd.DataFrame,
    membership: pd.DataFrame,
) -> LeanCustomDatasetExport:
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    symbols_file = root / "symbols.csv"
    membership_file = root / "membership.csv"
    symbols = [str(symbol).upper() for symbol in close.columns]
    pd.DataFrame({"symbol": symbols}).to_csv(symbols_file, index=False)
    normalize_membership_for_lean(membership).to_csv(membership_file, index=False)
    hourly_files = export_hourly_bars(
        output_dir=root / "usdm_hourly",
        close=close,
        quote_volume=quote_volume,
        funding=funding,
    )
    return LeanCustomDatasetExport(
        root_dir=root,
        symbols_file=symbols_file,
        membership_file=membership_file,
        hourly_files=hourly_files,
    )


def export_hourly_bars(
    output_dir: str | Path,
    close: pd.DataFrame,
    quote_volume: pd.DataFrame,
    funding: pd.DataFrame,
) -> list[Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)

    close = normalize_index(close).sort_index()
    quote_volume = normalize_index(quote_volume).reindex(index=close.index, columns=close.columns)
    funding = normalize_index(funding).reindex(index=close.index, columns=close.columns, fill_value=0.0)

    written: list[Path] = []
    for symbol in close.columns:
        path = directory / f"{str(symbol).upper()}.csv"
        lines = ["open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate"]
        for timestamp, value in close[symbol].dropna().items():
            open_time = normalize_timestamp(pd.Timestamp(timestamp))
            end_time = open_time + pd.Timedelta(hours=1)
            lines.append(
                ",".join(
                    [
                        format_utc(open_time),
                        format_utc(end_time),
                        str(symbol).upper(),
                        str(float(value)),
                        str(float(quote_volume.loc[open_time, symbol])),
                        str(float(funding.loc[open_time, symbol])),
                    ]
                )
            )
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append(path)
    return written


def normalize_index(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    result.index = pd.DatetimeIndex([normalize_timestamp(pd.Timestamp(value)) for value in result.index])
    return result


def normalize_membership_for_lean(membership: pd.DataFrame) -> pd.DataFrame:
    result = membership.copy()
    rename_map = {
        "合约": "symbol",
        "生效开始": "effective_start",
        "生效结束": "effective_end",
        "是否进入该半年交易池": "eligible",
    }
    result = result.rename(columns={key: value for key, value in rename_map.items() if key in result.columns})
    for column in ["effective_start", "effective_end"]:
        if column in result.columns:
            result[column] = pd.to_datetime(result[column], utc=True).map(format_utc)
    if "symbol" in result.columns:
        result["symbol"] = result["symbol"].astype(str).str.upper()
    return result


def normalize_timestamp(value: pd.Timestamp) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def format_utc(timestamp: pd.Timestamp) -> str:
    return normalize_timestamp(timestamp).strftime("%Y-%m-%dT%H:%M:%SZ")
