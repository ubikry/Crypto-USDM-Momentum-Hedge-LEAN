# Agent 协作约定

## 项目边界

这是一个独立的 QuantConnect LEAN 项目。后续讨论、设计和实现默认只基于当前仓库内容。

不要引用、查找或复用仓库外的历史运行时、账本、页面、执行器或交易脚本。实盘能力必须在当前项目中重新设计，并优先遵守 LEAN 的官方运行模型和 Algorithm Framework 职责边界。

## 文档语言

面向人阅读的项目文档、设计文档、计划、报告和阶段总结默认使用中文。代码内部变量、文件名、API 名称和第三方专有名词可以保留英文。

新增文档需要写清楚：

- 当前事实
- 决策依据
- 已知限制
- 验收标准
- 后续动作

不要把猜测写成事实，也不要把候选方案写成最终结论。

## 文档入口

当前文档总索引是 [docs/README.md](docs/README.md)。新接手项目或切换电脑继续工作时，优先按这个索引阅读。

当前推荐阅读顺序：

1. [README.md](README.md)：仓库用途、核心目录、当前回测状态和本地运行命令。
2. [docs/lean-v1-26-current-state.md](docs/lean-v1-26-current-state.md)：当前 `v1.26` 策略、LEAN 架构、对齐结果和实盘前限制。
3. [docs/nautilus-validation-flow.md](docs/nautilus-validation-flow.md)：NautilusTrader 验证闭环、事件流、报告导出和当前边界。
4. [docs/live-trading-handoff.md](docs/live-trading-handoff.md)：开启 paper/live 设计讨论时使用的交接提示词。
5. [docs/framework-selection/README.md](docs/framework-selection/README.md)：自托管实盘框架选择资料。

新增或重排文档时，需要同步更新 [docs/README.md](docs/README.md)。

## 策略主线

当前主线为 `v1.26`：

- 交易对象：Binance USD-M 合约。
- 策略类型：横截面相对动量多空组合。
- 多头：强势标的。
- 空头：弱势标的。
- 调仓锚点：`Asia/Shanghai 09:00`，即 `UTC 01:00`。
- 默认资金：`2000 USDT` 级别的小资金研究口径。
- 风控：当前包含空头固定止损和 cooldown 状态。

后续可以研究其他版本或参数，但必须先写清楚与 `v1.26` 的差异，不要在主版本中顺手改规则。

## LEAN 架构规则

当前 LEAN 版本必须保持 Algorithm Framework 分层：

- Universe：负责可交易集合。
- Alpha：负责按完整 K 线生成带权重的 Insight。
- PortfolioConstruction：负责把 active insights 转换为目标组合。
- Risk：负责止损、cooldown 和风险退出。
- Execution：负责执行 PortfolioTarget。
- 主 Algorithm：只负责配置、订阅、模型注册、诊断输出和报告导出。

不要在主 Algorithm 中直接写策略下单逻辑。不要为了让收益数字更接近某个参考值而破坏分层边界。

## 时间口径规则

所有回测、paper/live 和报告都必须分开记录：

- 信号 K 线时间
- 信号生成时间
- 调仓执行时间
- 订单提交时间
- 订单成交/拒绝时间

默认调仓执行时间是 `Asia/Shanghai 09:00`。该调仓使用上一小时已经完成的 K 线生成目标。

## 当前已验证状态

最近一次完整 LEAN 回测：

- 回测区间：2024-01-01 至 2026-06-06
- 初始资金：2000
- 期末权益：5691.02
- 总收益：184.551%
- 年化收益：53.732%
- 最大回撤：15.600%
- Sharpe：1.705
- Sortino：2.729
- 总订单数：5258
- 第一笔成交：2024-10-28 09:00 Asia/Shanghai

目标权重对齐：

- 调仓点：584
- symbol 数：653
- 最大目标权重差异：0
- 不一致数量：0
- 空头止损事件：59

## 已知限制

当前回测仍不能直接视为实盘净收益：

- 手续费当前为 0。
- 资金费、滑点、盘口深度、成交参与率尚未完整建模。
- Binance USD-M 的数量精度、最小名义金额、最小数量和杠杆/保证金规则还需要实盘化设计。
- custom data 回测和 LEAN 原生 Binance Futures live 之间的边界仍需设计。
- 本地数据完整性、symbol 映射和交易所可交易状态需要在 paper/live 前重新验证。

## 实盘推进原则

实盘前先做设计，不直接写下单脚本。

推荐阶段：

1. 回测基准固定。
2. paper live 架构设计。
3. 本地状态持久化与重启恢复设计。
4. `OnOrderEvent` 审计事实设计。
5. Binance USD-M 交易规则与费用模型补齐。
6. testnet 或 paper live 空跑。
7. 小资金 live，带人工确认和强制停止机制。

每个阶段都要有可验证输出。没有审计事实和重启恢复之前，不进入真实资金执行。

## 网络和工具

如果 LEAN CLI、Docker 或数据下载需要网络代理，可使用本机代理：

```powershell
$env:HTTP_PROXY='http://127.0.0.1:7890'
$env:HTTPS_PROXY='http://127.0.0.1:7890'
$env:NO_PROXY='localhost,127.0.0.1,::1'
```

如果 `lean` 不在 PATH，可先查找本机 Python Scripts 目录中的 `lean.exe`。

## 生成物规则

- `lean_workspace/**/data/`、`lean_workspace/**/backtests/` 不提交。
- 大型报告 CSV 不提交。
- 回测报告 README 可以提交，但不能包含本机绝对路径。
- 新增报告要优先说明数据来源、时间口径、策略版本、关键指标和已知限制。
