from __future__ import annotations

import argparse
import os
from pathlib import Path

import pandas as pd

from .data_loader import ProjectMarketData, load_project_market_data
from .report_writer import BacktestReportInput, write_backtest_report
from .strategy_runtime import V126BacktestRun, build_v1_26_runner


def main() -> None:
    args = parse_args()
    project_root = Path(args.project_root).resolve()
    report_dir = Path(args.report_dir).resolve()
    start = normalize_utc(args.start)
    end = normalize_utc(args.end)
    if end <= start:
        raise ValueError("--end must be later than --start")

    print("读取 LEAN v1.26 回测数据...", flush=True)
    data = load_project_market_data(project_root, start=start, end=end)
    print(f"数据形状：close={data.close.shape}, funding={data.funding.shape}", flush=True)

    print("运行 LEAN v1.26 隔离回测...", flush=True)
    result = run_backtest(
        data=data,
        fee_bps=args.fee_bps,
        market_top_n=args.market_top_n,
        liquidity_window_days=args.liquidity_window_days,
    )
    files = write_backtest_report(
        BacktestReportInput(
            report_dir=report_dir,
            start=start,
            end=end,
            close_shape=data.close.shape,
            equity_curve=result.equity_curve,
            weights=result.weights,
            signal_weights=result.signal_weights,
            entry_filter_events=result.entry_filter_events,
            stop_events=result.stop_events,
            data_root=str(project_root),
        )
    )
    print(f"报告目录：{report_dir}", flush=True)
    print(f"输出文件数：{len(files)}", flush=True)
    metrics = pd.read_csv(report_dir / "回测指标.csv")
    print(metrics.to_string(index=False), flush=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="运行 LEAN v1.26 隔离回测并生成中文报告。")
    parser.add_argument(
        "--project-root",
        default=os.environ.get("CRM_PROJECT_ROOT", str(Path.cwd())),
        help="包含 data/ 与 reports/ 的项目根目录。",
    )
    parser.add_argument("--start", default="2024-01-01T00:00:00Z")
    parser.add_argument("--end", default="2026-06-06T06:00:00Z")
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--market-top-n", type=int, default=80)
    parser.add_argument("--liquidity-window-days", type=int, default=300)
    parser.add_argument("--report-dir", default=str(Path("reports") / "lean_v1_26_backtest"))
    return parser.parse_args()


def run_backtest(data: ProjectMarketData, fee_bps: float, market_top_n: int, liquidity_window_days: int) -> V126BacktestRun:
    return build_v1_26_runner(
        fee_bps=fee_bps,
        market_top_n=market_top_n,
        liquidity_window_days=liquidity_window_days,
    ).run(
        close=data.close,
        quote_volume=data.quote_volume,
        funding=data.funding,
        membership=data.membership,
    )


def normalize_utc(value: str | pd.Timestamp) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


if __name__ == "__main__":
    main()
