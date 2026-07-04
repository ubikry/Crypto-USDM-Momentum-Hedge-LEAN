# Nautilus Catalog 准备流程

本文档记录本地 Nautilus catalog 准备流程。该流程只处理 K 线和 instrument 定义，不加载策略 membership 或市值数据。

## 命令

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

如果省略 `--catalog-symbols`，命令会扫描 `--raw-klines-dir` 下的 `*.parquet`。如果省略 `--raw-klines-dir`，默认使用 `--project-root` 下的 `data\raw\klines\<interval>`。

## 输入 Parquet 字段

每个 symbol 文件必须包含：

- `open_time` or `open_time_ms`
- `open`
- `high`
- `low`
- `close`
- `quote_asset_volume` by default

默认成交量字段是 `quote_asset_volume`，因为当前策略把 Nautilus `Bar.volume` 作为流动性输入。如果需要把 base asset volume 写入 catalog，可使用 `--catalog-volume-column volume`。

## 输出

- `catalog/`：Nautilus `ParquetDataCatalog`，包含 bars 和 Binance USDT perpetual instruments。
- `catalog-manifest.csv`：每个 symbol 一行，记录源文件、bar 数量、首尾时间、丢弃行数和成交量字段。
- `catalog-summary.json`：记录 symbol 总数、bar 总数、instrument 总数、时间范围和成交量字段。
