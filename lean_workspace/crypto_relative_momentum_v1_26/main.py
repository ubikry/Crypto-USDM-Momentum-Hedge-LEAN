from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

try:
    from AlgorithmImports import QCAlgorithm, Resolution
except ImportError:  # pragma: no cover - local pytest fallback

    class QCAlgorithm:  # type: ignore[no-redef]
        pass

    class Resolution:  # type: ignore[no-redef]
        Hour = "Hour"

try:
    from .custom_data import CrmUsdmHourlyBar, UTC_DATA_TIMEZONE
    from .framework_models import (
        V126AlgorithmFrameworkContext,
        V126PortfolioConstructionModel,
        V126RelativeMomentumAlphaModel,
        V126RiskManagementModel,
        iter_usdm_hourly_bars,
        load_membership_csv,
        load_symbols_file,
        make_execution_model,
        make_static_universe_model,
    )
    from .profile import get_strategy_profile
    from .time_model import normalize_utc
except ImportError:  # pragma: no cover - LEAN project-local imports
    from custom_data import CrmUsdmHourlyBar, UTC_DATA_TIMEZONE
    from framework_models import (
        V126AlgorithmFrameworkContext,
        V126PortfolioConstructionModel,
        V126RelativeMomentumAlphaModel,
        V126RiskManagementModel,
        iter_usdm_hourly_bars,
        load_membership_csv,
        load_symbols_file,
        make_execution_model,
        make_static_universe_model,
    )
    from profile import get_strategy_profile
    from time_model import normalize_utc


class CryptoRelativeMomentumV126LeanAlgorithm(QCAlgorithm):
    """LEAN Algorithm Framework entrypoint for CRM v1.26."""

    framework_context: V126AlgorithmFrameworkContext
    membership: pd.DataFrame

    def Initialize(self) -> None:  # noqa: N802 - LEAN API
        profile = get_strategy_profile(self._parameter("strategy-profile", "v1_26"))

        if hasattr(self, "SetTimeZone"):
            self.SetTimeZone("Asia/Shanghai")
        if hasattr(self, "SetStartDate"):
            start = normalize_utc(self._parameter("start-date", "2024-01-01"))
            self.SetStartDate(start.year, start.month, start.day)
        if hasattr(self, "SetEndDate"):
            end = normalize_utc(self._parameter("end-date", "2026-06-06"))
            self.SetEndDate(end.year, end.month, end.day)
        if hasattr(self, "SetCash"):
            self.SetCash(float(self._parameter("initial-cash", "2000")))

        self.membership = load_membership_csv(self._parameter("membership-file", ""))
        symbols = load_symbols_file(self._parameter("symbols-file", ""))
        security_leverage = float(self._parameter("security-leverage", "5"))
        symbol_objects: dict[str, object] = {}
        for symbol in symbols:
            if hasattr(self, "AddData"):
                security = self.AddData(CrmUsdmHourlyBar, symbol, Resolution.Hour, UTC_DATA_TIMEZONE)
                set_leverage = getattr(security, "SetLeverage", None)
                if callable(set_leverage):
                    set_leverage(security_leverage)
                symbol_objects[symbol] = getattr(security, "Symbol", symbol)
            else:
                symbol_objects[symbol] = symbol

        self.framework_context = V126AlgorithmFrameworkContext(
            membership=self.membership,
            symbols=symbols,
            symbol_objects=symbol_objects,
            profile=profile,
        )
        self._configure_framework_models(list(symbol_objects.values()))

        self._debug(f"v1.26 Algorithm Framework initialized with {len(symbols)} symbols.")

    def _configure_framework_models(self, symbol_objects: list[object]) -> None:
        self._call_framework_method("AddUniverseSelection", "SetUniverseSelection", make_static_universe_model(symbol_objects))
        self._call_framework_method("AddAlpha", "SetAlpha", V126RelativeMomentumAlphaModel(self.framework_context))
        self._call_framework_method("SetPortfolioConstruction", "AddPortfolioConstruction", V126PortfolioConstructionModel(self.framework_context))
        self._call_framework_method("AddRiskManagement", "SetRiskManagement", V126RiskManagementModel(self.framework_context))
        self._call_framework_method("SetExecution", "AddExecution", make_execution_model(self.framework_context))

    def _call_framework_method(self, preferred_name: str, fallback_name: str, model: object) -> None:
        method = getattr(self, preferred_name, None) or getattr(self, fallback_name, None)
        if callable(method):
            method(model)

    def OnEndOfAlgorithm(self) -> None:  # noqa: N802 - LEAN API
        context = getattr(self, "framework_context", None)
        self._export_expected_orders(context)
        self._log(
            "v1.26 Algorithm Framework summary: "
            f"bars_seen={getattr(context, 'bars_seen', 0)}, "
            f"rebalance_calls={getattr(context, 'rebalance_calls', 0)}, "
            f"ready_rebalances={getattr(context, 'ready_rebalances', 0)}, "
            f"submitted_changes={getattr(context, 'submitted_changes', 0)}, "
            f"last_rebalance_now={getattr(context, 'last_rebalance_now', None)}, "
            f"last_rebalance_signal={getattr(context, 'last_rebalance_signal', None)}, "
            f"latest_target_count={len(getattr(context, 'latest_targets', {}))}, "
            f"stop_event_count={len(getattr(getattr(context, 'core_risk', None), 'stop_events', []))}, "
            f"decision_status_counts={getattr(context, 'decision_status_counts', {})}, "
            f"decision_message_counts={getattr(context, 'decision_message_counts', {})}, "
            f"latest_decision={getattr(getattr(context, 'core_alpha', None), 'latest_decision', {})}"
        )

    def _export_expected_orders(self, context: object) -> None:
        rows = list(getattr(context, "expected_order_rows", []) or [])
        if not rows:
            return
        output_dir = self._expected_orders_output_dir()
        if output_dir is None:
            return
        output_dir.mkdir(parents=True, exist_ok=True)
        output = output_dir / "expected-orders.csv"
        pd.DataFrame(rows).to_csv(output, index=False, encoding="utf-8-sig")
        self._log(f"v1.26 expected orders exported: {output}")

    def _expected_orders_output_dir(self) -> Path | None:
        configured = self._parameter("expected-orders-output-dir", "")
        if configured:
            return Path(configured)
        results_dir = Path("/Results")
        if results_dir.exists():
            return results_dir
        return None

    def _parameter(self, name: str, default: str) -> str:
        getter = getattr(self, "GetParameter", None)
        if getter is None:
            return default
        value = getter(name)
        return str(value) if value not in [None, ""] else default

    def _debug(self, message: str) -> None:
        if hasattr(self, "Debug"):
            self.Debug(message)

    def _log(self, message: str) -> None:
        if hasattr(self, "Log"):
            self.Log(message)
        else:
            self._debug(message)


Algorithm = CryptoRelativeMomentumV126LeanAlgorithm
