from __future__ import annotations

import argparse
from pathlib import Path
import sys

import pandas as pd


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lean_projects.crypto_relative_momentum_v1_26.data_loader import load_project_market_data
from lean_projects.crypto_relative_momentum_v1_26.signal_model import (
    V126SignalModel,
    write_signal_diagnostics,
)
from lean_projects.crypto_relative_momentum_v1_26.portfolio_model import V126PortfolioConstructionModel
from lean_projects.crypto_relative_momentum_v1_26.strategy_runtime import align_market_data_to_rebalance_anchor
from lean_workspace.crypto_relative_momentum_v1_26.af_target_alignment import (
    run_af_rebalance_loop,
    write_af_rebalance_diagnostics,
)
from lean_workspace.crypto_relative_momentum_v1_26.alignment_report import write_target_alignment_report
from lean_workspace.crypto_relative_momentum_v1_26.profile import get_strategy_profile
from lean_workspace.crypto_relative_momentum_v1_26.target_alignment import compare_target_frames


def main() -> None:
    args = parse_args()
    project_root = Path(args.project_root).resolve()
    report_dir = Path(args.report_dir).resolve()
    membership_file = resolve_against_project_root(args.membership_file, project_root)
    expected_targets_file = resolve_report_path(args.expected_targets, project_root)
    data = load_project_market_data(
        project_root=project_root,
        start=args.start,
        end=args.end,
        membership_file=membership_file,
    )
    profile = get_strategy_profile("v1_26").with_overrides(
        market_top_n=args.market_top_n,
        liquidity_window_hours=args.liquidity_window_days * 24,
    )
    actual = run_af_rebalance_loop(
        close=data.close,
        quote_volume=data.quote_volume,
        funding=data.funding,
        membership=data.membership,
        profile=profile,
    )
    expected_targets = load_expected_targets(expected_targets_file).reindex(
        index=actual.targets.index,
        columns=actual.targets.columns,
        fill_value=0.0,
    )
    comparison = compare_target_frames(
        native=actual.targets,
        expected=expected_targets,
        tolerance=args.tolerance,
    )
    files = write_target_alignment_report(
        output_dir=report_dir,
        native_targets=actual.targets,
        expected_targets=expected_targets,
        comparison=comparison,
        title="LEAN Algorithm Framework v1.26 目标权重对齐",
    )
    expected_diagnostic_files = write_expected_signal_diagnostics(
        close=data.close,
        quote_volume=data.quote_volume,
        membership=data.membership,
        profile=profile,
        output_dir=report_dir,
        rebalance_times=af_diagnostic_rebalance_times(actual),
    )
    expected_l4_weight_files = write_expected_l4_weight_stages(
        close=data.close,
        quote_volume=data.quote_volume,
        funding=data.funding,
        membership=data.membership,
        profile=profile,
        output_dir=report_dir,
        rebalance_times=actual.entry_filter_targets.index,
    )
    expected_l4_files = write_expected_l4_events(expected_targets_file.parent, report_dir)
    actual.rebalances.to_csv(report_dir / "AF调仓记录.csv", index=False)
    actual.exclusions.to_csv(report_dir / "AF开仓过滤事件.csv", index=False)
    actual.stop_events.to_csv(report_dir / "AF止损事件.csv", index=False)
    diagnostic_files = write_af_rebalance_diagnostics(actual, report_dir)
    print(f"输出目录：{report_dir}")
    print(f"输出文件数：{len(files) + 3 + len(diagnostic_files) + len(expected_diagnostic_files) + len(expected_l4_files) + len(expected_l4_weight_files)}")
    print(f"最大绝对差异：{comparison.max_abs_diff}")
    print(f"差异单元格数：{comparison.mismatch_count}")


def load_expected_targets(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    time_column = "时间" if "时间" in frame.columns else frame.columns[0]
    index = pd.to_datetime(frame.pop(time_column), utc=True)
    frame.index = index
    return frame.astype(float).sort_index()


def af_diagnostic_rebalance_times(actual: object) -> list[pd.Timestamp]:
    candidates = getattr(actual, "candidates", pd.DataFrame())
    if candidates.empty or "调仓执行时间" not in candidates.columns:
        return list(getattr(actual, "targets").index)
    return sorted(pd.to_datetime(candidates["调仓执行时间"], utc=True).drop_duplicates().tolist())


def write_expected_signal_diagnostics(
    close: pd.DataFrame,
    quote_volume: pd.DataFrame,
    membership: pd.DataFrame,
    profile: object,
    output_dir: str | Path,
    rebalance_times: object | None = None,
) -> dict[str, Path]:
    model = V126SignalModel(
        market_top_n=int(profile.market_top_n),
        liquidity_window_days=int(profile.liquidity_window_hours // 24),
        lookback_hours=int(profile.momentum_lookback_hours),
        rebalance_hours=1,
        top_n=int(min(profile.long_count, profile.short_count)),
        gross_exposure=float(profile.long_gross + profile.short_gross),
    )
    diagnostics = model.build_hourly_diagnostics(
        close=close,
        quote_volume=quote_volume,
        membership=membership,
    )
    diagnostics = shift_signal_diagnostic_rebalance_times(diagnostics, hours=1)
    if rebalance_times is not None:
        diagnostics = filter_signal_diagnostics_to_rebalance_times(diagnostics, rebalance_times)
    return write_signal_diagnostics(diagnostics, output_dir)


def shift_signal_diagnostic_rebalance_times(diagnostics: object, hours: int) -> object:
    return type(diagnostics)(
        candidates=shift_frame_rebalance_time(diagnostics.candidates, hours),
        features=shift_frame_rebalance_time(diagnostics.features, hours),
        rankings=shift_frame_rebalance_time(diagnostics.rankings, hours),
    )


def shift_frame_rebalance_time(frame: pd.DataFrame, hours: int) -> pd.DataFrame:
    if frame.empty or "调仓执行时间" not in frame.columns:
        return frame.copy()
    result = frame.copy()
    shifted = pd.to_datetime(result["调仓执行时间"], utc=True) + pd.Timedelta(hours=hours)
    result["调仓执行时间"] = shifted.map(lambda value: value.isoformat())
    return result


def filter_signal_diagnostics_to_rebalance_times(diagnostics: object, rebalance_times: object) -> object:
    allowed_times = {
        pd.Timestamp(timestamp).tz_convert("UTC").isoformat()
        if pd.Timestamp(timestamp).tzinfo is not None
        else pd.Timestamp(timestamp).tz_localize("UTC").isoformat()
        for timestamp in rebalance_times
    }
    return type(diagnostics)(
        candidates=filter_frame_by_rebalance_times(diagnostics.candidates, allowed_times),
        features=filter_frame_by_rebalance_times(diagnostics.features, allowed_times),
        rankings=filter_frame_by_rebalance_times(diagnostics.rankings, allowed_times),
    )


def filter_frame_by_rebalance_times(frame: pd.DataFrame, allowed_times: set[str]) -> pd.DataFrame:
    if frame.empty or "调仓执行时间" not in frame.columns:
        return frame.copy()
    normalized = pd.to_datetime(frame["调仓执行时间"], utc=True).map(lambda value: value.isoformat())
    return frame.loc[normalized.isin(allowed_times)].copy()


def write_expected_l4_events(source_report_dir: str | Path, output_dir: str | Path) -> dict[str, Path]:
    source_dir = Path(source_report_dir)
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    mapping = {
        "期望开仓过滤事件": ("开仓过滤事件.csv", directory / "期望开仓过滤事件.csv"),
        "期望止损事件": ("止损事件.csv", directory / "期望止损事件.csv"),
    }
    outputs: dict[str, Path] = {}
    for label, (source_name, output_path) in mapping.items():
        source_path = source_dir / source_name
        if not source_path.exists():
            continue
        pd.read_csv(source_path).to_csv(output_path, index=False)
        outputs[label] = output_path
    return outputs


def write_expected_l4_weight_stages(
    close: pd.DataFrame,
    quote_volume: pd.DataFrame,
    funding: pd.DataFrame,
    membership: pd.DataFrame,
    profile: object,
    output_dir: str | Path,
    rebalance_times: object | None = None,
) -> dict[str, Path]:
    rebalance_frequency_hours = int(getattr(profile, "rebalance_frequency_hours", 24))
    signal_model = V126SignalModel(
        market_top_n=int(profile.market_top_n),
        liquidity_window_days=int(profile.liquidity_window_hours // 24),
        lookback_hours=int(profile.momentum_lookback_hours),
        rebalance_hours=1,
        top_n=int(min(profile.long_count, profile.short_count)),
        gross_exposure=float(profile.long_gross + profile.short_gross),
    )
    portfolio_model = V126PortfolioConstructionModel(
        rebalance_timezone=str(profile.rebalance_timezone),
        rebalance_anchor_hour=int(profile.rebalance_anchor_hour),
        rebalance_frequency_hours=rebalance_frequency_hours,
        entry_vol_window_hours=int(profile.entry_vol_window_hours),
        entry_vol_quantile=float(profile.entry_vol_quantile),
        entry_block_hours=int(profile.entry_block_hours),
    )
    aligned_close, aligned_quote_volume, _ = align_market_data_to_rebalance_anchor(
        close=close,
        quote_volume=quote_volume,
        funding=funding,
        rebalance_timezone=str(profile.rebalance_timezone),
        rebalance_anchor_hour=int(profile.rebalance_anchor_hour),
        rebalance_frequency_hours=rebalance_frequency_hours,
    )
    signal_weights = signal_model.build_hourly_targets(
        close=aligned_close,
        quote_volume=aligned_quote_volume,
        membership=membership,
    )
    scheduled_weights = portfolio_model.build_planned_weights(signal_weights)
    entry_filter_weights, _ = portfolio_model.apply_entry_filter(
        close=aligned_close,
        base_weights=scheduled_weights,
    )
    if rebalance_times is not None:
        signal_weights = filter_weight_frame_to_rebalance_times(signal_weights, rebalance_times)
        scheduled_weights = filter_weight_frame_to_rebalance_times(scheduled_weights, rebalance_times)
        entry_filter_weights = filter_weight_frame_to_rebalance_times(entry_filter_weights, rebalance_times)
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    outputs = {
        "期望信号权重": directory / "期望信号权重.csv",
        "期望调仓计划权重": directory / "期望调仓计划权重.csv",
        "期望开仓过滤后目标权重": directory / "期望开仓过滤后目标权重.csv",
    }
    with_timestamp_column(signal_weights).to_csv(outputs["期望信号权重"], index=False)
    with_timestamp_column(scheduled_weights).to_csv(outputs["期望调仓计划权重"], index=False)
    with_timestamp_column(entry_filter_weights).to_csv(outputs["期望开仓过滤后目标权重"], index=False)
    return outputs


def filter_weight_frame_to_rebalance_times(frame: pd.DataFrame, rebalance_times: object) -> pd.DataFrame:
    allowed = pd.DatetimeIndex([normalize_utc_timestamp(timestamp) for timestamp in rebalance_times])
    return frame.reindex(index=allowed, columns=frame.columns, fill_value=0.0)


def normalize_utc_timestamp(value: object) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def with_timestamp_column(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    if result.empty:
        return pd.DataFrame(columns=["时间"])
    result.insert(0, "时间", pd.DatetimeIndex(result.index).map(lambda value: value.isoformat()))
    return result


def resolve_against_project_root(value: str, project_root: Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return project_root / path


def resolve_report_path(value: str, project_root: Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    for candidate in [Path.cwd() / path, REPO_ROOT / path, project_root / path]:
        if candidate.exists():
            return candidate.resolve()
    return (REPO_ROOT / path).resolve()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="运行 LEAN Algorithm Framework v1.26 目标权重对齐。")
    parser.add_argument("--project-root", default=".", help="包含 data/ 与 reports/ 的项目根目录。")
    parser.add_argument("--start", default="2024-01-01T00:00:00Z", help="UTC 起始时间，包含。")
    parser.add_argument("--end", default="2026-06-06T06:00:00Z", help="UTC 结束时间，不包含。")
    parser.add_argument(
        "--membership-file",
        default=str(Path("reports") / "v1_point_in_time_market_cap_coincodex_historical_universe" / "半年度市值名单明细.csv"),
    )
    parser.add_argument(
        "--expected-targets",
        default=str(Path("reports") / "lean_v1_26_backtest" / "目标权重.csv"),
    )
    parser.add_argument("--report-dir", default=str(Path("reports") / "lean_af_v1_26_target_alignment"))
    parser.add_argument("--market-top-n", type=int, default=80)
    parser.add_argument("--liquidity-window-days", type=int, default=300)
    parser.add_argument("--tolerance", type=float, default=1e-12)
    return parser.parse_args()


if __name__ == "__main__":
    main()
