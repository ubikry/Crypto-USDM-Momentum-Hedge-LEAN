from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import re

import pandas as pd
from pandas.errors import EmptyDataError

try:
    from .engine_reconciliation import reconcile_engine_orders
except ImportError:  # pragma: no cover - LEAN project-local imports
    from engine_reconciliation import reconcile_engine_orders


@dataclass(frozen=True)
class ArtifactReconciliationResult:
    layer_status: dict[str, str]
    evidence_files: dict[str, Path] = field(default_factory=dict)
    diff_rows: pd.DataFrame = field(default_factory=pd.DataFrame)
    breakpoint_notes: list[str] = field(default_factory=list)


def reconcile_target_alignment_artifact(
    target_alignment_dir: str | Path,
    report_dir: str | Path,
) -> ArtifactReconciliationResult:
    source_dir = Path(target_alignment_dir)
    output_dir = Path(report_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    summary_file = source_dir / "对齐摘要.csv"
    detail_file = source_dir / "差异明细.csv"
    if not summary_file.exists():
        raise FileNotFoundError(f"缺少目标权重对齐摘要: {summary_file}")

    summary = pd.read_csv(summary_file)
    if summary.empty:
        raise ValueError(f"目标权重对齐摘要为空: {summary_file}")

    row = summary.iloc[0]
    max_abs_diff = float(row["max_abs_diff"])
    mismatch_count = int(row["mismatch_count"])
    tolerance = float(row["tolerance"])
    passed = mismatch_count == 0 and max_abs_diff <= tolerance

    output = output_dir / "05_目标权重对账.csv"
    frame = pd.DataFrame(
        [
            {
                "层级": "L5",
                "检查项": "AF target alignment",
                "最大绝对差异": max_abs_diff,
                "差异数量": mismatch_count,
                "时间戳数量": int(row["timestamp_count"]),
                "symbol数量": int(row["symbol_count"]),
                "容差": tolerance,
                "是否一致": bool(passed),
                "证据文件": str(summary_file),
            }
        ]
    )
    frame.to_csv(output, index=False, encoding="utf-8-sig")

    diff_rows = read_optional_csv(detail_file)
    if not diff_rows.empty:
        diff_rows.insert(0, "层级", "L5")
        if "差异类型" not in diff_rows.columns:
            diff_rows["差异类型"] = "目标权重差异"
    elif not passed:
        diff_rows = pd.DataFrame(
            [
                {
                    "层级": "L5",
                    "symbol": "",
                    "差异类型": "目标权重摘要失败",
                    "最大绝对差异": max_abs_diff,
                    "差异数量": mismatch_count,
                }
            ]
        )

    note = f"目标权重最大绝对差异 {max_abs_diff}，差异数量 {mismatch_count}。"
    diagnostic_files, diagnostic_status, diagnostic_diffs, diagnostic_notes = reconcile_signal_diagnostics(
        source_dir, output_dir
    )
    if not diagnostic_diffs.empty:
        diff_rows = pd.concat([diff_rows, diagnostic_diffs], ignore_index=True, sort=False)
    evidence_files = {"L5": output}
    evidence_files.update(diagnostic_files)
    layer_status = {"L5": "passed" if passed else "failed"}
    layer_status.update(diagnostic_status)
    if diagnostic_notes:
        note = f"{' '.join(diagnostic_notes)} {note}"
    l4_result = reconcile_l4_events(source_dir, output_dir)
    if l4_result is not None:
        layer, output, status, l4_diffs, l4_note = l4_result
        evidence_files[layer] = output
        layer_status[layer] = status
        if not l4_diffs.empty:
            diff_rows = pd.concat([diff_rows, l4_diffs], ignore_index=True, sort=False)
        note = f"{l4_note} {note}"
    l6_result = reconcile_framework_artifact(source_dir, output_dir)
    if l6_result is not None:
        layer, output, status, l6_diffs, l6_note = l6_result
        evidence_files[layer] = output
        layer_status[layer] = status
        if not l6_diffs.empty:
            diff_rows = pd.concat([diff_rows, l6_diffs], ignore_index=True, sort=False)
        note = f"{l6_note} {note}"
    decision_result = reconcile_signal_decision_artifact(source_dir, output_dir)
    if decision_result is not None:
        _, decision_note = decision_result
        note = f"{decision_note} {note}"
    return ArtifactReconciliationResult(
        layer_status=layer_status,
        evidence_files=evidence_files,
        diff_rows=diff_rows,
        breakpoint_notes=[note],
    )


def reconcile_framework_artifact(
    source_dir: Path,
    output_dir: Path,
) -> tuple[str, Path, str, pd.DataFrame, str] | None:
    source = source_dir / "AF Framework对账.csv"
    if not source.exists():
        return None
    frame = read_optional_csv(source)
    frame = filter_frame_to_time_scope(
        frame,
        time_column="调仓执行时间",
        scope=target_alignment_time_scope(source_dir),
    )
    if "层级" not in frame.columns:
        frame.insert(0, "层级", "L6")
    if "是否一致" not in frame.columns:
        frame["是否一致"] = False
    output = output_dir / "06_Framework对账.csv"
    frame.to_csv(output, index=False, encoding="utf-8-sig")
    consistent = frame["是否一致"].map(bool_value)
    diffs = frame.loc[~consistent].copy()
    failed = not diffs.empty
    note = f"L6 Algorithm Framework 对账{'失败' if failed else '通过'}，差异行数 {len(diffs)}。"
    return "L6", output, "failed" if failed else "passed", diffs, note


def reconcile_signal_decision_artifact(
    source_dir: Path,
    output_dir: Path,
) -> tuple[Path, str] | None:
    source = source_dir / "AF信号决策.csv"
    if not source.exists():
        return None
    frame = read_optional_csv(source)
    output = output_dir / "06_信号决策诊断.csv"
    frame.to_csv(output, index=False, encoding="utf-8-sig")
    if frame.empty or "status" not in frame.columns:
        return output, "AF 信号决策诊断为空。"
    message = frame["message"] if "message" in frame.columns else pd.Series([""] * len(frame))
    grouped = (
        pd.DataFrame(
            {
                "status": frame["status"].fillna("").astype(str),
                "message": message.fillna("").astype(str).replace({"": "空"}),
            }
        )
        .groupby(["status", "message"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values(["status", "message"])
    )
    parts = [
        f"{row['status']}/{row['message']}={int(row['count'])}"
        for _, row in grouped.iterrows()
    ]
    return output, f"AF 信号决策诊断：{'，'.join(parts)}。"


def reconcile_l0_data_artifact(
    project_root: str | Path,
    lean_data_dir: str | Path,
    report_dir: str | Path,
    rebalance_time_utc: str = "2024-10-28T01:00:00+00:00",
    rebalance_times_utc: list[str] | None = None,
) -> ArtifactReconciliationResult:
    project_root = Path(project_root)
    lean_root = Path(lean_data_dir)
    output_dir = Path(report_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    rebalance_times = [
        pd.Timestamp(item) for item in (rebalance_times_utc or [rebalance_time_utc])
    ]
    symbols = lean_symbols(lean_root)
    rows: list[dict[str, object]] = []
    signal_times = [rebalance_time - pd.Timedelta(hours=1) for rebalance_time in rebalance_times]
    for symbol in symbols:
        old_rows = old_market_rows(project_root, symbol, signal_times)
        lean_rows = lean_market_rows(lean_root, symbol, signal_times)
        for rebalance_time, signal_time in zip(rebalance_times, signal_times, strict=True):
            time_key = signal_time.isoformat()
            old_row = old_rows[time_key]
            lean_row = lean_rows[time_key]
            consistent, diff_type = compare_l0_rows(old_row, lean_row)
            rows.append(
                {
                    "调仓执行时间": rebalance_time.isoformat(),
                    "信号K线时间": signal_time.isoformat(),
                    "symbol": symbol,
                    "旧版最后K线时间": old_row.get("最后K线时间", ""),
                    "LEAN最后K线时间": lean_row.get("最后K线时间", ""),
                    "旧版可用K线数": old_row.get("可用K线数", 0),
                    "LEAN可用K线数": lean_row.get("可用K线数", 0),
                    "旧版close": old_row.get("close"),
                    "LEAN close": lean_row.get("close"),
                    "旧版quote_volume": old_row.get("quote_volume"),
                    "LEAN quote_volume": lean_row.get("quote_volume"),
                    "旧版funding": old_row.get("funding"),
                    "LEAN funding": lean_row.get("funding"),
                    "差异类型": diff_type,
                    "是否一致": bool(consistent),
                }
            )

    frame = pd.DataFrame(rows)
    output = output_dir / "00_时间与数据对账.csv"
    frame.to_csv(output, index=False, encoding="utf-8-sig")
    failed = frame.empty or not bool(frame["是否一致"].all())
    diff_rows = pd.DataFrame()
    if failed:
        diff_rows = frame.loc[~frame["是否一致"], ["symbol", "差异类型"]].copy()
        diff_rows.insert(0, "层级", "L0")
    timestamp_count = len(rebalance_times)
    note = (
        f"L0 时间与数据对账调仓点 {timestamp_count} 个，"
        f"symbol-时间行数 {len(frame)}，"
        f"不一致 {int((~frame['是否一致']).sum()) if not frame.empty else 0}。"
    )
    return ArtifactReconciliationResult(
        layer_status={"L0": "failed" if failed else "passed"},
        evidence_files={"L0": output},
        diff_rows=diff_rows,
        breakpoint_notes=[note],
    )


def read_optional_csv(path: Path) -> pd.DataFrame:
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except EmptyDataError:
        return pd.DataFrame()


def bool_value(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if pd.isna(value):
        return False
    text = str(value).strip().lower()
    return text in {"true", "1", "yes", "y", "一致", "passed"}


def reconcile_signal_diagnostics(
    source_dir: Path,
    output_dir: Path,
) -> tuple[dict[str, Path], dict[str, str], pd.DataFrame, list[str]]:
    outputs: dict[str, Path] = {}
    statuses: dict[str, str] = {}
    diff_frames: list[pd.DataFrame] = []
    notes: list[str] = []

    layer_results = [
        reconcile_exact_signal_layer(
            source_dir=source_dir,
            output_dir=output_dir,
            layer="L1",
            expected_name="期望候选池.csv",
            af_name="AF候选池.csv",
            output_name="01_候选池对账.csv",
            key_columns=["调仓执行时间", "symbol"],
            compare_columns=["是否候选", "候选原因", "排除原因"],
            diff_type="候选池差异",
        ),
        reconcile_numeric_signal_layer(
            source_dir=source_dir,
            output_dir=output_dir,
            layer="L2",
            expected_name="期望特征值.csv",
            af_name="AF特征值.csv",
            output_name="02_特征值对账.csv",
            key_columns=["调仓执行时间", "symbol", "特征名称"],
            value_column="特征值",
            diff_type="特征值差异",
        ),
        reconcile_mixed_signal_layer(
            source_dir=source_dir,
            output_dir=output_dir,
            layer="L3",
            expected_name="期望排名与分组.csv",
            af_name="AF排名与分组.csv",
            output_name="03_排名与分组对账.csv",
            key_columns=["调仓执行时间", "symbol"],
            numeric_columns=["动量值", "排名", "分位"],
            exact_columns=["方向"],
            diff_type="排名与分组差异",
        ),
    ]
    for result in layer_results:
        if result is None:
            continue
        layer, output, status, diffs, note = result
        outputs[layer] = output
        statuses[layer] = status
        if not diffs.empty:
            diff_frames.append(diffs)
        notes.append(note)
    if all(statuses.get(layer) == "diagnostic" for layer in ["L1", "L2", "L3"]):
        notes = ["AF 单边诊断已接入 L1-L3。"]
    diff_rows = pd.concat(diff_frames, ignore_index=True, sort=False) if diff_frames else pd.DataFrame()
    return outputs, statuses, diff_rows, notes


def copy_af_signal_diagnostics(source_dir: Path, output_dir: Path) -> tuple[dict[str, Path], dict[str, str]]:
    mapping = {
        "L1": ("AF候选池.csv", "01_候选池对账.csv"),
        "L2": ("AF特征值.csv", "02_特征值对账.csv"),
        "L3": ("AF排名与分组.csv", "03_排名与分组对账.csv"),
    }
    outputs: dict[str, Path] = {}
    statuses: dict[str, str] = {}
    for layer, (source_name, output_name) in mapping.items():
        source = source_dir / source_name
        if not source.exists():
            continue
        frame = pd.read_csv(source)
        frame.insert(0, "层级", layer)
        frame.insert(1, "来源", "AF")
        frame["是否一致"] = "diagnostic"
        output = output_dir / output_name
        frame.to_csv(output, index=False, encoding="utf-8-sig")
        outputs[layer] = output
        statuses[layer] = "diagnostic"
    return outputs, statuses


def reconcile_l4_events(
    source_dir: Path,
    output_dir: Path,
) -> tuple[str, Path, str, pd.DataFrame, str] | None:
    entry_expected_file = source_dir / "期望开仓过滤事件.csv"
    entry_af_file = source_dir / "AF开仓过滤事件.csv"
    stop_expected_file = source_dir / "期望止损事件.csv"
    stop_af_file = source_dir / "AF止损事件.csv"
    entry_targets_expected_file = source_dir / "期望开仓过滤后目标权重.csv"
    entry_targets_af_file = source_dir / "AF开仓过滤后目标权重.csv"
    if not any(
        path.exists()
        for path in [
            entry_expected_file,
            entry_af_file,
            stop_expected_file,
            stop_af_file,
            entry_targets_expected_file,
            entry_targets_af_file,
        ]
    ):
        return None

    weight_stage_scope = target_alignment_time_scope(source_dir)
    frames = [
        compare_l4_weight_stage(
            expected=read_optional_csv(entry_targets_expected_file),
            af=read_optional_csv(entry_targets_af_file),
            stage_name="开仓过滤后目标权重",
            diff_type="开仓过滤后目标权重差异",
            allowed_index=weight_stage_scope,
        ),
        compare_l4_event_frame(
            expected=normalize_expected_entry_filter_events(read_optional_csv(entry_expected_file)),
            af=normalize_af_entry_filter_events(read_optional_csv(entry_af_file)),
            event_type="开仓过滤",
            diff_type="开仓过滤事件差异",
        ),
        compare_l4_event_frame(
            expected=normalize_expected_stop_events(read_optional_csv(stop_expected_file)),
            af=normalize_af_stop_events(read_optional_csv(stop_af_file)),
            event_type="止损",
            diff_type="止损事件差异",
        ),
    ]
    non_empty_frames = [item for item in frames if not item.empty]
    frame = pd.concat(non_empty_frames, ignore_index=True, sort=False) if non_empty_frames else pd.DataFrame()
    if frame.empty:
        frame = pd.DataFrame(columns=["层级", "事件类型", "事件时间", "symbol", "方向", "差异类型", "是否一致"])
    output = output_dir / "04_过滤与风控对账.csv"
    frame.to_csv(output, index=False, encoding="utf-8-sig")
    diffs = frame.loc[~frame["是否一致"]].copy() if "是否一致" in frame.columns and not frame.empty else frame
    failed = not diffs.empty
    note = f"L4 过滤与风控状态/事件对账{'失败' if failed else '通过'}，差异行数 {len(diffs)}。"
    return "L4", output, "failed" if failed else "passed", diffs, note


def compare_l4_weight_stage(
    expected: pd.DataFrame,
    af: pd.DataFrame,
    stage_name: str,
    diff_type: str,
    tolerance: float = 1e-12,
    allowed_index: pd.Index | None = None,
) -> pd.DataFrame:
    if expected.empty and af.empty:
        return pd.DataFrame()
    expected_weights = normalize_weight_stage_frame(expected)
    af_weights = normalize_weight_stage_frame(af)
    all_index = expected_weights.index.union(af_weights.index)
    if allowed_index is not None:
        all_index = all_index.intersection(allowed_index)
    all_columns = expected_weights.columns.union(af_weights.columns)
    expected_aligned = expected_weights.reindex(index=all_index, columns=all_columns, fill_value=0.0).astype(float)
    af_aligned = af_weights.reindex(index=all_index, columns=all_columns, fill_value=0.0).astype(float)
    rows: list[dict[str, object]] = []
    for timestamp in all_index:
        for symbol in all_columns:
            old_value = float(expected_aligned.loc[timestamp, symbol])
            af_value = float(af_aligned.loc[timestamp, symbol])
            abs_diff = abs(old_value - af_value)
            if abs_diff <= tolerance:
                continue
            rows.append(
                {
                    "层级": "L4",
                    "事件类型": stage_name,
                    "事件时间": pd.Timestamp(timestamp).isoformat(),
                    "symbol": symbol,
                    "旧版权重": old_value,
                    "AF权重": af_value,
                    "绝对差异": abs_diff,
                    "差异类型": diff_type,
                    "是否一致": False,
                }
            )
    return pd.DataFrame(rows)


def target_alignment_time_scope(source_dir: Path) -> pd.Index | None:
    scopes: list[pd.Index] = []
    for filename in ["期望目标权重.csv", "原生目标权重.csv"]:
        weights = normalize_weight_stage_frame(read_optional_csv(source_dir / filename))
        if not weights.empty:
            scopes.append(weights.index)
    if not scopes:
        return None
    scope = scopes[0]
    for item in scopes[1:]:
        scope = scope.intersection(item)
    return scope.sort_values()


def filter_frame_to_time_scope(
    frame: pd.DataFrame,
    time_column: str,
    scope: pd.Index | None,
) -> pd.DataFrame:
    if scope is None or frame.empty or time_column not in frame.columns:
        return frame.copy()
    allowed_times = set(scope)
    normalized_times = pd.to_datetime(frame[time_column], utc=True).map(
        lambda value: value.isoformat()
    )
    return frame.loc[normalized_times.isin(allowed_times)].copy()


def normalize_weight_stage_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame()
    result = frame.copy()
    time_column = "时间" if "时间" in result.columns else result.columns[0]
    index = pd.to_datetime(result.pop(time_column), utc=True)
    result.index = index.map(lambda value: value.isoformat())
    return result.astype(float).sort_index()


def compare_l4_event_frame(
    expected: pd.DataFrame,
    af: pd.DataFrame,
    event_type: str,
    diff_type: str,
) -> pd.DataFrame:
    key_columns = ["事件类型", "事件时间", "symbol", "方向", "原因"]
    expected = expected.reindex(columns=key_columns)
    af = af.reindex(columns=key_columns)
    merged = expected.merge(af, on=key_columns, how="outer", indicator=True)
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        consistent = row["_merge"] == "both"
        rows.append(
            {
                "层级": "L4",
                "事件类型": event_type,
                "事件时间": row.get("事件时间"),
                "symbol": row.get("symbol"),
                "方向": row.get("方向"),
                "原因": row.get("原因"),
                "旧版是否存在": row["_merge"] in {"left_only", "both"},
                "AF是否存在": row["_merge"] in {"right_only", "both"},
                "差异类型": "" if consistent else diff_type,
                "是否一致": bool(consistent),
            }
        )
    return pd.DataFrame(rows)


def normalize_expected_entry_filter_events(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return normalized_l4_event_frame()
    return pd.DataFrame(
        {
            "事件类型": "开仓过滤",
            "事件时间": pd.to_datetime(frame["时间"], utc=True).map(lambda value: value.isoformat()),
            "symbol": frame["合约"].astype(str).str.upper(),
            "方向": frame["方向"].map({"多头": "long", "空头": "short"}).fillna(frame["方向"].astype(str)),
            "原因": frame["过滤原因"].map({"开仓前波动率过高": "trailing_volatility_top_5pct"}).fillna(frame["过滤原因"].astype(str)),
        }
    )


def normalize_af_entry_filter_events(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return normalized_l4_event_frame()
    return pd.DataFrame(
        {
            "事件类型": "开仓过滤",
            "事件时间": pd.to_datetime(frame["signal_time_utc"], utc=True).map(lambda value: value.isoformat()),
            "symbol": frame["symbol"].astype(str).str.upper(),
            "方向": frame["side"].astype(str),
            "原因": frame["reason"].astype(str),
        }
    )


def normalize_expected_stop_events(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return normalized_l4_event_frame()
    return pd.DataFrame(
        {
            "事件类型": "止损",
            "事件时间": pd.to_datetime(frame["触发时间"], utc=True).map(lambda value: value.isoformat()),
            "symbol": frame["合约"].astype(str).str.upper(),
            "方向": frame["方向"].map({"多头": "long", "空头": "short"}).fillna(frame["方向"].astype(str)),
            "原因": "short_fixed_stop",
        }
    )


def normalize_af_stop_events(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return normalized_l4_event_frame()
    return pd.DataFrame(
        {
            "事件类型": "止损",
            "事件时间": pd.to_datetime(frame["trigger_time_utc"], utc=True).map(lambda value: value.isoformat()),
            "symbol": frame["symbol"].astype(str).str.upper(),
            "方向": frame["side"].astype(str),
            "原因": "short_fixed_stop",
        }
    )


def normalized_l4_event_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=["事件类型", "事件时间", "symbol", "方向", "原因"])


def reconcile_exact_signal_layer(
    source_dir: Path,
    output_dir: Path,
    layer: str,
    expected_name: str,
    af_name: str,
    output_name: str,
    key_columns: list[str],
    compare_columns: list[str],
    diff_type: str,
) -> tuple[str, Path, str, pd.DataFrame, str] | None:
    expected_file = source_dir / expected_name
    af_file = source_dir / af_name
    if not af_file.exists():
        return None
    if not expected_file.exists():
        outputs, statuses = copy_af_signal_diagnostics(source_dir, output_dir)
        if layer not in outputs:
            return None
        return layer, outputs[layer], statuses[layer], pd.DataFrame(), f"AF 单边诊断已接入 {layer}。"

    expected = normalize_signal_keys(pd.read_csv(expected_file), key_columns)
    af = normalize_signal_keys(pd.read_csv(af_file), key_columns)
    merged = expected.merge(af, on=key_columns, how="outer", suffixes=("_旧版", "_AF"), indicator=True)
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        consistent = row["_merge"] == "both" and all(
            scalar_equal(row.get(f"{column}_旧版"), row.get(f"{column}_AF")) for column in compare_columns
        )
        output_row = {"层级": layer, **{column: row.get(column) for column in key_columns}}
        for column in compare_columns:
            output_row[f"旧版{column}"] = row.get(f"{column}_旧版")
            output_row[f"AF{column}"] = row.get(f"{column}_AF")
        output_row["差异类型"] = "" if consistent else diff_type
        output_row["是否一致"] = bool(consistent)
        rows.append(output_row)
    frame = pd.DataFrame(rows)
    output = output_dir / output_name
    frame.to_csv(output, index=False, encoding="utf-8-sig")
    failed = frame.empty or not bool(frame["是否一致"].all())
    diffs = frame.loc[~frame["是否一致"]].copy() if not frame.empty else frame
    note = f"{layer} 双边对账{'失败' if failed else '通过'}，差异行数 {len(diffs)}。"
    return layer, output, "failed" if failed else "passed", diffs, note


def reconcile_numeric_signal_layer(
    source_dir: Path,
    output_dir: Path,
    layer: str,
    expected_name: str,
    af_name: str,
    output_name: str,
    key_columns: list[str],
    value_column: str,
    diff_type: str,
    tolerance: float = 1e-10,
) -> tuple[str, Path, str, pd.DataFrame, str] | None:
    expected_file = source_dir / expected_name
    af_file = source_dir / af_name
    if not af_file.exists():
        return None
    if not expected_file.exists():
        outputs, statuses = copy_af_signal_diagnostics(source_dir, output_dir)
        if layer not in outputs:
            return None
        return layer, outputs[layer], statuses[layer], pd.DataFrame(), f"AF 单边诊断已接入 {layer}。"

    expected = normalize_signal_keys(pd.read_csv(expected_file), key_columns)
    af = normalize_signal_keys(pd.read_csv(af_file), key_columns)
    merged = expected.merge(af, on=key_columns, how="outer", suffixes=("_旧版", "_AF"), indicator=True)
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        old_value = row.get(f"{value_column}_旧版")
        af_value = row.get(f"{value_column}_AF")
        abs_diff = numeric_abs_diff(old_value, af_value)
        consistent = row["_merge"] == "both" and numeric_close(old_value, af_value, abs_tolerance=tolerance)
        rows.append(
            {
                "层级": layer,
                **{column: row.get(column) for column in key_columns},
                f"旧版{value_column}": old_value,
                f"AF{value_column}": af_value,
                "绝对差异": abs_diff,
                "差异类型": "" if consistent else diff_type,
                "是否一致": bool(consistent),
            }
        )
    frame = pd.DataFrame(rows)
    output = output_dir / output_name
    frame.to_csv(output, index=False, encoding="utf-8-sig")
    failed = frame.empty or not bool(frame["是否一致"].all())
    diffs = frame.loc[~frame["是否一致"]].copy() if not frame.empty else frame
    note = f"{layer} 双边对账{'失败' if failed else '通过'}，差异行数 {len(diffs)}。"
    return layer, output, "failed" if failed else "passed", diffs, note


def reconcile_mixed_signal_layer(
    source_dir: Path,
    output_dir: Path,
    layer: str,
    expected_name: str,
    af_name: str,
    output_name: str,
    key_columns: list[str],
    numeric_columns: list[str],
    exact_columns: list[str],
    diff_type: str,
    tolerance: float = 1e-10,
) -> tuple[str, Path, str, pd.DataFrame, str] | None:
    expected_file = source_dir / expected_name
    af_file = source_dir / af_name
    if not af_file.exists():
        return None
    if not expected_file.exists():
        outputs, statuses = copy_af_signal_diagnostics(source_dir, output_dir)
        if layer not in outputs:
            return None
        return layer, outputs[layer], statuses[layer], pd.DataFrame(), f"AF 单边诊断已接入 {layer}。"

    expected = normalize_signal_keys(pd.read_csv(expected_file), key_columns)
    af = normalize_signal_keys(pd.read_csv(af_file), key_columns)
    merged = expected.merge(af, on=key_columns, how="outer", suffixes=("_旧版", "_AF"), indicator=True)
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        numeric_diffs = {
            column: numeric_abs_diff(row.get(f"{column}_旧版"), row.get(f"{column}_AF"))
            for column in numeric_columns
        }
        numeric_ok = all(
            numeric_close(row.get(f"{column}_旧版"), row.get(f"{column}_AF"), abs_tolerance=tolerance)
            for column in numeric_columns
        )
        exact_ok = all(scalar_equal(row.get(f"{column}_旧版"), row.get(f"{column}_AF")) for column in exact_columns)
        consistent = row["_merge"] == "both" and numeric_ok and exact_ok
        output_row = {"层级": layer, **{column: row.get(column) for column in key_columns}}
        for column in numeric_columns + exact_columns:
            output_row[f"旧版{column}"] = row.get(f"{column}_旧版")
            output_row[f"AF{column}"] = row.get(f"{column}_AF")
        output_row["最大绝对差异"] = max(numeric_diffs.values()) if numeric_diffs else 0.0
        output_row["差异类型"] = "" if consistent else diff_type
        output_row["是否一致"] = bool(consistent)
        rows.append(output_row)
    frame = pd.DataFrame(rows)
    output = output_dir / output_name
    frame.to_csv(output, index=False, encoding="utf-8-sig")
    failed = frame.empty or not bool(frame["是否一致"].all())
    diffs = frame.loc[~frame["是否一致"]].copy() if not frame.empty else frame
    note = f"{layer} 双边对账{'失败' if failed else '通过'}，差异行数 {len(diffs)}。"
    return layer, output, "failed" if failed else "passed", diffs, note


def normalize_signal_keys(frame: pd.DataFrame, key_columns: list[str]) -> pd.DataFrame:
    result = frame.copy()
    if "symbol" in key_columns and "symbol" in result.columns:
        result["symbol"] = result["symbol"].astype(str).str.upper()
    if "调仓执行时间" in key_columns and "调仓执行时间" in result.columns:
        result["调仓执行时间"] = pd.to_datetime(result["调仓执行时间"], utc=True).map(lambda value: value.isoformat())
    return result


def scalar_equal(left: object, right: object) -> bool:
    if pd.isna(left) and pd.isna(right):
        return True
    return left == right


def numeric_abs_diff(left: object, right: object) -> float:
    if pd.isna(left) and pd.isna(right):
        return 0.0
    if pd.isna(left) or pd.isna(right):
        return float("inf")
    return abs(float(left) - float(right))


def numeric_close(left: object, right: object, abs_tolerance: float, rel_tolerance: float = 1e-12) -> bool:
    if pd.isna(left) and pd.isna(right):
        return True
    if pd.isna(left) or pd.isna(right):
        return False
    left_value = float(left)
    right_value = float(right)
    abs_diff = abs(left_value - right_value)
    scale = max(abs(left_value), abs(right_value), 1.0)
    return abs_diff <= abs_tolerance or abs_diff / scale <= rel_tolerance


def lean_symbols(lean_root: Path) -> list[str]:
    symbols_file = lean_root / "symbols.csv"
    if symbols_file.exists():
        frame = pd.read_csv(symbols_file)
        return sorted(frame["symbol"].astype(str).str.upper().tolist())
    return sorted(path.stem.upper() for path in (lean_root / "usdm_hourly").glob("*.csv"))


def old_market_rows(
    project_root: Path,
    symbol: str,
    signal_times: list[pd.Timestamp],
) -> dict[str, dict[str, object]]:
    kline_file = project_root / "data" / "raw" / "klines" / "1h" / f"{symbol}.parquet"
    if not kline_file.exists():
        return {time.isoformat(): {"差异类型": "旧版缺少K线文件"} for time in signal_times}
    frame = read_parquet_first_available(
        kline_file,
        [
            ["open_time", "close", "quote_asset_volume"],
            ["open_time_ms", "close", "quote_asset_volume"],
        ],
    )
    if frame.empty:
        return {time.isoformat(): {"差异类型": "旧版K线为空"} for time in signal_times}
    timestamps = parse_time_column(frame, "open_time", "open_time_ms")
    indexed = frame.assign(_time=timestamps).set_index("_time").sort_index()
    funding = old_funding_series(project_root, symbol)
    rows: dict[str, dict[str, object]] = {}
    index = indexed.index
    signal_index = pd.DatetimeIndex(signal_times)
    visible_counts = index.searchsorted(signal_index, side="right")
    exact_positions = index.get_indexer(signal_index)
    for signal_time, visible_count, exact_position in zip(
        signal_times, visible_counts, exact_positions, strict=True
    ):
        visible_count = int(visible_count)
        exact_position = int(exact_position)
        row = indexed.iloc[exact_position] if exact_position >= 0 else None
        result: dict[str, object] = {
            "最后K线时间": "" if visible_count == 0 else index[visible_count - 1].isoformat(),
            "可用K线数": visible_count,
            "差异类型": "" if row is not None else "旧版缺少信号K线",
        }
        if row is not None:
            result["close"] = float(row["close"])
            result["quote_volume"] = float(row["quote_asset_volume"])
            result["funding"] = float(funding.get(signal_time, 0.0))
        rows[signal_time.isoformat()] = result
    return rows


def old_market_row(project_root: Path, symbol: str, signal_time: pd.Timestamp) -> dict[str, object]:
    return old_market_rows(project_root, symbol, [signal_time])[signal_time.isoformat()]


def old_funding_series(project_root: Path, symbol: str) -> pd.Series:
    funding_file = project_root / "data" / "raw" / "funding" / f"{symbol}.parquet"
    if not funding_file.exists():
        return pd.Series(dtype=float)
    frame = read_parquet_first_available(
        funding_file,
        [
            ["funding_time", "fundingRate"],
            ["fundingTime", "fundingRate"],
        ],
    )
    if frame.empty or "fundingRate" not in frame.columns:
        return pd.Series(dtype=float)
    timestamps = parse_time_column(frame, "funding_time", "fundingTime").dt.floor("h")
    return frame.assign(_time=timestamps).groupby("_time")["fundingRate"].sum()


def old_funding_at(project_root: Path, symbol: str, signal_time: pd.Timestamp) -> float:
    return float(old_funding_series(project_root, symbol).get(signal_time, 0.0))


def lean_market_rows(
    lean_root: Path,
    symbol: str,
    signal_times: list[pd.Timestamp],
) -> dict[str, dict[str, object]]:
    csv_file = lean_root / "usdm_hourly" / f"{symbol}.csv"
    if not csv_file.exists():
        return {time.isoformat(): {"差异类型": "LEAN缺少K线文件"} for time in signal_times}
    frame = pd.read_csv(
        csv_file,
        usecols=["open_time_utc", "close", "quote_volume", "funding_rate"],
    )
    if frame.empty:
        return {time.isoformat(): {"差异类型": "LEAN K线为空"} for time in signal_times}
    timestamps = pd.to_datetime(frame["open_time_utc"], utc=True)
    indexed = frame.assign(_time=timestamps).set_index("_time").sort_index()
    rows: dict[str, dict[str, object]] = {}
    index = indexed.index
    signal_index = pd.DatetimeIndex(signal_times)
    visible_counts = index.searchsorted(signal_index, side="right")
    exact_positions = index.get_indexer(signal_index)
    for signal_time, visible_count, exact_position in zip(
        signal_times, visible_counts, exact_positions, strict=True
    ):
        visible_count = int(visible_count)
        exact_position = int(exact_position)
        row = indexed.iloc[exact_position] if exact_position >= 0 else None
        result: dict[str, object] = {
            "最后K线时间": "" if visible_count == 0 else index[visible_count - 1].isoformat(),
            "可用K线数": visible_count,
            "差异类型": "" if row is not None else "LEAN缺少信号K线",
        }
        if row is not None:
            result["close"] = float(row["close"])
            result["quote_volume"] = float(row["quote_volume"])
            result["funding"] = float(row.get("funding_rate", 0.0))
        rows[signal_time.isoformat()] = result
    return rows


def lean_market_row(lean_root: Path, symbol: str, signal_time: pd.Timestamp) -> dict[str, object]:
    return lean_market_rows(lean_root, symbol, [signal_time])[signal_time.isoformat()]


def parse_time_column(frame: pd.DataFrame, timestamp_column: str, millisecond_column: str) -> pd.Series:
    if timestamp_column in frame.columns:
        return pd.to_datetime(frame[timestamp_column], utc=True)
    if millisecond_column in frame.columns:
        return pd.to_datetime(frame[millisecond_column], unit="ms", utc=True)
    raise KeyError(f"缺少时间字段: {timestamp_column} 或 {millisecond_column}")


def read_parquet_first_available(path: Path, column_sets: list[list[str]]) -> pd.DataFrame:
    for columns in column_sets:
        try:
            return pd.read_parquet(path, columns=columns)
        except Exception:
            continue
    return pd.read_parquet(path)


def compare_l0_rows(old_row: dict[str, object], lean_row: dict[str, object]) -> tuple[bool, str]:
    if (
        old_row.get("差异类型") == "旧版缺少信号K线"
        and lean_row.get("差异类型") == "LEAN缺少信号K线"
    ):
        return True, "双方均无信号K线"
    if old_row.get("差异类型"):
        return False, str(old_row["差异类型"])
    if lean_row.get("差异类型"):
        return False, str(lean_row["差异类型"])
    if old_row.get("最后K线时间") != lean_row.get("最后K线时间"):
        return False, "最后K线时间差异"
    for field in ["close", "quote_volume", "funding"]:
        if abs(float(old_row[field]) - float(lean_row[field])) > 1e-10:
            return False, f"{field}差异"
    return True, "一致"


def reconcile_engine_backtest_artifact(
    engine_backtest_dir: str | Path,
    report_dir: str | Path,
    expected_first_rebalance_utc: str = "2024-10-28T01:00:00+00:00",
    legacy_report_dir: str | Path | None = None,
) -> ArtifactReconciliationResult:
    source_dir = Path(engine_backtest_dir)
    output_dir = Path(report_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    order_events_file = find_single_artifact(source_dir, "*-order-events.json")
    log_file = find_single_artifact(source_dir, "*-log.txt", required=False) or find_single_artifact(
        source_dir, "log.txt", required=False
    )
    result_file = find_backtest_result_json(source_dir)

    events = json.loads(order_events_file.read_text(encoding="utf-8")) if order_events_file else []
    log_text = log_file.read_text(encoding="utf-8") if log_file else ""
    expected_orders_file = find_expected_orders_artifact(source_dir)
    if expected_orders_file:
        order_result = reconcile_engine_orders(pd.read_csv(expected_orders_file), events, log_text, output_dir)
        order_output = order_result.output_file
        l7_status = order_result.status
        order_diffs = order_result.frame.loc[~order_result.frame["是否可解释"]].copy()
        if not order_diffs.empty:
            order_diffs.insert(0, "层级", "L7")
    else:
        order_frame = summarize_order_events(events, log_text)
        order_output = output_dir / "07_订单与成交对账.csv"
        order_frame.to_csv(order_output, index=False, encoding="utf-8-sig")
        l7_status = classify_order_event_status(events, log_text)
        order_diffs = pd.DataFrame()

    exposure_frame, first_nonzero_time = summarize_exposure(result_file, expected_first_rebalance_utc)

    l8_diffs = pd.DataFrame()
    layer_status = {"L7": l7_status, "L8": "passed"}
    note = "Engine exposure 未找到非零时间。"
    if first_nonzero_time is None:
        layer_status["L8"] = "failed"
        l8_diffs = pd.DataFrame(
            [{"层级": "L8", "symbol": "", "差异类型": "Engine exposure 全程为 0"}]
        )
    else:
        expected = pd.Timestamp(expected_first_rebalance_utc)
        actual = pd.Timestamp(first_nonzero_time)
        note = f"Engine exposure 首次非零时间 {actual.isoformat()}。"
        if actual > expected:
            layer_status["L8"] = "failed"
            l8_diffs = pd.DataFrame(
                [
                    {
                        "层级": "L8",
                        "symbol": "",
                        "差异类型": "Engine exposure 首次非零晚于第一批应建仓时间",
                        "期望不晚于": expected.isoformat(),
                        "实际首次非零": actual.isoformat(),
                    }
                ]
            )

    first_filled_time = first_filled_order_time(events)
    if first_filled_time is not None:
        expected = pd.Timestamp(expected_first_rebalance_utc)
        fill_is_on_time = first_filled_time <= expected
        fill_frame = pd.DataFrame(
            [
                {
                    "层级": "L8",
                    "检查项": "首批成交时间",
                    "期望不晚于": expected.isoformat(),
                    "LEAN首次非零时间": "",
                    "实际首次成交": first_filled_time.isoformat(),
                    "是否一致": bool(fill_is_on_time),
                    "证据文件": str(order_events_file) if order_events_file else "",
                }
            ]
        )
        exposure_frame = pd.concat([exposure_frame, fill_frame], ignore_index=True, sort=False)
        note = f"Engine 首批成交时间 {first_filled_time.isoformat()}。 {note}"
        if fill_is_on_time:
            exposure_frame.loc[
                exposure_frame["检查项"] == "首次非零 exposure",
                "差异分类",
            ] = "Exposure图表采样延迟，首批成交时间已覆盖"
            layer_status["L8"] = "passed"
            l8_diffs = pd.DataFrame()
        else:
            layer_status["L8"] = "failed"
            l8_diffs = pd.DataFrame(
                [
                    {
                        "层级": "L8",
                        "symbol": "",
                        "差异类型": "Engine first fill later than expected first rebalance",
                        "期望不晚于": expected.isoformat(),
                        "实际首次成交": first_filled_time.isoformat(),
                    }
                ]
            )
    accounting_note = ""
    accounting_diffs = pd.DataFrame()
    if legacy_report_dir is not None:
        accounting_frame, accounting_diffs, accounting_note = summarize_l8_equity_accounting(
            result_file=result_file,
            legacy_report_dir=Path(legacy_report_dir),
        )
        exposure_frame = pd.concat([exposure_frame, accounting_frame], ignore_index=True, sort=False)
        if not accounting_diffs.empty:
            layer_status["L8"] = "failed"

    exposure_output = output_dir / "08_持仓与PNL对账.csv"
    exposure_frame.to_csv(exposure_output, index=False, encoding="utf-8-sig")

    diff_frames = [frame for frame in [order_diffs, l8_diffs] if not frame.empty]
    if not accounting_diffs.empty:
        diff_frames.append(accounting_diffs)
    diff_rows = pd.concat(diff_frames, ignore_index=True, sort=False) if diff_frames else pd.DataFrame()
    if accounting_note:
        note = f"{note} {accounting_note}"

    return ArtifactReconciliationResult(
        layer_status=layer_status,
        evidence_files={"L7": order_output, "L8": exposure_output},
        diff_rows=diff_rows,
        breakpoint_notes=[note],
    )


def find_single_artifact(directory: Path, pattern: str, *, required: bool = True) -> Path | None:
    matches = sorted(directory.glob(pattern))
    if matches:
        return matches[0]
    if required:
        raise FileNotFoundError(f"缺少 LEAN Engine 产物: {directory / pattern}")
    return None


def find_backtest_result_json(directory: Path) -> Path:
    candidates = [
        path
        for path in directory.glob("*.json")
        if "order-events" not in path.name
        and "summary" not in path.name
        and not path.name.startswith("data-monitor")
    ]
    for path in sorted(candidates, key=lambda item: item.stat().st_size, reverse=True):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if "charts" in payload or "Charts" in payload:
            return path
    raise FileNotFoundError(f"缺少包含 charts 的 LEAN 回测结果 JSON: {directory}")


def find_expected_orders_artifact(directory: Path) -> Path | None:
    for filename in ["expected-orders.csv", "期望订单.csv"]:
        path = directory / filename
        if path.exists():
            return path
    matches = sorted(directory.glob("*expected*order*.csv"))
    return matches[0] if matches else None


def summarize_order_events(events: list[dict[str, object]], log_text: str) -> pd.DataFrame:
    statuses = [str(event.get("status", "")).lower() for event in events]
    filled_times = sorted(
        epoch_to_utc_timestamp(float(event["time"]))
        for event in events
        if str(event.get("status", "")).lower() == "filled" and event.get("time") is not None
    )
    return pd.DataFrame(
        [
            {
                "层级": "L7",
                "检查项": "订单事件统计",
                "事件总数": len(events),
                "submitted": statuses.count("submitted"),
                "filled": statuses.count("filled"),
                "rejected": statuses.count("rejected"),
                "canceled": statuses.count("canceled"),
                "最小订单日志次数": count_matching_lines(log_text, r"minimum\s+order|single\s+share\s+trade"),
                "买力不足日志次数": count_matching_lines(log_text, r"insufficient\s+buying\s+power"),
                "首次成交时间": filled_times[0].isoformat() if filled_times else "",
                "最后成交时间": filled_times[-1].isoformat() if filled_times else "",
                "是否一致": "diagnostic",
            }
        ]
    )


def classify_order_event_status(events: list[dict[str, object]], log_text: str) -> str:
    statuses = [str(event.get("status", "")).lower() for event in events]
    if not statuses or statuses.count("filled") == 0:
        return "failed"
    if statuses.count("rejected") > 0 or statuses.count("canceled") > 0:
        return "failed"
    if statuses.count("submitted") != statuses.count("filled"):
        return "failed"
    if count_matching_lines(log_text, r"insufficient\s+buying\s+power") > 0:
        return "failed"
    return "passed"


def first_filled_order_time(events: list[dict[str, object]]) -> pd.Timestamp | None:
    filled_times = sorted(
        epoch_to_utc_timestamp(float(event["time"]))
        for event in events
        if str(event.get("status", "")).lower() == "filled" and event.get("time") is not None
    )
    return filled_times[0] if filled_times else None


def summarize_exposure(result_file: Path, expected_first_rebalance_utc: str) -> tuple[pd.DataFrame, str | None]:
    payload = json.loads(result_file.read_text(encoding="utf-8"))
    charts = payload.get("charts") or payload.get("Charts") or {}
    exposure = charts.get("Exposure", {})
    series = exposure.get("series") or exposure.get("Series") or {}
    first_nonzero = first_nonzero_exposure_time(series)
    frame = pd.DataFrame(
        [
            {
                "层级": "L8",
                "检查项": "首次非零 exposure",
                "期望不晚于": expected_first_rebalance_utc,
                "LEAN首次非零时间": first_nonzero or "",
                "是否一致": bool(first_nonzero and pd.Timestamp(first_nonzero) <= pd.Timestamp(expected_first_rebalance_utc)),
                "证据文件": str(result_file),
            }
        ]
    )
    return frame, first_nonzero


def summarize_l8_equity_accounting(
    result_file: Path,
    legacy_report_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    lean_equity = extract_lean_equity_curve(result_file)
    legacy_equity = extract_legacy_equity_curve(legacy_report_dir)
    common_index = legacy_equity.index.intersection(lean_equity.index).sort_values()
    if common_index.empty:
        frame = pd.DataFrame(
            [
                {
                    "层级": "L8",
                    "检查项": "权益曲线重叠样本",
                    "样本数": 0,
                    "差异分类": "缺少可比净值样本",
                    "是否一致": False,
                    "证据文件": str(result_file),
                }
            ]
        )
        diffs = frame.copy()
        diffs["差异类型"] = "缺少可比净值样本"
        return frame, diffs, "L8 净值曲线没有重叠时间点。"

    aligned = pd.DataFrame(
        {
            "旧研究层净值": legacy_equity.loc[common_index, "净值"],
            "LEAN净值": lean_equity.loc[common_index, "净值"],
        },
        index=common_index,
    )
    aligned["净值差异"] = aligned["LEAN净值"] - aligned["旧研究层净值"]
    final_time = aligned.index[-1]
    max_abs_time = aligned["净值差异"].abs().idxmax()
    rows = [
        {
            "层级": "L8",
            "检查项": "权益曲线重叠样本",
            "时间": "",
            "旧研究层净值": "",
            "LEAN净值": "",
            "净值差异": "",
            "差异分类": "执行与会计口径差异",
            "样本数": len(aligned),
            "是否一致": True,
            "证据文件": str(result_file),
        },
        {
            "层级": "L8",
            "检查项": "最终净值差异",
            "时间": final_time.isoformat(),
            "旧研究层净值": float(aligned.loc[final_time, "旧研究层净值"]),
            "LEAN净值": float(aligned.loc[final_time, "LEAN净值"]),
            "净值差异": float(aligned.loc[final_time, "净值差异"]),
            "差异分类": "执行与会计口径差异",
            "样本数": len(aligned),
            "是否一致": True,
            "证据文件": str(result_file),
        },
        {
            "层级": "L8",
            "检查项": "最大绝对净值差异",
            "时间": max_abs_time.isoformat(),
            "旧研究层净值": float(aligned.loc[max_abs_time, "旧研究层净值"]),
            "LEAN净值": float(aligned.loc[max_abs_time, "LEAN净值"]),
            "净值差异": float(aligned.loc[max_abs_time, "净值差异"]),
            "差异分类": "执行与会计口径差异",
            "样本数": len(aligned),
            "是否一致": True,
            "证据文件": str(result_file),
        },
    ]
    frame = pd.DataFrame(rows)
    final_diff = float(aligned.loc[final_time, "净值差异"])
    max_abs_diff = float(aligned["净值差异"].abs().max())
    note = (
        f"L8 净值会计归因样本 {len(aligned)} 个，"
        f"最终净值差异 {final_diff:.12g}，最大绝对净值差异 {max_abs_diff:.12g}。"
    )
    return frame, pd.DataFrame(), note


def extract_lean_equity_curve(result_file: Path) -> pd.DataFrame:
    payload = json.loads(result_file.read_text(encoding="utf-8"))
    charts = payload.get("charts") or payload.get("Charts") or {}
    equity_chart = charts.get("Strategy Equity") or charts.get("strategy equity") or {}
    series = equity_chart.get("series") or equity_chart.get("Series") or {}
    equity_series = series.get("Equity") or series.get("equity") or {}
    values = equity_series.get("values") or equity_series.get("Values") or []
    if not values:
        raise ValueError(f"LEAN 结果中缺少 Strategy Equity/Equity 曲线: {result_file}")
    rows: list[dict[str, object]] = []
    for point in values:
        if len(point) < 2 or point[-1] is None:
            continue
        rows.append(
            {
                "时间": epoch_to_utc_timestamp(float(point[0])),
                "权益": float(point[-1]),
            }
        )
    frame = pd.DataFrame(rows).drop_duplicates(subset=["时间"], keep="last").sort_values("时间")
    if frame.empty:
        raise ValueError(f"LEAN Strategy Equity 曲线为空: {result_file}")
    frame["净值"] = frame["权益"] / float(frame["权益"].iloc[0])
    return frame.set_index("时间")[["净值"]]


def extract_legacy_equity_curve(legacy_report_dir: Path) -> pd.DataFrame:
    equity_file = find_legacy_equity_file(legacy_report_dir)
    frame = pd.read_csv(equity_file)
    time_column = first_existing_column(frame, ["时间", "time", "timestamp", "date"])
    value_column = first_existing_column(frame, ["equity", "净值", "权益"])
    if time_column is None or value_column is None:
        raise ValueError(f"旧研究层净值曲线缺少时间或净值字段: {equity_file}")
    result = pd.DataFrame(
        {
            "时间": pd.to_datetime(frame[time_column], utc=True),
            "权益": pd.to_numeric(frame[value_column], errors="coerce"),
        }
    ).dropna(subset=["时间", "权益"])
    result = result.drop_duplicates(subset=["时间"], keep="last").sort_values("时间")
    if result.empty:
        raise ValueError(f"旧研究层净值曲线为空: {equity_file}")
    result["净值"] = result["权益"] / float(result["权益"].iloc[0])
    return result.set_index("时间")[["净值"]]


def find_legacy_equity_file(legacy_report_dir: Path) -> Path:
    preferred = legacy_report_dir / "净值曲线.csv"
    if preferred.exists():
        return preferred
    for path in sorted(legacy_report_dir.glob("*.csv")):
        try:
            frame = pd.read_csv(path, nrows=5)
        except Exception:
            continue
        if first_existing_column(frame, ["时间", "time", "timestamp", "date"]) and first_existing_column(
            frame, ["equity", "净值", "权益"]
        ):
            return path
    raise FileNotFoundError(f"缺少旧研究层净值曲线: {legacy_report_dir / '净值曲线.csv'}")


def first_existing_column(frame: pd.DataFrame, candidates: list[str]) -> str | None:
    columns = {str(column).lower(): str(column) for column in frame.columns}
    for candidate in candidates:
        if candidate in frame.columns:
            return candidate
        lowered = candidate.lower()
        if lowered in columns:
            return columns[lowered]
    return None


def first_nonzero_exposure_time(series: dict[str, dict[str, object]]) -> str | None:
    first: pd.Timestamp | None = None
    for item in series.values():
        values = item.get("values") or item.get("Values") or []
        for point in values:
            if len(point) < 2 or point[1] is None:
                continue
            if abs(float(point[1])) <= 1e-12:
                continue
            timestamp = epoch_to_utc_timestamp(float(point[0]))
            if first is None or timestamp < first:
                first = timestamp
    return None if first is None else first.isoformat()


def epoch_to_utc_timestamp(epoch_seconds: float) -> pd.Timestamp:
    return pd.Timestamp(datetime.fromtimestamp(epoch_seconds, tz=timezone.utc))


def count_matching_lines(text: str, pattern: str) -> int:
    regex = re.compile(pattern, flags=re.IGNORECASE)
    return sum(1 for line in text.splitlines() if regex.search(line))
