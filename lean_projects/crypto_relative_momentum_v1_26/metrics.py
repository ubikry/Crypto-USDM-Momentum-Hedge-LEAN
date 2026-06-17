from __future__ import annotations

from typing import Protocol

import numpy as np
import pandas as pd


HOURS_PER_YEAR = 365 * 24
DATA_SPLITS = (
    ("研究集", pd.Timestamp("2024-01-01T00:00:00Z"), pd.Timestamp("2025-01-01T00:00:00Z")),
    ("验证集", pd.Timestamp("2025-01-01T00:00:00Z"), pd.Timestamp("2026-01-01T00:00:00Z")),
    ("前向观察", pd.Timestamp("2026-01-01T00:00:00Z"), None),
)


class MetricsInput(Protocol):
    start: pd.Timestamp
    end: pd.Timestamp
    close_shape: tuple[int, int]
    equity_curve: pd.DataFrame
    weights: pd.DataFrame
    entry_filter_events: pd.DataFrame
    stop_events: pd.DataFrame
    data_root: str


def build_metrics(payload: MetricsInput) -> pd.DataFrame:
    equity = payload.equity_curve
    returns = equity["net_return"].dropna()
    final_equity = float(equity["equity"].iloc[-1]) if not equity.empty else np.nan
    drawdown = equity["equity"] / equity["equity"].cummax() - 1.0 if not equity.empty else pd.Series(dtype=float)
    active_positions = (payload.weights.abs() > 1e-12).sum(axis=1) if not payload.weights.empty else pd.Series(dtype=float)
    row = {
        "策略": "LEAN v1.26",
        "开始时间": payload.start.isoformat(),
        "结束时间": payload.end.isoformat(),
        "数据根目录": payload.data_root,
        "小时数": int(payload.close_shape[0]),
        "symbol数": int(payload.close_shape[1]),
        "最终净值": final_equity,
        "总收益": final_equity - 1.0 if np.isfinite(final_equity) else np.nan,
        "年化收益": annualize_return(returns),
        "年化波动率": float(returns.std(ddof=0) * np.sqrt(HOURS_PER_YEAR)) if not returns.empty else np.nan,
        "夏普": sharpe(returns),
        "最大回撤": float(drawdown.min()) if not drawdown.empty else np.nan,
        "胜率": float((returns > 0).mean()) if not returns.empty else np.nan,
        "平均总仓位": float(equity["gross_exposure"].mean()) if "gross_exposure" in equity else np.nan,
        "平均净仓位": float(equity["net_exposure"].mean()) if "net_exposure" in equity else np.nan,
        "平均换手": float(equity["turnover"].mean()) if "turnover" in equity else np.nan,
        "手续费成本": float(equity["fee_cost"].sum()) if "fee_cost" in equity else np.nan,
        "资金费收益": float(equity["funding_return"].sum()) if "funding_return" in equity else np.nan,
        "平均活跃持仓数": float(active_positions.mean()) if not active_positions.empty else np.nan,
        "开仓过滤次数": int(len(payload.entry_filter_events)),
        "止损次数": int(len(payload.stop_events)),
    }
    return pd.DataFrame([row])


def summarize_splits(equity_curve: pd.DataFrame) -> pd.DataFrame:
    rows = [summarize_period("全样本", equity_curve)]
    for name, start, end in DATA_SPLITS:
        rows.append(summarize_period(name, equity_curve, start, end))
    return pd.DataFrame(rows)


def summarize_period(
    name: str,
    equity_curve: pd.DataFrame,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
) -> dict[str, float | int | str]:
    sample = equity_curve
    if start is not None:
        sample = sample[sample.index >= start]
    if end is not None:
        sample = sample[sample.index < end]
    returns = sample["net_return"].dropna() if "net_return" in sample else pd.Series(dtype=float)
    if returns.empty:
        return {
            "阶段": name,
            "小时数": 0,
            "总收益": np.nan,
            "年化收益": np.nan,
            "夏普": np.nan,
            "最大回撤": np.nan,
            "平均总仓位": np.nan,
        }
    compounded = (1.0 + returns).cumprod()
    drawdown = compounded / compounded.cummax() - 1.0
    return {
        "阶段": name,
        "小时数": int(len(returns)),
        "总收益": float(compounded.iloc[-1] - 1.0),
        "年化收益": annualize_return(returns),
        "夏普": sharpe(returns),
        "最大回撤": float(drawdown.min()),
        "平均总仓位": float(sample["gross_exposure"].mean()) if "gross_exposure" in sample else np.nan,
    }


def build_periodic_returns(equity_curve: pd.DataFrame, frequency: str, label_column: str) -> pd.DataFrame:
    columns = [
        label_column,
        "小时数",
        "收益",
        "年化收益",
        "夏普",
        "最大回撤",
        "平均总仓位",
        "平均净仓位",
        "平均换手",
        "手续费成本",
        "资金费收益",
    ]
    if equity_curve.empty:
        return pd.DataFrame(columns=columns)

    rows: list[dict[str, object]] = []
    for period_end, sample in equity_curve.resample(frequency):
        if sample.empty:
            continue
        returns = sample["net_return"].dropna()
        if returns.empty:
            continue
        compounded = (1.0 + returns).cumprod()
        drawdown = compounded / compounded.cummax() - 1.0
        label: int | str
        if label_column == "年份":
            label = int(pd.Timestamp(period_end).year)
        else:
            period = pd.Timestamp(period_end).tz_localize(None).to_period("Q")
            label = f"{period.year}Q{period.quarter}"
        rows.append(
            {
                label_column: label,
                "小时数": int(len(returns)),
                "收益": float(compounded.iloc[-1] - 1.0),
                "年化收益": annualize_return(returns),
                "夏普": sharpe(returns),
                "最大回撤": float(drawdown.min()),
                "平均总仓位": float(sample["gross_exposure"].mean()) if "gross_exposure" in sample else np.nan,
                "平均净仓位": float(sample["net_exposure"].mean()) if "net_exposure" in sample else np.nan,
                "平均换手": float(sample["turnover"].mean()) if "turnover" in sample else np.nan,
                "手续费成本": float(sample["fee_cost"].sum()) if "fee_cost" in sample else np.nan,
                "资金费收益": float(sample["funding_return"].sum()) if "funding_return" in sample else np.nan,
            }
        )
    return pd.DataFrame(rows, columns=columns)


def build_monthly_returns(equity_curve: pd.DataFrame) -> pd.DataFrame:
    if equity_curve.empty:
        return pd.DataFrame(columns=["月份", "月收益", "多头价格收益", "空头价格收益", "资金费收益", "手续费成本", "最大回撤"])
    grouped = equity_curve.resample("ME")
    monthly = pd.DataFrame(
        {
            "月份": grouped["net_return"].apply(lambda rows: rows.index.max().strftime("%Y-%m") if len(rows) else ""),
            "月收益": grouped["net_return"].apply(lambda rows: float((1.0 + rows).prod() - 1.0)),
            "多头价格收益": grouped["long_price_return"].sum() if "long_price_return" in equity_curve else np.nan,
            "空头价格收益": grouped["short_price_return"].sum() if "short_price_return" in equity_curve else np.nan,
            "资金费收益": grouped["funding_return"].sum() if "funding_return" in equity_curve else np.nan,
            "手续费成本": grouped["fee_cost"].sum() if "fee_cost" in equity_curve else np.nan,
            "最大回撤": grouped["net_return"].apply(monthly_drawdown),
        }
    ).reset_index(drop=True)
    return monthly


def monthly_drawdown(returns: pd.Series) -> float:
    if returns.empty:
        return np.nan
    compounded = (1.0 + returns).cumprod()
    drawdown = compounded / compounded.cummax() - 1.0
    return float(drawdown.min())


def annualize_return(returns: pd.Series) -> float:
    valid = returns.dropna()
    if valid.empty:
        return np.nan
    if (valid <= -1.0).any():
        return -1.0
    annual_log_return = float(np.log1p(valid).sum() * HOURS_PER_YEAR / len(valid))
    if annual_log_return > 700:
        return np.inf
    return float(np.expm1(annual_log_return))


def sharpe(returns: pd.Series) -> float:
    valid = returns.dropna()
    if valid.empty:
        return np.nan
    std = valid.std(ddof=0)
    if std <= 0:
        return np.nan
    return float(valid.mean() / std * np.sqrt(HOURS_PER_YEAR))
