# LEAN Algorithm Framework v1.26 回测报告

## 结论摘要

- LEAN Engine 状态：Completed
- 期末权益：5691.02，总收益：184.551%，年化收益：53.732%，最大回撤：15.600%，夏普：1.705
- 订单事件：10516；唯一订单：5258
- 这份报告来自 LEAN Engine 原生结果 JSON 和订单事件文件，不参与策略计算。

## 与旧研究层回测的关系

旧研究层回测最终净值 3.107846084148349，总收益 2.107846084148349，年化收益 0.5943721802947117，夏普 1.914089431856468，最大回撤 -0.1334658696065154。

当前已验证的是 AF 目标权重对齐：同一信号时间、同一候选池下，目标权重最大差异为 0。但 LEAN Engine 资金曲线与旧研究层回测不一致，主要差异来自执行层与 LEAN 证券模型：整数数量、最小订单检查、保证金/杠杆模型、手续费和资金费处理口径仍未完全建模。

报告中的权益曲线、年度和季度分段时间统一显示为 Asia/Shanghai。

## 核心指标

| 项目 | 数值 |
| --- | --- |
| 状态 | Completed |
| 策略参数 | v1_26 |
| 初始资金 | 2000 |
| 期末权益 | 5691.02 |
| 总收益 | 184.551% |
| 年化收益 | 53.732% |
| 最大回撤 | 15.600% |
| 夏普 | 1.705 |
| Sortino | 2.729 |
| 总订单数 | 5258 |
| 手续费 | $0.00 |
| 成交量 | $919,551.81 |
| 权益曲线点数 | 4438 |
| 回测开始 | 2024-01-01T00:00:00Z |
| 回测结束 | 2026-06-06T23:59:59Z |
| 运行开始 | 2026-06-15T23:46:25Z |
| 运行结束 | 2026-06-16T00:30:22Z |

## 年度表现

| 年份 | 开始时间 | 结束时间 | 期初权益 | 期末权益 | 收益率 | 最大回撤 |
| --- | --- | --- | --- | --- | --- | --- |
| 2024 | 2024-01-01T00:00:00+08:00 | 2024-12-31T21:00:00+08:00 | 2000.0 | 2453.8601 | 22.69% | -7.48% |
| 2025 | 2025-01-01T00:00:00+08:00 | 2025-12-31T21:00:00+08:00 | 2442.521 | 4250.1937 | 74.01% | -15.63% |
| 2026 | 2026-01-01T00:00:00+08:00 | 2026-06-06T14:00:00+08:00 | 4207.8923 | 5691.0214 | 35.25% | -13.34% |

## 季度表现

| 季度 | 开始时间 | 结束时间 | 期初权益 | 期末权益 | 收益率 | 最大回撤 |
| --- | --- | --- | --- | --- | --- | --- |
| 2024Q1 | 2024-01-01T00:00:00+08:00 | 2024-03-31T21:00:00+08:00 | 2000.0 | 2000.0 | 0.00% | 0.00% |
| 2024Q2 | 2024-04-01T00:00:00+08:00 | 2024-06-30T21:00:00+08:00 | 2000.0 | 2000.0 | 0.00% | 0.00% |
| 2024Q3 | 2024-07-01T00:00:00+08:00 | 2024-09-30T21:00:00+08:00 | 2000.0 | 2000.0 | 0.00% | 0.00% |
| 2024Q4 | 2024-10-01T00:00:00+08:00 | 2024-12-31T21:00:00+08:00 | 2000.0 | 2453.8601 | 22.69% | -7.48% |
| 2025Q1 | 2025-01-01T00:00:00+08:00 | 2025-03-31T21:00:00+08:00 | 2442.521 | 3197.5658 | 30.91% | -6.62% |
| 2025Q2 | 2025-04-01T00:00:00+08:00 | 2025-06-30T21:00:00+08:00 | 3221.1127 | 3754.6742 | 16.56% | -8.37% |
| 2025Q3 | 2025-07-01T00:00:00+08:00 | 2025-09-30T21:00:00+08:00 | 3760.2394 | 3915.4795 | 4.13% | -13.56% |
| 2025Q4 | 2025-10-01T00:00:00+08:00 | 2025-12-31T21:00:00+08:00 | 3910.7958 | 4250.1937 | 8.68% | -7.66% |
| 2026Q1 | 2026-01-01T00:00:00+08:00 | 2026-03-31T21:00:00+08:00 | 4207.8923 | 4676.1474 | 11.13% | -9.28% |
| 2026Q2 | 2026-04-01T00:00:00+08:00 | 2026-06-06T14:00:00+08:00 | 4737.2915 | 5691.0214 | 20.13% | -10.31% |

## 年度对比

| 年份 | 旧研究层收益 | 旧研究层最大回撤 | LEAN收益 | LEAN最大回撤 | 收益差异 | 回撤差异 |
| --- | --- | --- | --- | --- | --- | --- |
| 2024 | 0.2438022755681537 | -0.060706757796484 | 0.22693005 | -0.07477219124374113 | -0.01687222556815371 | -0.01406543344725713 |
| 2025 | 0.8884821694156622 | -0.1334658696065177 | 0.7400848140097873 | -0.15627900148036455 | -0.14839735540587484 | -0.022813131873846842 |
| 2026 | 0.3231079122441194 | -0.1326989869203918 | 0.35246365502272936 | -0.13335909133775747 | 0.029355742778609972 | -0.0006601044173656645 |

## 季度对比

| 季度 | 旧研究层收益 | 旧研究层最大回撤 | LEAN收益 | LEAN最大回撤 | 收益差异 | 回撤差异 |
| --- | --- | --- | --- | --- | --- | --- |
| 2024Q1 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| 2024Q2 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| 2024Q3 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| 2024Q4 | 0.2438022755681537 | -0.060706757796484 | 0.22693005 | -0.07477219124374113 | -0.01687222556815371 | -0.01406543344725713 |
| 2025Q1 | 0.2903684614505462 | -0.0759481358924841 | 0.30912520301770163 | -0.06619531111364507 | 0.018756741567155455 | 0.009752824778839028 |
| 2025Q2 | 0.2024190059767543 | -0.0774912059349899 | 0.16564508904019393 | -0.08367964857841415 | -0.036773916936560375 | -0.006188442643424247 |
| 2025Q3 | 0.0470882184197753 | -0.1323036206543992 | 0.041284632036992175 | -0.13559161216173465 | -0.005803586382783124 | -0.0032879915073354415 |
| 2025Q4 | 0.1624118901508371 | -0.0890910639314105 | 0.08678486869603375 | -0.07660386723106338 | -0.07562702145480335 | 0.01248719670034712 |
| 2026Q1 | 0.0598421060439411 | -0.1077528466451632 | 0.11128020077890288 | -0.09275932223227179 | 0.05143809473496178 | 0.01499352441289141 |
| 2026Q2 | 0.2484009690678068 | -0.0975665274515361 | 0.20132387884511638 | -0.10305824242110007 | -0.04707709022269041 | -0.0054917149695639655 |

## 订单事件摘要

| 项目 | 数值 |
| --- | --- |
| 订单事件数 | 10516 |
| 唯一订单数 | 5258 |
| 成交事件数 | 5258 |
| 状态: filled | 5258 |
| 状态: submitted | 5258 |
| 方向: buy | 4934 |
| 方向: sell | 5582 |

## 日志诊断

| 日志 | 项目 | 次数 |
| --- | --- | --- |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-log.txt | 订单错误 | 0 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-log.txt | 无法提交订单 | 0 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-log.txt | 最小订单提示 | 1 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-log.txt | LEAN分析器异常 | 0 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-log.txt | Python关闭超时 | 0 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-log.txt | 执行安全超时 | 0 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-log.txt | map文件缺失 | 0 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-log.txt | 利率文件缺失 | 0 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\log.txt | 订单错误 | 0 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\log.txt | 无法提交订单 | 0 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\log.txt | 最小订单提示 | 1 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\log.txt | LEAN分析器异常 | 1 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\log.txt | Python关闭超时 | 1 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\log.txt | 执行安全超时 | 3 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\log.txt | map文件缺失 | 2 |
| D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\log.txt | 利率文件缺失 | 1 |

## 源文件

- 结果 JSON：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797.json`
- 订单事件：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-order-events.json`
- 算法日志：`D:\codes\BTC\Crypto-Relative-Momentum-Hedge\.worktrees\lean-v1-26-parity\lean_workspace\crypto_relative_momentum_v1_26\backtests\af_full_2024_2026_time_gate_20260616\1121220797-log.txt`
