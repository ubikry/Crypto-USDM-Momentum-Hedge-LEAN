# LEAN Algorithm Framework v1.26 项目

本目录是 `v1.26` 的 LEAN Engine 回测入口。它不是 pandas batch runner，而是事件驱动的 `QCAlgorithm` 项目。

## 入口

- `main.py`：LEAN `QCAlgorithm` 入口，只负责初始化、参数、订阅和模型注册。
- `framework_models.py`：Algorithm Framework 模型集合。
- `custom_data.py`：USD-M 小时 K 线 custom data。
- `history_windows.py`：历史窗口和滚动指标维护。
- `alpha_model.py`：生成带权重的 Insight。
- `portfolio_model.py`：把 active insights 转换成目标组合。
- `risk_model.py`：处理空头止损和 cooldown。
- `execution_model.py`：执行目标组合。

## Algorithm Framework 边界

当前项目必须保持以下职责：

- Universe Selection：提供可交易集合。
- Alpha：只负责信号和 Insight。
- PortfolioConstruction：只负责目标权重。
- Risk：只负责风险退出和 cooldown。
- Execution：只负责订单执行。
- 主 Algorithm：不直接写策略下单逻辑。

## 数据格式

每个 USD-M 合约一个 CSV 文件，字段为：

```text
open_time_utc,end_time_utc,symbol,close,quote_volume,funding_rate
2026-01-15T00:00:00Z,2026-01-15T01:00:00Z,AAAUSDT,101.25,123456.7,0.0001
```

其中：

- `open_time_utc` 是 K 线标签。
- `end_time_utc` 是该小时 K 线完成时间。
- 调仓执行时间 `T` 只能使用 `T - 1h` 的已完成 K 线。

`symbols-file` 需要包含 `symbol` 列。`membership-file` 需要包含候选池有效期和可交易状态。

## 当前回测

最近一次完整回测：

| 指标 | 数值 |
| --- | ---: |
| 初始资金 | 2000 |
| 期末权益 | 5691.02 |
| 总收益 | 184.551% |
| 年化收益 | 53.732% |
| 最大回撤 | 15.600% |
| 总订单数 | 5258 |

## 本地运行

在 `lean_workspace` 目录下运行：

```powershell
$Lean = 'C:\Users\wangr\AppData\Local\Packages\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\LocalCache\local-packages\Python313\Scripts\lean.exe'

& $Lean backtest "crypto_relative_momentum_v1_26" `
  --lean-config lean.local.json `
  --output "crypto_relative_momentum_v1_26\backtests\<run-name>" `
  --parameter strategy-profile v1_26 `
  --parameter initial-cash 2000 `
  --parameter security-leverage 5 `
  --parameter symbols-file data/custom/crypto-relative-momentum-v1-26/symbols.csv `
  --parameter membership-file data/custom/crypto-relative-momentum-v1-26/membership.csv `
  --parameter start-date 2024-01-01 `
  --parameter end-date 2026-06-06 `
  --parameter expected-orders-output-dir /Results `
  --verbose
```

如果需要下载镜像或数据，可按本机网络情况设置代理：

```powershell
$env:HTTP_PROXY='http://127.0.0.1:7890'
$env:HTTPS_PROXY='http://127.0.0.1:7890'
$env:NO_PROXY='localhost,127.0.0.1,::1'
```

## 未完成事项

- Binance USD-M 手续费模型。
- 资金费入账模型。
- 真实数量精度、最小数量、最小名义金额和杠杆规则。
- paper/live 状态持久化。
- `OnOrderEvent` 审计事实设计。
- testnet 和小资金 live 验收流程。
