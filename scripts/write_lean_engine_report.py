from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


NUMERIC_RESULT_RE = re.compile(r"^\d+\.json$")
REPORT_TIMEZONE = "Asia/Shanghai"


@dataclass(frozen=True)
class LeanEngineFiles:
    result_json: Path
    summary_json: Path | None
    order_events_json: Path | None
    algorithm_log: Path | None


def find_lean_engine_files(backtest_dir: Path) -> LeanEngineFiles:
    result_candidates = sorted(
        path for path in backtest_dir.glob("*.json") if NUMERIC_RESULT_RE.match(path.name)
    )
    if not result_candidates:
        raise FileNotFoundError(f"未找到 LEAN 结果 JSON: {backtest_dir}")
    result_json = max(result_candidates, key=lambda path: path.stat().st_mtime)
    result_id = result_json.stem
    summary_json = backtest_dir / f"{result_id}-summary.json"
    order_events_json = backtest_dir / f"{result_id}-order-events.json"
    algorithm_log = backtest_dir / f"{result_id}-log.txt"
    return LeanEngineFiles(
        result_json=result_json,
        summary_json=summary_json if summary_json.exists() else None,
        order_events_json=order_events_json if order_events_json.exists() else None,
        algorithm_log=algorithm_log if algorithm_log.exists() else None,
    )


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def nested_get(mapping: dict[str, Any], *names: str) -> Any:
    current: Any = mapping
    for name in names:
        if not isinstance(current, dict):
            return None
        current = current.get(name)
        if current is None:
            current = current.get(name[:1].lower() + name[1:])
        if current is None:
            return None
    return current


def extract_equity_curve(result: dict[str, Any]) -> pd.DataFrame:
    values = nested_get(result, "charts", "Strategy Equity", "series", "Equity", "values")
    if values is None:
        values = nested_get(result, "Charts", "Strategy Equity", "Series", "Equity", "Values")
    if not values:
        raise ValueError("LEAN 结果中没有 Strategy Equity/Equity 曲线")

    rows: list[dict[str, Any]] = []
    for point in values:
        if len(point) < 2:
            continue
        timestamp = pd.to_datetime(point[0], unit="s", utc=True).tz_convert(REPORT_TIMEZONE)
        equity = float(point[-1])
        rows.append({"时间": timestamp, "权益": equity})

    frame = pd.DataFrame(rows).drop_duplicates(subset=["时间"], keep="last")
    frame = frame.sort_values("时间").set_index("时间")
    frame["净值"] = frame["权益"] / frame["权益"].iloc[0]
    frame["收益率"] = frame["权益"].pct_change().fillna(0.0)
    return frame


def period_returns(equity: pd.DataFrame, freq: str, period_name: str) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    period_source = equity.index.tz_localize(None) if equity.index.tz is not None else equity.index
    for period, group in equity.groupby(period_source.to_period(freq)):
        if group.empty:
            continue
        start_equity = float(group["权益"].iloc[0])
        end_equity = float(group["权益"].iloc[-1])
        rows.append(
            {
                period_name: str(period),
                "开始时间": group.index[0].isoformat(),
                "结束时间": group.index[-1].isoformat(),
                "期初权益": start_equity,
                "期末权益": end_equity,
                "收益率": end_equity / start_equity - 1.0,
                "最大回撤": calculate_drawdown(group["权益"]),
            }
        )
    return pd.DataFrame(rows)


def calculate_drawdown(series: pd.Series) -> float:
    running_max = series.cummax()
    drawdown = series / running_max - 1.0
    return float(drawdown.min())


def summarize_order_events(order_events: list[dict[str, Any]]) -> pd.DataFrame:
    status_counts = Counter(event.get("status") or event.get("Status") for event in order_events)
    direction_counts = Counter(event.get("direction") or event.get("Direction") for event in order_events)
    unique_order_ids = {event.get("orderId") or event.get("OrderId") for event in order_events}
    filled_events = [event for event in order_events if (event.get("status") or event.get("Status")) == "filled"]
    rows = [
        {"项目": "订单事件数", "数值": len(order_events)},
        {"项目": "唯一订单数", "数值": len(unique_order_ids)},
        {"项目": "成交事件数", "数值": len(filled_events)},
    ]
    for status, count in sorted(status_counts.items()):
        rows.append({"项目": f"状态: {status}", "数值": count})
    for direction, count in sorted(direction_counts.items()):
        rows.append({"项目": f"方向: {direction}", "数值": count})
    return pd.DataFrame(rows)


def scan_logs(paths: list[Path]) -> pd.DataFrame:
    patterns = {
        "订单错误": r"Order\s+Error",
        "无法提交订单": r"Unable\s+to\s+submit\s+order",
        "最小订单提示": r"minimum\s+order",
        "LEAN分析器异常": r"Error\s+running\s+backtest\s+analysis",
        "Python关闭超时": r"Failed\s+to\s+shutdown\s+python",
        "执行安全超时": r"Execution\s+Security\s+Error",
        "map文件缺失": r"map_files",
        "利率文件缺失": r"interest-rate\.csv",
    }
    rows: list[dict[str, Any]] = []
    for path in paths:
        if path is None or not path.exists():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for label, pattern in patterns.items():
            rows.append({"日志": str(path), "项目": label, "次数": len(re.findall(pattern, text))})
    return pd.DataFrame(rows)


def load_baseline_metrics(path: Path | None) -> pd.DataFrame:
    if path is None or not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def load_baseline_period_file(report_dir: Path | None, filename: str) -> pd.DataFrame:
    if report_dir is None:
        return pd.DataFrame()
    path = report_dir / filename
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def compare_period_returns(lean: pd.DataFrame, legacy: pd.DataFrame, period_column: str) -> pd.DataFrame:
    if lean.empty or legacy.empty or period_column not in lean.columns or period_column not in legacy.columns:
        return pd.DataFrame()
    legacy_return_column = "收益" if "收益" in legacy.columns else "收益率"
    lean_return_column = "收益率" if "收益率" in lean.columns else "收益"
    legacy_frame = legacy[[period_column, legacy_return_column, "最大回撤"]].rename(
        columns={legacy_return_column: "旧研究层收益", "最大回撤": "旧研究层最大回撤"}
    )
    lean_frame = lean[[period_column, lean_return_column, "最大回撤"]].rename(
        columns={lean_return_column: "LEAN收益", "最大回撤": "LEAN最大回撤"}
    )
    legacy_frame[period_column] = legacy_frame[period_column].astype(str)
    lean_frame[period_column] = lean_frame[period_column].astype(str)
    merged = legacy_frame.merge(lean_frame, on=period_column, how="outer").sort_values(period_column).reset_index(drop=True)
    for column in ["旧研究层收益", "旧研究层最大回撤", "LEAN收益", "LEAN最大回撤"]:
        merged[column] = pd.to_numeric(merged[column], errors="coerce")
    merged["收益差异"] = merged["LEAN收益"] - merged["旧研究层收益"]
    merged["回撤差异"] = merged["LEAN最大回撤"] - merged["旧研究层最大回撤"]
    return merged


def build_summary_rows(result: dict[str, Any], equity: pd.DataFrame) -> pd.DataFrame:
    statistics = result.get("statistics") or result.get("Statistics") or {}
    runtime = result.get("runtimeStatistics") or result.get("RuntimeStatistics") or {}
    state = result.get("state") or result.get("State") or {}
    config = result.get("algorithmConfiguration") or result.get("AlgorithmConfiguration") or {}
    parameters = config.get("parameters") or config.get("Parameters") or {}

    rows = [
        {"项目": "状态", "数值": state.get("Status") or state.get("status")},
        {"项目": "策略参数", "数值": parameters.get("strategy-profile")},
        {"项目": "初始资金", "数值": statistics.get("Start Equity")},
        {"项目": "期末权益", "数值": statistics.get("End Equity")},
        {"项目": "总收益", "数值": statistics.get("Net Profit")},
        {"项目": "年化收益", "数值": statistics.get("Compounding Annual Return")},
        {"项目": "最大回撤", "数值": statistics.get("Drawdown")},
        {"项目": "夏普", "数值": statistics.get("Sharpe Ratio")},
        {"项目": "Sortino", "数值": statistics.get("Sortino Ratio")},
        {"项目": "总订单数", "数值": statistics.get("Total Orders")},
        {"项目": "手续费", "数值": statistics.get("Total Fees")},
        {"项目": "成交量", "数值": runtime.get("Volume")},
        {"项目": "权益曲线点数", "数值": len(equity)},
        {"项目": "回测开始", "数值": config.get("startDate")},
        {"项目": "回测结束", "数值": config.get("endDate")},
        {"项目": "运行开始", "数值": state.get("StartTime")},
        {"项目": "运行结束", "数值": state.get("EndTime")},
    ]
    return pd.DataFrame(rows)


def format_pct(value: float) -> str:
    return f"{value * 100:.2f}%"


def table_preview(frame: pd.DataFrame, max_rows: int = 12) -> str:
    if frame.empty:
        return "无数据"
    preview = frame.head(max_rows).copy()
    for column in ("收益率", "最大回撤"):
        if column in preview.columns:
            preview[column] = preview[column].map(format_pct)
    return markdown_table(preview)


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


def write_markdown_report(
    report_path: Path,
    result: dict[str, Any],
    summary: pd.DataFrame,
    annual: pd.DataFrame,
    quarterly: pd.DataFrame,
    annual_comparison: pd.DataFrame,
    quarterly_comparison: pd.DataFrame,
    orders: pd.DataFrame,
    diagnostics: pd.DataFrame,
    baseline: pd.DataFrame,
    files: LeanEngineFiles,
) -> None:
    statistics = result.get("statistics") or {}
    state = result.get("state") or {}
    baseline_note = "未提供旧回测指标文件。"
    if not baseline.empty:
        row = baseline.iloc[0].to_dict()
        baseline_note = (
            f"旧研究层回测最终净值 {row.get('最终净值')}，总收益 {row.get('总收益')}，"
            f"年化收益 {row.get('年化收益')}，夏普 {row.get('夏普')}，最大回撤 {row.get('最大回撤')}。"
        )

    lines = [
        "# LEAN Algorithm Framework v1.26 回测报告",
        "",
        "## 结论摘要",
        "",
        f"- LEAN Engine 状态：{state.get('Status')}",
        f"- 期末权益：{statistics.get('End Equity')}，总收益：{statistics.get('Net Profit')}，年化收益：{statistics.get('Compounding Annual Return')}，最大回撤：{statistics.get('Drawdown')}，夏普：{statistics.get('Sharpe Ratio')}",
        f"- 订单事件：{int(orders.loc[orders['项目'] == '订单事件数', '数值'].iloc[0]) if not orders.empty else 0}；唯一订单：{statistics.get('Total Orders')}",
        "- 这份报告来自 LEAN Engine 原生结果 JSON 和订单事件文件，不参与策略计算。",
        "",
        "## 与旧研究层回测的关系",
        "",
        baseline_note,
        "",
        "当前已验证的是 AF 目标权重对齐：同一信号时间、同一候选池下，目标权重最大差异为 0。"
        "但 LEAN Engine 资金曲线与旧研究层回测不一致，主要差异来自执行层与 LEAN 证券模型："
        "整数数量、最小订单检查、保证金/杠杆模型、手续费和资金费处理口径仍未完全建模。",
        "",
        f"报告中的权益曲线、年度和季度分段时间统一显示为 {REPORT_TIMEZONE}。",
        "",
        "## 核心指标",
        "",
        markdown_table(summary),
        "",
        "## 年度表现",
        "",
        table_preview(annual),
        "",
        "## 季度表现",
        "",
        table_preview(quarterly, max_rows=20),
        "",
        "## 年度对比",
        "",
        table_preview(annual_comparison),
        "",
        "## 季度对比",
        "",
        table_preview(quarterly_comparison, max_rows=20),
        "",
        "## 订单事件摘要",
        "",
        markdown_table(orders),
        "",
        "## 日志诊断",
        "",
        markdown_table(diagnostics) if not diagnostics.empty else "未扫描到日志文件。",
        "",
        "## 源文件",
        "",
        f"- 结果 JSON：`{files.result_json}`",
        f"- 订单事件：`{files.order_events_json}`",
        f"- 算法日志：`{files.algorithm_log}`",
    ]
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_report(
    backtest_dir: Path,
    report_dir: Path,
    baseline_metrics: Path | None = None,
    baseline_report_dir: Path | None = None,
    extra_logs: list[Path] | None = None,
) -> list[Path]:
    files = find_lean_engine_files(backtest_dir)
    result = load_json(files.result_json)
    equity = extract_equity_curve(result)
    annual = period_returns(equity, "Y", "年份")
    quarterly = period_returns(equity, "Q", "季度")
    order_events = load_json(files.order_events_json) if files.order_events_json else []
    orders = summarize_order_events(order_events)
    log_paths = [path for path in [files.algorithm_log, *(extra_logs or [])] if path is not None]
    diagnostics = scan_logs(log_paths)
    summary = build_summary_rows(result, equity)
    baseline = load_baseline_metrics(baseline_metrics)
    annual_comparison = compare_period_returns(
        annual,
        load_baseline_period_file(baseline_report_dir, "年度表现.csv"),
        "年份",
    )
    quarterly_comparison = compare_period_returns(
        quarterly,
        load_baseline_period_file(baseline_report_dir, "季度表现.csv"),
        "季度",
    )

    report_dir.mkdir(parents=True, exist_ok=True)
    outputs = [
        report_dir / "README.md",
        report_dir / "年度对比.csv",
        report_dir / "季度对比.csv",
        report_dir / "核心指标.csv",
        report_dir / "年度表现.csv",
        report_dir / "季度表现.csv",
        report_dir / "权益曲线.csv",
        report_dir / "订单事件摘要.csv",
        report_dir / "日志诊断.csv",
    ]
    annual_comparison.to_csv(outputs[1], index=False, encoding="utf-8-sig")
    quarterly_comparison.to_csv(outputs[2], index=False, encoding="utf-8-sig")
    summary.to_csv(outputs[3], index=False, encoding="utf-8-sig")
    annual.to_csv(outputs[4], index=False, encoding="utf-8-sig")
    quarterly.to_csv(outputs[5], index=False, encoding="utf-8-sig")
    equity.reset_index().to_csv(outputs[6], index=False, encoding="utf-8-sig")
    orders.to_csv(outputs[7], index=False, encoding="utf-8-sig")
    diagnostics.to_csv(outputs[8], index=False, encoding="utf-8-sig")
    write_markdown_report(
        outputs[0],
        result=result,
        summary=summary,
        annual=annual,
        quarterly=quarterly,
        annual_comparison=annual_comparison,
        quarterly_comparison=quarterly_comparison,
        orders=orders,
        diagnostics=diagnostics,
        baseline=baseline,
        files=files,
    )
    return outputs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 LEAN Engine 中文回测报告。")
    parser.add_argument("--backtest-dir", required=True, type=Path)
    parser.add_argument("--report-dir", required=True, type=Path)
    parser.add_argument("--baseline-metrics", type=Path)
    parser.add_argument("--baseline-report-dir", type=Path)
    parser.add_argument("--extra-log", action="append", type=Path, default=[])
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = write_report(
        backtest_dir=args.backtest_dir.resolve(),
        report_dir=args.report_dir.resolve(),
        baseline_metrics=args.baseline_metrics.resolve() if args.baseline_metrics else None,
        baseline_report_dir=args.baseline_report_dir.resolve() if args.baseline_report_dir else None,
        extra_logs=[path.resolve() for path in args.extra_log],
    )
    for path in outputs:
        print(path)


if __name__ == "__main__":
    main()
