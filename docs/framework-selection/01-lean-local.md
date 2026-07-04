# LEAN 本地 live 路线

## 结论

当前阶段不把 LEAN 本地 live 作为免费实盘路线。原因不是 LEAN 引擎不能实盘，而是 QuantConnect 官方文档明确写明 `lean live` 和 `lean live deploy` 需要 paid tier 组织成员。它仍然保留为当前回测基准和策略事实链资产。

## 官方资料

- LEAN CLI live 命令：<https://www.quantconnect.com/docs/v2/lean-cli/api-reference/lean-live>
- LEAN CLI live deploy：<https://www.quantconnect.com/docs/v2/lean-cli/api-reference/lean-live-deploy>
- LEAN CLI Binance live trading：<https://www.lean.io/docs/v2/lean-cli/live-trading/brokerages/binance>
- QuantConnect Binance brokerage：<https://www.quantconnect.com/docs/v2/cloud-platform/live-trading/brokerages/binance>
- QuantConnect pricing：<https://www.quantconnect.com/pricing/>

## 操作推导

1. 本地回测继续使用现有 LEAN 项目。
2. 如果尝试本地 live，官方路径是 `lean live deploy`。
3. `lean live deploy` 会在本地 Docker 容器中启动 live deployment。
4. Binance 路线需要按 LEAN CLI Binance brokerage 文档配置 Binance 或 Binance US。
5. 但 `lean live` 和 `lean live deploy` 官方文档都写明，使用 CLI 需要 paid tier 组织成员。

## 卡点

- 这条路并不是“只用本地服务器就免费绕开 QuantConnect live”。官方 CLI live 入口仍然绑定 paid tier。
- 如果继续用 LEAN，但不走官方 `lean live`，就要自己补交易执行、状态持久化、重启恢复和交易所适配，等于回到我们原来那套系统的问题。
- 当前项目使用 custom data 回测，若切到 LEAN 原生 Binance Futures live，还要重新验证 symbol、security type、brokerage model、data feed 和手续费模型。

## Go / No-Go

Go 条件：

- 我们接受 QuantConnect paid tier 成本。
- 或者只把 LEAN 当回测基准，不把它直接用于本地 live。

No-Go 条件：

- 当前约束是“策略赚钱前不购买 LEAN 服务端/云端服务”。
- 不接受为了本地 live 重新自建一整套执行和恢复系统。

## 当前判定

No-Go for free local live。保留 LEAN v1.26 作为现有回测基准、目标权重基准和迁移验收基准。
