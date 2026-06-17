from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .metrics import build_metrics, build_monthly_returns, build_periodic_returns, summarize_splits


@dataclass(frozen=True)
class BacktestReportInput:
    report_dir: Path
    start: pd.Timestamp
    end: pd.Timestamp
    close_shape: tuple[int, int]
    equity_curve: pd.DataFrame
    weights: pd.DataFrame
    signal_weights: pd.DataFrame
    entry_filter_events: pd.DataFrame
    stop_events: pd.DataFrame
    data_root: str


def write_backtest_report(payload: BacktestReportInput) -> list[Path]:
    report_dir = Path(payload.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    equity_curve = payload.equity_curve.copy()
    weights = payload.weights.copy()
    signal_weights = payload.signal_weights.copy()

    summary = build_metrics(payload)
    split_summary = summarize_splits(equity_curve)
    yearly = build_periodic_returns(equity_curve, "YE", "年份")
    quarterly = build_periodic_returns(equity_curve, "QE", "季度")
    monthly = build_monthly_returns(equity_curve)
    rebalances = build_rebalance_rows(weights)

    files = {
        "回测指标.csv": summary,
        "分段表现.csv": split_summary,
        "年度表现.csv": yearly,
        "季度表现.csv": quarterly,
        "月度表现.csv": monthly,
        "净值曲线.csv": with_timestamp_column(equity_curve),
        "目标权重.csv": with_timestamp_column(weights),
        "信号权重.csv": with_timestamp_column(signal_weights),
        "开仓过滤事件.csv": payload.entry_filter_events,
        "止损事件.csv": payload.stop_events,
        "调仓记录.csv": rebalances,
    }
    written: list[Path] = []
    for name, frame in files.items():
        path = report_dir / name
        frame.to_csv(path, index=False, encoding="utf-8-sig")
        written.append(path)

    readme_path = report_dir / "README.md"
    readme_path.write_text(build_readme(payload, summary, split_summary, yearly, quarterly), encoding="utf-8")
    written.append(readme_path)
    return written


def build_rebalance_rows(weights: pd.DataFrame) -> pd.DataFrame:
    if weights.empty:
        return pd.DataFrame(columns=["调仓时间", "信号时间", "目标总仓位", "目标净仓位", "目标持仓数", "权重变化绝对值"])
    turnover = weights.diff().abs()
    turnover.iloc[0] = weights.iloc[0].abs()
    changed = turnover.sum(axis=1) > 1e-12
    rows: list[dict[str, object]] = []
    for timestamp in weights.index[changed]:
        target = weights.loc[timestamp]
        rows.append(
            {
                "调仓时间": pd.Timestamp(timestamp).isoformat(),
                "信号时间": (pd.Timestamp(timestamp) - pd.Timedelta(hours=1)).isoformat(),
                "目标总仓位": float(target.abs().sum()),
                "目标净仓位": float(target.sum()),
                "目标持仓数": int((target.abs() > 1e-12).sum()),
                "权重变化绝对值": float(turnover.loc[timestamp].sum()),
            }
        )
    return pd.DataFrame(rows)


def build_readme(
    payload: BacktestReportInput,
    metrics: pd.DataFrame,
    split_summary: pd.DataFrame,
    yearly: pd.DataFrame,
    quarterly: pd.DataFrame,
) -> str:
    row = metrics.iloc[0]
    return "\n".join(
        [
            "# LEAN v1.26 回测报告",
            "",
            "## 运行口径",
            "",
            f"- 数据根目录：`{payload.data_root}`",
            f"- 回测开始：`{payload.start.isoformat()}`",
            f"- 回测结束：`{payload.end.isoformat()}`",
            f"- 小时数：`{int(row['小时数'])}`",
            f"- symbol 数：`{int(row['symbol数'])}`",
            "- 策略版本：`v1_26`",
            "- 调仓锚点：Asia/Shanghai 09:00，每 24 小时一次",
            "- 信号时间：计划调仓时间前一小时",
            "",
            "## 核心结果",
            "",
            f"- 最终净值：`{float(row['最终净值']):.12f}`",
            f"- 总收益：`{format_percent(row['总收益'])}`",
            f"- 年化收益：`{format_percent(row['年化收益'])}`",
            f"- 夏普：`{float(row['夏普']):.6f}`",
            f"- 最大回撤：`{format_percent(row['最大回撤'])}`",
            f"- 平均总仓位：`{float(row['平均总仓位']):.6f}`",
            f"- 平均活跃持仓数：`{float(row['平均活跃持仓数']):.2f}`",
            f"- 开仓过滤次数：`{int(row['开仓过滤次数'])}`",
            f"- 止损次数：`{int(row['止损次数'])}`",
            "",
            "## 文件",
            "",
            "- `回测指标.csv`：全样本核心指标。",
            "- `分段表现.csv`：研究集、验证集、前向观察表现。",
            "- `年度表现.csv`：每年收益、回撤、夏普、仓位和成本。",
            "- `季度表现.csv`：每季度收益、回撤、夏普、仓位和成本。",
            "- `月度表现.csv`：月度收益和月内回撤。",
            "- `净值曲线.csv`：逐小时收益、成本、仓位和净值。",
            "- `目标权重.csv`：计划和风控后的最终目标权重。",
            "- `信号权重.csv`：每小时信号权重。",
            "- `调仓记录.csv`：实际发生权重变化的调仓点。",
            "- `开仓过滤事件.csv`：入场过滤事件。",
            "- `止损事件.csv`：单币止损事件。",
            "",
            "## 分段摘要",
            "",
            markdown_table(split_summary),
            "",
            "## 年度摘要",
            "",
            markdown_table(yearly),
            "",
            "## 季度摘要",
            "",
            markdown_table(quarterly),
            "",
        ]
    )


def with_timestamp_column(frame: pd.DataFrame) -> pd.DataFrame:
    output = frame.copy()
    output.insert(0, "时间", [pd.Timestamp(value).isoformat() for value in output.index])
    return output.reset_index(drop=True)


def format_percent(value: object) -> str:
    number = float(value)
    if not np.isfinite(number):
        return "nan"
    return f"{number:.2%}"


def markdown_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "无数据"
    rows = frame.fillna("").astype(str).values.tolist()
    headers = [str(column) for column in frame.columns]
    return "\n".join(
        [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] * len(headers)) + " |",
            *["| " + " | ".join(row) + " |" for row in rows],
        ]
    )
