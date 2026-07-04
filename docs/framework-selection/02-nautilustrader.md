# NautilusTrader 路线

## 结论

NautilusTrader 是当前第一优先 spike。它的官方文档直接强调 backtest、sandbox、live 共享 common core，并且 Binance 集成覆盖 futures 相关能力。最大风险不是方向不匹配，而是迁移成本、API 稳定性、数据 catalog 和我们策略的组合目标权重表达。

## 官方资料

- Live Trading：<https://nautilustrader.io/docs/latest/concepts/live/>
- Architecture：<https://nautilustrader.io/docs/latest/concepts/architecture/>
- Backtesting：<https://nautilustrader.io/docs/latest/concepts/backtesting/>
- Binance integration：<https://nautilustrader.io/docs/latest/integrations/binance/>
- Instruments：<https://nautilustrader.io/docs/latest/concepts/instruments/>
- Reports：<https://nautilustrader.io/docs/latest/concepts/reports/>

## 操作推导

1. 用 NautilusTrader 建一个最小策略项目。
2. 建立 Binance USD-M perpetual instrument 映射，例如官方文档里的 `ETHUSDT-PERP.BINANCE` 形式。
3. 用 `BacktestEngine` 或 `BacktestNode` 跑缩小版历史数据。
4. 策略只做一件事：在 `Asia/Shanghai 09:00` 用已完成 1h bar 生成 20 个 symbol 的目标权重。
5. 在回测中把目标权重转换为目标仓位和订单。
6. 导出 orders、fills、positions、account/equity report，与当前 LEAN 缩小版结果对齐。
7. 再切到 sandbox：实时数据加模拟 venue，验证不改策略核心也能运行。
8. 最后切 Binance testnet 或小资金 live，验证真实订单事件、拒单、部分成交、重连恢复。

## 适配当前策略

匹配点：

- 官方架构把环境分为 Backtest、Sandbox、Live。
- 官方文档强调 strategy 和 execution algorithms 能同时跑在 backtest engine 和 live trading node。
- 官方 reports 能在 backtesting 和 live trading 间提供一致分析。
- 官方 Binance 文档覆盖 futures 的订单事件、commission estimation、price match、reduce-only 等实盘细节。

需要我们验证：

- 653 个 symbol 的 instrument 加载、缓存和数据处理性能。
- Binance USD-M 的费用、funding fee、min notional、quantity precision 是否都能进入回测。
- 我们的“目标权重调仓”是写在 Strategy、Actor 还是 ExecutionAlgorithm 中最合适。
- 空头止损和 cooldown 状态如何在回测、sandbox、live 中持久化一致。

## 卡点

- NautilusTrader 的模型比 Freqtrade 更底层，迁移不是改几行 signal。
- 历史数据需要整理成 Nautilus 可接受的 Data 对象或 Parquet catalog。
- 需要先确认 Binance testnet/live 对 position mode、margin mode、reduce-only、client order id 的完整行为。
- 如果官方 API 在版本迭代中变化，策略和配置需要跟随升级。

## 最小 spike

- Universe：20 个 Binance USD-M symbol。
- 时间：2025-01-01 到 2025-03-31。
- 数据：使用当前 repo 可导出的 1h bar。
- 输出：目标权重 CSV、订单 CSV、成交 CSV、权益曲线、与 LEAN 缩小版目标权重 diff。
- live 验证：Binance testnet 或 sandbox 下 1 个 symbol 只下 reduce-only/极小名义订单，验证订单事件和恢复。

## Go / No-Go

Go 条件：

- 缩小版回测能复现 LEAN 目标权重。
- 同一策略核心能进入 sandbox/live 配置。
- 重启后能恢复 orders/positions/account。
- Binance USD-M testnet 的订单事件完整可审计。

No-Go 条件：

- 目标权重组合只能靠大量外部 glue code 表达。
- Binance adapter 不满足我们需要的 USD-M 行为。
- 数据 catalog 成本超过迁移收益。

## 当前判定

Proceed to spike first。
