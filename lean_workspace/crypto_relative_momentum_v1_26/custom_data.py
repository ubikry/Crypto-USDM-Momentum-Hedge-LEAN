from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd

try:
    from AlgorithmImports import FileFormat, PythonData, SubscriptionDataSource, SubscriptionTransportMedium
except ImportError:  # pragma: no cover - fallback for local pytest outside LEAN runtime

    class PythonData:  # type: ignore[no-redef]
        Symbol: object
        Time: object
        EndTime: object
        Value: float

    class SubscriptionTransportMedium:  # type: ignore[no-redef]
        LocalFile = "LocalFile"

    class FileFormat:  # type: ignore[no-redef]
        Csv = "Csv"

    @dataclass(frozen=True)
    class SubscriptionDataSource:  # type: ignore[no-redef]
        source: str
        transport_medium: object
        file_format: object


def select_utc_timezone(timezones: object) -> object:
    timezone = getattr(timezones, "Utc", None)
    if timezone is None:
        timezone = getattr(timezones, "UTC", None)
    if timezone is None:
        raise AttributeError("QuantConnect TimeZones does not expose UTC")
    return timezone


try:
    from QuantConnect import TimeZones  # type: ignore

    UTC_DATA_TIMEZONE = select_utc_timezone(TimeZones)
except Exception:  # pragma: no cover - local pytest fallback
    UTC_DATA_TIMEZONE = "UTC"


class CrmUsdmHourlyBar(PythonData):
    """Binance USD-M 1h K 线自定义数据。"""

    OpenTimeUtc: pd.Timestamp
    EndTimeUtc: pd.Timestamp
    Close: float
    QuoteVolume: float
    FundingRate: float

    def DataTimeZone(self) -> object:  # noqa: N802 - LEAN API
        return UTC_DATA_TIMEZONE

    def GetSource(self, config: object, date: object, isLiveMode: bool) -> object:  # noqa: N802 - LEAN API
        symbol = symbol_value(getattr(config, "Symbol", ""))
        path = custom_data_root() / "usdm_hourly" / f"{symbol}.csv"
        return SubscriptionDataSource(
            str(path),
            SubscriptionTransportMedium.LocalFile,
            FileFormat.Csv,
        )

    def Reader(self, config: object, line: str, date: object, isLiveMode: bool) -> "CrmUsdmHourlyBar | None":  # noqa: N802 - LEAN API
        if not line or not line.strip():
            return None
        columns = next(csv.reader([line]))
        if not columns or columns[0] == "open_time_utc":
            return None
        if len(columns) < 6:
            raise ValueError(f"CRM hourly bar line must have 6 columns: {line}")

        open_time = parse_utc_timestamp(columns[0])
        end_time = parse_utc_timestamp(columns[1])
        symbol = columns[2].strip().upper() or symbol_value(getattr(config, "Symbol", ""))
        close = float(columns[3])
        quote_volume = float(columns[4])
        funding_rate = float(columns[5])

        data = CrmUsdmHourlyBar()
        data.Symbol = getattr(config, "Symbol", SimpleNamespace(Value=symbol)) if config is not None else SimpleNamespace(Value=symbol)
        if not symbol_value(data.Symbol):
            data.Symbol = SimpleNamespace(Value=symbol)
        data.OpenTimeUtc = open_time
        data.EndTimeUtc = end_time
        data.Time = to_lean_datetime(end_time)
        data.EndTime = to_lean_datetime(end_time)
        data.Value = close
        data.Close = close
        data.QuoteVolume = quote_volume
        data.FundingRate = funding_rate
        return data


def custom_data_root() -> Path:
    env_root = os.environ.get("CRM_LEAN_DATA_DIR")
    if env_root:
        return Path(env_root)
    try:
        from QuantConnect import Globals  # type: ignore

        return Path(Globals.DataFolder) / "custom" / "crypto-relative-momentum-v1-26"
    except Exception:
        return Path("data") / "custom" / "crypto-relative-momentum-v1-26"


def parse_utc_timestamp(value: str) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def to_lean_datetime(timestamp: pd.Timestamp) -> object:
    return parse_utc_timestamp(timestamp.isoformat()).to_pydatetime().replace(tzinfo=None)


def symbol_value(symbol: Any) -> str:
    return str(getattr(symbol, "Value", symbol)).upper()
