from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.custom_data import CrmUsdmHourlyBar
from lean_workspace.crypto_relative_momentum_v1_26.main import CryptoRelativeMomentumV126LeanAlgorithm, iter_usdm_hourly_bars
from lean_workspace.crypto_relative_momentum_v1_26.framework_models import (
    V126AlgorithmFrameworkContext,
    V126PortfolioConstructionModel,
    V126RelativeMomentumAlphaModel,
)
from lean_workspace.crypto_relative_momentum_v1_26.profile import get_strategy_profile


def test_algorithm_initialize_subscribes_custom_data_and_prepares_event_rebalance(tmp_path: Path) -> None:
    symbols_file = tmp_path / "symbols.csv"
    membership_file = tmp_path / "membership.csv"
    symbols_file.write_text("symbol\nAAAUSDT\nBBBUSDT\n", encoding="utf-8")
    membership_file.write_text(
        "TopN,symbol,effective_start,effective_end,eligible\n"
        "80,AAAUSDT,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,true\n"
        "80,BBBUSDT,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,true\n",
        encoding="utf-8",
    )
    algorithm = CryptoRelativeMomentumV126LeanAlgorithm()
    subscriptions: list[tuple[type, str, object, object]] = []
    algorithm.GetParameter = lambda name: {  # type: ignore[method-assign]
        "symbols-file": str(symbols_file),
        "membership-file": str(membership_file),
        "strategy-profile": "v1_26",
    }.get(name, "")
    algorithm.AddData = lambda data_type, symbol, resolution=None, time_zone=None: subscriptions.append(  # type: ignore[method-assign]
        (data_type, symbol, resolution, time_zone)
    )
    algorithm.SetTimeZone = lambda value: setattr(algorithm, "_timezone", value)  # type: ignore[method-assign]
    algorithm.SetCash = lambda value: setattr(algorithm, "_cash", value)  # type: ignore[method-assign]

    algorithm.Initialize()

    assert algorithm._timezone == "Asia/Shanghai"
    assert algorithm._cash == 2000
    assert [(data_type, symbol) for data_type, symbol, _, _ in subscriptions] == [
        (CrmUsdmHourlyBar, "AAAUSDT"),
        (CrmUsdmHourlyBar, "BBBUSDT"),
    ]
    assert all(str(time_zone).upper() == "UTC" for _, _, _, time_zone in subscriptions)
    assert algorithm.framework_context.processed_signal_times == set()


def test_algorithm_framework_models_convert_bars_to_native_targets() -> None:
    context = V126AlgorithmFrameworkContext(
        membership=_membership(_symbols()),
        symbols=_symbols(),
        profile=get_strategy_profile("v1_26").with_overrides(
            liquidity_window_hours=1,
            momentum_lookback_hours=2,
            entry_vol_window_hours=24,
        ),
    )
    alpha = V126RelativeMomentumAlphaModel(context)
    portfolio = V126PortfolioConstructionModel(context)

    insights = []
    for timestamp, prices in [
        (pd.Timestamp("2026-01-15T21:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
        (pd.Timestamp("2026-01-15T22:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
        (
            pd.Timestamp("2026-01-15T23:00:00Z"),
            _final_prices(),
        ),
        (pd.Timestamp("2026-01-16T00:00:00Z"), {symbol: 100.0 for symbol in _symbols()}),
    ]:
        insights.extend(
            alpha.Update(SimpleNamespace(UtcTime=(timestamp + pd.Timedelta(hours=1)).to_pydatetime()), _slice(timestamp, prices))
        )

    targets = portfolio.CreateTargets(SimpleNamespace(), insights)

    assert targets
    assert any(float(target.Quantity) > 0 for target in targets)
    assert any(float(target.Quantity) < 0 for target in targets)
    assert context.latest_targets


def test_iter_usdm_hourly_bars_accepts_lean_get_values_shape() -> None:
    bars = [_bar("AAAUSDT")]
    data = SimpleNamespace(Get=lambda data_type: SimpleNamespace(Values=bars))

    assert iter_usdm_hourly_bars(data) == bars


def test_iter_usdm_hourly_bars_falls_back_to_slice_values() -> None:
    bars = [_bar("AAAUSDT"), _bar("BBBUSDT")]
    data = SimpleNamespace(Get=lambda data_type: None, Values=bars)

    assert iter_usdm_hourly_bars(data) == bars


def _symbols() -> list[str]:
    return [f"S{i:02d}USDT" for i in range(100)]


def _final_prices() -> dict[str, float]:
    prices = {symbol: 100.0 for symbol in _symbols()}
    for index in range(90, 98):
        prices[f"S{index:02d}USDT"] = 120.0 + index
    for index in range(10, 18):
        prices[f"S{index:02d}USDT"] = 80.0 + index
    return prices


def _membership(symbols: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "TopN": 80,
                "symbol": symbol,
                "effective_start": pd.Timestamp("2026-01-01T00:00:00Z"),
                "effective_end": pd.Timestamp("2026-02-01T00:00:00Z"),
                "eligible": True,
            }
            for symbol in symbols
        ]
    )


def _slice(timestamp: pd.Timestamp, prices: dict[str, float]) -> dict[str, object]:
    return {
        symbol: _bar(symbol, timestamp, close, 1_000.0 + index * 100.0)
        for index, (symbol, close) in enumerate(prices.items())
    }


def _bar(
    symbol: str,
    timestamp: pd.Timestamp | None = None,
    close: float = 100.0,
    quote_volume: float = 1_000.0,
) -> object:
    timestamp = timestamp or pd.Timestamp("2026-01-15T21:00:00Z")
    return SimpleNamespace(
        Symbol=SimpleNamespace(Value=symbol),
        OpenTimeUtc=timestamp,
        EndTimeUtc=timestamp + pd.Timedelta(hours=1),
        Close=close,
        QuoteVolume=quote_volume,
        FundingRate=0.0,
    )
