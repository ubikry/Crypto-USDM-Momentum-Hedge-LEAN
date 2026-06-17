from __future__ import annotations

import pandas as pd

from lean_workspace.crypto_relative_momentum_v1_26.universe_model import (
    MembershipUniverseSelector,
    StaticUniverseSelector,
)


def test_membership_universe_selector_uses_effective_window_and_topn() -> None:
    membership = pd.DataFrame(
        [
            {
                "TopN": 80,
                "symbol": "AAAUSDT",
                "effective_start": "2024-07-01T00:00:00Z",
                "effective_end": "2025-01-01T00:00:00Z",
                "eligible": True,
            },
            {
                "TopN": 80,
                "symbol": "BBBUSDT",
                "effective_start": "2024-07-01T00:00:00Z",
                "effective_end": "2025-01-01T00:00:00Z",
                "eligible": False,
            },
            {
                "TopN": 60,
                "symbol": "CCCUSDT",
                "effective_start": "2024-07-01T00:00:00Z",
                "effective_end": "2025-01-01T00:00:00Z",
                "eligible": True,
            },
            {
                "TopN": 80,
                "symbol": "DDDUSDT",
                "effective_start": "2025-01-01T00:00:00Z",
                "effective_end": "2025-07-01T00:00:00Z",
                "eligible": True,
            },
        ]
    )
    selector = MembershipUniverseSelector(membership, market_top_n=80)

    assert selector.active_symbols(pd.Timestamp("2024-10-27T23:00:00Z")) == ["AAAUSDT"]


def test_static_universe_selector_returns_normalized_sorted_symbols() -> None:
    selector = StaticUniverseSelector(["bbbusdt", "AAAUSDT", "AAAUSDT"])

    assert selector.active_symbols(pd.Timestamp("2024-10-27T23:00:00Z")) == ["AAAUSDT", "BBBUSDT"]


def test_membership_universe_selector_accepts_chinese_column_names() -> None:
    membership = pd.DataFrame(
        {
            "TopN": [80, 80],
            "合约": ["AAAUSDT", "BBBUSDT"],
            "生效开始": ["2024-01-01T00:00:00Z", "2024-01-01T00:00:00Z"],
            "生效结束": ["2024-07-01T00:00:00Z", "2024-07-01T00:00:00Z"],
            "是否进入该半年交易池": [True, False],
        }
    )
    selector = MembershipUniverseSelector(membership, market_top_n=80)

    assert selector.active_symbols(pd.Timestamp("2024-02-01T00:00:00Z")) == ["AAAUSDT"]
