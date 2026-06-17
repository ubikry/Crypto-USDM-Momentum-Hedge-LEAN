# Live Shadow Runtime Separation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the production shadow/live runtime away from research-style backtest accounting by introducing a trade ledger with orders, fills, positions, position events, and stop-loss execution.

**Architecture:** Keep `crm_hedge` as the research package. Add `crm_core`, `crm_strategy`, and `crm_trading` package boundaries, then connect the existing `crm_live` entrypoint to the new `crm_trading` ledger while `crm_live` is being phased out. The first implementation keeps existing signal generation in place, but makes execution accounting and stop-loss execution order/position based.

**Tech Stack:** Python 3.13, pandas, SQLite, pytest, existing Binance USD-M execution helpers.

---

### File Structure

- Create: `crm_core/__init__.py`
- Create: `crm_core/time.py`
- Create: `crm_strategy/__init__.py`
- Create: `crm_strategy/models.py`
- Create: `crm_trading/__init__.py`
- Create: `crm_trading/models.py`
- Create: `crm_trading/position_book.py`
- Create: `crm_trading/risk.py`
- Modify: `crm_live/ledger.py`
- Modify: `crm_live/cli.py`
- Modify: `crm_live/storage.py`
- Modify: `pyproject.toml`
- Test: `tests/test_runtime_boundaries.py`
- Test: `tests/test_crm_trading.py`
- Test: `tests/test_crm_live.py`

### Task 1: Package Boundaries

**Files:**
- Create: `crm_core/__init__.py`
- Create: `crm_core/time.py`
- Create: `crm_strategy/__init__.py`
- Create: `crm_strategy/models.py`
- Create: `crm_trading/__init__.py`
- Modify: `pyproject.toml`
- Test: `tests/test_runtime_boundaries.py`

- [ ] **Step 1: Write the failing boundary test**

Add `tests/test_runtime_boundaries.py` with:

```python
from __future__ import annotations

from pathlib import Path


def test_runtime_packages_are_importable() -> None:
    import crm_core
    import crm_strategy
    import crm_trading

    assert crm_core is not None
    assert crm_strategy is not None
    assert crm_trading is not None


def test_crm_trading_does_not_import_research_package() -> None:
    offenders = []
    for path in Path("crm_trading").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "crm_hedge" in text:
            offenders.append(str(path))

    assert offenders == []
```

- [ ] **Step 2: Run boundary test**

Run: `py -m pytest tests/test_runtime_boundaries.py -v`

Expected: FAIL because the new packages do not exist.

- [ ] **Step 3: Create package stubs**

Create `crm_core/time.py`:

```python
from __future__ import annotations

import pandas as pd


def utc_timestamp(value: pd.Timestamp | str | None = None) -> pd.Timestamp:
    timestamp = pd.Timestamp.utcnow() if value is None else pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def iso_timestamp(value: pd.Timestamp | str | None = None) -> str:
    return utc_timestamp(value).isoformat()
```

Create empty `__init__.py` files for `crm_core`, `crm_strategy`, and `crm_trading`.

Create `crm_strategy/models.py`:

```python
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class SignalTarget:
    strategy_id: str
    signal_time: pd.Timestamp
    symbol: str
    side: str
    target_weight: float
    rank: int | None = None
    reason: str = ""
```

Update `pyproject.toml` package discovery to include `crm_core*`, `crm_strategy*`, and `crm_trading*`.

- [ ] **Step 4: Verify**

Run: `py -m pytest tests/test_runtime_boundaries.py -v`

Expected: PASS.

### Task 2: Pure Trading Position Book

**Files:**
- Create: `crm_trading/models.py`
- Create: `crm_trading/position_book.py`
- Test: `tests/test_crm_trading.py`

- [ ] **Step 1: Write failing position book tests**

Add `tests/test_crm_trading.py` tests for:
- `test_position_book_opens_and_closes_long_with_realized_pnl`
- `test_position_book_opens_and_closes_short_with_realized_pnl`
- `test_stop_loss_order_from_open_short_position`

The tests must assert that long/short open and close flows update entry price, unrealized PnL, realized PnL, and equity without using `crm_hedge`.

- [ ] **Step 2: Run tests**

Run: `py -m pytest tests/test_crm_trading.py -v`

Expected: FAIL because `FillInput`, `PositionBook`, and risk order generation do not exist.

- [ ] **Step 3: Implement models and pure book**

Create `crm_trading/models.py` with dataclasses:
- `FillInput`
- `PositionRecord`
- `PositionEventRecord`
- `AccountSnapshot`

Create `crm_trading/position_book.py` with `PositionBook.apply_fill`, `PositionBook.mark`, `PositionBook.open_positions`, and properties `realized_pnl`, `unrealized_pnl`, `equity`.

- [ ] **Step 4: Verify**

Run: `py -m pytest tests/test_crm_trading.py -v`

Expected: PASS for position book tests.

### Task 3: SQLite Trade Ledger Tables

**Files:**
- Modify: `crm_live/ledger.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Write failing ledger test**

Add `test_execution_orders_sync_to_trade_ledger` to `tests/test_crm_live.py`. It initializes `SqliteLedgerStorage`, inserts one successful shadow `execution_orders` row, calls `sync_trading_ledger_from_execution_orders`, then asserts that `export_order_fills`, `export_trading_positions`, `export_position_events`, and `export_trading_account_snapshots` return rows.

- [ ] **Step 2: Run focused test**

Run: `py -m pytest tests/test_crm_live.py::test_execution_orders_sync_to_trade_ledger -v`

Expected: FAIL because sync/export methods do not exist.

- [ ] **Step 3: Add tables and sync methods**

Add SQLite tables:
- `order_fills`
- `trading_positions`
- `position_events`
- `trading_account_snapshots`

Add ledger methods:
- `sync_trading_ledger_from_execution_orders(changed_at)`
- `export_order_fills()`
- `export_trading_positions()`
- `export_position_events()`
- `export_trading_account_snapshots()`

The sync method backfills missing fills from successful `execution_orders`, rebuilds positions/events/snapshots per bot with `crm_trading.PositionBook`, and preserves `created_at`/`updated_at`.

- [ ] **Step 4: Verify**

Run: `py -m pytest tests/test_crm_live.py::test_execution_orders_sync_to_trade_ledger -v`

Expected: PASS.

### Task 4: Runtime Integration

**Files:**
- Modify: `crm_live/cli.py`
- Modify: `crm_live/storage.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Write failing integration test**

Add `test_runtime_sync_after_execution_orders` to `tests/test_crm_live.py`. It uses a minimal successful execution order DataFrame, calls the same ledger sync path used by the CLI, and asserts the exported dashboard datasets include fills and trading positions.

- [ ] **Step 2: Run focused test**

Run: `py -m pytest tests/test_crm_live.py::test_runtime_sync_after_execution_orders -v`

Expected: FAIL because runtime storage does not expose the new trade ledger.

- [ ] **Step 3: Integrate sync**

In `crm_live/cli.py`, after `ledger.upsert_execution_orders(new_execution_orders, changed_at=refresh_time)`, call `ledger.sync_trading_ledger_from_execution_orders(changed_at=refresh_time)`.

In `crm_live/storage.py`, include `order_fills`, `trading_positions`, `position_events`, and `trading_account_snapshots` in dashboard datasets.

- [ ] **Step 4: Verify**

Run: `py -m pytest tests/test_crm_live.py::test_runtime_sync_after_execution_orders -v`

Expected: PASS.

### Task 5: Stop-Loss Execution Orders

**Files:**
- Create: `crm_trading/risk.py`
- Modify: `crm_live/cli.py`
- Test: `tests/test_crm_trading.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Write failing risk tests**

In `tests/test_crm_trading.py`, add `test_stop_loss_order_from_open_short_position`. It creates an open short `PositionRecord` with entry price `0.04`, latest price `0.052`, stop loss `-0.20`, and asserts one reduce-only buy order with reason `止损`.

In `tests/test_crm_live.py`, add `test_stop_loss_orders_are_written_to_execution_ledger`. It inserts an open short position and asserts the runtime risk order path writes an execution order and fill with reason `止损`.

- [ ] **Step 2: Run focused tests**

Run: `py -m pytest tests/test_crm_trading.py::test_stop_loss_order_from_open_short_position tests/test_crm_live.py::test_stop_loss_orders_are_written_to_execution_ledger -v`

Expected: FAIL because stop-loss order generation is not implemented.

- [ ] **Step 3: Implement risk order generation**

Create `crm_trading/risk.py` with `build_stop_loss_orders`. It inspects open positions, computes long/short own return, and creates reduce-only close `PlannedOrder` objects independent of rebalance schedule.

- [ ] **Step 4: Integrate risk orders**

In `crm_live/cli.py`, sync existing execution orders before risk scan, export open positions, build stop-loss orders using current live prices and strategy stop-loss config, execute them through `execute_planned_orders_like_live`, write them to `execution_orders`, and sync the trading ledger again.

- [ ] **Step 5: Verify**

Run: `py -m pytest tests/test_crm_trading.py tests/test_crm_live.py::test_stop_loss_orders_are_written_to_execution_ledger -v`

Expected: PASS.

### Task 6: Full Verification and Commit

**Files:**
- All changed files

- [ ] **Step 1: Run boundary check**

Run: `py -m pytest tests/test_runtime_boundaries.py -v`

Expected: PASS.

- [ ] **Step 2: Run trading tests**

Run: `py -m pytest tests/test_crm_trading.py -v`

Expected: PASS.

- [ ] **Step 3: Run full suite**

Run: `py -m pytest`

Expected: PASS.

- [ ] **Step 4: Inspect runtime imports**

Run: `rg -n "crm_hedge" crm_trading crm_core`

Expected: no output.

- [ ] **Step 5: Commit**

Run:

```powershell
git add crm_core crm_strategy crm_trading crm_live tests pyproject.toml docs/superpowers/plans/2026-06-06-live-shadow-runtime-separation.md
git commit -m "Separate shadow runtime trading ledger"
```

Expected: commit succeeds.

### Self-Review

- Spec coverage: package boundaries, order/fill/position ledger, stop-loss execution, dashboard database source, and timestamps are covered.
- Placeholder scan: exact test names and file names are specified.
- Type consistency: `FillInput`, `PositionBook`, `build_stop_loss_orders`, and ledger export names are used consistently across tasks.
