# Live Runtime Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 清理所有旧影子盘、CSV、兼容 fallback 和回测式执行路径，让页面与影子盘运行时只基于真实信号、调仓计划、执行订单、成交、持仓、平仓和账户快照事实流转。

**Architecture:** 策略信号层只负责落库 `signal_snapshots/signal_items`；调仓计划层只从数据库信号读取并生成 `rebalance_plans/rebalance_plan_targets/rebalance_exclusions`；执行层只从数据库计划目标和数据库当前持仓生成订单，再由执行订单同步成交、持仓、事件和账户快照。Dashboard API 只导出这些事实表或由事实表确定性计算出的展示字段，不保留旧字段形状和旧数据兜底。

**Tech Stack:** Python 3.13, pandas, SQLite, pytest, current `crm_live` runtime, `crm_trading` position ledger models, static dashboard served by `/api/dashboard`.

---

## File Structure

- Modify `crm_live/cli.py`: 拆掉执行订单生成对 `evaluate_shadow_account()` 的依赖；让信号写入、计划生成、执行订单生成按数据库事实链路分开。
- Modify `crm_live/order_planner.py`: 补齐从当前持仓权重到目标权重生成订单的纯函数，并复用交易规则调整。
- Modify `crm_live/ledger.py`: 增加读取信号项、当前持仓权重、最新计划目标、账户权益的查询；删除 dashboard 兼容字段和旧库 backfill；修正持仓/目标导出语义。
- Modify `crm_live/dashboard.py`: 页面拆分“当前计划目标”和“当前影子持仓”；删除 `shadowOrders` 等旧状态；所有展示字段来自新 API。
- Modify `crm_live/dashboard_server.py`: 删除 `DEFAULT_DATASETS` 里的旧业务字段，API 不再补齐兼容 shape。
- Modify `crm_live/storage.py`: 将 `write_outputs()` 简化为只生成 README 和静态页面，不接收旧 DataFrame 参数。
- Modify `crm_live/strategy_parity.py`: 恢复有意义的独立参考验证，避免 runtime 与自身比较。
- Modify tests in `tests/test_crm_live.py`, `tests/test_runtime_boundaries.py`: 用失败测试锁住新边界。
- Modify docs: 更新或归档旧 CSV dashboard 文档，保留研究侧 CSV 说明，但明确运行时/页面不使用 CSV。

---

### Task 1: Lock Runtime Boundary With Failing Tests

**Files:**
- Modify: `tests/test_runtime_boundaries.py`
- Modify: `tests/test_crm_live.py`

- [ ] **Step 1: Add boundary tests**

Add tests that fail while legacy runtime paths still exist:

```python
from pathlib import Path


def test_live_cli_does_not_use_shadow_broker_for_execution_orders() -> None:
    text = Path("crm_live/cli.py").read_text(encoding="utf-8")
    assert "evaluate_shadow_account(" not in text
    assert "build_rebalance_outputs(" not in text
    assert "enrich_rebalance_records(" not in text


def test_dashboard_payload_has_no_legacy_shadow_orders_key(tmp_path) -> None:
    from crm_live.ledger import SqliteLedgerStorage

    ledger = SqliteLedgerStorage(tmp_path / "ledger.sqlite3")
    ledger.initialize()
    payload = ledger.export_dashboard_payload()

    assert "shadowOrders" not in payload
```

- [ ] **Step 2: Run tests and confirm failure**

Run:

```powershell
py -m pytest tests/test_runtime_boundaries.py tests/test_crm_live.py -q
```

Expected: failure mentioning `evaluate_shadow_account` and/or `shadowOrders`.

---

### Task 2: Generate Rebalance Orders From DB Plan Targets And DB Positions

**Files:**
- Modify: `crm_live/order_planner.py`
- Modify: `crm_live/ledger.py`
- Modify: `crm_live/cli.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Add tests for direct order generation**

Add a test that creates:
- one open long position in `trading_positions`
- one latest `rebalance_plan_targets` target for the same symbol with lower weight
- one new target symbol

Assert generated execution orders come from DB state, not simulated historical orders:

```python
def test_execution_orders_are_built_from_plan_targets_and_open_positions(tmp_path):
    # Arrange ledger with bot, account state, open trading position, and plan target rows.
    # Act by calling the new direct execution builder.
    # Assert one reduce order and one open order are produced with the plan_id and real execution timestamp.
    ...
```

Use exact assertions:
- reduce order has `reduceOnly == True`
- new order has `reduceOnly == False`
- `计划调仓时间` equals the plan scheduled time
- `执行时间` equals `generated_at`, not the K-line time

- [ ] **Step 2: Add ledger reads**

Implement focused query helpers:

```python
def export_plan_targets_for_execution(self, plan_id: str) -> pd.DataFrame:
    ...

def export_open_position_weights(self, strategy_id: str, equity: float) -> pd.Series:
    ...

def latest_account_equity(self, strategy_id: str, fallback: float) -> float:
    ...
```

Rules:
- current weight = signed notional / current equity
- long weight positive, short weight negative
- no fallback to target rows when position rows are absent

- [ ] **Step 3: Replace `build_current_execution_orders()`**

Change it so it:
1. Finds valid scheduled plans from `rebalance_plans`
2. Reads plan targets from `rebalance_plan_targets`
3. Reads current open positions from `trading_positions`
4. Calls `build_rebalance_orders()`
5. Reprices with latest prices
6. Executes via `execute_planned_orders_like_live()`

It must not call `evaluate_shadow_account()`.

- [ ] **Step 4: Run focused tests**

Run:

```powershell
py -m pytest tests/test_crm_live.py -q
```

Expected: tests pass.

---

### Task 3: Make Plan Generation Read Back Stored Signal Items

**Files:**
- Modify: `crm_live/ledger.py`
- Modify: `crm_live/cli.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Add signal-to-plan source test**

Add a test that writes a signal snapshot and signal items, then mutates the in-memory `run.signal_weights` before plan generation. Assert `rebalance_plan_targets` still matches the database signal items.

```python
def test_rebalance_plan_targets_are_built_from_persisted_signal_items(tmp_path):
    ...
```

- [ ] **Step 2: Add ledger helper**

Add:

```python
def fetch_signal_items(self, strategy_id: str, signal_time: pd.Timestamp) -> pd.Series:
    ...
```

Return a signed weight series indexed by symbol.

- [ ] **Step 3: Change `write_current_signal_and_plan_records()`**

After ensuring a signal snapshot exists:
- read `signal_items` back from SQLite
- use those stored weights for `rebalance_plan_targets`
- use those stored weights for exclusions/risk display where applicable

Do not use in-memory `run.weights` as the source for plan targets once signal rows exist.

- [ ] **Step 4: Run tests**

Run:

```powershell
py -m pytest tests/test_crm_live.py -q
```

Expected: tests pass.

---

### Task 4: Split Dashboard Target And Actual Position Semantics

**Files:**
- Modify: `crm_live/ledger.py`
- Modify: `crm_live/dashboard.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Add dashboard factuality tests**

Add tests for:
- summary current holding count equals real open positions only
- current plan target rows do not fabricate entry price, holding hours, or PnL when no position exists
- actual position rows come from `trading_positions`

```python
def test_dashboard_summary_holding_count_uses_open_positions_only(tmp_path):
    ...

def test_dashboard_exports_targets_and_positions_separately(tmp_path):
    ...
```

- [ ] **Step 2: Fix summary count**

Change:

```python
"当前持仓数": open_position_count or latest_target_count
```

to:

```python
"当前持仓数": open_position_count
```

Add a separate field:

```python
"当前目标数": latest_target_count
```

- [ ] **Step 3: Split API payload**

Keep:
- `targets`: latest plan targets only
- `tradingPositions`: actual shadow positions only

Do not populate position PnL fields in `targets` unless they are explicitly target-derived fields.

- [ ] **Step 4: Update frontend labels**

Change the page from one mixed block to two blocks:
- `当前计划目标`
- `当前影子持仓`

The target block shows:
- signal generation time
- signal K-line window
- plan generated time
- execution completed time
- symbol
- side
- target weight
- target notional
- reference price
- target quantity

The position block shows:
- symbol
- side
- quantity
- entry price
- mark price
- holding hours
- unrealized PnL
- realized PnL where applicable

- [ ] **Step 5: Run dashboard tests**

Run:

```powershell
py -m pytest tests/test_crm_live.py -q
```

Expected: tests pass.

---

### Task 5: Remove Compatibility API Shape And Storage Shell

**Files:**
- Modify: `crm_live/dashboard_server.py`
- Modify: `crm_live/storage.py`
- Modify: `crm_live/cli.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Delete `shadowOrders`**

Remove `shadowOrders` from:
- `DEFAULT_DATASETS`
- `export_dashboard_payload()`
- frontend state
- tests that expect it

- [ ] **Step 2: Remove `DEFAULT_DATASETS` business defaults**

Keep the API strict:

```python
payload = store.export_dashboard_payload()
```

Do not merge with old empty arrays. If a new key is required, it must come from `export_dashboard_payload()`.

- [ ] **Step 3: Simplify storage API**

Change:

```python
def write_shadow_outputs(ledger, report_dir, summary, targets, orders, ...)
```

to:

```python
def write_shadow_outputs(report_dir: Path, summary: pd.DataFrame | None = None) -> None:
    ...
```

Or better:

```python
def write_dashboard_assets(report_dir: Path, summary: pd.DataFrame | None = None) -> None:
    ...
```

Update `crm_live/cli.py` call site accordingly.

- [ ] **Step 4: Run tests and grep**

Run:

```powershell
py -m pytest tests/test_crm_live.py tests/test_runtime_boundaries.py -q
rg -n "shadowOrders|DEFAULT_DATASETS|rebalance_records|rebalance_targets|rebalance_exclusions|build_rebalance_outputs|enrich_rebalance_records" crm_live tests
```

Expected: no production references to removed compatibility paths.

---

### Task 6: Remove Old Migration Backfill Logic

**Files:**
- Modify: `crm_live/ledger.py`
- Modify: `tests/test_crm_live.py`

- [ ] **Step 1: Delete backfill test**

Remove or rewrite tests that validate old-data migration behavior, especially the test around `backfills_raw_execution_quantities_on_migration`.

- [ ] **Step 2: Remove backfill function and call**

Remove:
- `backfill_execution_order_rule_columns()`
- its call inside `initialize()`

Keep `ensure_column()` only if it is still needed for local schema evolution. If the project decision is “clear DB instead of migrate,” remove `ensure_column()` calls too and rely on `create table if not exists` only for fresh DBs.

- [ ] **Step 3: Run ledger tests**

Run:

```powershell
py -m pytest tests/test_crm_live.py -q
```

Expected: tests pass on a fresh SQLite file.

---

### Task 7: Restore Meaningful Strategy Parity Validation

**Files:**
- Modify: `crm_live/strategy_parity.py`
- Test: `tests/test_crm_live.py` or a new `tests/test_strategy_parity.py`

- [ ] **Step 1: Add parity regression test**

Add a test that fails if live and reference runs are built by the exact same function call.

```python
def test_strategy_parity_uses_independent_reference_path():
    import inspect
    from crm_live.strategy_parity import validate_strategy_parity

    source = inspect.getsource(validate_strategy_parity)
    assert source.count("build_strategy_weight_runs_for_bots(") == 1
```

- [ ] **Step 2: Rebuild reference path**

Make `reference_runs` come from the original research/backtest function appropriate for each strategy spec, then normalize only the agreed signal-time/execution-time mapping before comparison.

The comparison should answer:
- same signal weights for the same signal K-line
- same scheduled rebalance weights after runtime mapping
- same order signatures after applying the same execution contract

- [ ] **Step 3: Run parity command**

Run a short window:

```powershell
py -m crm_live.strategy_parity --start 2026-05-25T00:00:00Z --end 2026-06-07T00:00:00Z
```

Expected: parity report prints no missing/extra orders for the validated runtime contract.

---

### Task 8: Update Docs And Remove Stale CSV Runtime Claims

**Files:**
- Modify: `docs/live-shadow-runbook.md`
- Modify: `docs/live-shadow-implementation-design.md`
- Modify: `docs/project-history.md`
- Modify: `docs/superpowers/specs/2026-06-06-live-shadow-runtime-separation-design.md`

- [ ] **Step 1: Update runtime docs**

Replace claims that dashboard reads CSV with:

```markdown
运行时页面只通过 `/api/dashboard` 读取 SQLite 事实表导出的 JSON。
CSV 仍可存在于研究报告和原始数据准备流程中，但不能作为影子盘运行时或页面数据源。
```

- [ ] **Step 2: Separate research CSV from runtime data**

Document:
- `crm_hedge`: research/backtest, may write CSV reports
- `crm_live` or future `crm_trading` runner: runtime, no CSV business output
- dashboard: reads SQLite API only

- [ ] **Step 3: Grep docs**

Run:

```powershell
rg -n "Dashboard.*CSV|读取 CSV|策略摘要.csv|目标仓位.csv|模拟订单.csv|CsvShadowStorage" docs
```

Expected: only historical notes remain, and each historical note clearly says it is obsolete or research-only.

---

### Task 9: Full Verification And Deployment Preparation

**Files:**
- No code files unless verification reveals bugs.

- [ ] **Step 1: Run full test suite**

Run:

```powershell
py -m pytest -q
```

Expected: all tests pass.

- [ ] **Step 2: Run production grep audit**

Run:

```powershell
rg -n "evaluate_shadow_account|build_rebalance_outputs|enrich_rebalance_records|shadowOrders|DEFAULT_DATASETS|backfill_execution_order_rule_columns|orders_ready|no_orders" crm_live crm_trading tests
```

Expected:
- no production references to old runtime paths
- old terms may appear only in explicitly obsolete docs or deleted tests

- [ ] **Step 3: Run local dashboard API smoke test**

Start the dashboard/API locally or use the existing run command. Verify `/api/dashboard` returns:
- `summary`
- `targets`
- `tradingPositions`
- `orders`
- `orderFills`
- `positionEvents`
- `rebalances`
- `rebalanceTargets`
- `rebalanceExclusions`
- `signals`
- `signalItems`

And does not return:
- `shadowOrders`
- CSV-derived business snapshots

- [ ] **Step 4: Server deployment rule**

Before deploying this cleanup, clear server SQLite ledgers again. No compatibility migration should be used.

Expected first post-deploy state:
- signals generated when new completed K-line is available
- plans generated only within 30-minute signal delay window
- execution orders generated from database plan targets and current database positions
- page shows empty actual positions if no execution orders/fills exist

---

## Self-Review

- Spec coverage: all audit findings are covered: direct order generation, signal-to-plan DB source, dashboard target/position split, compatibility API removal, storage cleanup, migration backfill removal, parity validation, stale docs.
- Placeholder scan: no implementation task says “TBD” or “handle later”; tests and expected outcomes are specified.
- Type consistency: plan consistently uses existing `rebalance_plans`, `rebalance_plan_targets`, `signal_items`, `execution_orders`, `order_fills`, `trading_positions`, `position_events`, and `trading_account_snapshots`.

