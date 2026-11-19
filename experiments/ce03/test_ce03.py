import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.ce02.oracle import audit
from experiments.ce03.run import ROOT, digest, summarize

EVIDENCE = Path(__file__).with_name("evidence")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_controls(capture):
    runs = capture["runs"]
    assert {name: audit(trace)["status"] for name, trace in runs.items()} == {
        "round_trip": "PASS",
        "partial_cancel": "PASS",
    }
    for run in runs.values():
        assert run["coverage"] == []
    trip = runs["round_trip"]
    net = audit(trip)["snapshots"][-1]["realized_net"]
    assert net == "979/50"
    assert trip["native"]["trade_analyzer"]["pnl"]["net"]["total"] == 19.58
    partial = runs["partial_cancel"]
    fills = [row for row in partial["records"] if row["kind"] == "fill"]
    assert [float(row["qty"]) for row in fills] == [2, 2]
    assert [float(row["price"]) for row in fills] == [100, 103]
    assert fills[0]["event_ns"] < fills[1]["event_ns"]
    last = audit(partial)["snapshots"][-1]
    assert last["position"] == "4"
    assert last["gross_flow"] == "-406"
    assert last["orders"]["entry"] == {"state": "CANCELED", "executed": "4"}
    assert partial["native"]["trade_analyzer"] == {"total": {"total": 1, "open": 1}}


def test_saved_evidence():
    manifest = read(EVIDENCE / "manifest.json")
    for name, sha in manifest["inputs"].items():
        assert digest((ROOT / name).read_bytes().replace(b"\r\n", b"\n")) == sha, name
    for name, sha in manifest["outputs"].items():
        assert digest((EVIDENCE / name).read_bytes()) == sha, name
    evidence = read(EVIDENCE / "summary.json")
    assert evidence.pop("repeats")["identical"]
    assert evidence == summarize(read(EVIDENCE / "backtrader.json"))


def test_controls_and_mutation_families():
    capture = read(EVIDENCE / "backtrader.json")
    check_controls(capture)
    summary = summarize(capture)
    results = summary["mutations"]
    expected = {
        "quantity": {"position", "orders"},
        "price": {"gross_flow", "realized_gross"},
        "commission": {"fees", "realized_net"},
    }
    for name, fields in expected.items():
        assert results[name]["status"] == "FAIL"
        assert fields <= {finding["field"] for finding in results[name]["findings"]}
    assert results["duplicate_fill"]["status"] == "FAIL"
    assert results["duplicate_fill"]["reason"] == "Duplicate fill ID"
    assert results["missing_fill_with_capture_gap"]["status"] == "INCONCLUSIVE"
    assert results["missing_checkpoint"]["status"] == "INCONCLUSIVE"


@pytest.fixture
def backend():
    path = os.environ.get("RIFT_CE03_BACKEND_PYTHON")
    if path is None:
        pytest.skip("Set RIFT_CE03_BACKEND_PYTHON for live isolated Backtrader tests")
    return str(Path(path).resolve())


def test_fresh_process_repeats(backend, tmp_path):
    subprocess.run(
        [
            sys.executable,
            "-m",
            "experiments.ce03.run",
            "--backend-python",
            backend,
            "--out",
            str(tmp_path),
        ],
        check=True,
        cwd=ROOT,
        timeout=130,
    )
    summary = read(tmp_path / "summary.json")
    assert summary["repeats"]["identical"]
    assert (
        summary["repeats"]["stdout_sha256"]
        == [digest((tmp_path / "backtrader.json").read_bytes())] * 2
    )
    check_controls(read(tmp_path / "backtrader.json"))


def test_collector_identifies_missing_execution_bits(backend):
    script = """
import json
import backtrader as bt
from experiments.ce03.collect import CONFIG, run_case
bt.OrderData.iterpending = lambda self: iter(())
print(json.dumps(run_case(bt, CONFIG["cases"]["partial_cancel"])))
"""
    proc = subprocess.run(
        [backend, "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    trace = json.loads(proc.stdout)
    assert any(
        "disagrees with execution bits" in reason for reason in trace["coverage"]
    )
    assert any(
        "bit count differs from broker" in reason for reason in trace["coverage"]
    )
    assert float(trace["records"][-1]["actual"]["position"]) == 4
    assert audit(trace)["status"] == "INCONCLUSIVE"
