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
    PRESERVATION_MODES,
    classify_verdict,
    extract_signature,
    extract_signature_v1,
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


# ---------------------------------------------------------------------------
# M4.3 — Adversarial Failure Signature Fidelity & Diagnostic Semantics Tests
# ---------------------------------------------------------------------------


def _minimal_cp(ts: int, cid: str = "end", **actual_overrides) -> dict:
    actual = {
        "position": "0",
        "gross_flow": "0",
        "fees": "0",
        "realized_gross": "0",
        "realized_net": "0",
        "orders": {},
        **actual_overrides,
    }
    return {"kind": "checkpoint", "id": cid, "ts_ns": ts, "actual": actual}


def test_v2_signatures_distinguish_different_order_ids_and_fill_ids():
    """Adversarial pairs 1 & 2: distinct order IDs and distinct fill IDs collide in v1, separated in v2 entity+."""
    run_a = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": [
            {"kind": "submit", "order": "ord_A", "ts_ns": 1, "side": 1, "qty": "2"},
            {"kind": "accept", "order": "ord_A", "ts_ns": 2},
            {"kind": "cancel_ack", "order": "ord_A", "ts_ns": 3},
            _minimal_cp(4),
        ],
    }
    run_b = deepcopy(run_a)
    for r in run_b["records"]:
        if r.get("order") == "ord_A":
            r["order"] = "ord_B"
    va, vb = verify_run(run_a), verify_run(run_b)
    assert extract_signature_v1(va) == extract_signature_v1(vb)  # v1 collides!
    assert extract_signature(va, mode="entity") != extract_signature(vb, mode="entity")

    # Different fill IDs on the same order
    f_a = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": [
            {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "2"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "fill_alpha",
                "ts_ns": 2,
                "event_ns": 2,
                "side": 1,
                "qty": "5",
                "price": "10",
                "fee": "0",
                "currency": "USD",
            },
            _minimal_cp(3),
        ],
    }
    f_b = deepcopy(f_a)
    f_b["records"][1]["id"] = "fill_beta"
    vfa, vfb = verify_run(f_a), verify_run(f_b)
    assert extract_signature_v1(vfa) == extract_signature_v1(vfb)  # v1 collides!
    assert extract_signature(vfa, mode="entity") != extract_signature(
        vfb, mode="entity"
    )


def test_v2_signatures_distinguish_multiple_violations_and_discrepancy_magnitudes():
    """Adversarial pairs 3, 6 & 7: simultaneous accounting faults, magnitude shifts, and multi-cp evidence."""
    base = generate_qualified_run(
        10_801,
        ScenarioConfig(
            min_orders=3, max_orders=4, min_checkpoints=2, max_checkpoints=2
        ),
    )
    three_faults = deepcopy(base)
    one_fault_diff_mag = deepcopy(base)
    for rec in three_faults["records"]:
        if rec["kind"] == "checkpoint":
            rec["actual"]["position"] = "999"
            rec["actual"]["gross_flow"] = "888"
            rec["actual"]["fees"] = "777"
            break
    for rec in one_fault_diff_mag["records"]:
        if rec["kind"] == "checkpoint":
            rec["actual"]["position"] = "-12345"
            break
    v3, v1 = verify_run(three_faults), verify_run(one_fault_diff_mag)
    assert extract_signature_v1(v3) == extract_signature_v1(v1)  # v1 collides!
    assert extract_signature(v3, mode="invariant") != extract_signature(
        v1, mode="invariant"
    )

    # Same single field (`position`) with different discrepancy magnitude
    mag_a = deepcopy(base)
    mag_b = deepcopy(base)
    for rec in mag_a["records"]:
        if rec["kind"] == "checkpoint":
            rec["actual"]["position"] = "101"
            break
    for rec in mag_b["records"]:
        if rec["kind"] == "checkpoint":
            rec["actual"]["position"] = "202"
            break
    vma, vmb = verify_run(mag_a), verify_run(mag_b)
    assert extract_signature(vma, mode="entity") == extract_signature(
        vmb, mode="entity"
    )
    assert extract_signature(vma, mode="discrepancy") != extract_signature(
        vmb, mode="discrepancy"
    )

    # Multi-checkpoint evidence:
    # (a) Echoing same field (`position`) at cp2: discrepancy allows truncating echo, causal_witness distinguishes
    multi_cp_echo = deepcopy(base)
    multi_cp_one = deepcopy(base)
    cps_echo = [r for r in multi_cp_echo["records"] if r["kind"] == "checkpoint"]
    cps_one = [r for r in multi_cp_one["records"] if r["kind"] == "checkpoint"]
    cps_echo[0]["actual"]["position"] = "500"
    cps_echo[1]["actual"]["position"] = "500"
    cps_one[0]["actual"]["position"] = "500"
    ve_cp, vo_cp = verify_run(multi_cp_echo), verify_run(multi_cp_one)
    assert extract_signature(ve_cp, mode="discrepancy") == extract_signature(
        vo_cp, mode="discrepancy"
    )
    assert extract_signature(ve_cp, mode="causal_witness") != extract_signature(
        vo_cp, mode="causal_witness"
    )

    # (b) Distinct new violation class (`fees`) at cp2: even `invariant`/`discrepancy` refuses to drop it!
    multi_cp_new = deepcopy(base)
    cps_new = [r for r in multi_cp_new["records"] if r["kind"] == "checkpoint"]
    cps_new[0]["actual"]["position"] = "500"
    cps_new[1]["actual"]["fees"] = "999"
    vn_cp = verify_run(multi_cp_new)
    assert extract_signature(vn_cp, mode="invariant") != extract_signature(
        vo_cp, mode="invariant"
    )


def test_v2_classifier_refines_generic_reason_descriptions():
    """Adversarial pair 8: generic 'Inconsistent fill side, price, or size' split into 3 distinct IDs."""

    def _mk(side: int, qty: str, price: str) -> dict:
        return {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": [
                {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "5"},
                {
                    "kind": "fill",
                    "order": "o1",
                    "id": "f1",
                    "ts_ns": 2,
                    "event_ns": 2,
                    "side": side,
                    "qty": qty,
                    "price": price,
                    "fee": "0",
                    "currency": "USD",
                },
                _minimal_cp(3),
            ],
        }

    v_side = verify_run(_mk(-1, "1", "10"))
    v_qty = verify_run(_mk(1, "0", "10"))
    v_price = verify_run(_mk(1, "1", "-5"))
    # Legacy v1 collapses all three under the identical generic reason!
    assert (
        extract_signature_v1(v_side)
        == extract_signature_v1(v_qty)
        == extract_signature_v1(v_price)
    )
    # Structured v2 classifier separates all three cleanly!
    d_side = classify_verdict(v_side)["diagnostic_ids"]
    d_qty = classify_verdict(v_qty)["diagnostic_ids"]
    d_price = classify_verdict(v_price)["diagnostic_ids"]
    assert d_side == ["DIAG-ORD-FILL-SIDE-MISMATCH"]
    assert d_qty == ["DIAG-ORD-FILL-NONPOS-QTY"]
    assert d_price == ["DIAG-ORD-FILL-NONPOS-PRICE"]
    assert len({tuple(d_side), tuple(d_qty), tuple(d_price)}) == 3


def test_minimizer_entity_mode_prevents_switching_between_duplicate_lifecycle_bugs():
    """Adversarial pair 5: two orders with same lifecycle error; entity+ modes must keep the original failing order."""
    run = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": [
            {"kind": "submit", "order": "ord_B", "ts_ns": 1, "side": 1, "qty": "2"},
            {"kind": "accept", "order": "ord_B", "ts_ns": 2},
            {"kind": "submit", "order": "ord_A", "ts_ns": 3, "side": 1, "qty": "2"},
            {"kind": "accept", "order": "ord_A", "ts_ns": 4},
            {
                "kind": "cancel_ack",
                "order": "ord_A",
                "ts_ns": 5,
            },  # First violation: ord_A
            {
                "kind": "cancel_ack",
                "order": "ord_B",
                "ts_ns": 6,
            },  # Second violation: ord_B
            _minimal_cp(7),
        ],
    }
    for mode in ("entity", "discrepancy", "causal_witness"):
        res = minimize_run(run, mode=mode)
        v_red = verify_run(res["reduced_run"])
        assert v_red["status"] == "FAIL"
        assert v_red["record"]["order"] == "ord_A"
        assert extract_signature(v_red, mode=mode) == res["preserved_signature"]


def test_all_five_preservation_modes_work_on_noisy_failure():
    noisy = _make_noisy_checkpoint_failure()
    for mode in PRESERVATION_MODES:
        res = minimize_run(noisy, mode=mode)
        assert res["preservation_mode"] == mode
        v_red = verify_run(res["reduced_run"])
        assert v_red["status"] == "FAIL"
        assert extract_signature(v_red, mode=mode) == res["preserved_signature"]
        # causal_witness keeps both fault_cp and post because both have findings!
        if mode == "causal_witness":
            assert set(res["reduced_run"]["checkpoints"]) == {"fault_cp", "post"}
        else:
            assert res["reduced_run"]["checkpoints"] == ["fault_cp"]
