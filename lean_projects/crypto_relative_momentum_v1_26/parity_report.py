from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


DECISION_KEY = ["algorithm_time_utc"]
ORDER_KEY = ["timestamp_utc", "symbol", "side"]
DECISION_FIELDS = ["status", "signal_time_utc", "target_count", "gross_exposure", "net_exposure", "message"]
ORDER_FIELDS = ["quantity", "target_weight", "previous_weight", "price"]


def write_parity_report(
    baseline_dir: str | Path,
    candidate_dir: str | Path,
    output_dir: str | Path,
    tolerance: float = 1e-12,
) -> dict[str, Path]:
    baseline_path = Path(baseline_dir)
    candidate_path = Path(candidate_dir)
    output_path = Path(output_dir).resolve()
    output_path.mkdir(parents=True, exist_ok=True)

    baseline_decisions = pd.read_csv(baseline_path / "validation-decisions.csv")
    candidate_decisions = pd.read_csv(candidate_path / "validation-decisions.csv")
    baseline_orders = pd.read_csv(baseline_path / "validation-orders.csv")
    candidate_orders = pd.read_csv(candidate_path / "validation-orders.csv")

    decision_diff = compare_frames(
        baseline_decisions,
        candidate_decisions,
        key_columns=DECISION_KEY,
        compare_columns=DECISION_FIELDS,
        tolerance=tolerance,
    )
    order_diff = compare_frames(
        baseline_orders,
        candidate_orders,
        key_columns=ORDER_KEY,
        compare_columns=ORDER_FIELDS,
        tolerance=tolerance,
    )

    summary = pd.DataFrame(
        [
            {
                "is_match": bool(decision_diff.empty and order_diff.empty),
                "decision_diff_count": int(len(decision_diff)),
                "order_diff_count": int(len(order_diff)),
                "first_decision_diff_time_utc": first_diff_key(decision_diff, "algorithm_time_utc"),
                "first_order_diff_time_utc": first_diff_key(order_diff, "timestamp_utc"),
                "baseline_decisions": int(len(baseline_decisions)),
                "candidate_decisions": int(len(candidate_decisions)),
                "baseline_orders": int(len(baseline_orders)),
                "candidate_orders": int(len(candidate_orders)),
            }
        ]
    )

    summary_file = output_path / "parity-summary.csv"
    decision_diff_file = output_path / "parity-decision-diff.csv"
    order_diff_file = output_path / "parity-order-diff.csv"
    data_diff_file = output_path / "parity-data-diff.csv"
    readme_file = output_path / "README.md"
    summary.to_csv(summary_file, index=False)
    decision_diff.to_csv(decision_diff_file, index=False)
    order_diff.to_csv(order_diff_file, index=False)
    pd.DataFrame(columns=["category", "message"]).to_csv(data_diff_file, index=False)
    readme_file.write_text(
        "# Nautilus Parity Report\n\n"
        f"- Decision diffs: {len(decision_diff)}\n"
        f"- Order diffs: {len(order_diff)}\n",
        encoding="utf-8",
    )
    return {
        "summary": summary_file,
        "decision_diff": decision_diff_file,
        "order_diff": order_diff_file,
        "data_diff": data_diff_file,
        "readme": readme_file,
    }


def compare_frames(
    baseline: pd.DataFrame,
    candidate: pd.DataFrame,
    key_columns: list[str],
    compare_columns: list[str],
    tolerance: float,
) -> pd.DataFrame:
    left = baseline.copy()
    right = candidate.copy()
    for key in key_columns:
        left[key] = left[key].astype(str)
        right[key] = right[key].astype(str)
    merged = left.merge(
        right,
        on=key_columns,
        how="outer",
        suffixes=("_baseline", "_candidate"),
        indicator=True,
    )
    rows: list[dict[str, object]] = []
    for row in merged.to_dict(orient="records"):
        key_values = {key: row[key] for key in key_columns}
        if row["_merge"] != "both":
            rows.append(
                {
                    **key_values,
                    "field": "_row",
                    "baseline": "present" if row["_merge"] == "left_only" else "missing",
                    "candidate": "present" if row["_merge"] == "right_only" else "missing",
                }
            )
            continue
        for field in compare_columns:
            baseline_value = row.get(f"{field}_baseline")
            candidate_value = row.get(f"{field}_candidate")
            if values_equal(baseline_value, candidate_value, tolerance=tolerance):
                continue
            rows.append(
                {
                    **key_values,
                    "field": field,
                    "baseline": baseline_value,
                    "candidate": candidate_value,
                }
            )
    key_order = key_columns + ["field", "baseline", "candidate"]
    return pd.DataFrame(rows, columns=key_order)


def values_equal(left: object, right: object, tolerance: float) -> bool:
    if pd.isna(left) and pd.isna(right):
        return True
    left_numeric = to_float_or_none(left)
    right_numeric = to_float_or_none(right)
    if left_numeric is not None and right_numeric is not None:
        return abs(left_numeric - right_numeric) <= tolerance
    return str(left) == str(right)


def to_float_or_none(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def first_diff_key(diff: pd.DataFrame, key: str) -> str:
    if diff.empty or key not in diff.columns:
        return ""
    return str(diff[key].iloc[0])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare isolated and Nautilus validation reports.")
    parser.add_argument("--baseline-dir", type=Path, required=True)
    parser.add_argument("--candidate-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tolerance", type=float, default=1e-12)
    args = parser.parse_args(argv)

    outputs = write_parity_report(
        baseline_dir=args.baseline_dir,
        candidate_dir=args.candidate_dir,
        output_dir=args.output_dir,
        tolerance=args.tolerance,
    )
    summary = pd.read_csv(outputs["summary"])
    print(summary.to_string(index=False))
    return 0
