# LEAN v1.26 Algorithm Framework 收益对齐 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在遵守 LEAN Algorithm Framework 的前提下重构 v1.26，并逐层对齐旧基线的目标权重与收益报告。

**Architecture:** 主 Algorithm 只注册 AF 模型和导出诊断；Universe、Alpha、PortfolioConstruction、Risk、Execution 各自承担 LEAN 官方职责。收益对齐先证明目标权重一致，再处理执行层差异。

**Tech Stack:** Python、QuantConnect LEAN Algorithm Framework、custom PythonData、pandas、pytest、LEAN CLI、Docker。

---

## 文件结构

计划新增或重构以下文件：

- `lean_workspace/crypto_relative_momentum_v1_26/profile.py`：固定 v1.26 profile。
- `lean_workspace/crypto_relative_momentum_v1_26/time_model.py`：UTC 和 Asia/Shanghai 调仓锚点。
- `lean_workspace/crypto_relative_momentum_v1_26/history_windows.py`：History/Warmup/RollingWindow 历史窗口服务。
- `lean_workspace/crypto_relative_momentum_v1_26/universe_model.py`：membership 驱动的 universe selection。
- `lean_workspace/crypto_relative_momentum_v1_26/alpha_model.py`：生成带权重 insights。
- `lean_workspace/crypto_relative_momentum_v1_26/portfolio_model.py`：从 insights 生成 portfolio targets。
- `lean_workspace/crypto_relative_momentum_v1_26/risk_model.py`：short fixed stop 和 cooldown。
- `lean_workspace/crypto_relative_momentum_v1_26/execution_model.py`：批次执行模型。
- `lean_workspace/crypto_relative_momentum_v1_26/diagnostics.py`：对齐诊断事件。
- `lean_workspace/crypto_relative_momentum_v1_26/main.py`：轻量入口，注册 AF 模型。
- `tests/lean_workspace/test_v1_26_af_architecture.py`：架构边界测试。
- `tests/lean_workspace/test_v1_26_af_time_and_windows.py`：时间和窗口测试。
- `tests/lean_workspace/test_v1_26_af_models.py`：AF 模型行为测试。
- `tests/lean_workspace/test_v1_26_af_alignment.py`：目标权重对齐测试。

旧 `strategy_state.py` 可以在重构期间作为参考，但正式 AF 模型不能通过 pending target 桥接交易目标。

---

### Task 1: 锁定 Algorithm Framework 架构边界

**Files:**
- Create: `tests/lean_workspace/test_v1_26_af_architecture.py`
- Modify: `lean_workspace/crypto_relative_momentum_v1_26/main.py`
- Modify: `lean_workspace/crypto_relative_momentum_v1_26/framework_models.py`

- [ ] **Step 1: 写失败测试，禁止主算法直接下单**

```python
from pathlib import Path


PROJECT = Path("lean_workspace") / "crypto_relative_momentum_v1_26"


def test_main_uses_algorithm_framework_without_direct_strategy_orders() -> None:
    source = (PROJECT / "main.py").read_text(encoding="utf-8")

    assert "AddAlpha" in source or "SetAlpha" in source
    assert "SetPortfolioConstruction" in source or "AddPortfolioConstruction" in source
    assert "SetExecution" in source or "AddExecution" in source
    assert "SetHoldings(" not in source
    assert "Liquidate(" not in source
    assert ".MarketOrder(" not in source
```

- [ ] **Step 2: 写失败测试，禁止 pending target 桥接**

```python
def test_framework_models_do_not_bridge_targets_through_pending_context() -> None:
    source = (PROJECT / "framework_models.py").read_text(encoding="utf-8")

    assert "pending_targets" not in source
    assert "has_pending_rebalance" not in source
    assert "consume_rebalance_targets" not in source
```

- [ ] **Step 3: 运行测试确认失败**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_architecture.py -q
```

Expected: 第二个测试失败，因为当前实现仍然使用 `pending_targets` 桥接。

- [ ] **Step 4: 最小重构入口模型注册**

保留主算法注册 AF 模型，但准备把 `framework_models.py` 拆分为独立模型文件。此步只移动导入和注册，不改策略语义。

- [ ] **Step 5: 再次运行架构测试**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_architecture.py -q
```

Expected: PASS。

---

### Task 2: 固化 profile 与时间模型

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/profile.py`
- Create: `lean_workspace/crypto_relative_momentum_v1_26/time_model.py`
- Create: `tests/lean_workspace/test_v1_26_af_time_and_windows.py`

- [ ] **Step 1: 写 v1.26 profile 失败测试**

```python
from lean_workspace.crypto_relative_momentum_v1_26.profile import get_strategy_profile


def test_v1_26_profile_is_fixed_named_profile() -> None:
    profile = get_strategy_profile("v1_26")

    assert profile.profile_id == "v1_26"
    assert profile.market_top_n == 80
    assert profile.liquidity_window_hours == 300 * 24
    assert profile.momentum_lookback_hours == 14 * 24
    assert profile.entry_vol_window_hours == 24
    assert profile.entry_vol_quantile == 0.95
    assert profile.long_count == 8
    assert profile.short_count == 8
    assert profile.long_gross == 0.5
    assert profile.short_gross == 0.5
    assert profile.short_stop_loss == 0.20
    assert profile.short_stop_cooldown_hours == 24
```

- [ ] **Step 2: 写调仓锚点失败测试**

```python
import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.time_model import (
    next_scheduled_rebalance_after,
    signal_time_for_rebalance,
)


def test_shanghai_9am_rebalance_uses_previous_completed_utc_hour() -> None:
    scheduled = pd.Timestamp("2024-10-28T01:00:00Z")

    assert signal_time_for_rebalance(scheduled) == pd.Timestamp("2024-10-28T00:00:00Z")


def test_next_scheduled_rebalance_after_uses_shanghai_anchor() -> None:
    current = pd.Timestamp("2024-10-27T23:30:00Z")

    assert next_scheduled_rebalance_after(current) == pd.Timestamp("2024-10-28T01:00:00Z")
```

- [ ] **Step 3: 运行测试确认失败**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_time_and_windows.py -q
```

Expected: FAIL，模块尚未实现。

- [ ] **Step 4: 实现 profile 与 time model**

实现 `StrategyProfile` dataclass、`get_strategy_profile("v1_26")`、`normalize_utc`、`signal_time_for_rebalance`、`next_scheduled_rebalance_after`。

- [ ] **Step 5: 运行测试确认通过**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_time_and_windows.py -q
```

Expected: PASS。

---

### Task 3: 建立历史窗口服务

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/history_windows.py`
- Modify: `tests/lean_workspace/test_v1_26_af_time_and_windows.py`

- [ ] **Step 1: 写窗口 ready 失败测试**

```python
import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.history_windows import HistoryWindowService


def test_liquidity_window_is_ready_at_300_day_boundary() -> None:
    service = HistoryWindowService(liquidity_window_hours=300 * 24, momentum_lookback_hours=14 * 24)
    symbol = "AAAUSDT"
    start = pd.Timestamp("2024-01-01T00:00:00Z")
    for index in range(300 * 24 + 24):
        timestamp = start + pd.Timedelta(hours=index)
        service.update(symbol, timestamp, close=100 + index * 0.01, quote_volume=1000 + index, funding_rate=0.0)

    signal_time = pd.Timestamp("2024-10-28T00:00:00Z")
    calculation_time = signal_time - pd.Timedelta(hours=1)

    assert service.rolling_daily_quote_volume(symbol, calculation_time) is not None
```

- [ ] **Step 2: 写缺口诊断失败测试**

```python
def test_liquidity_window_reports_gap_when_start_hour_is_missing() -> None:
    service = HistoryWindowService(liquidity_window_hours=3, momentum_lookback_hours=1)
    service.update("AAAUSDT", pd.Timestamp("2024-01-01T00:00:00Z"), 100, 1000, 0)
    service.update("AAAUSDT", pd.Timestamp("2024-01-01T02:00:00Z"), 101, 1000, 0)
    service.update("AAAUSDT", pd.Timestamp("2024-01-01T03:00:00Z"), 102, 1000, 0)

    diagnostic = service.window_diagnostic("AAAUSDT", pd.Timestamp("2024-01-01T04:00:00Z"))

    assert diagnostic.ready is False
    assert diagnostic.reason == "missing_contiguous_hours"
```

- [ ] **Step 3: 实现 HistoryWindowService**

实现按 symbol 存储有序 hourly observation、前缀和、缺口诊断、rolling quote volume、momentum、trailing volatility。保留 `load_from_history_rows(rows)` 方法，后续由 LEAN `History` 调用。

- [ ] **Step 4: 运行窗口测试**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_time_and_windows.py -q
```

Expected: PASS。

---

### Task 4: 实现 UniverseSelectionModel

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/universe_model.py`
- Create: `tests/lean_workspace/test_v1_26_af_models.py`

- [ ] **Step 1: 写 membership active universe 失败测试**

```python
import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.universe_model import MembershipUniverseSelector


def test_membership_universe_selector_uses_effective_window_and_topn() -> None:
    membership = pd.DataFrame(
        [
            {"TopN": 80, "symbol": "AAAUSDT", "effective_start": "2024-07-01T00:00:00Z", "effective_end": "2025-01-01T00:00:00Z", "eligible": True},
            {"TopN": 80, "symbol": "BBBUSDT", "effective_start": "2024-07-01T00:00:00Z", "effective_end": "2025-01-01T00:00:00Z", "eligible": False},
            {"TopN": 60, "symbol": "CCCUSDT", "effective_start": "2024-07-01T00:00:00Z", "effective_end": "2025-01-01T00:00:00Z", "eligible": True},
        ]
    )
    selector = MembershipUniverseSelector(membership, market_top_n=80)

    assert selector.active_symbols(pd.Timestamp("2024-10-27T23:00:00Z")) == ["AAAUSDT"]
```

- [ ] **Step 2: 实现 selector**

实现 membership 字段兼容、UTC 时间过滤、TopN 过滤、eligible 解析和 diagnostics。

- [ ] **Step 3: 运行测试**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_models.py -q
```

Expected: PASS。

---

### Task 5: 实现 AlphaModel 的 Insight 语义

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/alpha_model.py`
- Modify: `tests/lean_workspace/test_v1_26_af_models.py`

- [ ] **Step 1: 写 Alpha 输出 weighted insights 失败测试**

```python
from types import SimpleNamespace

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.alpha_model import V126RelativeMomentumAlphaModel
from lean_workspace.crypto_relative_momentum_v1_26.history_windows import HistoryWindowService
from lean_workspace.crypto_relative_momentum_v1_26.profile import get_strategy_profile
from lean_workspace.crypto_relative_momentum_v1_26.universe_model import StaticUniverseSelector


def test_alpha_emits_weighted_insights_without_pending_targets() -> None:
    symbols = [f"S{i:02d}USDT" for i in range(20)]
    profile = get_strategy_profile("v1_26").with_overrides(
        liquidity_window_hours=3,
        momentum_lookback_hours=2,
        long_count=2,
        short_count=2,
    )
    windows = HistoryWindowService(profile.liquidity_window_hours, profile.momentum_lookback_hours)
    for hour in range(4):
        timestamp = pd.Timestamp("2024-01-01T00:00:00Z") + pd.Timedelta(hours=hour)
        for index, symbol in enumerate(symbols):
            close = 100 + index + hour * (index - 10)
            windows.update(symbol, timestamp, close=close, quote_volume=1000 + index * 100, funding_rate=0.0)

    alpha = V126RelativeMomentumAlphaModel(
        profile=profile,
        universe_selector=StaticUniverseSelector(symbols),
        history_windows=windows,
    )

    insights = alpha.create_rebalance_insights(
        algorithm=SimpleNamespace(UtcTime=pd.Timestamp("2024-01-01T04:00:00Z").to_pydatetime()),
        scheduled_rebalance_time_utc=pd.Timestamp("2024-01-01T04:00:00Z"),
    )

    assert insights
    assert all(hasattr(insight, "Weight") for insight in insights)
    assert sum(1 for insight in insights if float(insight.Weight) > 0) == 4
```

- [ ] **Step 2: 实现 AlphaModel**

实现候选池、动量、开仓过滤、target weight 到 insight 的转换。Insight 的方向来自权重正负，`Weight` 存绝对权重。

- [ ] **Step 3: 确保 Alpha 不暴露 pending target**

Run:

```powershell
rg -n "pending_targets|consume_rebalance_targets|has_pending_rebalance" lean_workspace\crypto_relative_momentum_v1_26
```

Expected: 没有生产代码命中。

- [ ] **Step 4: 运行模型测试**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_models.py tests\lean_workspace\test_v1_26_af_architecture.py -q
```

Expected: PASS。

---

### Task 6: 实现 PortfolioConstructionModel

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/portfolio_model.py`
- Modify: `tests/lean_workspace/test_v1_26_af_models.py`

- [ ] **Step 1: 写 PortfolioConstruction 失败测试**

```python
from types import SimpleNamespace

from lean_workspace.crypto_relative_momentum_v1_26.portfolio_model import V126InsightWeightingPortfolioConstructionModel


def test_portfolio_construction_uses_insight_weight_and_direction() -> None:
    model = V126InsightWeightingPortfolioConstructionModel()
    insights = [
        SimpleNamespace(Symbol="AAAUSDT", Direction="Up", Weight=0.0625),
        SimpleNamespace(Symbol="BBBUSDT", Direction="Down", Weight=0.0625),
        SimpleNamespace(Symbol="CCCUSDT", Direction="Flat", Weight=0.0),
    ]

    targets = model.CreateTargets(SimpleNamespace(), insights)

    assert {(str(target.Symbol), float(target.Quantity)) for target in targets} == {
        ("AAAUSDT", 0.0625),
        ("BBBUSDT", -0.0625),
        ("CCCUSDT", 0.0),
    }
```

- [ ] **Step 2: 实现 PortfolioConstructionModel**

实现 insights 到 target weight 的转换。LEAN 运行时优先使用 `PortfolioTarget.Percent`，pytest fallback 使用 `PortfolioTarget(symbol, weight)`。

- [ ] **Step 3: 运行测试**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_models.py -q
```

Expected: PASS。

---

### Task 7: 实现 RiskManagementModel

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/risk_model.py`
- Modify: `tests/lean_workspace/test_v1_26_af_models.py`

- [ ] **Step 1: 写 short fixed stop 失败测试**

```python
from types import SimpleNamespace

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.risk_model import V126ShortFixedStopRiskManagementModel


def test_short_fixed_stop_liquidates_short_and_records_cooldown() -> None:
    model = V126ShortFixedStopRiskManagementModel(stop_loss=0.20, cooldown_hours=24)
    model.record_entry("AAAUSDT", side="short", entry_price=100.0, entry_time_utc=pd.Timestamp("2024-01-01T00:00:00Z"))

    algorithm = SimpleNamespace(UtcTime=pd.Timestamp("2024-01-01T12:00:00Z").to_pydatetime())
    model.update_price("AAAUSDT", pd.Timestamp("2024-01-01T12:00:00Z"), 120.0)

    targets = model.ManageRisk(algorithm, [])

    assert [(str(target.Symbol), float(target.Quantity)) for target in targets] == [("AAAUSDT", 0.0)]
    assert model.stop_events[0]["symbol"] == "AAAUSDT"
    assert model.is_in_cooldown("AAAUSDT", "short", pd.Timestamp("2024-01-02T00:00:00Z"))
```

- [ ] **Step 2: 实现 RiskManagementModel**

实现 short entry price、stop trigger、cooldown 和 stop event diagnostics。

- [ ] **Step 3: 运行测试**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_models.py -q
```

Expected: PASS。

---

### Task 8: 实现批次 ExecutionModel

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/execution_model.py`
- Modify: `tests/lean_workspace/test_v1_26_af_models.py`

- [ ] **Step 1: 写 Execution 批次测试**

```python
from types import SimpleNamespace

from lean_workspace.crypto_relative_momentum_v1_26.execution_model import V126BatchExecutionModel


def test_batch_execution_submits_only_when_targets_change() -> None:
    orders = []
    algorithm = SimpleNamespace(
        Portfolio=SimpleNamespace(TotalPortfolioValue=2000),
        Securities={
            "AAAUSDT": SimpleNamespace(Price=100, Holdings=SimpleNamespace(Quantity=0)),
        },
        MarketOrder=lambda symbol, quantity: orders.append((symbol, quantity)),
    )
    model = V126BatchExecutionModel()
    targets = [SimpleNamespace(Symbol="AAAUSDT", Quantity=0.5)]

    model.Execute(algorithm, targets)
    model.Execute(algorithm, targets)

    assert len(orders) == 1
```

- [ ] **Step 2: 实现 ExecutionModel**

实现 target batch fingerprint。只有目标批次变化时，按当前价格和组合价值换算数量并提交 MarketOrder。LEAN 真实数量取整差异在报告中单独归因。

- [ ] **Step 3: 运行测试**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_models.py -q
```

Expected: PASS。

---

### Task 9: 加入对齐诊断导出

**Files:**
- Create: `lean_workspace/crypto_relative_momentum_v1_26/diagnostics.py`
- Create: `tests/lean_workspace/test_v1_26_af_alignment.py`
- Modify: `lean_workspace/crypto_relative_momentum_v1_26/main.py`

- [ ] **Step 1: 写诊断导出测试**

```python
import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.diagnostics import AlignmentDiagnostics


def test_alignment_diagnostics_exports_rebalances_and_targets() -> None:
    diagnostics = AlignmentDiagnostics()
    diagnostics.record_rebalance(
        scheduled_rebalance_time_utc=pd.Timestamp("2024-10-28T01:00:00Z"),
        signal_time_utc=pd.Timestamp("2024-10-28T00:00:00Z"),
        targets={"AAAUSDT": 0.0625, "BBBUSDT": -0.0625},
    )

    rebalances = diagnostics.rebalances_frame()
    targets = diagnostics.targets_frame()

    assert rebalances.loc[0, "调仓时间"] == "2024-10-28T01:00:00+00:00"
    assert rebalances.loc[0, "目标持仓数"] == 2
    assert set(targets.columns) == {"时间", "AAAUSDT", "BBBUSDT"}
```

- [ ] **Step 2: 实现 diagnostics**

实现调仓记录、目标权重、候选池诊断、排除事件、止损事件、订单事件、净值曲线导出。

- [ ] **Step 3: 运行测试**

Run:

```powershell
python -m pytest tests\lean_workspace\test_v1_26_af_alignment.py -q
```

Expected: PASS。

---

### Task 10: 跑目标权重对齐

**Files:**
- Modify: `scripts/run_lean_native_target_alignment.py` 或新增 `scripts/run_lean_af_target_alignment.py`
- Modify: `reports/lean_algorithm_framework_v1_26_alignment/`

- [ ] **Step 1: 新增 AF 目标对齐 runner**

runner 使用新 AF 模型的 Alpha/Portfolio/Risk 逻辑生成目标权重导出，不使用旧 `strategy_state.pending_targets` 路径。

- [ ] **Step 2: 运行目标权重对齐**

Run:

```powershell
python scripts\run_lean_af_target_alignment.py `
  --project-root D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity `
  --baseline reports\lean_v1_26_backtest `
  --report-dir reports\lean_algorithm_framework_v1_26_alignment
```

Expected:

- 第一笔调仓为 `2024-10-28T01:00:00+00:00`。
- 第一笔信号为 `2024-10-28T00:00:00+00:00`。
- 目标权重最大绝对差为 `0.0`。

- [ ] **Step 3: 若失败，只定位到具体层**

差异报告必须标明差异来源：

- membership。
- liquidity window。
- momentum。
- entry filter。
- stop/cooldown。
- portfolio target construction。

不得通过修改收益或执行参数掩盖目标权重差异。

---

### Task 11: 跑 LEAN Engine 回测并生成收益报告

**Files:**
- Modify: `lean_workspace/crypto_relative_momentum_v1_26/main.py`
- Modify: `reports/lean_algorithm_framework_full_2024_2026/`
- Modify: `reports/lean_algorithm_framework_full_2024_2026/report.md`

- [ ] **Step 1: 运行完整 LEAN 回测**

Run:

```powershell
$env:HTTP_PROXY='http://127.0.0.1:7890'
$env:HTTPS_PROXY='http://127.0.0.1:7890'
$env:NO_PROXY='localhost,127.0.0.1,::1'

& 'C:\Users\wangr\AppData\Local\Packages\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\LocalCache\local-packages\Python313\Scripts\lean.exe' backtest `
  lean_workspace\crypto_relative_momentum_v1_26 `
  --lean-config lean_workspace\lean.local.json `
  --no-update `
  --parameter strategy-profile v1_26 `
  --parameter initial-cash 2000 `
  --parameter symbols-file data/custom/crypto-relative-momentum-v1-26/symbols.csv `
  --parameter membership-file data/custom/crypto-relative-momentum-v1-26/membership.csv `
  --parameter start-date 2024-01-01 `
  --parameter end-date 2026-06-06 `
  --output lean_workspace\crypto_relative_momentum_v1_26\backtests\algorithm_framework_full_2024_2026
```

Expected: LEAN 运行完成并输出 result json、order events、log。

- [ ] **Step 2: 生成年度和季度报告**

Run:

```powershell
python lean_workspace\crypto_relative_momentum_v1_26\report_cli.py `
  --backtest-dir lean_workspace\crypto_relative_momentum_v1_26\backtests\algorithm_framework_full_2024_2026 `
  --baseline-dir reports\lean_v1_26_backtest `
  --report-dir reports\lean_algorithm_framework_full_2024_2026
```

Expected: 生成 `report.md`、年度 CSV、季度 CSV、月度 CSV、订单 CSV。

- [ ] **Step 3: 验证收益差异是否来自执行层**

若目标权重已对齐但收益仍不同，报告必须列出：

- LEAN 订单数量。
- invalid/rejected 订单数量。
- 每月 filled 数。
- 目标权重理论收益。
- LEAN 实际成交收益。
- 手续费、资金费、数量取整、保证金差异。

---

### Task 12: 最终验证

**Files:**
- No new files.

- [ ] **Step 1: 运行 LEAN 相关单元测试**

Run:

```powershell
python -m pytest tests\lean_workspace tests\lean_projects -q
```

Expected: 所有 LEAN 相关测试通过。

- [ ] **Step 2: 检查 AF 边界**

Run:

```powershell
rg -n "SetHoldings\(|Liquidate\(|pending_targets|has_pending_rebalance|consume_rebalance_targets" lean_workspace\crypto_relative_momentum_v1_26
```

Expected: 无生产代码命中。若 README 或历史 backtest code 目录命中，报告中说明并排除。

- [ ] **Step 3: 检查实盘目录未被修改**

Run:

```powershell
git diff -- crm_live crm_trading crm_hedge
```

Expected: 无本次任务相关改动。

- [ ] **Step 4: 输出最终对齐结论**

最终结论必须包含：

- AF 架构是否仍成立。
- 第一笔调仓是否为 `2024-10-28T01:00:00Z`。
- 目标权重最大差异。
- LEAN 总收益、年度收益、季度收益。
- 与旧基线的剩余差异和归因。

## 2026-06-14 执行结果更新

已完成 Task 10 的 AF 目标权重对齐验证。新增 `scripts/run_lean_af_target_alignment.py`，使用拆分后的 AF 模型链路生成目标权重：`HistoryWindowService` 推进小时数据，`V126RelativeMomentumAlphaModel` 生成带权重 insight，`V126InsightWeightingPortfolioConstructionModel` 生成目标权重，`V126ShortFixedStopRiskManagementModel` 维护空头固定止损和 cooldown。

全区间命令：

```powershell
python scripts\run_lean_af_target_alignment.py `
  --project-root D:\codes\BTC\Crypto-Relative-Momentum-Hedge `
  --start 2024-01-01T00:00:00Z `
  --end 2026-06-06T06:00:00Z `
  --report-dir reports\lean_af_v1_26_target_alignment
```

结果：

- 报告目录：`reports/lean_af_v1_26_target_alignment`
- 第一笔调仓时间：`2024-10-28T01:00:00+00:00`
- 第一笔信号时间：`2024-10-28T00:00:00+00:00`
- 调仓时间点数：`584`
- symbol 数：`653`
- 目标权重最大绝对差异：`0.0`
- 差异单元格数：`0`
- AF 止损事件数：`59`

验证命令：

```powershell
python -m pytest tests\lean_workspace tests\lean_projects -q
```

结果：`72 passed in 9.76s`。

仍未完成 Task 11：完整 LEAN Engine 收益报告。当前成果证明 AF 拆分后的目标权重、开仓过滤、止损和 cooldown 状态已经与旧 v1.26 逐格一致；下一步需要把 LEAN 主入口切到同一套 AF 模型，运行 `lean backtest` 并归因执行层差异。
