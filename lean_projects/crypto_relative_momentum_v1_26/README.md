# LEAN v1.26 对齐回测目录

这个目录是 Crypto Relative Momentum Hedge `v1_26` 的 LEAN clean-room 实现区域。目标不是复用现有 `crm_live` 或 `crm_hedge` 策略模块，而是按 LEAN 的职责边界重新实现可回测、可对齐、可继续迁移到 Algorithm 的策略语义。

## 隔离边界

- 不 import `crm_live`。
- 不 import `crm_hedge`。
- 不接 PostgreSQL 账本。
- 不接 Dashboard。
- 不向 Binance demo/live 下单。

测试和外层对照命令可以引用当前系统作为 oracle，但本目录内的策略运行时代码必须保持隔离。

## LEAN 风格分层

当前结构已经从单个 pandas runner 拆成更接近 LEAN 最佳实践的几层：

- `main.py`：LEAN Algorithm 入口，只做初始化和挂载共享 runner。
- `lean_bridge.py`：连接 LEAN `OnData`/调仓回调和策略 runner，负责累积 bar、生成当前调仓目标并提交变更目标。
- `strategy_runtime.py`：组合 `SignalModel`、`PortfolioConstructionModel`、`RiskModel`，提供回测 runner。
- `signal_model.py`：生成每小时信号权重，负责候选池、P40/P10-P30 分层和 14 天动量。
- `portfolio_model.py`：负责调仓计划、Asia/Shanghai 09:00 锚点和入场波动过滤。
- `risk_model.py`：负责仅空头 20% 固定止损、冷静期和确定性权益核算。
- `data_loader.py`：从冻结本地数据读取 universe、K 线、quote volume、funding 和半年度市值候选池。
- `metrics.py`：计算全样本、分段、年度、季度、月度指标。
- `report_writer.py`：输出中文回测报告和 CSV 文件。
- `report_cli.py`：薄 CLI，只负责参数解析、数据加载、调用 runner 和写报告。
- `backtest.py`：兼容入口，保留 `run_v1_26_backtest` API，内部委托给 `strategy_runtime.py`。

已有的 `profile.py`、`time_model.py`、`candidates.py`、`momentum.py`、`entry_filter.py`、`stops.py`、`targets.py`、`engine.py` 保留为单次信号和组件级验证所需的策略零件。

## LEAN 数据循环

`CryptoRelativeMomentumV126Algorithm` 当前已经接入第一版 LEAN-native 生命周期：

- `Initialize()` 初始化共享 `V126BacktestRunner`、`LeanMarketState` 和 `LeanTargetExecutor`。
- `OnData(data)` 从 LEAN `Slice`/bar 风格对象中提取 `close`、`quote volume` 和可选 `funding rate`，累积为策略矩阵。
- `Rebalance()` 在计划调仓回调中使用 `V126LeanBridge`，按当前 Algorithm 时间找到上一小时信号，调用同一套 runner 生成当前目标权重。
- `LeanTargetExecutor` 只对相对上一目标发生变化的 symbol 调用 `SetHoldings(symbol, weight)`。

这一步完成的是 Algorithm 生命周期接线和目标提交边界；真实 LEAN 数据订阅、Binance USD-M brokerage/fill/slippage/margin model 仍是下一阶段。

## 已验证口径

2026-06-13 已完成两层验证：

- 合成数据：`weights`、`equity_curve`、`signal_weights` 与当前 `v1_26` 策略逐格一致。
- 真实数据：使用 `D:\codes\BTC\Crypto-Relative-Momentum-Hedge` 主仓库数据，区间 `2024-01-01T00:00:00Z` 到 `2026-06-06T06:00:00Z`，653 个 symbol、21294 个小时，信号权重、最终权重、权益曲线最大绝对差异均为 `0.0`；最终净值为 `3.107846084148349`，止损事件双方均为 59 次。

## 当前仍未完成

- 还没有配置真实 LEAN 数据订阅和 symbol 映射。
- 还没有接入 LEAN brokerage、fill、slippage、margin model。
- 还没有实现 `v1_25`、`v1_2`、`v1_2_stop`。
- 还没有让 LEAN 输出进入当前 PostgreSQL 账本或 Dashboard。

因此当前结论是：v1.26 的隔离回测语义已经能和当前策略一致，并且职责边界已经更接近 LEAN；它还不是 LEAN 实盘系统。
