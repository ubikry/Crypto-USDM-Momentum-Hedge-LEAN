# 自托管实盘框架选择总览

本文档用于回答一个具体问题：在不购买 QuantConnect Cloud/LEAN 付费实盘服务之前，我们还有哪些自托管路线，可以把当前 `v1.26` 的 Binance USD-M 横截面动量多空策略，从回测推导到模拟盘，再推导到真实小资金实盘。

所有外部事实只引用官方资料。本文不把任何候选写成最终结论；每条路线必须先通过文档推导，再做最小可验证 spike。

## 当前策略硬需求

- 交易对象：Binance USD-M 永续合约。
- 策略形态：横截面相对动量，多头强势标的，空头弱势标的。
- 调仓锚点：`Asia/Shanghai 09:00`，即 `UTC 01:00`。
- 当前 universe 规模：已验证过 653 个 symbol 的目标权重对齐。
- 当前节奏：日内使用已完成 K 线生成目标权重，集中调仓。
- 资金阶段：先本地模拟盘，再小资金实盘；策略稳定盈利前不购买昂贵托管服务。
- 架构目标：尽量避免重新做一整套回测、模拟盘、订单状态机和实盘恢复系统。

## 候选结论

| 候选 | 费用路径 | 回测 | 模拟/纸盘 | Binance USD-M 实盘 | 当前结论 |
| --- | --- | --- | --- | --- | --- |
| NautilusTrader | 开源自托管 | 官方支持同一策略从回测到 live | 官方有 sandbox/live 概念 | 官方 Binance 集成覆盖 Futures | 第一优先 spike |
| Freqtrade | 开源自托管 | 官方支持 backtesting | 官方推荐 dry-run | 官方列出 Binance futures | 第二优先 spike，但组合目标权重需验证 |
| Hummingbot | 开源自托管 | Dashboard/API 有回测能力 | Binance perpetual testnet/paper 路径 | 官方 Binance perpetual connector | 适合执行/做市，不优先承接本策略 |
| Jesse | 回测免费，live/paper 依赖 license | 官方支持 Binance Perpetual 回测 | 官方 paper 通过 live 插件 | 官网定价显示免费档不含 Binance 实盘 | 当前不走 |
| VeighNa/vn.py Evo | 开源自托管 | CTA/Nova 方向可做策略应用 | 依赖网关/testnet/spike 验证 | 官方 Binance gateway 支持 linear contract | 条件候选，需先验证 one-way/cross 限制 |
| NexusTrader | 开源自托管 | 官方文档未看到完整回测路径 | 官方有 mock/testnet 快速入口 | 官方 Binance 支持 USD-M futures/testnet | 执行层候选，不是完整替代 |
| Binance API 直连 | 免费自托管 | 需要自建 | 需要自建 | 官方 API 完整 | 最后兜底，不建议先回到这条路 |
| LEAN 本地 live | LEAN CLI live 需付费组织 | 已完成 | 本地 live 同属付费 CLI live 路径 | 官方有 Binance brokerage | 只保留现有回测资产，不作为免费实盘路线 |

## 推荐排序

1. NautilusTrader：最接近我们想要的“回测、sandbox、live 共用核心策略”。
2. Freqtrade：如果目标权重组合能自然映射到 Freqtrade 的 futures/short/dry-run/live 模型，可以作为务实路线。
3. VeighNa/vn.py Evo：中文生态和 Binance gateway 有吸引力，但衍生品限制和策略模块适配要先验证。
4. NexusTrader 或 Hummingbot：只在我们接受“研究/目标权重引擎”和“实盘执行引擎”分离时考虑。
5. Binance API 直连：作为交易所事实基准和最终兜底，不作为优先路线。
6. Jesse：免费阶段不符合我们“不先付费买 live/paper 能力”的约束。
7. LEAN 本地 live：官方文档已显示 CLI live 需要付费组织，不满足当前约束。

## 必须先过的统一门槛

任何候选都不能直接开始迁移完整策略。先做 7 天以内的最小 spike：

- 能否在本地自托管安装并运行。
- 能否用 Binance USD-M 或其 testnet/sandbox 配置出目标交易环境。
- 能否表达同一份策略核心：读取已完成 K 线，生成目标权重，按目标仓位调仓。
- 能否记录订单全生命周期：提交、确认、拒绝、部分成交、完全成交、取消、未知状态。
- 能否在进程重启后恢复账户、持仓、未完成订单和上一次调仓状态。
- 能否复现一个缩小版基准：20 个 symbol、2025-01-01 到 2025-03-31、同一组目标权重输出。
- 能否解释费用、资金费、数量精度、最小名义金额、杠杆、保证金模式和 position mode。

## 文档索引

- [00-selection-gates.md](00-selection-gates.md)
- [01-lean-local.md](01-lean-local.md)
- [02-nautilustrader.md](02-nautilustrader.md)
- [03-freqtrade.md](03-freqtrade.md)
- [04-hummingbot.md](04-hummingbot.md)
- [05-jesse.md](05-jesse.md)
- [06-veighna-vnpy.md](06-veighna-vnpy.md)
- [07-nexustrader.md](07-nexustrader.md)
- [08-binance-api-direct.md](08-binance-api-direct.md)
