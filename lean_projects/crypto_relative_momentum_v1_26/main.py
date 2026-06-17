from __future__ import annotations

import pandas as pd

from .lean_bridge import LeanMarketState, LeanTargetExecutor, V126LeanBridge
from .strategy_runtime import V126BacktestRunner, build_v1_26_runner

try:
    from AlgorithmImports import QCAlgorithm
except ImportError:  # pragma: no cover - only used outside LEAN runtime
    class QCAlgorithm:  # type: ignore[no-redef]
        pass


class CryptoRelativeMomentumV126Algorithm(QCAlgorithm):
    """LEAN 入口保持轻量，策略语义由同目录的模型和 runner 承担。"""

    strategy_runner: V126BacktestRunner
    market_state: LeanMarketState
    target_executor: LeanTargetExecutor
    membership: pd.DataFrame

    def Initialize(self) -> None:  # noqa: N802 - LEAN requires this method name.
        self.strategy_runner = build_v1_26_runner()
        self.market_state = LeanMarketState()
        self.target_executor = LeanTargetExecutor()
        self.membership = pd.DataFrame()
        if hasattr(self, "SetTimeZone"):
            self.SetTimeZone("Asia/Shanghai")
        if hasattr(self, "SetCash"):
            self.SetCash(2000)
        self._schedule_rebalance()
        if hasattr(self, "Debug"):
            self.Debug("Crypto Relative Momentum Hedge v1.26 strategy runner initialized.")

    def OnData(self, data: object) -> None:  # noqa: N802 - LEAN requires this method name.
        self.market_state.update_from_slice(data, self._algorithm_time_utc())
        return None

    def Rebalance(self) -> None:  # noqa: N802 - LEAN scheduled callback.
        decision = V126LeanBridge(
            runner=self.strategy_runner,
            membership=self.membership,
        ).build_decision(self.market_state, self._algorithm_time_utc())
        if decision.status != "ready":
            self._debug(f"v1.26 rebalance skipped: {decision.message}")
            return
        submitted = self.target_executor.execute(self, decision.targets)
        self._debug(
            "v1.26 rebalance submitted "
            f"{submitted} target changes at {decision.algorithm_time_utc.isoformat()} "
            f"from signal {decision.signal_time_utc.isoformat()}"
        )

    def SetMembership(self, membership: pd.DataFrame) -> None:  # noqa: N802 - test and local bootstrap hook.
        self.membership = membership.copy()

    def _schedule_rebalance(self) -> None:
        schedule = getattr(self, "Schedule", None)
        date_rules = getattr(self, "DateRules", None)
        time_rules = getattr(self, "TimeRules", None)
        if schedule is None or date_rules is None or time_rules is None:
            return
        schedule.On(date_rules.EveryDay(), time_rules.At(9, 0), self.Rebalance)

    def _algorithm_time_utc(self) -> pd.Timestamp:
        value = getattr(self, "Time", None)
        if value is not None:
            timestamp = pd.Timestamp(value)
            if timestamp.tzinfo is None:
                return timestamp.tz_localize("UTC")
            return timestamp.tz_convert("UTC")
        latest = self.market_state.latest_time
        if latest is not None:
            return latest
        return pd.Timestamp.utcnow()

    def _debug(self, message: str) -> None:
        if hasattr(self, "Debug"):
            self.Debug(message)
