# v1.26 纯 Python 策略组件

本目录保留 `v1.26` 的纯 Python 策略组件、报告组件和对账辅助逻辑。它用于单元测试、语义验证和报告生成，不是实盘入口。

## 组件

- `profile.py`：策略参数档案。
- `time_model.py`：调仓和信号时间口径。
- `candidates.py`：候选池处理。
- `momentum.py`：动量计算。
- `entry_filter.py`：开仓过滤。
- `stops.py`：止损和 cooldown。
- `targets.py`：目标权重工具。
- `signal_model.py`：信号生成。
- `portfolio_model.py`：组合构建。
- `risk_model.py`：风险处理。
- `strategy_runtime.py`：组合以上组件的纯 Python runner。
- `report_writer.py`：中文报告和 CSV 输出。

## 用途

本目录用于：

- 合成数据单元测试。
- 策略语义回归测试。
- LEAN 目标权重对账辅助。
- 报告生成。

实盘讨论应以 `lean_workspace/crypto_relative_momentum_v1_26` 的 Algorithm Framework 入口为主，不应把本目录当成 live trading 入口。

## 边界

- 不连接交易所。
- 不提交真实订单。
- 不持久化实盘账户状态。
- 不作为 paper/live 的事实源。

如果后续某个纯 Python 组件需要进入实盘路径，必须先在设计文档中说明它在 LEAN Algorithm Framework 中的职责边界。
