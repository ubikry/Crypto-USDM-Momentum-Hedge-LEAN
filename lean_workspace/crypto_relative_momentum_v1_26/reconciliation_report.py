from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

try:
    from .reconciliation_schema import RECONCILIATION_LAYERS
except ImportError:  # pragma: no cover - LEAN project-local imports
    from reconciliation_schema import RECONCILIATION_LAYERS


@dataclass(frozen=True)
class ReconciliationReportInput:
    report_dir: Path
    layer_status: dict[str, str]
    first_failed_layer: str | None
    breakpoint_message: str
    next_action: str
    evidence_files: dict[str, Path] = field(default_factory=dict)
    diff_rows: pd.DataFrame = field(default_factory=pd.DataFrame)


def write_reconciliation_report(report_input: ReconciliationReportInput) -> dict[str, Path]:
    report_dir = Path(report_input.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "README": report_dir / "README.md",
        "断点摘要": report_dir / "断点摘要.csv",
        "差异清单": report_dir / "差异清单.csv",
    }
    breakpoint_frame(report_input).to_csv(outputs["断点摘要"], index=False, encoding="utf-8-sig")
    diff_rows = report_input.diff_rows.copy()
    if diff_rows.empty:
        diff_rows = pd.DataFrame(columns=["层级", "symbol", "差异类型"])
    diff_rows.to_csv(outputs["差异清单"], index=False, encoding="utf-8-sig")
    outputs["README"].write_text(readme_text(report_input), encoding="utf-8")
    return outputs


def breakpoint_frame(report_input: ReconciliationReportInput) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "第一失败层级": report_input.first_failed_layer or "",
                "断点说明": report_input.breakpoint_message,
                "下一步": report_input.next_action,
            }
        ]
    )


def readme_text(report_input: ReconciliationReportInput) -> str:
    lines = [
        "# LEAN v1.26 分层对账报告",
        "",
        "## 结论摘要",
        "",
        f"- 第一失败层级：`{report_input.first_failed_layer or '无'}`",
        f"- 断点说明：{report_input.breakpoint_message}",
        f"- 下一步：{report_input.next_action}",
        "- 本报告专门解释旧研究层 2024Q4 有收益但 LEAN Engine 2024Q4 exposure 为 0 的断点路径。",
        "",
        "## 每层状态",
        "",
        "| 层级 | 名称 | 状态 |",
        "|---|---|---|",
    ]
    for layer in RECONCILIATION_LAYERS:
        status = report_input.layer_status.get(layer.code, "pending")
        lines.append(f"| {layer.code} | {layer.name} | {status} |")
    lines.extend(["", "## 证据文件", ""])
    if report_input.evidence_files:
        for layer, path in sorted(report_input.evidence_files.items()):
            lines.append(f"- `{layer}`：`{path}`")
    else:
        lines.append("- 暂无。")
    lines.extend(
        [
            "",
            "## 文件说明",
            "",
            "- `断点摘要.csv`：第一失败层级、断点说明和下一步。",
            "- `差异清单.csv`：跨层汇总的主要差异。",
        ]
    )
    return "\n".join(lines) + "\n"
