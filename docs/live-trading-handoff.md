# 实盘讨论交接文档

这份文档用于开启下一阶段 paper/live 设计讨论。新讨论应只基于当前仓库内容，不引用仓库外实现。

## 可直接使用的提示词

```text
我们现在在一个独立的 QuantConnect LEAN 项目中讨论加密货币 USD-M 合约多空策略从回测走向实盘。

请只基于当前仓库内容讨论和设计，不要假设存在仓库外运行时、账本、页面、执行器或交易脚本。实盘能力必须在当前 LEAN 项目内重新设计，遵守 LEAN 最佳实践，尤其是 Algorithm Framework 的分层方式。

当前项目背景：

1. 策略目标
- 策略是 Crypto USDM Momentum Hedge。
- 交易对象是 Binance USD-M 合约。
- 核心逻辑是横截面相对动量：选择强势标的做多，选择弱势标的做空，构建多空组合。
- 当前优先版本是 v1.26。
- 默认调仓锚点是 Asia/Shanghai 09:00，也就是 UTC 01:00。
- 必须明确区分信号 K 线时间、信号生成时间、调仓执行时间、订单提交时间、订单成交/拒绝时间。

2. 当前 LEAN 状态
- 已经有可运行的 LEAN Algorithm Framework 版本。
- 当前实现使用 Universe Selection、Alpha Model、Portfolio Construction、Risk Management 和 Execution Model。
- 主 algorithm 只应负责配置、订阅、模型注册、诊断和报告，不应直接写策略下单逻辑。
- 当前已经完成 v1.26 回测和分层对账。
- 当前目标权重对齐结果：调仓点 584、symbol 数 653、最大目标权重差异 0、不一致数量 0。

3. 最近完整回测结果
- 回测区间：2024-01-01 至 2026-06-06。
- 初始资金：2000。
- 期末权益：5691.02。
- 总收益：184.551%。
- 年化收益：53.732%。
- 最大回撤：15.600%。
- Sharpe：1.705。
- Sortino：2.729。
- 总订单数：5258。
- 第一笔成交：2024-10-28 09:00 Asia/Shanghai。
- 注意：前期存在暖机期，第一笔成交前不应视为主动交易期。

4. 已知限制
- 当前回测手续费为 0。
- 当前尚未完整建模 Binance USD-M 的手续费、资金费、真实合约规则、最小下单单位、数量精度、min notional、滑点和盘口深度。
- 当前 custom data 回测已经可用，但如果走 LEAN 原生 Binance Futures live，需要重新评估是否切换到 LEAN 原生 crypto futures/brokerage model。
- 当前回测结果可以作为研究基准，但不能直接等同于实盘净收益。

5. 实盘方向
请先从架构角度讨论，不要直接写代码。重点讨论：
- 当前 LEAN 项目从回测走向 paper/live 还缺什么？
- 应该使用 LEAN 原生 Binance Futures live，还是保留 custom data 加自定义执行路径？
- paper trading、testnet、小资金 live 应该如何分阶段推进？
- 实盘状态应该如何持久化？
- OnOrderEvent 应该记录哪些审计事实？
- 如何处理订单拒绝、部分成交、未知状态、重启恢复、重复下单防护？
- 如何处理止损 cooldown、调仓状态、持仓来源、信号来源？
- 如何保证实盘时间口径不混乱？
- 如何设计最小可验证实盘版本？

原则：
- 不引用仓库外实现。
- 当前项目应作为独立 LEAN 项目继续演进。
- 优先符合 LEAN 最佳实践，而不是快速拼出一个交易脚本。
- 所有文档请使用中文。
```

## 下一阶段建议输出

第一轮实盘讨论建议先产出设计文档，而不是代码：

- `docs/live-trading-design.md`
- `docs/live-trading-plan.md`
- `docs/live-risk-checklist.md`

设计文档至少覆盖：

- 数据源和交易源选择。
- 实盘 universe 维护方式。
- 订单状态机。
- `OnOrderEvent` 审计字段。
- 状态持久化和重启恢复。
- 费用、资金费、滑点和数量精度。
- paper live、testnet、小资金 live 的验收门槛。
