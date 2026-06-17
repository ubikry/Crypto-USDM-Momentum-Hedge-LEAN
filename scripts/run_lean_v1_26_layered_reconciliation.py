from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lean_workspace.crypto_relative_momentum_v1_26.artifact_reconciliation import (
    reconcile_l0_data_artifact,
    reconcile_engine_backtest_artifact,
    reconcile_target_alignment_artifact,
)
from lean_workspace.crypto_relative_momentum_v1_26.reconciliation_schema import RECONCILIATION_LAYERS
from lean_workspace.crypto_relative_momentum_v1_26.reconciliation_report import (
    ReconciliationReportInput,
    write_reconciliation_report,
)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="运行 LEAN v1.26 分层对账。")
    parser.add_argument("--project-root", type=Path, default=Path("."))
    parser.add_argument("--report-dir", type=Path, default=Path("reports/lean_v1_26_layered_reconciliation"))
    parser.add_argument("--lean-data-dir", type=Path)
    parser.add_argument("--target-alignment-dir", type=Path)
    parser.add_argument("--engine-backtest-dir", type=Path)
    parser.add_argument("--legacy-report-dir", type=Path)
    parser.add_argument("--start", default="2024-10-25T00:00:00Z")
    parser.add_argument("--end", default="2025-01-10T00:00:00Z")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> dict[str, Path]:
    args = parse_args(argv)
    project_root = args.project_root.resolve()
    report_dir = args.report_dir.resolve()
    layer_status = {
        "L0": "failed",
        "L1": "pending",
        "L2": "pending",
        "L3": "pending",
        "L4": "pending",
        "L5": "pending",
        "L6": "pending",
        "L7": "pending",
        "L8": "pending",
    }
    evidence_files: dict[str, Path] = {}
    diff_frames: list[pd.DataFrame] = []
    breakpoint_notes = [
        "L0 尚未接入真实旧版/LEAN 快照；当前报告先汇总已经存在的下游真实产物。"
    ]

    target_alignment_dir = (
        resolve_user_path(project_root, args.target_alignment_dir)
        if args.target_alignment_dir
        else None
    )
    lean_data_dir = resolve_lean_data_dir(project_root, args.lean_data_dir)
    if lean_data_dir:
        l0_result = reconcile_l0_data_artifact(
            project_root,
            lean_data_dir,
            report_dir,
            rebalance_times_utc=target_alignment_rebalance_times(target_alignment_dir),
        )
        layer_status.update(l0_result.layer_status)
        evidence_files.update(l0_result.evidence_files)
        if not l0_result.diff_rows.empty:
            diff_frames.append(l0_result.diff_rows)
        breakpoint_notes = [note for note in breakpoint_notes if "L0 尚未接入" not in note]
        breakpoint_notes.extend(l0_result.breakpoint_notes)

    if target_alignment_dir:
        target_result = reconcile_target_alignment_artifact(target_alignment_dir, report_dir)
        layer_status.update(target_result.layer_status)
        evidence_files.update(target_result.evidence_files)
        if not target_result.diff_rows.empty:
            diff_frames.append(target_result.diff_rows)
        breakpoint_notes.extend(target_result.breakpoint_notes)

    if args.engine_backtest_dir:
        engine_backtest_dir = resolve_user_path(project_root, args.engine_backtest_dir)
        legacy_report_dir = (
            resolve_user_path(project_root, args.legacy_report_dir)
            if args.legacy_report_dir
            else None
        )
        engine_result = reconcile_engine_backtest_artifact(
            engine_backtest_dir,
            report_dir,
            legacy_report_dir=legacy_report_dir,
        )
        layer_status.update(engine_result.layer_status)
        evidence_files.update(engine_result.evidence_files)
        if not engine_result.diff_rows.empty:
            diff_frames.append(engine_result.diff_rows)
        breakpoint_notes.extend(engine_result.breakpoint_notes)

    diff_rows = pd.concat(diff_frames, ignore_index=True, sort=False) if diff_frames else pd.DataFrame()
    first_failed = first_failed_layer(layer_status)
    return write_reconciliation_report(
        ReconciliationReportInput(
            report_dir=report_dir,
            layer_status=layer_status,
            first_failed_layer=first_failed,
            breakpoint_message=" ".join(breakpoint_notes),
            next_action=next_action_for_first_failed_layer(first_failed),
            evidence_files=evidence_files,
            diff_rows=diff_rows,
        )
    )


def resolve_user_path(project_root: Path, value: Path) -> Path:
    path = value if value.is_absolute() else project_root / value
    return path.resolve()


def resolve_lean_data_dir(project_root: Path, explicit_value: Path | None) -> Path | None:
    if explicit_value:
        return resolve_user_path(project_root, explicit_value)
    if not has_legacy_raw_kline_data(project_root):
        return None
    default_relative = Path("lean_workspace") / "data" / "custom" / "crypto-relative-momentum-v1-26"
    candidates = [
        project_root / default_relative,
        Path.cwd() / default_relative,
        REPO_ROOT / default_relative,
    ]
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if (resolved / "usdm_hourly").is_dir():
            return resolved
    return None


def has_legacy_raw_kline_data(project_root: Path) -> bool:
    raw_kline_dir = project_root / "data" / "raw" / "klines" / "1h"
    return raw_kline_dir.is_dir() and any(raw_kline_dir.glob("*.parquet"))


def target_alignment_rebalance_times(target_alignment_dir: Path | None) -> list[str] | None:
    if target_alignment_dir is None:
        return None
    scopes: list[set[str]] = []
    for filename in ["期望目标权重.csv", "原生目标权重.csv"]:
        path = target_alignment_dir / filename
        if not path.exists() or path.stat().st_size == 0:
            continue
        frame = pd.read_csv(path)
        if frame.empty:
            continue
        time_column = "时间" if "时间" in frame.columns else frame.columns[0]
        times = pd.to_datetime(frame[time_column], utc=True).map(lambda value: value.isoformat())
        scopes.append(set(times))
    if not scopes:
        return None
    common = scopes[0]
    for scope in scopes[1:]:
        common = common.intersection(scope)
    return sorted(common)


def first_failed_layer(layer_status: dict[str, str]) -> str | None:
    for layer in RECONCILIATION_LAYERS:
        status = layer_status.get(layer.code)
        if status != "passed" and status != "diagnostic":
            return layer.code
    return None


def next_action_for_first_failed_layer(layer: str | None) -> str:
    if layer is None:
        return "L0-L8 分层对账已通过；可以使用全样本 LEAN 年度/季度报告复核策略表现，剩余收益差异继续进入执行与会计口径归因。"
    if layer == "L0":
        return "接入或修复旧研究层和 LEAN custom data 的 L0 快照，然后从时间与数据层重新对账。"
    return f"按第一失败层 {layer} 继续定位，只修改该层对应的模型或对账产物。"


if __name__ == "__main__":
    main()
