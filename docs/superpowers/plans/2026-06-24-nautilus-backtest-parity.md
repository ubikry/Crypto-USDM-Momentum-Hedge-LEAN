# Nautilus 回测一致性实施计划

> **给 agentic workers 的要求：** 必须使用 `superpowers:subagent-driven-development`（推荐）或 `superpowers:executing-plans` 按任务逐项执行本计划。步骤使用 checkbox（`- [ ]`）跟踪。

**目标：** 让真实数据上的 NautilusTrader 回测，在策略决策、目标权重、订单意图和主要回测结果上，与现有 v1.26 隔离回测保持一致。

**架构：** 现有 v1.26 策略逻辑仍然是唯一策略真源。Nautilus 负责 catalog 数据、bar 事件、订单/成交/仓位事件和执行审计。新增确定性的数据构建器和分层对账报告，确保每个差异都能定位到数据、交易池、时间触发、目标生成或执行模型。

**技术栈：** Python、pandas、pytest、NautilusTrader `ParquetDataCatalog` / `BacktestNode`、Binance 市场数据服务、现有 `lean_projects.crypto_relative_momentum_v1_26` 模块。

---

## 当前状态

- Nautilus 策略包装层已在 `lean_projects/crypto_relative_momentum_v1_26/nautilus_validation.py` 中实现。
- 本地 kline parquet 到 Nautilus catalog 的准备能力已在 `lean_projects/crypto_relative_momentum_v1_26/nautilus_validation_cli.py` 中实现。
- synthetic Nautilus BacktestNode smoke 已跑通 native order/fill/position 事件链。
- 市值 export API 已验证可用，推荐参数为 `asset_scope=pure_crypto`、`data_status=ok`、`require_positive_market_cap=true`。
- 本仓库中还没有生成真实的 2020 至今 kline catalog 和市值 membership。

## 一致性定义

一致性分层验收，不直接用最终收益率做唯一判断：

1. **数据一致性：** 现有隔离回测和 Nautilus 使用相同 symbol、timestamp、close、quote volume、funding 默认值和 membership 生效窗口。
2. **信号一致性：** 每个调仓时间点的多空候选、排序和目标权重一致。
3. **订单意图一致性：** target-to-current diff 和 order intent 在配置容差内一致。
4. **组合结果一致性：** 在已知执行模型差异被解释或消除后，权益曲线和主要指标在容差内一致。

初始容差：

- close / quote volume：按源数据精度 round 后完全一致。
- target weight：绝对误差 `1e-12`。
- 订单 notional / quantity：按 instrument 精度容忍。
- equity / PnL：先比较无手续费 gross 路径，再比较启用手续费路径。

---

## 任务 1：增加市值 Membership Builder

**文件：**
- 新建：`lean_projects/crypto_relative_momentum_v1_26/membership_builder.py`
- 修改：`lean_projects/crypto_relative_momentum_v1_26/nautilus_validation_cli.py`
- 测试：`tests/lean_projects/test_membership_builder.py`

- [ ] **步骤 1：先写 export CSV 到 membership 的失败测试**

测试 market-cap export 行可以生成如下 membership：

```csv
symbol,effective_start,effective_end,eligible,TopN,snapshot_time_utc,market_cap_usd,market_cap_rank
BTCUSDT,2020-01-01T00:00:00Z,2020-07-01T00:00:00Z,true,80,2020-01-01T00:00:00Z,130394101536,1
```

测试必须验证：

- 接受 `asset_scope=pure_crypto` 风格的数据。
- 只选择 `market_cap_rank <= TopN`。
- `symbol` 必须匹配 `^[A-Z0-9]+USDT$`。
- 排除 `market_cap_usd <= 0`。
- `universe_is_exact_for_date` 必须为 true。
- `effective_end` 是下一个 snapshot date，最后一段使用请求的 end 边界。

运行：

```powershell
python -m pytest tests\lean_projects\test_membership_builder.py -q
```

实现前预期：失败，因为 `membership_builder.py` 还不存在。

- [ ] **步骤 2：实现 builder**

实现函数：

```python
def build_membership_from_market_cap_export(
    market_caps: pd.DataFrame,
    top_n: int,
    end: pd.Timestamp,
) -> pd.DataFrame:
    ...

def fetch_market_cap_export_csv(
    base_url: str,
    market: str,
    start: str,
    end: str,
    frequency: str,
) -> pd.DataFrame:
    ...
```

默认 API 参数：

```text
market=futures_usdt_perpetual
frequency=semiannual
asset_scope=pure_crypto
data_status=ok
require_positive_market_cap=true
format=csv
```

- [ ] **步骤 3：增加 CLI 模式**

增加 CLI 参数：

```text
--prepare-membership-only
--market-cap-base-url
--membership-top-n
--membership-frequency
--membership-output
```

默认输出：

```text
reports/nautilus_membership/membership.csv
```

- [ ] **步骤 4：验证**

运行：

```powershell
python -m pytest tests\lean_projects\test_membership_builder.py tests\lean_projects\test_nautilus_validation_cli.py -q
```

验收：全部测试通过。

---

## 任务 2：生成真实数据产物

**文件：**
- 输出：`reports/nautilus_catalog_2020_now/catalog/`
- 输出：`reports/nautilus_catalog_2020_now/catalog-manifest.csv`
- 输出：`reports/nautilus_membership_2020_now/membership.csv`
- 输出：`reports/nautilus_data_readiness/data-readiness.csv`

- [ ] **步骤 1：从真实 kline 构建 Nautilus catalog**

数据仓库提供 kline parquet 后运行：

```powershell
python scripts\run_nautilus_validation_backtest.py `
  --prepare-catalog-only `
  --raw-klines-dir <KLINE_PARQUET_DIR> `
  --report-dir reports\nautilus_catalog_2020_now `
  --nautilus-catalog-dir reports\nautilus_catalog_2020_now\catalog `
  --start 2020-01-01T00:00:00Z `
  --end 2026-06-20T00:00:00Z `
  --symbol-limit 0
```

- [ ] **步骤 2：构建 membership**

运行：

```powershell
python scripts\run_nautilus_validation_backtest.py `
  --prepare-membership-only `
  --market-cap-base-url http://72.60.104.97:5006 `
  --membership-top-n 80 `
  --membership-frequency semiannual `
  --start 2020-01-01T00:00:00Z `
  --end 2026-06-20T00:00:00Z `
  --report-dir reports\nautilus_membership_2020_now
```

- [ ] **步骤 3：增加数据准备度报告**

生成一份报告，合并检查：

- catalog symbols
- membership symbols
- 缺失 kline 的 symbols
- 被移除的非标准 symbols
- 每个 symbol 的第一根/最后一根 kline 时间
- 每个 TopN 的 membership window

验收：

- 每个 `eligible=true` 的 membership symbol 都有对应 effective window 的本地 kline，或者在报告中明确列出缺失。
- 没有非 ASCII symbol 进入 membership。
- 没有 stablecoin / tokenized gold 资产进入 membership。

---

## 任务 3：用同一份输入跑隔离回测基线

**文件：**
- 修改：`lean_projects/crypto_relative_momentum_v1_26/data_loader.py`
- 输出：`reports/parity_baseline_isolated/`
- 测试：`tests/lean_projects/test_lean_v1_26_data_loader.py`

- [ ] **步骤 1：允许显式传入数据路径**

确认 `load_project_market_data(...)` 可以接受：

```text
universe_file
membership_file
raw_klines_dir
```

如果还不支持 `raw_klines_dir`，先加测试，再实现。

- [ ] **步骤 2：运行隔离回测基线**

使用同一份真实 kline parquet 和生成的 membership，运行现有 internal validation backtest。

验收：

- 隔离回测报告能写出 decisions 和 orders。
- symbol universe 数量与过滤后的 membership 一致。
- 没有使用 synthetic fallback 数据。

---

## 任务 4：用同一份输入跑 Nautilus 回测

**文件：**
- 修改：`lean_projects/crypto_relative_momentum_v1_26/nautilus_validation_cli.py`
- 输出：`reports/parity_nautilus_real/`
- 测试：`tests/lean_projects/test_nautilus_validation_cli.py`

- [ ] **步骤 1：Nautilus backtest 支持显式 membership 文件**

如果缺失，增加 CLI 参数：

```text
--membership-file
--use-existing-catalog
```

回测命令不能在运行时重新生成 membership。

- [ ] **步骤 2：运行 Nautilus simulated execution**

运行：

```powershell
python scripts\run_nautilus_validation_backtest.py `
  --engine nautilus `
  --nautilus-catalog-dir reports\nautilus_catalog_2020_now\catalog `
  --membership-file reports\nautilus_membership_2020_now\membership.csv `
  --report-dir reports\parity_nautilus_real `
  --start 2020-01-01T00:00:00Z `
  --end 2026-06-20T00:00:00Z `
  --execution-mode simulated `
  --symbol-limit 0 `
  --runtime-mode backtest
```

验收：

- Nautilus `BacktestNode` 能加载 catalog bars 和 instruments。
- 策略能收到完整 bar batch。
- decision count 与隔离回测基线一致。

---

## 任务 5：构建分层对账报告

**文件：**
- 新建：`lean_projects/crypto_relative_momentum_v1_26/parity_report.py`
- 新建：`scripts/run_nautilus_parity_report.py`
- 测试：`tests/lean_projects/test_nautilus_parity_report.py`
- 输出：`reports/parity_comparison/`

- [ ] **步骤 1：对比 decisions**

按以下字段对比：

```text
timestamp
symbol
target_weight
side
reason/status
```

- [ ] **步骤 2：对比 order intents**

按以下字段对比：

```text
timestamp
symbol
side
target_weight
previous_weight
price
quantity/notional
```

- [ ] **步骤 3：对比 summary**

写出：

```text
parity-summary.csv
parity-decision-diff.csv
parity-order-diff.csv
parity-data-diff.csv
README.md
```

验收：

- 如果存在 mismatch，报告能指出第一个不一致的 timestamp 和类别。
- 不需要手工翻日志才能定位差异来源。

---

## 任务 6：按固定顺序解决 Mismatch

差异解决顺序：

1. 数据 timestamp / timezone / interval 边界。
2. 缺失 symbol 或 kline 覆盖问题。
3. membership 生效窗口。
4. quote volume 字段口径。
5. funding 默认值。
6. rebalance trigger 时间。
7. target weight round / precision。
8. execution precision / fee model。

不要在数据一致性和信号一致性干净之前调整 execution。

验收：

- data parity 通过。
- signal parity 通过。
- execution intent parity 通过。
- portfolio parity 中的差异要么被解释为已知执行模型差异，要么通过对齐 simulated execution model 消除。

---

## 任务 7：提升到 Nautilus Native Execution 回测

**文件：**
- 现有：`lean_projects/crypto_relative_momentum_v1_26/nautilus_validation.py`
- 输出：`reports/parity_nautilus_native/`

- [ ] **步骤 1：运行 native HEDGING 模式**

使用：

```text
--execution-mode native
--submit-native-orders
--oms-type HEDGING
```

- [ ] **步骤 2：验证审计文件**

检查：

```text
execution-audit/order_events.csv
execution-audit/position_events.csv
```

验收：

- 存在 `OrderSubmitted`、`OrderFilled` 和 `PositionOpened`。
- native order/fill/position 数量与 simulated order intents 在 precision 规则后保持一致。

---

## 最终验收标准

完成标准：

- 已生成 2020 至今所选 universe 的真实 kline catalog。
- 已生成 2020 至今 TopN 市值 membership。
- 隔离回测基线使用同一份输入跑通。
- Nautilus simulated backtest 使用同一份输入跑通。
- parity report 在 target-weight 层面没有未解释 mismatch。
- Nautilus native execution backtest 能生成可审计的 order/fill/position 事件。
- 相关测试全部通过：

```powershell
python -m pytest tests\lean_projects -q --tb=short -ra
python -m pytest tests\lean_workspace -q --tb=short -ra
```
