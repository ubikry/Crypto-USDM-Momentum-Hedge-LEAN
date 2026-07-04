from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class V126SignalModel:
    market_top_n: int = 80
    liquidity_window_days: int = 300
    lookback_hours: int = 14 * 24
    rebalance_hours: int = 1
    top_n: int = 8
    gross_exposure: float = 1.0

    def build_hourly_diagnostics(
        self,
        close: pd.DataFrame,
        quote_volume: pd.DataFrame,
        membership: pd.DataFrame,
        daily_quote_volume: pd.DataFrame | None = None,
    ) -> "V126SignalDiagnostics":
        base_mask = close.notna().fillna(False)
        market_top = build_dynamic_universe_mask(
            index=close.index,
            symbols=close.columns,
            membership=filter_membership_top_n(membership, self.market_top_n),
        )
        rolling_daily_volume = build_rolling_average_daily_quote_volume(
            quote_volume,
            self.liquidity_window_days,
            daily_quote_volume=daily_quote_volume,
        ).reindex(close.index)
        market_hourly = market_top.reindex(close.index).fillna(False).astype(bool)
        market_values = rolling_daily_volume.where(market_hourly)
        liquidity_masks = build_liquidity_masks(
            rolling_daily_volume=rolling_daily_volume,
            market_values=market_values,
            quantiles=[0.10, 0.30, 0.40],
            index=close.index,
        )
        p10 = liquidity_masks[0.10]
        p30 = liquidity_masks[0.30]
        p40 = liquidity_masks[0.40]
        long_mask = base_mask & p40
        short_mask = base_mask & (p10 & ~p30)
        momentum = close / close.shift(self.lookback_hours) - 1.0

        candidate_rows: list[dict[str, object]] = []
        feature_rows: list[dict[str, object]] = []
        ranking_rows: list[dict[str, object]] = []
        first_timestamp = close.index[0]
        for timestamp, momentum_row in momentum.iterrows():
            hours_from_start = int((timestamp - first_timestamp) / pd.Timedelta(hours=1))
            if hours_from_start % self.rebalance_hours != 0:
                continue
            rebalance_time = normalize_utc(timestamp + pd.Timedelta(hours=1)).isoformat()
            active_symbols = {
                str(symbol).upper()
                for symbol, is_active in market_hourly.loc[timestamp].items()
                if bool(is_active)
            }
            long_set = {
                str(symbol).upper()
                for symbol, is_candidate in long_mask.loc[timestamp].items()
                if bool(is_candidate)
            }
            short_set = {
                str(symbol).upper()
                for symbol, is_candidate in short_mask.loc[timestamp].items()
                if bool(is_candidate)
            }
            candidate_set = long_set | short_set
            visible_symbols = sorted(active_symbols | {
                str(symbol).upper()
                for symbol, value in rolling_daily_volume.loc[timestamp].items()
                if pd.notna(value)
            })
            for symbol in visible_symbols:
                candidate_rows.append(
                    {
                        "调仓执行时间": rebalance_time,
                        "symbol": symbol,
                        "是否候选": symbol in candidate_set,
                        "候选原因": candidate_reason(symbol, long_set, short_set),
                        "排除原因": "" if symbol in candidate_set else "未进入流动性候选分组",
                    }
                )
            for symbol in sorted(candidate_set):
                rolling_value = rolling_daily_volume.loc[timestamp, symbol]
                if pd.notna(rolling_value):
                    feature_rows.append(
                        {
                            "调仓执行时间": rebalance_time,
                            "symbol": symbol,
                            "特征名称": "rolling_daily_quote_volume",
                            "特征值": float(rolling_value),
                        }
                    )
                momentum_value = momentum_row.get(symbol)
                if pd.notna(momentum_value):
                    feature_rows.append(
                        {
                            "调仓执行时间": rebalance_time,
                            "symbol": symbol,
                            "特征名称": "momentum",
                            "特征值": float(momentum_value),
                        }
                    )

            finite_momentum = {
                str(symbol).upper(): float(value)
                for symbol, value in momentum_row.loc[list(candidate_set)].dropna().items()
                if pd.notna(value)
            }
            ranked_symbols = sorted(finite_momentum, key=lambda symbol: (-finite_momentum[symbol], symbol))
            rank_map = {symbol: index + 1 for index, symbol in enumerate(ranked_symbols)}
            denominator = max(len(ranked_symbols) - 1, 1)
            for symbol in ranked_symbols:
                ranking_rows.append(
                    {
                        "调仓执行时间": rebalance_time,
                        "symbol": symbol,
                        "动量值": finite_momentum[symbol],
                        "排名": rank_map[symbol],
                        "分位": float(1.0 - (rank_map[symbol] - 1) / denominator),
                        "方向": ranking_side(symbol, long_set, short_set),
                    }
                )
        return V126SignalDiagnostics(
            candidates=pd.DataFrame(
                candidate_rows,
                columns=["调仓执行时间", "symbol", "是否候选", "候选原因", "排除原因"],
            ),
            features=pd.DataFrame(
                feature_rows,
                columns=["调仓执行时间", "symbol", "特征名称", "特征值"],
            ),
            rankings=pd.DataFrame(
                ranking_rows,
                columns=["调仓执行时间", "symbol", "动量值", "排名", "分位", "方向"],
            ),
        )

    def build_hourly_targets(
        self,
        close: pd.DataFrame,
        quote_volume: pd.DataFrame,
        membership: pd.DataFrame,
        daily_quote_volume: pd.DataFrame | None = None,
    ) -> pd.DataFrame:
        base_mask = close.notna().fillna(False)
        market_top = build_dynamic_universe_mask(
            index=close.index,
            symbols=close.columns,
            membership=filter_membership_top_n(membership, self.market_top_n),
        )
        rolling_daily_volume = build_rolling_average_daily_quote_volume(
            quote_volume,
            self.liquidity_window_days,
            daily_quote_volume=daily_quote_volume,
        ).reindex(close.index)
        market_hourly = market_top.reindex(close.index).fillna(False).astype(bool)
        market_values = rolling_daily_volume.where(market_hourly)
        liquidity_masks = build_liquidity_masks(
            rolling_daily_volume=rolling_daily_volume,
            market_values=market_values,
            quantiles=[0.10, 0.30, 0.40],
            index=close.index,
        )
        p10 = liquidity_masks[0.10]
        p30 = liquidity_masks[0.30]
        p40 = liquidity_masks[0.40]
        return build_split_momentum_weights(
            close=close,
            long_mask=base_mask & p40,
            short_mask=base_mask & (p10 & ~p30),
            lookback_hours=self.lookback_hours,
            rebalance_hours=self.rebalance_hours,
            top_n=self.top_n,
            gross_exposure=self.gross_exposure,
        )


@dataclass(frozen=True)
class V126SignalDiagnostics:
    candidates: pd.DataFrame
    features: pd.DataFrame
    rankings: pd.DataFrame


def write_signal_diagnostics(
    diagnostics: V126SignalDiagnostics,
    output_dir: str | Path,
) -> dict[str, Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    outputs = {
        "期望候选池": directory / "期望候选池.csv",
        "期望特征值": directory / "期望特征值.csv",
        "期望排名与分组": directory / "期望排名与分组.csv",
    }
    diagnostics.candidates.to_csv(outputs["期望候选池"], index=False)
    diagnostics.features.to_csv(outputs["期望特征值"], index=False)
    diagnostics.rankings.to_csv(outputs["期望排名与分组"], index=False)
    return outputs


def filter_membership_top_n(membership: pd.DataFrame, market_top_n: int) -> pd.DataFrame:
    top_n_column = find_optional_column(membership, ["TopN", "top_n"])
    if top_n_column is None:
        return membership.copy()
    return membership[pd.to_numeric(membership[top_n_column], errors="coerce") == market_top_n].copy()


def build_dynamic_universe_mask(
    index: pd.DatetimeIndex,
    symbols: pd.Index,
    membership: pd.DataFrame,
) -> pd.DataFrame:
    mask = pd.DataFrame(False, index=index, columns=symbols)
    if membership.empty:
        return mask

    symbol_column = find_column(membership, ["合约", "鍚堢害", "symbol"])
    start_column = find_column(membership, ["生效开始", "鐢熸晥寮€濮?", "effective_start", "effective_start_utc"])
    end_column = find_column(membership, ["生效结束", "鐢熸晥缁撴潫", "effective_end", "effective_end_utc"])
    active_column = find_column(membership, ["是否进入该半年交易池", "鏄惁杩涘叆璇ュ崐骞翠氦鏄撴睜", "eligible"])
    active = membership[parse_bool_series(membership[active_column])]
    for _, row in active.iterrows():
        symbol = str(row[symbol_column]).upper()
        if symbol not in mask.columns:
            continue
        start = normalize_utc(pd.Timestamp(row[start_column]))
        end = normalize_utc(pd.Timestamp(row[end_column]))
        period_mask = (mask.index >= start) & (mask.index < end)
        mask.loc[period_mask, symbol] = True
    return mask


def find_column(frame: pd.DataFrame, names: list[str]) -> str:
    for name in names:
        if name in frame.columns:
            return name
    raise KeyError(f"Missing required column. Tried: {names}")


def find_optional_column(frame: pd.DataFrame, names: list[str]) -> str | None:
    for name in names:
        if name in frame.columns:
            return name
    return None


def parse_bool_series(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series.fillna(False)
    normalized = series.fillna(False).astype(str).str.strip().str.lower()
    return normalized.isin(["true", "1", "yes", "y"])


def build_rolling_average_daily_quote_volume(
    quote_volume: pd.DataFrame,
    window_days: int,
    daily_quote_volume: pd.DataFrame | None = None,
) -> pd.DataFrame:
    quote_volume = normalize_frame_index(quote_volume).sort_index()
    if daily_quote_volume is not None and not daily_quote_volume.empty:
        daily = normalize_frame_index(daily_quote_volume).sort_index().reindex(
            columns=quote_volume.columns,
        )
        rolling_daily = daily.shift(1).rolling(
            int(window_days),
            min_periods=int(window_days),
        ).mean()
        return rolling_daily.reindex(quote_volume.index).ffill()

    window_hours = window_days * 24
    return quote_volume.shift(1).rolling(window_hours, min_periods=window_hours).mean() * 24.0


def normalize_frame_index(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    index = pd.DatetimeIndex(result.index)
    if index.tz is None:
        result.index = index.tz_localize("UTC")
    else:
        result.index = index.tz_convert("UTC")
    return result


def build_liquidity_masks(
    rolling_daily_volume: pd.DataFrame,
    market_values: pd.DataFrame,
    quantiles: list[float],
    index: pd.DatetimeIndex,
) -> dict[float, pd.DataFrame]:
    masks: dict[float, pd.DataFrame] = {}
    for quantile in quantiles:
        threshold = market_values.quantile(quantile, axis=1)
        daily_mask = rolling_daily_volume.ge(threshold, axis=0).astype("boolean")
        hourly_mask_raw = daily_mask.reindex(index).ffill()
        masks[quantile] = pd.DataFrame(
            hourly_mask_raw.to_numpy(dtype=bool, na_value=False),
            index=hourly_mask_raw.index,
            columns=hourly_mask_raw.columns,
        )
    return masks


def build_split_momentum_weights(
    close: pd.DataFrame,
    long_mask: pd.DataFrame,
    short_mask: pd.DataFrame,
    lookback_hours: int,
    rebalance_hours: int,
    top_n: int,
    gross_exposure: float,
) -> pd.DataFrame:
    long_mask = long_mask.reindex(index=close.index, columns=close.columns, fill_value=False)
    short_mask = short_mask.reindex(index=close.index, columns=close.columns, fill_value=False)
    momentum = close / close.shift(lookback_hours) - 1.0
    targets = pd.DataFrame(np.nan, index=close.index, columns=close.columns)
    first_timestamp = close.index[0]
    side_exposure = gross_exposure / 2.0

    for timestamp, row in momentum.iterrows():
        hours_from_start = int((timestamp - first_timestamp) / pd.Timedelta(hours=1))
        if hours_from_start % rebalance_hours != 0:
            continue
        target = pd.Series(0.0, index=close.columns)
        long_valid = row[long_mask.loc[timestamp]].dropna()
        if len(long_valid) < top_n:
            targets.loc[timestamp] = target
            continue
        long_symbols = long_valid.nlargest(top_n).index
        not_long = pd.Series(~row.index.isin(long_symbols), index=row.index)
        short_valid = row[short_mask.loc[timestamp] & not_long].dropna()
        if len(short_valid) < top_n:
            targets.loc[timestamp] = target
            continue
        short_symbols = short_valid.nsmallest(top_n).index
        target.loc[long_symbols] = side_exposure / top_n
        target.loc[short_symbols] = -side_exposure / top_n
        targets.loc[timestamp] = target
    return targets.ffill().fillna(0.0).shift(1).fillna(0.0)


def normalize_utc(value: pd.Timestamp) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def candidate_reason(symbol: str, long_set: set[str], short_set: set[str]) -> str:
    in_long = symbol in long_set
    in_short = symbol in short_set
    if in_long and in_short:
        return "long_candidate,short_candidate"
    if in_long:
        return "long_candidate"
    if in_short:
        return "short_candidate"
    return ""


def ranking_side(symbol: str, long_set: set[str], short_set: set[str]) -> str:
    if symbol in long_set:
        return "long"
    if symbol in short_set:
        return "short"
    return "neutral"
