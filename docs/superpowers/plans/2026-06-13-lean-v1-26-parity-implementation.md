# LEAN v1.26 对齐回测实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**目标：** 在独立目录中实现一个 clean-room LEAN `v1_26` 对齐回测骨架和可测试策略组件。

**2026-06-13 状态更新：** 初始骨架计划已完成，并已追加完成完整 v1.26 回测 runner 与冻结数据 loader。当前实现已经通过合成数据和真实数据对照，`signal_weights`、`weights`、`equity_curve` 对当前 `v1_26` 的最大绝对差异均为 `0.0`。后续计划应从 LEAN native backtest CLI、LEAN brokerage/fill/slippage/margin model，以及是否接入实盘信号边界继续，而不是停留在本骨架计划。

**架构：** 新代码全部放在 `lean_projects/crypto_relative_momentum_v1_26/`，不 import `crm_live` 或 `crm_hedge`。策略核心拆成 profile、候选池、动量、入场过滤、止损、目标权重和引擎组件；LEAN `main.py` 只作为入口和后续接入点。

**技术栈：** Python 3.10+、pandas、pytest、QuantConnect LEAN Python Algorithm 入口骨架。

---

### Task 1: 建立隔离目录和核心测试

**Files:**
- Create: `lean_projects/__init__.py`
- Create: `lean_projects/crypto_relative_momentum_v1_26/__init__.py`
- Create: `tests/lean_projects/test_lean_v1_26_components.py`

- [ ] **Step 1: 写失败测试**

新增测试覆盖：

```python
def test_v1_26_profile_freezes_core_parameters():
    profile = get_strategy_profile("v1_26")
    assert profile.profile_id == "v1_26"
    assert profile.long_count == 8
    assert profile.short_count == 8
    assert profile.long_gross == 0.5
    assert profile.short_gross == 0.5
    assert profile.candidate_selector_id == "split_liquidity"
    assert profile.stop_model_id == "short_fixed_20pct_1d"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/lean_projects/test_lean_v1_26_components.py -q`

Expected: FAIL，原因是 `lean_projects.crypto_relative_momentum_v1_26` 模块尚不存在。

### Task 2: 实现 profile 和时间模型

**Files:**
- Create: `lean_projects/crypto_relative_momentum_v1_26/profile.py`
- Create: `lean_projects/crypto_relative_momentum_v1_26/time_model.py`
- Modify: `tests/lean_projects/test_lean_v1_26_components.py`

- [ ] **Step 1: 添加时间模型失败测试**

测试 Asia/Shanghai 09:00 调仓和前一小时信号：

```python
def test_signal_time_uses_previous_completed_hour_from_shanghai_anchor():
    scheduled = pd.Timestamp("2026-06-13 09:00:00", tz="Asia/Shanghai")
    assert normalize_utc(scheduled) == pd.Timestamp("2026-06-13 01:00:00", tz="UTC")
    assert signal_time_for_rebalance(scheduled) == pd.Timestamp("2026-06-13 00:00:00", tz="UTC")
```

- [ ] **Step 2: 实现最小代码**

实现 `StrategyProfile`、`get_strategy_profile`、`normalize_utc` 和 `signal_time_for_rebalance`。

- [ ] **Step 3: 运行测试确认通过**

Run: `python -m pytest tests/lean_projects/test_lean_v1_26_components.py -q`

Expected: PASS。

### Task 3: 实现候选池和动量排名

**Files:**
- Create: `lean_projects/crypto_relative_momentum_v1_26/candidates.py`
- Create: `lean_projects/crypto_relative_momentum_v1_26/momentum.py`
- Modify: `tests/lean_projects/test_lean_v1_26_components.py`

- [ ] **Step 1: 添加候选池失败测试**

测试 `SplitLiquidityUniverseSelector` 使用不晚于 `signal_time` 的最新快照，并按 side 返回 symbol。

- [ ] **Step 2: 添加动量失败测试**

测试 `MomentumRanker` 使用 14 天窗口，从 `signal_time` 可见的 close 中计算 close-to-close 动量，并按动量降序、symbol 升序稳定排名。

- [ ] **Step 3: 实现最小代码**

实现候选池快照选择、eligible 过滤、候选诊断，以及动量表输出。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/lean_projects/test_lean_v1_26_components.py -q`

Expected: PASS。

### Task 4: 实现入场过滤、止损和目标权重

**Files:**
- Create: `lean_projects/crypto_relative_momentum_v1_26/entry_filter.py`
- Create: `lean_projects/crypto_relative_momentum_v1_26/stops.py`
- Create: `lean_projects/crypto_relative_momentum_v1_26/targets.py`
- Modify: `tests/lean_projects/test_lean_v1_26_components.py`

- [ ] **Step 1: 添加入场过滤失败测试**

测试最高 5% 波动率 symbol 被阻塞，新仓位被过滤后不补位，已有目标仓位不因入场过滤被移除。

- [ ] **Step 2: 添加止损失败测试**

测试空头价格达到入场基准 120% 时触发止损，并生成 1 天冷静期。

- [ ] **Step 3: 添加目标权重失败测试**

测试通过过滤后的多头/空头分别等分 0.5，总仓位因过滤自然下降。

- [ ] **Step 4: 实现最小代码**

实现 `TrailingVolatilityEntryFilter`、`ShortFixedStopModel`、`NoStopModel` 和 `TargetBuilder`。

- [ ] **Step 5: 运行测试确认通过**

Run: `python -m pytest tests/lean_projects/test_lean_v1_26_components.py -q`

Expected: PASS。

### Task 5: 实现 v1.26 引擎、报告结构和 LEAN 入口

**Files:**
- Create: `lean_projects/crypto_relative_momentum_v1_26/engine.py`
- Create: `lean_projects/crypto_relative_momentum_v1_26/reporting.py`
- Create: `lean_projects/crypto_relative_momentum_v1_26/main.py`
- Create: `lean_projects/crypto_relative_momentum_v1_26/README.md`
- Modify: `tests/lean_projects/test_lean_v1_26_components.py`

- [ ] **Step 1: 添加引擎失败测试**

测试 `V126ParityEngine.build_signal` 可以组合候选池、动量、入场过滤和目标权重，输出目标权重、候选诊断和排除事件。

- [ ] **Step 2: 添加报告失败测试**

测试 `ParityReport.to_frames()` 输出 signal、candidate diagnostics、exclusions、stop events、rebalances、equity 六类 DataFrame。

- [ ] **Step 3: 实现最小代码**

实现引擎组合逻辑、报告容器和 LEAN `main.py` 入口骨架。`main.py` 可以在没有 LEAN runtime 的普通 pytest 环境中保持不可执行但可读，不作为单元测试依赖。

- [ ] **Step 4: 添加中文 README**

说明目录隔离、第一阶段范围、运行目标和未来如何接入冻结数据。

- [ ] **Step 5: 运行针对性测试**

Run: `python -m pytest tests/lean_projects/test_lean_v1_26_components.py -q`

Expected: PASS。

### Task 6: 验证和收尾

**Files:**
- No new files.

- [ ] **Step 1: 运行全量测试**

Run: `python -m pytest -q`

Expected: 当前基线仍为 `84 passed, 88 skipped`，并额外包含新增 LEAN 组件测试。

- [ ] **Step 2: 检查目录隔离**

Run: `rg -n "crm_live|crm_hedge" lean_projects/crypto_relative_momentum_v1_26 tests/lean_projects`

Expected: 只允许 README 或测试说明中出现“不得 import”的文字说明；生产代码不能 import 当前策略/实盘模块。

- [ ] **Step 3: 检查 git diff**

Run: `git status --short`

Expected: 只出现 `lean_projects/`、`tests/lean_projects/` 和计划文档相关改动。
