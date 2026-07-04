# NexusTrader 路线

## 结论

NexusTrader 是执行可靠性候选，不是当前第一迁移候选。官方文档重点是 live 系统在延迟确认、重试、重连和交易所不确定状态下保持正确；Binance 文档明确支持 USD-M futures 和 USD-M futures testnet。但官方首页和目录没有看到完整 backtesting 路径，因此它不能直接满足我们“回测、模拟、实盘一套逻辑”的主诉求。

## 官方资料

- NexusTrader docs：<https://nexustrader.readthedocs.io/en/latest/>
- Binance exchange：<https://nexustrader.readthedocs.io/en/stable/exchange/binance.html>
- GitHub repository：<https://github.com/Quantweb3-com/NexusTrader>

## 操作推导

1. 安装 NexusTrader。
2. 编写 Strategy，并通过 `Engine(config)` 启动。
3. Binance 配置中使用 `BinanceAccountType.USD_M_FUTURE_TESTNET` 验证 futures testnet。
4. 若进入真钱实盘，切换为 `BinanceAccountType.USD_M_FUTURE`。
5. 利用官方强调的 pending ACK tracking、REST fallback、reconnect reconciliation 做订单可靠性验证。

## 适配当前策略

匹配点：

- 官方文档写明它关注 delayed acknowledgements、retries、reconnects 和 exchange-side uncertainty。
- 官方文档写明支持 Binance、Bybit、OKX、Bitget、HyperLiquid。
- Binance 页面列出 `USD_M_FUTURE` 和 `USD_M_FUTURE_TESTNET`。
- 官方架构有 public connectors、private connectors、EMS、OMS，适合作为执行层。

不匹配点：

- 官方首页未出现 backtest 能力说明。
- 目录中有 mock trading、custom signal、batch orders、reliable WS order flow，但没有完整回测章节。
- 如果用于当前项目，大概率需要保留或重建研究回测系统，然后让 NexusTrader 做执行。

## 卡点

- 它可能解决的是“实盘订单可靠性”，不是“研究到实盘一体化”。
- 若我们采用它，需要重新回答回测从哪里来、模拟盘如何和回测一致、目标权重如何验收。
- 社区和成熟度需要单独验证，不应直接压上完整迁移。

## 最小 spike

- 不做完整迁移，只做执行层实验。
- 用 1-2 个 Binance USD-M testnet symbol。
- 测试 batch order、client order id、ACK timeout、REST confirmation、reconnect reconciliation。
- 验证能否把外部目标权重转换为订单，并输出完整审计日志。

## Go / No-Go

Go 条件：

- 我们明确接受“研究回测”和“实盘执行”分层。
- 它的订单可靠性明显强于我们自建执行器。

No-Go 条件：

- 我们坚持一套框架同时覆盖回测、模拟盘、实盘。
- 官方后续仍没有完整 backtesting 路径。

## 当前判定

Execution-layer candidate only。
