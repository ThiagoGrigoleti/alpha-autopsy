import io
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from experiments.ce02.mutations import cases
from experiments.ce03.run import mutations
from rift.conformance import verify_capture, verify_run
from rift.conformance.report import describe, serialize

ROOT = Path(__file__).resolve().parents[2]
CE02 = ROOT / "experiments/ce02"
CE03 = ROOT / "experiments/ce03"


def read(path):
    return json.loads(path.read_bytes())


@pytest.mark.parametrize(
    ("fixture", "stored", "scenario_results"),
    [
        (
            CE02 / "evidence/hftbacktest.json",
            CE02 / "evidence/summary.json",
            ("engine_runs", "hftbacktest"),
        ),
        (
            CE02 / "evidence/nautilustrader.json",
            CE02 / "evidence/summary.json",
            ("engine_runs", "nautilustrader"),
        ),
        (
            CE03 / "evidence/backtrader.json",
            CE03 / "evidence/summary.json",
            ("controls",),
        ),
    ],
)
def test_saved_engine_captures(fixture, stored, scenario_results):
    expected = read(stored)
    for key in scenario_results:
        expected = expected[key]
    capture = fixture.read_bytes()
    report = verify_capture(capture)
    assert report["scenarios"] == expected
    assert report["trace_sha256"] == sha256(capture).hexdigest()


@pytest.mark.parametrize(
    ("name", "run", "expected"),
    list(cases()),
    ids=lambda x: x if isinstance(x, str) else None,
)
def test_ce02_mutations(name, run, expected):
    assert verify_run(run)["status"] == expected, name


def test_ce03_mutations():
    runs = read(CE03 / "evidence/backtrader.json")["runs"]
    for name, run, expected in mutations(runs["round_trip"], runs["partial_cancel"]):
        assert verify_run(run)["status"] == expected, name


@pytest.fixture
def control():
    return read(CE02 / "oracle-fixture.json")


def test_rejects_unreconciled_tail(control):
    control["records"].append(
        {"kind": "submit", "order": "unreconciled", "qty": 1, "side": 1, "ts_ns": 99}
    )
    assert verify_run(control)["status"] == "INCONCLUSIVE"


def test_malformed_snapshot_qualified_before_lifecycle(control):
    control["records"][0]["qty"] = "0"
    del control["records"][-1]["actual"]
    assert verify_run(control)["status"] == "INCONCLUSIVE"


@pytest.mark.parametrize(
    ("field", "value"), [("ts_ns", "1"), ("ts_ns", True), ("qty", 1.0), ("side", True)]
)
def test_rejects_implicit_coercion(control, field, value):
    control["records"][0][field] = value
    assert verify_run(control)["status"] == "INCONCLUSIVE"


def test_rejects_duplicate_checkpoint_ids(control):
    control["checkpoints"][-1] = control["checkpoints"][0]
    control["records"][-1]["id"] = control["checkpoints"][0]
    assert verify_run(control)["status"] == "INCONCLUSIVE"


def test_rejects_nonflat_semantics(control):
    control["initial_position"] = "2"
    assert verify_run(control)["status"] == "INCOMPARABLE"


def test_rejects_mixed_instruments(control):
    control["instrument"] = "SYNTH"
    next(row for row in control["records"] if row["kind"] == "fill")["instrument"] = (
        "OTHER"
    )
    assert verify_run(control)["status"] == "INCOMPARABLE"


def test_rejects_fill_before_its_submission(control):
    fill = next(row for row in control["records"] if row["kind"] == "fill")
    fill["event_ns"] = control["records"][0]["ts_ns"] - 1
    verdict = verify_run(control)
    assert verdict["status"] == "INCONCLUSIVE"
    assert "precedes its submission" in verdict["reason"]


def test_rejects_unqualified_fill_posting_order():
    capture = read(CE03 / "evidence/backtrader.json")
    run = capture["runs"]["partial_cancel"]
    first, second = (row for row in run["records"] if row["kind"] == "fill")
    second["event_ns"] = first["event_ns"] - 1
    verdict = verify_run(run)
    assert verdict["status"] == "INCONCLUSIVE"
    assert "out of order" in verdict["reason"]


@pytest.mark.parametrize("invalid", ["1e1000000000", "1/0", "1_000", "Infinity", "²"])
def test_rejects_invalid_exact_numbers(control, invalid):
    fill = next(row for row in control["records"] if row["kind"] == "fill")
    fill["price"] = invalid
    assert verify_run(control)["status"] == "INCONCLUSIVE"


def test_reports_first_checkpoint_even_with_later_lifecycle_fault():
    capture = read(CE03 / "evidence/backtrader.json")
    capture["runs"].pop("partial_cancel")
    records = capture["runs"]["round_trip"]["records"]
    opened = next(row for row in records if row.get("id") == "opened")
    opened["actual"]["position"] = 7
    records.insert(
        -1, {"kind": "accept", "order": "absent", "ts_ns": records[-1]["ts_ns"]}
    )
    report = verify_capture(serialize(capture))
    verdict = report["scenarios"]["round_trip"]
    assert verdict["status"] == "FAIL"
    assert verdict["findings"][0]["checkpoint"] == "opened"
    assert verdict["record"]["order"] == "absent"
    assert "'opened' position: expected '2', observed '7'" in describe(report)


def test_capture_nesting_is_qualified_before_report_serialization():
    payload = (
        b'{"engine":"test","version":"1","runs":{"test":null},"provenance":'
        + b"[" * 100
        + b"0"
        + b"]" * 100
        + b"}"
    )
    report = verify_capture(payload)
    assert report["status"] == "INCONCLUSIVE"
    assert "nesting" in report["reason"]
    assert serialize(report)


def test_missing_execution_requires_capture_qualification(control):
    records = control["records"]
    del records[next(i for i, row in enumerate(records) if row["kind"] == "fill")]
    qualified = verify_run(control)
    assert qualified["status"] == "FAIL"
    assert qualified["findings"][0]["checkpoint"] == "open"
    control["coverage"] = ["Execution callback missing from capture"]
    assert verify_run(control)["status"] == "INCONCLUSIVE"


def test_conflicting_fill_id_across_orders_fails(control):
    first, second, _ = (row for row in control["records"] if row["kind"] == "fill")
    second["id"] = first["id"]
    report = verify_run(control)
    assert report["status"] == "FAIL"
    assert report["reason"] == "Duplicate fill ID"
    assert report["record"] == second


def test_hftbacktest_coalesced_receipt_has_no_inferred_fill():
    trace = (CE02 / "evidence/hftbacktest.json").read_bytes()
    run = json.loads(trace)["runs"]["coincident_responses"]
    opened, coalesced = run["response_samples"]
    assert (opened["leaves"], coalesced["leaves"], coalesced["last_qty"]) == (
        "20",
        "0",
        "15",
    )
    assert not any(row["kind"] == "fill" for row in run["records"])
    report = verify_capture(trace, scenario="coincident_responses")
    assert report["status"] == "INCONCLUSIVE"
    assert (
        "response cannot be decomposed"
        in report["scenarios"]["coincident_responses"]["coverage"][0]
    )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("basis", "linear_fifo", "linear_fifo"),
        ("multiplier", "0", "multiplier"),
        ("currency", "OTHER", "quote currency"),
    ],
)
def test_incompatible_semantics_identify_the_assumption(control, field, value, message):
    control[field] = value
    verdict = verify_run(control)
    assert verdict["status"] == "INCOMPARABLE"
    assert message in verdict["reason"]


def test_observation_order_regression_is_inconclusive(control):
    control["records"][1]["ts_ns"] = 0
    assert verify_run(control)["reason"] == "Invalid observation clock"


def test_unknown_record_kind_is_qualified_before_ledger(control):
    control["records"][1]["kind"] = "replace"
    verdict = verify_run(control)
    assert verdict["status"] == "INCONCLUSIVE"
    assert "Unknown or missing record kind" in verdict["reason"]


def test_fill_may_arrive_while_cancel_is_pending(control):
    records = control["records"]
    request = records.pop(3)
    request["ts_ns"] = records[2]["ts_ns"]
    records.insert(2, request)
    report = verify_run(control)
    assert report["status"] == "PASS"
    assert report["snapshots"][0]["orders"]["a"] == {
        "state": "CANCELED",
        "executed": "3",
    }


def test_fill_after_rejection_is_a_lifecycle_failure(control):
    records = control["records"]
    rejected = records[-2]
    first_fill = records[2]
    records.insert(
        -1,
        {
            **first_fill,
            "order": rejected["order"],
            "id": "after-reject",
            "ts_ns": rejected["ts_ns"],
            "event_ns": rejected["ts_ns"],
        },
    )
    report = verify_run(control)
    assert report["status"] == "FAIL"
    assert report["reason"] == "Invalid fill from REJECTED"


def test_quickstart_exposes_intermediate_disagreement():
    payload = (ROOT / "examples/round_trip.json").read_bytes()
    report = verify_capture(payload)
    clean = report["scenarios"]["clean"]
    fault = report["scenarios"]["cash_mismatch"]
    assert clean["status"] == "PASS"
    assert fault["status"] == "FAIL"
    assert clean["snapshots"][-1] == fault["snapshots"][-1]
    assert clean["snapshots"][-1]["realized_net"] == "231/4"
    assert fault["findings"] == [
        {
            "checkpoint": "opened",
            "field": "gross_flow",
            "expected": "-2000",
            "actual": "-1800",
        }
    ]
    assert "First failing checkpoint: 'opened'" in describe(report)


def test_cli_preserves_unicode_report_even_with_an_ascii_console(monkeypatch, tmp_path):
    from rift.cli import main

    capture = read(ROOT / "examples/round_trip.json")
    capture["runs"] = {"検証": capture["runs"]["clean"]}
    trace = tmp_path / "trace.json"
    trace.write_bytes(serialize(capture))
    out = tmp_path / "out"
    monkeypatch.setattr(
        sys, "argv", ["rift", "verify", "--trace", str(trace), "--output", str(out)]
    )
    sink = io.BytesIO()
    with io.TextIOWrapper(sink, encoding="ascii") as console:
        with monkeypatch.context() as patch:
            patch.setattr(sys, "stdout", console)
            assert main() == 0
        console.flush()
        assert rb"\u691c\u8a3c" in sink.getvalue()
    assert "検証" in (out / "report.txt").read_text(encoding="utf-8")


def test_future_schema_is_incomparable():
    capture = read(ROOT / "examples/round_trip.json")
    capture["schema_version"] = 2
    report = verify_capture(serialize(capture))
    assert report["status"] == "INCOMPARABLE"
    assert "Unsupported capture schema 2" == report["reason"]


@pytest.mark.parametrize(
    "payload",
    [
        b'{"engine":"a","engine":"b"}',
        b'{"seed":1e900}',
        b'{"seed":NaN}',
        b"\xff",
        b'{"runs":{}}',
        b'{"engine":"a","backend":"a different engine"}',
    ],
)
def test_malformed_capture_cannot_claim_verdict(payload):
    report = verify_capture(payload)
    assert report["status"] == "INCONCLUSIVE"
    assert report["scenarios"] == {}


def test_scenario_selection_and_missing_name():
    capture = (CE03 / "evidence/backtrader.json").read_bytes()
    selected = verify_capture(capture, scenario="round_trip")
    assert selected["status"] == "PASS"
    assert list(selected["scenarios"]) == ["round_trip"]
    assert selected["source"]["engine"] == "backtrader"
    assert verify_capture(capture, scenario="absent")["status"] == "INCONCLUSIVE"


def test_cli_reports_identical_across_processes(tmp_path):
    capture = CE03 / "evidence/backtrader.json"
    reports = [tmp_path / name for name in ("first", "second")]
    for output in reports:
        run = subprocess.run(
            [
                sys.executable,
                "-c",
                "from rift.cli import main; raise SystemExit(main())",
                "verify",
                "--trace",
                str(capture),
                "--output",
                str(output),
            ],
            check=True,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        assert "round_trip" in run.stdout and "PASS" in run.stdout
    manifest = read(reports[0] / "manifest.json")
    for name, digest in manifest["outputs"].items():
        first, second = [(directory / name).read_bytes() for directory in reports]
        assert first == second
        assert sha256(first).hexdigest() == digest
    assert (reports[0] / "report.json").read_bytes() == serialize(
        verify_capture(capture.read_bytes())
    )


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [("partial_cancel", 1), ("coincident_responses", 2)],
)
def test_cli_exit_codes(monkeypatch, scenario, expected):
    from rift.cli import main

    capture = CE02 / "evidence/hftbacktest.json"
    monkeypatch.setattr(
        sys, "argv", ["rift", "verify", "--trace", str(capture), "--scenario", scenario]
    )
    assert main() == expected
