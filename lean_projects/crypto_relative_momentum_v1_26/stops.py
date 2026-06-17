from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .time_model import normalize_utc


@dataclass(frozen=True)
class StopEvaluation:
    events: pd.DataFrame
    cooldowns: dict[tuple[str, str], pd.Timestamp]


class NoStopModel:
    def evaluate(self, positions: pd.DataFrame, prices: pd.Series, timestamp: pd.Timestamp) -> StopEvaluation:
        return StopEvaluation(_empty_stop_events(), {})


class ShortFixedStopModel:
    def __init__(self, loss_threshold: float, cooldown: pd.Timedelta) -> None:
        self.loss_threshold = loss_threshold
        self.cooldown = cooldown

    def evaluate(self, positions: pd.DataFrame, prices: pd.Series, timestamp: pd.Timestamp) -> StopEvaluation:
        if positions.empty or prices.empty:
            return StopEvaluation(_empty_stop_events(), {})

        now = normalize_utc(timestamp)
        price_map = {str(symbol).upper(): float(price) for symbol, price in prices.dropna().items()}
        events: list[dict[str, object]] = []
        cooldowns: dict[tuple[str, str], pd.Timestamp] = {}
        for row in positions.to_dict(orient="records"):
            symbol = str(row["symbol"]).upper()
            side = str(row["side"]).lower()
            if side != "short" or symbol not in price_map:
                continue
            entry_price = float(row["entry_price"])
            trigger_price = price_map[symbol]
            loss_pct = trigger_price / entry_price - 1.0
            if loss_pct + 1e-12 < self.loss_threshold:
                continue
            cooldown_until = now + self.cooldown
            cooldowns[(symbol, "short")] = cooldown_until
            events.append(
                {
                    "trigger_time_utc": now.isoformat(),
                    "symbol": symbol,
                    "side": "short",
                    "entry_price": entry_price,
                    "trigger_price": trigger_price,
                    "loss_pct": round(loss_pct, 12),
                    "cooldown_until_utc": cooldown_until.isoformat(),
                }
            )
        return StopEvaluation(pd.DataFrame(events) if events else _empty_stop_events(), cooldowns)


def _empty_stop_events() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "trigger_time_utc",
            "symbol",
            "side",
            "entry_price",
            "trigger_price",
            "loss_pct",
            "cooldown_until_utc",
        ]
    )
