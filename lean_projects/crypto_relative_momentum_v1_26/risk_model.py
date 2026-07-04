from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class V126RiskModel:
    fee_bps: float = 5.0
    symbol_stop_loss: float = -0.20
    symbol_cooldown_hours: int = 24

    def apply(self, close: pd.DataFrame, funding: pd.DataFrame, base_weights: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
        return simulate_short_stop_weights(
            close=close,
            funding=funding,
            base_weights=base_weights,
            fee_bps=self.fee_bps,
            symbol_stop_loss=self.symbol_stop_loss,
            symbol_cooldown_hours=self.symbol_cooldown_hours,
        )

    def evaluate(self, close: pd.DataFrame, funding: pd.DataFrame, weights: pd.DataFrame) -> pd.DataFrame:
        return evaluate_hourly_weights(close=close, funding=funding, weights=weights, fee_bps=self.fee_bps)


def simulate_short_stop_weights(
    close: pd.DataFrame,
    funding: pd.DataFrame,
    base_weights: pd.DataFrame,
    fee_bps: float,
    symbol_stop_loss: float,
    symbol_cooldown_hours: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    symbols = base_weights.columns.tolist()
    timestamps = base_weights.index
    base_values = base_weights.to_numpy(dtype=float)
    close_values = close.to_numpy(dtype=float)
    funding_values = funding.reindex(index=timestamps, columns=symbols, fill_value=0.0).to_numpy(dtype=float)
    asset_returns = close.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).fillna(0.0).to_numpy(
        dtype=float
    )
    fee_rate = fee_bps / 10_000.0
    realized_values = np.zeros_like(base_values)
    entry_price = np.full(len(symbols), np.nan)
    entry_index = np.full(len(symbols), -1, dtype=int)
    short_cooldown_until = np.full(len(symbols), -1, dtype=int)
    stop_rows: list[dict[str, object]] = []
    previous_weights = np.zeros(len(symbols), dtype=float)

    for row_index, timestamp in enumerate(timestamps):
        target = base_values[row_index].copy()
        short_blocked = (target < 0.0) & (row_index <= short_cooldown_until)
        target[short_blocked] = 0.0
        realized_values[row_index] = target

        current_side = np.sign(target)
        previous_side = np.sign(previous_weights)
        closed = current_side == 0.0
        changed_side = (current_side != 0.0) & (current_side != previous_side)
        if row_index == 0:
            open_price = close_values[row_index]
        else:
            open_price = close_values[row_index - 1].copy()
            invalid_open = np.isnan(open_price) | (open_price <= 0)
            open_price[invalid_open] = close_values[row_index][invalid_open]
        entry_price[closed] = np.nan
        entry_index[closed] = -1
        entry_price[changed_side] = open_price[changed_side]
        entry_index[changed_side] = row_index

        price_return = float(np.nansum(target * asset_returns[row_index]))
        funding_return = float(np.nansum(-(target * funding_values[row_index])))
        turnover = float(np.abs(target - previous_weights).sum())
        fee_cost = turnover * fee_rate
        _ = price_return + funding_return - fee_cost

        active = (current_side < 0.0) & ~np.isnan(entry_price) & (entry_price > 0.0)
        own_returns = np.full(len(symbols), np.nan)
        own_returns[active] = current_side[active] * (close_values[row_index][active] / entry_price[active] - 1.0)
        stopped_indices = np.where(active & (own_returns <= symbol_stop_loss))[0]
        for symbol_position in stopped_indices:
            cooldown_hours = max(symbol_cooldown_hours, 24)
            cooldown_until_index = min(row_index + cooldown_hours, len(timestamps))
            short_cooldown_until[symbol_position] = cooldown_until_index
            stop_rows.append(
                {
                    "触发时间": timestamp,
                    "合约": symbols[symbol_position],
                    "方向": "空头",
                    "入场时间": timestamps[entry_index[symbol_position]],
                    "入场价格": float(entry_price[symbol_position]),
                    "触发价格": float(close_values[row_index][symbol_position]),
                    "持仓自身价格收益率": float(own_returns[symbol_position]),
                    "阈值": symbol_stop_loss,
                    "权重": float(abs(target[symbol_position])),
                    "冷静期结束时间": timestamps[cooldown_until_index - 1]
                    if cooldown_until_index >= len(timestamps)
                    else timestamps[cooldown_until_index],
                }
            )
            entry_price[symbol_position] = np.nan
            entry_index[symbol_position] = -1

        previous_weights = target

    return pd.DataFrame(realized_values, index=timestamps, columns=symbols), pd.DataFrame(stop_rows)


def evaluate_hourly_weights(
    close: pd.DataFrame,
    funding: pd.DataFrame,
    weights: pd.DataFrame,
    fee_bps: float,
) -> pd.DataFrame:
    close = close.sort_index()
    weights = weights.reindex(index=close.index, columns=close.columns, fill_value=0.0)
    funding = funding.reindex(index=close.index, columns=close.columns, fill_value=0.0)
    asset_returns = close.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    position_weights = weights.shift(1).fillna(0.0)
    price_contribution = position_weights * asset_returns
    funding_contribution = -(position_weights * funding)
    turnover_by_symbol = weights.diff().abs()
    turnover_by_symbol.iloc[0] = weights.iloc[0].abs()
    fee_by_symbol = turnover_by_symbol * fee_bps / 10_000.0

    long_price_return = price_contribution.where(position_weights > 0.0, 0.0).sum(axis=1)
    short_price_return = price_contribution.where(position_weights < 0.0, 0.0).sum(axis=1)
    price_return = long_price_return + short_price_return
    funding_return = funding_contribution.sum(axis=1)
    fee_cost = fee_by_symbol.sum(axis=1)
    net_return = price_return + funding_return - fee_cost
    return pd.DataFrame(
        {
            "long_price_return": long_price_return,
            "short_price_return": short_price_return,
            "price_return": price_return,
            "funding_return": funding_return,
            "fee_cost": fee_cost,
            "net_return": net_return,
            "turnover": turnover_by_symbol.sum(axis=1),
            "gross_exposure": weights.abs().sum(axis=1),
            "net_exposure": weights.sum(axis=1),
            "equity": (1.0 + net_return).cumprod(),
        },
        index=close.index,
    )
