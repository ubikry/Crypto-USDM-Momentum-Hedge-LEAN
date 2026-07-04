# NautilusTrader 初版验证流程设计

本文档定义 `v1.26` 向 NautilusTrader 迁移的第一版验证流程。目标不是一次完成完整迁移，而是先证明基础闭环成立：数据由 Nautilus 事件进入策略，策略在全量 bar 到齐后生成目标仓位，仓位和下单由 Nautilus 路径承接，并保留切换到 backtest、sandbox、live 的同一策略边界。

## 核心判断

如果只把外部 `target_weights` 交给 Nautilus 下单，这是弱接入。我们要验证的是中等深度接入：

- Nautilus 负责历史数据、实时数据、bar 事件、cache、portfolio、order/fill/position 事件。
- 我们扩展一个 `BarBatchCoordinator`，把单 symbol `on_bar` 合成为横截面策略需要的 `BarBatchReady`。
- 我们的策略核心只负责横截面 ranking、weighting、stop、cooldown 和目标仓位生成。

## 初版组件

| 组件 | 职责 |
| --- | --- |
| `BarBatchCoordinator` | 收集同一小时、同一 universe 的 bars；全齐后只触发一次 batch ready；记录缺失、重复、迟到。 |
| `NautilusMarketStateAdapter` | 把 Nautilus bar 事件转成当前策略核心可消费的 close、quote_volume、funding 数据帧。 |
| `NautilusTargetPlanner` | 调用现有 `V126BacktestRunner` 或后续增量策略核心，生成当前 rebalance 的 target weights。 |
| `SimulatedTargetExecutor` | 在纯验证回放中用内部目标权重记忆生成 order intents，便于不依赖 Nautilus 引擎时审计 target diff。 |
| `NautilusTargetExecutor` | 用 Nautilus instrument、`order_factory.market(...)`、Binance LONG/SHORT `PositionId` 生成 native market orders；可从 `cache.positions_open(...)` 计算当前仓位权重，默认只生成不提交。 |
| `current_weights_from_nautilus_positions` | 从 Nautilus cache 的 open positions、最新价格和权益估算当前 symbol 权重，供 native executor 与目标仓位比较。 |
| `ValidationFlow` | 提供 backtest、sandbox、live 三种 mode 的统一入口。初版 backtest 使用本地 bars；sandbox/live 先做配置和路径门槛，不触碰真实资金。 |
| `NautilusMomentumHedgeStrategy` | 真实 Nautilus `Strategy` 包装层；`on_start` 构建验证流并订阅 bars，`on_bar` 把 Nautilus `Bar` 转成 `BarSnapshot`。 |
| execution audit | 可选 `execution_audit_dir`；在 Nautilus `on_order_event` / `on_position_event` 回调中写出 `order_events.csv` 和 `position_events.csv`，用于证明 native 执行链路真实触达成交和仓位事件。 |
| `write_bars_to_nautilus_catalog` | 把 DataFrame 形式的 1h close/quote volume 写成 Nautilus `Bar` 并存入 `ParquetDataCatalog`。 |
| `write_instruments_to_nautilus_catalog` | 把 Nautilus instrument definitions 写入 `ParquetDataCatalog`，供 `BacktestNode` 加载。 |
| `build_nautilus_backtest_run_config` | 生成 Nautilus `BacktestRunConfig`，把 `ParquetDataCatalog`、venue、data 和 importable strategy 串起来。 |
| `run_nautilus_backtest_node` | 用真实 Nautilus `BacktestNode` 执行 smoke backtest。 |
| `write_validation_report` | 输出验证摘要、调仓决策和模拟订单 CSV。 |
| `nautilus_validation_cli` | 从现有 project-root 数据加载 v1.26 market data，运行 Nautilus 验证回放并写出报告。 |

## 事件流

```text
Nautilus on_bar(bar)
  -> BarBatchCoordinator.add_bar(...)
  -> BarBatchReady(batch_id, signal_time, received_symbols)
  -> NautilusTargetPlanner.plan(batch)
  -> target_weights
  -> SimulatedTargetExecutor or NautilusTargetExecutor.reconcile_and_submit(target_weights)
  -> order intents / native market orders / optional submit_order / audit rows
```

## 第一阶段验收

- 用 20 个 symbol 的 1h bars 回放。
- `BarBatchCoordinator` 在同一小时所有 expected symbols 到齐后只触发一次。
- 缺失 bars 在 deadline 前不触发；deadline 后输出缺失审计。
- 目标权重与当前 `V126BacktestRunner` 在同一数据上的输出对齐。
- 模拟 execution 能生成 order intents、fills、positions 和 target diff。
- 不需要 Nautilus 安装即可跑单元测试；安装 Nautilus 后再加真实 `Strategy` 包装层。

## 第二阶段验收

- 安装 `nautilus_trader`。当前本机已验证 `nautilus_trader==1.228.0` 可在 Python 3.13 Windows wheel 上安装。
- 同一策略组件已经可以挂入 Nautilus `Strategy.on_bar`：`NautilusMomentumHedgeStrategy` 接收真实 Nautilus `Bar`，转成 `BarSnapshot`，进入 `BarBatchCoordinator` 和 `V126BacktestRunner`。
- 已能生成 Nautilus `BacktestRunConfig`：包含 `BINANCE` venue、`Bar` data config、strategy import path 和 strategy config。
- 当前默认执行仍是 `SimulatedTargetExecutor`，用于无引擎验证 target diff 和审计。
- 已新增 `NautilusTargetExecutor`：可使用真实 Nautilus instrument 创建 `MarketOrder`，按 Binance hedge-mode 约定生成 `BTCUSDT-PERP.BINANCE-LONG/SHORT` 形式的 `PositionId`，并通过 `submit_native_orders=False` 默认阻止真实提交。
- `NautilusMomentumHedgeStrategy` 的 `execution_mode` 可选 `simulated` 或 `native`；native 模式会从 `self.cache.positions_open(...)` 读取当前 open positions 估算当前权重，再与策略目标权重做差额。
- 已完成真实 `BacktestNode` smoke：写入 1 个 Binance perpetual instrument、30 根 1h bars，生成 `BacktestRunConfig`，由 Nautilus 引擎加载 catalog 并运行本策略 wrapper。
- 已完成 native HEDGING 回测 smoke：写入 40 个 synthetic Binance USDT perpetual instruments 和 1h bars，策略在调仓点通过 `submit_order` 提交 Nautilus market orders；审计文件记录到 16 个 `OrderFilled` 和 16 个 `PositionOpened` 事件。
- 重要观察：该路径下 Nautilus `BacktestResult.total_orders` / `total_positions` 仍为 0，即使 Strategy 回调和 PnL 已证明成交发生。因此当前以 `order_events.csv` / `position_events.csv` 作为 native 执行链路的权威验证证据。
- 待完成：把 native smoke 放大到真实本地历史数据和 653 symbol 性能验证；之后验证 native orders 在 Nautilus sandbox/live 环境中的 fill、position、restart 行为。

## 第三阶段验收

- sandbox/demo 不改策略核心，只换运行配置。
- live 模式必须默认禁止真实下单，只有显式配置 API key、symbol 白名单、最大名义金额、kill switch 后才允许进入真钱路径。
- 重启恢复必须验证 positions、open orders、last batch id、cooldown state。

## 当前验证命令

```powershell
python -m pytest tests\lean_projects\test_nautilus_validation_flow.py -q
python -m pytest tests\lean_projects\test_nautilus_validation_cli.py -q
python -m pytest tests\lean_projects -q
python -m pytest tests\lean_workspace -q
```

当前 Windows/Python 3.13 环境下，`tests\lean_projects tests\lean_workspace` 合并运行会让 Nautilus optional tests 被 pytest 标记为 skipped；native Nautilus 验证以单独运行 `tests\lean_projects` 或 `test_nautilus_validation_flow.py` 为准。

## 当前运行入口

```powershell
python scripts\run_nautilus_validation_backtest.py `
  --project-root . `
  --start 2024-01-01T00:00:00Z `
  --end 2026-06-06T06:00:00Z `
  --report-dir reports\nautilus_validation_backtest
```

Nautilus BacktestNode native smoke：

```powershell
python scripts\run_nautilus_validation_backtest.py `
  --engine nautilus `
  --project-root . `
  --start 2026-01-01T00:00:00Z `
  --end 2026-01-16T02:00:00Z `
  --report-dir reports\nautilus_native_smoke `
  --symbol-limit 40 `
  --market-top-n 40 `
  --liquidity-window-days 1 `
  --execution-mode native `
  --submit-native-orders `
  --oms-type HEDGING `
  --runtime-mode backtest
```

Sandbox/live runtime build smoke：

```powershell
python scripts\run_nautilus_validation_backtest.py `
  --engine nautilus `
  --report-dir reports\nautilus_runtime_gate `
  --runtime-manifest-only `
  --runtime-node-smoke `
  --runtime-build-node `
  --runtime-mode sandbox `
  --symbol-whitelist BTCUSDT,ETHUSDT `
  --max-notional-usdt 25 `
  --api-key-env BINANCE_SANDBOX_KEY `
  --api-secret-env BINANCE_SANDBOX_SECRET
```

输出文件：

- `validation-summary.csv`
- `validation-decisions.csv`
- `validation-orders.csv`
- `README.md`

`--engine nautilus` 额外输出：

- `nautilus-backtest-summary.csv`
- `nautilus-membership.csv`
- `catalog/`
- `runtime-gate.csv`
- `runtime-manifest.json`（仅 `--runtime-manifest-only`）
- `runtime-membership.csv`（仅 sandbox/live `--runtime-manifest-only` 且 runtime gate 通过）
- `runtime-node-config.json`（仅安装 Nautilus 后的 sandbox/live `--runtime-manifest-only`）
- `runtime-node-smoke.json`（仅 `--runtime-node-smoke` 或 `--runtime-build-node`）
- `execution-audit/order_events.csv`
- `execution-audit/position_events.csv`

当前验证范围：

- `BarBatchCoordinator` 完整批次、deadline、重复/迟到 bar 行为。
- `NautilusValidationFlow` 从 bar 事件生成 v1.26 目标权重，并与现有 runner 对齐。
- 真实 Nautilus `Bar` 到 `BarSnapshot` 的适配。
- 真实 Nautilus `Strategy` wrapper 可处理 `on_bar` 事件。
- `ParquetDataCatalog` 可以写入并读回 bars。
- `BacktestRunConfig` 可生成并指向本策略 wrapper。
- `BacktestRunConfig` 可选择 `execution_mode="native"`，且默认 `submit_native_orders=False`。
- `NautilusTargetExecutor` 可生成 native market order 对象，只有显式开启时才调用 `submit_order`。
- `current_weights_from_nautilus_positions` 可从 Nautilus cache open positions 计算当前权重，供 native executor 做差额。
- `nautilus_validation_cli` 可从已加载 market data 写出验证报告，命令行入口可从 project-root 读取真实本地数据。
- `nautilus_validation_cli --engine nautilus` 可写出 Nautilus catalog、synthetic Binance perpetual instruments、BacktestNode summary 和 execution audit CSV；`--execution-mode native --submit-native-orders --oms-type HEDGING` 可验证 native order/fill/position 回调。
- `--runtime-mode sandbox|live` 会先写 `runtime-gate.csv` 并检查 API env、symbol 白名单和最大名义金额；`live` 额外要求显式 `--allow-live`，未通过时会在写 catalog 和提交任何 native order 之前阻断。
- `--runtime-manifest-only` 不加载市场数据、不构造 catalog、不连接交易所；sandbox/live gate 通过后会写 `runtime-membership.csv`，并从真实 Nautilus `TradingNodeConfig` 导出脱敏后的 `runtime-node-config.json`，用于确认 Binance TESTNET/LIVE、USDT_FUTURES、data/execution client config、策略入口和每标的最大名义金额。
- `--runtime-node-smoke` 会构造 `TradingNode` 并注册 Binance live data/execution factories，写出脱敏 `runtime-node-smoke.json`；该检查不调用 `node.build()` 或 `node.run()`，所以不会创建 Binance 客户端、不会订阅行情、不会联网。
- `--runtime-build-node` 会在 `--runtime-node-smoke` 的基础上调用一次 `node.build()`，验证 Binance data/execution client 对象能被 Nautilus 创建并注册；它仍不调用 `node.run()`，因此不会连接、订阅行情或下单。`runtime-node-smoke.json` 中应显示 `is_built=true`、`run_called=false`、`network_started=false`。
- `build_binance_usdt_futures_live_node_config` 可构造 Binance USDT Futures TESTNET/LIVE 的 Nautilus `TradingNodeConfig`；`build_binance_usdt_futures_trading_node` 可注册 Binance live data/execution factories，但默认不 build、不 run。
- 真实 `BacktestNode` 可以从 catalog 加载 instrument 和 bars，并跑完 smoke backtest。
- 真实 `BacktestNode` native HEDGING smoke 可以触发 Nautilus `OrderFilled` 和 `PositionOpened` 回调，并通过 `execution_audit_dir` 写出审计 CSV。
- live 模式安全门默认阻止真钱路径。
- 验证报告可输出 summary、decisions、orders 和 README。

## 官方依据

- Nautilus Strategies：<https://nautilustrader.io/docs/latest/concepts/strategies/>
- Nautilus Backtesting：<https://nautilustrader.io/docs/latest/concepts/backtesting/>
- High-Level Backtest API：<https://nautilustrader.io/docs/latest/getting_started/backtest_high_level/>
- Nautilus Live Trading：<https://nautilustrader.io/docs/latest/concepts/live/>
- Nautilus Binance Integration：<https://nautilustrader.io/docs/latest/integrations/binance/>
