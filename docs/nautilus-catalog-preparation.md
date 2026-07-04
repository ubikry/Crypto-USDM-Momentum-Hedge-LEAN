# Nautilus Catalog Preparation

This document records the local-only Nautilus catalog preparation flow. It does
not load strategy membership or market-cap data.

## Command

```powershell
python scripts\run_nautilus_validation_backtest.py `
  --prepare-catalog-only `
  --project-root . `
  --raw-klines-dir data\raw\klines\1h `
  --report-dir reports\nautilus_catalog_prepare `
  --nautilus-catalog-dir reports\nautilus_catalog_prepare\catalog `
  --start 2026-01-01T00:00:00Z `
  --end 2026-02-01T00:00:00Z `
  --catalog-symbols BTCUSDT,ETHUSDT `
  --symbol-limit 0
```

If `--catalog-symbols` is omitted, the command scans `*.parquet` under
`--raw-klines-dir`. If `--raw-klines-dir` is omitted, it defaults to
`data\raw\klines\<interval>` under `--project-root`.

## Input Parquet Columns

Each symbol file must contain:

- `open_time` or `open_time_ms`
- `open`
- `high`
- `low`
- `close`
- `quote_asset_volume` by default

The default volume column is `quote_asset_volume` because the current strategy
uses Nautilus `Bar.volume` as its liquidity input. Use
`--catalog-volume-column volume` if you want base asset volume in the catalog.

## Outputs

- `catalog/`: Nautilus `ParquetDataCatalog` with bars and Binance USDT perpetual instruments.
- `catalog-manifest.csv`: one row per symbol with source file, bar count, first/last timestamp, dropped rows, and volume column.
- `catalog-summary.json`: total symbol count, bar count, instrument count, time range, and volume column.
