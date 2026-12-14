"""Tests for dependency-aware counterexample minimization (Track D, M3.3)."""

from __future__ import annotations

import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from rift import cli
from rift.conformance import verify_capture, verify_run
from rift.minimizer import (
    extract_signature,
    minimize_capture,
    minimize_native_commands,
    minimize_run,
)
from rift.mutations import MUTATION_BY_ID
from rift.scenarios import ScenarioConfig, generate_qualified_run, wrap_capture

ROOT = Path(__file__).resolve().parents[2]


def _make_noisy_lifecycle_failure(seed: int = 10_500) -> dict:
    """Create a large multi-order trace (~150+ records) with a buried duplicate fill."""
    cfg = ScenarioConfig(
        min_orders=25, max_orders=30, min_checkpoints=4, max_checkpoints=5
    )
    base = generate_qualified_run(seed, cfg)
    # Duplicate a fill near the middle of the trace
    fill_indices = [i for i, r in enumerate(base["records"]) if r["kind"] == "fill"]
    mid = fill_indices[len(fill_indices) // 2]
    base["records"].insert(mid + 1, deepcopy(base["records"][mid]))
    return base


def _make_noisy_checkpoint_failure() -> dict:
    """Create a trace with 20 distractor rejected orders + early checkpoint fault + tail."""
    records = []
    orders_map = {}
    ts = 10
    for i in range(20):
        oid = f"noise_{i}"
        records.append(
            {"kind": "submit", "order": oid, "ts_ns": ts, "side": 1, "qty": "1"}
        )
        ts += 1
        records.append({"kind": "reject", "order": oid, "ts_ns": ts})
        ts += 1
        orders_map[oid] = {"state": "REJECTED", "executed": "0"}
    records.append(
        {
            "kind": "checkpoint",
            "id": "pre",
            "ts_ns": ts,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": deepcopy(orders_map),
            },
        }
    )
    ts += 1
    records.append(
        {"kind": "submit", "order": "bug", "ts_ns": ts, "side": 1, "qty": "2"}
    )
    ts += 1
    records.append({"kind": "accept", "order": "bug", "ts_ns": ts})
    ts += 1
    records.append(
        {
            "kind": "fill",
            "order": "bug",
            "id": "bug_f1",
            "ts_ns": ts,
            "event_ns": ts,
            "side": 1,
            "qty": "2",
            "price": "100",
            "fee": "0.20",
            "currency": "USD",
        }
    )
    ts += 1
    orders_map["bug"] = {"state": "FILLED", "executed": "2"}
    records.append(
        {
            "kind": "checkpoint",
            "id": "fault_cp",
            "ts_ns": ts,
            "actual": {
                "position": "2",
                "gross_flow": "-180",  # Corrupted: expected -200
                "fees": "0.20",
                "realized_gross": "0",
                "realized_net": "-0.20",
                "orders": deepcopy(orders_map),
            },
        }
    )
    ts += 1
    # Trailing post-failure distractor activity
    for i in range(10):
        oid = f"after_{i}"
        records.append(
            {"kind": "submit", "order": oid, "ts_ns": ts, "side": -1, "qty": "1"}
        )
        ts += 1
        records.append({"kind": "reject", "order": oid, "ts_ns": ts})
        ts += 1
        orders_map[oid] = {"state": "REJECTED", "executed": "0"}
    records.append(
        {
            "kind": "checkpoint",
            "id": "post",
            "ts_ns": ts,
            "actual": {
                "position": "2",
                "gross_flow": "-180",
                "fees": "0.20",
                "realized_gross": "0",
                "realized_net": "-0.20",
                "orders": deepcopy(orders_map),
            },
        }
    )
    return {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["pre", "fault_cp", "post"],
        "records": records,
    }


def test_minimizer_dramatically_reduces_noisy_lifecycle_violation():
    noisy = _make_noisy_lifecycle_failure()
    orig_verdict = verify_run(noisy)
    assert orig_verdict["status"] == "FAIL"
    assert orig_verdict["reason"] == "Duplicate fill ID"

    result = minimize_run(noisy)
    assert result["minimized"] is True
    assert result["reduction_ratio"] >= 0.85
    assert result["reduced_record_count"] <= 6
    reduced_verdict = verify_run(result["reduced_run"])
    assert reduced_verdict["status"] == "FAIL"
    assert extract_signature(reduced_verdict) == extract_signature(orig_verdict)
    assert "horizon_truncation" in result["transformations_applied"]
    assert "lifecycle_irrelevant_order_pruning" in result["transformations_applied"]


def test_minimizer_reduces_noisy_checkpoint_failure_without_fabricating_actuals():
    noisy = _make_noisy_checkpoint_failure()
    orig_verdict = verify_run(noisy)
    assert orig_verdict["status"] == "FAIL"
    assert orig_verdict["findings"][0]["checkpoint"] == "fault_cp"

    result = minimize_run(noisy)
    assert result["minimized"] is True
    # Original had 20*2 + 1 + 3 + 1 + 10*2 + 1 = 66 records -> reduced to 3 (submit, fill, fault_cp)!
    assert result["original_record_count"] == 66
    assert result["reduced_record_count"] == 3
    assert result["reduction_ratio"] > 0.95
    reduced = result["reduced_run"]
    assert reduced["checkpoints"] == ["fault_cp"]
    assert reduced["records"][-1]["actual"]["gross_flow"] == "-180"
    assert list(reduced["records"][-1]["actual"]["orders"]) == ["bug"]
    assert extract_signature(verify_run(reduced)) == extract_signature(orig_verdict)


def test_minimizer_preserves_combined_checkpoint_and_later_lifecycle_signature():
    capture = json.loads(
        (ROOT / "experiments/ce03/evidence/backtrader.json").read_text(encoding="utf-8")
    )
    run = capture["runs"]["round_trip"]
    opened = next(r for r in run["records"] if r.get("id") == "opened")
    opened["actual"]["position"] = "99"
    run["records"].insert(
        -1, {"kind": "accept", "order": "absent", "ts_ns": run["records"][-1]["ts_ns"]}
    )
    orig_sig = extract_signature(verify_run(run))
    assert orig_sig["kind"] == "checkpoint_and_lifecycle"

    result = minimize_run(run)
    reduced_verdict = verify_run(result["reduced_run"])
    assert reduced_verdict["status"] == "FAIL"
    assert extract_signature(reduced_verdict) == orig_sig


def test_minimizer_reports_already_minimal_trace_honestly():
    minimal = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["c1"],
        "records": [
            {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "1"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": 2,
                "event_ns": 2,
                "side": 1,
                "qty": "5",
                "price": "10",
                "fee": "0",
                "currency": "USD",
            },
            {
                "kind": "checkpoint",
                "id": "c1",
                "ts_ns": 3,
                "actual": {
                    "position": "5",
                    "gross_flow": "-50",
                    "fees": "0",
                    "realized_gross": "0",
                    "realized_net": "0",
                    "orders": {"o1": {"state": "FILLED", "executed": "5"}},
                },
            },
        ],
    }
    res = minimize_run(minimal)
    assert res["minimized"] is False
    assert res["reduction_ratio"] == 0.0
    assert "not_reducible_reason" in res
    assert res["reduced_record_count"] == 3


def test_minimizer_refuses_to_minimize_non_fail_verdicts():
    clean = generate_qualified_run(10_111)
    assert verify_run(clean)["status"] == "PASS"
    res_pass = minimize_run(clean)
    assert res_pass["minimized"] is False
    assert "Expected FAIL" in res_pass["not_reducible_reason"]

    inconclusive = MUTATION_BY_ID["MUT-DROP-CHECKPOINT"].apply(clean)
    assert inconclusive is not None
    res_inc = minimize_run(inconclusive)
    assert res_inc["minimized"] is False


def test_minimizer_on_real_hftbacktest_ce02_partial_cancel_preserves_signature():
    raw = (ROOT / "experiments/ce02/evidence/hftbacktest.json").read_bytes()
    orig = verify_capture(raw, scenario="partial_cancel")["scenarios"]["partial_cancel"]
    meta, reduced_bytes = minimize_capture(raw, scenario="partial_cancel")
    recheck = verify_capture(reduced_bytes, scenario="partial_cancel")["scenarios"][
        "partial_cancel"
    ]
    assert recheck["status"] == "FAIL"
    assert extract_signature(recheck) == extract_signature(orig)
    assert meta["engine"] == "hftbacktest"
    assert meta["engine_version"] == "2.4.4"
    assert meta["original_capture_sha256"] == hashlib.sha256(raw).hexdigest()
    assert meta["reduced_capture_sha256"] == hashlib.sha256(reduced_bytes).hexdigest()


def test_minimize_native_commands_shrinks_executable_scenario():
    """Simulate shrinking an executable simulator command script with a partial-cancel bug."""

    def buggy_simulator(cmds: list[tuple]) -> dict:
        records = []
        orders: dict[str, dict] = {}
        pos = 0
        flow = 0
        ts = 1
        cps = []
        for cmd in cmds:
            kind = cmd[0]
            if kind == "buy":
                _, oid, qty, partial_fill = cmd
                orders[oid] = {"qty": qty, "exec": 0, "state": "OPEN"}
                records.append(
                    {
                        "kind": "submit",
                        "order": oid,
                        "ts_ns": ts,
                        "side": 1,
                        "qty": str(qty),
                    }
                )
                ts += 1
                records.append({"kind": "accept", "order": oid, "ts_ns": ts})
                ts += 1
                if partial_fill > 0:
                    records.append(
                        {
                            "kind": "fill",
                            "order": oid,
                            "id": f"f_{oid}",
                            "ts_ns": ts,
                            "event_ns": ts,
                            "side": 1,
                            "qty": str(partial_fill),
                            "price": "100",
                            "fee": "0",
                            "currency": "USD",
                        }
                    )
                    ts += 1
                    orders[oid]["exec"] = partial_fill
                    orders[oid]["state"] = (
                        "FILLED" if partial_fill == qty else "PARTIAL"
                    )
                    # Deliberate native-like partial-fill accounting bug (HftBacktest #316 analog):
                    # only updates position/flow when FULL fill!
                    if partial_fill == qty:
                        pos += partial_fill
                        flow -= partial_fill * 100
            elif kind == "cancel":
                _, oid = cmd
                records.append({"kind": "cancel_request", "order": oid, "ts_ns": ts})
                ts += 1
                records.append({"kind": "cancel_ack", "order": oid, "ts_ns": ts})
                ts += 1
                orders[oid]["state"] = "CANCELED"
            elif kind == "checkpoint":
                _, cid = cmd
                cps.append(cid)
                records.append(
                    {
                        "kind": "checkpoint",
                        "id": cid,
                        "ts_ns": ts,
                        "actual": {
                            "position": str(pos),
                            "gross_flow": str(flow),
                            "fees": "0",
                            "realized_gross": "0",
                            "realized_net": "0",
                            "orders": {
                                oid: {"state": o["state"], "executed": str(o["exec"])}
                                for oid, o in orders.items()
                            },
                        },
                    }
                )
                ts += 1
        return {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": cps,
            "records": records,
        }

    # 8 distractor full-fill orders + 1 buggy partial-cancel order + 3 checkpoints
    noisy_cmds = [
        *[("buy", f"ok_{i}", 2, 2) for i in range(4)],
        ("checkpoint", "cp1"),
        ("buy", "bug_ord", 10, 3),
        ("cancel", "bug_ord"),
        ("checkpoint", "cp2"),
        *[("buy", f"ok_{i}", 2, 2) for i in range(4, 8)],
        ("checkpoint", "cp3"),
    ]
    res = minimize_native_commands(
        noisy_cmds,
        order_key_fn=lambda c: c[1] if c[0] != "checkpoint" else None,
        is_checkpoint_fn=lambda c: c[0] == "checkpoint",
        run_engine=buggy_simulator,
    )
    assert res["minimized"] is True
    assert res["reduced_command_count"] <= 3
    assert res["command_reduction_ratio"] >= 0.75
    assert verify_run(res["reduced_run"])["status"] == "FAIL"
    assert ("buy", "bug_ord", 10, 3) in res["reduced_commands"]


def test_cli_minimize_writes_verified_artifacts_and_reproduces(tmp_path):
    noisy = _make_noisy_checkpoint_failure()
    raw = wrap_capture({"noisy_fail": noisy}, engine="synthetic", version="1.0")
    trace_path = tmp_path / "input.json"
    trace_path.write_bytes(raw)
    out_dir = tmp_path / "min_out"

    with patch.object(
        sys,
        "argv",
        [
            "rift",
            "minimize",
            "--trace",
            str(trace_path),
            "--scenario",
            "noisy_fail",
            "--output",
            str(out_dir),
        ],
    ):
        assert cli.main() == 0

    manifest = json.loads((out_dir / "manifest.json").read_bytes())
    for name, expected_sha in manifest["outputs"].items():
        actual_sha = hashlib.sha256((out_dir / name).read_bytes()).hexdigest()
        assert actual_sha == expected_sha

    meta = json.loads((out_dir / "counterexample.json").read_bytes())
    assert meta["minimized"] is True
    assert meta["reduced_record_count"] == 3

    # Verify the reduced trace reproduces FAIL via rift verify
    with patch.object(
        sys,
        "argv",
        [
            "rift",
            "verify",
            "--trace",
            str(out_dir / "reduced_trace.json"),
            "--scenario",
            "noisy_fail",
        ],
    ):
        assert cli.main() == 1
