# Signal Rebalance Runtime Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split signal generation, rebalance planning, execution, and plan-expiry risk handling into clear runtime steps with 30-minute signal delay and 25h20m plan lifetime rules.

**Architecture:** Keep the current single process deployment, but separate the runtime into explicit worker functions. Signal records become immutable once created. Rebalance plans are created from the exact signal slot, and execution lifecycle timestamps are persisted in SQLite.

**Tech Stack:** Python, pandas, SQLite, pytest, existing dashboard API.

---

### Task 1: Lock Runtime Timing Rules With Tests

**Files:**
- Modify: `tests/test_crm_live.py`

- [ ] Add tests for immutable signal snapshots/items.
- [ ] Add tests that a 09:00 plan can execute at 09:29:59 but is `signal_expired` at 09:30:01.
- [ ] Add tests that plan expiry is computed from `execution_completed_at + 25h20m`.
- [ ] Add tests that expired plans generate reduce-only close orders for all open positions.

### Task 2: Add Runtime Timing Helpers

**Files:**
- Modify: `crm_live/rebalance_time.py`
- Modify: `crm_live/bot_config.py`

- [ ] Add bot config fields `max_signal_delay_minutes=30` and `plan_max_runtime_minutes=1520`.
- [ ] Add helper for `scheduled_execution_time_for_signal_time(signal_time)`.
- [ ] Add helper for signal delay eligibility.
- [ ] Update rebalance sampling so a scheduled execution time uses the previous completed K-line signal.

### Task 3: Extend SQLite Facts

**Files:**
- Modify: `crm_live/ledger.py`

- [ ] Add lifecycle columns to `rebalance_plans`: `signal_generated_at`, `execution_started_at`, `execution_completed_at`, `expires_at`, `expired_at`, `status_reason`.
- [ ] Add immutable signal insert helper.
- [ ] Add plan lifecycle update helpers.
- [ ] Add expired-plan export helper for the risk scanner.

### Task 4: Split Runtime Functions

**Files:**
- Modify: `crm_live/cli.py`

- [ ] Replace the combined signal/plan writer with `write_current_signal_records`.
- [ ] Add `process_rebalance_plans_for_current_signal`.
- [ ] Make execution orders obey the 30-minute signal delay window.
- [ ] Persist plan lifecycle timestamps from the execution layer.

### Task 5: Add Plan Expiry Force Close

**Files:**
- Modify: `crm_live/cli.py`
- Modify: `crm_live/ledger.py`

- [ ] Build reduce-only close orders for expired active plans.
- [ ] Execute them through `execute_planned_orders_like_live`.
- [ ] Sync the trading ledger through the existing fill/position path.
- [ ] Mark the source rebalance plan `expired_force_closed`.

### Task 6: Dashboard Fact Fields

**Files:**
- Modify: `crm_live/ledger.py`
- Modify: `crm_live/dashboard.py`

- [ ] Export plan lifecycle fields.
- [ ] Show signal generation, plan generation, execution completion, and expiry time in position and rebalance sections.

### Task 7: Verify and Deploy

**Files:**
- Test: `tests/test_crm_live.py`

- [ ] Run focused tests for timing and expiry.
- [ ] Run full `py -m pytest -q`.
- [ ] Deploy to server, clear SQLite ledgers, restart containers, and inspect API payload.
