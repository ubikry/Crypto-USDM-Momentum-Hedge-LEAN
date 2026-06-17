# LEAN v1.26 分层对账实施计划

> **执行要求：** 实施本计划时必须使用 `executing-plans` 或 `subagent-driven-development` 逐项执行。所有步骤用复选框跟踪；每一层通过前，不进入依赖它的下游层。

**目标：** 把 v1.26 策略迁移到符合 LEAN Algorithm Framework 的结构中，并通过逐层对账确认它与旧研究层策略在数据、选币、动量、排名、风控、目标权重、Framework 输出、订单成交和 PNL 上的差异来源。

**架构：** 不再直接比较最终收益曲线。先把旧研究层结果作为 oracle，把 LEAN Algorithm Framework 的各层产物作为被测对象，按层生成中文对账表和断点摘要。任何收益差异必须先定位到具体层级，再决定修复范围。

**技术栈：** Python、pandas、pytest、QuantConnect LEAN、LEAN Algorithm Framework、`lean_workspace/crypto_relative_momentum_v1_26`、`lean_projects/crypto_relative_momentum_v1_26`、`reports/lean_v1_26_backtest`。

---

## 零、流程总览与验收门禁

这份计划按“先证明上游一致，再讨论下游差异”的顺序推进。每一层都必须产出可读的中文对账文件，并在 `断点摘要.csv` 中给出 `passed`、`failed` 或明确的 `diagnostic` 状态。

```mermaid
flowchart TD
    L0["L0 时间与数据"] --> L1["L1 候选池 / 选币"]
    L1 --> L2["L2 特征值"]
    L2 --> L3["L3 排名与分组"]
    L3 --> L4["L4 过滤与风控"]
    L4 --> L5["L5 目标权重"]
    L5 --> L6["L6 Algorithm Framework"]
    L6 --> L7["L7 订单与成交"]
    L7 --> L8["L8 持仓、暴露与 PNL"]
    L8 --> REPORT["年度 / 季度回测报告"]
```

| 层级 | 核对对象 | 主要产物 | 通过标准摘要 | 未通过时 |
| --- | --- | --- | --- | --- |
| L0 | 时间与数据 | `00_时间与数据对账.csv` | 同一调仓点只能看到同一批已完成 K 线；close 和 quote volume 在容差内一致 | 只修数据读取、时间戳、History/WarmUp 或窗口截取 |
| L1 | 候选池 / 选币 | `01_候选池对账.csv` | 每个调仓点候选 symbol 集合完全一致 | 只修 membership、上市/下架、稳定币排除、长期成交额候选池 |
| L2 | 特征值 | `02_特征值对账.csv` | 动量、长期成交额、过滤输入、风控输入等关键数值一致 | 只修 rolling window、shift、bar 时间口径或特征定义 |
| L3 | 排名与分组 | `03_排名与分组对账.csv` | 排序、分位、long/short/neutral 方向和入选集合一致 | 只修排序方向、NaN、同值排序和分位边界 |
| L4 | 过滤与风控 | `04_过滤与风控对账.csv` | 开仓过滤、止损、冷静期、继续持仓和退出状态一致 | 只修状态推进顺序、止损和冷静期语义 |
| L5 | 目标权重 | `05_目标权重对账.csv` | 目标权重矩阵、非零 symbol、gross/long/short/net exposure 一致 | 不讨论收益，只修目标权重生成 |
| L6 | Algorithm Framework | `06_Framework对账.csv` | Insight、PortfolioTarget、Risk target 与 L5 目标一致，主 algorithm 不直接下单 | 只修 Framework 模型职责和转换语义 |
| L7 | 订单与成交 | `07_订单与成交对账.csv` | 每个 target delta 都有订单或明确跳过原因；方向、数量、状态可解释 | 只修订单数量、方向、取整、成交模型或拒单分类 |
| L8 | 持仓、暴露与 PNL | `08_持仓与PNL对账.csv` | 持仓权重、暴露和 PNL 差异能拆解到成交、费用、资金费、杠杆或会计口径 | 只修 PNL 会计、费用、资金费、fill model 或持仓统计 |

**总门禁：**

- L0-L5 未通过前，不允许用收益曲线判断 LEAN 版本是否正确。
- L6 未通过前，不允许说“已经符合 Algorithm Framework 最佳实践”。
- L7 未通过前，L8 只能是诊断，不能宣称 PNL 对齐。
- 年度和季度报告只在 L0-L7 通过后作为策略复核依据；否则只能作为现象记录。

## 一、背景判断

这次工作的核心不是“让 LEAN 收益数字尽快接近旧版本”，而是先回答一个更基础的问题：

> 同一个 v1.26 策略，在旧研究层和 LEAN 事件驱动框架中，第一处行为差异到底出现在哪一层？

目前已知现象：

- 旧研究层 v1.26 在 2024Q4 已经有仓位和收益。
- LEAN Engine 回测中，实际 exposure 到 2025-01-06 附近才首次非零。
- 离线 AF target alignment 曾经做到目标权重最大差异为 0，但 Engine 实际持仓仍不同。
- 因此不能只看最终收益；需要逐层核对从数据到成交的完整路径。

本计划的第一原则是：**先对账，再修复；先修第一失败层，再看收益。**

## 二、范围边界

### 本计划包含

- v1.26 单版本迁移对账。
- LEAN Algorithm Framework 架构保持：Universe、Alpha、PortfolioConstruction、Risk、Execution 分层明确。
- 旧研究层 oracle 与 LEAN 产物的逐层 CSV 对账。
- 小窗口断点定位，再扩展到全样本。
- 中文报告、中文字段、中文验收结论。

### 本计划不包含

- 不迁移 `crm_live`、PostgreSQL 账本、Dashboard、Binance demo/live 执行层。
- 不同时实现 v1.25、v1.2、v1.2_stop。
- 不为了对齐收益而修改 v1.26 策略规则。
- 不把 LEAN 写成旧脚本外壳。
- 不用最终收益倒推修改信号层。
- 不在第一阶段讨论实盘接入。

## 三、目录隔离约定

LEAN 迁移和对账只允许触碰以下目录：

- `lean_workspace/crypto_relative_momentum_v1_26/`
- `lean_projects/crypto_relative_momentum_v1_26/`
- `tests/lean_workspace/`
- `tests/lean_projects/`
- `scripts/run_lean_*`
- `reports/lean_*`
- `docs/superpowers/plans/`
- `docs/superpowers/specs/`
- `docs/research-log.md`

禁止把 LEAN 对账逻辑写入：

- `crm_live/`
- `crm_trading/`
- `crm_hedge/`
- Dashboard API
- PostgreSQL 账本流程

如果未来确实需要让 LEAN 输出信号给当前实盘系统，也必须另起设计文档，不在本计划中顺手接入。

## 四、固定对账窗口

第一阶段使用小窗口定位问题：

- 开始：`2024-10-25T00:00:00Z`
- 结束：`2025-01-10T00:00:00Z`
- 重点调仓锚点：`2024-10-28 09:00:00 Asia/Shanghai`
- 对应 UTC 调仓时间：`2024-10-28T01:00:00Z`
- 对应信号 K 线时间：`2024-10-28T00:00:00Z`

选择这个窗口的原因：

- 旧研究层在 2024Q4 已经有仓位。
- LEAN Engine 在 2024Q4 exposure 曾经为 0。
- 小窗口能更快定位第一断点，避免每次全样本回测都只得到“收益不同”。

通过小窗口后，再扩展到：

- 2024 年度
- 2025 年度
- 2026 年截至当前数据
- 全样本 2024-2026
- 年度和季度报告

## 五、统一时间口径

所有对账内部统一使用 UTC。Asia/Shanghai 只用于解释 9:00 调仓锚点。

每次调仓和执行必须区分这些时间：

- `信号K线时间`：用于计算信号的最后一根完整 K 线时间。
- `信号生成时间`：LEAN Alpha 或旧研究层生成目标的时间。
- `调仓计划时间`：策略计划应该调仓的时间。
- `Framework目标时间`：PortfolioConstruction/Risk 输出目标的时间。
- `订单提交时间`：Execution 发出订单的时间。
- `订单成交时间`：LEAN OrderEvent 成交或拒绝的时间。

验收要求：

- `2024-10-28T01:00:00Z` 调仓只能使用 `2024-10-28T00:00:00Z` 及以前的 K 线。
- 不允许 LEAN 使用未来 K 线。
- 不允许把 K 线时间当作订单时间或执行时间。
- 所有报告必须同时给出 UTC 时间；如展示上海时间，必须明确标注。

## 六、分层流程与验收标准

### L0：时间与数据对账

**目标：** 确认旧研究层和 LEAN 在同一调仓点看到的是同一批历史数据。

**输入：**

- 旧研究层使用的 close、quote volume、funding、membership。
- LEAN custom data 中逐 symbol 的小时 K 线。
- 调仓时间表。

**输出：**

- `reports/lean_v1_26_layered_reconciliation/00_时间与数据对账.csv`

**核心字段：**

- `调仓执行时间`
- `信号K线时间`
- `symbol`
- `旧版最后K线时间`
- `LEAN最后K线时间`
- `旧版可用K线数`
- `LEAN可用K线数`
- `旧版close`
- `LEAN close`
- `旧版quote_volume`
- `LEAN quote_volume`
- `差异类型`
- `是否一致`

**通过标准：**

- 每个重点调仓点的 `信号K线时间` 完全一致。
- 每个 symbol 的最后可见 K 线时间完全一致。
- close、quote_volume 的最大绝对差异小于等于 `1e-10`。
- LEAN 没有使用调仓时间之后的 K 线。
- 旧版有数据而 LEAN 缺数据时，必须在差异类型中明确记录。

**失败处理：**

- 停止进入 L1。
- 只修数据读取、custom data 时间、History/WarmUp 或窗口截取。
- 修复后重新跑 L0。

### L1：候选池 / 选币对账

**目标：** 确认每个调仓点参与横截面计算的 symbol 集合一致。

**输入：**

- L0 通过后的可见市场数据。
- v1.26 候选池规则。
- membership、长期成交额候选池、稳定币排除、资产排除、黑名单。

**输出：**

- `reports/lean_v1_26_layered_reconciliation/01_候选池对账.csv`

**核心字段：**

- `调仓执行时间`
- `symbol`
- `旧版是否候选`
- `LEAN是否候选`
- `旧版候选原因`
- `LEAN候选原因`
- `旧版排除原因`
- `LEAN排除原因`
- `是否一致`

**通过标准：**

- 每个调仓点候选 symbol 集合完全一致。
- `旧版独有symbol数 = 0`。
- `LEAN独有symbol数 = 0`。
- 排除原因可以文字不同，但语义必须能映射，并写入 README。

**失败处理：**

- 停止进入 L2。
- 优先检查 membership、上市时间、缺 K 线、稳定币排除、长期成交额窗口和候选池阈值。
- 不允许通过改动动量、排名或权重来掩盖 L1 差异。

### L2：特征值对账

**目标：** 确认所有参与选币、排名、过滤、风控的输入特征值一致。

**输入：**

- L1 通过后的候选 symbol。
- v1.26 中参与信号和风控的特征定义。

**输出：**

- `reports/lean_v1_26_layered_reconciliation/02_特征值对账.csv`

**至少覆盖：**

- 300 天滚动日均 quote volume。
- 14 天动量。
- 24 小时波动 / 极端波动过滤输入。
- 空头止损入场价或持仓成本。
- 冷静期状态输入。
- funding 输入，如果它参与净值或过滤。

**核心字段：**

- `调仓执行时间`
- `symbol`
- `特征名称`
- `旧版特征值`
- `LEAN特征值`
- `绝对差异`
- `相对差异`
- `是否一致`

**通过标准：**

- 关键数值特征最大绝对差异小于等于 `1e-10`。
- 排名用特征不能出现单边 NaN。
- 如果历史窗口不足导致 NaN，旧版和 LEAN 必须同时 NaN，并且排除原因一致。

**失败处理：**

- 停止进入 L3。
- 优先检查 rolling window 长度、bar open/end 时间、是否多 shift 或少 shift 一小时、是否用错 UTC/上海时间。

### L3：排名与分组对账

**目标：** 确认横截面排序、分位、long bucket、short bucket 完全一致。

**输入：**

- L2 通过后的特征值。
- v1.26 的 P40 多头、P10-P30 空头规则。

**输出：**

- `reports/lean_v1_26_layered_reconciliation/03_排名与分组对账.csv`

**核心字段：**

- `调仓执行时间`
- `symbol`
- `旧版动量值`
- `LEAN动量值`
- `旧版排名`
- `LEAN排名`
- `旧版分位`
- `LEAN分位`
- `旧版方向`
- `LEAN方向`
- `是否一致`

**通过标准：**

- 每个调仓点所有候选 symbol 的排序顺序一致。
- long、short、neutral 方向完全一致。
- tie-break 规则明确且一致。
- long 候选集合和 short 候选集合完全一致。

**失败处理：**

- 停止进入 L4。
- 优先检查排序方向、NaN 处理、同值排序、分位边界是否包含端点。

### L4：过滤与风控对账

**目标：** 确认开仓过滤、止损、冷静期、继续持仓、强制退出等组合级状态一致。

**输入：**

- L3 通过后的 long/short 候选。
- 当前持仓状态。
- v1.26 仅空头 20% 固定止损和 1 天冷静期规则。

**输出：**

- `reports/lean_v1_26_layered_reconciliation/04_过滤与风控对账.csv`

**核心字段：**

- `调仓执行时间`
- `symbol`
- `方向`
- `旧版原始目标状态`
- `LEAN原始目标状态`
- `旧版过滤后状态`
- `LEAN过滤后状态`
- `旧版过滤原因`
- `LEAN过滤原因`
- `旧版止损状态`
- `LEAN止损状态`
- `旧版冷静期结束时间`
- `LEAN冷静期结束时间`
- `是否一致`

**通过标准：**

- 每个 symbol 的过滤后状态一致。
- 止损触发 symbol、方向、触发时间、冷静期结束时间一致。
- “继续持仓”和“新开仓”的判定一致。
- 所有不一致必须归类为数据差异、状态初始化差异、时间口径差异或 oracle 问题。

**失败处理：**

- 停止进入 L5。
- 优先检查状态推进顺序：小时 bar 更新、风险扫描、调仓信号生成、风险目标输出之间的先后关系。

### L5：目标权重对账

**目标：** 确认旧版和 LEAN 在组合层给出的最终目标权重一致。

**输入：**

- L4 通过后的过滤 / 风控结果。
- v1.26 等权或 profile 中定义的权重构建规则。

**输出：**

- `reports/lean_v1_26_layered_reconciliation/05_目标权重对账.csv`

**核心字段：**

- `调仓执行时间`
- `信号K线时间`
- `symbol`
- `旧版目标权重`
- `LEAN目标权重`
- `绝对差异`
- `方向`
- `是否一致`

**通过标准：**

- 每个调仓点目标权重矩阵最大绝对差异小于等于 `1e-12`。
- 非零目标 symbol 集合完全一致。
- gross、long、short、net exposure 差异小于等于 `1e-12`。
- 小窗口和全样本 target alignment 都能复现同样结论。

**失败处理：**

- 停止进入 L6。
- 目标权重不一致时，不讨论 Engine 收益。

### L6：LEAN Algorithm Framework 对账

**目标：** 确认 LEAN Framework 内部的 Insight、PortfolioTarget、Risk target 与 L5 目标权重一致。

**输入：**

- L5 目标权重。
- `AlphaModel` 输出的 insights。
- `PortfolioConstructionModel` 输出的 targets。
- `RiskManagementModel` 输出的风险修正 targets。

**输出：**

- `reports/lean_v1_26_layered_reconciliation/06_Framework对账.csv`

**核心字段：**

- `调仓执行时间`
- `symbol`
- `目标权重`
- `Insight方向`
- `Insight权重`
- `PortfolioTarget数量`
- `PortfolioTarget估算权重`
- `Risk是否修改`
- `Risk修改原因`
- `是否一致`

**通过标准：**

- 每个非零目标权重都有对应 Insight。
- Insight 方向与目标权重符号一致。
- Insight weight 与目标权重绝对值语义一致。
- PortfolioConstruction 不重新计算候选池、动量、排名或止损。
- RiskModel 只在 L4 已记录的止损 / 冷静期场景中修改目标。
- 主 algorithm 不直接调用 `SetHoldings`、`Liquidate` 或策略下单逻辑。

**失败处理：**

- 停止进入 L7。
- 优先检查 Insight 权重语义、PortfolioTarget 百分比转换、RiskModel 时序。
- 不允许增加 Alpha 到 PortfolioConstruction 的 mutable `pending_targets` 桥接来绕过 AF 职责。

### L7：订单与成交对账

**目标：** 确认 LEAN 从目标持仓走到订单和成交时，没有无法解释的跳单、方向错误、数量语义错误或拒单。

**输入：**

- L6 通过后的 PortfolioTarget。
- ExecutionModel 输出。
- LEAN `order-events.json`。
- LEAN algorithm log。

**输出：**

- `reports/lean_v1_26_layered_reconciliation/07_订单与成交对账.csv`

**核心字段：**

- `调仓执行时间`
- `symbol`
- `当前持仓数量`
- `目标持仓数量`
- `应下单数量`
- `实际订单数量`
- `订单方向`
- `订单状态`
- `成交数量`
- `成交价格`
- `跳过原因`
- `拒绝原因`
- `是否可解释`

**通过标准：**

- 所有非零 target delta 都产生订单，或者有明确跳过原因。
- 不出现数量放大几个数量级的情况。
- 不出现目标为多但订单方向为卖、目标为空但订单方向为买的未解释情况。
- submitted、filled、rejected、canceled 全部可统计。
- 最小订单、整数数量、保证金、杠杆导致的差异可以接受，但必须逐订单分类。

**失败处理：**

- 停止进入 L8 的通过判定，只允许生成诊断。
- 优先检查 `PortfolioTarget.Quantity` 语义、合约价格、security leverage、订单排序、先减仓后加仓。

### L8：持仓、暴露与 PNL 对账

**目标：** 确认成交后实际持仓权重、组合暴露和净值变化与旧研究层会计口径之间的差异来源。

**输入：**

- LEAN holdings、exposure、equity chart。
- LEAN order events。
- 旧研究层净值曲线和目标权重。

**输出：**

- `reports/lean_v1_26_layered_reconciliation/08_持仓与PNL对账.csv`

**核心字段：**

- `时间`
- `symbol`
- `旧版目标权重`
- `LEAN实际持仓权重`
- `权重差异`
- `旧版小时收益`
- `LEAN小时收益`
- `手续费差异`
- `资金费差异`
- `保证金或杠杆影响`
- `PNL差异分类`

**通过标准：**

- 第一批应建仓调仓点之后，LEAN exposure 不应继续为 0。
- 每个调仓点后实际 long、short、gross、net exposure 与目标 exposure 的差异在可解释范围内。
- 小时级 PNL 差异能分解到权重、成交价格、手续费、资金费、保证金 / 杠杆、最小订单 / 整数数量。
- 在 L7 未通过前，本层只能作为诊断，不允许宣称 PNL 已对齐。

**失败处理：**

- 写出最大差异时间、最大差异 symbol、差异分类。
- 再决定是否需要补手续费、资金费、合约规则或 fill model。

## 七、执行步骤

### Task 1：补齐旧研究层 oracle 诊断

**文件：**

- 修改：`lean_projects/crypto_relative_momentum_v1_26/signal_model.py`
- 修改：`scripts/run_lean_af_target_alignment.py`
- 测试：`tests/lean_projects/test_lean_v1_26_backtest_parity.py`

**步骤：**

- [ ] 写测试：旧研究层能输出 L1 候选池、L2 特征值、L3 排名与分组。
- [ ] 运行测试，确认新增测试先失败。
- [ ] 实现只读诊断导出，不改变旧研究层目标权重。
- [ ] 运行测试，确认通过。
- [ ] 输出 `期望候选池.csv`、`期望特征值.csv`、`期望排名与分组.csv`。

**验收：**

- 旧研究层目标权重文件不变。
- 新增诊断文件只增加可观察性，不改变策略结果。
- 三个诊断文件字段为中文。

### Task 2：补齐 LEAN AF 侧 L1-L3 诊断

**文件：**

- 修改：`lean_workspace/crypto_relative_momentum_v1_26/alpha_model.py`
- 修改：`lean_workspace/crypto_relative_momentum_v1_26/af_target_alignment.py`
- 测试：`tests/lean_workspace/test_v1_26_af_target_alignment.py`

**步骤：**

- [ ] 写测试：AlphaModel 在生成 insights 时同步记录候选池、特征值、排名。
- [ ] 运行测试，确认新增测试先失败。
- [ ] 实现只读诊断字段。
- [ ] 导出 `AF候选池.csv`、`AF特征值.csv`、`AF排名与分组.csv`。
- [ ] 确认 target alignment 的最大目标权重差异仍为 0。

**验收：**

- 诊断不会改变 Insight、PortfolioTarget 或 Risk 输出。
- `AF候选池.csv` 与目标权重文件使用同一调仓时间口径。
- 全样本 target alignment 仍通过。

### Task 3：实现 L1-L3 双边对账

**文件：**

- 修改：`lean_workspace/crypto_relative_momentum_v1_26/artifact_reconciliation.py`
- 修改：`scripts/run_lean_v1_26_layered_reconciliation.py`
- 测试：`tests/lean_workspace/test_v1_26_layered_reconciliation_report.py`

**步骤：**

- [ ] 写测试：当旧版与 AF 候选池不同，L1 标记 failed，并写出差异 symbol。
- [ ] 写测试：当特征值超过容差，L2 标记 failed，并写出绝对差异。
- [ ] 写测试：当排名或方向不同，L3 标记 failed。
- [ ] 实现三层 CSV 对账。
- [ ] 运行测试，确认通过。

**验收：**

- 如果两侧文件都存在，L1-L3 不能再标记为 `diagnostic`，必须是 `passed` 或 `failed`。
- 第一失败层写入 `断点摘要.csv`。
- `README.md` 用一句话说明第一断点。

### Task 4：重跑小窗口分层对账

**文件：**

- 输出：`reports/lean_v1_26_layered_reconciliation/`
- 更新：`docs/research-log.md`

**步骤：**

- [ ] 运行 AF target alignment。
- [ ] 运行 layered reconciliation。
- [ ] 查看 `README.md`、`断点摘要.csv`、`差异清单.csv`。
- [ ] 把结论写入 `docs/research-log.md`。

**验收：**

- L0 必须为 `passed`。
- L1-L3 必须明确为 `passed` 或 `failed`。
- L5 如仍为 `passed`，说明目标权重离线对齐继续成立。
- 如果 L1-L3 任一失败，不进入修复 L4-L8。

### Task 5：按第一失败层修复

**文件：**

- 只修改第一失败层对应文件。
- 测试文件必须新增或更新。

**步骤：**

- [ ] 读取 `断点摘要.csv`。
- [ ] 锁定第一失败层。
- [ ] 为该层写一个最小失败测试。
- [ ] 只修该层。
- [ ] 重跑该层测试和分层对账。

**验收：**

- 第一失败层向下游推进，或者 L0-L5 全部通过。
- 不允许一次性修改多个层级后再猜收益。
- 修复说明写入 `docs/research-log.md`。

### Task 6：补齐 L4-L8 的可判定对账

**文件：**

- 修改：`lean_workspace/crypto_relative_momentum_v1_26/risk_model.py`
- 修改：`lean_workspace/crypto_relative_momentum_v1_26/portfolio_model.py`
- 修改：`lean_workspace/crypto_relative_momentum_v1_26/execution_model.py`
- 修改：`lean_workspace/crypto_relative_momentum_v1_26/artifact_reconciliation.py`
- 测试：`tests/lean_workspace/`

**步骤：**

- [ ] L4 增加风控状态对账。
- [ ] L6 增加 Insight、PortfolioTarget、Risk target 对账。
- [ ] L7 增加订单事件对账。
- [ ] L8 增加持仓、暴露、PNL 诊断。
- [ ] 每层都先写失败测试，再实现。

**验收：**

- L4-L8 均能输出 `passed`、`failed` 或明确 `diagnostic`。
- L7 未通过前，L8 不能宣称通过。
- 所有订单跳过、拒绝、数量为 0 都必须有原因。

### Task 7：全样本回测报告

**文件：**

- 输出：`reports/lean_v1_26_backtest_report/`
- 更新：`docs/research-log.md`

**步骤：**

- [ ] 运行完整 LEAN 回测。
- [ ] 生成年度收益表。
- [ ] 生成季度收益表。
- [ ] 生成净值、回撤、暴露、订单状态摘要。
- [ ] 与旧研究层同口径报告对比。

**验收：**

- 只有在 L0-L7 通过后，才把年度 / 季度收益作为策略复核依据。
- 如果收益仍不同，必须能归因到 L8 的具体会计或成交差异。
- 报告必须明确说明：差异来自信号层、Framework 层、订单层还是 PNL 会计层。

## 八、通过定义

### 最低通过标准

- L0 通过。
- L1-L3 有双边对账，并明确 passed 或 failed。
- L5 target alignment 仍可复现最大差异为 0，或明确写出失败原因。
- `README.md`、`断点摘要.csv`、`差异清单.csv` 都能解释第一断点。
- 新增测试通过。

### 阶段性完成标准

- 小窗口 L0-L6 全部通过。
- L7-L8 至少能生成可读诊断。
- 能解释为什么旧研究层 2024Q4 有仓位，而 LEAN Engine 2024Q4 exposure 曾为 0。

### 理想完成标准

- 小窗口 L0-L8 全部通过。
- 全样本 L0-L7 全部通过。
- 年度和季度收益差异能归因到明确的成交、费用、资金费、保证金或取整差异。
- LEAN v1.26 可以作为后续研究基准版本。

## 九、失败时的工作纪律

- L0 失败，只修数据和时间。
- L1 失败，只修候选池。
- L2 失败，只修特征计算。
- L3 失败，只修排序、分位和分组。
- L4 失败，只修过滤和风控状态。
- L5 失败，只修目标权重生成。
- L6 失败，只修 Framework 模型职责和转换语义。
- L7 失败，只修订单生成、数量、方向、成交模型。
- L8 失败，只修持仓、暴露、费用、资金费、PNL 会计。

任何层级失败时，都不要跳去调收益、改参数或重写下游模块。

## 十、最终汇报格式

每次阶段性执行完成后，只汇报四件事：

- 第一失败层在哪里。
- 证据文件是哪几个。
- 差异属于数据、策略、Framework、订单还是会计。
- 下一步只应该修哪一个文件或哪一个模型。

不要用“收益差异可能来自执行层”这类模糊表述作为结论。
