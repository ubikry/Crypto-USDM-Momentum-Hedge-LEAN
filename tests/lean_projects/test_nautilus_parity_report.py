from __future__ import annotations

import pandas as pd


def test_write_parity_report_identifies_decision_and_order_diffs(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26.parity_report import write_parity_report

    baseline = tmp_path / "baseline"
    candidate = tmp_path / "candidate"
    output = tmp_path / "parity"
    baseline.mkdir()
    candidate.mkdir()

    pd.DataFrame(
        [
            {
                "status": "ready",
                "algorithm_time_utc": "2020-01-01T00:00:00+00:00",
                "signal_time_utc": "2020-01-01T00:00:00+00:00",
                "target_count": 2,
                "gross_exposure": 1.0,
                "net_exposure": 0.0,
                "message": "",
            },
            {
                "status": "ready",
                "algorithm_time_utc": "2020-07-01T00:00:00+00:00",
                "signal_time_utc": "2020-07-01T00:00:00+00:00",
                "target_count": 2,
                "gross_exposure": 1.0,
                "net_exposure": 0.0,
                "message": "",
            },
        ]
    ).to_csv(baseline / "validation-decisions.csv", index=False)
    pd.DataFrame(
        [
            {
                "status": "ready",
                "algorithm_time_utc": "2020-01-01T00:00:00+00:00",
                "signal_time_utc": "2020-01-01T00:00:00+00:00",
                "target_count": 2,
                "gross_exposure": 1.0,
                "net_exposure": 0.0,
                "message": "",
            },
            {
                "status": "ready",
                "algorithm_time_utc": "2020-07-01T00:00:00+00:00",
                "signal_time_utc": "2020-07-01T00:00:00+00:00",
                "target_count": 3,
                "gross_exposure": 1.0,
                "net_exposure": 0.0,
                "message": "",
            },
        ]
    ).to_csv(candidate / "validation-decisions.csv", index=False)

    pd.DataFrame(
        [
            {
                "timestamp_utc": "2020-01-01T00:00:00+00:00",
                "symbol": "BTCUSDT",
                "side": "BUY",
                "quantity": 1.0,
                "target_weight": 0.5,
                "previous_weight": 0.0,
                "price": 100.0,
            }
        ]
    ).to_csv(baseline / "validation-orders.csv", index=False)
    pd.DataFrame(
        [
            {
                "timestamp_utc": "2020-01-01T00:00:00+00:00",
                "symbol": "BTCUSDT",
                "side": "BUY",
                "quantity": 1.2,
                "target_weight": 0.5,
                "previous_weight": 0.0,
                "price": 100.0,
            }
        ]
    ).to_csv(candidate / "validation-orders.csv", index=False)

    outputs = write_parity_report(
        baseline_dir=baseline,
        candidate_dir=candidate,
        output_dir=output,
        tolerance=1e-12,
    )

    summary = pd.read_csv(outputs["summary"])
    decision_diff = pd.read_csv(outputs["decision_diff"])
    order_diff = pd.read_csv(outputs["order_diff"])
    assert int(summary.loc[0, "decision_diff_count"]) == 1
    assert int(summary.loc[0, "order_diff_count"]) == 1
    assert summary.loc[0, "first_decision_diff_time_utc"] == "2020-07-01T00:00:00+00:00"
    assert decision_diff["field"].tolist() == ["target_count"]
    assert order_diff["field"].tolist() == ["quantity"]


def test_write_parity_report_reports_clean_match(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26.parity_report import write_parity_report

    baseline = tmp_path / "baseline"
    candidate = tmp_path / "candidate"
    baseline.mkdir()
    candidate.mkdir()
    decisions = pd.DataFrame(
        [
            {
                "status": "ready",
                "algorithm_time_utc": "2020-01-01T00:00:00+00:00",
                "signal_time_utc": "2020-01-01T00:00:00+00:00",
                "target_count": 2,
                "gross_exposure": 1.0,
                "net_exposure": 0.0,
                "message": "",
            }
        ]
    )
    orders = pd.DataFrame(
        [
            {
                "timestamp_utc": "2020-01-01T00:00:00+00:00",
                "symbol": "BTCUSDT",
                "side": "BUY",
                "quantity": 1.0,
                "target_weight": 0.5,
                "previous_weight": 0.0,
                "price": 100.0,
            }
        ]
    )
    decisions.to_csv(baseline / "validation-decisions.csv", index=False)
    decisions.to_csv(candidate / "validation-decisions.csv", index=False)
    orders.to_csv(baseline / "validation-orders.csv", index=False)
    orders.to_csv(candidate / "validation-orders.csv", index=False)

    outputs = write_parity_report(baseline, candidate, tmp_path / "parity")

    summary = pd.read_csv(outputs["summary"])
    assert bool(summary.loc[0, "is_match"]) is True
    assert int(summary.loc[0, "decision_diff_count"]) == 0
    assert int(summary.loc[0, "order_diff_count"]) == 0


def test_parity_report_cli_writes_outputs(tmp_path) -> None:
    from lean_projects.crypto_relative_momentum_v1_26.parity_report import main

    baseline = tmp_path / "baseline"
    candidate = tmp_path / "candidate"
    output = tmp_path / "parity"
    baseline.mkdir()
    candidate.mkdir()
    pd.DataFrame(
        [
            {
                "status": "ready",
                "algorithm_time_utc": "2020-01-01T00:00:00+00:00",
                "signal_time_utc": "2020-01-01T00:00:00+00:00",
                "target_count": 2,
                "gross_exposure": 1.0,
                "net_exposure": 0.0,
                "message": "",
            }
        ]
    ).to_csv(baseline / "validation-decisions.csv", index=False)
    pd.DataFrame(
        [
            {
                "status": "ready",
                "algorithm_time_utc": "2020-01-01T00:00:00+00:00",
                "signal_time_utc": "2020-01-01T00:00:00+00:00",
                "target_count": 3,
                "gross_exposure": 1.0,
                "net_exposure": 0.0,
                "message": "",
            }
        ]
    ).to_csv(candidate / "validation-decisions.csv", index=False)
    pd.DataFrame(columns=["timestamp_utc", "symbol", "side", "quantity", "target_weight", "previous_weight", "price"]).to_csv(
        baseline / "validation-orders.csv", index=False
    )
    pd.DataFrame(columns=["timestamp_utc", "symbol", "side", "quantity", "target_weight", "previous_weight", "price"]).to_csv(
        candidate / "validation-orders.csv", index=False
    )

    exit_code = main(
        [
            "--baseline-dir",
            str(baseline),
            "--candidate-dir",
            str(candidate),
            "--output-dir",
            str(output),
        ]
    )

    assert exit_code == 0
    assert (output / "parity-summary.csv").exists()
    assert (output / "parity-decision-diff.csv").exists()
