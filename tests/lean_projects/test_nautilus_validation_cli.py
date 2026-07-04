from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from tests.helpers import synthetic_market_data


def test_run_nautilus_validation_report_writes_outputs(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    data = synthetic_market_data()
    outputs = nautilus_validation_cli.run_nautilus_validation_report(
        data=data,
        report_dir=tmp_path,
        start=pd.Timestamp("2026-01-01T00:00:00Z"),
        end=pd.Timestamp("2026-01-16T02:00:00Z"),
        initial_equity=2_000.0,
        fee_bps=5.0,
        market_top_n=80,
        liquidity_window_days=1,
    )

    assert set(outputs) == {"summary", "decisions", "orders", "readme"}
    summary = pd.read_csv(tmp_path / "validation-summary.csv")
    assert summary.loc[0, "mode"] == "backtest"
    assert int(summary.loc[0, "decision_count"]) > 0
    assert int(summary.loc[0, "order_count"]) > 0


def test_nautilus_validation_cli_main_loads_project_data_and_writes_report(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    data = synthetic_market_data()

    def fake_load_project_market_data(project_root, start, end, **kwargs):
        assert str(project_root).endswith("project")
        assert start == pd.Timestamp("2026-01-01T00:00:00Z")
        assert end == pd.Timestamp("2026-01-16T02:00:00Z")
        assert kwargs == {
            "universe_file": None,
            "membership_file": None,
            "raw_klines_dir": None,
        }
        return data

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fake_load_project_market_data,
    )

    outputs = nautilus_validation_cli.main(
        [
            "--project-root",
            str(tmp_path / "project"),
            "--report-dir",
            str(tmp_path / "report"),
            "--start",
            "2026-01-01T00:00:00Z",
            "--end",
            "2026-01-16T02:00:00Z",
            "--liquidity-window-days",
            "1",
        ]
    )

    assert (tmp_path / "report" / "validation-summary.csv").exists()
    assert outputs["summary"] == tmp_path / "report" / "validation-summary.csv"


def test_nautilus_validation_cli_main_passes_explicit_data_paths(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    data = synthetic_market_data()

    def fake_load_project_market_data(
        project_root,
        start,
        end,
        universe_file=None,
        membership_file=None,
        raw_klines_dir=None,
    ):
        assert str(project_root).endswith("project")
        assert universe_file == tmp_path / "universe.csv"
        assert membership_file == tmp_path / "membership.csv"
        assert raw_klines_dir == tmp_path / "klines"
        return data

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fake_load_project_market_data,
    )

    outputs = nautilus_validation_cli.main(
        [
            "--project-root",
            str(tmp_path / "project"),
            "--report-dir",
            str(tmp_path / "report"),
            "--start",
            "2026-01-01T00:00:00Z",
            "--end",
            "2026-01-16T02:00:00Z",
            "--universe-file",
            str(tmp_path / "universe.csv"),
            "--membership-file",
            str(tmp_path / "membership.csv"),
            "--raw-klines-dir",
            str(tmp_path / "klines"),
            "--liquidity-window-days",
            "1",
        ]
    )

    assert outputs["summary"] == tmp_path / "report" / "validation-summary.csv"


def test_run_nautilus_validation_report_passes_reference_equity_curve(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    data = synthetic_market_data()
    equity_file = tmp_path / "equity_curve.csv"
    pd.DataFrame(
        {
            "时间": ["2026-01-01T01:00:00Z", "2026-01-02T01:00:00Z"],
            "权益": [2_000.0, 2_100.5],
        }
    ).to_csv(equity_file, index=False)
    captured: dict[str, object] = {}

    def fake_run_validation_backtest(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(mode="backtest", decisions=[], executions=[])

    def fake_write_validation_report(result, output_dir):
        summary_path = Path(output_dir) / "validation-summary.csv"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text("mode\nbacktest\n", encoding="utf-8")
        return {"summary": summary_path}

    monkeypatch.setattr(nautilus_validation_cli, "run_validation_backtest", fake_run_validation_backtest)
    monkeypatch.setattr(nautilus_validation_cli, "write_validation_report", fake_write_validation_report)

    outputs = nautilus_validation_cli.run_nautilus_validation_report(
        data=data,
        report_dir=tmp_path / "report",
        start=pd.Timestamp("2026-01-01T00:00:00Z"),
        end=pd.Timestamp("2026-01-03T00:00:00Z"),
        initial_equity=2_000.0,
        fee_bps=5.0,
        market_top_n=80,
        liquidity_window_days=1,
        reference_equity_curve_file=equity_file,
    )

    assert outputs["summary"] == tmp_path / "report" / "validation-summary.csv"
    assert captured["portfolio_values"] == {
        pd.Timestamp("2026-01-01T01:00:00Z"): 2_000.0,
        pd.Timestamp("2026-01-02T01:00:00Z"): 2_100.5,
    }


def test_nautilus_validation_cli_main_accepts_reference_equity_curve_file(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    data = synthetic_market_data()
    equity_file = tmp_path / "equity_curve.csv"
    equity_file.write_text("time,equity\n2026-01-01T01:00:00Z,2000\n", encoding="utf-8")
    captured: dict[str, object] = {}

    def fake_load_project_market_data(project_root, start, end, **kwargs):
        return data

    def fake_run_nautilus_validation_report(**kwargs):
        captured.update(kwargs)
        summary_path = Path(kwargs["report_dir"]) / "validation-summary.csv"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text("mode\nbacktest\n", encoding="utf-8")
        return {"summary": summary_path}

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fake_load_project_market_data,
    )
    monkeypatch.setattr(
        nautilus_validation_cli,
        "run_nautilus_validation_report",
        fake_run_nautilus_validation_report,
    )

    nautilus_validation_cli.main(
        [
            "--project-root",
            str(tmp_path / "project"),
            "--report-dir",
            str(tmp_path / "report"),
            "--start",
            "2026-01-01T00:00:00Z",
            "--end",
            "2026-01-03T00:00:00Z",
            "--reference-equity-curve-file",
            str(equity_file),
        ]
    )

    assert captured["reference_equity_curve_file"] == equity_file


def test_run_nautilus_catalog_backtest_report_writes_native_execution_audit(tmp_path) -> None:
    pytest.importorskip("nautilus_trader")
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    outputs = nautilus_validation_cli.run_nautilus_catalog_backtest_report(
        data=synthetic_market_data(),
        report_dir=tmp_path / "report",
        catalog_path=tmp_path / "catalog",
        start=pd.Timestamp("2026-01-01T00:00:00Z"),
        end=pd.Timestamp("2026-01-16T02:00:00Z"),
        initial_equity=2_000.0,
        fee_bps=5.0,
        market_top_n=40,
        liquidity_window_days=1,
        symbol_limit=40,
        execution_mode="native",
        submit_native_orders=True,
        oms_type="HEDGING",
        execution_audit_dir=tmp_path / "audit",
    )

    order_events = pd.read_csv(outputs["order_events"])
    position_events = pd.read_csv(outputs["position_events"])
    summary = pd.read_csv(outputs["backtest_summary"])
    assert "OrderFilled" in set(order_events["event_type"])
    assert "PositionOpened" in set(position_events["event_type"])
    assert int(summary.loc[0, "iterations"]) > 0
    assert outputs["summary"] == tmp_path / "report" / "validation-summary.csv"
    assert outputs["decisions"] == tmp_path / "report" / "validation-decisions.csv"
    assert outputs["orders"] == tmp_path / "report" / "validation-orders.csv"
    assert outputs["summary"].exists()
    assert outputs["decisions"].exists()
    assert outputs["orders"].exists()
    assert outputs["framework_backtest_summary"] == tmp_path / "report" / "framework" / "backtest-summary.csv"
    assert outputs["framework_stats_returns"] == tmp_path / "report" / "framework" / "stats-returns.csv"
    assert outputs["framework_stats_pnls"] == tmp_path / "report" / "framework" / "stats-pnls.csv"
    assert outputs["framework_orders"] == tmp_path / "report" / "framework" / "orders.csv"
    assert outputs["framework_fills"] == tmp_path / "report" / "framework" / "fills.csv"
    assert outputs["framework_positions"] == tmp_path / "report" / "framework" / "positions.csv"
    assert outputs["framework_account"] == tmp_path / "report" / "framework" / "account.csv"
    assert outputs["framework_backtest_summary"].exists()
    assert outputs["framework_orders"].exists()
    assert outputs["framework_fills"].exists()
    assert outputs["framework_positions"].exists()


def test_nautilus_validation_cli_main_can_select_nautilus_engine(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    data = synthetic_market_data()

    def fake_load_project_market_data(project_root, start, end, **kwargs):
        assert kwargs == {
            "universe_file": None,
            "membership_file": None,
            "raw_klines_dir": None,
        }
        return data

    def fake_run_nautilus_catalog_backtest_report(**kwargs):
        assert kwargs["data"] is data
        assert kwargs["execution_mode"] == "native"
        assert kwargs["submit_native_orders"] is True
        assert kwargs["symbol_limit"] == 12
        summary_path = Path(kwargs["report_dir"]) / "nautilus-backtest-summary.csv"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text("iterations\n1\n")
        return {"backtest_summary": summary_path}

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fake_load_project_market_data,
    )
    monkeypatch.setattr(
        nautilus_validation_cli,
        "run_nautilus_catalog_backtest_report",
        fake_run_nautilus_catalog_backtest_report,
    )

    outputs = nautilus_validation_cli.main(
        [
            "--engine",
            "nautilus",
            "--project-root",
            str(tmp_path / "project"),
            "--report-dir",
            str(tmp_path / "report"),
            "--start",
            "2026-01-01T00:00:00Z",
            "--end",
            "2026-01-16T02:00:00Z",
            "--execution-mode",
            "native",
            "--submit-native-orders",
            "--symbol-limit",
            "12",
        ]
    )

    assert outputs["backtest_summary"] == tmp_path / "report" / "nautilus-backtest-summary.csv"


def test_nautilus_cli_can_run_existing_catalog_without_loading_project_data(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    membership_file = tmp_path / "membership.csv"
    membership_file.write_text(
        "symbol,effective_start,effective_end,eligible,TopN\n"
        "BTCUSDT,2020-01-01T00:00:00Z,2020-07-01T00:00:00Z,true,80\n"
        "ETHUSDT,2020-01-01T00:00:00Z,2020-07-01T00:00:00Z,true,80\n",
        encoding="utf-8",
    )

    def fail_load_project_market_data(*args, **kwargs):
        raise AssertionError("existing catalog backtest must not load project data")

    def fake_run_existing_nautilus_catalog_backtest_report(**kwargs):
        assert kwargs["catalog_path"] == tmp_path / "catalog"
        assert kwargs["membership_file"] == membership_file
        assert kwargs["symbol_limit"] == 1
        assert kwargs["execution_mode"] == "simulated"
        summary_path = Path(kwargs["report_dir"]) / "nautilus-backtest-summary.csv"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text("iterations\n1\n")
        return {"backtest_summary": summary_path}

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fail_load_project_market_data,
    )
    monkeypatch.setattr(
        nautilus_validation_cli,
        "run_existing_nautilus_catalog_backtest_report",
        fake_run_existing_nautilus_catalog_backtest_report,
    )

    outputs = nautilus_validation_cli.main(
        [
            "--engine",
            "nautilus",
            "--use-existing-catalog",
            "--nautilus-catalog-dir",
            str(tmp_path / "catalog"),
            "--membership-file",
            str(membership_file),
            "--report-dir",
            str(tmp_path / "report"),
            "--symbol-limit",
            "1",
        ]
    )

    assert outputs["backtest_summary"] == tmp_path / "report" / "nautilus-backtest-summary.csv"


def test_prepare_nautilus_catalog_from_raw_klines_writes_catalog_and_manifest(tmp_path) -> None:
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog

    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    raw_dir = tmp_path / "data" / "raw" / "klines" / "1h"
    raw_dir.mkdir(parents=True)
    index = pd.date_range("2026-01-01T00:00:00Z", periods=3, freq="h")
    for symbol, start_price in [("BTCUSDT", 100.0), ("ETHUSDT", 200.0)]:
        pd.DataFrame(
            {
                "open_time": index,
                "open": [start_price, start_price + 1.0, start_price + 2.0],
                "high": [start_price + 2.0, start_price + 3.0, start_price + 4.0],
                "low": [start_price - 1.0, start_price, start_price + 1.0],
                "close": [start_price + 0.5, start_price + 1.5, start_price + 2.5],
                "volume": [10.0, 11.0, 12.0],
                "quote_asset_volume": [1_000.0, 1_100.0, 1_200.0],
            }
        ).to_parquet(raw_dir / f"{symbol}.parquet")

    outputs = nautilus_validation_cli.prepare_nautilus_catalog_from_raw_klines(
        project_root=tmp_path,
        report_dir=tmp_path / "report",
        catalog_path=tmp_path / "catalog",
        start=index[0],
        end=index[-1] + pd.Timedelta(hours=1),
        interval="1h",
        symbols=["ethusdt", "btcusdt"],
        symbol_limit=None,
        volume_column="quote_asset_volume",
        catalog_price_precision=2,
        catalog_volume_precision=2,
        instrument_price_precision=2,
        instrument_size_precision=3,
    )

    assert outputs["catalog"] == tmp_path / "catalog"
    manifest = pd.read_csv(outputs["catalog_manifest"])
    assert manifest["symbol"].tolist() == ["ETHUSDT", "BTCUSDT"]
    assert manifest["bar_count"].tolist() == [3, 3]
    assert manifest["daily_bar_count"].tolist() == [1, 1]
    assert manifest["volume_column"].tolist() == ["quote_asset_volume", "quote_asset_volume"]

    summary = json.loads(outputs["catalog_summary"].read_text())
    assert summary["symbol_count"] == 2
    assert summary["hourly_bar_count"] == 6
    assert summary["daily_bar_count"] == 2
    assert summary["total_bars"] == 8
    assert summary["bar_type_count"] == 4
    assert summary["nautilus_quote_volume_scale"] == 1_000.0

    catalog = ParquetDataCatalog(str(outputs["catalog"].resolve()))
    bars = catalog.bars(bar_types=["BTCUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL"])
    assert len(bars) == 3
    assert bars[0].open.as_double() == 100.0
    assert bars[0].high.as_double() == 102.0
    assert bars[0].low.as_double() == 99.0
    assert bars[0].close.as_double() == 100.5
    assert (
        nautilus_validation.bar_snapshot_from_nautilus_bar(
            bars[0],
            quote_volume_scale=nautilus_validation.NAUTILUS_QUOTE_VOLUME_SCALE,
        ).quote_volume
        == 1_000.0
    )
    daily_bars = catalog.bars(bar_types=["BTCUSDT-PERP.BINANCE-1-DAY-LAST-EXTERNAL"])
    assert len(daily_bars) == 1
    assert daily_bars[0].open.as_double() == 100.0
    assert daily_bars[0].high.as_double() == 104.0
    assert daily_bars[0].low.as_double() == 99.0
    assert daily_bars[0].close.as_double() == 102.5
    assert (
        nautilus_validation.bar_snapshot_from_nautilus_bar(
            daily_bars[0],
            quote_volume_scale=nautilus_validation.NAUTILUS_QUOTE_VOLUME_SCALE,
        ).quote_volume
        == 3_300.0
    )


def test_prepare_nautilus_catalog_from_raw_klines_supports_large_daily_quote_volume(tmp_path) -> None:
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog

    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    raw_dir = tmp_path / "data" / "raw" / "klines" / "1h"
    raw_dir.mkdir(parents=True)
    index = pd.date_range("2026-01-01T00:00:00Z", periods=3, freq="h")
    pd.DataFrame(
        {
            "open_time": index,
            "open": [100.0, 101.0, 102.0],
            "high": [102.0, 103.0, 104.0],
            "low": [99.0, 100.0, 101.0],
            "close": [100.5, 101.5, 102.5],
            "volume": [10.0, 11.0, 12.0],
            "quote_asset_volume": [25_000_000_000.0, 30_000_000_000.0, 12_000_000_000.0],
        }
    ).to_parquet(raw_dir / "BTCUSDT.parquet")

    outputs = nautilus_validation_cli.prepare_nautilus_catalog_from_raw_klines(
        project_root=tmp_path,
        report_dir=tmp_path / "report",
        catalog_path=tmp_path / "catalog",
        start=index[0],
        end=index[-1] + pd.Timedelta(hours=1),
        interval="1h",
        symbols=["BTCUSDT"],
        symbol_limit=None,
        volume_column="quote_asset_volume",
        catalog_price_precision=2,
        catalog_volume_precision=3,
        instrument_price_precision=2,
        instrument_size_precision=3,
    )

    catalog = ParquetDataCatalog(str(outputs["catalog"].resolve()))
    daily_bars = catalog.bars(bar_types=["BTCUSDT-PERP.BINANCE-1-DAY-LAST-EXTERNAL"])

    assert len(daily_bars) == 1
    assert (
        nautilus_validation.bar_snapshot_from_nautilus_bar(
            daily_bars[0],
            quote_volume_scale=nautilus_validation.NAUTILUS_QUOTE_VOLUME_SCALE,
        ).quote_volume
        == 67_000_000_000.0
    )


def test_catalog_symbol_selection_supports_partitioned_kline_lake(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    kline_dir = tmp_path / "lake" / "klines" / "interval=1h"
    (kline_dir / "symbol=ETHUSDT" / "year=2025").mkdir(parents=True)
    (kline_dir / "symbol=BTCUSDT" / "year=2025").mkdir(parents=True)
    (kline_dir / "symbol=BTCUSDT" / "year=2026").mkdir(parents=True)

    selected = nautilus_validation_cli.normalize_catalog_symbols(
        symbols=None,
        kline_dir=kline_dir,
        symbol_limit=None,
    )

    assert selected == ["BTCUSDT", "ETHUSDT"]


def test_read_raw_kline_symbol_bars_merges_partitioned_year_parts(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    symbol_dir = tmp_path / "lake" / "klines" / "interval=1h" / "symbol=BTCUSDT"
    first_year = symbol_dir / "year=2025"
    second_year = symbol_dir / "year=2026"
    first_year.mkdir(parents=True)
    second_year.mkdir(parents=True)
    pd.DataFrame(
        {
            "open_time": pd.date_range("2025-12-31T22:00:00Z", periods=2, freq="h"),
            "open": [90.0, 100.0],
            "high": [91.0, 101.0],
            "low": [89.0, 99.0],
            "close": [90.5, 100.5],
            "quote_asset_volume": [900.0, 1_000.0],
        }
    ).to_parquet(first_year / "part.parquet")
    pd.DataFrame(
        {
            "open_time": pd.date_range("2026-01-01T00:00:00Z", periods=2, freq="h"),
            "open": [101.0, 102.0],
            "high": [102.0, 103.0],
            "low": [100.0, 101.0],
            "close": [101.5, 102.5],
            "quote_asset_volume": [1_100.0, 1_200.0],
        }
    ).to_parquet(second_year / "part.parquet")

    bars, manifest = nautilus_validation_cli.read_raw_kline_symbol_bars(
        kline_dir=symbol_dir.parent,
        symbol="BTCUSDT",
        start=pd.Timestamp("2025-12-31T23:00:00Z"),
        end=pd.Timestamp("2026-01-01T02:00:00Z"),
        volume_column="quote_asset_volume",
    )

    assert bars["timestamp"].astype(str).tolist() == [
        "2025-12-31 23:00:00+00:00",
        "2026-01-01 00:00:00+00:00",
        "2026-01-01 01:00:00+00:00",
    ]
    assert bars["close"].tolist() == [100.5, 101.5, 102.5]
    assert manifest["symbol"] == "BTCUSDT"
    assert manifest["bar_count"] == 3
    assert manifest["source_file"].endswith("symbol=BTCUSDT")


def test_read_raw_kline_symbol_bars_accepts_warehouse_schema(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    symbol_dir = tmp_path / "lake" / "klines" / "interval=1h" / "symbol=BTCUSDT" / "year=2026"
    symbol_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "open_time_utc": pd.date_range("2026-01-01T00:00:00Z", periods=2, freq="h"),
            "open": [100.0, 101.0],
            "high": [101.0, 102.0],
            "low": [99.0, 100.0],
            "close": [100.5, 101.5],
            "quote_volume": [1_000.0, 1_100.0],
        }
    ).to_parquet(symbol_dir / "part.parquet")

    bars, manifest = nautilus_validation_cli.read_raw_kline_symbol_bars(
        kline_dir=symbol_dir.parents[1],
        symbol="BTCUSDT",
        start=pd.Timestamp("2026-01-01T00:00:00Z"),
        end=pd.Timestamp("2026-01-01T02:00:00Z"),
        volume_column="quote_volume",
    )

    assert bars["timestamp"].astype(str).tolist() == [
        "2026-01-01 00:00:00+00:00",
        "2026-01-01 01:00:00+00:00",
    ]
    assert bars["volume"].tolist() == [1_000.0, 1_100.0]
    assert manifest["volume_column"] == "quote_volume"


def test_cli_prepare_catalog_only_does_not_load_project_membership(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    def fail_load_project_market_data(*args, **kwargs):
        raise AssertionError("catalog preparation must not load strategy membership data")

    def fake_prepare_nautilus_catalog_from_raw_klines(**kwargs):
        assert kwargs["project_root"] == tmp_path / "project"
        assert kwargs["report_dir"] == tmp_path / "report"
        assert kwargs["catalog_path"] == tmp_path / "catalog"
        assert kwargs["symbols"] == ["BTCUSDT", "ETHUSDT"]
        assert kwargs["volume_column"] == "quote_asset_volume"
        summary_path = Path(kwargs["report_dir"]) / "catalog-summary.json"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text("{}")
        return {"catalog_summary": summary_path}

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fail_load_project_market_data,
    )
    monkeypatch.setattr(
        nautilus_validation_cli,
        "prepare_nautilus_catalog_from_raw_klines",
        fake_prepare_nautilus_catalog_from_raw_klines,
    )

    outputs = nautilus_validation_cli.main(
        [
            "--prepare-catalog-only",
            "--project-root",
            str(tmp_path / "project"),
            "--report-dir",
            str(tmp_path / "report"),
            "--nautilus-catalog-dir",
            str(tmp_path / "catalog"),
            "--catalog-symbols",
            "BTCUSDT,ETHUSDT",
        ]
    )

    assert outputs["catalog_summary"] == tmp_path / "report" / "catalog-summary.json"


def test_cli_prepare_membership_only_does_not_load_project_market_data(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    def fail_load_project_market_data(*args, **kwargs):
        raise AssertionError("membership preparation must not load project market data")

    def fake_prepare_membership_from_market_caps(**kwargs):
        assert kwargs["report_dir"] == tmp_path / "report"
        assert kwargs["base_url"] == "http://market-data.local"
        assert kwargs["market"] == "futures_usdt_perpetual"
        assert kwargs["start"] == pd.Timestamp("2020-01-01T00:00:00Z")
        assert kwargs["end"] == pd.Timestamp("2021-01-01T00:00:00Z")
        assert kwargs["top_n"] == 40
        assert kwargs["frequency"] == "semiannual"
        assert kwargs["membership_output"] == tmp_path / "membership.csv"
        output = Path(kwargs["membership_output"])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("symbol,effective_start,effective_end,eligible,TopN\n")
        return {"membership": output}

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fail_load_project_market_data,
    )
    monkeypatch.setattr(
        nautilus_validation_cli,
        "prepare_membership_from_market_caps",
        fake_prepare_membership_from_market_caps,
    )

    outputs = nautilus_validation_cli.main(
        [
            "--prepare-membership-only",
            "--market-cap-base-url",
            "http://market-data.local",
            "--membership-top-n",
            "40",
            "--membership-frequency",
            "semiannual",
            "--membership-output",
            str(tmp_path / "membership.csv"),
            "--report-dir",
            str(tmp_path / "report"),
            "--start",
            "2020-01-01T00:00:00Z",
            "--end",
            "2021-01-01T00:00:00Z",
        ]
    )

    assert outputs["membership"] == tmp_path / "membership.csv"


def test_prepare_membership_from_market_caps_writes_membership_and_summary(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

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
        ]
    )

    def fake_fetch_market_cap_export_csv(**kwargs):
        assert kwargs["base_url"] == "http://market-data.local"
        assert kwargs["market"] == "futures_usdt_perpetual"
        assert kwargs["start"] == "2020-01-01"
        assert kwargs["end"] == "2020-07-01"
        assert kwargs["frequency"] == "semiannual"
        return market_caps

    monkeypatch.setattr(
        "lean_projects.crypto_relative_momentum_v1_26.membership_builder.fetch_market_cap_export_csv",
        fake_fetch_market_cap_export_csv,
    )

    outputs = nautilus_validation_cli.prepare_membership_from_market_caps(
        report_dir=tmp_path / "report",
        base_url="http://market-data.local",
        market="futures_usdt_perpetual",
        start=pd.Timestamp("2020-01-01T00:00:00Z"),
        end=pd.Timestamp("2020-07-01T00:00:00Z"),
        top_n=1,
        frequency="semiannual",
        membership_output=tmp_path / "membership.csv",
    )

    membership = pd.read_csv(outputs["membership"])
    summary = json.loads(outputs["membership_summary"].read_text())
    assert membership["symbol"].tolist() == ["BTCUSDT"]
    assert int(membership.loc[0, "TopN"]) == 1
    assert summary["rows"] == 1
    assert summary["top_n"] == 1
    assert summary["market"] == "futures_usdt_perpetual"


def test_cli_prepare_data_readiness_only_writes_report(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    membership_file = tmp_path / "membership.csv"
    catalog_manifest_file = tmp_path / "catalog-manifest.csv"
    membership_file.write_text(
        "symbol,effective_start,effective_end,eligible,TopN\n"
        "BTCUSDT,2020-01-01T00:00:00Z,2020-07-01T00:00:00Z,true,80\n",
        encoding="utf-8",
    )
    catalog_manifest_file.write_text(
        "symbol,first_timestamp_utc,last_timestamp_utc,bar_count\n"
        "BTCUSDT,2020-01-01T00:00:00+00:00,2020-06-30T23:00:00+00:00,4368\n",
        encoding="utf-8",
    )

    outputs = nautilus_validation_cli.main(
        [
            "--prepare-data-readiness-only",
            "--membership-file",
            str(membership_file),
            "--catalog-manifest-file",
            str(catalog_manifest_file),
            "--report-dir",
            str(tmp_path / "report"),
        ]
    )

    assert outputs["data_readiness"] == tmp_path / "report" / "data-readiness.csv"
    assert outputs["data_readiness_summary"] == tmp_path / "report" / "data-readiness-summary.json"
    report = pd.read_csv(outputs["data_readiness"])
    assert report["status"].tolist() == ["ready"]


def test_runtime_gate_report_exports_reasons(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    output = nautilus_validation_cli.write_runtime_gate_report(
        mode="live",
        allow_live=False,
        symbol_whitelist=[],
        max_notional_usdt=None,
        api_key_env="BINANCE_API_KEY",
        api_secret_env="BINANCE_API_SECRET",
        environment={},
        path=tmp_path / "runtime-gate.csv",
    )

    report = pd.read_csv(output)
    assert report.loc[0, "mode"] == "live"
    assert report["is_ready"].eq(False).all()
    assert set(report["reason"]) >= {
        "live mode requires allow_live=True",
        "live mode requires symbol_whitelist",
        "live mode requires max_notional_usdt",
        "live mode missing env BINANCE_API_KEY",
        "live mode missing env BINANCE_API_SECRET",
    }


def test_nautilus_catalog_backtest_blocks_unready_runtime_before_writing_catalog(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    with pytest.raises(RuntimeError, match="runtime gate blocked"):
        nautilus_validation_cli.run_nautilus_catalog_backtest_report(
            data=synthetic_market_data(),
            report_dir=tmp_path / "report",
            catalog_path=tmp_path / "catalog",
            start=pd.Timestamp("2026-01-01T00:00:00Z"),
            end=pd.Timestamp("2026-01-16T02:00:00Z"),
            initial_equity=2_000.0,
            fee_bps=5.0,
            market_top_n=40,
            liquidity_window_days=1,
            symbol_limit=40,
            execution_mode="native",
            submit_native_orders=True,
            oms_type="HEDGING",
            runtime_mode="live",
            allow_live=False,
            symbol_whitelist=[],
            max_notional_usdt=None,
            api_key_env="BINANCE_API_KEY",
            api_secret_env="BINANCE_API_SECRET",
            environment={},
        )

    report = pd.read_csv(tmp_path / "report" / "runtime-gate.csv")
    assert "live mode requires allow_live=True" in set(report["reason"])
    assert not (tmp_path / "catalog").exists()


def test_runtime_manifest_for_binance_sandbox_is_sanitized(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    outputs = nautilus_validation_cli.write_runtime_manifest(
        report_dir=tmp_path / "report",
        runtime_mode="sandbox",
        allow_live=False,
        symbol_whitelist=["BTCUSDT", "ETHUSDT"],
        max_notional_usdt=25.0,
        api_key_env="BINANCE_SANDBOX_KEY",
        api_secret_env="BINANCE_SANDBOX_SECRET",
        environment={
            "BINANCE_SANDBOX_KEY": "public-key-value",
            "BINANCE_SANDBOX_SECRET": "very-secret-value",
        },
    )

    manifest = json.loads(outputs["runtime_manifest"].read_text())
    manifest_text = json.dumps(manifest)
    assert manifest["runtime_mode"] == "sandbox"
    assert manifest["runtime_gate"]["is_ready"] is True
    assert manifest["binance"]["environment"] == "TESTNET"
    assert manifest["binance"]["account_type"] == "USDT_FUTURES"
    assert manifest["node"]["config_class"].endswith("TradingNodeConfig")
    assert manifest["clients"]["data"]["factory_path"].endswith("BinanceLiveDataClientFactory")
    assert manifest["clients"]["execution"]["factory_path"].endswith("BinanceLiveExecClientFactory")
    assert manifest["credentials"]["api_key_env"] == "BINANCE_SANDBOX_KEY"
    assert manifest["credentials"]["api_key_set"] is True
    assert "public-key-value" not in manifest_text
    assert "very-secret-value" not in manifest_text
    assert outputs["runtime_gate"].exists()


def test_runtime_manifest_writes_sanitized_live_node_config_summary(tmp_path) -> None:
    pytest.importorskip("nautilus_trader")
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    outputs = nautilus_validation_cli.write_runtime_manifest(
        report_dir=tmp_path / "report",
        runtime_mode="sandbox",
        allow_live=False,
        symbol_whitelist=["BTCUSDT", "ETHUSDT"],
        max_notional_usdt=25.0,
        api_key_env="BINANCE_SANDBOX_KEY",
        api_secret_env="BINANCE_SANDBOX_SECRET",
        environment={
            "BINANCE_SANDBOX_KEY": "public-key-value",
            "BINANCE_SANDBOX_SECRET": "very-secret-value",
        },
        initial_equity=2_000.0,
        fee_bps=5.0,
        market_top_n=40,
        liquidity_window_days=1,
    )

    summary = json.loads(outputs["runtime_node_config"].read_text())
    summary_text = json.dumps(summary)
    assert outputs["runtime_membership"].exists()
    assert summary["data_clients"]["BINANCE"]["environment"] == "TESTNET"
    assert summary["exec_clients"]["BINANCE"]["account_type"] == "USDT_FUTURES"
    assert summary["exec_clients"]["BINANCE"]["use_position_ids"] is True
    assert summary["exec_clients"]["BINANCE"]["use_reduce_only"] is True
    assert summary["risk_engine"]["max_notional_per_order"] == {
        "BTCUSDT-PERP.BINANCE": 25,
        "ETHUSDT-PERP.BINANCE": 25,
    }
    assert summary["strategies"][0]["config"]["membership_file"] == str(outputs["runtime_membership"])
    assert summary["strategies"][0]["config"]["execution_mode"] == "native"
    assert "public-key-value" not in summary_text
    assert "very-secret-value" not in summary_text


def test_cli_runtime_manifest_only_does_not_load_market_data(tmp_path, monkeypatch) -> None:
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    def fail_if_called(*args, **kwargs):
        raise AssertionError("market data should not be loaded for manifest-only")

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fail_if_called,
    )
    monkeypatch.setenv("BINANCE_SANDBOX_KEY", "key")
    monkeypatch.setenv("BINANCE_SANDBOX_SECRET", "secret")

    outputs = nautilus_validation_cli.main(
        [
            "--engine",
            "nautilus",
            "--runtime-manifest-only",
            "--runtime-mode",
            "sandbox",
            "--report-dir",
            str(tmp_path / "report"),
            "--symbol-whitelist",
            "BTCUSDT,ETHUSDT",
            "--max-notional-usdt",
            "25",
            "--api-key-env",
            "BINANCE_SANDBOX_KEY",
            "--api-secret-env",
            "BINANCE_SANDBOX_SECRET",
        ]
    )

    assert outputs["runtime_manifest"] == tmp_path / "report" / "runtime-manifest.json"


def test_cli_runtime_node_smoke_builds_node_without_loading_market_data(tmp_path, monkeypatch) -> None:
    pytest.importorskip("nautilus_trader")
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    def fail_if_called(*args, **kwargs):
        raise AssertionError("market data should not be loaded for runtime node smoke")

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fail_if_called,
    )
    monkeypatch.setenv("BINANCE_SANDBOX_KEY", "public-key-value")
    monkeypatch.setenv("BINANCE_SANDBOX_SECRET", "very-secret-value")

    outputs = nautilus_validation_cli.main(
        [
            "--engine",
            "nautilus",
            "--runtime-manifest-only",
            "--runtime-node-smoke",
            "--runtime-mode",
            "sandbox",
            "--report-dir",
            str(tmp_path / "report"),
            "--symbol-whitelist",
            "BTCUSDT,ETHUSDT",
            "--max-notional-usdt",
            "25",
            "--api-key-env",
            "BINANCE_SANDBOX_KEY",
            "--api-secret-env",
            "BINANCE_SANDBOX_SECRET",
        ]
    )

    smoke = json.loads(outputs["runtime_node_smoke"].read_text())
    manifest = json.loads(outputs["runtime_manifest"].read_text())
    smoke_text = json.dumps(smoke)
    assert smoke["status"] == "ok"
    assert smoke["node_class"].endswith("TradingNode")
    assert smoke["is_built"] is False
    assert smoke["build_called"] is False
    assert smoke["run_called"] is False
    assert smoke["network_started"] is False
    assert smoke["registered_data_factories"] == ["BINANCE"]
    assert smoke["registered_exec_factories"] == ["BINANCE"]
    assert manifest["artifacts"]["runtime_node_smoke"] == str(outputs["runtime_node_smoke"])
    assert "public-key-value" not in smoke_text
    assert "very-secret-value" not in smoke_text


def test_cli_runtime_build_node_builds_clients_without_running_node(tmp_path, monkeypatch) -> None:
    pytest.importorskip("nautilus_trader")
    from lean_projects.crypto_relative_momentum_v1_26 import nautilus_validation_cli

    def fail_if_called(*args, **kwargs):
        raise AssertionError("market data should not be loaded for runtime build node")

    monkeypatch.setattr(
        nautilus_validation_cli,
        "load_project_market_data",
        fail_if_called,
    )
    monkeypatch.setenv("BINANCE_SANDBOX_KEY", "public-key-value")
    monkeypatch.setenv("BINANCE_SANDBOX_SECRET", "very-secret-value")

    outputs = nautilus_validation_cli.main(
        [
            "--engine",
            "nautilus",
            "--runtime-manifest-only",
            "--runtime-node-smoke",
            "--runtime-build-node",
            "--runtime-mode",
            "sandbox",
            "--report-dir",
            str(tmp_path / "report"),
            "--symbol-whitelist",
            "BTCUSDT,ETHUSDT",
            "--max-notional-usdt",
            "25",
            "--api-key-env",
            "BINANCE_SANDBOX_KEY",
            "--api-secret-env",
            "BINANCE_SANDBOX_SECRET",
        ]
    )

    smoke = json.loads(outputs["runtime_node_smoke"].read_text())
    smoke_text = json.dumps(smoke)
    assert smoke["status"] == "ok"
    assert smoke["is_built"] is True
    assert smoke["build_called"] is True
    assert smoke["run_called"] is False
    assert smoke["network_started"] is False
    assert smoke["registered_data_factories"] == ["BINANCE"]
    assert smoke["registered_exec_factories"] == ["BINANCE"]
    assert smoke["built_data_clients"] == ["BINANCE"]
    assert smoke["built_exec_clients"] == ["BINANCE"]
    assert "public-key-value" not in smoke_text
    assert "very-secret-value" not in smoke_text
