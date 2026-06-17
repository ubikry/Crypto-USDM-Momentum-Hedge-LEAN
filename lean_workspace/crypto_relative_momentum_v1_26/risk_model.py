from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

try:
    from .history_windows import normalize_symbol
    from .time_model import normalize_utc
except ImportError:  # pragma: no cover - LEAN project-local imports
    from history_windows import normalize_symbol
    from time_model import normalize_utc

try:
    from AlgorithmImports import PortfolioTarget, RiskManagementModel
except ImportError:  # pragma: no cover - local pytest fallback

    class RiskManagementModel:  # type: ignore[no-redef]
        pass

    @dataclass(frozen=True)
    class PortfolioTarget:  # type: ignore[no-redef]
        Symbol: object
        Quantity: float


class V126ShortFixedStopRiskManagementModel(RiskManagementModel):
    def __init__(self, stop_loss: float, cooldown_hours: int) -> None:
        self.stop_loss = float(stop_loss)
        self.cooldown_hours = int(cooldown_hours)
        self.entry_prices: dict[tuple[str, str], float] = {}
        self.entry_times: dict[tuple[str, str], pd.Timestamp] = {}
        self.latest_prices: dict[str, tuple[pd.Timestamp, float]] = {}
        self.cooldowns: dict[tuple[str, str], pd.Timestamp] = {}
        self.stop_events: list[dict[str, object]] = []

    def record_entry(self, symbol: str, side: str, entry_price: float, entry_time_utc: object) -> None:
        key = (normalize_symbol(symbol), side.lower())
        self.entry_prices[key] = float(entry_price)
        self.entry_times[key] = normalize_utc(entry_time_utc)

    def sync_target_entries(
        self,
        target_weights: dict[str, float],
        prices: dict[str, float],
        entry_time_utc: object,
    ) -> None:
        normalized_targets = {
            normalize_symbol(symbol): float(weight)
            for symbol, weight in target_weights.items()
            if abs(float(weight)) > 1e-12
        }
        desired_keys = {
            (symbol, "long" if weight > 0 else "short")
            for symbol, weight in normalized_targets.items()
        }
        for key in list(self.entry_prices):
            if key not in desired_keys:
                self.entry_prices.pop(key, None)
                self.entry_times.pop(key, None)
        normalized_prices = {normalize_symbol(symbol): float(price) for symbol, price in prices.items()}
        for symbol, weight in normalized_targets.items():
            side = "long" if weight > 0 else "short"
            key = (symbol, side)
            if key in self.entry_prices:
                continue
            price = normalized_prices.get(symbol)
            if price is None or price <= 0:
                continue
            self.record_entry(symbol, side=side, entry_price=price, entry_time_utc=entry_time_utc)

    def update_price(self, symbol: str, timestamp_utc: object, price: float) -> None:
        self.latest_prices[normalize_symbol(symbol)] = (normalize_utc(timestamp_utc), float(price))

    def is_in_cooldown(self, symbol: str, side: str, timestamp_utc: object) -> bool:
        cooldown_until = self.cooldowns.get((normalize_symbol(symbol), side.lower()))
        return cooldown_until is not None and normalize_utc(timestamp_utc) < cooldown_until

    def ManageRisk(self, algorithm: object, targets: object) -> list[object]:  # noqa: N802
        current_time = normalize_utc(getattr(algorithm, "UtcTime", pd.Timestamp.utcnow()))
        risk_targets: list[object] = []
        for (symbol, side), entry_price in list(self.entry_prices.items()):
            if side != "short":
                continue
            latest = self.latest_prices.get(symbol)
            if latest is None:
                continue
            trigger_time, trigger_price = latest
            loss_pct = trigger_price / entry_price - 1.0
            if loss_pct + 1e-12 < self.stop_loss:
                continue
            cooldown_until = current_time + pd.Timedelta(hours=self.cooldown_hours)
            self.cooldowns[(symbol, side)] = cooldown_until
            self.entry_prices.pop((symbol, side), None)
            self.entry_times.pop((symbol, side), None)
            self.stop_events.append(
                {
                    "trigger_time_utc": trigger_time.isoformat(),
                    "symbol": symbol,
                    "side": side,
                    "entry_price": float(entry_price),
                    "trigger_price": float(trigger_price),
                    "loss_pct": float(loss_pct),
                    "cooldown_until_utc": cooldown_until.isoformat(),
                }
            )
            risk_targets.append(PortfolioTarget(symbol, 0.0))
        return risk_targets
