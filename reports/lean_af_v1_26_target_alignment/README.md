# LEAN v1.26 Algorithm Framework 目标权重对齐

本报告记录 `v1.26` Algorithm Framework 分层后的目标权重对齐结果。

## 结果

| 项目 | 数值 |
| --- | ---: |
| 调仓点 | 584 |
| symbol 数 | 653 |
| 最大绝对差异 | 0 |
| 不一致数量 | 0 |
| 空头止损事件 | 59 |

## 说明

该结果说明当前 `Universe / Alpha / PortfolioConstruction / Risk / Execution` 分层后，目标权重、开仓过滤、空头固定止损和 cooldown 状态已经稳定。

完整实盘前仍需补齐：

- Binance USD-M 手续费。
- 资金费。
- 数量精度。
- 最小下单数量。
- 最小名义金额。
- 滑点和盘口深度。
- 订单状态审计和持久化。
