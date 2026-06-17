from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class ReconciliationLayer:
    code: str
    name: str
    description: str


@dataclass(frozen=True)
class ReconciliationWindow:
    start: pd.Timestamp
    end: pd.Timestamp


@dataclass(frozen=True)
class ReconciliationTolerances:
    weight: float = 1e-12
    feature: float = 1e-10
    price: float = 1e-10


RECONCILIATION_LAYERS: tuple[ReconciliationLayer, ...] = (
    ReconciliationLayer("L0", "时间与数据", "信号时间、最后可见 K 线和原始输入数据。"),
    ReconciliationLayer("L1", "候选池", "可参与横截面排名的 symbol 集合。"),
    ReconciliationLayer("L2", "特征值", "动量、成交额、波动、资金费和风控输入。"),
    ReconciliationLayer("L3", "排名与分组", "横截面排名、分位和多空方向。"),
    ReconciliationLayer("L4", "过滤与风控", "开仓过滤、止损、冷静期和继续持仓状态。"),
    ReconciliationLayer("L5", "目标权重", "最终组合目标权重。"),
    ReconciliationLayer("L6", "Algorithm Framework", "Insight、PortfolioTarget 和 Risk target。"),
    ReconciliationLayer("L7", "订单与成交", "订单数量、方向、状态和成交。"),
    ReconciliationLayer("L8", "持仓与PNL", "实际持仓权重、暴露和收益差异。"),
)

DEFAULT_RECONCILIATION_WINDOW = ReconciliationWindow(
    start=pd.Timestamp("2024-10-25T00:00:00Z"),
    end=pd.Timestamp("2025-01-10T00:00:00Z"),
)
FOCUS_REBALANCE_TIMES: tuple[pd.Timestamp, ...] = (
    pd.Timestamp("2024-10-28 09:00:00", tz="Asia/Shanghai"),
)
DEFAULT_TOLERANCES = ReconciliationTolerances()


def layer_by_code(code: str) -> ReconciliationLayer:
    for layer in RECONCILIATION_LAYERS:
        if layer.code == code:
            return layer
    raise KeyError(f"未知对账层级: {code}")
