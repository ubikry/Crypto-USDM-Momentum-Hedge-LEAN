# Crypto USDM Momentum Hedge LEAN

这是一个独立的 QuantConnect LEAN 项目，用于研究和运行 Binance USD-M 合约横截面相对动量多空策略。

当前主线是 `v1.26`：在 USD-M 合约池中选择强势标的做多、弱势标的做空，并通过 LEAN Algorithm Framework 组织为可回测、可审计、可继续走向 paper/live 的策略。

## 当前重点

- 使用 LEAN Algorithm Framework 实现 `v1.26`。
- 保持 `Universe / Alpha / PortfolioConstruction / Risk / Execution` 分层清晰。
- 保留可复现回测、目标权重对齐、分层对账和报告产物。
- 下一阶段只基于本仓库设计实盘，不引用仓库外的运行时、账本、页面或执行器实现。

## 目录

| 路径 | 说明 |
| --- | --- |
| `lean_workspace/crypto_relative_momentum_v1_26` | 当前可运行的 LEAN Algorithm Framework 项目 |
| `lean_projects/crypto_relative_momentum_v1_26` | 纯 Python 策略组件、报告和对账辅助模块 |
| `tests/lean_workspace` | LEAN workspace 层测试 |
| `tests/lean_projects` | 纯 Python 策略层测试 |
| `scripts` | LEAN 对齐、报告和诊断脚本 |
| `reports` | 当前保留的关键回测和对账报告 README；大型 CSV 默认不提交 |
| `docs` | [项目文档索引](docs/README.md)、当前状态、实盘交接和后续设计文档 |
| `agent.md` | 协作约定，文档默认使用中文 |

## 当前回测状态

最近一次完整 LEAN 回测报告位于：

`reports/lean_af_full_2024_2026_time_gate_20260616`

核心结果：

| 指标 | 数值 |
| --- | ---: |
| 回测区间 | 2024-01-01 至 2026-06-06 |
| 初始资金 | 2000 |
| 期末权益 | 5691.02 |
| 总收益 | 184.551% |
| 年化收益 | 53.732% |
| 最大回撤 | 15.600% |
| Sharpe | 1.705 |
| Sortino | 2.729 |
| 总订单数 | 5258 |
| 第一笔成交 | 2024-10-28 09:00 Asia/Shanghai |

注意：2024-01-01 到 2024-10-28 之前主要是数据窗口和候选池准备期，不应把这段视为主动交易期。

## 目标权重对齐

当前 `v1.26` Algorithm Framework 目标权重对齐结果：

| 项目 | 数值 |
| --- | ---: |
| 调仓点 | 584 |
| symbol 数 | 653 |
| 最大目标权重差异 | 0 |
| 不一致数量 | 0 |
| 空头止损事件 | 59 |

这说明当前 LEAN 分层后的信号、候选池、排名、过滤、目标权重、空头止损和 cooldown 状态已经在目标权重层面稳定。

## 时间口径

实盘和回测都必须分开记录：

- 信号 K 线时间：用于计算信号的已完成 K 线时间。
- 信号生成时间：LEAN Alpha 生成 insight 的时间。
- 调仓执行时间：PortfolioTarget 进入执行层的时间。
- 订单提交时间：订单发给 LEAN broker 模型或实盘 broker 的时间。
- 订单成交/拒绝时间：`OnOrderEvent` 中记录的事件时间。

默认调仓锚点为 `Asia/Shanghai 09:00`，即 `UTC 01:00`。策略在该时间使用上一小时已完成 K 线生成目标。

## 本地测试

```powershell
python -m pytest tests\lean_workspace tests\lean_projects -q
```

## 本地 LEAN 回测

项目使用 `lean_workspace/lean.local.json` 作为离线 LEAN 配置。完整回测需要本地存在 `lean_workspace/data/custom/crypto-relative-momentum-v1-26` 数据。

若 `lean` 不在 PATH，可使用本机 Python Scripts 目录中的 `lean.exe`。

```powershell
$Lean = 'C:\Users\wangr\AppData\Local\Packages\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\LocalCache\local-packages\Python313\Scripts\lean.exe'

& $Lean backtest "crypto_relative_momentum_v1_26" `
  --lean-config lean.local.json `
  --output "crypto_relative_momentum_v1_26\backtests\<run-name>" `
  --parameter strategy-profile v1_26 `
  --parameter initial-cash 2000 `
  --parameter security-leverage 5 `
  --parameter symbols-file data/custom/crypto-relative-momentum-v1-26/symbols.csv `
  --parameter membership-file data/custom/crypto-relative-momentum-v1-26/membership.csv `
  --parameter start-date 2024-01-01 `
  --parameter end-date 2026-06-06 `
  --parameter expected-orders-output-dir /Results `
  --verbose
```

## 走向实盘前的重点

下一阶段先做架构设计，不直接写交易脚本。重点问题：

- 是否切换到 LEAN 原生 `AddCryptoFuture` 与 Binance Futures brokerage model。
- 如何处理 Binance USD-M 手续费、资金费、数量精度、最小名义金额、杠杆、保证金和滑点。
- 如何持久化实盘状态、止损 cooldown、调仓批次、订单状态和账户快照。
- 如何通过 `OnOrderEvent` 记录订单提交、成交、拒绝、部分成交和未知状态。
- 如何分阶段推进 paper live、testnet、小资金 live。

见 [docs/live-trading-handoff.md](docs/live-trading-handoff.md)。
