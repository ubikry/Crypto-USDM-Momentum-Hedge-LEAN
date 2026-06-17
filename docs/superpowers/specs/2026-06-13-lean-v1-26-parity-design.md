# LEAN v1.26 对齐回测设计

## 2026-06-13 实现状态

当前 `lean_projects/crypto_relative_momentum_v1_26/` 已补齐 v1.26 隔离回测主路径，包括冻结数据加载、P40/P10-P30 候选池重建、14 天动量信号、Asia/Shanghai 09:00 调仓计划、24 小时高波动入场过滤、仅空头 20% 固定止损、手续费/资金费核算和权益曲线。

已完成验证：

- 合成数据对照：`weights`、`equity_curve`、`signal_weights` 与当前 `v1_26` 逐格一致。
- 真实数据对照：区间 `2024-01-01T00:00:00Z` 到 `2026-06-06T06:00:00Z`，653 个 symbol、21294 个小时，信号权重、最终权重和权益曲线最大绝对差异均为 `0.0`；最终净值为 `3.107846084148349`，止损事件双方均为 59 次。

随后已新增 `lean_workspace/crypto_relative_momentum_v1_26/`，作为真正 LEAN Engine 驱动的 v1.26 项目入口。该目录包含 `config.json`、`QCAlgorithm` 入口、自定义 `PythonData` K 线、事件式策略状态和冻结数据导出器；它不使用上一阶段 `lean_bridge.py` 或 `V126BacktestRunner` 作为正式回测主循环。

仍未完成的是实际运行 `lean backtest`、brokerage/fill/slippage/margin model，以及从 LEAN 回测走向实盘的账本和执行边界设计。当前 QuantConnect `lean` CLI 已安装为 `1.0.225`，但 Docker Desktop Linux engine 未运行，且 `lean init` 需要 QuantConnect user id/API token。因此本阶段验收口径从“v1.26 隔离回测语义与当前策略一致”推进为“LEAN-native 项目入口和事件式策略状态已落地并通过单元验证”，还不是“LEAN 实盘迁移完成”。

## 目标

用 clean-room 方式在 QuantConnect LEAN 中重新实现 Crypto Relative Momentum Hedge 的 `v1_26` 策略，并把它作为当前项目结果的对齐回测版本。

第一个 LEAN 里程碑不是实盘交易，而是一个可复现的回测：在相同冻结数据输入和相同核算假设下，它必须匹配当前 `v1_26` 的策略语义、信号选择、目标权重、止损事件和绩效指标。

## 非目标

- 本阶段不迁移 `crm_live` 执行层、PostgreSQL 账本、Dashboard 或 Binance demo/live 适配器。
- 不复用当前 `crm_live` 或 `crm_hedge` 中的策略实现模块。
- 暂不让 LEAN 成为实盘交易事实源。
- 第一版不实现当前并行观察的四个策略版本。
- 对齐过程中不做参数优化，也不引入新的研究规则。
- 冻结本地数据对齐稳定之前，不使用 QuantConnect 原生数据作为验收数据源。

## 核心决策

先实现 `v1_26`，但 LEAN 策略结构要围绕“命名策略档案”和小型可替换组件来设计。

第一版只要求 `v1_26` 可以运行。设计上仍然为以下版本预留清晰扩展点：

- `v1_25`：和 `v1_26` 使用相同的分侧长期成交额候选池，但没有固定止损。
- `v1_2`：使用全 crypto 候选池，没有固定止损。
- `v1_2_stop`：使用全 crypto 候选池，空头固定止损，90 天冷静期。

第一版对外选择方式应是命名档案，例如 `strategy_profile = v1_26`，而不是暴露一组松散、可随意组合的用户参数。

## v1.26 策略语义

LEAN 实现必须把以下规则视为固定策略语义，而不是实现偏好：

- 市场：Binance USD-M USDT 永续 crypto 合约。
- K 线周期：1 小时。
- 信号时钟：每根已完成小时 K 线都可以形成一个信号状态。
- 调仓时钟：每 24 小时一次，锚定 Asia/Shanghai 09:00。
- 计划调仓时间：调仓槽位时间戳。
- 信号时间：`scheduled_rebalance_time - 1 hour`。
- 动量：过去 14 天收盘价到收盘价收益率，用已完成小时收盘价计算。
- 多头候选池：等价于 300 天 quote volume P40 规则的长期成交额候选池。
- 空头候选池：等价于 300 天 quote volume P10-P30 规则的长期成交额候选池。
- 多头选择：在多头候选池内选择动量最高的 8 个标的。
- 空头选择：在空头候选池内选择动量最低的 8 个标的。
- 目标总仓位：多头侧 0.5，空头侧 0.5。
- 单标的目标权重：通过过滤后的入选标的在本侧等权。
- 入场过滤：如果某个 symbol 处于过去 24 小时波动率过滤的最高 5% 风险桶，则不新开该方向仓位。
- 补位规则：被过滤掉的 symbol 不用更低排名 symbol 替补。
- 止损规则：只有空头仓位使用固定止损。
- 空头止损阈值：空头持仓相对自身入场基准亏损 20%。
- 空头止损后冷静期：同 symbol、同 short 方向阻塞 1 天。
- 多头固定止损：无。
- 手续费：除非某次对齐运行明确指定其他冻结假设，否则单边 5 bps。
- 资金费：使用和当前对齐基线相同的数据源与计入时点。

## 架构

LEAN 项目应使用一个主 Algorithm 类和若干策略辅助组件。辅助组件是新的 LEAN 侧代码，不能 import 当前项目中的策略实现模块。

### Main Algorithm

职责：

- 加载选中的 `StrategyProfile`。
- 配置 LEAN 的日期、现金、账户币种、brokerage/security 设置和时区。
- 加载对齐所需的冻结本地数据。
- 维护 symbol 订阅和价格状态。
- 调度每日调仓槽位。
- 在计划调仓槽位使用显式 `signal_time` 调用策略引擎。
- 按对齐执行模型提交目标仓位或订单。
- 记录对齐诊断信息。

Algorithm 本身应保持轻量。策略语义应放在辅助组件中，使未来 profile 可以替换候选池选择或止损行为，而不需要复制整个 Algorithm。

### StrategyProfile

保存固定命名版本配置。第一版只暴露 `v1_26`。

为未来扩展，profile 结构应包含：

- `profile_id`
- `momentum_lookback_days`
- `rebalance_frequency_hours`
- `rebalance_timezone`
- `rebalance_anchor_hour`
- `long_count`
- `short_count`
- `long_gross`
- `short_gross`
- `candidate_selector_id`
- `entry_filter_id`
- `stop_model_id`

第一阶段只允许用户选择命名 profile。内部字段暂时不是通用优化参数。

### CandidateSelector

为给定 `signal_time` 生成分方向候选池。

第一版实现：

- `SplitLiquidityUniverseSelector`
  - 多头侧使用冻结的 300 天 quote volume P40 候选池。
  - 空头侧使用冻结的 300 天 quote volume P10-P30 候选池。

未来实现：

- `AllCryptoUniverseSelector`，用于 `v1_2` 和 `v1_2_stop`。

该组件必须输出诊断信息：分方向候选数量、选用的数据快照来源，以及因为在 `signal_time` 不合格而排除的 symbol。

### MomentumRanker

基于 `signal_time` 可见的已完成小时 close，计算 14 天动量。

它必须：

- 只使用时间戳小于或等于 `signal_time` 的数据。
- 每个 `signal_time` 生成一张共享动量排名表。
- 允许 selector 从排名高端选择多头、从排名低端选择空头。
- 在对齐报告中输出 rank 和原始 momentum 值。

### EntryFilter

在排名之后、生成最终目标权重之前应用开仓过滤。

第一版实现：

- `TrailingVolatilityEntryFilter`
  - 使用过去 24 小时波动率过滤。
  - 阻塞位于最高 5% 风险桶的 symbol 新开仓。
  - 被跳过的槽位不补位。

该过滤器必须区分：

- 仍然属于目标持仓的已有仓位。
- 被入场过滤阻塞的新仓位。
- 被当前方向冷静期阻塞的 symbol。

### StopModel

独立于计划调仓选择，评估风险退出。

第一版实现：

- `ShortFixedStopModel`
  - 方向：仅 short。
  - 阈值：相对持仓入场基准发生 20% 不利变动。对空头来说，在冻结对齐价格口径下，这意味着当前价格至少比空头入场基准高 20%。
  - 冷静期：同 symbol、同 short 方向 1 天。

未来实现：

- `NoStopModel`，用于 `v1_25` 和 `v1_2`。
- `ShortFixedStopModel`，冷静期改为 90 天，用于 `v1_2_stop`。

止损模型必须输出止损事件：symbol、方向、触发时间、入场基准、触发价格、亏损百分比和冷静期结束时间。

### TargetBuilder

把过滤后的选择结果转换为目标组合权重。

规则：

- 多头单标的目标权重固定为 `long_gross / long_count`。
- 空头单标的目标权重固定为 `-short_gross / short_count`。
- 如果过滤器移除了 symbol，剩余 symbol 不重新等分满仓位，总仓位自然下降。
- 不执行替换或补位。
- 不在最终目标集合中的 symbol 目标权重为 0，但仍受止损和清仓逻辑约束。

### ParityReporter

写出可复现的本地对齐产物，用于和当前结果比较。

必须输出：

- 信号行：`profile_id`、`signal_time_utc`、`symbol`、`side`、`rank`、`momentum`、`target_weight`。
- 候选池诊断：方向、候选数量、selector 来源、缺失或无效 symbol。
- 排除事件：`signal_time_utc`、`symbol`、`side`、`event_type`、`reason`、payload。
- 止损事件：触发时间、symbol、方向、入场基准、触发价格、冷静期结束时间。
- 调仓行：计划调仓时间、信号时间、订单或目标变化、总仓位。
- 净值行：时间戳、净值、多头总仓位、空头总仓位、净敞口、手续费、资金费。

这些输出只是研究和对齐产物，不替代 PostgreSQL 实盘账本。

## 数据设计

第一轮对齐使用冻结本地数据，不使用 QuantConnect 原生数据。

必需冻结输入：

- Binance USD-M symbol 的小时 close 数据。
- 资金费数据，频率可以是小时或当前口径所需频率，但必须使用当前项目的计入语义。
- 构建 300 天长期成交额候选池和 24 小时成交额诊断所需的 quote volume 数据。
- 候选池快照，或足以确定性重建多头和空头候选池的原始数据。
- symbol 合格性元数据，用于稳定币、商品、指数、股票、非 crypto、未激活和下架合约排除。

每次运行摘要都必须记录数据快照标识，例如 `data_snapshot_id`。

在开始 LEAN 实现前，项目必须为同一数据快照创建或指定当前系统导出的冻结 golden baseline 产物。这些产物应包括候选池、目标权重、排除事件、止损事件、资金费贡献、手续费贡献和净值行。LEAN 对齐以这些产物为准，而不是以记忆或手工复制的头部指标为准。

## 时间模型

所有内部对齐时间戳都应以 UTC 存储和比较。Asia/Shanghai 只作为调仓锚点时区。

必需时间字段：

- `bar_end_time_utc`
- `signal_time_utc`
- `scheduled_rebalance_time_utc`
- `algorithm_time_utc`
- `order_event_time_utc`
- `stop_trigger_time_utc`

对 `v1_26`，计划调仓槽位是 Asia/Shanghai 每 24 小时一次的 09:00。该槽位使用的信号，是结束时间早一小时的已完成小时 K 线。

LEAN 实现不能用“最新可用信号”替代计划槽位对应的固定信号。如果 `signal_time` 数据不可用，运行应输出明确的 missing-signal 诊断。

## 执行和核算对齐

第一阶段对齐应优先使用确定性核算，而不是复杂实盘真实感。

初始模型：

- 在计划槽位调仓。
- 使用和当前对齐基线相同的有效价格口径。
- 对成交名义金额收取单边 5 bps 手续费。
- 使用冻结资金费数据，并按当前项目的资金费计入语义入账。
- 跟踪换手率、总敞口和净敞口。

在信号和目标权重对齐稳定后，可以把更 LEAN-native 的 brokerage、fill、slippage 和 margin model 作为第二层比较引入。这些真实感升级必须和确定性对齐运行分别度量，不能混入第一阶段对齐目标。

## 验证计划

验证必须分层进行，方便定位差异来源。

1. 候选池对齐
   - 按 `signal_time` 比较多头和空头候选池。
   - 候选数量和 symbol 集合必须匹配当前冻结基线。

2. 动量对齐
   - 比较原始 14 天动量值和排名。
   - 排名并列处理必须确定且有文档说明。

3. 信号对齐
   - 比较入选多头/空头 symbol 和目标权重。
   - 差异必须带原因行。

4. 入场过滤对齐
   - 比较高波动排除事件和不补位后的目标仓位。

5. 止损对齐
   - 比较空头止损事件和冷静期窗口。

6. 组合对齐
   - 比较每日目标权重、换手率、手续费、资金费、净值曲线、最大回撤和夏普。

不能因为头部收益指标接近就称实现完成。必须先通过 symbol 级信号和止损对齐，组合绩效对齐才可信。

## 扩展路径

`v1_26` 对齐通过后：

1. 增加 `v1_25`：复用 `SplitLiquidityUniverseSelector`，并把止损模型替换为 `NoStopModel`。
2. 增加 `v1_2`：实现 `AllCryptoUniverseSelector`，并使用 `NoStopModel`。
3. 增加 `v1_2_stop`：复用 `AllCryptoUniverseSelector`，并设置 `ShortFixedStopModel(20%, 90d)`。
4. 增加批量 runner，让 profile 逐个运行并汇总比较对齐报告。

第一版 LEAN Algorithm 不应试图在一个回测账户里同时交易所有 profile。多 profile 对比属于 runner/reporting 层。

## 风险和缓解

- 风险：LEAN time events、bar timestamp 和本地数据 timestamp 不一致。
  - 缓解：显式记录所有关键时间戳，并把 signal time 作为一等字段。

- 风险：clean-room 重写意外改变策略语义。
  - 缓解：使用当前系统冻结输出作为 golden parity files。

- 风险：候选池重建和当前代码不同。
  - 缓解：先比较候选池，再计算收益。

- 风险：资金费计入时点差异隐藏在净值曲线差异里。
  - 缓解：单独报告资金费贡献。

- 风险：LEAN-native brokerage 真实感过早引入噪音。
  - 缓解：先使用确定性对齐核算，再把真实感作为单独层加入。

## 验收标准

第一阶段在以下条件满足时验收：

- LEAN 项目可以在冻结本地数据快照上运行 `strategy_profile = v1_26`。
- 运行会导出全部必需对齐产物。
- 候选池、入选 symbol、目标权重、排除事件和止损事件匹配当前 `v1_26` 基线，或每个差异都有明确解释。
- 在 symbol 级对齐通过后，组合级指标在文档化容忍误差内匹配。
- 运行 LEAN 回测不依赖当前实盘 runtime 组件。
- 当前实盘账本和 Dashboard 行为不发生变化。

## 本阶段之后再讨论的范围

- LEAN live trading。
- 把 LEAN 信号写入 PostgreSQL。
- 替换 `crm_live` 订单计划或执行层。
- Dashboard 集成。
- 从 LEAN 向 Binance demo/live 提交订单。
- 参数搜索和优化。
- 新策略研究变体。
