# Jesse 路线

## 结论

当前不走 Jesse。Jesse 的官方资料显示它支持 Binance Perpetual Futures 的回测和 live trading，但 live/paper 由官方 live plugin 提供，且官网 pricing 显示免费档只有 testnet exchanges，不含 paper trading，也不含 Binance.com Perpetual Futures live。我们当前约束是不在赚钱前购买平台服务，因此 Jesse 不适合现在进入迁移。

## 官方资料

- Supported exchanges：<https://docs.jesse.trade/docs/supported-exchanges/>
- Live trade：<https://docs.jesse.trade/docs/livetrade/>
- Pricing：<https://jesse.trade/pricing>
- Changelog：<https://docs.jesse.trade/docs/changelog>

## 操作推导

1. 用 Jesse 免费能力可以做回测和研究。
2. 官方 supported exchanges 文档列出 Binance Perpetual Futures 可用于 importing candles 和 backtests。
3. 官方 live trade 文档写明 live and paper trading 通过 official plugin 支持。
4. live plugin 需要注册并生成 license key。
5. 官网 pricing 的 Free 档显示 paper trading 为 No，exchange support 为 testnet exchanges only，Binance.com Perpetual Futures 为 No。
6. Basic 档显示 paper trading 为 Yes，exchange support 为 all supported exchanges，但需要付费。

## 适配当前策略

匹配点：

- Python 策略开发体验可能较快。
- 官方支持 Binance Perpetual Futures 的回测数据导入。
- 官方 changelog 显示 live/paper/session history/order trade history 等能力在持续更新。

不匹配点：

- 免费阶段无法验证我们最关心的 paper/live 路径。
- 目标权重组合调仓是否自然，需要额外 spike，但在付费前不能验证完整 live/paper。
- 免费档 live 只覆盖 testnet exchanges，不满足“先本地模拟盘，再小资金 Binance 实盘”的完整推导。

## 卡点

- 成本门槛前置。我们还没确认策略真实盈利，就需要为 paper/live 能力付 license。
- 即使回测能跑，paper/live 的限制会在后半段才暴露，和这次要避免的问题相同。

## Go / No-Go

Go 条件：

- 我们愿意接受一次性付费，把它视为购买 live/paper 工具链。
- 或者只用 Jesse 做研究回测，不把它作为实盘候选。

No-Go 条件：

- 当前明确不愿在赚钱前购买框架 live/paper 能力。

## 当前判定

No-Go for current phase。
