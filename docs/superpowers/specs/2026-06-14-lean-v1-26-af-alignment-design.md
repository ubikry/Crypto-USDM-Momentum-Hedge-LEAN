# LEAN v1.26 Algorithm Framework 收益对齐设计

## 背景

当前 `lean_workspace/crypto_relative_momentum_v1_26` 已经可以通过 LEAN Engine 运行，并且形式上注册了 `UniverseSelection`、`Alpha`、`PortfolioConstruction`、`RiskManagement` 和 `Execution` 模型。但最近一轮完整回测显示，LEAN 版本的收益与原 v1.26 基线明显不一致：

- LEAN Algorithm Framework 全周期回测总收益约 `64.783%`。
- 旧 v1.26 对齐报告总收益约 `210.78%`。
- 旧基线第一笔调仓发生在 `2024-10-28T01:00:00Z`，信号时间为 `2024-10-28T00:00:00Z`。
- 当前 LEAN 回测第一批真实订单出现在 `2025-01-05T06:00:00Z`。
- LEAN 诊断回测到 `2024-11-06` 时，仍显示 active universe 有 70 个 symbol，但 300 天成交额窗口 `rolling_ready=0`。
- 同一份 `usdm_hourly` CSV 在本地状态机中加载时，`2024-10-27T23:00:00Z` 已有 62 个 active symbol 满足 300 天窗口，并且可以生成非空目标权重。

这些证据说明，问题不能通过调收益参数解决。收益不一致来自 LEAN 事件流、历史窗口初始化、Portfolio/Execution 语义与原策略语义之间的架构差异。后续工作必须先修正 Algorithm Framework 架构边界，再做收益对齐。

## 目标

在遵守 QuantConnect LEAN Algorithm Framework 的前提下，重构 v1.26 LEAN 版本，使其成为真正的 AF 策略，并逐层对齐当前 v1.26 基线：

1. 数据窗口和时间口径对齐。
2. 候选池、动量、开仓过滤、止损事件对齐。
3. 目标权重序列对齐。
4. LEAN 回测收益、年度收益、季度收益在可解释误差内对齐。

收益对齐是验收标准，不是修改架构的理由。任何为了让收益数字接近而绕过 AF 模型职责的改动都不接受。

## 非目标

- 不迁移 `crm_live`、PostgreSQL 账本、Dashboard 或 Binance demo/live 执行层。
- 不把旧 `lean_projects` batch runner 作为 LEAN Engine 的正式回测主循环。
- 不在 `QCAlgorithm.OnData` 中直接 `SetHoldings`、`Liquidate` 或提交策略订单。
- 不用共享 `pending_targets` 桥接 Alpha 和 PortfolioConstruction。
- 不为收益对齐临时放宽 v1.26 策略规则。
- 不在第一阶段同时实现 v1.25、v1.2、v1.2_stop。

## 架构原则

### 1. Algorithm Framework 职责边界

LEAN 版本必须按以下模型拆分：

- `UniverseSelectionModel`：负责选择当前可交易 universe。
- `AlphaModel`：负责生成带权重的 `Insight`。
- `PortfolioConstructionModel`：负责把 active insights 转换为目标组合。
- `RiskManagementModel`：负责把止损、冷却、风险退出转换为风险目标。
- `ExecutionModel`：负责按目标批次执行，不决定信号、不改选币、不重算策略。

主 Algorithm 只做配置、订阅、模型注册、诊断输出和对齐产物导出。

### 2. 不继续扩大桥接层

当前 `V126AlgorithmFrameworkContext.pending_targets` 让 Alpha 生成目标后由 PortfolioConstruction 直接消费，这更像旧状态机的跨模型桥接。后续重构应把权重放入 `Insight.Weight` 或明确的 AF 兼容数据结构中，让 PortfolioConstruction 只依赖 LEAN 提供的 active insights。

允许存在共享只读服务，例如：

- 历史窗口服务。
- membership 查询服务。
- 策略 profile。
- 诊断事件收集器。

不允许存在跨模型传递交易目标的 mutable pending target。

### 3. 历史窗口使用 LEAN 方式初始化

300 天成交额窗口、14 天动量窗口和 24 小时波动率窗口不能只靠从回测开始日之后的 `OnData` 事件慢慢积累。设计上应使用以下方式之一或组合：

- `History` 在 Initialize 或首次订阅后补齐窗口。
- `SetWarmUp` / warmup 完成后再允许调仓。
- 每个 symbol 的 RollingWindow 由 LEAN 历史数据和后续事件共同维护。

关键验收点：在 `2024-10-28T01:00:00Z` 调仓计划处，LEAN 版本必须能看到与旧基线一致的 `2024-10-28T00:00:00Z` 信号窗口。

### 4. 时间口径一律显式

内部比较和对齐产物全部使用 UTC。Asia/Shanghai 只作为 9:00 调仓锚点时区。

必须记录以下时间：

- `bar_open_time_utc`
- `bar_end_time_utc`
- `signal_time_utc`
- `scheduled_rebalance_time_utc`
- `algorithm_time_utc`
- `insight_generated_time_utc`
- `portfolio_target_time_utc`
- `order_event_time_utc`
- `stop_trigger_time_utc`

对于 v1.26，调仓计划时间是 Asia/Shanghai 09:00，即 UTC 01:00；对应信号时间是 UTC 00:00。

## 目标模块

### Main Algorithm

文件：`lean_workspace/crypto_relative_momentum_v1_26/main.py`

职责：

- 加载参数和 `v1_26` profile。
- 设置起止日期、时区、初始资金。
- 注册自定义数据。
- 注册 AF 模型。
- 注册诊断和对齐导出。
- 禁止直接下单。

### Profile

建议文件：`lean_workspace/crypto_relative_momentum_v1_26/profile.py`

`v1_26` 固定参数：

- `market_top_n = 80`
- `liquidity_window_hours = 300 * 24`
- `momentum_lookback_hours = 14 * 24`
- `entry_vol_window_hours = 24`
- `entry_vol_quantile = 0.95`
- `entry_block_hours = 24`
- `long_count = 8`
- `short_count = 8`
- `long_gross = 0.5`
- `short_gross = 0.5`
- `short_stop_loss = 0.20`
- `short_stop_cooldown_hours = 24`
- `rebalance_timezone = Asia/Shanghai`
- `rebalance_anchor_hour = 9`

未来 v1.25、v1.2、v1.2_stop 只通过命名 profile 扩展，不在第一版暴露散参数组合。

### History Window Service

建议文件：`lean_workspace/crypto_relative_momentum_v1_26/history_windows.py`

职责：

- 管理每个 symbol 的 close、quote volume、funding rate 历史窗口。
- 用 LEAN `History` 初始化窗口。
- 后续由每小时 custom data 更新。
- 提供截至某个 `signal_time_utc` 的确定性查询。
- 输出窗口诊断：窗口起点、终点、缺失小时数、是否 ready。

这个服务可以是共享服务，但不能保存目标权重或交易意图。

### UniverseSelectionModel

建议文件：`lean_workspace/crypto_relative_momentum_v1_26/universe_model.py`

职责：

- 基于 `membership.csv` 在指定时间选择 active symbol。
- 支持 TopN、eligible、effective_start/effective_end。
- 输出 universe 诊断。

第一版可以继续订阅完整 custom data 列表，但 Universe 模型必须是候选池事实源。后续再根据性能优化订阅范围。

### AlphaModel

建议文件：`lean_workspace/crypto_relative_momentum_v1_26/alpha_model.py`

职责：

- 只在计划调仓锚点生成新 insights。
- 用固定 `signal_time_utc` 读取历史窗口。
- 计算长期成交额分位候选池。
- 计算 14 天动量排名。
- 应用 24 小时高波动开仓过滤。
- 生成 long/short/flat insights。
- 每个非零目标的 `Insight.Weight` 等于目标组合权重绝对值。

Alpha 不提交订单，不保存 pending target，不决定执行时机。

### PortfolioConstructionModel

建议文件：`lean_workspace/crypto_relative_momentum_v1_26/portfolio_model.py`

职责：

- 消费 active insights。
- 把 insight 方向和 `Weight` 转成目标权重。
- 对过期或 flat insight 生成归零目标。
- 保证只在新调仓批次或风险批次变化时输出目标。

PortfolioConstruction 不重新计算候选池、动量或止损。

### RiskManagementModel

建议文件：`lean_workspace/crypto_relative_momentum_v1_26/risk_model.py`

职责：

- 只处理风险退出。
- v1.26 第一版实现 short fixed stop。
- 维护 short entry price、stop cooldown。
- 输出归零目标和止损事件。

止损事件必须包含 symbol、方向、入场基准、触发价格、亏损比例、触发时间和冷却结束时间。

### ExecutionModel

建议文件：`lean_workspace/crypto_relative_momentum_v1_26/execution_model.py`

职责：

- 接收 PortfolioConstruction/Risk 输出的 targets。
- 在目标批次变化时执行。
- 避免每根 K 线用 `ImmediateExecutionModel` 反复微调仓位。
- 记录执行诊断。

第一阶段可以使用确定性 MarketOrder 语义，但必须封装在 AF `ExecutionModel` 内。

## 对齐流程

### 第一阶段：目标权重对齐

验收文件：

- 旧基线：`reports/lean_v1_26_backtest/调仓记录.csv`
- 旧基线：`reports/lean_v1_26_backtest/目标权重.csv`
- 新 LEAN 导出：`reports/lean_algorithm_framework_v1_26_alignment/调仓记录.csv`
- 新 LEAN 导出：`reports/lean_algorithm_framework_v1_26_alignment/目标权重.csv`

验收标准：

- 第一笔调仓时间为 `2024-10-28T01:00:00Z`。
- 第一笔信号时间为 `2024-10-28T00:00:00Z`。
- 每次调仓的目标持仓数、目标总仓位、目标净仓位与旧基线一致。
- symbol 级目标权重最大绝对差为 `0.0`，或每个差异都有明确诊断。

### 第二阶段：事件对齐

验收：

- 入场过滤事件对齐。
- short stop 事件对齐。
- cooldown 窗口对齐。
- 风险平仓后的重新进入行为对齐。

### 第三阶段：组合收益对齐

验收：

- 年度收益对齐。
- 季度收益对齐。
- 净值曲线对齐。
- 最大回撤、Sharpe、费用、资金费贡献可解释。

如果目标权重已经完全一致但 LEAN 收益仍不同，差异应归因到：

- 成交数量取整。
- 保证金模型。
- 手续费模型。
- 资金费入账时点。
- 自定义数据价格口径。

这些执行层差异不得反向修改 Alpha 或 Universe。

## 风险

- LEAN custom data 的 `Time`/`EndTime` 语义可能导致事件触发时间晚于预期。
- `History` 对 custom data 的行为可能与普通 TradeBar 不完全一致。
- `Insight` 权重和 PortfolioTarget.Percent 在 custom data 上可能受到价格、现金、保证金模型影响。
- 如果用默认 `ImmediateExecutionModel`，会产生每小时持续调仓，不符合计划调仓语义。
- 如果直接追净值，可能误把执行层差异修进信号层。

## 验收标准

本阶段完成必须同时满足：

- 主算法仍然使用 Algorithm Framework 注册模型。
- 主算法无 `SetHoldings(`、`Liquidate(` 或策略直接下单逻辑。
- 不再使用 Alpha 到 PortfolioConstruction 的 `pending_targets` 桥接目标权重。
- LEAN 版本在 `2024-10-28T01:00:00Z` 生成第一笔目标。
- 目标权重对齐报告通过。
- 运行完整 LEAN 回测并输出年度、季度报告。
- 若收益仍有差异，报告能把差异定位到执行层，而不是信号层。
