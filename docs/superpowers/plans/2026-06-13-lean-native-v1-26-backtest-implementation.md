# LEAN Native v1.26 Backtest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**目标：** 新增一个真正由 LEAN `QCAlgorithm` 生命周期驱动的 v1.26 回测项目，避免继续用 pandas batch runner 作为正式回测入口。

**架构：** 新项目放在 `lean_workspace/crypto_relative_momentum_v1_26/`，包含 LEAN `config.json`、`main.py`、自定义数据类、事件式策略状态和冻结数据导出器。已有 `lean_projects/crypto_relative_momentum_v1_26/` 只保留为 parity 对照，不作为 LEAN-native 回测入口。

**技术栈：** QuantConnect LEAN Python Algorithm、`PythonData` 自定义数据、`Schedule.On` 计划调仓、pytest、本地冻结数据 CSV。

**2026-06-13 状态更新：** 已完成 LEAN-native 项目骨架、自定义数据、事件式策略状态、Algorithm 生命周期接线、目标权重对齐工具和中文文档。完整区间 `2024-01-01T00:00:00Z` 到 `2026-06-06T06:00:00Z` 的 LEAN-native 目标权重已与 v1.26 parity runner 对齐，最大绝对差异 `0.0`，差异单元格数 `0`，报告位于 `reports/lean_native_v1_26_target_alignment`。QuantConnect `lean` CLI 已安装为 `1.0.225`，并已新增 `lean_workspace/lean.local.json`；当前 `lean backtest lean_workspace\crypto_relative_momentum_v1_26 --lean-config lean_workspace\lean.local.json --no-update` 的阻塞点是 Docker Desktop Linux engine 未运行，CLI 返回 `Please make sure Docker is installed and running`。

---

### Task 1: LEAN 项目骨架和结构测试

**Files:**
- Create: `lean_workspace/__init__.py`
- Create: `lean_workspace/crypto_relative_momentum_v1_26/__init__.py`
- Create: `lean_workspace/crypto_relative_momentum_v1_26/config.json`
- Create: `lean_workspace/crypto_relative_momentum_v1_26/README.md`
- Test: `tests/lean_workspace/test_v1_26_lean_project_structure.py`

- [ ] **Step 1: 写失败测试**

测试 `config.json` 是 Python LEAN 项目，`main.py` 不 import `lean_bridge`、`V126BacktestRunner`、`data_loader` 或旧实盘/研究模块。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/lean_workspace/test_v1_26_lean_project_structure.py -q`

Expected: FAIL，因为新 LEAN workspace 尚不存在。

- [ ] **Step 3: 实现最小骨架**

创建项目目录、`config.json`、中文 README 和轻量入口文件。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/lean_workspace/test_v1_26_lean_project_structure.py -q`

Expected: PASS。

### Task 2: 自定义数据和导出器

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/custom_data.py`
- Create: `lean_workspace/crypto_relative_momentum_v1_26/export_data.py`
- Test: `tests/lean_workspace/test_v1_26_custom_data.py`

- [ ] **Step 1: 写失败测试**

测试 `CrmUsdmHourlyBar.Reader` 解析 `open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate`，并显式保留 K 线开盘时间、结束时间、收盘价、成交额和资金费。

- [ ] **Step 2: 写导出器失败测试**

测试导出器从小型 DataFrame 写出每个 symbol 一个 CSV，表头和时间字段固定，便于 LEAN `AddData` 逐 symbol 订阅。

- [ ] **Step 3: 运行测试确认失败**

Run: `python -m pytest tests/lean_workspace/test_v1_26_custom_data.py -q`

Expected: FAIL，因为自定义数据类和导出器尚不存在。

- [ ] **Step 4: 实现最小代码**

实现 `PythonData` fallback、`CrmUsdmHourlyBar`、路径解析、CSV reader 和 `export_hourly_bars`。

- [ ] **Step 5: 运行测试确认通过**

Run: `python -m pytest tests/lean_workspace/test_v1_26_custom_data.py -q`

Expected: PASS。

### Task 3: 事件式 v1.26 策略状态

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/strategy_state.py`
- Test: `tests/lean_workspace/test_v1_26_native_strategy_state.py`

- [ ] **Step 1: 写失败测试**

测试状态对象通过逐小时 `update_bar` 累积数据，并在计划调仓时间只使用上一小时 K 线生成 v1.26 目标权重。

- [ ] **Step 2: 写时间口径失败测试**

测试 `algorithm_time_utc=2026-01-16T01:00:00Z` 时，`signal_time_utc=2026-01-16T00:00:00Z`，且缺少该 K 线时返回明确 `not_ready`。

- [ ] **Step 3: 运行测试确认失败**

Run: `python -m pytest tests/lean_workspace/test_v1_26_native_strategy_state.py -q`

Expected: FAIL，因为事件式状态尚不存在。

- [ ] **Step 4: 实现最小代码**

实现滚动窗口、300 天成交额分位候选池、14 天动量、24 小时波动过滤、固定 slot 权重、不补位和基础止损状态。

- [ ] **Step 5: 运行测试确认通过**

Run: `python -m pytest tests/lean_workspace/test_v1_26_native_strategy_state.py -q`

Expected: PASS。

### Task 4: LEAN Algorithm 接线

**Files:**
- Modify: `lean_workspace/crypto_relative_momentum_v1_26/main.py`
- Test: `tests/lean_workspace/test_v1_26_lean_algorithm.py`

- [ ] **Step 1: 写失败测试**

测试 Algorithm `Initialize()` 会设置 v1.26 状态、订阅自定义数据、安排 09:00 调仓；`OnData()` 会把自定义 bar 推入状态；`Rebalance()` 使用状态目标调用 `SetHoldings`。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/lean_workspace/test_v1_26_lean_algorithm.py -q`

Expected: FAIL，因为 `main.py` 尚未接线完整生命周期。

- [ ] **Step 3: 实现最小代码**

实现可在 LEAN runtime 中运行、也可在 pytest fallback 中导入的 `CryptoRelativeMomentumV126LeanAlgorithm`。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/lean_workspace/test_v1_26_lean_algorithm.py -q`

Expected: PASS。

### Task 5: 文档、研究记录和验证

**Files:**
- Modify: `lean_workspace/crypto_relative_momentum_v1_26/README.md`
- Modify: `docs/research-log.md`
- Modify: `docs/superpowers/specs/2026-06-13-lean-v1-26-parity-design.md`

- [ ] **Step 1: 更新中文文档**

说明 LEAN-native 项目入口、数据格式、运行前置条件、和当前无法本地执行 `lean backtest` 的原因。

- [ ] **Step 2: 运行针对性测试**

Run: `python -m pytest tests/lean_workspace tests/lean_projects -q`

Expected: PASS。

- [ ] **Step 3: 运行全量测试**

Run: `python -m pytest -q`

Expected: PASS。

- [ ] **Step 4: 检查隔离和空白错误**

Run: `rg -n "crm_live|crm_hedge|lean_bridge|V126BacktestRunner|data_loader" lean_workspace/crypto_relative_momentum_v1_26`

Expected: 无生产代码引用旧实盘、旧研究或上一阶段 bridge/runner 入口。

Run: `git diff --check`

Expected: exit 0。
