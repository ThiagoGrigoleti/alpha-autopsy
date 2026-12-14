"""Dependency-aware counterexample minimization and versioned failure signatures (M3.3 / M4.3).

Preserves Capture v1 structural qualification, referential integrity, required
order lifecycle dependencies, valid checkpoint horizons, and versioned structured
failure signatures across five explicit preservation modes:

- `family`: Violation family / diagnostic class (coarsest).
- `invariant`: Exact violated invariant(s) and full violated field set at earliest checkpoint.
- `entity`: `invariant` + affected entity identifiers (order ID, fill ID, mismatched order keys).
- `discrepancy`: `entity` + exact rational discrepancy deltas (`actual - expected`) and exact
  mismatched order diffs (default for trace minimization).
- `causal_witness`: `discrepancy` + all multi-checkpoint findings and exact violating record
  payload (strictest).

Explicitly distinguishes observation-faithful trace-only reduction
(`minimize_run` / `minimize_capture`) from executable native-scenario reduction
(`minimize_native_commands`).
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import time
from collections.abc import Callable
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal

from .conformance import verify_capture, verify_run
from .conformance.report import serialize

SIGNATURE_VERSION = 2

PreservationMode = Literal[
    "family",
    "invariant",
    "entity",
    "discrepancy",
    "causal_witness",
]

PRESERVATION_MODES: tuple[PreservationMode, ...] = (
    "family",
    "invariant",
    "entity",
    "discrepancy",
    "causal_witness",
)

TRACE_MINIMIZER_MODES: tuple[PreservationMode, ...] = PRESERVATION_MODES
NATIVE_MINIMIZER_MODES: tuple[PreservationMode, ...] = (
    "family",
    "invariant",
    "entity",
    "discrepancy",
)

TRACE_MINIMIZER_LIMITATIONS: tuple[str, ...] = (
    "Trace-only reduction projects captured records without modifying numeric checkpoint observations.",
    "A trace-only counterexample is not automatically a valid native engine execution without re-running the simulator.",
    "For checkpoint accounting failures with prior filled orders, earlier filled orders cannot be dropped without mutating observed native checkpoints.",
)

_FIELD_TO_DIAGNOSTIC: dict[str, tuple[str, str]] = {
    "position": ("DIAG-ACC-POSITION", "INV-ACC-01"),
    "gross_flow": ("DIAG-ACC-GROSS-FLOW", "INV-ACC-02"),
    "fees": ("DIAG-ACC-FEES", "INV-ACC-03"),
    "realized_gross": ("DIAG-ACC-REALIZED-GROSS", "INV-ACC-04"),
    "realized_net": ("DIAG-ACC-REALIZED-NET", "INV-ACC-06"),
    "orders": ("DIAG-ORD-CHECKPOINT-MAP", "INV-ORD-07"),
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_run_sha256(run: dict[str, Any]) -> str:
    return _sha256_bytes(
        json.dumps(run, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )


def _classify_lifecycle_record(
    reason: str, record: dict[str, Any] | None
) -> tuple[str, str]:
    """Map a lifecycle failure reason + violating record to a structured (diag_id, inv_id).

    Refines generic verifier reason strings (e.g. 'Inconsistent fill side, price, or size'
    or 'Invalid order submission') using the violating record payload so distinct root causes
    do not collide under the same diagnostic identifier.
    """
    rec = record if isinstance(record, dict) else {}
    if reason == "Duplicate fill ID":
        return "DIAG-ORD-DUPLICATE-FILL-ID", "INV-ORD-03"
    if reason == "Order overfilled":
        return "DIAG-ORD-OVERFILL", "INV-ORD-04"
    if reason == "Event for an unknown order":
        return "DIAG-ORD-UNKNOWN-ORDER", "INV-ORD-02"
    if reason == "Invalid order submission":
        try:
            if "qty" in rec and Fraction(rec["qty"]) <= 0:
                return "DIAG-ORD-SUBMIT-NONPOS-QTY", "INV-ORD-01"
        except (ValueError, TypeError, ZeroDivisionError):
            pass
        if rec.get("side") not in (-1, 1):
            return "DIAG-ORD-SUBMIT-BAD-SIDE", "INV-ORD-01"
        return "DIAG-ORD-DOUBLE-SUBMIT", "INV-ORD-01"
    if reason == "Inconsistent fill side, price, or size":
        try:
            if "qty" in rec and Fraction(rec["qty"]) <= 0:
                return "DIAG-ORD-FILL-NONPOS-QTY", "INV-ORD-04"
        except (ValueError, TypeError, ZeroDivisionError):
            pass
        try:
            if "price" in rec and Fraction(rec["price"]) <= 0:
                return "DIAG-ORD-FILL-NONPOS-PRICE", "INV-ORD-04"
        except (ValueError, TypeError, ZeroDivisionError):
            pass
        return "DIAG-ORD-FILL-SIDE-MISMATCH", "INV-ORD-04"
    if reason.startswith("Invalid ") and " from " in reason:
        # Format: "Invalid <kind> from <state>"
        rest = reason.removeprefix("Invalid ")
        ev_kind, _, from_state = rest.partition(" from ")
        if ev_kind == "fill" and from_state in {"FILLED", "CANCELED", "REJECTED"}:
            return f"DIAG-ORD-FILL-AFTER-{from_state}", "INV-ORD-08"
        if ev_kind == "cancel_ack" and from_state == "FILLED":
            return "DIAG-ORD-CANCEL-ACK-AFTER-FILLED", "INV-ORD-06"
        return f"DIAG-ORD-TRANSITION-{ev_kind.upper()}-FROM-{from_state}", "INV-ORD-05"
    return "DIAG-ORD-OTHER", "INV-ORD-05"


def classify_verdict(verdict: dict[str, Any]) -> dict[str, Any]:
    """Produce structured diagnostic and invariant identifiers from any Verdict."""
    status = verdict.get("status")
    reason = str(verdict.get("reason") or "")
    findings = verdict.get("findings") or []
    record = verdict.get("record")

    diag_ids: list[str] = []
    inv_ids: list[str] = []

    if status == "PASS":
        return {
            "status": status,
            "diagnostic_ids": ["DIAG-PASS-RECONCILED"],
            "invariant_ids": [],
        }

    if status == "INCOMPARABLE":
        if "basis" in reason.lower():
            diag_ids.append("DIAG-SCOPE-UNSUPPORTED-BASIS")
        elif "multiplier" in reason.lower():
            diag_ids.append("DIAG-SCOPE-NONPOS-MULTIPLIER")
        elif "starting position" in reason.lower() or "flat" in reason.lower():
            diag_ids.append("DIAG-SCOPE-NONFLAT-INIT")
        elif "instrument" in reason.lower():
            diag_ids.append("DIAG-SCOPE-MULTIPLE-INSTRUMENTS")
        elif "currenc" in reason.lower():
            diag_ids.append("DIAG-SCOPE-MIXED-CURRENCY")
        elif "schema" in reason.lower():
            diag_ids.append("DIAG-SCOPE-UNSUPPORTED-SCHEMA")
        else:
            diag_ids.append("DIAG-SCOPE-OTHER")
        return {
            "status": status,
            "diagnostic_ids": diag_ids,
            "invariant_ids": ["INV-QUAL-06"],
        }

    if status == "INCONCLUSIVE":
        low = reason.lower()
        if verdict.get("coverage"):
            diag_ids.append("DIAG-QUAL-COVERAGE-GAP")
            inv_ids.append("INV-QUAL-03")
        elif verdict.get("unavailable"):
            diag_ids.append("DIAG-QUAL-UNAVAILABLE-FIELDS")
            inv_ids.append("INV-QUAL-05")
        elif "precedes its submission" in low:
            diag_ids.append("DIAG-CLK-FILL-BEFORE-SUBMIT")
            inv_ids.append("INV-CLK-05")
        elif "fill event times are out of order" in low:
            diag_ids.append("DIAG-CLK-FILL-ORDER")
            inv_ids.append("INV-CLK-04")
        elif "event_ns <= ts_ns" in low or "observation clock" in low:
            diag_ids.append("DIAG-CLK-INVALID-CLOCK")
            inv_ids.append("INV-CLK-02")
        elif "checkpoint" in low or "horizon" in low:
            diag_ids.append("DIAG-QUAL-CHECKPOINT-ALIGNMENT")
            inv_ids.append("INV-QUAL-04")
        else:
            diag_ids.append("DIAG-QUAL-STRUCTURAL")
            inv_ids.append("INV-QUAL-01")
        return {
            "status": status,
            "diagnostic_ids": diag_ids,
            "invariant_ids": inv_ids,
        }

    # FAIL verdict: classify checkpoint findings and/or lifecycle record
    for finding in findings:
        d_id, i_id = _FIELD_TO_DIAGNOSTIC.get(
            finding.get("field", ""), ("DIAG-ACC-OTHER", "INV-ACC-01")
        )
        if d_id not in diag_ids:
            diag_ids.append(d_id)
        if i_id not in inv_ids:
            inv_ids.append(i_id)

    if isinstance(record, dict):
        d_id, i_id = _classify_lifecycle_record(reason, record)
        if d_id not in diag_ids:
            diag_ids.append(d_id)
        if i_id not in inv_ids:
            inv_ids.append(i_id)

    if not diag_ids:
        diag_ids.append("DIAG-FAIL-OTHER")

    return {
        "status": status,
        "diagnostic_ids": sorted(diag_ids),
        "invariant_ids": sorted(inv_ids),
    }


def extract_signature_v1(verdict: dict[str, Any]) -> dict[str, Any]:
    """Legacy M3 v1 signature extractor retained for fidelity benchmarking."""
    status = verdict.get("status")
    findings = verdict.get("findings") or []
    record = verdict.get("record")
    if findings and record:
        kind = "checkpoint_and_lifecycle"
    elif findings:
        kind = "checkpoint"
    elif record:
        kind = "lifecycle"
    else:
        kind = "other"
    first_finding = findings[0] if findings else None
    return {
        "signature_version": 1,
        "status": status,
        "kind": kind,
        "reason": verdict.get("reason"),
        "first_finding_checkpoint": (
            first_finding["checkpoint"] if first_finding else None
        ),
        "first_finding_field": first_finding["field"] if first_finding else None,
        "record_kind": record["kind"] if isinstance(record, dict) else None,
    }


def _orders_diff(
    expected_orders: dict[str, Any], actual_orders: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Extract only mismatched, missing, or ghost order entries between expected & actual."""
    diff: dict[str, dict[str, Any]] = {}
    for oid in sorted(set(expected_orders) | set(actual_orders)):
        exp = expected_orders.get(oid)
        act = actual_orders.get(oid)
        if exp != act:
            diff[oid] = {"expected": exp, "actual": act}
    return diff


def _finding_discrepancy(finding: dict[str, Any]) -> dict[str, Any]:
    field = finding["field"]
    if field == "orders":
        odiff = _orders_diff(finding["expected"], finding["actual"])
        return {
            "checkpoint": finding["checkpoint"],
            "field": "orders",
            "mismatched_orders": odiff,
        }
    delta = Fraction(finding["actual"]) - Fraction(finding["expected"])
    return {
        "checkpoint": finding["checkpoint"],
        "field": field,
        "delta": str(delta),
    }


def extract_signature(
    verdict: dict[str, Any],
    *,
    mode: PreservationMode = "discrepancy",
) -> dict[str, Any]:
    """Extract a versioned (v2), mode-aware failure signature from a Verdict."""
    if mode not in PRESERVATION_MODES:
        raise ValueError(
            f"Unsupported preservation mode {mode!r}; expected one of {PRESERVATION_MODES}"
        )

    status = verdict.get("status")
    findings = verdict.get("findings") or []
    record = verdict.get("record")
    if findings and record:
        kind = "checkpoint_and_lifecycle"
    elif findings:
        kind = "checkpoint"
    elif record:
        kind = "lifecycle"
    else:
        kind = "other"

    classified = classify_verdict(verdict)
    first_finding = findings[0] if findings else None
    earliest_cp = first_finding["checkpoint"] if first_finding else None
    earliest_findings = (
        [f for f in findings if f["checkpoint"] == earliest_cp]
        if earliest_cp is not None
        else []
    )

    sig: dict[str, Any] = {
        "signature_version": SIGNATURE_VERSION,
        "mode": mode,
        "status": status,
        "kind": kind,
        "reason": verdict.get("reason"),
        "diagnostic_ids": classified["diagnostic_ids"],
        "invariant_ids": classified["invariant_ids"],
        "first_finding_checkpoint": earliest_cp,
        "first_finding_field": first_finding["field"] if first_finding else None,
        "record_kind": record["kind"] if isinstance(record, dict) else None,
    }

    if mode == "family":
        return sig

    # `invariant` and stricter: preserve ALL violated fields at the earliest failing checkpoint
    sig["earliest_checkpoint_fields"] = sorted({f["field"] for f in earliest_findings})
    if mode == "invariant":
        return sig

    # `entity` and stricter: bind affected entity identifiers (order, fill ID, mismatched order keys)
    sig["record_order"] = record.get("order") if isinstance(record, dict) else None
    sig["record_fill_id"] = (
        record.get("id")
        if isinstance(record, dict) and record.get("kind") == "fill"
        else None
    )
    order_finding_keys: list[str] = []
    for f in earliest_findings:
        if f["field"] == "orders":
            order_finding_keys.extend(
                sorted(_orders_diff(f["expected"], f["actual"]).keys())
            )
    sig["mismatched_order_ids"] = sorted(set(order_finding_keys))
    if mode == "entity":
        return sig

    # `discrepancy` and stricter: preserve exact rational deltas & exact mismatched order diffs
    sig["earliest_discrepancies"] = sorted(
        (_finding_discrepancy(f) for f in earliest_findings),
        key=lambda d: (d["checkpoint"], d["field"]),
    )
    if mode == "discrepancy":
        return sig

    # `causal_witness`: preserve ALL multi-checkpoint discrepancies + exact violating record payload
    sig["all_discrepancies"] = sorted(
        (_finding_discrepancy(f) for f in findings),
        key=lambda d: (d["checkpoint"], d["field"]),
    )
    sig["violating_record_witness"] = (
        {
            k: record[k]
            for k in ("kind", "order", "id", "side", "qty", "price", "fee", "currency")
            if k in record
        }
        if isinstance(record, dict)
        else None
    )
    return sig


def _ddmin_removable[T](
    items: list[T],
    can_remove: Callable[[set[T]], bool],
) -> set[T]:
    """Return a maximal removable subset of `items` using delta debugging (DDmin).

    Invariant: `can_remove(removed)` holds for the returned set (starting from empty set).
    """
    if not items:
        return set()
    # Fast path: try removing all items at once
    all_items = set(items)
    if can_remove(all_items):
        return all_items

    removed: set[T] = set()
    remaining = list(items)
    n_chunks = 2
    while remaining:
        n_chunks = min(n_chunks, len(remaining))
        chunk_size = max(1, (len(remaining) + n_chunks - 1) // n_chunks)
        chunks = [
            remaining[i : i + chunk_size] for i in range(0, len(remaining), chunk_size)
        ]
        progressed = False
        for chunk in chunks:
            candidate = removed | set(chunk)
            if can_remove(candidate):
                removed = candidate
                remaining = [x for x in remaining if x not in removed]
                n_chunks = max(2, n_chunks - 1)
                progressed = True
                break
        if not progressed:
            if n_chunks >= len(remaining):
                break
            n_chunks = min(len(remaining), n_chunks * 2)
    return removed


def _drop_orders(run: dict[str, Any], order_ids: set[str]) -> dict[str, Any]:
    out = deepcopy(run)
    out["records"] = [
        rec for rec in out["records"] if rec.get("order") not in order_ids
    ]
    for rec in out["records"]:
        if rec.get("kind") == "checkpoint":
            actual_orders = rec.get("actual", {}).get("orders")
            if isinstance(actual_orders, dict):
                for oid in order_ids:
                    actual_orders.pop(oid, None)
    return out


def _drop_checkpoints(run: dict[str, Any], cp_ids: set[str]) -> dict[str, Any]:
    out = deepcopy(run)
    out["checkpoints"] = [cid for cid in out["checkpoints"] if cid not in cp_ids]
    out["records"] = [
        rec
        for rec in out["records"]
        if not (rec.get("kind") == "checkpoint" and rec.get("id") in cp_ids)
    ]
    return out


def _find_violating_record_index(
    run: dict[str, Any],
    target_record: dict[str, Any],
    target_sig: dict[str, Any],
    mode: PreservationMode,
) -> int | None:
    """Locate the earliest record index matching a lifecycle violation."""
    records = run["records"]
    matches = [idx for idx, rec in enumerate(records) if rec == target_record]
    if len(matches) <= 1:
        return matches[0] if matches else None
    # When identical records appear multiple times (e.g., duplicate fills),
    # locate the earliest match that reproduces the exact lifecycle signature.
    trailing_cp = records[-1]
    for idx in matches:
        probe = deepcopy(run)
        probe["records"] = [*records[: idx + 1], trailing_cp]
        probe["checkpoints"] = [
            r["id"] for r in probe["records"] if r.get("kind") == "checkpoint"
        ]
        if extract_signature(verify_run(probe), mode=mode) == target_sig:
            return idx
    return matches[-1]


def minimize_run(
    run: dict[str, Any],
    *,
    max_evals: int = 2000,
    mode: PreservationMode = "discrepancy",
) -> dict[str, Any]:
    """Reduce a failing Capture v1 run while preserving qualification and v2 signature."""
    if mode not in TRACE_MINIMIZER_MODES:
        raise ValueError(f"Unsupported trace preservation mode: {mode!r}")

    t0 = time.perf_counter()
    original = deepcopy(run)
    original_sha = _canonical_run_sha256(original)
    orig_records = len(original.get("records", [])) if isinstance(original, dict) else 0

    initial_verdict = verify_run(original)
    target_sig = extract_signature(initial_verdict, mode=mode)
    evals = 1

    if initial_verdict.get("status") != "FAIL":
        return {
            "minimized": False,
            "preservation_mode": mode,
            "not_reducible_reason": (
                f"Expected FAIL verdict to minimize, observed {initial_verdict.get('status')!r}"
            ),
            "original_sha256": original_sha,
            "reduced_sha256": original_sha,
            "original_record_count": orig_records,
            "reduced_record_count": orig_records,
            "reduction_ratio": 0.0,
            "preserved_signature": target_sig,
            "transformations_applied": [],
            "verifier_evaluations": evals,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
            "reduced_run": original,
            "limitations": list(TRACE_MINIMIZER_LIMITATIONS),
        }

    def preserves(candidate: dict[str, Any]) -> bool:
        nonlocal evals
        if evals >= max_evals:
            return False
        evals += 1
        verdict = verify_run(candidate)
        return (
            verdict.get("status") == "FAIL"
            and extract_signature(verdict, mode=mode) == target_sig
        )

    current = deepcopy(original)
    applied: list[str] = []

    # ------------------------------------------------------------------
    # Pass 1: Post-failure horizon truncation
    # ------------------------------------------------------------------
    before_len = len(current["records"])
    if target_sig["kind"] == "checkpoint":
        cp_id = target_sig["first_finding_checkpoint"]
        cp_idx = next(
            (
                i
                for i, r in enumerate(current["records"])
                if r.get("kind") == "checkpoint" and r.get("id") == cp_id
            ),
            None,
        )
        if cp_idx is not None and cp_idx < len(current["records"]) - 1:
            candidate = deepcopy(current)
            candidate["records"] = candidate["records"][: cp_idx + 1]
            candidate["checkpoints"] = [
                r["id"] for r in candidate["records"] if r["kind"] == "checkpoint"
            ]
            if preserves(candidate):
                current = candidate
    elif target_sig["kind"] in {"lifecycle", "checkpoint_and_lifecycle"}:
        v_rec = initial_verdict.get("record")
        if isinstance(v_rec, dict):
            v_idx = _find_violating_record_index(current, v_rec, target_sig, mode)
            if v_idx is not None:
                trail_cp_idx = next(
                    (
                        i
                        for i in range(v_idx + 1, len(current["records"]))
                        if current["records"][i].get("kind") == "checkpoint"
                    ),
                    None,
                )
                if trail_cp_idx is not None:
                    candidate = deepcopy(current)
                    candidate["records"] = [
                        *candidate["records"][: v_idx + 1],
                        candidate["records"][trail_cp_idx],
                    ]
                    candidate["checkpoints"] = [
                        r["id"]
                        for r in candidate["records"]
                        if r["kind"] == "checkpoint"
                    ]
                    if preserves(candidate):
                        current = candidate
    if len(current["records"]) < before_len:
        applied.append("horizon_truncation")

    # ------------------------------------------------------------------
    # Pass 2: Redundant intermediate checkpoint pruning (DDmin)
    # ------------------------------------------------------------------
    protected_cps = {current["checkpoints"][-1]}
    if target_sig["first_finding_checkpoint"]:
        protected_cps.add(target_sig["first_finding_checkpoint"])
    if mode == "causal_witness":
        for d in target_sig.get("all_discrepancies", []):
            protected_cps.add(d["checkpoint"])
    removable_cps = [cid for cid in current["checkpoints"] if cid not in protected_cps]
    if removable_cps:
        dropped_cps = _ddmin_removable(
            removable_cps, lambda subset: preserves(_drop_checkpoints(current, subset))
        )
        if dropped_cps:
            current = _drop_checkpoints(current, dropped_cps)
            applied.append("checkpoint_pruning")

    # ------------------------------------------------------------------
    # Pass 3: Unfilled-order pruning (DDmin)
    # ------------------------------------------------------------------
    filled_orders = {
        rec["order"] for rec in current["records"] if rec.get("kind") == "fill"
    }
    all_orders = list(
        dict.fromkeys(
            rec["order"]
            for rec in current["records"]
            if rec.get("kind") != "checkpoint" and "order" in rec
        )
    )
    unfilled_orders = [oid for oid in all_orders if oid not in filled_orders]
    if unfilled_orders:
        dropped_unfilled = _ddmin_removable(
            unfilled_orders, lambda subset: preserves(_drop_orders(current, subset))
        )
        if dropped_unfilled:
            current = _drop_orders(current, dropped_unfilled)
            applied.append("unfilled_order_pruning")

    # ------------------------------------------------------------------
    # Pass 4: Irrelevant filled-order pruning (ONLY for pure lifecycle violations)
    # ------------------------------------------------------------------
    if target_sig["kind"] == "lifecycle":
        remaining_orders = list(
            dict.fromkeys(
                rec["order"]
                for rec in current["records"]
                if rec.get("kind") != "checkpoint" and "order" in rec
            )
        )
        if len(remaining_orders) > 1:
            dropped_orders = _ddmin_removable(
                remaining_orders,
                lambda subset: preserves(_drop_orders(current, subset)),
            )
            if dropped_orders:
                current = _drop_orders(current, dropped_orders)
                applied.append("lifecycle_irrelevant_order_pruning")

    # ------------------------------------------------------------------
    # Pass 5: Redundant non-economic lifecycle event pruning
    # ------------------------------------------------------------------
    before_len = len(current["records"])
    idx = 0
    while idx < len(current["records"]):
        rec = current["records"][idx]
        kind = rec.get("kind")
        if kind == "accept":
            candidate = deepcopy(current)
            candidate["records"].pop(idx)
            if preserves(candidate):
                current = candidate
                continue
        elif kind == "cancel_request":
            oid = rec["order"]
            rej_idx = None
            for j in range(idx + 1, len(current["records"])):
                nxt = current["records"][j]
                if nxt.get("order") == oid:
                    if nxt.get("kind") == "cancel_reject":
                        rej_idx = j
                        break
                    if nxt.get("kind") in {"cancel_ack", "cancel_request"}:
                        break
            if rej_idx is not None:
                candidate = deepcopy(current)
                candidate["records"].pop(rej_idx)
                candidate["records"].pop(idx)
                if preserves(candidate):
                    current = candidate
                    continue
        elif kind == "cancel_reject":
            candidate = deepcopy(current)
            candidate["records"].pop(idx)
            if preserves(candidate):
                current = candidate
                continue
        idx += 1
    if len(current["records"]) < before_len:
        applied.append("redundant_lifecycle_pruning")

    # Final independent assertion: signature must hold identically
    final_verdict = verify_run(current)
    evals += 1
    assert final_verdict.get("status") == "FAIL"
    assert extract_signature(final_verdict, mode=mode) == target_sig

    reduced_records = len(current["records"])
    reduced_sha = _canonical_run_sha256(current)
    ratio = (
        round(1.0 - (reduced_records / orig_records), 6) if orig_records > 0 else 0.0
    )
    minimized = reduced_records < orig_records

    result: dict[str, Any] = {
        "minimized": minimized,
        "preservation_mode": mode,
        "original_sha256": original_sha,
        "reduced_sha256": reduced_sha,
        "original_record_count": orig_records,
        "reduced_record_count": reduced_records,
        "reduction_ratio": ratio,
        "preserved_signature": target_sig,
        "transformations_applied": applied,
        "verifier_evaluations": evals,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
        "reduced_run": current,
        "limitations": list(TRACE_MINIMIZER_LIMITATIONS),
    }
    if not minimized:
        result["not_reducible_reason"] = (
            "No observation-faithful dependency-preserving reduction decreased record count "
            f"while preserving the {mode!r} failure signature."
        )
    return result


def minimize_capture(
    data: bytes,
    *,
    scenario: str,
    max_evals: int = 2000,
    mode: PreservationMode = "discrepancy",
) -> tuple[dict[str, Any], bytes]:
    """Minimize one failing scenario inside a Capture v1 JSON payload."""
    if mode not in TRACE_MINIMIZER_MODES:
        raise ValueError(f"Unsupported trace preservation mode: {mode!r}")

    tool_version = importlib.metadata.version("rift-bench")
    orig_capture_sha = _sha256_bytes(data)
    report = verify_capture(data, scenario=scenario)
    verdict = report["scenarios"].get(scenario)
    if verdict is None or verdict.get("status") != "FAIL":
        meta = {
            "schema_version": 1,
            "signature_version": SIGNATURE_VERSION,
            "preservation_mode": mode,
            "tool_version": tool_version,
            "scenario": scenario,
            "minimized": False,
            "not_reducible_reason": (
                f"Scenario {scenario!r} did not yield FAIL (status={report['status']!r})"
            ),
            "original_capture_sha256": orig_capture_sha,
            "reduced_capture_sha256": orig_capture_sha,
            "engine": report["source"].get("engine"),
            "engine_version": report["source"].get("version"),
            "original_record_count": 0,
            "reduced_record_count": 0,
            "reduction_ratio": 0.0,
            "preserved_signature": extract_signature(verdict or report, mode=mode),
            "transformations_applied": [],
            "verifier_evaluations": 1,
            "reproduction_command": f"rift verify --trace reduced_trace.json --scenario {scenario}",
            "limitations": list(TRACE_MINIMIZER_LIMITATIONS),
        }
        return meta, data

    capture = json.loads(data.decode("utf-8"))
    run = capture["runs"][scenario]
    run_res = minimize_run(run, max_evals=max_evals, mode=mode)

    reduced_capture: dict[str, Any] = {
        "schema_version": 1,
        "engine": report["source"]["engine"],
        "version": report["source"]["version"],
        **{
            k: capture[k]
            for k in ("python", "system", "seed", "settings", "provenance")
            if k in capture
        },
        "runs": {scenario: run_res["reduced_run"]},
    }
    reduced_bytes = serialize(reduced_capture)
    reduced_capture_sha = _sha256_bytes(reduced_bytes)

    recheck = verify_capture(reduced_bytes, scenario=scenario)
    assert recheck["scenarios"][scenario]["status"] == "FAIL"
    assert (
        extract_signature(recheck["scenarios"][scenario], mode=mode)
        == run_res["preserved_signature"]
    )

    meta = {
        "schema_version": 1,
        "signature_version": SIGNATURE_VERSION,
        "preservation_mode": mode,
        "tool_version": tool_version,
        "scenario": scenario,
        "minimized": run_res["minimized"],
        "original_capture_sha256": orig_capture_sha,
        "reduced_capture_sha256": reduced_capture_sha,
        "original_run_sha256": run_res["original_sha256"],
        "reduced_run_sha256": run_res["reduced_sha256"],
        "engine": report["source"].get("engine"),
        "engine_version": report["source"].get("version"),
        "original_record_count": run_res["original_record_count"],
        "reduced_record_count": run_res["reduced_record_count"],
        "reduction_ratio": run_res["reduction_ratio"],
        "preserved_signature": run_res["preserved_signature"],
        "transformations_applied": run_res["transformations_applied"],
        "verifier_evaluations": run_res["verifier_evaluations"] + 1,
        "elapsed_ms": run_res["elapsed_ms"],
        "reproduction_command": f"rift verify --trace reduced_trace.json --scenario {scenario}",
        "limitations": run_res["limitations"],
    }
    if "not_reducible_reason" in run_res:
        meta["not_reducible_reason"] = run_res["not_reducible_reason"]
    return meta, reduced_bytes


def minimize_native_commands(
    commands: list[Any],
    *,
    order_key_fn: Callable[[Any], str | None],
    is_checkpoint_fn: Callable[[Any], bool],
    run_engine: Callable[[list[Any]], dict[str, Any]],
    max_runs: int = 64,
    mode: PreservationMode = "discrepancy",
) -> dict[str, Any]:
    """Dependency-aware DDmin directly over a native simulator's command list.

    Re-executes the real simulator (`run_engine`) on each candidate command subset,
    preserving order-group dependencies (never retaining a cancel without its submit)
    and verifying that the resulting native capture preserves the chosen v2 FAIL signature.

    Supported native modes: `family`, `invariant`, `entity`, `discrepancy`.
    """
    if mode not in NATIVE_MINIMIZER_MODES:
        raise ValueError(
            f"Unsupported native preservation mode {mode!r}; expected one of {NATIVE_MINIMIZER_MODES}"
        )

    t0 = time.perf_counter()
    initial_run = run_engine(commands)
    initial_verdict = verify_run(initial_run)
    target_sig = extract_signature(initial_verdict, mode=mode)
    engine_runs = 1

    orig_cmd_count = len(commands)
    orig_rec_count = len(initial_run.get("records", []))
    orig_sha = _canonical_run_sha256(initial_run)

    if initial_verdict.get("status") != "FAIL":
        return {
            "minimized": False,
            "preservation_mode": mode,
            "not_reducible_reason": (
                f"Initial native execution yielded {initial_verdict.get('status')!r}, not FAIL"
            ),
            "original_command_count": orig_cmd_count,
            "reduced_command_count": orig_cmd_count,
            "original_record_count": orig_rec_count,
            "reduced_record_count": orig_rec_count,
            "command_reduction_ratio": 0.0,
            "record_reduction_ratio": 0.0,
            "original_run_sha256": orig_sha,
            "reduced_run_sha256": orig_sha,
            "preserved_signature": target_sig,
            "engine_executions": engine_runs,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
            "reduced_commands": list(commands),
            "reduced_run": initial_run,
        }

    best_commands = list(commands)
    best_run = initial_run

    def test_commands(cand: list[Any]) -> bool:
        nonlocal engine_runs
        if engine_runs >= max_runs:
            return False
        if not any(is_checkpoint_fn(c) for c in cand):
            return False
        engine_runs += 1
        try:
            produced = run_engine(cand)
        except (RuntimeError, ValueError, OSError, KeyError):
            return False
        verdict = verify_run(produced)
        return bool(
            verdict.get("status") == "FAIL"
            and extract_signature(verdict, mode=mode) == target_sig
        )

    # Pass 1: DDmin over distinct order keys (drops submit+cancel together)
    base_p1 = list(best_commands)
    order_keys = list(
        dict.fromkeys(
            key
            for cmd in base_p1
            if (key := order_key_fn(cmd)) is not None and not is_checkpoint_fn(cmd)
        )
    )
    if len(order_keys) > 1:
        removable_orders = _ddmin_removable(
            order_keys,
            lambda drop_set: test_commands(
                [
                    c
                    for c in base_p1
                    if is_checkpoint_fn(c) or order_key_fn(c) not in drop_set
                ]
            ),
        )
        if removable_orders:
            best_commands = [
                c
                for c in base_p1
                if is_checkpoint_fn(c) or order_key_fn(c) not in removable_orders
            ]

    # Pass 2: DDmin over redundant checkpoints (never dropping all checkpoints)
    base_p2 = list(best_commands)
    cp_indices = [i for i, c in enumerate(base_p2) if is_checkpoint_fn(c)]
    if len(cp_indices) > 1:
        removable_cp_idxs = _ddmin_removable(
            cp_indices,
            lambda drop_idxs: (
                len(drop_idxs) < len(cp_indices)
                and test_commands(
                    [c for i, c in enumerate(base_p2) if i not in drop_idxs]
                )
            ),
        )
        if removable_cp_idxs:
            best_commands = [
                c for i, c in enumerate(base_p2) if i not in removable_cp_idxs
            ]

    best_run = run_engine(best_commands)
    engine_runs += 1
    final_verdict = verify_run(best_run)
    assert final_verdict.get("status") == "FAIL"
    assert extract_signature(final_verdict, mode=mode) == target_sig

    reduced_cmd_count = len(best_commands)
    reduced_rec_count = len(best_run.get("records", []))
    reduced_sha = _canonical_run_sha256(best_run)
    return {
        "minimized": reduced_cmd_count < orig_cmd_count,
        "preservation_mode": mode,
        "original_command_count": orig_cmd_count,
        "reduced_command_count": reduced_cmd_count,
        "original_record_count": orig_rec_count,
        "reduced_record_count": reduced_rec_count,
        "command_reduction_ratio": (
            round(1.0 - reduced_cmd_count / orig_cmd_count, 6)
            if orig_cmd_count
            else 0.0
        ),
        "record_reduction_ratio": (
            round(1.0 - reduced_rec_count / orig_rec_count, 6)
            if orig_rec_count
            else 0.0
        ),
        "original_run_sha256": orig_sha,
        "reduced_run_sha256": reduced_sha,
        "preserved_signature": target_sig,
        "engine_executions": engine_runs,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
        "reduced_commands": best_commands,
        "reduced_run": best_run,
    }


def describe_minimized(meta: dict[str, Any]) -> str:
    sig = meta["preserved_signature"]
    lines = [
        f"RIFT-Bench Counterexample Minimizer {meta['tool_version']}",
        f"Scenario: {meta['scenario']!r} ({meta.get('engine')!r} {meta.get('engine_version')!r})",
        f"Minimized: {meta['minimized']} (mode={meta.get('preservation_mode', sig.get('mode', 'discrepancy'))})",
        (
            f"Records: {meta['original_record_count']} -> {meta['reduced_record_count']} "
            f"(reduction ratio {meta['reduction_ratio']:.2%})"
        ),
        f"Preserved signature (v{sig.get('signature_version', 2)}): {sig['status']} / {sig['kind']} / {sig.get('diagnostic_ids', [])} / {sig['reason']}",
        f"Transformations: {', '.join(meta['transformations_applied']) or 'none'}",
        f"Original capture SHA-256: {meta['original_capture_sha256']}",
        f"Reduced capture SHA-256:  {meta['reduced_capture_sha256']}",
        f"Reproduce: {meta['reproduction_command']}",
    ]
    if "not_reducible_reason" in meta:
        lines.append(f"Note: {meta['not_reducible_reason']}")
    lines.extend(f"Limitation: {lim}" for lim in meta["limitations"])
    return "\n".join(lines) + "\n"


def write_minimized(
    directory: Path,
    metadata: dict[str, Any],
    reduced_capture_bytes: bytes,
) -> None:
    """Write reduced trace, metadata, text summary, and SHA-256 manifest atomically."""
    description = describe_minimized(metadata)
    outputs = {
        "reduced_trace.json": reduced_capture_bytes,
        "counterexample.json": serialize(metadata),
        "counterexample.txt": description.encode("utf-8"),
    }
    manifest = {
        "schema_version": 1,
        "signature_version": SIGNATURE_VERSION,
        "tool_version": metadata["tool_version"],
        "scenario": metadata["scenario"],
        "original_capture_sha256": metadata["original_capture_sha256"],
        "outputs": {name: _sha256_bytes(raw) for name, raw in outputs.items()},
    }
    directory.mkdir()
    for name, raw in (*outputs.items(), ("manifest.json", serialize(manifest))):
        (directory / name).write_bytes(raw)
