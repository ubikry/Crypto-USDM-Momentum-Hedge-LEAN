from __future__ import annotations

from pathlib import Path

import pandas as pd

from .target_alignment import TargetFrameComparison


def write_target_alignment_report(
    output_dir: str | Path,
    native_targets: pd.DataFrame,
    expected_targets: pd.DataFrame,
    comparison: TargetFrameComparison,
    title: str = "LEAN-native v1.26 目标权重对齐",
) -> list[Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)

    files = {
        "README.md": directory / "README.md",
        "对齐摘要.csv": directory / "对齐摘要.csv",
        "差异明细.csv": directory / "差异明细.csv",
        "原生目标权重.csv": directory / "原生目标权重.csv",
        "期望目标权重.csv": directory / "期望目标权重.csv",
    }
    comparison.summary.to_csv(files["对齐摘要.csv"], index=False)
    comparison.diff_rows.to_csv(files["差异明细.csv"], index=False)
    native_targets.to_csv(files["原生目标权重.csv"])
    expected_targets.to_csv(files["期望目标权重.csv"])
    files["README.md"].write_text(
        "\n".join(
            [
                f"# {title}",
                "",
                "## 摘要",
                "",
                f"- 最大绝对差异：`{comparison.max_abs_diff}`",
                f"- 差异单元格数：`{comparison.mismatch_count}`",
                f"- 调仓时间点数：`{int(comparison.summary.loc[0, 'timestamp_count'])}`",
                f"- symbol 数：`{int(comparison.summary.loc[0, 'symbol_count'])}`",
                "",
                "## 文件",
                "",
                "- `对齐摘要.csv`：总体差异统计。",
                "- `差异明细.csv`：逐时间、逐 symbol 的权重差异。",
                "- `原生目标权重.csv`：LEAN-native 事件式状态输出的目标权重。",
                "- `期望目标权重.csv`：对齐 oracle 输出的目标权重。",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return [files[name] for name in ["README.md", "差异明细.csv", "对齐摘要.csv", "期望目标权重.csv", "原生目标权重.csv"]]
