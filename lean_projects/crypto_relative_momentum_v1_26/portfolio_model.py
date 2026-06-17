from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class V126PortfolioConstructionModel:
    rebalance_timezone: str = "Asia/Shanghai"
    rebalance_anchor_hour: int = 9
    rebalance_frequency_hours: int = 24
    entry_vol_window_hours: int = 24
    entry_vol_quantile: float = 0.95
    entry_block_hours: int = 24

    def build_planned_weights(self, signal_weights: pd.DataFrame) -> pd.DataFrame:
        return apply_rebalance_schedule(
            signal_weights=signal_weights,
            rebalance_timezone=self.rebalance_timezone,
            rebalance_anchor_hour=self.rebalance_anchor_hour,
            rebalance_frequency_hours=self.rebalance_frequency_hours,
        )

    def apply_entry_filter(self, close: pd.DataFrame, base_weights: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
        return apply_entry_volatility_filter(
            close=close,
            base_weights=base_weights,
            window_hours=self.entry_vol_window_hours,
            quantile=self.entry_vol_quantile,
            block_hours=self.entry_block_hours,
        )


def apply_rebalance_schedule(
    signal_weights: pd.DataFrame,
    rebalance_timezone: str,
    rebalance_anchor_hour: int,
    rebalance_frequency_hours: int,
) -> pd.DataFrame:
    if signal_weights.empty:
        return signal_weights.copy()
    sampled = pd.DataFrame(np.nan, index=signal_weights.index, columns=signal_weights.columns)
    for timestamp in signal_weights.index:
        execution_time = pd.Timestamp(timestamp)
        if not is_scheduled_rebalance_time(
            execution_time,
            rebalance_timezone=rebalance_timezone,
            rebalance_anchor_hour=rebalance_anchor_hour,
            rebalance_frequency_hours=rebalance_frequency_hours,
        ):
            continue
        signal_time = normalize_utc(execution_time) - pd.Timedelta(hours=1)
        if signal_time in signal_weights.index:
            sampled.loc[execution_time] = signal_weights.loc[signal_time]
    return sampled.ffill().fillna(0.0)


def apply_entry_volatility_filter(
    close: pd.DataFrame,
    base_weights: pd.DataFrame,
    window_hours: int,
    quantile: float,
    block_hours: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    base_weights = base_weights.reindex(index=close.index, columns=close.columns, fill_value=0.0)
    returns = close.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    volatility = returns.rolling(window_hours, min_periods=window_hours).std().shift(1)
    thresholds = volatility.quantile(quantile, axis=1)
    high_vol = volatility.ge(thresholds, axis=0).fillna(False).to_numpy(dtype=bool)

    timestamps = base_weights.index
    symbols = base_weights.columns.tolist()
    base_values = base_weights.to_numpy(dtype=float)
    realized_values = np.zeros_like(base_values)
    side_cooldown_until = np.zeros((len(symbols), 2), dtype=int)
    previous_weights = np.zeros(len(symbols), dtype=float)
    entry_rows: list[dict[str, object]] = []

    for row_index, timestamp in enumerate(timestamps):
        target = base_values[row_index].copy()
        desired_side = np.sign(target)
        previous_side = np.sign(previous_weights)
        new_entry = (desired_side != 0.0) & (desired_side != previous_side)
        cooldown_block = build_entry_side_cooldown_mask(row_index, desired_side, side_cooldown_until)
        entry_block = new_entry & high_vol[row_index]
        blocked = new_entry & (cooldown_block | entry_block)
        for symbol_index in np.where(new_entry & entry_block & ~cooldown_block)[0]:
            entry_rows.append(
                {
                    "时间": timestamp,
                    "合约": symbols[symbol_index],
                    "方向": "多头" if desired_side[symbol_index] > 0.0 else "空头",
                    "过滤原因": "开仓前波动率过高",
                    "原目标权重": float(target[symbol_index]),
                }
            )
            set_entry_side_cooldown(
                side_cooldown_until,
                symbol_index,
                desired_side[symbol_index],
                row_index + block_hours,
            )
        target[blocked] = 0.0
        realized_values[row_index] = target
        previous_weights = target

    return pd.DataFrame(realized_values, index=timestamps, columns=symbols), pd.DataFrame(entry_rows)


def build_entry_side_cooldown_mask(row_index: int, desired_side: np.ndarray, side_cooldown_until: np.ndarray) -> np.ndarray:
    long_block = (desired_side > 0.0) & (row_index < side_cooldown_until[:, 0])
    short_block = (desired_side < 0.0) & (row_index < side_cooldown_until[:, 1])
    return long_block | short_block


def set_entry_side_cooldown(
    side_cooldown_until: np.ndarray,
    symbol_index: int,
    side: float,
    cooldown_until_index: int,
) -> None:
    side_column = 0 if side > 0.0 else 1
    side_cooldown_until[symbol_index, side_column] = max(
        side_cooldown_until[symbol_index, side_column],
        cooldown_until_index,
    )


def is_scheduled_rebalance_time(
    timestamp: pd.Timestamp,
    rebalance_timezone: str,
    rebalance_anchor_hour: int,
    rebalance_frequency_hours: int,
) -> bool:
    local = normalize_utc(timestamp).tz_convert(rebalance_timezone)
    if local.minute != 0 or local.second != 0 or local.microsecond != 0:
        return False
    anchor = local.normalize() + pd.Timedelta(hours=rebalance_anchor_hour)
    hours_from_anchor = int((local - anchor) / pd.Timedelta(hours=1))
    return hours_from_anchor % rebalance_frequency_hours == 0


def normalize_utc(value: pd.Timestamp) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")
