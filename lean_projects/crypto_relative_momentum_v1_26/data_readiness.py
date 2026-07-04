from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd


STANDARD_USDT_SYMBOL = re.compile(r"^[A-Z0-9]+USDT$")
READINESS_COLUMNS = [
    "symbol",
    "TopN",
    "effective_start",
    "effective_end",
    "eligible",
    "is_standard_symbol",
    "has_catalog_bars",
    "first_timestamp_utc",
    "last_timestamp_utc",
    "bar_count",
    "coverage_starts_late",
    "coverage_ends_early",
    "status",
]


def build_data_readiness_report(
    membership: pd.DataFrame,
    catalog_manifest: pd.DataFrame,
) -> pd.DataFrame:
    active = normalize_membership(membership)
    active = active[active["eligible"]].copy()
    manifest = normalize_catalog_manifest(catalog_manifest)
    rows: list[dict[str, object]] = []
    manifest_by_symbol = {
        row.symbol: row
        for row in manifest.itertuples(index=False)
    }
    for row in active.itertuples(index=False):
        symbol = str(row.symbol)
        is_standard = bool(STANDARD_USDT_SYMBOL.match(symbol))
        manifest_row = manifest_by_symbol.get(symbol)
        has_catalog = manifest_row is not None and int(manifest_row.bar_count) > 0
        first_timestamp = getattr(manifest_row, "first_timestamp_utc", pd.NaT) if manifest_row else pd.NaT
        last_timestamp = getattr(manifest_row, "last_timestamp_utc", pd.NaT) if manifest_row else pd.NaT
        starts_late = bool(has_catalog and first_timestamp > row.effective_start)
        required_last = row.effective_end - pd.Timedelta(hours=1)
        ends_early = bool(has_catalog and last_timestamp < required_last)
        rows.append(
            {
                "symbol": symbol,
                "TopN": int(row.TopN) if pd.notna(row.TopN) else 0,
                "effective_start": row.effective_start,
                "effective_end": row.effective_end,
                "eligible": bool(row.eligible),
                "is_standard_symbol": is_standard,
                "has_catalog_bars": bool(has_catalog),
                "first_timestamp_utc": first_timestamp if has_catalog else pd.NaT,
                "last_timestamp_utc": last_timestamp if has_catalog else pd.NaT,
                "bar_count": int(manifest_row.bar_count) if has_catalog else 0,
                "coverage_starts_late": starts_late,
                "coverage_ends_early": ends_early,
                "status": readiness_status(is_standard, has_catalog, starts_late, ends_early),
            }
        )
    return pd.DataFrame(rows, columns=READINESS_COLUMNS)


def write_data_readiness_report(
    membership: pd.DataFrame,
    catalog_manifest: pd.DataFrame,
    report_dir: str | Path,
) -> dict[str, Path]:
    report_path = Path(report_dir).resolve()
    report_path.mkdir(parents=True, exist_ok=True)
    readiness = build_data_readiness_report(membership, catalog_manifest)
    report_file = report_path / "data-readiness.csv"
    summary_file = report_path / "data-readiness-summary.json"
    readiness.to_csv(report_file, index=False)
    summary = {
        "rows": int(len(readiness)),
        "ready": int(readiness["status"].eq("ready").sum()) if not readiness.empty else 0,
        "non_standard_symbol": int(readiness["status"].eq("non_standard_symbol").sum()) if not readiness.empty else 0,
        "missing_catalog_bars": int(readiness["status"].eq("missing_catalog_bars").sum()) if not readiness.empty else 0,
        "insufficient_history": int(readiness["status"].eq("insufficient_history").sum()) if not readiness.empty else 0,
    }
    summary_file.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return {
        "data_readiness": report_file,
        "data_readiness_summary": summary_file,
    }


def readiness_status(
    is_standard_symbol: bool,
    has_catalog_bars: bool,
    coverage_starts_late: bool,
    coverage_ends_early: bool,
) -> str:
    if not is_standard_symbol:
        return "non_standard_symbol"
    if not has_catalog_bars:
        return "missing_catalog_bars"
    if coverage_starts_late or coverage_ends_early:
        return "insufficient_history"
    return "ready"


def normalize_membership(membership: pd.DataFrame) -> pd.DataFrame:
    required = {"symbol", "effective_start", "effective_end", "eligible"}
    missing = sorted(required - set(membership.columns))
    if missing:
        raise ValueError(f"membership missing columns: {', '.join(missing)}")
    frame = membership.copy()
    if "TopN" not in frame.columns:
        frame["TopN"] = 0
    frame["symbol"] = frame["symbol"].astype(str).str.upper()
    frame["effective_start"] = pd.to_datetime(frame["effective_start"], utc=True)
    frame["effective_end"] = pd.to_datetime(frame["effective_end"], utc=True)
    frame["eligible"] = parse_bool_series(frame["eligible"])
    frame["TopN"] = pd.to_numeric(frame["TopN"], errors="coerce")
    return frame


def normalize_catalog_manifest(catalog_manifest: pd.DataFrame) -> pd.DataFrame:
    required = {"symbol", "first_timestamp_utc", "last_timestamp_utc", "bar_count"}
    missing = sorted(required - set(catalog_manifest.columns))
    if missing:
        raise ValueError(f"catalog manifest missing columns: {', '.join(missing)}")
    frame = catalog_manifest.copy()
    frame["symbol"] = frame["symbol"].astype(str).str.upper()
    frame["first_timestamp_utc"] = pd.to_datetime(frame["first_timestamp_utc"], utc=True)
    frame["last_timestamp_utc"] = pd.to_datetime(frame["last_timestamp_utc"], utc=True)
    frame["bar_count"] = pd.to_numeric(frame["bar_count"], errors="coerce").fillna(0).astype(int)
    return frame


def parse_bool_series(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series.fillna(False)
    normalized = series.fillna(False).astype(str).str.strip().str.lower()
    return normalized.isin(["true", "1", "yes", "y"])
