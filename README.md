# Crypto USDM Momentum Hedge LEAN

这是从 `Crypto-Relative-Momentum-Hedge` 中独立出来的 LEAN 项目，目标是把 Binance USD-M 合约相对动量多空策略沉淀为一个干净的 LEAN 代码库。

当前项目重点：

- `v1.26` 策略的 LEAN Algorithm Framework 实现。
- 使用 `Alpha / PortfolioConstruction / Risk / Execution` 分层。
- 保留当前已经完成的回测、目标权重对齐、分层对账报告。
- 不再包含旧项目的 `crm_live`、旧 Dashboard、旧账本、旧执行器等实盘模块。

## 目录

| 路径 | 说明 |
| --- | --- |
| `lean_workspace/crypto_relative_momentum_v1_26` | 当前可运行的 LEAN Algorithm Framework 项目 |
| `lean_projects/crypto_relative_momentum_v1_26` | 迁移过程中保留的纯 Python 策略/报告模块 |
| `tests/lean_workspace` | LEAN workspace 层测试 |
| `tests/lean_projects` | 纯 Python 策略层测试 |
| `scripts` | 对齐、回测报告、诊断脚本 |
| `reports` | 当前已生成的关键回测和对账报告 |
| `docs/superpowers` | 迁移设计、计划和对账文档 |
| `agent.md` | 项目协作约定，文档默认使用中文 |

## 当前状态

最近一次完整 LEAN 回测报告位于：

`reports/lean_af_full_2024_2026_time_gate_20260616`

核心结果：

- 初始资金：`2000`
- 期末权益：`5691.02`
- 总收益：`184.551%`
- 年化收益：`53.732%`
- 最大回撤：`15.600%`
- 夏普：`1.705`
- 总订单数：`5258`

目标权重对齐报告位于：

`reports/lean_af_v1_26_target_alignment`

当前对齐结果：

- 时间点：`584`
- symbol 数：`653`
- 最大绝对差异：`0`
- 不一致数量：`0`

## 重要口径

当前 LEAN 版本已经将以下时间口径拆开：

- 信号 K 线时间：用于计算信号的已完成 K 线。
- 信号生成时间：Algorithm Framework 生成 insight 的时间。
- 调仓执行时间：组合目标进入执行层并下单的时间。
- 订单成交时间：LEAN `OrderEvent` 中记录的真实回测成交事件时间。

默认调仓锚点是 `Asia/Shanghai 09:00`，也就是 `UTC 01:00`。

## 运行测试

```powershell
python -m pytest tests\lean_workspace -q
python -m pytest tests\lean_projects -q
```

## 后续方向

如果这个项目继续走向实盘，建议下一阶段围绕 LEAN 原生实盘能力设计：

- 是否改用 `AddCryptoFuture` 和 `BinanceFutures` brokerage model。
- 如何维护实盘 universe。
- 如何记录 `OnOrderEvent` 审计事实。
- 如何持久化止损冷静期、调仓状态和风险状态。
- 如何做 paper live、testnet、小资金 live 的分阶段验证。

这些内容应先写成中文设计文档，再进入实现。
