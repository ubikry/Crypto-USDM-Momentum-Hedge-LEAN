from __future__ import annotations

from dataclasses import dataclass

try:
    from AlgorithmImports import PortfolioConstructionModel, PortfolioTarget
except ImportError:  # pragma: no cover - local pytest fallback

    class PortfolioConstructionModel:  # type: ignore[no-redef]
        pass

    @dataclass(frozen=True)
    class PortfolioTarget:  # type: ignore[no-redef]
        Symbol: object
        Quantity: float

        @staticmethod
        def Percent(algorithm: object, symbol: object, percent: float) -> "PortfolioTarget":  # noqa: N802
            return PortfolioTarget(symbol, float(percent))


class V126InsightWeightingPortfolioConstructionModel(PortfolioConstructionModel):
    def CreateTargets(self, algorithm: object, insights: object) -> list[object]:  # noqa: N802
        return [
            make_percent_target(algorithm, getattr(insight, "Symbol"), signed_weight_from_insight(insight))
            for insight in coerce_insights(insights)
            if hasattr(insight, "Symbol")
        ]


def coerce_insights(insights: object) -> list[object]:
    if insights is None:
        return []
    values = getattr(insights, "Values", None)
    if values is not None:
        if callable(values):
            values = values()
        return list(values)
    try:
        return list(insights)  # type: ignore[arg-type]
    except TypeError:
        return [insights]


def signed_weight_from_insight(insight: object) -> float:
    direction = str(getattr(insight, "Direction", "")).lower()
    weight = abs(float(getattr(insight, "Weight", 0.0) or 0.0))
    if "down" in direction:
        return -weight
    if "flat" in direction:
        return 0.0
    return weight


def make_percent_target(algorithm: object, symbol: object, weight: float) -> object:
    try:
        return PortfolioTarget.Percent(algorithm, symbol, float(weight))
    except Exception:
        return PortfolioTarget(symbol, float(weight))
