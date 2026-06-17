from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

try:
    from .reconciliation_schema import DEFAULT_TOLERANCES, RECONCILIATION_LAYERS
except ImportError:  # pragma: no cover - LEAN project-local imports
    from reconciliation_schema import DEFAULT_TOLERANCES, RECONCILIATION_LAYERS


@dataclass(frozen=True)
class SignalLayerSnapshots:
    data: pd.DataFrame
    candidates: pd.DataFrame
    features: pd.DataFrame
    rankings: pd.DataFrame
    filters: pd.DataFrame
    targets: pd.DataFrame


@dataclass(frozen=True)
class SignalReconciliationResult:
    layer_status: dict[str, str]
    first_failed_layer: str | None
    output_files: dict[str, Path] = field(default_factory=dict)
    max_target_weight_diff: float = 0.0
    frames: dict[str, pd.DataFrame] = field(default_factory=dict)


def reconcile_signal_snapshots(
    old: SignalLayerSnapshots,
    lean: SignalLayerSnapshots,
    report_dir: str | Path,
) -> SignalReconciliationResult:
    directory = Path(report_dir)
    directory.mkdir(parents=True, exist_ok=True)

    frames: dict[str, pd.DataFrame] = {
        "L0": reconcile_data(old.data, lean.data),
        "L1": reconcile_candidates(old.candidates, lean.candidates),
        "L2": reconcile_features(old.features, lean.features),
        "L3": reconcile_rankings(old.rankings, lean.rankings),
        "L4": reconcile_filters(old.filters, lean.filters),
        "L5": reconcile_targets(old.targets, lean.targets),
    }
    layer_status = {
        layer.code: ("failed" if layer.code in frames and has_failures(frames[layer.code]) else "passed")
        for layer in RECONCILIATION_LAYERS
        if layer.code <= "L5"
    }
    first_failed_layer = next(
        (layer.code for layer in RECONCILIATION_LAYERS if layer.code in layer_status and layer_status[layer.code] == "failed"),
        None,
    )

    output_files = write_signal_frames(directory, frames)
    target_diff = frames["L5"]["绝对差异"].max() if not frames["L5"].empty else 0.0
    return SignalReconciliationResult(
        layer_status=layer_status,
        first_failed_layer=first_failed_layer,
        output_files=output_files,
        max_target_weight_diff=float(target_diff),
        frames=frames,
    )


def reconcile_data(old: pd.DataFrame, lean: pd.DataFrame) -> pd.DataFrame:
    keys = ["调仓执行时间", "symbol"]
    merged = outer_merge(old, lean, keys, suffixes=("旧版", "LEAN"))
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        diff_type = presence_diff_type(row)
        consistent = diff_type == "一致"
        if consistent:
            consistent = all(
                values_equal(row.get(f"{name}_旧版"), row.get(f"{name}_LEAN"), DEFAULT_TOLERANCES.price)
                for name in ["close", "quote_volume", "funding"]
            ) and all(
                row.get(f"{name}_旧版") == row.get(f"{name}_LEAN")
                for name in ["信号K线时间", "最后K线时间", "可用K线数"]
            )
            if not consistent:
                diff_type = "数值差异"
        rows.append(
            {
                "调仓执行时间": row["调仓执行时间"],
                "symbol": row["symbol"],
                "旧版信号K线时间": row.get("信号K线时间_旧版"),
                "LEAN信号K线时间": row.get("信号K线时间_LEAN"),
                "旧版最后K线时间": row.get("最后K线时间_旧版"),
                "LEAN最后K线时间": row.get("最后K线时间_LEAN"),
                "旧版可用K线数": row.get("可用K线数_旧版"),
                "LEAN可用K线数": row.get("可用K线数_LEAN"),
                "旧版close": row.get("close_旧版"),
                "LEAN close": row.get("close_LEAN"),
                "旧版quote_volume": row.get("quote_volume_旧版"),
                "LEAN quote_volume": row.get("quote_volume_LEAN"),
                "旧版funding": row.get("funding_旧版"),
                "LEAN funding": row.get("funding_LEAN"),
                "差异类型": diff_type,
                "是否一致": bool(consistent),
            }
        )
    return pd.DataFrame(rows)


def reconcile_candidates(old: pd.DataFrame, lean: pd.DataFrame) -> pd.DataFrame:
    keys = ["调仓执行时间", "symbol"]
    merged = outer_merge(old, lean, keys, suffixes=("旧版", "LEAN"))
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        diff_type = presence_diff_type(row)
        consistent = diff_type == "一致"
        if consistent:
            consistent = all(
                row.get(f"{name}_旧版") == row.get(f"{name}_LEAN")
                for name in ["是否候选", "候选原因", "排除原因"]
            )
            if not consistent:
                diff_type = "候选状态差异"
        rows.append(
            {
                "调仓执行时间": row["调仓执行时间"],
                "symbol": row["symbol"],
                "旧版是否候选": row.get("是否候选_旧版"),
                "LEAN是否候选": row.get("是否候选_LEAN"),
                "旧版候选原因": row.get("候选原因_旧版"),
                "LEAN候选原因": row.get("候选原因_LEAN"),
                "旧版排除原因": row.get("排除原因_旧版"),
                "LEAN排除原因": row.get("排除原因_LEAN"),
                "差异类型": diff_type,
                "是否一致": bool(consistent),
            }
        )
    return pd.DataFrame(rows)


def reconcile_features(old: pd.DataFrame, lean: pd.DataFrame) -> pd.DataFrame:
    keys = ["调仓执行时间", "symbol", "特征名称"]
    merged = outer_merge(old, lean, keys, suffixes=("旧版", "LEAN"))
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        diff_type = presence_diff_type(row)
        old_value = row.get("特征值_旧版")
        lean_value = row.get("特征值_LEAN")
        abs_diff = absolute_difference(old_value, lean_value)
        consistent = diff_type == "一致" and abs_diff <= DEFAULT_TOLERANCES.feature
        if diff_type == "一致" and not consistent:
            diff_type = "特征值差异"
        rows.append(
            {
                "调仓执行时间": row["调仓执行时间"],
                "symbol": row["symbol"],
                "特征名称": row["特征名称"],
                "旧版特征值": old_value,
                "LEAN特征值": lean_value,
                "绝对差异": abs_diff,
                "相对差异": relative_difference(old_value, lean_value),
                "差异类型": diff_type,
                "是否一致": bool(consistent),
            }
        )
    return pd.DataFrame(rows)


def reconcile_rankings(old: pd.DataFrame, lean: pd.DataFrame) -> pd.DataFrame:
    keys = ["调仓执行时间", "symbol"]
    merged = outer_merge(old, lean, keys, suffixes=("旧版", "LEAN"))
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        diff_type = presence_diff_type(row)
        consistent = diff_type == "一致"
        if consistent:
            consistent = all(
                row.get(f"{name}_旧版") == row.get(f"{name}_LEAN")
                for name in ["排名", "分位", "方向"]
            ) and values_equal(row.get("动量值_旧版"), row.get("动量值_LEAN"), DEFAULT_TOLERANCES.feature)
            if not consistent:
                diff_type = "排名分组差异"
        rows.append(
            {
                "调仓执行时间": row["调仓执行时间"],
                "symbol": row["symbol"],
                "旧版动量值": row.get("动量值_旧版"),
                "LEAN动量值": row.get("动量值_LEAN"),
                "旧版排名": row.get("排名_旧版"),
                "LEAN排名": row.get("排名_LEAN"),
                "旧版分位": row.get("分位_旧版"),
                "LEAN分位": row.get("分位_LEAN"),
                "旧版方向": row.get("方向_旧版"),
                "LEAN方向": row.get("方向_LEAN"),
                "差异类型": diff_type,
                "是否一致": bool(consistent),
            }
        )
    return pd.DataFrame(rows)


def reconcile_filters(old: pd.DataFrame, lean: pd.DataFrame) -> pd.DataFrame:
    keys = ["调仓执行时间", "symbol", "方向"]
    merged = outer_merge(old, lean, keys, suffixes=("旧版", "LEAN"))
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        diff_type = presence_diff_type(row)
        consistent = diff_type == "一致"
        if consistent:
            consistent = all(
                row.get(f"{name}_旧版") == row.get(f"{name}_LEAN")
                for name in ["原始目标状态", "过滤后状态", "过滤原因", "止损状态", "冷静期结束时间"]
            )
            if not consistent:
                diff_type = "过滤风控差异"
        rows.append(
            {
                "调仓执行时间": row["调仓执行时间"],
                "symbol": row["symbol"],
                "方向": row["方向"],
                "旧版原始目标状态": row.get("原始目标状态_旧版"),
                "LEAN原始目标状态": row.get("原始目标状态_LEAN"),
                "旧版过滤后状态": row.get("过滤后状态_旧版"),
                "LEAN过滤后状态": row.get("过滤后状态_LEAN"),
                "旧版过滤原因": row.get("过滤原因_旧版"),
                "LEAN过滤原因": row.get("过滤原因_LEAN"),
                "旧版止损状态": row.get("止损状态_旧版"),
                "LEAN止损状态": row.get("止损状态_LEAN"),
                "旧版冷静期结束时间": row.get("冷静期结束时间_旧版"),
                "LEAN冷静期结束时间": row.get("冷静期结束时间_LEAN"),
                "差异类型": diff_type,
                "是否一致": bool(consistent),
            }
        )
    return pd.DataFrame(rows)


def reconcile_targets(old: pd.DataFrame, lean: pd.DataFrame) -> pd.DataFrame:
    keys = ["调仓执行时间", "symbol"]
    merged = outer_merge(old, lean, keys, suffixes=("旧版", "LEAN"))
    rows: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        diff_type = presence_diff_type(row)
        old_weight = row.get("目标权重_旧版")
        lean_weight = row.get("目标权重_LEAN")
        abs_diff = absolute_difference(old_weight, lean_weight)
        consistent = diff_type == "一致" and abs_diff <= DEFAULT_TOLERANCES.weight
        if diff_type == "一致" and not consistent:
            diff_type = "目标权重差异"
        rows.append(
            {
                "调仓执行时间": row["调仓执行时间"],
                "信号K线时间": coalesce(row.get("信号K线时间_旧版"), row.get("信号K线时间_LEAN")),
                "symbol": row["symbol"],
                "旧版目标权重": old_weight,
                "LEAN目标权重": lean_weight,
                "绝对差异": abs_diff,
                "方向": target_side(coalesce(old_weight, lean_weight, 0.0)),
                "差异类型": diff_type,
                "是否一致": bool(consistent),
            }
        )
    return pd.DataFrame(rows)


def outer_merge(
    old: pd.DataFrame,
    lean: pd.DataFrame,
    keys: list[str],
    suffixes: tuple[str, str],
) -> pd.DataFrame:
    old_tagged = old.copy()
    lean_tagged = lean.copy()
    merged = old_tagged.merge(
        lean_tagged,
        on=keys,
        how="outer",
        suffixes=(f"_{suffixes[0]}", f"_{suffixes[1]}"),
        indicator=True,
    )
    return merged.sort_values(keys).reset_index(drop=True)


def presence_diff_type(row: pd.Series) -> str:
    source = row.get("_merge")
    if source == "left_only":
        return "旧版独有"
    if source == "right_only":
        return "LEAN独有"
    return "一致"


def has_failures(frame: pd.DataFrame) -> bool:
    return bool((~frame["是否一致"]).any()) if "是否一致" in frame.columns and not frame.empty else False


def values_equal(left: object, right: object, tolerance: float) -> bool:
    if pd.isna(left) and pd.isna(right):
        return True
    try:
        return abs(float(left) - float(right)) <= tolerance
    except (TypeError, ValueError):
        return left == right


def absolute_difference(left: object, right: object) -> float:
    if pd.isna(left) and pd.isna(right):
        return 0.0
    if pd.isna(left) or pd.isna(right):
        return float("inf")
    return abs(float(left) - float(right))


def relative_difference(left: object, right: object) -> float:
    if pd.isna(left) and pd.isna(right):
        return 0.0
    if pd.isna(left) or pd.isna(right):
        return float("inf")
    base = abs(float(left))
    if base <= 1e-18:
        return 0.0 if abs(float(right)) <= 1e-18 else float("inf")
    return abs(float(left) - float(right)) / base


def coalesce(*values: object) -> object:
    for value in values:
        if not pd.isna(value):
            return value
    return None


def target_side(weight: object) -> str:
    numeric = float(weight)
    if numeric > 0:
        return "long"
    if numeric < 0:
        return "short"
    return "flat"


def write_signal_frames(directory: Path, frames: dict[str, pd.DataFrame]) -> dict[str, Path]:
    filenames = {
        "L0": "00_时间与数据对账.csv",
        "L1": "01_候选池对账.csv",
        "L2": "02_特征值对账.csv",
        "L3": "03_排名与分组对账.csv",
        "L4": "04_过滤与风控对账.csv",
        "L5": "05_目标权重对账.csv",
    }
    output_files: dict[str, Path] = {}
    for layer, frame in frames.items():
        path = directory / filenames[layer]
        frame.to_csv(path, index=False, encoding="utf-8-sig")
        output_files[layer] = path
    return output_files
