# LEAN v1.26 分层对账报告

## 结论摘要

- 第一失败层级：`无`
- 断点说明：L0 时间与数据对账调仓点 584 个，symbol-时间行数 381352，不一致 0。 AF 信号决策诊断：not_ready/候选池为空=4，not_ready/成交额窗口尚未准备好=300，ready/空=584。 L6 Algorithm Framework 对账通过，差异行数 0。 L4 过滤与风控状态/事件对账通过，差异行数 0。 L1 双边对账通过，差异行数 0。 L2 双边对账通过，差异行数 0。 L3 双边对账通过，差异行数 0。 目标权重最大绝对差异 0.0，差异数量 0。 Engine 首批成交时间 2024-10-28T00:00:00+00:00。 Engine exposure 首次非零时间 2024-10-28T16:00:00+00:00。 L8 净值会计归因样本 4436 个，最终净值差异 0.000460565851651，最大绝对净值差异 0.430157444127。
- 下一步：L0-L8 分层对账已通过；可以使用全样本 LEAN 年度/季度报告复核策略表现，剩余收益差异继续进入执行与会计口径归因。
- 本报告专门解释旧研究层 2024Q4 有收益但 LEAN Engine 2024Q4 exposure 为 0 的断点路径。

## 每层状态

| 层级 | 名称 | 状态 |
|---|---|---|
| L0 | 时间与数据 | passed |
| L1 | 候选池 | passed |
| L2 | 特征值 | passed |
| L3 | 排名与分组 | passed |
| L4 | 过滤与风控 | passed |
| L5 | 目标权重 | passed |
| L6 | Algorithm Framework | passed |
| L7 | 订单与成交 | passed |
| L8 | 持仓与PNL | passed |

## 证据文件

- `L0`：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\reports\lean_v1_26_layered_reconciliation\00_时间与数据对账.csv`
- `L1`：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\reports\lean_v1_26_layered_reconciliation\01_候选池对账.csv`
- `L2`：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\reports\lean_v1_26_layered_reconciliation\02_特征值对账.csv`
- `L3`：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\reports\lean_v1_26_layered_reconciliation\03_排名与分组对账.csv`
- `L4`：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\reports\lean_v1_26_layered_reconciliation\04_过滤与风控对账.csv`
- `L5`：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\reports\lean_v1_26_layered_reconciliation\05_目标权重对账.csv`
- `L6`：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\reports\lean_v1_26_layered_reconciliation\06_Framework对账.csv`
- `L7`：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\reports\lean_v1_26_layered_reconciliation\07_订单与成交对账.csv`
- `L8`：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\reports\lean_v1_26_layered_reconciliation\08_持仓与PNL对账.csv`

## 文件说明

- `断点摘要.csv`：第一失败层级、断点说明和下一步。
- `差异清单.csv`：跨层汇总的主要差异。
