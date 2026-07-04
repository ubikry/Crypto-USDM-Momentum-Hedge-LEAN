# Binance API 直连路线

## 结论

Binance API 直连是最终兜底和交易所事实基准，不是优先路线。它能免费自托管，官方 API 覆盖 USD-M futures 的交易、账户、持仓、订单查询、用户数据流和交易规则；但这条路会把我们带回最初的问题：自己写回测、模拟盘、实盘状态机、恢复和审计。

## 官方资料

- USD-M Futures general info：<https://developers.binance.com/docs/derivatives/usds-margined-futures/general-info>
- Exchange information：<https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Exchange-Information>
- New order：<https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api>
- Query order：<https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Query-Order>
- Account information V3：<https://developers.binance.com/docs/derivatives/usds-margined-futures/account/rest-api/Account-Information-V3>
- Position information V3：<https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Position-Information-V3>
- User data streams：<https://developers.binance.com/docs/derivatives/usds-margined-futures/user-data-streams>
- New algo order：<https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/New-Algo-Order>
- Binance derivatives change log：<https://developers.binance.com/docs/derivatives/change-log>

## 操作推导

1. 用 `GET /fapi/v1/exchangeInfo` 拉交易规则和 symbol 信息。
2. 用 market data endpoint 或本地数据源构建 1h bar。
3. 用现有策略核心生成目标权重。
4. 用账户和持仓 endpoint 获取当前状态。
5. 把目标权重转换为目标合约数量，按 precision、min notional、leverage、margin 规则校正。
6. 用 `POST /fapi/v1/order` 或条件单专用 endpoint 下单。
7. 用 user data stream 接收 `ORDER_TRADE_UPDATE`、账户更新和持仓更新。
8. 对未知状态、HTTP 503、超时、重连后状态不一致做恢复。
9. 用本地数据库记录每一个 command、request、response、stream event 和 reconciliation diff。

## 适配当前策略

匹配点：

- 官方 API 是最终交易所事实。
- 不需要购买框架服务。
- 对我们的目标权重模型最自由。

需要我们自建：

- 回测引擎。
- 模拟盘。
- 订单状态机。
- 重启恢复。
- 资金费、手续费、滑点、盘口深度。
- 交易规则变更监听。
- API 限频、错误码、未知状态处理。

## 卡点

- Binance 官方 general info 对 503、系统过载、未知执行状态等有明确处理要求；这意味着执行器不能写成简单 HTTP 下单脚本。
- Binance derivatives change log 显示条件单 API 会变更，例如 USD-M Futures 条件单迁移到 algo order endpoint。这要求我们持续跟踪 API 变化。
- User data stream 有 listen key、keepalive、事件排序和重连问题。
- 对小资金多 symbol，min notional、quantity precision、订单数量限制和 futures quantitative rules 会非常实际。

## 最小 spike

如果必须走直连，只能先写极小执行器：

- 只支持 1 个 symbol。
- 只支持 market/limit 普通单，不先做止损条件单。
- 必须有 client order id 去重。
- 必须有 SQLite 或等价事件日志。
- 必须实现启动时 reconciliation：账户、持仓、open orders、最近订单。
- 必须能处理超时后 query order 确认最终状态。

## Go / No-Go

Go 条件：

- 所有主框架都无法满足免费自托管的一体化要求。
- 我们愿意承认这是一套交易系统工程，而不是策略迁移。

No-Go 条件：

- 仍希望避免回到原来自建回测/模拟/实盘三套系统的问题。

## 当前判定

Last resort only。可以作为官方交易规则和执行验收基准，但不先走。
