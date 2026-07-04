# Freqtrade 路线

## 结论

Freqtrade 是第二优先 spike。它是开源自托管 crypto bot，官方文档有 backtesting、dry-run、live、Binance futures 和 short 支持。但它天然更像“多交易对 entry/exit bot”，我们当前策略是“横截面目标权重组合调仓”。最大问题是能不能自然表达目标权重、集中调仓和组合层风险。

## 官方资料

- Freqtrade introduction：<https://www.freqtrade.io/en/stable/>
- Configuration / dry-run：<https://www.freqtrade.io/en/stable/configuration/>
- Bot usage：<https://www.freqtrade.io/en/stable/bot-usage/>
- Bot basics：<https://www.freqtrade.io/en/stable/bot-basics/>
- Backtesting：<https://www.freqtrade.io/en/stable/backtesting/>
- Exchange notes：<https://www.freqtrade.io/en/stable/exchanges/>
- Leverage / short：<https://www.freqtrade.io/en/stable/leverage/>
- FAQ：<https://www.freqtrade.io/en/stable/faq/>
- Utility commands / exchange support：<https://www.freqtrade.io/en/stable/utils/>

## 操作推导

1. 安装 Freqtrade，自托管运行。
2. 配置 `trading_mode` 为 futures，并使用 Binance。
3. 用 Freqtrade 的 data download 准备历史 OHLCV。
4. 把当前策略拆成 Freqtrade strategy：指标计算、入场、出场、short 条件、stake/position adjustment。
5. 运行 `freqtrade backtesting`，使用 `--dry-run-wallet` 或配置中的 dry-run wallet 设置起始资金。
6. 运行 dry-run，不触碰真钱，观察模拟订单和持仓。
7. 小资金 live 前，验证 Binance futures exchange notes 中提到的 orderbook 定价要求和 Binance futures quantitative rules。

## 适配当前策略

匹配点：

- 官方首页写明包含 backtesting、dry-run、live-trade。
- 官方支持 Binance futures。
- 官方 FAQ 写明 futures markets 可开 short positions，但策略和配置必须支持。
- 官方 backtesting 支持 futures mode、starting balance、fee 等。

需要我们验证：

- Freqtrade 是否能在 live 中同时维护我们需要数量的多空组合。
- 官方 FAQ 写明 live 不支持同一 pair 并行多仓；我们的策略通常每个 symbol 只有一个净目标仓位，这点未必冲突，但需要确认调仓实现。
- `max_open_trades`、stake allocation、position adjustment 是否能表达目标权重，而不是只表达“买/卖信号”。
- 动态 pairlist 官方说明不一定可用于 backtesting；我们的 653 symbol universe 需要固定列表或自定义数据流程。

## 卡点

- Binance futures 官方 exchange notes 提到 Binance 有复杂的 futures trading quantitative rules，stake 太低或订单太多可能触发限制。
- Freqtrade 文档明确 futures 的价格 ticker 数据限制，Binance futures 需要用 orderbook 做 entry/exit pricing。
- 如果目标权重和组合再平衡需要绕过 Freqtrade 的交易模型，迁移价值会下降。
- Funding fee、组合层净暴露、sector/market beta 等如果不内置，需要补建校正层。

## 最小 spike

- 用 20 个 symbol 固定 pairlist。
- 实现每天 `09:00 Asia/Shanghai` 只生成一次目标权重。
- 验证 long、short、平仓、反手、调小仓位都能在 backtest 和 dry-run 中一致表达。
- 导出 trades/orders，与 LEAN 缩小版目标仓位变化对齐。
- 在 dry-run 中连续跑 3 天，检查日志、订单状态和重启恢复。

## Go / No-Go

Go 条件：

- 不需要绕开 Freqtrade 主交易模型就能表达目标权重调仓。
- Backtesting 与 dry-run 的交易行为足够一致。
- Binance futures 下的订单数量和最小资金要求不会卡住 2000 USDT 小资金路径。

No-Go 条件：

- 策略必须被改写成完全不同的 entry/exit 机器人。
- 组合层目标仓位、净敞口和集中调仓无法审计。
- 小资金多 symbol 调仓触发 Binance quantitative rules 风险不可控。

## 当前判定

Proceed to spike second。它务实，但必须先证明“目标权重组合”可表达。
