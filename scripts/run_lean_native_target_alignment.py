from __future__ import annotations

import argparse
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lean_projects.crypto_relative_momentum_v1_26.data_loader import load_project_market_data
from lean_projects.crypto_relative_momentum_v1_26.strategy_runtime import build_v1_26_runner
from lean_workspace.crypto_relative_momentum_v1_26.alignment_report import write_target_alignment_report
from lean_workspace.crypto_relative_momentum_v1_26.export_data import export_lean_custom_dataset
from lean_workspace.crypto_relative_momentum_v1_26.target_alignment import (
    compare_target_frames,
    run_native_rebalance_loop,
)


def main() -> None:
    args = parse_args()
    project_root = Path(args.project_root).resolve()
    report_dir = Path(args.report_dir).resolve()
    data = load_project_market_data(
        project_root=project_root,
        start=args.start,
        end=args.end,
    )
    if args.export_lean_data_dir:
        export_lean_custom_dataset(
            output_dir=Path(args.export_lean_data_dir).resolve(),
            close=data.close,
            quote_volume=data.quote_volume,
            funding=data.funding,
            membership=data.membership,
        )

    native = run_native_rebalance_loop(
        close=data.close,
        quote_volume=data.quote_volume,
        funding=data.funding,
        membership=data.membership,
        market_top_n=args.market_top_n,
        liquidity_window_hours=args.liquidity_window_days * 24,
    )
    expected_run = build_v1_26_runner(
        fee_bps=args.fee_bps,
        market_top_n=args.market_top_n,
        liquidity_window_days=args.liquidity_window_days,
    ).run(
        close=data.close,
        quote_volume=data.quote_volume,
        funding=data.funding,
        membership=data.membership,
    )
    expected_targets = expected_run.weights.reindex(
        index=native.targets.index,
        columns=native.targets.columns,
        fill_value=0.0,
    )
    comparison = compare_target_frames(
        native=native.targets,
        expected=expected_targets,
        tolerance=args.tolerance,
    )
    files = write_target_alignment_report(
        output_dir=report_dir,
        native_targets=native.targets,
        expected_targets=expected_targets,
        comparison=comparison,
        title="LEAN-native v1.26 目标权重对齐",
    )
    native.decisions.to_csv(report_dir / "原生调仓决策.csv", index=False)
    native.exclusions.to_csv(report_dir / "原生排除事件.csv", index=False)
    native.stop_events.to_csv(report_dir / "原生止损事件.csv", index=False)
    print(f"输出目录：{report_dir}")
    print(f"输出文件数：{len(files) + 3}")
    print(f"最大绝对差异：{comparison.max_abs_diff}")
    print(f"差异单元格数：{comparison.mismatch_count}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="运行 LEAN-native v1.26 目标权重对齐。")
    parser.add_argument("--project-root", default=".", help="包含 data/ 和 reports/ 的项目根目录。")
    parser.add_argument("--start", default="2024-01-01T00:00:00Z", help="UTC 起始时间，包含。")
    parser.add_argument("--end", default="2026-06-06T06:00:00Z", help="UTC 结束时间，不包含。")
    parser.add_argument("--report-dir", default=str(Path("reports") / "lean_native_v1_26_target_alignment"))
    parser.add_argument("--export-lean-data-dir", default="", help="可选：导出 LEAN custom data 的目录。")
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--market-top-n", type=int, default=80)
    parser.add_argument("--liquidity-window-days", type=int, default=300)
    parser.add_argument("--tolerance", type=float, default=1e-12)
    return parser.parse_args()


if __name__ == "__main__":
    main()
