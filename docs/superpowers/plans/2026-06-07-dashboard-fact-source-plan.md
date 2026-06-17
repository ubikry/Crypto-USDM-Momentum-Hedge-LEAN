# 页面事实数据源改造最终计划

## 最新决策

不做旧数据兼容。服务器上的旧 SQLite 数据可以直接清除，部署后由新结构重新生成。

`dashboard_datasets` 不再保留，也不再作为任何页面数据来源。页面数据只能来自真实数据流转的事实表，或者由事实表确定性计算得出。

## 目标

页面展示的数据必须对应真实的影子盘/实盘流程：

- 策略信号
- 调仓计划
- 调仓最终目标
- 调仓排除/风控事件
- 执行订单
- 成交
- 开仓/持仓/平仓事件
- 账户快照
- 实盘只读快照

页面不能再读取 CSV，也不能再读取业务 JSON 快照。

## 实施结果

- [x] 新增 `rebalance_plan_targets`，保存每次调仓计划的最终目标仓位。
- [x] 使用已有 `rebalance_exclusions` 保存每次计划的排除/风控事件。
- [x] `write_current_signal_and_plan_records()` 在写入计划时同步写入最终目标和排除项。
- [x] `export_dashboard_payload()` 的业务字段全部改为事实表导出：
  - `summary`
  - `targets`
  - `equity`
  - `stops`
  - `rebalances`
  - `rebalanceTargets`
  - `rebalanceExclusions`
  - `shadowOrders`
- [x] 删除 `dashboard_datasets` schema、写入方法和清理方法。
- [x] `SqliteDashboardStorage.write_outputs()` 不再写页面业务快照，只生成 README 和静态页面。
- [x] 当前目标仓位不做旧数据兜底；如果新事实表没有目标，页面就显示为空，让数据流问题直接暴露。
- [x] 增加测试约束新库没有 `dashboard_datasets`，并验证 dashboard payload 来自计划事实表。

## 部署要求

部署服务器时直接清除旧账本数据库，例如删除旧 `影子盘账本.sqlite3` 后重启影子盘和 dashboard 服务。

新库必须由当前代码重新初始化，避免旧表、旧 JSON 快照、旧 CSV 产物继续干扰判断。

## 验证

本地已通过：

```powershell
py -m pytest -q
```

预期结果：

- 所有测试通过。
- `/api/dashboard` 不依赖 `dashboard_datasets`。
- 当前目标仓位来自 `rebalance_plan_targets`。
- 调仓记录来自 `rebalance_plans`、`rebalance_plan_targets`、`rebalance_exclusions`、`execution_orders`。
- 执行订单来自 `execution_orders`。
- 持仓、成交、权益来自交易事实表。
