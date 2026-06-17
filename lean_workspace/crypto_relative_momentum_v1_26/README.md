# LEAN Algorithm Framework v1.26 回测项目

这个目录是 Crypto Relative Momentum Hedge `v1_26` 的真正 LEAN Engine 回测入口。当前写法已经从 classic `QCAlgorithm` 直接下单模式，迁移为 LEAN Algorithm Framework 组装模式：

- `main.py` 只负责参数、时区、资金、自定义数据订阅和 Framework 模型注册。
- `framework_models.py` 承接 `UniverseSelection`、`Alpha`、`PortfolioConstruction`、`RiskManagement`、`Execution` 的模型边界。
- `strategy_state.py` 暂时保留 v1.26 的策略状态和计算语义，用于保证迁移过程中的信号、目标权重、止损冷却逻辑不漂移。

它不是 pandas batch runner，也不是上一阶段 `lean_projects/crypto_relative_momentum_v1_26/lean_bridge.py` 的正式化版本。上一阶段目录继续作为语义对齐参考；本目录负责把回测入口迁移到 LEAN Engine 和 Algorithm Framework 的事件模式。

## Framework 边界

当前模型职责如下：

- `V126RelativeMomentumAlphaModel`：接收每小时 `CrmUsdmHourlyBar`，推进策略状态；在 UTC 00:00 信号 K 线完成后，生成本次调仓 decision 和 `Insight`。
- `V126PortfolioConstructionModel`：把共享上下文中的 pending target weights 转换成 LEAN `PortfolioTarget`。
- `V126RiskManagementModel`：把 v1.26 空头止损触发转换成清仓 target。
- `ImmediateExecutionModel`：使用 LEAN 原生即时执行模型处理 portfolio targets。
- `ManualUniverseSelectionModel`：用已订阅的自定义数据 symbol objects 注册静态 universe。

第一版 Framework 拆分刻意保留一个共享 `V126AlgorithmFrameworkContext`。这是为了先保证 v1.26 行为不漂移；后续如果要更纯粹，可以继续把 alpha ranking、portfolio weighting、risk state 从 `strategy_state.py` 中拆得更细。

## 数据格式

每个 USD-M 合约一个 CSV 文件：

```text
open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate
2026-01-15T00:00:00Z,2026-01-15T01:00:00Z,AAAUSDT,101.25,123456.7,0.0001
```

其中 `open_time_utc` 是原始 K 线标签，`end_time_utc` 是该小时 K 线完成时间。策略在计划调仓时间 `T` 只使用 `T - 1h` 的 K 线标签生成目标。

`symbols-file` 需要包含一列 `symbol`。`membership-file` 需要包含 `TopN`、`symbol`、`effective_start`、`effective_end`、`eligible`，也兼容当前中文候选池字段。

## 当前边界

- 本目录不依赖当前实盘账本、Dashboard 或 Binance demo/live 下单代码。
- 本目录不使用上一阶段 batch runner 作为回测主循环。
- 当前本机 QuantConnect `lean` CLI 包版本为 `1.0.225`；如果 `lean` 不在 PATH，可使用 `C:\Users\wangr\AppData\Local\Packages\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\LocalCache\local-packages\Python313\Scripts\lean.exe`。
- 本仓库已提供 `lean_workspace/lean.local.json` 作为本地离线配置。
- 短区间 LEAN smoke 已能在 Docker Desktop 中运行并读到冻结自定义数据。

## 本地测试

单元测试：

```powershell
python -m pytest tests\lean_workspace tests\lean_projects -q
```

短区间 LEAN Engine smoke：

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
  --parameter end-date 2024-01-04 `
  --output lean_workspace\crypto_relative_momentum_v1_26\backtests\algorithm_framework_smoke_2024_01_01_04_with_data
```

这个短区间只有几天，300 天成交额窗口不会 ready，因此 0 订单是预期；它只用于验证 Algorithm Framework 入口、custom data 订阅、数据推进和结束诊断。需要验证订单和绩效时，应使用覆盖完整 warmup 的较长区间。

## 目标权重对齐

当前 LEAN-native 状态机已和 v1.26 parity runner 完成目标权重层对齐：

```powershell
python scripts\run_lean_native_target_alignment.py `
  --project-root D:\codes\BTC\Crypto-Relative-Momentum-Hedge `
  --start 2024-01-01T00:00:00Z `
  --end 2026-06-06T06:00:00Z `
  --report-dir reports\lean_native_v1_26_target_alignment
```

结果：

- 报告目录：`reports/lean_native_v1_26_target_alignment`
- 最大绝对差异：`0.0`
- 差异单元格数：`0`

这次对齐固定了几个关键口径：执行时刻 `T` 使用 `T-1h` 信号 K 线标签，但 raw target 需要复刻 batch 内部的一小时 `shift(1)`；成交额和波动率 rolling 窗口必须按全局连续小时处理；entry filter 的上一状态与 risk stop 后真实持仓状态必须分开；risk stop 冷却结束后会按小时级 base target 重新进入。

## Algorithm Framework 目标权重对齐

当前新增的 AF 对齐 runner 使用拆分后的 `profile.py`、`time_model.py`、`history_windows.py`、`universe_model.py`、`alpha_model.py`、`portfolio_model.py` 和 `risk_model.py`，不再通过 pending target 桥接目标权重。运行命令：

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

这个结果说明 AF 拆分后的信号、组合构建、开仓过滤、空头固定止损和 cooldown 状态已经能与旧 v1.26 目标权重逐格一致。它还不是完整 LEAN Engine 收益报告；完整收益仍需要把 LEAN 主入口切到同一套 AF 模型并运行 `lean backtest` 后再归因执行、费用、成交数量和保证金差异。
