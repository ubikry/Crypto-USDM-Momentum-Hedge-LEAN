from __future__ import annotations

import argparse
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Sequence

import pandas as pd

from .data_loader import load_project_market_data, load_time_column, read_membership
from .nautilus_validation import ValidationRuntimeConfig, run_validation_backtest, write_validation_report
from .strategy_runtime import build_v1_26_runner


def main(argv: Sequence[str] | None = None) -> dict[str, Path]:
    args = parse_args(argv)
    project_root = Path(args.project_root).resolve()
    report_dir = Path(args.report_dir).resolve()
    start = normalize_utc(args.start)
    end = normalize_utc(args.end)
    if end <= start:
        raise ValueError("--end must be later than --start")
    if args.runtime_build_node and not args.runtime_manifest_only:
        raise ValueError("--runtime-build-node requires --runtime-manifest-only")
    if args.runtime_node_smoke and not args.runtime_manifest_only:
        raise ValueError("--runtime-node-smoke requires --runtime-manifest-only")
    if args.use_existing_catalog and args.engine != "nautilus":
        raise ValueError("--use-existing-catalog requires --engine nautilus")

    if args.prepare_catalog_only:
        outputs = prepare_nautilus_catalog_from_raw_klines(
            project_root=project_root,
            report_dir=report_dir,
            catalog_path=args.nautilus_catalog_dir or report_dir / "catalog",
            raw_klines_dir=args.raw_klines_dir,
            start=start,
            end=end,
            interval=args.catalog_interval,
            symbols=parse_symbol_list(args.catalog_symbols),
            symbol_limit=args.symbol_limit,
            volume_column=args.catalog_volume_column,
            catalog_price_precision=args.catalog_price_precision,
            catalog_volume_precision=args.catalog_volume_precision,
            instrument_price_precision=args.instrument_price_precision,
            instrument_size_precision=args.instrument_size_precision,
        )
        print(f"Nautilus catalog preparation report: {report_dir}", flush=True)
        for name, path in outputs.items():
            print(f"{name}: {path}", flush=True)
        return outputs

    if args.prepare_membership_only:
        outputs = prepare_membership_from_market_caps(
            report_dir=report_dir,
            base_url=args.market_cap_base_url,
            market=args.membership_market,
            start=start,
            end=end,
            top_n=args.membership_top_n,
            frequency=args.membership_frequency,
            membership_output=args.membership_output or report_dir / "membership.csv",
        )
        print(f"Nautilus membership preparation report: {report_dir}", flush=True)
        for name, path in outputs.items():
            print(f"{name}: {path}", flush=True)
        return outputs

    if args.use_existing_catalog:
        if args.nautilus_catalog_dir is None:
            raise ValueError("--use-existing-catalog requires --nautilus-catalog-dir")
        if args.membership_file is None:
            raise ValueError("--use-existing-catalog requires --membership-file")
        outputs = run_existing_nautilus_catalog_backtest_report(
            report_dir=report_dir,
            catalog_path=args.nautilus_catalog_dir,
            membership_file=args.membership_file,
            start=start,
            end=end,
            initial_equity=args.initial_equity,
            fee_bps=args.fee_bps,
            market_top_n=args.market_top_n,
            liquidity_window_days=args.liquidity_window_days,
            symbol_limit=args.symbol_limit,
            execution_mode=args.execution_mode,
            submit_native_orders=args.submit_native_orders,
            oms_type=args.oms_type,
            execution_audit_dir=args.execution_audit_dir,
            runtime_mode=args.runtime_mode,
            allow_live=args.allow_live,
            symbol_whitelist=parse_symbol_list(args.symbol_whitelist),
            max_notional_usdt=args.max_notional_usdt,
            api_key_env=args.api_key_env,
            api_secret_env=args.api_secret_env,
        )
        print(f"Nautilus validation report: {report_dir}", flush=True)
        for name, path in outputs.items():
            print(f"{name}: {path}", flush=True)
        return outputs

    if args.prepare_data_readiness_only:
        if args.membership_file is None:
            raise ValueError("--prepare-data-readiness-only requires --membership-file")
        if args.catalog_manifest_file is None:
            raise ValueError("--prepare-data-readiness-only requires --catalog-manifest-file")
        outputs = prepare_data_readiness_report(
            report_dir=report_dir,
            membership_file=args.membership_file,
            catalog_manifest_file=args.catalog_manifest_file,
        )
        print(f"Nautilus data readiness report: {report_dir}", flush=True)
        for name, path in outputs.items():
            print(f"{name}: {path}", flush=True)
        return outputs

    if args.runtime_manifest_only:
        outputs = write_runtime_manifest(
            report_dir=report_dir,
            runtime_mode=args.runtime_mode,
            allow_live=args.allow_live,
            symbol_whitelist=parse_symbol_list(args.symbol_whitelist),
            max_notional_usdt=args.max_notional_usdt,
            api_key_env=args.api_key_env,
            api_secret_env=args.api_secret_env,
            environment=os.environ,
            initial_equity=args.initial_equity,
            fee_bps=args.fee_bps,
            market_top_n=args.market_top_n,
            liquidity_window_days=args.liquidity_window_days,
            runtime_node_smoke=args.runtime_node_smoke,
            runtime_build_node=args.runtime_build_node,
        )
        print(f"Nautilus validation report: {report_dir}", flush=True)
        for name, path in outputs.items():
            print(f"{name}: {path}", flush=True)
        return outputs

    data = load_project_market_data(
        project_root,
        start=start,
        end=end,
        universe_file=args.universe_file,
        membership_file=args.membership_file,
        raw_klines_dir=args.raw_klines_dir,
    )
    if args.engine == "nautilus":
        outputs = run_nautilus_catalog_backtest_report(
            data=data,
            report_dir=report_dir,
            catalog_path=args.nautilus_catalog_dir,
            start=start,
            end=end,
            initial_equity=args.initial_equity,
            fee_bps=args.fee_bps,
            market_top_n=args.market_top_n,
            liquidity_window_days=args.liquidity_window_days,
            symbol_limit=args.symbol_limit,
            execution_mode=args.execution_mode,
            submit_native_orders=args.submit_native_orders,
            oms_type=args.oms_type,
            execution_audit_dir=args.execution_audit_dir,
            catalog_price_precision=args.catalog_price_precision,
            catalog_volume_precision=args.catalog_volume_precision,
            instrument_price_precision=args.instrument_price_precision,
            instrument_size_precision=args.instrument_size_precision,
            runtime_mode=args.runtime_mode,
            allow_live=args.allow_live,
            symbol_whitelist=parse_symbol_list(args.symbol_whitelist),
            max_notional_usdt=args.max_notional_usdt,
            api_key_env=args.api_key_env,
            api_secret_env=args.api_secret_env,
        )
    else:
        outputs = run_nautilus_validation_report(
            data=data,
            report_dir=report_dir,
            start=start,
            end=end,
            initial_equity=args.initial_equity,
            fee_bps=args.fee_bps,
            market_top_n=args.market_top_n,
            liquidity_window_days=args.liquidity_window_days,
            reference_equity_curve_file=args.reference_equity_curve_file,
        )
    print(f"Nautilus validation report: {report_dir}", flush=True)
    for name, path in outputs.items():
        print(f"{name}: {path}", flush=True)
    return outputs


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the NautilusTrader validation backtest flow.")
    parser.add_argument("--engine", choices=["internal", "nautilus"], default="internal")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--report-dir", type=Path, default=Path("reports/nautilus_validation_backtest"))
    parser.add_argument("--start", default="2024-01-01T00:00:00Z")
    parser.add_argument("--end", default="2026-06-06T06:00:00Z")
    parser.add_argument("--universe-file", type=Path, default=None)
    parser.add_argument("--membership-file", type=Path, default=None)
    parser.add_argument("--reference-equity-curve-file", type=Path, default=None)
    parser.add_argument("--initial-equity", type=float, default=2_000.0)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--market-top-n", type=int, default=80)
    parser.add_argument("--liquidity-window-days", type=int, default=300)
    parser.add_argument("--nautilus-catalog-dir", type=Path, default=None)
    parser.add_argument("--use-existing-catalog", action="store_true")
    parser.add_argument("--symbol-limit", type=int, default=40)
    parser.add_argument("--execution-mode", choices=["simulated", "native"], default="simulated")
    parser.add_argument("--submit-native-orders", action="store_true")
    parser.add_argument("--oms-type", choices=["NETTING", "HEDGING"], default="HEDGING")
    parser.add_argument("--execution-audit-dir", type=Path, default=None)
    parser.add_argument("--catalog-price-precision", type=int, default=8)
    parser.add_argument("--catalog-volume-precision", type=int, default=3)
    parser.add_argument("--instrument-price-precision", type=int, default=8)
    parser.add_argument("--instrument-size-precision", type=int, default=3)
    parser.add_argument("--runtime-mode", choices=["backtest", "sandbox", "live"], default="backtest")
    parser.add_argument("--runtime-manifest-only", action="store_true")
    parser.add_argument("--runtime-node-smoke", action="store_true")
    parser.add_argument("--runtime-build-node", action="store_true")
    parser.add_argument("--prepare-catalog-only", action="store_true")
    parser.add_argument("--raw-klines-dir", type=Path, default=None)
    parser.add_argument("--catalog-interval", default="1h")
    parser.add_argument("--catalog-symbols", default=None)
    parser.add_argument("--catalog-volume-column", default="quote_asset_volume")
    parser.add_argument("--prepare-membership-only", action="store_true")
    parser.add_argument("--market-cap-base-url", default="http://72.60.104.97:5006")
    parser.add_argument("--membership-market", default="futures_usdt_perpetual")
    parser.add_argument("--membership-top-n", type=int, default=80)
    parser.add_argument("--membership-frequency", default="semiannual")
    parser.add_argument("--membership-output", type=Path, default=None)
    parser.add_argument("--prepare-data-readiness-only", action="store_true")
    parser.add_argument("--catalog-manifest-file", type=Path, default=None)
    parser.add_argument("--allow-live", action="store_true")
    parser.add_argument("--symbol-whitelist", default=None)
    parser.add_argument("--max-notional-usdt", type=float, default=None)
    parser.add_argument("--api-key-env", default=None)
    parser.add_argument("--api-secret-env", default=None)
    return parser.parse_args(argv)


def run_nautilus_validation_report(
    data: object,
    report_dir: str | Path,
    start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    initial_equity: float,
    fee_bps: float,
    market_top_n: int,
    liquidity_window_days: int,
    reference_equity_curve_file: str | Path | None = None,
) -> dict[str, Path]:
    start_utc = normalize_utc(start)
    end_utc = normalize_utc(end)
    if end_utc <= start_utc:
        raise ValueError("end must be later than start")
    close = slice_frame(data.close, start_utc, end_utc)
    quote_volume = slice_frame(data.quote_volume, start_utc, end_utc).reindex(
        index=close.index,
        columns=close.columns,
    )
    funding = slice_frame(data.funding, start_utc, end_utc).reindex(
        index=close.index,
        columns=close.columns,
        fill_value=0.0,
    )
    runner = build_v1_26_runner(
        fee_bps=fee_bps,
        market_top_n=market_top_n,
        liquidity_window_days=liquidity_window_days,
    )
    result = run_validation_backtest(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        membership=data.membership,
        runner=runner,
        initial_equity=initial_equity,
        portfolio_values=load_reference_equity_curve(reference_equity_curve_file),
    )
    return write_validation_report(result, report_dir)


def load_reference_equity_curve(path: str | Path | None) -> dict[pd.Timestamp, float]:
    if path is None:
        return {}
    frame = pd.read_csv(path)
    if frame.empty:
        return {}
    time_column = first_existing_column(
        frame,
        ["time_utc", "time", "timestamp", "datetime", "rebalance_time_utc", "时间"],
        fallback_position=0,
    )
    equity_column = first_existing_column(
        frame,
        ["equity", "portfolio_value", "value", "权益"],
        fallback_position=1,
    )
    timestamps = pd.to_datetime(frame[time_column], utc=True, errors="coerce")
    values = pd.to_numeric(frame[equity_column], errors="coerce")
    return {
        normalize_utc(timestamp): float(value)
        for timestamp, value in zip(timestamps, values)
        if pd.notna(timestamp) and pd.notna(value)
    }


def first_existing_column(frame: pd.DataFrame, names: list[str], fallback_position: int) -> str:
    for name in names:
        if name in frame.columns:
            return name
    if len(frame.columns) <= fallback_position:
        raise ValueError(f"expected at least {fallback_position + 1} columns")
    return str(frame.columns[fallback_position])


def prepare_membership_from_market_caps(
    report_dir: str | Path,
    base_url: str,
    market: str,
    start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    top_n: int,
    frequency: str,
    membership_output: str | Path,
) -> dict[str, Path]:
    from . import membership_builder

    start_utc = normalize_utc(start)
    end_utc = normalize_utc(end)
    if end_utc <= start_utc:
        raise ValueError("end must be later than start")

    report_path = Path(report_dir).resolve()
    report_path.mkdir(parents=True, exist_ok=True)
    output_path = Path(membership_output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    market_caps = membership_builder.fetch_market_cap_export_csv(
        base_url=base_url,
        market=market,
        start=start_utc.date().isoformat(),
        end=end_utc.date().isoformat(),
        frequency=frequency,
    )
    membership = membership_builder.build_membership_from_market_cap_export(
        market_caps,
        top_n=top_n,
        end=end_utc,
    )
    membership.to_csv(output_path, index=False)

    summary_path = report_path / "membership-summary.json"
    summary = {
        "base_url": base_url,
        "market": market,
        "start": start_utc.isoformat(),
        "end": end_utc.isoformat(),
        "frequency": frequency,
        "top_n": int(top_n),
        "source_rows": int(len(market_caps)),
        "rows": int(len(membership)),
        "symbols": int(membership["symbol"].nunique()) if not membership.empty else 0,
        "snapshots": int(membership["snapshot_time_utc"].nunique()) if not membership.empty else 0,
        "membership": str(output_path),
    }
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return {
        "membership": output_path,
        "membership_summary": summary_path,
    }


def prepare_data_readiness_report(
    report_dir: str | Path,
    membership_file: str | Path,
    catalog_manifest_file: str | Path,
) -> dict[str, Path]:
    from .data_readiness import write_data_readiness_report

    membership = pd.read_csv(membership_file)
    catalog_manifest = pd.read_csv(catalog_manifest_file)
    return write_data_readiness_report(
        membership=membership,
        catalog_manifest=catalog_manifest,
        report_dir=report_dir,
    )


def prepare_nautilus_catalog_from_raw_klines(
    project_root: str | Path,
    report_dir: str | Path,
    catalog_path: str | Path,
    start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    interval: str = "1h",
    symbols: list[str] | None = None,
    symbol_limit: int | None = None,
    volume_column: str = "quote_asset_volume",
    raw_klines_dir: str | Path | None = None,
    catalog_price_precision: int = 8,
    catalog_volume_precision: int = 3,
    instrument_price_precision: int = 8,
    instrument_size_precision: int = 3,
) -> dict[str, Path]:
    from . import nautilus_validation

    if interval != "1h":
        raise ValueError("catalog preparation currently supports --catalog-interval 1h only")
    if not getattr(nautilus_validation, "HAS_NAUTILUS", False):
        raise RuntimeError("catalog preparation requires nautilus_trader to be installed")

    start_utc = normalize_utc(start)
    end_utc = normalize_utc(end)
    if end_utc <= start_utc:
        raise ValueError("end must be later than start")

    root = Path(project_root).resolve()
    report_path = Path(report_dir).resolve()
    report_path.mkdir(parents=True, exist_ok=True)
    catalog = Path(catalog_path).resolve()
    kline_dir = (
        Path(raw_klines_dir).resolve()
        if raw_klines_dir is not None
        else root / "data" / "raw" / "klines" / interval
    )
    if not kline_dir.exists():
        raise RuntimeError(f"raw kline directory not found: {kline_dir}")

    selected_symbols = normalize_catalog_symbols(symbols, kline_dir, symbol_limit)
    if not selected_symbols:
        raise RuntimeError(f"no kline symbols selected from {kline_dir}")

    bar_frames: list[pd.DataFrame] = []
    manifest_rows: list[dict[str, object]] = []
    for symbol in selected_symbols:
        symbol_bars, manifest_row = read_raw_kline_symbol_bars(
            kline_dir=kline_dir,
            symbol=symbol,
            start=start_utc,
            end=end_utc,
            volume_column=volume_column,
        )
        manifest_rows.append(manifest_row)
        if not symbol_bars.empty:
            bar_frames.append(symbol_bars)

    if not bar_frames:
        raise RuntimeError("no bars found in selected window")

    bars_frame = pd.concat(bar_frames, ignore_index=True)
    daily_bars_frame = build_daily_ohlcv_bars(bars_frame)
    written_hourly_bars = nautilus_validation.write_ohlcv_bars_to_nautilus_catalog(
        catalog_path=catalog,
        bars_frame=bars_frame,
        price_precision=catalog_price_precision,
        volume_precision=catalog_volume_precision,
    )
    written_daily_bars = nautilus_validation.write_ohlcv_bars_to_nautilus_catalog(
        catalog_path=catalog,
        bars_frame=daily_bars_frame,
        bar_spec="1-DAY",
        price_precision=catalog_price_precision,
        volume_precision=catalog_volume_precision,
    )
    daily_counts = daily_bars_frame.groupby("symbol").size().to_dict()
    for row in manifest_rows:
        row["daily_bar_count"] = int(daily_counts.get(str(row["symbol"]), 0))
    symbols_with_data = [
        str(row["symbol"])
        for row in manifest_rows
        if int(row["bar_count"]) > 0
    ]
    instrument_count = nautilus_validation.write_instruments_to_nautilus_catalog(
        catalog_path=catalog,
        instruments=[
            nautilus_validation.create_binance_usdt_perpetual_instrument(
                symbol,
                price_precision=instrument_price_precision,
                size_precision=instrument_size_precision,
            )
            for symbol in symbols_with_data
        ],
    )

    manifest_file = report_path / "catalog-manifest.csv"
    summary_file = report_path / "catalog-summary.json"
    pd.DataFrame(manifest_rows).to_csv(manifest_file, index=False)
    summary = {
        "catalog": str(catalog),
        "raw_klines_dir": str(kline_dir),
        "interval": interval,
        "start": start_utc.isoformat(),
        "end": end_utc.isoformat(),
        "symbol_count": len(symbols_with_data),
        "requested_symbol_count": len(selected_symbols),
        "hourly_bar_count": int(written_hourly_bars),
        "daily_bar_count": int(written_daily_bars),
        "total_bars": int(written_hourly_bars + written_daily_bars),
        "instrument_count": int(instrument_count),
        "bar_type_count": len(symbols_with_data) * 2,
        "volume_column": volume_column,
        "nautilus_quote_volume_scale": float(nautilus_validation.NAUTILUS_QUOTE_VOLUME_SCALE),
    }
    summary_file.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return {
        "catalog": catalog,
        "catalog_manifest": manifest_file,
        "catalog_summary": summary_file,
    }


def build_daily_ohlcv_bars(bars_frame: pd.DataFrame) -> pd.DataFrame:
    if bars_frame.empty:
        return pd.DataFrame(columns=["timestamp", "symbol", "open", "high", "low", "close", "volume"])
    normalized = bars_frame.copy()
    normalized["timestamp"] = pd.to_datetime(normalized["timestamp"], utc=True)
    normalized["symbol"] = normalized["symbol"].astype(str).str.upper()
    normalized = normalized.sort_values(["symbol", "timestamp"])
    normalized["daily_timestamp"] = normalized["timestamp"].dt.floor("D")
    daily = (
        normalized.groupby(["symbol", "daily_timestamp"], sort=True)
        .agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
        )
        .reset_index()
        .rename(columns={"daily_timestamp": "timestamp"})
    )
    return daily[["timestamp", "symbol", "open", "high", "low", "close", "volume"]]


def normalize_catalog_symbols(
    symbols: list[str] | None,
    kline_dir: Path,
    symbol_limit: int | None,
) -> list[str]:
    if symbols is None:
        flat_symbols = {path.stem.upper() for path in kline_dir.glob("*.parquet")}
        partitioned_symbols = {
            path.name.split("=", 1)[1].upper()
            for path in kline_dir.glob("symbol=*")
            if path.is_dir() and "=" in path.name
        }
        selected = sorted(flat_symbols | partitioned_symbols)
    else:
        selected = []
        seen = set()
        for symbol in symbols:
            normalized = str(symbol).strip().upper()
            if normalized and normalized not in seen:
                seen.add(normalized)
                selected.append(normalized)
    if symbol_limit is not None and symbol_limit > 0:
        return selected[:symbol_limit]
    return selected


def read_raw_kline_symbol_bars(
    kline_dir: Path,
    symbol: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    volume_column: str,
) -> tuple[pd.DataFrame, dict[str, object]]:
    flat_file = kline_dir / f"{symbol}.parquet"
    if flat_file.exists():
        return read_raw_kline_bars(
            frame=pd.read_parquet(flat_file),
            symbol=symbol,
            source_path=flat_file,
            start=start,
            end=end,
            volume_column=volume_column,
        )

    symbol_dir = kline_dir / f"symbol={symbol}"
    part_files = sorted(symbol_dir.glob("year=*/part.parquet"))
    if not part_files:
        raise RuntimeError(f"kline file not found for {symbol}: {flat_file} or {symbol_dir}\\year=*\\part.parquet")

    frame = pd.concat((pd.read_parquet(path) for path in part_files), ignore_index=True)
    return read_raw_kline_bars(
        frame=frame,
        symbol=symbol,
        source_path=symbol_dir,
        start=start,
        end=end,
        volume_column=volume_column,
    )


def read_raw_kline_bars(
    frame: pd.DataFrame,
    symbol: str,
    source_path: Path,
    start: pd.Timestamp,
    end: pd.Timestamp,
    volume_column: str,
) -> tuple[pd.DataFrame, dict[str, object]]:
    required = ["open", "high", "low", "close", volume_column]
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(f"{source_path} missing columns: {', '.join(missing)}")

    timestamps = (
        pd.to_datetime(frame["open_time_utc"], utc=True)
        if "open_time_utc" in frame.columns
        else load_time_column(frame, "open_time", "open_time_ms")
    )
    indexed = (
        frame.assign(timestamp=pd.to_datetime(timestamps, utc=True))
        .set_index("timestamp")
        .sort_index()
    )
    window = indexed[(indexed.index >= start) & (indexed.index < end)]
    before_drop_count = len(window)
    clean = window.dropna(subset=required)
    dropped_count = before_drop_count - len(clean)
    bars = pd.DataFrame(
        {
            "timestamp": clean.index,
            "symbol": symbol,
            "open": clean["open"].astype(float).to_numpy(),
            "high": clean["high"].astype(float).to_numpy(),
            "low": clean["low"].astype(float).to_numpy(),
            "close": clean["close"].astype(float).to_numpy(),
            "volume": clean[volume_column].astype(float).to_numpy(),
        }
    )
    first_timestamp = clean.index[0].isoformat() if not clean.empty else ""
    last_timestamp = clean.index[-1].isoformat() if not clean.empty else ""
    manifest_row = {
        "symbol": symbol,
        "source_file": str(source_path),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "first_timestamp_utc": first_timestamp,
        "last_timestamp_utc": last_timestamp,
        "bar_count": int(len(clean)),
        "dropped_row_count": int(dropped_count),
        "volume_column": volume_column,
    }
    return bars, manifest_row


def run_nautilus_catalog_backtest_report(
    data: object,
    report_dir: str | Path,
    catalog_path: str | Path | None,
    start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    initial_equity: float,
    fee_bps: float,
    market_top_n: int,
    liquidity_window_days: int,
    symbol_limit: int | None,
    execution_mode: str,
    submit_native_orders: bool,
    oms_type: str,
    execution_audit_dir: str | Path | None = None,
    catalog_price_precision: int = 8,
    catalog_volume_precision: int = 3,
    instrument_price_precision: int = 8,
    instrument_size_precision: int = 3,
    runtime_mode: str = "backtest",
    allow_live: bool = False,
    symbol_whitelist: list[str] | None = None,
    max_notional_usdt: float | None = None,
    api_key_env: str | None = None,
    api_secret_env: str | None = None,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Path]:
    from . import nautilus_validation

    start_utc = normalize_utc(start)
    end_utc = normalize_utc(end)
    if end_utc <= start_utc:
        raise ValueError("end must be later than start")
    if submit_native_orders and execution_mode != "native":
        raise ValueError("submit_native_orders requires execution_mode='native'")

    report_path = Path(report_dir).resolve()
    report_path.mkdir(parents=True, exist_ok=True)
    runtime_gate_file = report_path / "runtime-gate.csv"
    runtime_gate = evaluate_runtime_gate(
        mode=runtime_mode,
        allow_live=allow_live,
        symbol_whitelist=symbol_whitelist,
        max_notional_usdt=max_notional_usdt,
        api_key_env=api_key_env,
        api_secret_env=api_secret_env,
        environment=environment if environment is not None else os.environ,
        path=runtime_gate_file,
    )
    if not runtime_gate.is_ready:
        raise RuntimeError(f"runtime gate blocked: {'; '.join(runtime_gate.reasons)}")

    if not getattr(nautilus_validation, "HAS_NAUTILUS", False):
        raise RuntimeError("--engine nautilus requires nautilus_trader to be installed")

    catalog = Path(catalog_path).resolve() if catalog_path is not None else report_path / "catalog"
    audit_dir = (
        Path(execution_audit_dir).resolve()
        if execution_audit_dir is not None
        else report_path / "execution-audit"
    )

    close = slice_frame(data.close, start_utc, end_utc)
    if close.empty:
        raise ValueError("no close data in selected window")
    symbols = select_symbols(close.columns, symbol_limit)
    if not symbols:
        raise ValueError("no symbols selected")
    close = close.loc[:, symbols]
    quote_volume = slice_frame(data.quote_volume, start_utc, end_utc).reindex(
        index=close.index,
        columns=symbols,
        fill_value=0.0,
    )

    membership_file = report_path / "nautilus-membership.csv"
    membership = filter_membership_symbols(data.membership, symbols)
    if symbol_limit is not None and symbol_limit > 0 and "TopN" in membership.columns:
        membership = membership.assign(TopN=int(market_top_n))
    membership.to_csv(membership_file, index=False)

    nautilus_validation.write_bars_to_nautilus_catalog(
        catalog_path=catalog,
        close=close,
        quote_volume=quote_volume,
        price_precision=catalog_price_precision,
        volume_precision=catalog_volume_precision,
    )
    daily_close = close.resample("1D").last().dropna(how="all")
    daily_quote_volume = quote_volume.resample("1D").sum(min_count=1).reindex(
        index=daily_close.index,
        columns=daily_close.columns,
        fill_value=0.0,
    )
    nautilus_validation.write_bars_to_nautilus_catalog(
        catalog_path=catalog,
        close=daily_close,
        quote_volume=daily_quote_volume,
        bar_spec="1-DAY",
        price_precision=catalog_price_precision,
        volume_precision=catalog_volume_precision,
    )
    nautilus_validation.write_instruments_to_nautilus_catalog(
        catalog_path=catalog,
        instruments=[
            nautilus_validation.create_binance_usdt_perpetual_instrument(
                symbol,
                price_precision=instrument_price_precision,
                size_precision=instrument_size_precision,
            )
            for symbol in symbols
        ],
    )
    bar_types = [
        f"{symbol}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"
        for symbol in symbols
    ]
    config = nautilus_validation.build_nautilus_backtest_run_config(
        catalog_path=str(catalog),
        expected_symbols=symbols,
        bar_types=bar_types,
        membership_file=str(membership_file),
        start=start_utc.isoformat(),
        end=end_utc.isoformat(),
        initial_equity=initial_equity,
        fee_bps=fee_bps,
        market_top_n=market_top_n,
        liquidity_window_days=liquidity_window_days,
        execution_mode=execution_mode,
        submit_native_orders=submit_native_orders,
        oms_type=oms_type,
        execution_audit_dir=str(audit_dir),
        validation_report_dir=str(report_path),
    )
    run = nautilus_validation.run_nautilus_backtest_node_with_engines([config])
    results = run.results
    summary_file = report_path / "nautilus-backtest-summary.csv"
    write_nautilus_backtest_summary(results, summary_file)
    framework_outputs = nautilus_validation.write_nautilus_framework_reports(
        results=results,
        engines=run.engines,
        output_dir=report_path / "framework",
    )

    outputs = {
        "backtest_summary": summary_file,
        "membership": membership_file,
        "catalog": catalog,
        "runtime_gate": runtime_gate_file,
    }
    outputs.update({f"framework_{name}": path for name, path in framework_outputs.items()})
    validation_summary = report_path / "validation-summary.csv"
    validation_decisions = report_path / "validation-decisions.csv"
    validation_orders = report_path / "validation-orders.csv"
    if validation_summary.exists():
        outputs["summary"] = validation_summary
    if validation_decisions.exists():
        outputs["decisions"] = validation_decisions
    if validation_orders.exists():
        outputs["orders"] = validation_orders
    order_events = audit_dir / "order_events.csv"
    position_events = audit_dir / "position_events.csv"
    if order_events.exists():
        outputs["order_events"] = order_events
    if position_events.exists():
        outputs["position_events"] = position_events
    return outputs


def run_existing_nautilus_catalog_backtest_report(
    report_dir: str | Path,
    catalog_path: str | Path,
    membership_file: str | Path,
    start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    initial_equity: float,
    fee_bps: float,
    market_top_n: int,
    liquidity_window_days: int,
    symbol_limit: int | None,
    execution_mode: str,
    submit_native_orders: bool,
    oms_type: str,
    execution_audit_dir: str | Path | None = None,
    runtime_mode: str = "backtest",
    allow_live: bool = False,
    symbol_whitelist: list[str] | None = None,
    max_notional_usdt: float | None = None,
    api_key_env: str | None = None,
    api_secret_env: str | None = None,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Path]:
    from . import nautilus_validation

    start_utc = normalize_utc(start)
    end_utc = normalize_utc(end)
    if end_utc <= start_utc:
        raise ValueError("end must be later than start")
    if submit_native_orders and execution_mode != "native":
        raise ValueError("submit_native_orders requires execution_mode='native'")

    report_path = Path(report_dir).resolve()
    report_path.mkdir(parents=True, exist_ok=True)
    runtime_gate_file = report_path / "runtime-gate.csv"
    runtime_gate = evaluate_runtime_gate(
        mode=runtime_mode,
        allow_live=allow_live,
        symbol_whitelist=symbol_whitelist,
        max_notional_usdt=max_notional_usdt,
        api_key_env=api_key_env,
        api_secret_env=api_secret_env,
        environment=environment if environment is not None else os.environ,
        path=runtime_gate_file,
    )
    if not runtime_gate.is_ready:
        raise RuntimeError(f"runtime gate blocked: {'; '.join(runtime_gate.reasons)}")
    if not getattr(nautilus_validation, "HAS_NAUTILUS", False):
        raise RuntimeError("--engine nautilus requires nautilus_trader to be installed")

    membership_path = Path(membership_file).resolve()
    membership = read_membership(membership_path)
    symbols = select_membership_symbols(membership, market_top_n=market_top_n, symbol_limit=symbol_limit)
    if not symbols:
        raise ValueError("membership file did not select any symbols")

    audit_dir = (
        Path(execution_audit_dir).resolve()
        if execution_audit_dir is not None
        else report_path / "execution-audit"
    )
    bar_types = [
        f"{symbol}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"
        for symbol in symbols
    ]
    config = nautilus_validation.build_nautilus_backtest_run_config(
        catalog_path=str(Path(catalog_path).resolve()),
        expected_symbols=symbols,
        bar_types=bar_types,
        membership_file=str(membership_path),
        start=start_utc.isoformat(),
        end=end_utc.isoformat(),
        initial_equity=initial_equity,
        fee_bps=fee_bps,
        market_top_n=market_top_n,
        liquidity_window_days=liquidity_window_days,
        execution_mode=execution_mode,
        submit_native_orders=submit_native_orders,
        oms_type=oms_type,
        execution_audit_dir=str(audit_dir),
        validation_report_dir=str(report_path),
    )
    run = nautilus_validation.run_nautilus_backtest_node_with_engines([config])
    results = run.results
    summary_file = report_path / "nautilus-backtest-summary.csv"
    write_nautilus_backtest_summary(results, summary_file)
    framework_outputs = nautilus_validation.write_nautilus_framework_reports(
        results=results,
        engines=run.engines,
        output_dir=report_path / "framework",
    )
    outputs = {
        "backtest_summary": summary_file,
        "membership": membership_path,
        "catalog": Path(catalog_path).resolve(),
        "runtime_gate": runtime_gate_file,
    }
    outputs.update({f"framework_{name}": path for name, path in framework_outputs.items()})
    validation_summary = report_path / "validation-summary.csv"
    validation_decisions = report_path / "validation-decisions.csv"
    validation_orders = report_path / "validation-orders.csv"
    if validation_summary.exists():
        outputs["summary"] = validation_summary
    if validation_decisions.exists():
        outputs["decisions"] = validation_decisions
    if validation_orders.exists():
        outputs["orders"] = validation_orders
    order_events = audit_dir / "order_events.csv"
    position_events = audit_dir / "position_events.csv"
    if order_events.exists():
        outputs["order_events"] = order_events
    if position_events.exists():
        outputs["position_events"] = position_events
    return outputs


def evaluate_runtime_gate(
    mode: str,
    allow_live: bool,
    symbol_whitelist: list[str] | None,
    max_notional_usdt: float | None,
    api_key_env: str | None,
    api_secret_env: str | None,
    environment: Mapping[str, str],
    path: str | Path,
):
    config = ValidationRuntimeConfig(
        mode=mode,
        allow_live=allow_live,
        symbol_whitelist=symbol_whitelist,
        max_notional_usdt=max_notional_usdt,
        api_key_env=api_key_env,
        api_secret_env=api_secret_env,
    )
    gate = config.evaluate(environment)
    write_runtime_gate_rows(mode=mode, gate=gate, path=Path(path))
    return gate


def write_runtime_gate_report(
    mode: str,
    allow_live: bool,
    symbol_whitelist: list[str] | None,
    max_notional_usdt: float | None,
    api_key_env: str | None,
    api_secret_env: str | None,
    environment: Mapping[str, str],
    path: str | Path,
) -> Path:
    evaluate_runtime_gate(
        mode=mode,
        allow_live=allow_live,
        symbol_whitelist=symbol_whitelist,
        max_notional_usdt=max_notional_usdt,
        api_key_env=api_key_env,
        api_secret_env=api_secret_env,
        environment=environment,
        path=path,
    )
    return Path(path)


def write_runtime_gate_rows(mode: str, gate: object, path: Path) -> None:
    reasons = list(getattr(gate, "reasons", [])) or [""]
    rows = [
        {
            "mode": mode,
            "is_ready": bool(getattr(gate, "is_ready", False)),
            "reason": reason,
        }
        for reason in reasons
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


def write_runtime_manifest(
    report_dir: str | Path,
    runtime_mode: str,
    allow_live: bool,
    symbol_whitelist: list[str] | None,
    max_notional_usdt: float | None,
    api_key_env: str | None,
    api_secret_env: str | None,
    environment: Mapping[str, str],
    initial_equity: float = 2_000.0,
    fee_bps: float = 5.0,
    market_top_n: int = 80,
    liquidity_window_days: int = 300,
    runtime_node_smoke: bool = False,
    runtime_build_node: bool = False,
) -> dict[str, Path]:
    report_path = Path(report_dir).resolve()
    report_path.mkdir(parents=True, exist_ok=True)
    runtime_gate_file = report_path / "runtime-gate.csv"
    runtime_gate = evaluate_runtime_gate(
        mode=runtime_mode,
        allow_live=allow_live,
        symbol_whitelist=symbol_whitelist,
        max_notional_usdt=max_notional_usdt,
        api_key_env=api_key_env,
        api_secret_env=api_secret_env,
        environment=environment,
        path=runtime_gate_file,
    )
    outputs = {"runtime_gate": runtime_gate_file}
    runtime_membership_file: Path | None = None
    runtime_node_config_file: Path | None = None
    runtime_node_smoke_file: Path | None = None
    if runtime_gate.is_ready and runtime_mode in {"sandbox", "live"}:
        from . import nautilus_validation

        symbols = [str(symbol).upper() for symbol in symbol_whitelist or []]
        runtime_membership_file = report_path / "runtime-membership.csv"
        write_runtime_membership(
            symbols=symbols,
            market_top_n=market_top_n,
            path=runtime_membership_file,
        )
        outputs["runtime_membership"] = runtime_membership_file
        if getattr(nautilus_validation, "HAS_NAUTILUS", False):
            node_config = nautilus_validation.build_binance_usdt_futures_live_node_config(
                runtime_mode=runtime_mode,
                expected_symbols=symbols,
                bar_types=[
                    f"{symbol}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"
                    for symbol in symbols
                ],
                membership_file=str(runtime_membership_file),
                api_key=environment.get(api_key_env or "", ""),
                api_secret=environment.get(api_secret_env or "", ""),
                max_notional_usdt=float(max_notional_usdt or 0.0),
                initial_equity=initial_equity,
                fee_bps=fee_bps,
                market_top_n=market_top_n,
                liquidity_window_days=liquidity_window_days,
                execution_audit_dir=str(report_path / "execution-audit"),
            )
            runtime_node_config_file = report_path / "runtime-node-config.json"
            runtime_node_config_file.write_text(
                json.dumps(sanitized_live_node_config_summary(node_config), indent=2, sort_keys=True),
                encoding="utf-8",
            )
            outputs["runtime_node_config"] = runtime_node_config_file
            if runtime_node_smoke or runtime_build_node:
                runtime_node_smoke_file = report_path / "runtime-node-smoke.json"
                node = nautilus_validation.build_binance_usdt_futures_trading_node(node_config)
                if runtime_build_node:
                    node.build()
                runtime_node_smoke_file.write_text(
                    json.dumps(runtime_node_smoke_summary(node), indent=2, sort_keys=True),
                    encoding="utf-8",
                )
                outputs["runtime_node_smoke"] = runtime_node_smoke_file
        elif runtime_node_smoke or runtime_build_node:
            runtime_node_smoke_file = report_path / "runtime-node-smoke.json"
            runtime_node_smoke_file.write_text(
                json.dumps(
                    {
                        "status": "skipped",
                        "reason": "nautilus_trader is not installed",
                        "build_called": False,
                        "run_called": False,
                        "network_started": False,
                    },
                    indent=2,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
            outputs["runtime_node_smoke"] = runtime_node_smoke_file
    manifest_file = report_path / "runtime-manifest.json"
    manifest = build_runtime_manifest(
        runtime_mode=runtime_mode,
        runtime_gate=runtime_gate,
        symbol_whitelist=symbol_whitelist,
        max_notional_usdt=max_notional_usdt,
        api_key_env=api_key_env,
        api_secret_env=api_secret_env,
        environment=environment,
        runtime_membership_file=runtime_membership_file,
        runtime_node_config_file=runtime_node_config_file,
        runtime_node_smoke_file=runtime_node_smoke_file,
    )
    manifest_file.write_text(
        json.dumps(manifest, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    outputs["runtime_manifest"] = manifest_file
    return outputs


def build_runtime_manifest(
    runtime_mode: str,
    runtime_gate: object,
    symbol_whitelist: list[str] | None,
    max_notional_usdt: float | None,
    api_key_env: str | None,
    api_secret_env: str | None,
    environment: Mapping[str, str],
    runtime_membership_file: Path | None = None,
    runtime_node_config_file: Path | None = None,
    runtime_node_smoke_file: Path | None = None,
) -> dict[str, object]:
    return {
        "runtime_mode": runtime_mode,
        "runtime_gate": {
            "is_ready": bool(getattr(runtime_gate, "is_ready", False)),
            "reasons": list(getattr(runtime_gate, "reasons", [])),
        },
        "binance": {
            "venue": "BINANCE",
            "account_type": "USDT_FUTURES",
            "environment": binance_environment_for_runtime(runtime_mode),
        },
        "node": {
            "node_class": "nautilus_trader.live.node.TradingNode",
            "config_class": "nautilus_trader.live.config.TradingNodeConfig",
            "trader_id": "TRADER-001",
            "config_constructed": runtime_node_config_file is not None,
        },
        "clients": {
            "data": {
                "config_class": "nautilus_trader.adapters.binance.config.BinanceDataClientConfig",
                "factory_path": "nautilus_trader.adapters.binance.factories.BinanceLiveDataClientFactory",
            },
            "execution": {
                "config_class": "nautilus_trader.adapters.binance.config.BinanceExecClientConfig",
                "factory_path": "nautilus_trader.adapters.binance.factories.BinanceLiveExecClientFactory",
                "use_position_ids": True,
                "use_reduce_only": True,
            },
        },
        "strategy": {
            "strategy_path": (
                "lean_projects.crypto_relative_momentum_v1_26.nautilus_validation."
                "NautilusMomentumHedgeStrategy"
            ),
            "config_path": (
                "lean_projects.crypto_relative_momentum_v1_26.nautilus_validation."
                "NautilusMomentumHedgeConfig"
            ),
            "execution_mode": "native",
            "submit_native_orders": True,
        },
        "risk": {
            "symbol_whitelist": [str(symbol).upper() for symbol in symbol_whitelist or []],
            "max_notional_usdt": max_notional_usdt,
        },
        "credentials": {
            "api_key_env": api_key_env,
            "api_key_set": bool(api_key_env and environment.get(api_key_env)),
            "api_secret_env": api_secret_env,
            "api_secret_set": bool(api_secret_env and environment.get(api_secret_env)),
        },
        "artifacts": {
            "runtime_membership": str(runtime_membership_file) if runtime_membership_file else None,
            "runtime_node_config": str(runtime_node_config_file) if runtime_node_config_file else None,
            "runtime_node_smoke": str(runtime_node_smoke_file) if runtime_node_smoke_file else None,
        },
    }


def binance_environment_for_runtime(runtime_mode: str) -> str:
    if runtime_mode == "live":
        return "LIVE"
    if runtime_mode == "sandbox":
        return "TESTNET"
    return "OFFLINE"


def write_runtime_membership(symbols: list[str], market_top_n: int, path: Path) -> Path:
    rows = [
        {
            "symbol": str(symbol).upper(),
            "effective_start": "1970-01-01T00:00:00Z",
            "effective_end": "2100-01-01T00:00:00Z",
            "eligible": True,
            "TopN": int(market_top_n),
        }
        for symbol in symbols
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        rows,
        columns=["symbol", "effective_start", "effective_end", "eligible", "TopN"],
    ).to_csv(path, index=False)
    return path


def sanitized_live_node_config_summary(config: object) -> dict[str, object]:
    return {
        "config_class": fully_qualified_class_name(config),
        "trader_id": str(getattr(config, "trader_id", "")),
        "data_clients": {
            name: sanitized_binance_client_config(client)
            for name, client in getattr(config, "data_clients", {}).items()
        },
        "exec_clients": {
            name: sanitized_binance_client_config(client)
            for name, client in getattr(config, "exec_clients", {}).items()
        },
        "risk_engine": {
            "max_notional_per_order": dict(getattr(config.risk_engine, "max_notional_per_order", {})),
        },
        "exec_engine": {
            "snapshot_orders": bool(getattr(config.exec_engine, "snapshot_orders", False)),
            "snapshot_positions": bool(getattr(config.exec_engine, "snapshot_positions", False)),
            "reconciliation": bool(getattr(config.exec_engine, "reconciliation", False)),
        },
        "strategies": [
            {
                "strategy_path": getattr(strategy, "strategy_path", ""),
                "config_path": getattr(strategy, "config_path", ""),
                "config": dict(getattr(strategy, "config", {})),
            }
            for strategy in getattr(config, "strategies", [])
        ],
    }


def runtime_node_smoke_summary(node: object) -> dict[str, object]:
    builder = getattr(node, "_builder", None)
    data_factories = getattr(builder, "_data_factories", {}) if builder is not None else {}
    exec_factories = getattr(builder, "_exec_factories", {}) if builder is not None else {}
    kernel = getattr(node, "kernel", None)
    data_engine = getattr(kernel, "data_engine", None)
    exec_engine = getattr(kernel, "exec_engine", None)
    is_built = bool(node.is_built()) if hasattr(node, "is_built") else False
    is_running = bool(node.is_running()) if hasattr(node, "is_running") else False
    return {
        "status": "ok",
        "node_class": fully_qualified_class_name(node),
        "is_built": is_built,
        "build_called": is_built,
        "run_called": is_running,
        "network_started": is_running,
        "registered_data_factories": sorted(str(name) for name in data_factories),
        "registered_exec_factories": sorted(str(name) for name in exec_factories),
        "built_data_clients": engine_client_ids(data_engine),
        "built_exec_clients": engine_client_ids(exec_engine),
    }


def engine_client_ids(engine: object | None) -> list[str]:
    if engine is None:
        return []
    clients = getattr(engine, "_clients", {})
    return sorted(str(client_id) for client_id in clients)


def sanitized_binance_client_config(client: object) -> dict[str, object]:
    return {
        "config_class": fully_qualified_class_name(client),
        "venue": str(getattr(client, "venue", "")),
        "account_type": enum_value(getattr(client, "account_type", None)),
        "environment": enum_value(getattr(client, "environment", None)),
        "api_key_set": bool(getattr(client, "api_key", None)),
        "api_secret_set": bool(getattr(client, "api_secret", None)),
        "use_position_ids": bool(getattr(client, "use_position_ids", False)),
        "use_reduce_only": bool(getattr(client, "use_reduce_only", False)),
        "instrument_provider": sanitized_instrument_provider(
            getattr(client, "instrument_provider", None),
        ),
    }


def sanitized_instrument_provider(provider: object | None) -> dict[str, object]:
    if provider is None:
        return {"load_all": False, "load_ids": []}
    return {
        "load_all": bool(getattr(provider, "load_all", False)),
        "load_ids": sorted(str(instrument_id) for instrument_id in (getattr(provider, "load_ids", None) or [])),
    }


def enum_value(value: object) -> str | None:
    if value is None:
        return None
    return str(getattr(value, "value", value))


def fully_qualified_class_name(value: object) -> str:
    cls = type(value)
    return f"{cls.__module__}.{cls.__name__}"


def parse_symbol_list(value: str | None) -> list[str] | None:
    if value is None:
        return None
    symbols = [item.strip().upper() for item in value.split(",") if item.strip()]
    return symbols or None


def select_symbols(columns: pd.Index, symbol_limit: int | None) -> list[str]:
    symbols = [str(symbol).upper() for symbol in columns]
    if symbol_limit is None or symbol_limit <= 0:
        return symbols
    return symbols[:symbol_limit]


def filter_membership_symbols(membership: pd.DataFrame, symbols: list[str]) -> pd.DataFrame:
    if "symbol" not in membership.columns:
        return membership.copy()
    selected = set(symbols)
    normalized = membership["symbol"].astype(str).str.upper()
    return membership.loc[normalized.isin(selected)].copy()


def select_membership_symbols(
    membership: pd.DataFrame,
    market_top_n: int,
    symbol_limit: int | None,
) -> list[str]:
    if "symbol" not in membership.columns:
        raise KeyError("membership file must contain a symbol column")
    selected = membership.copy()
    top_n_column = "TopN" if "TopN" in selected.columns else "top_n" if "top_n" in selected.columns else None
    if top_n_column is not None:
        selected = selected[pd.to_numeric(selected[top_n_column], errors="coerce") == int(market_top_n)]
    symbols = sorted(selected["symbol"].dropna().astype(str).str.upper().unique().tolist())
    if symbol_limit is not None and symbol_limit > 0:
        return symbols[:symbol_limit]
    return symbols


def write_nautilus_backtest_summary(results: list[object], path: Path) -> None:
    rows = []
    for result in results:
        rows.append(
            {
                "run_config_id": getattr(result, "run_config_id", ""),
                "iterations": getattr(result, "iterations", 0),
                "total_events": getattr(result, "total_events", 0),
                "total_orders": getattr(result, "total_orders", 0),
                "total_positions": getattr(result, "total_positions", 0),
            }
        )
    pd.DataFrame(rows).to_csv(path, index=False)


def slice_frame(frame: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    indexed = frame.copy()
    index = pd.DatetimeIndex(indexed.index)
    if index.tz is None:
        indexed.index = index.tz_localize("UTC")
    else:
        indexed.index = index.tz_convert("UTC")
    return indexed[(indexed.index >= start) & (indexed.index < end)]


def normalize_utc(value: pd.Timestamp | str) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


if __name__ == "__main__":
    main()
