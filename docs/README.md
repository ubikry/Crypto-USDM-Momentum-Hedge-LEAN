# 项目文档索引

这是当前仓库的人类可读文档入口。新接手本项目时，先读本文件，再按当前任务进入对应文档。

## 推荐阅读顺序

1. [../agent.md](../agent.md)：协作约定、项目边界、文档语言、策略主线和实盘推进原则。
2. [../README.md](../README.md)：仓库用途、核心目录、当前回测状态和本地运行命令。
3. [lean-v1-26-current-state.md](lean-v1-26-current-state.md)：当前 `v1.26` 策略、LEAN 架构、对齐结果和已知限制。
4. [nautilus-validation-flow.md](nautilus-validation-flow.md)：NautilusTrader 验证闭环、事件流、报告导出和当前边界。
5. [live-trading-handoff.md](live-trading-handoff.md)：开启 paper/live 设计讨论时可直接复用的中文提示词。

## 当前状态与实盘设计

| 文档 | 用途 |
| --- | --- |
| [lean-v1-26-current-state.md](lean-v1-26-current-state.md) | 记录当前 LEAN `v1.26` 基准、对齐结果、完整回测指标和实盘前限制。 |
| [live-trading-handoff.md](live-trading-handoff.md) | 用于把下一轮实盘架构讨论限定在当前仓库事实内。 |
| [framework-selection/README.md](framework-selection/README.md) | 记录自托管实盘框架候选路线，包括 NautilusTrader、Freqtrade、Hummingbot、vn.py 等。 |

## NautilusTrader 验证

| 文档 | 用途 |
| --- | --- |
| [nautilus-validation-flow.md](nautilus-validation-flow.md) | 说明 Nautilus 接入边界、`BarBatchCoordinator`、native order 审计、框架报告导出和验证命令。 |
| [nautilus-catalog-preparation.md](nautilus-catalog-preparation.md) | 说明如何把本地 K 线准备成 Nautilus `ParquetDataCatalog`。 |

## 框架选择资料

| 文档 | 用途 |
| --- | --- |
| [framework-selection/00-selection-gates.md](framework-selection/00-selection-gates.md) | 统一验收门槛和选择标准。 |
| [framework-selection/01-lean-local.md](framework-selection/01-lean-local.md) | LEAN 本地路线的能力、限制和成本边界。 |
| [framework-selection/02-nautilustrader.md](framework-selection/02-nautilustrader.md) | NautilusTrader 自托管路线。 |
| [framework-selection/03-freqtrade.md](framework-selection/03-freqtrade.md) | Freqtrade 路线。 |
| [framework-selection/04-hummingbot.md](framework-selection/04-hummingbot.md) | Hummingbot 路线。 |
| [framework-selection/05-jesse.md](framework-selection/05-jesse.md) | Jesse 路线。 |
| [framework-selection/06-veighna-vnpy.md](framework-selection/06-veighna-vnpy.md) | VeighNa/vn.py Evo 路线。 |
| [framework-selection/07-nexustrader.md](framework-selection/07-nexustrader.md) | NexusTrader 路线。 |
| [framework-selection/08-binance-api-direct.md](framework-selection/08-binance-api-direct.md) | Binance API 直连兜底路线。 |

## 实施计划与历史资料

| 文档 | 用途 |
| --- | --- |
| [superpowers/plans/2026-06-24-nautilus-backtest-parity.md](superpowers/plans/2026-06-24-nautilus-backtest-parity.md) | Nautilus 回测对齐工作的历史实施计划。 |

## 代码入口文档

| 文档 | 用途 |
| --- | --- |
| [../lean_workspace/crypto_relative_momentum_v1_26/README.md](../lean_workspace/crypto_relative_momentum_v1_26/README.md) | LEAN Algorithm Framework 项目入口、模型职责和本地回测命令。 |
| [../lean_projects/crypto_relative_momentum_v1_26/README.md](../lean_projects/crypto_relative_momentum_v1_26/README.md) | 纯 Python 策略组件、报告组件和对账辅助逻辑边界。 |

## 维护规则

- 面向人阅读的新文档默认使用中文。
- 新文档应先加入本索引，再在需要时从 `agent.md` 或根 `README.md` 指向。
- 大型生成报告、CSV 和本地绝对路径不要写入可提交文档；报告目录只保留必要 README 或可复现命令。
- 文档中的收益、订单数、回测区间等事实必须来自明确报告或测试结果，不能把推测写成事实。
