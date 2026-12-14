"""Benchmark M4.3 signature fidelity (v1 vs v2 modes) and minimizer performance."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rift.conformance import verify_run
from rift.minimizer import (
    PRESERVATION_MODES,
    extract_signature,
    extract_signature_v1,
    minimize_run,
)
from rift.mutations import MUTATION_BY_ID
from rift.scenarios import ScenarioConfig, generate_qualified_run


def _minimal_cp(ts: int, cid: str = "end") -> dict:
    return {
        "kind": "checkpoint",
        "id": cid,
        "ts_ns": ts,
        "actual": {
            "position": "0",
            "gross_flow": "0",
            "fees": "0",
            "realized_gross": "0",
            "realized_net": "0",
            "orders": {},
        },
    }


def build_adversarial_collision_pairs() -> list[tuple[str, dict, dict]]:
    """Construct 8 distinct adversarial pairs representing genuinely different violations."""
    pairs: list[tuple[str, dict, dict]] = []

    # 1. Different order IDs
    r1a = {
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
    r1b = deepcopy(r1a)
    for r in r1b["records"]:
        if r.get("order") == "ord_A":
            r["order"] = "ord_B"
    pairs.append(("P1_different_order_ids", r1a, r1b))

    # 2. Different fill IDs
    r2a = {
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
                "id": "fill_1",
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
    r2b = deepcopy(r2a)
    r2b["records"][1]["id"] = "fill_2"
    pairs.append(("P2_different_fill_ids", r2a, r2b))

    # 3. Multiple simultaneous accounting violations vs single violation
    base = generate_qualified_run(
        10_810,
        ScenarioConfig(
            min_orders=3, max_orders=4, min_checkpoints=2, max_checkpoints=2
        ),
    )
    r3a, r3b = deepcopy(base), deepcopy(base)
    for r in r3a["records"]:
        if r["kind"] == "checkpoint":
            r["actual"]["position"] = "999"
            r["actual"]["gross_flow"] = "888"
            r["actual"]["fees"] = "777"
            break
    for r in r3b["records"]:
        if r["kind"] == "checkpoint":
            r["actual"]["position"] = "999"
            break
    pairs.append(("P3_simultaneous_accounting_violations", r3a, r3b))

    # 4. Different causal event payloads (different overfill qty/price on same order/fill ID)
    r4a = deepcopy(r2a)
    r4b = deepcopy(r2a)
    r4b["records"][1]["qty"] = "99"
    r4b["records"][1]["price"] = "250"
    pairs.append(("P4_different_causal_witness_payload", r4a, r4b))

    # 5. Multiple lifecycle errors of same type (ord_A vs ord_B as first failing entity)
    r5a = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": [
            {"kind": "submit", "order": "ord_A", "ts_ns": 1, "side": 1, "qty": "2"},
            {"kind": "accept", "order": "ord_A", "ts_ns": 2},
            {"kind": "cancel_ack", "order": "ord_A", "ts_ns": 3},
            {"kind": "submit", "order": "ord_B", "ts_ns": 4, "side": 1, "qty": "2"},
            {"kind": "accept", "order": "ord_B", "ts_ns": 5},
            {"kind": "cancel_ack", "order": "ord_B", "ts_ns": 6},
            _minimal_cp(7),
        ],
    }
    r5b = deepcopy(r5a)
    r5b["records"] = [r for r in r5b["records"] if r.get("order") != "ord_A"]
    pairs.append(("P5_multiple_same_type_lifecycle_errors", r5a, r5b))

    # 6. Discrepancy magnitude shift
    r6a, r6b = deepcopy(base), deepcopy(base)
    for r in r6a["records"]:
        if r["kind"] == "checkpoint":
            r["actual"]["position"] = "101"
            break
    for r in r6b["records"]:
        if r["kind"] == "checkpoint":
            r["actual"]["position"] = "505"
            break
    pairs.append(("P6_discrepancy_magnitude_shift", r6a, r6b))

    # 7. Different multi-checkpoint evidence (cp1 + cp2 corrupted vs only cp1)
    r7a, r7b = deepcopy(base), deepcopy(base)
    cps_a = [r for r in r7a["records"] if r["kind"] == "checkpoint"]
    cps_b = [r for r in r7b["records"] if r["kind"] == "checkpoint"]
    cps_a[0]["actual"]["position"] = "500"
    cps_a[1]["actual"]["fees"] = "999"
    cps_b[0]["actual"]["position"] = "500"
    pairs.append(("P7_different_multi_checkpoint_evidence", r7a, r7b))

    # 8. Coincidental generic reason ('Inconsistent fill side, price, or size': side vs negative price)
    r8a = deepcopy(r2a)
    r8a["records"][1]["qty"] = "1"
    r8a["records"][1]["side"] = -1
    r8b = deepcopy(r2a)
    r8b["records"][1]["qty"] = "1"
    r8b["records"][1]["price"] = "-10"
    pairs.append(("P8_generic_reason_side_vs_neg_price", r8a, r8b))

    return pairs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=True)

    pairs = build_adversarial_collision_pairs()
    fidelity_matrix: dict[str, dict[str, bool]] = {}
    summary_rates: dict[str, dict[str, object]] = {}

    # Evaluate legacy v1 + all 5 v2 modes
    evaluators = [("v1_legacy", extract_signature_v1)] + [
        (f"v2_{m}", lambda v, _m=m: extract_signature(v, mode=_m))
        for m in PRESERVATION_MODES
    ]

    for label, fn in evaluators:
        distinguished = 0
        row = {}
        for pname, ra, rb in pairs:
            va, vb = verify_run(ra), verify_run(rb)
            sep = fn(va) != fn(vb)
            row[pname] = sep
            if sep:
                distinguished += 1
        fidelity_matrix[label] = row
        summary_rates[label] = {
            "distinguished": distinguished,
            "total_pairs": len(pairs),
            "fidelity_rate": round(distinguished / len(pairs), 4),
        }

    # Measure minimization across 21 FAIL mutation families (2 seeds each = 42 noisy traces)
    # across all 5 modes (using development seeds 13_000..14_500)
    fail_muts = sorted(
        m.mutation_id for m in MUTATION_BY_ID.values() if m.expected_verdict == "FAIL"
    )
    cfg = ScenarioConfig(
        min_orders=10, max_orders=14, min_checkpoints=3, max_checkpoints=4
    )
    cases: list[tuple[str, dict]] = []
    for idx, mid in enumerate(fail_muts):
        spec = MUTATION_BY_ID[mid]
        for rep in range(2):
            seed = 13_000 + idx * 10 + rep
            for off in range(30):
                cand = spec.apply(generate_qualified_run(seed + off * 17, cfg))
                if cand is not None:
                    cases.append((mid, cand))
                    break

    mode_bench: dict[str, dict[str, object]] = {}
    for mode in PRESERVATION_MODES:
        t0 = time.perf_counter()
        ratios: list[float] = []
        evals: list[int] = []
        preserved = 0
        stable = 0
        reduced = 0
        for _, trace in cases:
            r1 = minimize_run(trace, max_evals=1000, mode=mode)
            r2 = minimize_run(trace, max_evals=1000, mode=mode)
            v_orig = verify_run(trace)
            v_red = verify_run(r1["reduced_run"])
            if v_red["status"] == "FAIL" and extract_signature(
                v_red, mode=mode
            ) == extract_signature(v_orig, mode=mode):
                preserved += 1
            if r1["reduced_sha256"] == r2["reduced_sha256"]:
                stable += 1
            if r1["minimized"]:
                reduced += 1
            ratios.append(r1["reduction_ratio"])
            evals.append(r1["verifier_evaluations"])
        elapsed = round(time.perf_counter() - t0, 3)
        mode_bench[mode] = {
            "cases": len(cases),
            "failure_preserved": preserved,
            "reproduction_stable": stable,
            "cases_reduced": reduced,
            "mean_reduction_ratio": round(sum(ratios) / len(ratios), 6),
            "median_reduction_ratio": round(sorted(ratios)[len(ratios) // 2], 6),
            "mean_oracle_evals": round(sum(evals) / len(evals), 2),
            "total_elapsed_sec": elapsed,
        }

    report = {
        "benchmark": "m43-counterexample-fidelity",
        "adversarial_pair_fidelity_summary": summary_rates,
        "adversarial_pair_matrix": fidelity_matrix,
        "minimization_mode_comparison": mode_bench,
    }
    raw = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "m43_fidelity_report.json").write_bytes(raw)
    (args.output / "manifest.json").write_bytes(
        (
            json.dumps(
                {"m43_fidelity_report.json": hashlib.sha256(raw).hexdigest()},
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
    )
    print(json.dumps(summary_rates, indent=2))
    print(json.dumps(mode_bench, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
