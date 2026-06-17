# Live Execution Boundary Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor the live shadow runtime so signal, rebalance, risk, execution, ledger projection, and dashboard read models have clear boundaries, with exactly one component allowed to submit orders.

**Architecture:** Producers generate durable order intents in SQLite; a single execution worker claims and executes intents idempotently, then writes execution facts. Ledger projection and dashboard read models are split out of the giant SQLite storage class without changing the dashboard contract. Internal runtime code uses typed records and snake_case fields; Chinese labels remain only at the dashboard/API presentation layer.

**Tech Stack:** Python 3.11, pandas, SQLite, pytest, Binance USD-M public and private API wrappers already present in `crm_live`.

---

## Current Pain Points

- `crm_live.cli.run_shadow_accounts()` is a 196-line orchestration function that owns data bootstrap, signal generation, plan creation, execution, risk, price refresh, account snapshots, and dashboard publishing.
- `crm_live.cli.run_price_scan_once()` can generate and write risk execution orders while the main loop can also generate risk execution orders.
- `crm_live.execution.execute_planned_orders_like_live()` can submit a real order before the database deduplication in `SqliteLedgerStorage.upsert_execution_orders()`.
- `crm_live.ledger.SqliteLedgerStorage` is a 1900+ line class that owns schema, writes, execution projection, dashboard read models, and JSON conversion.
- Internal runtime code passes DataFrames with Chinese presentation column names between execution and risk functions.
- `sync_trading_ledger_from_execution_orders()` deletes and rebuilds fills, positions, events, and account snapshots. This is acceptable as a projection strategy, but it should be isolated and named as such.

## Target File Structure

- Create `crm_live/execution_intents.py`
  - Typed order intent dataclass, deterministic intent ID generation, conversion helpers from `PlannedOrder`.
- Modify `crm_live/ledger.py`
  - Add `order_intents` schema and small wrapper methods during transition.
  - Keep existing public dashboard API shape during this plan.
- Create `crm_live/order_intent_repository.py`
  - Queue operations for order intents: insert, claim, mark executed, mark failed.
- Create `crm_live/execution_worker.py`
  - The only runtime component allowed to call `execute_planned_orders_like_live(..., submit_live_order=True)`.
- Create `crm_live/risk_service.py`
  - Price-scan risk and plan-expiry producers that write order intents, not execution orders.
- Create `crm_live/rebalance_service.py`
  - Signal snapshot and rebalance plan creation plus rebalance-intent production.
- Create `crm_live/position_projection.py`
  - Move `sync_trading_ledger_from_execution_orders()` logic out of `SqliteLedgerStorage`.
- Create `crm_live/dashboard_read_model.py`
  - Move dashboard export queries out of `SqliteLedgerStorage`.
- Create `crm_live/runtime.py`
  - Runtime orchestration for signal loop, price/risk scan loop, and execution worker loop.
- Modify `crm_live/cli.py`
  - Leave argument parsing and command wiring only.
- Modify `crm_live/models.py`
  - Add typed internal records only when they are used by runtime services.
- Modify `crm_live/dashboard_server.py`
  - Read dashboard payload via `DashboardReadModel`.
- Tests:
  - Extend `tests/test_crm_live.py` only where existing fixtures are useful.
  - Add `tests/test_execution_intents.py`.
  - Add `tests/test_execution_worker.py`.
  - Add `tests/test_runtime_boundaries.py` coverage for "only execution worker can submit live orders".

## Task 1: Add Durable Order Intent Model

**Files:**
- Create: `crm_live/execution_intents.py`
- Test: `tests/test_execution_intents.py`

- [ ] **Step 1: Write failing tests for deterministic intent IDs**

Create `tests/test_execution_intents.py`:

```python
from __future__ import annotations

import pandas as pd

from crm_live.execution_intents import OrderIntentRecord, build_order_intent_id
from crm_live.models import PlannedOrder


def test_build_order_intent_id_is_stable_for_same_source_order() -> None:
    order = PlannedOrder(
        strategy_id="v1_26",
        timestamp=pd.Timestamp("2026-06-07T01:00:00Z"),
        symbol="BTCUSDT",
        action="买入",
        quantity=0.25,
        notional=25000.0,
        price=100000.0,
        from_weight=0.0,
        to_weight=0.0625,
        reduce_only=False,
        reason="调仓",
    )

    left = build_order_intent_id(
        source_type="rebalance",
        source_id="plan-shadow_v1_26-20260607010000",
        order=order,
    )
    right = build_order_intent_id(
        source_type="rebalance",
        source_id="plan-shadow_v1_26-20260607010000",
        order=order,
    )

    assert left == right
    assert left == "intent-rebalance-plan-shadow_v1_26-20260607010000-v1_26-20260607010000-BTCUSDT-buy"


def test_order_intent_record_converts_to_planned_order() -> None:
    intent = OrderIntentRecord(
        intent_id="intent-1",
        source_type="stop_loss",
        source_id="risk-shadow_v1_2_stop-20260607120000",
        bot_id="shadow_v1_2_stop",
        account_id="paper_v1_2_stop",
        strategy_id="v1_2_stop",
        symbol="ESPORTSUSDT",
        action="卖出",
        quantity=2442.0,
        notional=124.0,
        reference_price=0.0508,
        from_weight=-0.0625,
        to_weight=0.0,
        reduce_only=True,
        reason="止损",
        scheduled_rebalance_time=pd.Timestamp("2026-06-07T01:00:00Z"),
        signal_time=pd.Timestamp("2026-06-07T00:00:00Z"),
        created_at=pd.Timestamp("2026-06-07T12:00:01Z"),
        status="pending",
    )

    order = intent.to_planned_order()

    assert order.strategy_id == "v1_2_stop"
    assert order.symbol == "ESPORTSUSDT"
    assert order.action == "卖出"
    assert order.quantity == 2442.0
    assert order.reduce_only is True
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
py -m pytest tests/test_execution_intents.py -q
```

Expected: import failure for `crm_live.execution_intents`.

- [ ] **Step 3: Implement the intent model**

Create `crm_live/execution_intents.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import pandas as pd

from .models import OrderAction, PlannedOrder


IntentSourceType = Literal["rebalance", "stop_loss", "plan_expiry"]
IntentStatus = Literal["pending", "claimed", "executed", "failed", "skipped"]


@dataclass(frozen=True)
class OrderIntentRecord:
    intent_id: str
    source_type: IntentSourceType
    source_id: str
    bot_id: str
    account_id: str
    strategy_id: str
    symbol: str
    action: OrderAction
    quantity: float
    notional: float
    reference_price: float
    from_weight: float
    to_weight: float
    reduce_only: bool
    reason: str
    scheduled_rebalance_time: pd.Timestamp
    signal_time: pd.Timestamp | None
    created_at: pd.Timestamp
    status: IntentStatus = "pending"
    claimed_at: pd.Timestamp | None = None
    executed_at: pd.Timestamp | None = None
    failure_reason: str = ""

    def to_planned_order(self) -> PlannedOrder:
        return PlannedOrder(
            strategy_id=self.strategy_id,
            timestamp=normalize_timestamp(self.scheduled_rebalance_time),
            symbol=self.symbol,
            action=self.action,
            quantity=float(self.quantity),
            notional=float(self.notional),
            price=float(self.reference_price),
            from_weight=float(self.from_weight),
            to_weight=float(self.to_weight),
            reduce_only=bool(self.reduce_only),
            reason=self.reason,
        )


def build_order_intent_id(source_type: IntentSourceType, source_id: str, order: PlannedOrder) -> str:
    timestamp = normalize_timestamp(order.timestamp).strftime("%Y%m%d%H%M%S")
    action = "buy" if order.action == "买入" else "sell"
    return f"intent-{source_type}-{source_id}-{order.strategy_id}-{timestamp}-{order.symbol.upper()}-{action}"


def normalize_timestamp(value: pd.Timestamp) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")
```

- [ ] **Step 4: Run tests and verify pass**

Run:

```powershell
py -m pytest tests/test_execution_intents.py -q
```

Expected: `2 passed`.

- [ ] **Step 5: Commit**

```powershell
git add crm_live/execution_intents.py tests/test_execution_intents.py
git commit -m "Add durable execution intent model"
```

## Task 2: Add Order Intent Queue Repository

**Files:**
- Modify: `crm_live/ledger.py`
- Create: `crm_live/order_intent_repository.py`
- Test: `tests/test_execution_intents.py`

- [ ] **Step 1: Write failing queue tests**

Append to `tests/test_execution_intents.py`:

```python
from crm_live.ledger import SqliteLedgerStorage
from crm_live.order_intent_repository import OrderIntentRepository


def build_pending_intent(intent_id: str = "intent-1") -> OrderIntentRecord:
    return OrderIntentRecord(
        intent_id=intent_id,
        source_type="rebalance",
        source_id="plan-shadow_v1_26-20260607010000",
        bot_id="shadow_v1_26",
        account_id="paper_v1_26",
        strategy_id="v1_26",
        symbol="BTCUSDT",
        action="买入",
        quantity=0.25,
        notional=25000.0,
        reference_price=100000.0,
        from_weight=0.0,
        to_weight=0.0625,
        reduce_only=False,
        reason="调仓",
        scheduled_rebalance_time=pd.Timestamp("2026-06-07T01:00:00Z"),
        signal_time=pd.Timestamp("2026-06-07T00:00:00Z"),
        created_at=pd.Timestamp("2026-06-07T01:02:03Z"),
    )


def test_order_intent_repository_claims_pending_once(tmp_path) -> None:
    ledger = SqliteLedgerStorage(tmp_path / "ledger.sqlite3")
    ledger.initialize()
    repo = OrderIntentRepository(ledger.path)
    repo.upsert_intents([build_pending_intent()], changed_at=pd.Timestamp("2026-06-07T01:02:03Z"))

    first = repo.claim_pending(limit=10, claimed_at=pd.Timestamp("2026-06-07T01:02:04Z"), worker_id="worker-a")
    second = repo.claim_pending(limit=10, claimed_at=pd.Timestamp("2026-06-07T01:02:05Z"), worker_id="worker-b")

    assert [intent.intent_id for intent in first] == ["intent-1"]
    assert second == []


def test_order_intent_repository_keeps_terminal_intent_terminal(tmp_path) -> None:
    ledger = SqliteLedgerStorage(tmp_path / "ledger.sqlite3")
    ledger.initialize()
    repo = OrderIntentRepository(ledger.path)
    repo.upsert_intents([build_pending_intent()], changed_at=pd.Timestamp("2026-06-07T01:02:03Z"))
    claimed = repo.claim_pending(limit=1, claimed_at=pd.Timestamp("2026-06-07T01:02:04Z"), worker_id="worker-a")
    repo.mark_executed("intent-1", client_order_id="crm-v1_26-20260607010000-BTCUSDT-BUY", executed_at=pd.Timestamp("2026-06-07T01:02:05Z"))
    repo.upsert_intents([build_pending_intent()], changed_at=pd.Timestamp("2026-06-07T01:03:00Z"))

    rows = repo.fetch_by_ids(["intent-1"])

    assert len(claimed) == 1
    assert rows[0].status == "executed"
    assert rows[0].executed_at == pd.Timestamp("2026-06-07T01:02:05Z")
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
py -m pytest tests/test_execution_intents.py -q
```

Expected: import failure for `crm_live.order_intent_repository` or missing `order_intents` table.

- [ ] **Step 3: Add schema table**

Modify `crm_live/ledger.py` SCHEMA after `rebalance_exclusions` and before `execution_orders`:

```python
    """
    create table if not exists order_intents (
        intent_id text primary key,
        source_type text not null,
        source_id text not null,
        bot_id text not null,
        account_id text not null,
        strategy_id text not null,
        symbol text not null,
        action text not null,
        quantity real not null,
        notional real not null,
        reference_price real not null,
        from_weight real not null default 0.0,
        to_weight real not null default 0.0,
        reduce_only integer not null,
        reason text not null default '',
        scheduled_rebalance_time text not null,
        signal_time text,
        status text not null,
        worker_id text not null default '',
        claimed_at text,
        executed_at text,
        client_order_id text not null default '',
        failure_reason text not null default '',
        created_at text not null,
        updated_at text not null,
        deleted_at text
    )
    """,
```

- [ ] **Step 4: Implement repository**

Create `crm_live/order_intent_repository.py`:

```python
from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Iterable

import pandas as pd

from .execution_intents import OrderIntentRecord, normalize_timestamp
from .ledger import optional_iso, parse_bool, iso_timestamp


class OrderIntentRepository:
    def __init__(self, ledger_path: Path) -> None:
        self.ledger_path = Path(ledger_path)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.ledger_path)
        conn.row_factory = sqlite3.Row
        return conn

    def upsert_intents(self, intents: Iterable[OrderIntentRecord], changed_at: pd.Timestamp) -> None:
        timestamp = iso_timestamp(changed_at)
        with self.connect() as conn:
            for intent in intents:
                conn.execute(
                    """
                    insert into order_intents (
                        intent_id, source_type, source_id, bot_id, account_id, strategy_id,
                        symbol, action, quantity, notional, reference_price,
                        from_weight, to_weight, reduce_only, reason,
                        scheduled_rebalance_time, signal_time, status, worker_id,
                        claimed_at, executed_at, client_order_id, failure_reason,
                        created_at, updated_at, deleted_at
                    )
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, '', ?, ?, ?, null)
                    on conflict(intent_id) do update set
                        updated_at = excluded.updated_at,
                        deleted_at = null
                    """,
                    (
                        intent.intent_id,
                        intent.source_type,
                        intent.source_id,
                        intent.bot_id,
                        intent.account_id,
                        intent.strategy_id,
                        intent.symbol,
                        intent.action,
                        float(intent.quantity),
                        float(intent.notional),
                        float(intent.reference_price),
                        float(intent.from_weight),
                        float(intent.to_weight),
                        1 if intent.reduce_only else 0,
                        intent.reason,
                        iso_timestamp(intent.scheduled_rebalance_time),
                        optional_iso(intent.signal_time),
                        intent.status,
                        optional_iso(intent.claimed_at),
                        optional_iso(intent.executed_at),
                        intent.failure_reason,
                        timestamp,
                        timestamp,
                    ),
                )
            conn.commit()

    def claim_pending(self, limit: int, claimed_at: pd.Timestamp, worker_id: str) -> list[OrderIntentRecord]:
        timestamp = iso_timestamp(claimed_at)
        with self.connect() as conn:
            conn.execute("begin immediate")
            rows = conn.execute(
                """
                select *
                from order_intents
                where deleted_at is null
                  and status = 'pending'
                order by created_at asc, intent_id asc
                limit ?
                """,
                (int(limit),),
            ).fetchall()
            intent_ids = [str(row["intent_id"]) for row in rows]
            for intent_id in intent_ids:
                conn.execute(
                    """
                    update order_intents
                    set status = 'claimed',
                        worker_id = ?,
                        claimed_at = ?,
                        updated_at = ?
                    where intent_id = ?
                      and status = 'pending'
                      and deleted_at is null
                    """,
                    (worker_id, timestamp, timestamp, intent_id),
                )
            conn.commit()
        return self.fetch_by_ids(intent_ids)

    def mark_executed(self, intent_id: str, client_order_id: str, executed_at: pd.Timestamp) -> None:
        timestamp = iso_timestamp(executed_at)
        with self.connect() as conn:
            conn.execute(
                """
                update order_intents
                set status = 'executed',
                    executed_at = ?,
                    client_order_id = ?,
                    updated_at = ?
                where intent_id = ?
                  and status = 'claimed'
                  and deleted_at is null
                """,
                (timestamp, client_order_id, timestamp, intent_id),
            )
            conn.commit()

    def mark_failed(self, intent_id: str, failure_reason: str, failed_at: pd.Timestamp) -> None:
        timestamp = iso_timestamp(failed_at)
        with self.connect() as conn:
            conn.execute(
                """
                update order_intents
                set status = 'failed',
                    failure_reason = ?,
                    updated_at = ?
                where intent_id = ?
                  and status = 'claimed'
                  and deleted_at is null
                """,
                (failure_reason, timestamp, intent_id),
            )
            conn.commit()

    def fetch_by_ids(self, intent_ids: list[str]) -> list[OrderIntentRecord]:
        if not intent_ids:
            return []
        placeholders = ",".join("?" for _ in intent_ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                select *
                from order_intents
                where intent_id in ({placeholders})
                  and deleted_at is null
                order by created_at asc, intent_id asc
                """,
                tuple(intent_ids),
            ).fetchall()
        return [row_to_intent(row) for row in rows]


def row_to_intent(row: sqlite3.Row) -> OrderIntentRecord:
    return OrderIntentRecord(
        intent_id=str(row["intent_id"]),
        source_type=str(row["source_type"]),  # type: ignore[arg-type]
        source_id=str(row["source_id"]),
        bot_id=str(row["bot_id"]),
        account_id=str(row["account_id"]),
        strategy_id=str(row["strategy_id"]),
        symbol=str(row["symbol"]),
        action=str(row["action"]),  # type: ignore[arg-type]
        quantity=float(row["quantity"]),
        notional=float(row["notional"]),
        reference_price=float(row["reference_price"]),
        from_weight=float(row["from_weight"]),
        to_weight=float(row["to_weight"]),
        reduce_only=parse_bool(row["reduce_only"]),
        reason=str(row["reason"] or ""),
        scheduled_rebalance_time=normalize_timestamp(pd.Timestamp(row["scheduled_rebalance_time"])),
        signal_time=normalize_timestamp(pd.Timestamp(row["signal_time"])) if row["signal_time"] else None,
        created_at=normalize_timestamp(pd.Timestamp(row["created_at"])),
        status=str(row["status"]),  # type: ignore[arg-type]
        claimed_at=normalize_timestamp(pd.Timestamp(row["claimed_at"])) if row["claimed_at"] else None,
        executed_at=normalize_timestamp(pd.Timestamp(row["executed_at"])) if row["executed_at"] else None,
        failure_reason=str(row["failure_reason"] or ""),
    )
```

- [ ] **Step 5: Run queue tests**

Run:

```powershell
py -m pytest tests/test_execution_intents.py -q
```

Expected: all tests in the file pass.

- [ ] **Step 6: Commit**

```powershell
git add crm_live/ledger.py crm_live/order_intent_repository.py tests/test_execution_intents.py
git commit -m "Add SQLite order intent queue"
```

## Task 3: Add Single Execution Worker

**Files:**
- Create: `crm_live/execution_worker.py`
- Test: `tests/test_execution_worker.py`
- Modify: `crm_live/order_intent_repository.py`

- [ ] **Step 1: Write failing worker tests**

Create `tests/test_execution_worker.py`:

```python
from __future__ import annotations

import pandas as pd

from crm_live.bot_config import AccountConfig, BotConfig
from crm_live.execution_intents import OrderIntentRecord
from crm_live.execution_worker import ExecutionWorker
from crm_live.ledger import SqliteLedgerStorage
from crm_live.order_intent_repository import OrderIntentRepository
from crm_live.models import InstrumentRule


class RecordingClient:
    def __init__(self) -> None:
        self.requests: list[dict[str, object]] = []

    def create_order(self, order: object) -> object:
        request = dict(order)  # type: ignore[arg-type]
        self.requests.append(request)
        return {"status": "FILLED", "request": request}


def make_intent(intent_id: str = "intent-1") -> OrderIntentRecord:
    return OrderIntentRecord(
        intent_id=intent_id,
        source_type="rebalance",
        source_id="plan-shadow_v1_26-20260607010000",
        bot_id="shadow_v1_26",
        account_id="paper_v1_26",
        strategy_id="v1_26",
        symbol="BTCUSDT",
        action="买入",
        quantity=0.25,
        notional=25000.0,
        reference_price=100000.0,
        from_weight=0.0,
        to_weight=0.0625,
        reduce_only=False,
        reason="调仓",
        scheduled_rebalance_time=pd.Timestamp("2026-06-07T01:00:00Z"),
        signal_time=pd.Timestamp("2026-06-07T00:00:00Z"),
        created_at=pd.Timestamp("2026-06-07T01:02:03Z"),
    )


def test_execution_worker_is_only_component_that_submits_live_order(tmp_path) -> None:
    ledger = SqliteLedgerStorage(tmp_path / "ledger.sqlite3")
    ledger.initialize()
    ledger.upsert_account(AccountConfig(account_id="paper_v1_26"), changed_at=pd.Timestamp("2026-06-07T01:00:00Z"))
    ledger.upsert_bot(
        BotConfig(bot_id="shadow_v1_26", strategy_id="v1_26", account_id="paper_v1_26"),
        changed_at=pd.Timestamp("2026-06-07T01:00:00Z"),
    )
    repo = OrderIntentRepository(ledger.path)
    repo.upsert_intents([make_intent()], changed_at=pd.Timestamp("2026-06-07T01:02:03Z"))
    client = RecordingClient()
    worker = ExecutionWorker(
        ledger=ledger,
        intent_repository=repo,
        strategy_names={"v1_26": "v1.26 主版本"},
        instrument_rules={"BTCUSDT": InstrumentRule(symbol="BTCUSDT", min_qty=0.001, step_size=0.001, min_notional=5.0)},
        submit_live_orders=True,
        client=client,
        worker_id="worker-a",
    )

    worker.run_once(now=pd.Timestamp("2026-06-07T01:02:04Z"), limit=10)
    worker.run_once(now=pd.Timestamp("2026-06-07T01:02:05Z"), limit=10)

    orders = ledger.export_execution_orders()
    intents = repo.fetch_by_ids(["intent-1"])
    assert len(client.requests) == 1
    assert len(orders) == 1
    assert intents[0].status == "executed"


def test_execution_worker_marks_failed_when_client_raises(tmp_path) -> None:
    class FailingClient:
        def create_order(self, order: object) -> object:
            raise RuntimeError("exchange rejected")

    ledger = SqliteLedgerStorage(tmp_path / "ledger.sqlite3")
    ledger.initialize()
    repo = OrderIntentRepository(ledger.path)
    repo.upsert_intents([make_intent()], changed_at=pd.Timestamp("2026-06-07T01:02:03Z"))
    worker = ExecutionWorker(
        ledger=ledger,
        intent_repository=repo,
        strategy_names={"v1_26": "v1.26 主版本"},
        instrument_rules={"BTCUSDT": InstrumentRule(symbol="BTCUSDT", min_qty=0.001, step_size=0.001, min_notional=5.0)},
        submit_live_orders=True,
        client=FailingClient(),
        worker_id="worker-a",
    )

    worker.run_once(now=pd.Timestamp("2026-06-07T01:02:04Z"), limit=10)

    intents = repo.fetch_by_ids(["intent-1"])
    assert intents[0].status == "failed"
    assert "exchange rejected" in intents[0].failure_reason
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
py -m pytest tests/test_execution_worker.py -q
```

Expected: import failure for `ExecutionWorker`.

- [ ] **Step 3: Add repository helper for client IDs**

Modify `crm_live/order_intent_repository.py` and add:

```python
    def mark_executed_many(self, client_order_ids_by_intent: dict[str, str], executed_at: pd.Timestamp) -> None:
        for intent_id, client_order_id in client_order_ids_by_intent.items():
            self.mark_executed(intent_id=intent_id, client_order_id=client_order_id, executed_at=executed_at)
```

- [ ] **Step 4: Implement worker**

Create `crm_live/execution_worker.py`:

```python
from __future__ import annotations

import pandas as pd

from .execution import execute_planned_orders_like_live
from .ledger import SqliteLedgerStorage
from .models import InstrumentRule
from .order_intent_repository import OrderIntentRepository


class ExecutionWorker:
    def __init__(
        self,
        ledger: SqliteLedgerStorage,
        intent_repository: OrderIntentRepository,
        strategy_names: dict[str, str],
        instrument_rules: dict[str, InstrumentRule],
        submit_live_orders: bool,
        client: object | None = None,
        worker_id: str = "execution-worker",
    ) -> None:
        self.ledger = ledger
        self.intent_repository = intent_repository
        self.strategy_names = strategy_names
        self.instrument_rules = instrument_rules
        self.submit_live_orders = submit_live_orders
        self.client = client
        self.worker_id = worker_id

    def run_once(self, now: pd.Timestamp, limit: int = 100) -> int:
        claimed = self.intent_repository.claim_pending(limit=limit, claimed_at=now, worker_id=self.worker_id)
        executed_count = 0
        for intent in claimed:
            try:
                order_frame = execute_planned_orders_like_live(
                    orders=[intent.to_planned_order()],
                    strategy_names=self.strategy_names,
                    generated_at=now,
                    signal_time=intent.signal_time,
                    client=self.client,  # type: ignore[arg-type]
                    submit_live_order=self.submit_live_orders,
                    bot_id_by_strategy={intent.strategy_id: intent.bot_id},
                    account_id_by_strategy={intent.strategy_id: intent.account_id},
                    plan_id_by_strategy={intent.strategy_id: intent.source_id},
                    instrument_rules=self.instrument_rules,
                    quote_volume_24h_by_symbol={},
                )
                new_orders = self.ledger.filter_new_execution_orders(order_frame)
                self.ledger.upsert_execution_orders(new_orders, changed_at=now)
                if not new_orders.empty:
                    client_order_id = str(new_orders.iloc[0]["clientOrderId"])
                    self.intent_repository.mark_executed(intent.intent_id, client_order_id=client_order_id, executed_at=now)
                    executed_count += 1
                else:
                    self.intent_repository.mark_executed(intent.intent_id, client_order_id="", executed_at=now)
            except Exception as exc:  # noqa: BLE001 - execution failures must be durable in the queue.
                self.intent_repository.mark_failed(intent.intent_id, failure_reason=str(exc), failed_at=now)
        if executed_count:
            self.ledger.sync_trading_ledger_from_execution_orders(changed_at=now)
        return executed_count
```

- [ ] **Step 5: Run worker tests**

Run:

```powershell
py -m pytest tests/test_execution_worker.py -q
```

Expected: `2 passed`.

- [ ] **Step 6: Add boundary test preventing direct live execution in `crm_live.cli`**

Append to `tests/test_runtime_boundaries.py`:

```python
from pathlib import Path


def test_cli_does_not_directly_enable_live_order_submission() -> None:
    source = Path("crm_live/cli.py").read_text(encoding="utf-8")
    assert "submit_live_orders=submit_live_orders" not in source
    assert "submit_live_order=submit_live_orders" not in source
```

This test will fail until Task 5 removes direct execution calls from `crm_live.cli`.

- [ ] **Step 7: Commit**

```powershell
git add crm_live/execution_worker.py crm_live/order_intent_repository.py tests/test_execution_worker.py tests/test_runtime_boundaries.py
git commit -m "Add single execution worker"
```

## Task 4: Convert Rebalance Execution Producer to Intents

**Files:**
- Create: `crm_live/rebalance_service.py`
- Modify: `crm_live/cli.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Write failing test for rebalance intents**

Add to `tests/test_crm_live.py`:

```python
def test_rebalance_service_writes_order_intents_instead_of_execution_orders(tmp_path) -> None:
    from crm_live.rebalance_service import write_rebalance_order_intents
    from crm_live.order_intent_repository import OrderIntentRepository

    ledger = SqliteLedgerStorage(tmp_path / "ledger.sqlite3")
    ledger.initialize()
    changed_at = pd.Timestamp("2026-06-07T01:02:03Z")
    bot = default_bot_configs()[0]
    ledger.upsert_bot(bot, changed_at=changed_at)
    ledger.upsert_rebalance_plan(
        plan_id="plan-shadow_v1_26-20260607010000",
        bot=bot,
        signal_time=pd.Timestamp("2026-06-07T00:00:00Z"),
        scheduled_rebalance_time=pd.Timestamp("2026-06-07T01:00:00Z"),
        signal_generated_at=changed_at,
        plan_generated_at=changed_at,
        status="planned",
        changed_at=changed_at,
    )
    ledger.upsert_rebalance_plan_targets(
        plan_id="plan-shadow_v1_26-20260607010000",
        targets=pd.DataFrame(
            [
                {
                    "策略ID": "v1_26",
                    "策略名称": "v1.26 主版本",
                    "合约": "BTCUSDT",
                    "方向": "多头",
                    "目标权重": 0.0625,
                    "目标名义金额": 125.0,
                    "价格": 100000.0,
                    "目标数量": 0.00125,
                    "排序": 1,
                }
            ]
        ),
        changed_at=changed_at,
    )
    repo = OrderIntentRepository(ledger.path)

    write_rebalance_order_intents(
        ledger=ledger,
        intent_repository=repo,
        bots_by_strategy={"v1_26": bot},
        prices=pd.Series({"BTCUSDT": 100000.0}),
        generated_at=changed_at,
    )

    intents = repo.claim_pending(limit=10, claimed_at=changed_at + pd.Timedelta(seconds=1), worker_id="test")
    assert len(intents) == 1
    assert intents[0].source_type == "rebalance"
    assert ledger.export_execution_orders().empty
```

- [ ] **Step 2: Run test and verify failure**

Run:

```powershell
py -m pytest tests/test_crm_live.py::test_rebalance_service_writes_order_intents_instead_of_execution_orders -q
```

Expected: import failure for `crm_live.rebalance_service`.

- [ ] **Step 3: Implement rebalance service**

Create `crm_live/rebalance_service.py`:

```python
from __future__ import annotations

import pandas as pd

from .bot_config import BotConfig
from .execution_intents import OrderIntentRecord, build_order_intent_id
from .ledger import SqliteLedgerStorage
from .order_intent_repository import OrderIntentRepository
from .order_planner import build_rebalance_orders
from .rebalance_time import is_scheduled_rebalance_time, is_signal_delay_within_window


def write_rebalance_order_intents(
    ledger: SqliteLedgerStorage,
    intent_repository: OrderIntentRepository,
    bots_by_strategy: dict[str, BotConfig],
    prices: pd.Series,
    generated_at: pd.Timestamp,
) -> list[OrderIntentRecord]:
    execution_time = pd.Timestamp(generated_at).floor("h")
    pending_plans = ledger.export_pending_rebalance_plans(execution_time)
    if pending_plans.empty:
        return []
    intents: list[OrderIntentRecord] = []
    for plan in pending_plans.to_dict(orient="records"):
        strategy_id = str(plan["strategy_id"])
        bot = bots_by_strategy.get(strategy_id)
        if bot is None:
            continue
        if not is_scheduled_rebalance_time(execution_time, bot):
            continue
        signal_generated_at = pd.Timestamp(plan["signal_generated_at"]) if plan.get("signal_generated_at") else None
        if signal_generated_at is None or not is_signal_delay_within_window(execution_time, signal_generated_at, bot):
            continue
        plan_id = str(plan["plan_id"])
        targets = ledger.export_plan_targets_for_execution(plan_id)
        if targets.empty:
            continue
        target_weights = pd.Series(
            {str(row["symbol"]).upper(): float(row["target_weight"] or 0.0) for row in targets.to_dict(orient="records")},
            dtype=float,
        )
        equity = ledger.latest_account_equity(strategy_id, fallback=bot.initial_cash)
        previous_weights = ledger.export_open_position_weights(strategy_id, equity=equity, prices=prices)
        planned_orders = build_rebalance_orders(
            strategy_id=strategy_id,
            timestamp=execution_time,
            previous_weights=previous_weights,
            target_weights=target_weights,
            prices=prices,
            equity=equity,
            rules=None,
        )
        for order in planned_orders:
            intents.append(
                OrderIntentRecord(
                    intent_id=build_order_intent_id("rebalance", plan_id, order),
                    source_type="rebalance",
                    source_id=plan_id,
                    bot_id=bot.bot_id,
                    account_id=bot.account_id,
                    strategy_id=strategy_id,
                    symbol=order.symbol,
                    action=order.action,
                    quantity=order.quantity,
                    notional=order.notional,
                    reference_price=order.price,
                    from_weight=order.from_weight,
                    to_weight=order.to_weight,
                    reduce_only=order.reduce_only,
                    reason=order.reason,
                    scheduled_rebalance_time=execution_time,
                    signal_time=pd.Timestamp(plan["signal_time"]),
                    created_at=generated_at,
                )
            )
    intent_repository.upsert_intents(intents, changed_at=generated_at)
    return intents
```

- [ ] **Step 4: Run focused test**

Run:

```powershell
py -m pytest tests/test_crm_live.py::test_rebalance_service_writes_order_intents_instead_of_execution_orders -q
```

Expected: pass.

- [ ] **Step 5: Commit**

```powershell
git add crm_live/rebalance_service.py tests/test_crm_live.py
git commit -m "Write rebalance orders as execution intents"
```

## Task 5: Convert Risk and Plan Expiry Producers to Intents

**Files:**
- Create: `crm_live/risk_service.py`
- Modify: `crm_live/cli.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Write failing test for stop-loss intents**

Add to `tests/test_crm_live.py`:

```python
def test_risk_service_writes_stop_loss_intents_without_execution_orders(tmp_path) -> None:
    from crm_live.risk_service import write_stop_loss_order_intents
    from crm_live.order_intent_repository import OrderIntentRepository

    ledger = SqliteLedgerStorage(tmp_path / "ledger.sqlite3")
    ledger.initialize()
    changed_at = pd.Timestamp("2026-06-07T12:00:00Z")
    bot = BotConfig(bot_id="shadow_v1_2_stop", strategy_id="v1_2_stop", account_id="paper_v1_2_stop")
    ledger.upsert_bot(bot, changed_at=changed_at)
    open_positions = pd.DataFrame(
        [
            {
                "持仓ID": "pos-1",
                "bot_id": bot.bot_id,
                "account_id": bot.account_id,
                "策略ID": "v1_2_stop",
                "合约": "ESPORTSUSDT",
                "方向": "short",
                "状态": "open",
                "数量": 1000.0,
                "入场价": 0.04,
                "标记价": 0.052,
                "名义金额": 52.0,
                "未实现盈亏": -12.0,
                "已实现盈亏": 0.0,
                "开仓时间": "2026-06-07T01:00:00Z",
                "平仓时间": "",
                "持仓更新时间": "2026-06-07T12:00:00Z",
            }
        ]
    )
    repo = OrderIntentRepository(ledger.path)

    intents = write_stop_loss_order_intents(
        ledger=ledger,
        intent_repository=repo,
        open_positions=open_positions,
        specs=[StrategyVersionSpec("v1_2_stop", "v1.2 止损对照", "止损对照", "v1_2", symbol_stop_loss=0.0625)],
        bots_by_strategy={"v1_2_stop": bot},
        live_prices=LivePriceSnapshot(prices=pd.Series({"ESPORTSUSDT": 0.052}), price_time=changed_at, status="成功"),
        generated_at=changed_at,
    )

    assert len(intents) == 1
    assert intents[0].source_type == "stop_loss"
    assert ledger.export_execution_orders().empty
```

- [ ] **Step 2: Run focused test and verify failure**

Run:

```powershell
py -m pytest tests/test_crm_live.py::test_risk_service_writes_stop_loss_intents_without_execution_orders -q
```

Expected: import failure for `crm_live.risk_service`.

- [ ] **Step 3: Implement risk service**

Create `crm_live/risk_service.py`:

```python
from __future__ import annotations

import pandas as pd

from crm_trading.risk import build_stop_loss_orders

from .bot_config import BotConfig
from .execution_intents import OrderIntentRecord, build_order_intent_id
from .ledger import SqliteLedgerStorage
from .live_prices import LivePriceSnapshot
from .models import PlannedOrder, StrategyVersionSpec
from .order_intent_repository import OrderIntentRepository
from .rebalance_time import normalize_timestamp


def write_stop_loss_order_intents(
    ledger: SqliteLedgerStorage,
    intent_repository: OrderIntentRepository,
    open_positions: pd.DataFrame,
    specs: list[StrategyVersionSpec],
    bots_by_strategy: dict[str, BotConfig],
    live_prices: LivePriceSnapshot,
    generated_at: pd.Timestamp,
) -> list[OrderIntentRecord]:
    if open_positions.empty or live_prices.prices.empty:
        return []
    latest_prices = {str(symbol): float(price) for symbol, price in live_prices.prices.dropna().items()}
    intents: list[OrderIntentRecord] = []
    execution_time = normalize_timestamp(generated_at)
    for spec in specs:
        if spec.symbol_stop_loss is None:
            continue
        bot = bots_by_strategy.get(spec.version_id)
        if bot is None:
            continue
        positions = position_records_from_frame(open_positions, spec.version_id)
        order_intents = build_stop_loss_orders(
            positions=positions,
            latest_prices=latest_prices,
            stop_loss=spec.symbol_stop_loss,
            timestamp=execution_time,
        )
        for order in planned_orders_from_order_intents(order_intents):
            source_id = f"risk-{bot.bot_id}-{execution_time.strftime('%Y%m%d%H%M%S')}"
            intents.append(intent_from_order(order=order, source_type="stop_loss", source_id=source_id, bot=bot, signal_time=execution_time, created_at=execution_time))
    intent_repository.upsert_intents(intents, changed_at=execution_time)
    return intents


def intent_from_order(
    order: PlannedOrder,
    source_type: str,
    source_id: str,
    bot: BotConfig,
    signal_time: pd.Timestamp | None,
    created_at: pd.Timestamp,
) -> OrderIntentRecord:
    return OrderIntentRecord(
        intent_id=build_order_intent_id(source_type, source_id, order),  # type: ignore[arg-type]
        source_type=source_type,  # type: ignore[arg-type]
        source_id=source_id,
        bot_id=bot.bot_id,
        account_id=bot.account_id,
        strategy_id=order.strategy_id,
        symbol=order.symbol,
        action=order.action,
        quantity=order.quantity,
        notional=order.notional,
        reference_price=order.price,
        from_weight=order.from_weight,
        to_weight=order.to_weight,
        reduce_only=order.reduce_only,
        reason=order.reason,
        scheduled_rebalance_time=order.timestamp,
        signal_time=signal_time,
        created_at=created_at,
    )
```

Move `position_records_from_frame()` and `planned_orders_from_order_intents()` from `crm_live.cli` into this file or import them temporarily from `crm_live.cli`. Prefer moving them in this task so `crm_live.cli` stops owning risk conversion logic.

- [ ] **Step 4: Add plan-expiry intent producer**

In `crm_live/risk_service.py`, add:

```python
def write_plan_expiry_order_intents(
    ledger: SqliteLedgerStorage,
    intent_repository: OrderIntentRepository,
    open_positions: pd.DataFrame,
    expired_plans: pd.DataFrame,
    bots_by_strategy: dict[str, BotConfig],
    live_prices: LivePriceSnapshot,
    generated_at: pd.Timestamp,
) -> list[OrderIntentRecord]:
    if open_positions.empty or expired_plans.empty:
        return []
    latest_prices = {str(symbol): float(price) for symbol, price in live_prices.prices.dropna().items()}
    expired_by_bot = {str(row["bot_id"]): row for row in expired_plans.to_dict(orient="records")}
    intents: list[OrderIntentRecord] = []
    execution_time = normalize_timestamp(generated_at)
    for row in open_positions.to_dict(orient="records"):
        bot_id = str(row.get("bot_id", ""))
        expired_plan = expired_by_bot.get(bot_id)
        if expired_plan is None:
            continue
        strategy_id = str(row.get("策略ID") or expired_plan.get("strategy_id", ""))
        bot = bots_by_strategy.get(strategy_id)
        if bot is None:
            continue
        symbol = str(row.get("合约", "")).upper()
        quantity = float(row.get("数量", 0.0) or 0.0)
        price = latest_prices.get(symbol, float(row.get("标记价", 0.0) or 0.0))
        if not symbol or quantity <= 0.0 or price <= 0.0:
            continue
        side = str(row.get("方向", "")).lower()
        action = "卖出" if side in {"long", "多头"} else "买入"
        order = PlannedOrder(
            strategy_id=strategy_id,
            timestamp=execution_time,
            symbol=symbol,
            action=action,  # type: ignore[arg-type]
            quantity=quantity,
            notional=quantity * price,
            price=price,
            from_weight=0.0,
            to_weight=0.0,
            reduce_only=True,
            reason="调仓计划超时强平",
        )
        source_id = f"force-close-{expired_plan['plan_id']}"
        intents.append(intent_from_order(order=order, source_type="plan_expiry", source_id=source_id, bot=bot, signal_time=execution_time, created_at=execution_time))
    intent_repository.upsert_intents(intents, changed_at=execution_time)
    return intents
```

- [ ] **Step 5: Run risk tests**

Run:

```powershell
py -m pytest tests/test_crm_live.py::test_risk_service_writes_stop_loss_intents_without_execution_orders -q
```

Expected: pass.

- [ ] **Step 6: Commit**

```powershell
git add crm_live/risk_service.py crm_live/cli.py tests/test_crm_live.py
git commit -m "Write risk orders as execution intents"
```

## Task 6: Introduce Runtime Loops and Remove Direct Execution from CLI

**Files:**
- Create: `crm_live/runtime.py`
- Modify: `crm_live/cli.py`
- Modify: `tests/test_runtime_boundaries.py`
- Test: `tests/test_runtime_boundaries.py`

- [ ] **Step 1: Write boundary tests**

Append to `tests/test_runtime_boundaries.py`:

```python
def test_runtime_has_dedicated_execution_worker_loop() -> None:
    source = Path("crm_live/runtime.py").read_text(encoding="utf-8")
    assert "def run_execution_worker_loop" in source
    assert "ExecutionWorker(" in source


def test_cli_only_wires_runtime_and_does_not_execute_orders() -> None:
    source = Path("crm_live/cli.py").read_text(encoding="utf-8")
    forbidden = [
        "execute_planned_orders_like_live(",
        "build_current_execution_orders(",
        "build_stop_loss_execution_orders(",
        "build_plan_expiry_execution_orders(",
    ]
    for text in forbidden:
        assert text not in source
```

- [ ] **Step 2: Run boundary tests and verify failure**

Run:

```powershell
py -m pytest tests/test_runtime_boundaries.py -q
```

Expected: failure because `runtime.py` does not exist and `crm_live.cli` still owns execution functions.

- [ ] **Step 3: Create runtime orchestration**

Create `crm_live/runtime.py`:

```python
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import threading
import time
import traceback

import pandas as pd

from .bot_config import BotConfig, load_bot_configuration
from .cli import build_run_config, should_run_signal_cycle
from .execution_worker import ExecutionWorker
from .instrument_rules import fetch_binance_usdm_instrument_rules
from .ledger import SqliteLedgerStorage
from .order_intent_repository import OrderIntentRepository
from .strategy_registry import default_strategy_versions


def run_execution_worker_loop(
    ledger_path: Path,
    bots_by_strategy: dict[str, BotConfig],
    poll_seconds: int,
    submit_live_orders: bool,
    worker_id: str = "execution-worker",
) -> None:
    while True:
        started = time.monotonic()
        try:
            ledger = SqliteLedgerStorage(ledger_path)
            ledger.initialize()
            symbols = sorted({str(symbol) for symbol in ledger.export_open_trading_positions().get("合约", pd.Series(dtype=object)).dropna()})
            instrument_rules = ledger.export_instrument_rules(symbols)
            strategy_names = {spec.version_id: spec.display_name for spec in default_strategy_versions()}
            worker = ExecutionWorker(
                ledger=ledger,
                intent_repository=OrderIntentRepository(ledger_path),
                strategy_names=strategy_names,
                instrument_rules=instrument_rules,
                submit_live_orders=submit_live_orders,
                client=None,
                worker_id=worker_id,
            )
            worker.run_once(now=pd.Timestamp(datetime.now(UTC)), limit=100)
        except Exception:  # noqa: BLE001 - execution worker must survive transient failures.
            traceback.print_exc()
        time.sleep(max(0.0, float(poll_seconds) - (time.monotonic() - started)))
```

Then move `run_shadow_loop`, `run_price_scan_loop`, `run_price_scan_once`, and `run_shadow_accounts` from `crm_live.cli` to `crm_live.runtime`. In `crm_live.cli`, keep only:

```python
def main() -> None:
    args = parse_args()
    if args.loop:
        run_shadow_loop(args)
        return
    config = build_run_config(args)
    run_shadow_accounts(
        config=config,
        bootstrap_data=args.bootstrap_data,
        bootstrap_workers=args.bootstrap_workers,
        proxy=args.proxy,
        reset_shadow_state=args.reset_shadow_state,
        refresh_live_prices=args.live_prices,
        poll_seconds=args.poll_seconds,
        bot_config_path=args.bot_config,
        ledger_path=args.ledger_path,
        submit_live_orders=args.submit_live_orders,
        live_account_readonly=args.live_account_readonly,
    )
```

Import the moved functions from `crm_live.runtime`.

- [ ] **Step 4: Change producers to enqueue and worker to execute**

In moved `run_shadow_accounts()`:

- Replace `build_current_execution_orders()` and `ledger.upsert_execution_orders()` with `write_rebalance_order_intents()`.
- Replace `build_stop_loss_execution_orders()` with `write_stop_loss_order_intents()`.
- Replace `build_plan_expiry_execution_orders()` with `write_plan_expiry_order_intents()`.
- Do not call `execute_planned_orders_like_live()` from runtime producer functions.

In moved `run_shadow_loop()`:

```python
threading.Thread(
    target=run_execution_worker_loop,
    kwargs={
        "ledger_path": ledger_path,
        "bots_by_strategy": bots_by_strategy,
        "poll_seconds": args.poll_seconds,
        "submit_live_orders": args.submit_live_orders,
    },
    daemon=True,
    name="crm-execution-worker",
).start()
```

- [ ] **Step 5: Run boundary tests**

Run:

```powershell
py -m pytest tests/test_runtime_boundaries.py -q
```

Expected: pass.

- [ ] **Step 6: Run CRM live tests**

Run:

```powershell
py -m pytest tests/test_crm_live.py tests/test_execution_intents.py tests/test_execution_worker.py tests/test_runtime_boundaries.py -q
```

Expected: all selected tests pass.

- [ ] **Step 7: Commit**

```powershell
git add crm_live/cli.py crm_live/runtime.py crm_live/rebalance_service.py crm_live/risk_service.py tests/test_runtime_boundaries.py
git commit -m "Route runtime execution through worker queue"
```

## Task 7: Split Position Projection from SQLite Storage

**Files:**
- Create: `crm_live/position_projection.py`
- Modify: `crm_live/ledger.py`
- Modify: `crm_live/execution_worker.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Write source-boundary test**

Append to `tests/test_runtime_boundaries.py`:

```python
def test_position_projection_owns_projection_rebuild() -> None:
    ledger_source = Path("crm_live/ledger.py").read_text(encoding="utf-8")
    projection_source = Path("crm_live/position_projection.py").read_text(encoding="utf-8")
    assert "class PositionProjection" in projection_source
    assert "delete from" not in ledger_source
```

- [ ] **Step 2: Run boundary test and verify failure**

Run:

```powershell
py -m pytest tests/test_runtime_boundaries.py::test_position_projection_owns_projection_rebuild -q
```

Expected: failure because projection file does not exist and delete SQL is still in `ledger.py`.

- [ ] **Step 3: Move projection code**

Create `crm_live/position_projection.py`:

```python
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .ledger import SqliteLedgerStorage


class PositionProjection:
    def __init__(self, ledger: SqliteLedgerStorage) -> None:
        self.ledger = ledger

    def rebuild_from_execution_orders(
        self,
        changed_at: pd.Timestamp | None = None,
        latest_prices: pd.Series | None = None,
        mark_time: pd.Timestamp | None = None,
    ) -> int:
        return self.ledger._sync_trading_ledger_from_execution_orders_impl(
            changed_at=changed_at,
            latest_prices=latest_prices,
            mark_time=mark_time,
        )
```

Rename the current `SqliteLedgerStorage.sync_trading_ledger_from_execution_orders()` to `_sync_trading_ledger_from_execution_orders_impl()` in `ledger.py`, then add:

```python
    def sync_trading_ledger_from_execution_orders(
        self,
        changed_at: pd.Timestamp | None = None,
        latest_prices: pd.Series | None = None,
        mark_time: pd.Timestamp | None = None,
    ) -> int:
        from .position_projection import PositionProjection

        return PositionProjection(self).rebuild_from_execution_orders(
            changed_at=changed_at,
            latest_prices=latest_prices,
            mark_time=mark_time,
        )
```

This keeps existing callers working while moving the architectural owner.

- [ ] **Step 4: Move implementation fully**

After tests pass with the wrapper, move `_sync_trading_ledger_from_execution_orders_impl()` body into `PositionProjection.rebuild_from_execution_orders()`. Keep only the wrapper method in `ledger.py`.

- [ ] **Step 5: Run tests**

Run:

```powershell
py -m pytest tests/test_crm_live.py tests/test_execution_worker.py tests/test_runtime_boundaries.py -q
```

Expected: pass.

- [ ] **Step 6: Commit**

```powershell
git add crm_live/ledger.py crm_live/position_projection.py crm_live/execution_worker.py tests/test_runtime_boundaries.py
git commit -m "Move position projection out of SQLite storage"
```

## Task 8: Split Dashboard Read Model from SQLite Storage

**Files:**
- Create: `crm_live/dashboard_read_model.py`
- Modify: `crm_live/ledger.py`
- Modify: `crm_live/dashboard_server.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Write read-model boundary test**

Append to `tests/test_runtime_boundaries.py`:

```python
def test_dashboard_read_model_owns_dashboard_payload() -> None:
    source = Path("crm_live/dashboard_read_model.py").read_text(encoding="utf-8")
    ledger_source = Path("crm_live/ledger.py").read_text(encoding="utf-8")
    assert "class DashboardReadModel" in source
    assert "def export_dashboard_payload" not in ledger_source
```

- [ ] **Step 2: Run boundary test and verify failure**

Run:

```powershell
py -m pytest tests/test_runtime_boundaries.py::test_dashboard_read_model_owns_dashboard_payload -q
```

Expected: failure because dashboard read model file does not exist and ledger owns payload export.

- [ ] **Step 3: Create read model wrapper**

Create `crm_live/dashboard_read_model.py`:

```python
from __future__ import annotations

from pathlib import Path

from .ledger import SqliteLedgerStorage


class DashboardReadModel:
    def __init__(self, ledger_path: Path) -> None:
        self.ledger = SqliteLedgerStorage(ledger_path)
        self.ledger.initialize()

    def export_payload(self) -> dict[str, object]:
        return self.ledger._export_dashboard_payload_impl()
```

Rename `SqliteLedgerStorage.export_dashboard_payload()` to `_export_dashboard_payload_impl()` and add a temporary compatibility wrapper:

```python
    def export_dashboard_payload(self) -> dict[str, object]:
        from .dashboard_read_model import DashboardReadModel

        return DashboardReadModel(self.path).export_payload()
```

- [ ] **Step 4: Move dashboard export methods**

Move these methods from `ledger.py` into `DashboardReadModel` and update calls to use `self.ledger.connect()` or smaller helper methods:

- `export_dashboard_summary`
- `export_dashboard_targets`
- `export_dashboard_equity`
- `export_dashboard_stops`
- `export_rebalance_records`
- `export_rebalance_targets`
- `export_rebalance_exclusions`
- `export_signal_snapshots`
- `export_signal_items`
- `export_dashboard_payload`

Keep thin compatibility methods in `SqliteLedgerStorage` only for tests that still call them.

- [ ] **Step 5: Update dashboard server**

Modify `crm_live/dashboard_server.py`:

```python
from .dashboard_read_model import DashboardReadModel
```

Change:

```python
store = SqliteLedgerStorage(ledger_file)
payload = store.export_dashboard_payload()
```

to:

```python
payload = DashboardReadModel(ledger_file).export_payload()
```

- [ ] **Step 6: Run dashboard tests**

Run:

```powershell
py -m pytest tests/test_crm_live.py::test_dashboard_payload_uses_sqlite_fact_tables tests/test_crm_live.py::test_write_shadow_outputs_generates_dashboard tests/test_runtime_boundaries.py -q
```

Expected: pass.

- [ ] **Step 7: Commit**

```powershell
git add crm_live/dashboard_read_model.py crm_live/dashboard_server.py crm_live/ledger.py tests/test_runtime_boundaries.py
git commit -m "Move dashboard read model out of ledger storage"
```

## Task 9: Replace Runtime DataFrame Contracts with Typed Records

**Files:**
- Modify: `crm_live/models.py`
- Modify: `crm_live/ledger.py`
- Modify: `crm_live/risk_service.py`
- Modify: `crm_live/rebalance_service.py`
- Test: `tests/test_crm_live.py`

- [ ] **Step 1: Add typed records**

Modify `crm_live/models.py`:

```python
@dataclass(frozen=True)
class TradingPositionRecord:
    position_id: str
    bot_id: str
    account_id: str
    strategy_id: str
    symbol: str
    side: Literal["long", "short"]
    status: str
    quantity: float
    entry_price: float
    mark_price: float
    notional: float
    unrealized_pnl: float
    realized_pnl: float
    opened_at: pd.Timestamp
    closed_at: pd.Timestamp | None
    updated_at: pd.Timestamp
```

- [ ] **Step 2: Write failing test for typed position export**

Add to `tests/test_crm_live.py`:

```python
def test_ledger_exports_open_position_records_with_snake_case_fields(tmp_path) -> None:
    ledger = SqliteLedgerStorage(tmp_path / "ledger.sqlite3")
    ledger.initialize()
    changed_at = pd.Timestamp("2026-06-07T01:00:00Z")
    frame = pd.DataFrame(
        [
            {
                "bot_id": "shadow_v1_26",
                "account_id": "paper_v1_26",
                "策略ID": "v1_26",
                "策略名称": "v1.26 主版本",
                "计划ID": "plan-1",
                "计划调仓时间": changed_at,
                "执行时间": changed_at,
                "信号K线时间": changed_at - pd.Timedelta(hours=1),
                "合约": "BTCUSDT",
                "动作": "买入",
                "订单方向": "BUY",
                "订单类型": "MARKET",
                "只减仓": False,
                "数量": 0.01,
                "名义金额": 1000.0,
                "24h成交额": 0.0,
                "成交额占比": 0.0,
                "流动性标记": "",
                "参考价格": 100000.0,
                "原始数量": 0.01,
                "原始名义金额": 1000.0,
                "数量调整原因": "",
                "合约规则": "{}",
                "原权重": 0.0,
                "目标权重": 0.5,
                "原因": "调仓",
                "clientOrderId": "crm-v1_26-20260607010000-BTCUSDT-BUY",
                "交易所请求": "{}",
                "执行状态": "影子成功",
                "交易所响应": "{}",
                "真实下单已启用": False,
            }
        ]
    )
    ledger.upsert_bot(BotConfig(bot_id="shadow_v1_26", strategy_id="v1_26", account_id="paper_v1_26"), changed_at=changed_at)
    ledger.upsert_execution_orders(frame, changed_at=changed_at)
    ledger.sync_trading_ledger_from_execution_orders(changed_at=changed_at)

    positions = ledger.export_open_position_records()

    assert positions[0].strategy_id == "v1_26"
    assert positions[0].symbol == "BTCUSDT"
    assert positions[0].side == "long"
```

- [ ] **Step 3: Implement typed export**

Modify `crm_live/ledger.py`:

```python
    def export_open_position_records(self) -> list[TradingPositionRecord]:
        frame = self.export_open_trading_positions()
        records: list[TradingPositionRecord] = []
        for row in frame.to_dict(orient="records") if not frame.empty else []:
            records.append(
                TradingPositionRecord(
                    position_id=str(row.get("持仓ID", "")),
                    bot_id=str(row.get("bot_id", "")),
                    account_id=str(row.get("account_id", "")),
                    strategy_id=str(row.get("策略ID", "")),
                    symbol=str(row.get("合约", "")),
                    side=normalize_side(row.get("方向")),  # type: ignore[arg-type]
                    status=str(row.get("状态", "")),
                    quantity=safe_float(row.get("数量")),
                    entry_price=safe_float(row.get("入场价")),
                    mark_price=safe_float(row.get("标记价")),
                    notional=safe_float(row.get("名义金额")),
                    unrealized_pnl=safe_float(row.get("未实现盈亏")),
                    realized_pnl=safe_float(row.get("已实现盈亏")),
                    opened_at=normalize_timestamp(pd.Timestamp(row.get("开仓时间"))),
                    closed_at=normalize_timestamp(pd.Timestamp(row.get("平仓时间"))) if row.get("平仓时间") else None,
                    updated_at=normalize_timestamp(pd.Timestamp(row.get("持仓更新时间"))),
                )
            )
        return records
```

Import `TradingPositionRecord` from `crm_live.models`.

- [ ] **Step 4: Update risk service to use typed records**

Replace DataFrame-to-record conversion in `risk_service.py` with direct use of `ledger.export_open_position_records()` where the caller does not already have a frame. Keep dashboard frame exports only for API.

- [ ] **Step 5: Run tests**

Run:

```powershell
py -m pytest tests/test_crm_live.py tests/test_execution_worker.py tests/test_runtime_boundaries.py -q
```

Expected: pass.

- [ ] **Step 6: Commit**

```powershell
git add crm_live/models.py crm_live/ledger.py crm_live/risk_service.py crm_live/rebalance_service.py tests/test_crm_live.py
git commit -m "Use typed records for runtime position contracts"
```

## Task 10: Update Documentation and Deployment Checks

**Files:**
- Modify: `docs/live-shadow-implementation-design.md`
- Modify: `docs/live-shadow-runbook.md`
- Test: full suite

- [ ] **Step 1: Update architecture docs**

In `docs/live-shadow-implementation-design.md`, replace the data flow section with this Mermaid diagram:

```mermaid
flowchart TD
    A["行情与 universe 输入"] --> B["SignalCycleService"]
    B --> C["SQLite: signal_snapshots / signal_items"]
    C --> D["RebalancePlanService"]
    D --> E["SQLite: rebalance_plans / targets / exclusions"]
    E --> F["SQLite: order_intents"]
    G["RiskScanService"] --> F
    H["ExecutionWorker: only order submitter"] --> I["Exchange or paper response"]
    F --> H
    I --> J["SQLite: execution_orders"]
    J --> K["PositionProjection"]
    K --> L["SQLite: fills / positions / events / account snapshots"]
    L --> M["DashboardReadModel"]
    C --> M
    E --> M
```

Add the rule:

```markdown
Only `ExecutionWorker` may call `execute_planned_orders_like_live()` with `submit_live_order=True`. Signal, rebalance, and risk services may only create durable `order_intents`.
```

- [ ] **Step 2: Update runbook operational checks**

In `docs/live-shadow-runbook.md`, add a new troubleshooting section:

```markdown
## 执行队列排查

1. 先看 `order_intents`：是否有 `pending` 或 `claimed` 长时间未完成。
2. 再看 `execution_orders`：是否有对应 `clientOrderId`。
3. 再看 `order_fills`、`trading_positions`、`position_events`：确认投影是否更新。
4. 如果真实下单开启，只允许排查 `ExecutionWorker` 日志；其他线程不应该出现真实下单调用。
```

- [ ] **Step 3: Run full test suite**

Run:

```powershell
py -m pytest -q
```

Expected: all tests pass.

- [ ] **Step 4: Run source boundary grep**

Run:

```powershell
rg "submit_live_order=submit_live_orders|execute_planned_orders_like_live\\(" crm_live
```

Expected output contains `crm_live/execution_worker.py` and `crm_live/execution.py`; it does not contain `crm_live/cli.py`, `crm_live/runtime.py`, `crm_live/risk_service.py`, or `crm_live/rebalance_service.py`.

- [ ] **Step 5: Build and deploy**

Run local package test:

```powershell
py -m pytest -q
```

Build and deploy using the existing server flow:

```powershell
$archive=Join-Path $env:TEMP 'crm-hedge-deploy-live-execution-boundary.tgz'
if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive -Force }
tar -czf $archive --exclude=.git --exclude=data --exclude=reports --exclude=.pytest_cache --exclude=__pycache__ --exclude=.venv --exclude=.mypy_cache --exclude=.ruff_cache .
scp $archive root@72.60.104.97:/tmp/crm-hedge-deploy-live-execution-boundary.tgz
ssh root@72.60.104.97 "rm -rf /tmp/crm-hedge-build-live-execution-boundary && mkdir -p /tmp/crm-hedge-build-live-execution-boundary && tar -xzf /tmp/crm-hedge-deploy-live-execution-boundary.tgz -C /tmp/crm-hedge-build-live-execution-boundary && cd /tmp/crm-hedge-build-live-execution-boundary && docker build -t crm-hedge:live-execution-boundary ."
```

Restart containers with the same volume mounts used today.

- [ ] **Step 6: Verify server**

Run:

```powershell
ssh root@72.60.104.97 "docker ps --filter name=crm-hedge --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}' && docker logs --timestamps --tail 120 crm-hedge-shadow-bootstrap"
$r=Invoke-RestMethod -Uri 'http://72.60.104.97:5002/api/dashboard' -TimeoutSec 20
$r.updatedAt
```

Expected:

- Both containers run the new image.
- Logs show signal loop, price/risk scan, and execution worker loop.
- Dashboard API returns `summary`, `signals`, `rebalances`, `orders`, `tradingPositions`, and `updatedAt`.

- [ ] **Step 7: Commit**

```powershell
git add docs/live-shadow-implementation-design.md docs/live-shadow-runbook.md
git commit -m "Document execution queue runtime architecture"
```

## Self-Review

- Spec coverage:
  - Single order submitter: Task 3 and Task 6.
  - Signal/rebalance/risk producers separated from execution: Task 4, Task 5, Task 6.
  - Ledger class split: Task 7 and Task 8.
  - Internal typed records: Task 9.
  - Dashboard API still reads SQLite facts: Task 8 and Task 10.
  - Tests and deployment verification: every task includes focused tests; Task 10 includes full suite and server checks.
- Placeholder scan:
  - Placeholder scan is clean; every task includes concrete files, test commands, and expected results.
- Type consistency:
  - `OrderIntentRecord`, `OrderIntentRepository`, `ExecutionWorker`, `PositionProjection`, and `DashboardReadModel` names are consistent across tasks.
  - `source_type` values are limited to `rebalance`, `stop_loss`, and `plan_expiry`.
  - Intent status values are limited to `pending`, `claimed`, `executed`, `failed`, and `skipped`.

## Recommended Execution Order

Execute exactly in task order. Task 1 through Task 6 remove the real-trading safety risk. Task 7 through Task 9 clean architecture after the safety boundary exists. Task 10 updates documentation and deploys.
