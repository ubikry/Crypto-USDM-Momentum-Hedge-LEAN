# 实盘影子盘与策略研发拆分设计

## 背景

当前系统从回测研发代码演进而来，`crm_live` 已经承担影子盘、页面和数据库职责，但仍直接复用 `crm_hedge` 中的回测权重、权益曲线和风险控制逻辑。这导致运行时概念混乱：页面显示“触发止损”，但执行记录来自权重变化；影子盘收益来自回测式权益曲线，而不是订单、成交和持仓流水。

这次重构的目标是将“策略研发”和“实盘/影子盘运行时”彻底分开。研发可以继续使用权重和回测模型，运行时必须以真实交易账本为准。

## 核心原则

1. 策略研发是研发，实盘影子盘是交易运行时，两者不共享运行状态。
2. 权重只属于策略信号和调仓计划，不代表订单、成交或真实持仓。
3. 实盘和影子盘共用同一套执行逻辑；唯一差异是是否真正提交交易所订单。
4. 页面数据全部来自数据库账本，不再从 CSV 或回测权益曲线拼装。
5. 所有数据库增删改都必须记录创建时间、更新时间，并保留关键业务发生时间。

## 包边界

### `crm_hedge`

策略研发区。保留回测、实验、参数搜索、研究报告、历史归因。

允许使用：
- 历史权重矩阵
- 回测权益曲线
- 实验性止损/止盈模型
- CSV/报告输出

禁止承担：
- 实盘账户状态
- 影子盘账户状态
- 真实订单执行
- 交易账本
- 页面运行时数据源

### `crm_strategy`

生产信号库。它是研发成果进入运行时的唯一出口。

输入：
- K 线
- 成交额
- 资金费
- 市值/流动性数据
- 策略配置

输出：
- `SignalSnapshot`：某个信号生成时间的策略快照
- `TargetPortfolio`：目标多空、目标权重、目标名义仓位比例
- `SignalExclusion`：候选币被排除的原因

禁止承担：
- 下单
- 成交
- 持仓
- 账户权益
- 止损执行
- 交易所订单状态

`crm_strategy` 可以从 `crm_hedge` 迁移经过确认的生产策略算法，但迁移后运行时只依赖 `crm_strategy`，不依赖 `crm_hedge`。

### `crm_trading`

交易运行时。可以新建为 `crm_trading`，也可以将现有 `crm_live` 清理后作为运行时包继续使用。推荐最终包名为 `crm_trading`，`crm_live` 只作为兼容入口逐步下线。

负责：
- 每小时生成并保存策略信号
- 按配置频率生成调仓计划
- 将目标仓位翻译成订单意图
- 执行影子订单或真实订单
- 维护订单、成交、持仓、账户快照
- 每 60 秒扫描止盈止损
- 写入数据库账本
- 为页面 API 提供数据

禁止依赖：
- `crm_hedge` 的回测权益曲线
- `crm_hedge` 的实验性风控回测
- CSV 报告作为页面数据源

### `crm_core`

共享基础层。

负责：
- 时间和时区工具
- 交易所合约规则
- 精度、最小下单量、最小名义金额
- 通用数据模型
- 通用配置解析
- 交易所接口抽象

允许被 `crm_hedge`、`crm_strategy`、`crm_trading` 依赖。

## 运行时数据流

### 信号流

1. 行情数据更新。
2. 每小时生成一次策略信号。
3. 信号写入数据库，记录：
   - 策略 ID
   - 信号生成时间
   - 使用的 K 线时间区间
   - 目标组合
   - 候选币排除原因

### 调仓流

1. 调仓计划层按策略配置判断是否需要调仓。
2. 调仓计划层选择需要使用的信号快照。
3. 根据当前持仓和目标组合生成订单意图。
4. 调仓计划写入数据库，记录：
   - 计划生成时间
   - 使用的信号 ID
   - 计划执行时间
   - 计划订单
   - 新开仓、平仓、调仓数量

### 执行流

1. 执行层读取待执行订单。
2. 按交易所规则修正数量、价格和名义金额。
3. 影子模式：不提交真实订单，按当前价格默认成交。
4. 实盘模式：提交真实交易所订单。
5. 写入订单和成交。
6. 更新持仓、资金、手续费和实现盈亏。

### 风控流

1. 每个账户按配置周期扫描价格，默认 60 秒。
2. 对所有当前持仓计算止损、止盈和其他风险规则。
3. 命中规则时立即生成 `reduceOnly` 平仓订单。
4. 风控订单绕过调仓频率限制。
5. 成交后更新持仓和实现盈亏。
6. 写入风控事件和订单执行记录。

## 数据库账本模型

### `accounts`

账户配置和状态。

关键字段：
- `account_id`
- `mode`：`shadow` 或 `live`
- `exchange`
- `created_at`
- `updated_at`

### `strategy_instances`

运行中的策略实例。四个模拟盘通过实例 ID 隔离，每个实例可以配置独立账户和 API key。

关键字段：
- `strategy_id`
- `account_id`
- `strategy_version`
- `config_json`
- `enabled`
- `created_at`
- `updated_at`

### `signal_snapshots`

策略信号快照。

关键字段：
- `signal_id`
- `strategy_id`
- `generated_at`
- `kline_start_at`
- `kline_end_at`
- `created_at`
- `updated_at`

### `signal_targets`

信号目标仓位。

关键字段：
- `signal_id`
- `symbol`
- `side`
- `target_weight`
- `rank`
- `reason`
- `created_at`
- `updated_at`

### `signal_exclusions`

候选币排除和风控原因。

关键字段：
- `signal_id`
- `symbol`
- `side`
- `event_type`
- `reason`
- `created_at`
- `updated_at`

### `rebalance_plans`

调仓计划。

关键字段：
- `plan_id`
- `strategy_id`
- `signal_id`
- `planned_at`
- `execute_after`
- `status`
- `created_at`
- `updated_at`

### `orders`

订单请求。影子订单和真实订单都写这里。

关键字段：
- `order_id`
- `strategy_id`
- `account_id`
- `plan_id`
- `symbol`
- `side`：`buy` 或 `sell`
- `position_action`：`open`、`increase`、`reduce`、`close`
- `order_type`
- `reduce_only`
- `requested_qty`
- `requested_price`
- `status`
- `reason`：`rebalance`、`stop_loss`、`take_profit`、`manual`、`risk`
- `created_at`
- `updated_at`

### `order_fills`

成交记录。影子盘默认成交也必须写一条成交。

关键字段：
- `fill_id`
- `order_id`
- `exchange_order_id`
- `filled_at`
- `filled_qty`
- `filled_price`
- `fee`
- `fee_asset`
- `created_at`
- `updated_at`

### `positions`

当前持仓状态。

关键字段：
- `position_id`
- `strategy_id`
- `account_id`
- `symbol`
- `side`
- `status`：`open` 或 `closed`
- `quantity`
- `entry_price`
- `mark_price`
- `notional`
- `unrealized_pnl`
- `realized_pnl`
- `opened_at`
- `closed_at`
- `created_at`
- `updated_at`

### `position_events`

持仓事件流水。

关键字段：
- `event_id`
- `position_id`
- `order_id`
- `event_type`：`open`、`increase`、`reduce`、`close`、`stop_loss`、`take_profit`
- `event_at`
- `price`
- `quantity`
- `realized_pnl_delta`
- `reason`
- `created_at`
- `updated_at`

### `account_snapshots`

账户权益快照。

关键字段：
- `snapshot_id`
- `account_id`
- `strategy_id`
- `snapshot_at`
- `equity`
- `cash`
- `margin`
- `unrealized_pnl`
- `realized_pnl`
- `created_at`
- `updated_at`

## 页面展示原则

页面只读数据库。

核心视图：
- 策略实例总览
- 当前持仓
- 信号快照
- 调仓计划
- 订单记录
- 成交记录
- 持仓事件
- 风控事件
- 账户权益
- 数据健康

所有时间显示为 UTC+8，同时保留原始 UTC 字段用于排查。

## 迁移策略

### 第一步：建立边界

新增 `crm_core`、`crm_strategy`、`crm_trading` 包。先不删除旧代码。

### 第二步：迁移生产信号

把当前四个策略需要的生产信号算法从 `crm_hedge` 提取到 `crm_strategy`。迁移后 `crm_trading` 不再 import `crm_hedge`。

### 第三步：建立真实交易账本

新增订单、成交、持仓、持仓事件和账户快照模型。影子盘先使用默认成交执行器。

### 第四步：替换页面数据源

页面 API 只读取新账本表，不读 CSV，不读回测权益曲线。

### 第五步：止损闭环

实现 60 秒价格扫描。触发止损时创建 `reduceOnly` 平仓订单，成交后更新持仓和实现盈亏。

### 第六步：下线旧运行时路径

删除或隔离 `crm_live` 中依赖回测权益曲线、实验止损和 CSV 报告的路径。`crm_hedge` 只保留研发用途。

## 验收标准

1. `crm_trading` 或新的运行时包不能 import `crm_hedge`。
2. 影子盘页面的权益来自订单、成交和持仓账本。
3. 止损触发后必须出现：
   - 风控事件
   - 平仓订单
   - 成交记录
   - 持仓事件
   - realized PnL 更新
4. v1.2 带止损和不带止损的收益可以自然分叉。
5. 四个策略实例通过 ID 隔离，支持不同账户配置。
6. 页面所有业务数据来自 SQLite 数据库。
7. 所有数据库写入都有业务时间、`created_at`、`updated_at`。

## 非目标

本次拆分不重新优化策略参数，不修改回测研究逻辑，不追求一次性删除所有历史研究脚本。研发区可以继续保留 CSV 报告能力，但运行时和页面不再依赖这些文件。
