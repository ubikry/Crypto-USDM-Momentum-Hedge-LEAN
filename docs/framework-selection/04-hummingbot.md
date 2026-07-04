# Hummingbot 路线

## 结论

Hummingbot 更适合作为交易执行、做市、V2 strategy/controller 或 exchange connector 平台，不是当前策略的第一迁移候选。它有 Binance perpetual connector、testnet/paper 路径和 backtesting 工具，但我们需要证明它能承接“横截面目标权重组合调仓”，否则会变成研究引擎和执行引擎分离。

## 官方资料

- Hummingbot docs：<https://hummingbot.org/docs/>
- Strategies：<https://hummingbot.org/strategies/>
- Binance connector：<https://hummingbot.org/exchanges/binance/>
- Dashboard backtesting：<https://hummingbot.org/dashboard/backtest/>
- Hummingbot API routers：<https://hummingbot.org/hummingbot-api/routers/>

## 操作推导

1. 安装 Hummingbot Client 或 Hummingbot API/Dashboard。
2. 使用官方 Binance connector。
3. 对 perpetual futures，官方 Binance 页面使用 `binance_perpetual`。
4. 使用 Binance perpetual testnet 时，官方页面给出 `connect binance_perpetual_testnet` 路径。
5. 使用 V2 scripts/controllers 表达策略逻辑。
6. 用 Dashboard/API backtesting 验证策略行为。
7. 再把同一逻辑部署到 testnet/live。

## 适配当前策略

匹配点：

- Binance perpetual connector 官方存在。
- 官方文档写明 Binance perp connector 支持 One-way 和 Hedge position modes。
- 官方文档写明 Binance perpetual testnet 连接方式。
- Hummingbot V2 strategies/scripts 支持自定义 Python 逻辑。
- Hummingbot API 有 backtesting endpoint。

需要我们验证：

- Dashboard/API backtesting 是否能处理 653 symbol 横截面组合，而不是只适合少量 controller 策略。
- V2 scripts 能否稳定表达“每日目标权重调仓”，并导出足够完整的订单/成交/持仓审计。
- Funding fee、费用、滑点、订单簿深度是否能纳入回测或事后校正。
- 如果策略需要我们外部计算目标权重，再由 Hummingbot 执行，那是否违背“尽量一套逻辑”的初衷。

## 卡点

- Hummingbot 生态的强项是 connector、执行、做市和策略 controller，不一定是我们这种大 universe 横截面研究回测。
- 如果 backtesting 只能覆盖部分 controller 场景，我们可能又要自己维护研究回测。
- 需要明确 dashboard/API 部署方式、数据保存方式、重启恢复和批量 symbol 性能。

## 最小 spike

- 只做 5 到 20 个 symbol。
- 写一个 V2 script/controller，每天固定时间读取外部或内部生成的目标权重。
- 在 backtesting endpoint 或 Dashboard 中跑固定历史区间。
- 连接 `binance_perpetual_testnet`，验证订单生命周期和持仓恢复。
- 导出可审计结果，检查是否能和 LEAN 缩小版目标权重对齐。

## Go / No-Go

Go 条件：

- Hummingbot 内部即可完成回测、testnet、live 的同一策略逻辑。
- 订单事件、持仓、账户、重启恢复都能用官方能力覆盖。

No-Go 条件：

- 回测不适合横截面组合，只能把 Hummingbot 当执行器。
- 我们必须重新自建策略引擎、数据引擎和回测引擎。

## 当前判定

Watch / execution-layer candidate。暂不作为第一迁移路线。
