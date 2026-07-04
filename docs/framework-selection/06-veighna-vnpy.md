# VeighNa / vn.py Evo 路线

## 结论

VeighNa/vn.py Evo 是条件候选。官方仓库显示它是面向 crypto market 的量化交易平台核心，Binance gateway 支持 spot、linear contract 和 inverse contract；Nova Strategy 面向 crypto quant strategies。但 Binance gateway 官方 README 同时写明衍生品只支持 cross margin mode 和 one-way position mode。这可能适配我们的净目标仓位策略，但必须先验证。

## 官方资料

- VeighNa Evo core：<https://github.com/veighna-global/vnpy_evo>
- Binance gateway：<https://github.com/veighna-global/vnpy_binance>
- Nova strategy app：<https://github.com/veighna-global/vnpy_novastrategy>
- CTA strategy app：<https://github.com/vnpy/vnpy_ctastrategy>

## 操作推导

1. 安装 `vnpy_evo` 作为 core。
2. 安装 `vnpy_binance` gateway。
3. 安装 `vnpy_novastrategy` 或 `vnpy_ctastrategy`。
4. 使用 `BinanceLinearGateway` 连接 Binance linear contract。
5. 用策略 app 实现 20 symbol 的目标权重调仓。
6. 先在回测模块中验证目标权重和订单。
7. 再连接 Binance testnet 或小资金真实账户做模拟/实盘验证。

## 适配当前策略

匹配点：

- 官方 `vnpy_evo` README 写明 crypto market gateway 包括 Binance Spot/Perpetual/Futures/Option。
- 官方 `vnpy_binance` README 写明支持 spot、linear contract 和 inverse contract trading。
- 官方 `vnpy_novastrategy` README 写明该 strategy app 专门面向 crypto market，支持 trend following、pair trading、multi-factor 等类型。
- 中文生态、GUI 和本地化经验可能降低人工运维成本。

需要我们验证：

- `vnpy_novastrategy` 是否比传统单标的 CTA 更适合横截面多标的组合。
- Binance gateway 只支持 cross margin 和 one-way position mode，是否符合我们账户设置和净仓位模型。
- 回测模块是否能覆盖 Binance USD-M 的手续费、funding、最小名义金额和数量精度。
- 订单事件、重连恢复、未决订单同步是否足够稳。

## 卡点

- 官方 `vnpy_binance` README 对衍生品明确限制：只支持 cross margin mode，只支持 one-way position mode。
- 传统 `vnpy_ctastrategy` 官方说明偏“单标的 CTA 类策略”，如果用它承接 653 symbol 横截面组合可能不合适。
- 如果需要大量改造 strategy app 或网关，迁移成本会快速上升。

## 最小 spike

- 使用 `vnpy_evo` + `vnpy_binance` + `vnpy_novastrategy`。
- 只接 20 个 Binance linear contract。
- 验证 one-way 净仓位能表示多空组合：多头为正仓位，空头为负仓位或等价 net position。
- 用同一策略核心跑历史回测和模拟/测试连接。
- 重启进程后检查账户、持仓、委托同步。

## Go / No-Go

Go 条件：

- Nova Strategy 能自然表达多标的 multi-factor/target weight。
- BinanceLinearGateway 在 testnet/live 中订单事件完整，重连同步可靠。
- one-way/cross margin 不与我们的风控设计冲突。

No-Go 条件：

- 只能用单标的 CTA 模型硬拼组合。
- gateway 限制导致无法满足账户模式、保证金模式或风控要求。
- 需要我们自己重写订单恢复和 Binance 适配。

## 当前判定

Conditional spike。排在 NautilusTrader 和 Freqtrade 之后。
